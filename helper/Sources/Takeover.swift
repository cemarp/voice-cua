import AppKit
import ApplicationServices
import Carbon.HIToolbox
import Synchronization

/// Decides what a system input event means. Has no side effects, so it can be tested.
struct TakeoverFilter {
  enum Verdict: Equatable { case ignore, takeover(String), escStop }
  struct Sample {
    var type: CGEventType
    var tag: Int64 = 0
    var dx = 0.0, dy = 0.0
    var key = 0
    var flags: CGEventFlags = []
    var autorepeat = false, momentum = false
    var now = 0.0
  }
  private var moved = 0.0
  private var windowStart = -1.0
  private var lastEsc = -10.0

  mutating func resetMovement() { moved = 0; windowStart = -1 }

  mutating func judge(_ s: Sample) -> Verdict {
    if s.tag == eventTag { return .ignore }
    switch s.type {
    case .mouseMoved, .leftMouseDragged, .rightMouseDragged, .otherMouseDragged:
      if s.now - windowStart > 0.2 { moved = 0; windowStart = s.now }
      moved += hypot(s.dx, s.dy)
      return moved >= 6 ? .takeover("mouse") : .ignore
    case .leftMouseDown, .rightMouseDown, .otherMouseDown: return .takeover("click")
    case .scrollWheel: return s.momentum ? .ignore : .takeover("scroll")   // coasting is not a new touch
    case .keyDown:
      if s.key == kVK_Space {   // push-to-talk, and its repeats while the keys come up
        let mods = s.flags.intersection([.maskCommand, .maskShift, .maskControl, .maskAlternate])
        if s.autorepeat || mods == [.maskControl, .maskAlternate] { return .ignore }
      }
      if s.key == kVK_Escape, !s.autorepeat {
        let twice = s.now - lastEsc <= 1
        lastEsc = twice ? -10 : s.now
        if twice { return .escStop }
      } else if s.key != kVK_Escape { lastEsc = -10 }
      return .takeover("key")
    default: return .ignore
    }
  }
}

/// A listen-only event tap that sets the stop flag on real user input. It is made only once
/// Accessibility is granted (a tap made earlier silently gets no key events) and made again
/// whenever the grants change.
final class TakeoverTap: @unchecked Sendable {
  static let shared = TakeoverTap()
  private let q = DispatchQueue(label: "takeover")
  private var port: CFMachPort?
  private var loop: CFRunLoop?
  private var grants = (ax: false, listen: false)
  private var timer: DispatchSourceTimer?
  private var lastDetail = ""
  private let liveFlag = Atomic<Bool>(false)
  private let resetWanted = Atomic<Bool>(false)
  private var filter = TakeoverFilter()   // tap thread only

  var live: Bool { liveFlag.load(ordering: .sequentiallyConsistent) }
  func resetMovement() { resetWanted.store(true, ordering: .sequentiallyConsistent) }

  func startWatching() {
    q.sync {
      guard timer == nil else { return }
      let t = DispatchSource.makeTimerSource(queue: q)
      t.schedule(deadline: .now(), repeating: 1)
      t.setEventHandler { [weak self] in self?.refreshLocked() }
      t.resume()
      timer = t
    }
  }
  /// Brings the tap in line with the current grants. Never prompts.
  @discardableResult func refresh() -> Bool { q.sync { refreshLocked(); return live } }

