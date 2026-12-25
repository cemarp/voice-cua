import AppKit
import ApplicationServices
import Carbon.HIToolbox

/// The ops that act. They run one at a time on one queue.
struct Actions {
  let epoch: Int
  let input: Input
  let front: pid_t?   // the app that was in front when the op began; keys go to no other

  init(_ a: Args) throws {
    let e = try a.epoch()
    try stopState.check(e)
    epoch = e
    input = Input { try Actions.guardAct(e) }
    let pid = frontApp()?.processIdentifier
    front = pid
    input.focus = { pid.map { AX.focus($0) } ?? .open }   // `target` refuses when there is no app
    input.target = {
      guard let pid, frontApp()?.processIdentifier == pid else { throw Fail("not_focused", "another app came to the front") }
    }
  }
  static func guardAct(_ e: Int) throws {
    try stopState.check(e)
    if !TakeoverTap.shared.live { throw Fail("no_tap", "the takeover tap is not live") }
  }
  func check() throws { try Actions.guardAct(epoch); try input.refuseSecureInput() }

  static func run(_ op: String, _ a: Args) throws -> JSON {
    let act = try Actions(a)
    // Opening an app or a page needs no grant and sends no input, which also makes it the way
    // out of a window that holds secure keyboard entry.
    let opens = op == "open_app" || op == "open_url", e = act.epoch
    if !opens { try Grants.require(Grants.ax, "ax") }
    if opens { try guardAct(e) } else { try act.check() }
    switch op {
    case "press": return try act.press(a)
    case "click":
      let p = CGPoint(x: try a.number("x"), y: try a.number("y"))
      try act.input.click(try act.onDisplay(p), button: a.raw["button"] as? String ?? "left",
                          count: try a.int("count", default: 1, in: 1...3))
      return [:]
    case "set_text": return try act.setText(a)
    case "type": return ["typed": try act.input.type(try a.string("text"))]
    case "key":
      try act.input.key(try Keys.parse(try a.string("combo"), layout: Keys.currentLayout()))
      return [:]
    case "scroll": return try act.scroll(a)
    case "open_app": return try Apps.open(try a.string("name"), check: { try guardAct(e) })
    case "open_url":
      let u = try Apps.webURL(try a.string("url"))
      try guardAct(e)
      guard onMain({ NSWorkspace.shared.open(u) }) else { throw Fail("failed", "the address could not be opened") }
      return [:]
    case "menu": return try act.menu(a)
    default: throw Fail("unknown_op", op)
    }
  }

  func onDisplay(_ p: CGPoint) throws -> CGPoint {
    guard activeDisplays().contains(where: { $0.frame.contains(p) }) else { throw Fail("bad_request", "the point is on no display") }
    return p
  }

  /// Confirms that the element is still the one the client saw.
  func live(_ a: Args) throws -> (Snapshot, Snapshot.Ref) {
    let (s, r) = try Snapshot.resolve(a)
    // List rows are recycled, so the same reference can come to stand for something else. Rows
    // have no title as a rule: the client knows them by the text inside, so read that again.
    let w = Walker(maxNodes: r.inner == nil ? 1 : 400, budget: 1)
    let ids = w.walk([r.el], clip: r.node.clip)
    if w.hung { throw Fail("timeout", "the app does not answer") }
    guard let i = ids.first, ElementList.same(r.node, w.nodes[i]) else { throw Fail("stale_element") }
    if let old = r.inner {
      let now = ElementList.innerParts(w.nodes, i, limit: 4000)
      guard ElementList.sameInner(old, cut: r.cut, now, cut: w.cut.contains(i)) else { throw Fail("stale_element", "its content changed") }
    }
    return (s, r)
  }
  func center(_ r: Snapshot.Ref, _ pid: pid_t) throws -> CGPoint {
    guard let f = AX.frame(r.el) else { throw Fail("stale_element") }
    guard let vis = visiblePart(f, clip: r.node.clip, screens: activeDisplays().map(\.frame)) else {
      throw Fail("stale_element", "no longer visible")
    }
    let p = try onDisplay(CGPoint(x: vis.midX, y: vis.midY))
    if let hit = AX.at(p), AX.pid(hit) != pid, AX.pid(hit) != getpid() {
      throw Fail("stale_element", "covered by another app")
    }
    return p
  }

