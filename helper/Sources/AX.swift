import AppKit
import ApplicationServices
import Carbon.HIToolbox

struct AXKey: Hashable {
  let el: AXUIElement
  static func == (a: AXKey, b: AXKey) -> Bool { CFEqual(a.el, b.el) }
  func hash(into h: inout Hasher) { h.combine(CFHash(el)) }
}

/// Thin wrappers over the C calls.
enum AX {
  static func setDefaultTimeout() { AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 0.25) }   // process-wide
  static func get(_ e: AXUIElement, _ a: String) -> CFTypeRef? {
    var v: CFTypeRef?
    return AXUIElementCopyAttributeValue(e, a as CFString, &v) == .success ? v : nil
  }
  static func element(_ e: AXUIElement, _ a: String) -> AXUIElement? { asElement(get(e, a)) }
  static func elements(_ e: AXUIElement, _ a: String) -> [AXUIElement] { get(e, a) as? [AXUIElement] ?? [] }
  static func string(_ e: AXUIElement, _ a: String) -> String { text(get(e, a)) }
  static func text(_ v: AnyObject?) -> String { (v as? String) ?? (v as? NSAttributedString)?.string ?? "" }
  static func asElement(_ v: CFTypeRef?) -> AXUIElement? {
    guard let v, CFGetTypeID(v) == AXUIElementGetTypeID() else { return nil }
    return (v as! AXUIElement)
  }
  static func point(_ v: CFTypeRef?) -> CGPoint? {
    guard let v, CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
    var p = CGPoint.zero
    return AXValueGetValue(v as! AXValue, .cgPoint, &p) ? p : nil
  }
  static func size(_ v: CFTypeRef?) -> CGSize? {
    guard let v, CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
    var s = CGSize.zero
    return AXValueGetValue(v as! AXValue, .cgSize, &s) ? s : nil
  }
  static func frame(_ e: AXUIElement) -> CGRect? {
    guard let p = point(get(e, "AXPosition")), let s = size(get(e, "AXSize")) else { return nil }
    return saneRect(p, s)
  }
  static func pid(_ e: AXUIElement) -> pid_t { var p: pid_t = 0; AXUIElementGetPid(e, &p); return p }
  static func hasPress(_ e: AXUIElement) -> Bool {
    var a: CFArray?
    return AXUIElementCopyActionNames(e, &a) == .success && (a as? [String])?.contains("AXPress") == true
  }
  static func settable(_ e: AXUIElement, _ a: String) -> Bool {
    var b = DarwinBoolean(false)
    return AXUIElementIsAttributeSettable(e, a as CFString, &b) == .success && b.boolValue
  }
  static func at(_ p: CGPoint) -> AXUIElement? {
    var e: AXUIElement?
    return AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), Float(p.x), Float(p.y), &e) == .success ? e : nil
  }
  static func focusedWindow(_ app: AXUIElement, _ look: Lookup = Lookup()) -> AXUIElement? {
    look.element(app, "AXFocusedWindow") ?? look.element(app, "AXMainWindow") ?? look.elements(app, "AXWindows").first
  }
  /// Whether a password field has the focus. An app that does not answer gives .unknown, never .open.
  static func focus(_ pid: pid_t, read: Lookup.Read = Lookup.live) -> Focus {
    let (v, e) = read(AXUIElementCreateApplication(pid), "AXFocusedUIElement")
    guard e == .success else { return Lookup.isAnswer(e) ? .open : .unknown }
    guard let f = asElement(v) else { return .open }
    let (s, e2) = read(f, "AXSubrole")
    guard e2 == .success else { return Lookup.isAnswer(e2) ? .open : .unknown }
    return text(s) == "AXSecureTextField" ? .secure : .open
  }
  /// One slot of a multi-attribute reply that the app did not get to.
  static func timedOut(_ v: AnyObject) -> Bool {
    guard CFGetTypeID(v) == AXValueGetTypeID() else { return false }
    var e = AXError.success
    return AXValueGetValue(v as! AXValue, .axError, &e) && e == .cannotComplete
  }
  /// Both ends of a long text. A terminal's scrollback can be megabytes, and cleaning it is slow.
  static func ends(_ s: NSString, _ keep: Int = 1000) -> String {
    guard s.length > 2 * keep else { return s as String }
    let a = s.rangeOfComposedCharacterSequence(at: keep).location
    let b = s.rangeOfComposedCharacterSequence(at: s.length - keep).location
    return s.substring(to: a) + " … " + s.substring(from: b)
  }
  /// What to keep of an AXValue. `visible` is the range showing on screen, if it is known.
  static func value(_ v: AnyObject, visible: () -> CFRange?) -> String {
    if let n = v as? NSNumber { return n.stringValue }
    guard let s = (v as? NSString) ?? (v as? NSAttributedString)?.string as NSString?, s.length > 2000 else { return text(v) }
    if let r = visible(), r.location >= 0, r.length > 0, r.location < s.length, r.length <= s.length - r.location {
      return ends(s.substring(with: s.rangeOfComposedCharacterSequences(for: NSRange(location: r.location, length: r.length))) as NSString)
    }
    return ends(s)
  }
  static func range(_ v: CFTypeRef?) -> CFRange? {
    guard let v, CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
    var r = CFRange()
    return AXValueGetValue(v as! AXValue, .cfRange, &r) ? r : nil
  }
}

