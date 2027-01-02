import AppKit
import Carbon.HIToolbox

/// Marks our own events, so that the takeover tap can tell them from the user's.
let eventTag: Int64 = 0x564F494345

/// Posts mouse and key events. `check` runs before every event that starts something;
/// the matching "up" always goes out, so a stop never leaves a button or key held.
/// Nothing starts while secure keyboard entry is on either: the takeover tap hears no keys
/// then, so the user could not stop the agent from the keyboard.
final class Input {
  var check: () throws -> Void
  var secureInput: () -> Bool = { onMain { IsSecureEventInputEnabled() } }   // main thread only
  var focus: () -> Focus = { .open }           // does a password field have it?
  var target: () throws -> Void = {}           // throws once the keys would go to another app
  var field: () throws -> Void = {}            // throws unless the wanted field has the focus
  var sink: (CGEvent) -> Void = { $0.post(tap: .cghidEventTap) }
  var pause: (UInt32) -> Void = { usleep($0) }

  private let source: CGEventSource? = {
    let s = CGEventSource(stateID: .hidSystemState)
    s?.userData = eventTag
    s?.localEventsSuppressionInterval = 0
    return s
  }()

  init(check: @escaping () throws -> Void) { self.check = check }

  func refuseSecureInput() throws {
    if secureInput() { throw Fail("secure_input", "secure keyboard entry is on, so the keyboard could not stop the agent") }
  }
  private func start(_ e: CGEvent) throws { try check(); try refuseSecureInput(); sink(e) }

  private func mouse(_ t: CGEventType, _ p: CGPoint, _ b: CGMouseButton, clicks: Int = 0) throws -> CGEvent {
    guard let e = CGEvent(mouseEventSource: source, mouseType: t, mouseCursorPosition: p, mouseButton: b) else {
      throw Fail("failed", "no mouse event")
    }
    e.flags = []   // otherwise a held push-to-talk ctrl turns the click into a right click
    e.setIntegerValueField(.mouseEventClickState, value: Int64(clicks))
    return e
  }
  func move(_ p: CGPoint) throws {
    try start(mouse(.mouseMoved, p, .left))
    pause(15_000)
  }
  func click(_ p: CGPoint, button: String = "left", count: Int = 1) throws {
    let kinds: [String: (CGMouseButton, CGEventType, CGEventType)] = [
      "left": (.left, .leftMouseDown, .leftMouseUp), "right": (.right, .rightMouseDown, .rightMouseUp),
      "middle": (.center, .otherMouseDown, .otherMouseUp)]
    guard let (b, down, up) = kinds[button] else { throw Fail("bad_request", "button must be left, right or middle") }
    try move(p)
    for i in 1...count {
      let d = try mouse(down, p, b, clicks: i), u = try mouse(up, p, b, clicks: i)
      try start(d)
      pause(20_000)
      sink(u)
      if i < count { pause(30_000) }
    }
  }
  func scroll(dx: Int, dy: Int) throws {   // lines; positive dy shows what is above
    var x = dx, y = dy
    while x != 0 || y != 0 {
      let sx = max(-3, min(3, x)), sy = max(-3, min(3, y))
      guard let e = CGEvent(scrollWheelEvent2Source: source, units: .line, wheelCount: 2,
                            wheel1: Int32(sy), wheel2: Int32(sx), wheel3: 0) else { throw Fail("failed", "no scroll event") }
      e.flags = []
      try start(e)
      x -= sx; y -= sy
      pause(12_000)
    }
  }

  private func keyEvents(_ code: CGKeyCode, _ flags: CGEventFlags, text: [UniChar]? = nil) throws -> (CGEvent, CGEvent) {
    guard let d = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: true),
          let u = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: false) else {
      throw Fail("failed", "no key event")
    }
    for e in [d, u] {
      e.flags = flags
      if let text { e.keyboardSetUnicodeString(stringLength: text.count, unicodeString: text) }
    }
    return (d, u)
  }
  /// Runs before every key. An app that is too busy to say where the focus is gets a little
  /// time; after that nothing is typed, because it could be a password field.
  private func confirmFocus() throws {
    var tries = 0
    while true {
      switch focus() {
      case .open: return try target()   // last, being quick: as close to the key as possible
      case .secure: throw Fail("secure_input", "a password field has the focus")
      case .unknown:
        tries += 1
        guard tries < 6 else { throw Fail("timeout", "the app does not say which field has the focus") }
        try check()
        pause(100_000)
      }
    }
  }
  func key(_ k: KeyStroke) throws {
    try field()
    try confirmFocus()
    let (d, u) = try keyEvents(k.code, k.flags)
    try start(d)
    pause(8_000)
    sink(u)
    pause(4_000)
  }
  /// One character per event pair. Returns the number of characters typed.
  @discardableResult func type(_ text: String) throws -> Int {
    var n = 0
    do {
      for ch in text {
        // Later on the field may change by itself, as in a one-box-per-digit code entry.
        if n == 0 { try field() }
        try confirmFocus()
        let code: Int, uni: [UniChar]?
        switch ch {
        case "\n", "\r", "\r\n": code = kVK_Return; uni = nil
        case "\t": code = kVK_Tab; uni = nil
        default: code = 0; uni = Array(String(ch).utf16)
        }
        let (d, u) = try keyEvents(CGKeyCode(code), [], text: uni)
        try start(d)
        sink(u)
        n += 1
        pause(uni == nil ? 40_000 : 4_000)   // the app needs a moment to move the focus
      }
    } catch let f as Fail {
      throw Fail(f.code, [f.detail, "typed \(n) of \(text.count) characters"].filter { !$0.isEmpty }.joined(separator: "; "))
    }
    return n
  }
}