  func press(_ a: Args) throws -> JSON {
    let (s, r) = try live(a)
    guard AX.get(r.el, "AXEnabled") as? Bool ?? true else { throw Fail("disabled") }
    // Rows and cells are selected with a click; their AXPress, if any, is unreliable.
    if !["AXRow", "AXCell"].contains(r.node.role), AX.hasPress(r.el) {
      try check()
      if let j = try axPress(r.el) { return j }
    }
    let p = try center(r, s.pid)
    try input.click(p)
    return ["method": "click"]
  }
  /// nil means the element refused and a click is worth a try.
  func axPress(_ el: AXUIElement) throws -> JSON? {
    AXUIElementSetMessagingTimeout(el, 2)   // the app may do real work before it answers
    defer { AXUIElementSetMessagingTimeout(el, 0) }
    switch AXUIElementPerformAction(el, "AXPress" as CFString) {
    case .success: return ["method": "ax"]
    case .cannotComplete: return ["method": "ax", "uncertain": true]   // still busy, or a modal is up
    case .invalidUIElement: throw Fail("stale_element")
    default: return nil
    }
  }

  func setText(_ a: Args) throws -> JSON {
    let text = try a.string("text")
    let (s, r) = try live(a)
    if r.node.secure || AX.string(r.el, "AXSubrole") == "AXSecureTextField" { throw Fail("secure_input", "a password field") }
    guard r.node.editable else { throw Fail("not_editable") }
    try check()
    // Keys go to the front app, whichever that is.
    guard front == s.pid, frontApp()?.processIdentifier == s.pid else { throw Fail("stale_element", "another app is in front") }
    func focused() -> Bool {
      if AX.get(r.el, "AXFocused") as? Bool == true { return true }
      guard let f = AX.element(AXUIElementCreateApplication(s.pid), "AXFocusedUIElement") else { return false }
      return CFEqual(f, r.el)
    }
    func settle() throws -> Bool {
      for _ in 0..<10 { if focused() { return true }; try check(); usleep(20_000) }
      return false
    }
    var method = "ax"
    if !focused() {
      try check()
      AXUIElementSetAttributeValue(r.el, "AXFocused" as CFString, kCFBooleanTrue)
      if try !settle() {
        method = "click"
        try input.click(try center(r, s.pid))
        guard try settle() else { throw Fail("not_focused", "the field did not take the focus") }
      }
    }
    input.field = { guard try settle() else { throw Fail("not_focused", "the field lost the focus") } }
    try input.key(try Keys.parse("cmd+a", layout: Keys.currentLayout()))
    usleep(30_000)
    if text.isEmpty { try input.key(KeyStroke(code: CGKeyCode(kVK_Delete), flags: [])) } else { try input.type(text) }
    return ["method": method]
  }

  func scroll(_ a: Args) throws -> JSON {
    let n = try a.int("amount", default: 5, in: 0...200)
    let steps: [String: (Int, Int)] = ["up": (0, n), "down": (0, -n), "left": (n, 0), "right": (-n, 0)]
    guard let (dx, dy) = steps[try a.string("direction")] else { throw Fail("bad_request", "direction must be up, down, left or right") }
    if let x = try a.optNumber("x"), let y = try a.optNumber("y") {
      try input.move(try onDisplay(CGPoint(x: x, y: y)))
    } else if let pid = frontApp()?.processIdentifier, let w = AX.focusedWindow(AXUIElementCreateApplication(pid)),
              let f = AX.frame(w), let at = CGEvent(source: nil)?.location, !f.contains(at) {
      // Scrolling goes to whatever is under the pointer, so bring it to the front window.
      if let vis = visiblePart(f, clip: .infinite, screens: activeDisplays().map(\.frame)) { try input.move(CGPoint(x: vis.midX, y: vis.midY)) }
    }
    try input.scroll(dx: dx, dy: dy)
    return [:]
  }

  func menu(_ a: Args) throws -> JSON {
    guard let path = a.raw["path"] as? [String], !path.isEmpty else { throw Fail("bad_request", "path must be a list of titles") }
    guard let app = frontApp(), let bar = AX.element(AXUIElementCreateApplication(app.processIdentifier), "AXMenuBar") else {
      throw Fail("not_found", "the front app has no menu bar")
    }
    var at = bar
    for (i, want) in path.enumerated() {
      let menu = i == 0 ? at : AX.elements(at, "AXChildren").first
      let items = menu.map { AX.elements($0, "AXChildren").map { ($0, AX.string($0, "AXTitle")) }.filter { !$0.1.isEmpty } } ?? []
      let key = Fuzzy.menuKey(want)
      // Exact titles only: Python judged the risk of the title it asked for, not of "Move to Trash" for "Move".
      guard let hit = items.first(where: { Fuzzy.menuKey($0.1) == key }) else {
        throw Fail("not_found", "\(want) is not among: " + items.map(\.1).prefix(40).joined(separator: ", "))
      }
      at = hit.0
    }
    guard AX.get(at, "AXEnabled") as? Bool ?? true else { throw Fail("disabled", path.joined(separator: " > ")) }
    try check()
    guard let r = try axPress(at) else { throw Fail("failed", "the menu item refused the press") }
    return r
  }
}