enum Focus { case open, secure, unknown }

/// Attribute reads that remember whether the app failed to answer, so that a hanging app
/// is not taken for an empty one. After a timeout it asks nothing more.
final class Lookup {
  typealias Read = (AXUIElement, String) -> (CFTypeRef?, AXError)
  static let live: Read = { e, a in
    var v: CFTypeRef?
    let r = AXUIElementCopyAttributeValue(e, a as CFString, &v)
    return (v, r)
  }
  /// Errors that say "there is none"; all others leave the question open.
  static func isAnswer(_ e: AXError) -> Bool { [.success, .noValue, .attributeUnsupported, .notImplemented].contains(e) }

  private(set) var hung = false, failed = false
  private let read: Read
  init(_ read: @escaping Read = Lookup.live) { self.read = read }
  func get(_ e: AXUIElement, _ a: String) -> CFTypeRef? {
    if hung { return nil }
    let (v, r) = read(e, a)
    if r == .success { return v }
    if r == .cannotComplete { hung = true }
    if !Lookup.isAnswer(r) { failed = true }
    return nil
  }
  func element(_ e: AXUIElement, _ a: String) -> AXUIElement? { AX.asElement(get(e, a)) }
  func elements(_ e: AXUIElement, _ a: String) -> [AXUIElement] { get(e, a) as? [AXUIElement] ?? [] }
}

func frontApp() -> NSRunningApplication? { onMain { NSWorkspace.shared.frontmostApplication } }

/// Front window bounds from the window server; needs no grant.
func windowsOnScreen(_ pid: pid_t) -> [(layer: Int, frame: CGRect)] {
  let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
  return list.compactMap {
    guard $0[kCGWindowOwnerPID as String] as? pid_t == pid, let b = $0[kCGWindowBounds as String] as? NSDictionary,
          let r = CGRect(dictionaryRepresentation: b), ($0[kCGWindowAlpha as String] as? Double ?? 1) > 0 else { return nil }
    return ($0[kCGWindowLayer as String] as? Int ?? 0, r)
  }
}

// MARK: - Chromium and Electron build their tree only when asked

/// When to ask an app for its web tree: at first, then at most every 3 s and three times
/// while no page shows up. Only requests that the app answered count.
struct WakeState {
  var launched: Date?
  private(set) var asked = -10.0
  private(set) var tries = 0
  init(launched: Date?) { self.launched = launched }
  func due(_ now: Double, treeMissing: Bool) -> Bool { now - asked >= 3 && (tries == 0 || (treeMissing && tries < 3)) }
  mutating func ask(_ now: Double) { asked = now }
  mutating func answered(_ r: AXError) { if r != .cannotComplete { tries += 1 } }
  mutating func sawPage() { tries = min(tries, 1) }
}

final class WebWake: @unchecked Sendable {
  static let shared = WebWake()
  private typealias State = WakeState
  private var states: [pid_t: State] = [:]   // observe queue only
  private var family: [String: Bool] = [:]