  private func refreshLocked() {
    let now = (ax: Grants.ax, listen: Grants.listen)
    if let port, now == grants, CFMachPortIsValid(port) {
      if !CGEvent.tapIsEnabled(tap: port) { CGEvent.tapEnable(tap: port, enable: true) }
      if CGEvent.tapIsEnabled(tap: port) { return }
    }
    if port != nil { tearDown(report: !now.ax) }
    grants = now
    if now.ax { create() }
  }
  private func tearDown(report: Bool) {
    liveFlag.store(false, ordering: .sequentiallyConsistent)
    stopState.halt()   // nothing may act without a working tap
    if let port { CGEvent.tapEnable(tap: port, enable: false); CFMachPortInvalidate(port) }
    if let loop { CFRunLoopStop(loop) }
    port = nil; loop = nil
    if report { Events.error("tap", "the takeover tap was lost; acting is off") }
  }
  private func complain(_ d: String) {
    if d != lastDetail { Events.error("tap", d) }   // the timer retries every second
    lastDetail = d
  }
  private func create() {
    let types: [CGEventType] = [.mouseMoved, .leftMouseDown, .rightMouseDown, .otherMouseDown,
                                .leftMouseDragged, .rightMouseDragged, .otherMouseDragged, .scrollWheel, .keyDown]
    let mask = types.reduce(CGEventMask(0)) { $0 | (1 << $1.rawValue) }
    guard let p = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .headInsertEventTap, options: .listenOnly,
                                    eventsOfInterest: mask, callback: { _, t, e, me in
      Unmanaged<TakeoverTap>.fromOpaque(me!).takeUnretainedValue().handle(t, e)
      return Unmanaged.passUnretained(e)
    }, userInfo: Unmanaged.passUnretained(self).toOpaque()) else {
      return complain("the takeover tap could not be created")
    }
    let ready = DispatchSemaphore(value: 0), box = Locked<CFRunLoop?>(nil)
    let th = Thread {
      CFRunLoopAddSource(CFRunLoopGetCurrent(), CFMachPortCreateRunLoopSource(nil, p, 0), .commonModes)
      box.with { $0 = CFRunLoopGetCurrent() }
      ready.signal()
      CFRunLoopRun()
    }
    th.name = "takeover-tap"
    th.qualityOfService = .userInteractive
    th.start()
    ready.wait()
    port = p
    loop = box.with { $0 }
    CGEvent.tapEnable(tap: p, enable: true)
    // macOS drops the key bits from the mask, without an error, if keys are not allowed.
    guard CGEvent.tapIsEnabled(tap: p), TakeoverTap.hearsKeys() else {
      tearDown(report: false)
      return complain("the takeover tap gets no key events; check the Accessibility grant")
    }
    lastDetail = ""
    liveFlag.store(true, ordering: .sequentiallyConsistent)
  }
  private static func hearsKeys() -> Bool {
    var n: UInt32 = 0
    guard CGGetEventTapList(0, nil, &n) == .success, n > 0 else { return false }
    var list = [CGEventTapInformation](repeating: CGEventTapInformation(), count: Int(n) + 8)
    guard CGGetEventTapList(UInt32(list.count), &list, &n) == .success else { return false }
    return list.prefix(Int(n)).contains {
      $0.tappingProcess == getpid() && $0.eventsOfInterest & (1 << CGEventType.keyDown.rawValue) != 0
    }
  }

  private func handle(_ t: CGEventType, _ e: CGEvent) {
    if t == .tapDisabledByTimeout || t == .tapDisabledByUserInput {
      // Something may have been missed while it was off, so stop to be safe.
      if stopState.halt() { Events.error("tap", "the takeover tap was switched off for a moment; stopped") }
      if let port { CGEvent.tapEnable(tap: port, enable: true) }
      return
    }
    if resetWanted.exchange(false, ordering: .sequentiallyConsistent) { filter.resetMovement() }
    let verdict = filter.judge(.init(
      type: t, tag: e.getIntegerValueField(.eventSourceUserData),
      dx: e.getDoubleValueField(.mouseEventDeltaX), dy: e.getDoubleValueField(.mouseEventDeltaY),
      key: Int(e.getIntegerValueField(.keyboardEventKeycode)), flags: e.flags,
      autorepeat: e.getIntegerValueField(.keyboardEventAutorepeat) != 0,
      momentum: e.getIntegerValueField(.scrollWheelEventMomentumPhase) != 0, now: monotonic()))
    switch verdict {
    case .ignore: break
    case .takeover(let why): if stopState.halt() { Events.emit(["ev": "takeover", "why": why]) }
    case .escStop: stopState.halt(); Events.emit(["ev": "stop", "why": "esc"])
    }
  }
}