  static func familyByID(_ id: String) -> Bool {
    ["com.google.Chrome", "org.chromium.", "com.microsoft.edgemac", "com.brave.Browser", "company.thebrowser.",
     "com.vivaldi.", "com.operasoftware.", "ai.perplexity.comet"].contains { id.hasPrefix($0) }
  }
  func isChromium(_ app: NSRunningApplication) -> Bool {
    guard let url = app.bundleURL else { return false }
    if let known = family[url.path] { return known }
    let fw = (try? FileManager.default.contentsOfDirectory(atPath: url.path + "/Contents/Frameworks")) ?? []
    let yes = WebWake.familyByID(app.bundleIdentifier ?? "")
      || fw.contains { $0 == "Electron Framework.framework" || $0 == "Chromium Embedded Framework.framework" }
    family[url.path] = yes
    return yes
  }
  func sawPage(_ app: NSRunningApplication) { states[app.processIdentifier]?.sawPage() }
  func ask(_ app: NSRunningApplication, treeMissing: Bool) {
    let pid = app.processIdentifier
    var s = states[pid] ?? State(launched: app.launchDate)
    if s.launched != app.launchDate { s = State(launched: app.launchDate) }   // the pid was reused
    guard s.due(monotonic(), treeMissing: treeMissing) else { return }
    s.ask(monotonic())
    defer { states[pid] = s }
    let e = AXUIElementCreateApplication(pid)
    var r = AXUIElementSetAttributeValue(e, "AXManualAccessibility" as CFString, kCFBooleanTrue)
    guard r == .attributeUnsupported else { return s.answered(r) }   // other errors may be passing ones
    r = AXUIElementSetAttributeValue(e, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
    s.answered(r)
    if r != .cannotComplete, AX.get(e, "AXEnhancedUserInterface") as? Bool != true, s.tries == 3 {
      Events.error("ax", "\(app.localizedName ?? "app") does not turn on web accessibility; use screenshots")
    }
  }
}

// MARK: - Snapshot

final class Snapshot: @unchecked Sendable {
  /// `inner` is the text of the children, where that is what the client knows the element by;
  /// `cut` says that the walk ended before it had read all of them.
  struct Ref { var el: AXUIElement; var node: Node; var inner: [String]?; var cut: Bool }
  static let latest = Locked<Snapshot?>(nil)
  static let counter = Locked(0)
  let id: Int, pid: pid_t
  var refs: [Ref] = []
  init(pid: pid_t) { id = Snapshot.counter.with { $0 += 1; return $0 }; self.pid = pid }

  static func resolve(_ a: Args) throws -> (Snapshot, Ref) {
    let id = try a.int("snapshot", in: 0...Int(1 << 52)), el = try a.int("el", in: 0...1_000_000)
    guard let s = latest.with({ $0 }), s.id == id, el >= 1, el <= s.refs.count else {
      throw Fail("stale_element", "no such snapshot or element")
    }
    return (s, s.refs[el - 1])
  }
}

final class Walker {
  private static let attrs = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXPosition", "AXSize", "AXEnabled",
                              "AXFocused", "AXChildren", "AXPlaceholderValue", "AXHelp", "AXTitleUIElement", "AXSelected"]
  private static let popups: Set<String> = ["AXMenu", "AXPopover", "AXSheet"]
  private static let scrolling: Set<String> = ["AXScrollArea", "AXWebArea"]
  private static let alwaysPress: Set<String> = ["AXButton", "AXLink", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXMenuItem",
                                                 "AXMenuButton", "AXMenuBarItem", "AXDisclosureTriangle", "AXRow", "AXComboBox"]
  private static let skipped: Set<String> = ["AXScrollBar", "AXSplitter", "AXColumn", "AXValueIndicator", "AXMenuBar"]

  var nodes: [Node] = [], els: [AXUIElement] = []
  var complete = true
  private(set) var hung = false
  private(set) var cut = Set<Int>()   // nodes with something below them that was not read
  var sawPage = false
  private var index: [AXKey: Int] = [:]
  private var titleOf: [(Int, AXUIElement)] = []
  private let end: Double, maxNodes: Int
  private let screens = activeDisplays().map(\.frame)

  init(maxNodes: Int, budget: Double) { self.maxNodes = maxNodes; end = monotonic() + budget }

  func walk(_ roots: [AXUIElement], clip: CGRect = .infinite) -> [Int] {
    var rootIDs: [Int] = []
    var q: [(AXUIElement, Int, CGRect)] = roots.map { ($0, -1, clip) }   // breadth first: the top matters most
    var i = 0
    func markCut(_ from: Int) {
      complete = false
      var p = from
      while p >= 0, cut.insert(p).inserted { p = nodes[p].parent }
    }
    while i < q.count {
      guard nodes.count < maxNodes, monotonic() < end else { complete = false; break }
      let (el, parent, clip) = q[i]
      i += 1
      if index[AXKey(el: el)] != nil { continue }
      var raw: CFArray?
      let err = AXUIElementCopyMultipleAttributeValues(el, Walker.attrs as CFArray, AXCopyMultipleAttributeOptions(rawValue: 0), &raw)
      if err == .cannotComplete { hung = true; complete = false; i -= 1; break }   // the app hangs; keep what we have
      guard err == .success, let v = raw as? [AnyObject], v.count == Walker.attrs.count else {
        if parent < 0 { complete = false }
        continue
      }
      func s(_ k: Int) -> String { AX.text(v[k]) }   // failed slots are AXValues
      var n = Node()
      n.role = s(0); n.sub = s(1)
      if Walker.skipped.contains(n.role) { continue }
      n.title = s(2); n.desc = s(3); n.placeholder = s(10); n.help = s(11)
      n.enabled = v[7] as? Bool ?? true; n.focused = v[8] as? Bool ?? false; n.selected = v[13] as? Bool ?? false
      n.parent = parent
      if AX.timedOut(v[0]) || AX.timedOut(v[9]) { markCut(parent); complete = false }

      let isPopup = Walker.popups.contains(n.role)
      n.clip = isPopup ? .infinite : clip   // popups are separate windows and may reach outside their parent
      let full = AX.point(v[5]).flatMap { p in AX.size(v[6]).flatMap { saneRect(p, $0) } }
      let hasArea = (full?.width ?? 0) >= 1 && (full?.height ?? 0) >= 1
      if n.role == "AXMenu" {
        // Closed menus are in the tree as well, without a size or below an unselected item.
        guard hasArea, visiblePart(full!, clip: .infinite, screens: screens) != nil else { continue }
        if parent >= 0, ["AXMenuItem", "AXMenuBarItem"].contains(nodes[parent].role), !nodes[parent].selected { continue }
      }
      if let full, hasArea {
        let vis = n.clip.isInfinite ? full : full.intersection(n.clip)
        if vis.isNull || vis.width < 1 || vis.height < 1 { continue }   // scrolled out of view
        n.frame = visiblePart(vis, clip: .infinite, screens: screens) ?? .null
      }
      var below = n.clip
      if Walker.scrolling.contains(n.role), hasArea { below = n.clip.isInfinite ? full! : n.clip.intersection(full!) }

      var kids = v[9] as? [AXUIElement] ?? []
      if n.role == "AXWebArea", !kids.isEmpty { sawPage = true }
      if kids.count > 60 {   // a long list: ask only for what is showing
        let a = ["AXTable", "AXOutline"].contains(n.role) ? "AXVisibleRows" : "AXVisibleChildren"
        let seen = AX.elements(el, a)
        if !seen.isEmpty { kids = [AX.element(el, "AXHeader")].compactMap { $0 } + seen }
      }
      if n.secure { kids = [] }

      if ["AXTextField", "AXTextArea", "AXComboBox"].contains(n.role) || n.sub == "AXSearchField" {
        n.editable = n.enabled && (n.secure || AX.settable(el, "AXValue"))
      }
      if !n.secure {
        n.value = AX.value(v[4]) { n.role == "AXTextArea" && !n.editable ? AX.range(AX.get(el, "AXVisibleCharacterRange")) : nil }
      }
      if Walker.alwaysPress.contains(n.role) { n.pressable = true }
      else if !n.frame.isNull, n.role == "AXImage" || n.role == "AXCell" || (n.role == "AXGroup" && kids.count < 12) {
        n.pressable = AX.hasPress(el)
      }
      if let t = AX.asElement(v[12]) { titleOf.append((nodes.count, t)) }

      let id = nodes.count
      index[AXKey(el: el)] = id
      nodes.append(n); els.append(el)
      if parent >= 0 { nodes[parent].children.append(id) } else { rootIDs.append(id) }
      for k in kids { q.append((k, id, below)) }
    }
    for (_, parent, _) in q.dropFirst(i) { markCut(parent) }
    for (i, t) in titleOf where nodes[i].title.isEmpty && nodes[i].desc.isEmpty {
      if let k = index[AXKey(el: t)] { nodes[i].titleText = nodes[k].value.isEmpty ? nodes[k].title : nodes[k].value }
      else if monotonic() < end {
        let s = AX.get(t, "AXValue").map { AX.value($0) { nil } } ?? ""
        nodes[i].titleText = s.isEmpty ? AX.string(t, "AXTitle") : s
      }
    }
    return rootIDs
  }

  /// Menus that are open right now: from the menu bar, and any popup window by hit test.
  static func openMenus(_ app: AXUIElement, _ pid: pid_t, _ look: Lookup) -> [AXUIElement] {
    var out: [AXUIElement] = []
    if let bar = look.element(app, "AXMenuBar") {
      for item in look.elements(bar, "AXSelectedChildren") { out += look.elements(item, "AXChildren").prefix(1) }
    }
    if look.hung { return out }
    let popupLevel = Int(CGWindowLevelForKey(.popUpMenuWindow))
    for w in windowsOnScreen(pid) where w.layer == popupLevel {
      var e = AX.at(CGPoint(x: w.frame.midX, y: w.frame.midY))
      for _ in 0..<12 {
        guard let c = e, AX.pid(c) == pid else { break }
        if AX.string(c, "AXRole") == "AXMenu" {
          if !out.contains(where: { CFEqual($0, c) }) { out.append(c) }
          break
        }
        e = AX.element(c, "AXParent")
      }
    }
    return out
  }
}

func observe(_ a: Args) throws -> JSON {
  try Grants.require(Grants.ax, "ax")
  let maxNodes = try a.int("max_nodes", default: 1500, in: 1...20_000)
  let budget = Double(try a.int("budget_ms", default: 400, in: 10...10_000)) / 1000
  guard let app = frontApp() else { throw Fail("no_app", "no app is in front") }
  let pid = app.processIdentifier
  let ax = AXUIElementCreateApplication(pid)
  let chromium = WebWake.shared.isChromium(app)
  if chromium { WebWake.shared.ask(app, treeMissing: false) }

  let w = Walker(maxNodes: maxNodes, budget: budget)
  let look = Lookup()
  let win = AX.focusedWindow(ax, look)
  let noWindow = win == nil && look.failed
  var roots = Walker.openMenus(ax, pid, look)
  if let win { roots.append(win) } else { roots += look.elements(ax, "AXChildren") }   // e.g. the Finder desktop
  let ids = w.walk(roots)
  if look.hung || noWindow { w.complete = false }   // it did not answer, which is not the same as being empty
  if chromium, w.sawPage { WebWake.shared.sawPage(app) }
  if chromium, win != nil, !w.sawPage {   // only the browser frame so far: the client should use pixels
    w.complete = false
    WebWake.shared.ask(app, treeMissing: true)
  }

  let snap = Snapshot(pid: pid)
  let list = ElementList.build(w.nodes, roots: ids)
  snap.refs = list.map { e in
    .init(el: w.els[e.node], node: w.nodes[e.node],
          inner: ElementList.knownByChildren(w.nodes[e.node]) ? ElementList.innerParts(w.nodes, e.node, limit: 4000) : nil,
          cut: w.cut.contains(e.node))
  }
  Snapshot.latest.with { $0 = snap }
  let elements: [JSON] = list.enumerated().map { i, e in
    let n = w.nodes[e.node]
    return ["el": i + 1, "role": e.role, "label": e.label, "value": e.value, "frame": wire(n.frame), "enabled": n.enabled,
            "focused": n.focused, "pressable": n.pressable, "editable": n.editable, "secure": n.secure]
  }
  let frame = win.flatMap(AX.frame) ?? windowsOnScreen(pid).first { $0.layer == 0 }?.frame ?? .zero
  var scroll: JSON = [:]   // where the largest scrolling area stands, when it says
  let areas = w.nodes.indices.filter { w.nodes[$0].role == "AXScrollArea" && !w.nodes[$0].frame.isNull }
  let big = areas.max(by: { w.nodes[$0].frame.width * w.nodes[$0].frame.height < w.nodes[$1].frame.width * w.nodes[$1].frame.height })
  if let big { scroll["scroll_frame"] = wire(w.nodes[big].frame) }
  if !look.hung, !w.hung, let big, let bar = look.element(w.els[big], "AXVerticalScrollBar"), let at = look.get(bar, "AXValue") as? Double, at.isFinite {
    scroll["more_above"] = at > 0.005
    scroll["more_below"] = at < 0.995
  }
  return scroll.merging(["snapshot": snap.id, "app": app.localizedName ?? "", "bundle": app.bundleIdentifier ?? "", "pid": Int(pid),
          "window": win.map { AX.string($0, "AXTitle") } ?? "", "frame": wire(frame), "complete": w.complete,
          "secure_input": onMain { IsSecureEventInputEnabled() }, "elements": elements]) { a, _ in a }
}
