import Foundation
import CoreGraphics

/// One node of a walked tree, free of AX types so that the list building can be tested.
struct Node {
  var role = "", sub = "", title = "", desc = "", value = "", placeholder = "", help = "", titleText = ""
  var frame = CGRect.null          // the visible part
  var clip = CGRect.infinite
  var enabled = true, focused = false, selected = false
  var pressable = false, editable = false
  var parent = -1
  var children: [Int] = []
  var secure: Bool { sub == "AXSecureTextField" }
}

struct Element {
  var node: Int
  var role: String, label: String, value: String
}

/// Turns the raw tree into a short list in reading order for a small language model.
enum ElementList {
  static let textRoles: Set<String> = ["AXStaticText", "AXHeading", "AXImage"]
  static let absorbing: Set<String> = ["AXButton", "AXLink", "AXMenuItem", "AXCheckBox", "AXRadioButton", "AXPopUpButton",
                                       "AXMenuButton", "AXRow", "AXMenuBarItem", "AXDisclosureTriangle"]
  static let weak: Set<String> = ["AXCell", "AXGroup", "AXImage", "AXStaticText", "AXHeading"]
  static let subroleNames = ["AXCloseButton": "Close window", "AXMinimizeButton": "Minimize window",
                             "AXZoomButton": "Zoom window", "AXFullScreenButton": "Full screen",
                             "AXToolbarButton": "Toolbar", "AXSearchField": "Search", "AXSecureTextField": "Password"]
  static let roleNames = ["AXStaticText": "text", "AXTextField": "textfield", "AXTextArea": "textarea",
                          "AXCheckBox": "checkbox", "AXRadioButton": "radio", "AXPopUpButton": "popup",
                          "AXComboBox": "combobox", "AXMenuItem": "menuitem", "AXMenuButton": "menubutton",
                          "AXMenuBarItem": "menubaritem", "AXDisclosureTriangle": "disclosure"]

  static func roleName(_ n: Node) -> String {
    switch n.sub {
    case "AXTabButton": return "tab"
    case "AXSwitch", "AXToggle": return "switch"
    case "AXSearchField": return "searchfield"
    default: return roleNames[n.role] ?? n.role.replacingOccurrences(of: "AX", with: "").lowercased()
    }
  }
  static func clean(_ s: String, _ max: Int) -> String {
    let t = s.split(whereSeparator: { $0.isWhitespace || $0 == "\u{FFFC}" || $0 == "\u{200B}" }).joined(separator: " ")
    return t.count > max ? t.prefix(max - 1) + "…" : t
  }
  static func norm(_ s: String) -> String { clean(s, 400).lowercased() }

  static func ownLabel(_ n: Node) -> String {
    let all = n.role == "AXStaticText" ? [n.value, n.title, n.desc]
      : [n.title, n.desc, n.titleText, n.placeholder, n.help, subroleNames[n.sub] ?? ""]
    return clean(all.first { !clean($0, 2).isEmpty } ?? "", n.role == "AXStaticText" ? 240 : 120)
  }
  static func value(_ n: Node, label: String) -> String {
    if n.secure { return "" }
    switch n.role {
    case "AXCheckBox": return n.value == "1" ? "on" : n.value == "2" ? "mixed" : "off"
    case "AXRadioButton": return n.value == "1" || n.selected ? "selected" : ""
    case "AXStaticText", "AXHeading", "AXImage", "AXLink", "AXButton": return ""
    case "AXRow", "AXCell", "AXMenuItem": return n.selected ? "selected" : ""
    case "AXTextArea" where n.value.count > 300:
      return clean(String(n.value.prefix(100)), 100) + " … " + clean(String(n.value.suffix(200)), 200)
    default:
      let v = clean(n.value, 200)
      return norm(v) == norm(label) && !n.editable ? "" : v
    }
  }

  /// The texts below a node in reading order, until `limit` characters are reached.
  static func innerParts(_ nodes: [Node], _ i: Int, limit: Int) -> [String] {
    var parts: [String] = [], stack = Array(nodes[i].children.reversed()), seen = Set<String>(), length = 0
    while let k = stack.popLast(), length < limit {
      let n = nodes[k]
      if n.secure || n.role == "AXMenu" { continue }
      let isText = textRoles.contains(n.role) || (n.role == "AXTextField" && !n.editable)
      let t = isText ? (n.role == "AXTextField" ? clean(n.value, 240) : ownLabel(n)) : ""
      if !t.isEmpty {
        if seen.insert(norm(t)).inserted { parts.append(t); length += t.count }
        continue
      }
      stack += n.children.reversed()
    }
    return parts
  }

  // Is this still the element that the client saw? Lists reuse their rows for other content.
  static func knownByChildren(_ n: Node) -> Bool {
    n.role == "AXRow" || n.role == "AXCell"
      || (ownLabel(n).isEmpty && !n.editable && !n.secure && n.role != "AXTextField" && n.role != "AXTextArea")
  }
  static func same(_ a: Node, _ b: Node) -> Bool {
    guard a.role == b.role, a.sub == b.sub, a.title == b.title, a.desc == b.desc else { return false }
    if a.role == "AXStaticText" || (a.role == "AXTextField" && !a.editable) { return a.value == b.value }
    guard a.title.isEmpty, a.desc.isEmpty else { return true }
    if !a.titleText.isEmpty { return a.titleText == b.titleText }
    return a.placeholder.isEmpty ? a.help == b.help : true   // some placeholders change all the time
  }
  /// With a walk that was cut short, what it did read must still agree.
  static func sameInner(_ a: [String], cut aCut: Bool, _ b: [String], cut bCut: Bool) -> Bool {
    if a == b { return true }
    let x = Set(a), y = Set(b)
    return (aCut && x.isSubset(of: y)) || (bCut && !y.isEmpty && y.isSubset(of: x))
  }

  static func build(_ nodes: [Node], roots: [Int]) -> [Element] {
    var order: [Int] = [], stack = Array(roots.reversed())
    while let i = stack.popLast() { order.append(i); stack += nodes[i].children.reversed() }

    func inside(_ i: Int, _ test: (Node) -> Bool) -> Int? {   // nearest ancestor that passes
      var p = nodes[i].parent
      while p >= 0 { if test(nodes[p]) { return p }; p = nodes[p].parent }
      return nil
    }
    var whole: [Int: Set<String>] = [:]   // the child texts that a label holds in full
    func innerText(_ i: Int) -> String {
      let parts = innerParts(nodes, i, limit: 160)
      let all = parts.joined(separator: " "), room = all.count > 160 ? 159 : 160
      var fit = Set<String>(), length = -1
      for p in parts {
        length += p.count + 1
        if length <= room { fit.insert(norm(p)) }
      }
      whole[i] = fit
      return clean(all, 160)
    }

    var label: [Int: String] = [:]
    var fromValue = Set<Int>()
    var keep: [Int] = []
    for i in order {
      let n = nodes[i]
      guard !n.frame.isNull, n.frame.width >= 2, n.frame.height >= 2 else { continue }
      let row = inside(i) { $0.role == "AXRow" }
      if n.role == "AXCell", row != nil { continue }
      let field = n.role == "AXTextField" || n.role == "AXTextArea"
      let interactive = n.pressable || n.editable || n.secure || n.role == "AXSlider" || n.role == "AXIncrementor"
      guard interactive || field || textRoles.contains(n.role) else { continue }
      var l = ownLabel(n)
      if l.isEmpty, field, !n.editable, !n.secure {   // the newest lines of a log, not the oldest
        l = n.value.count > 300 && n.role == "AXTextArea" ? "…" + clean(String(n.value.suffix(239)), 239) : clean(n.value, 240)
        fromValue.insert(i)
      }
      if l.isEmpty, n.pressable || n.role == "AXHeading" { l = innerText(i) }
      if l.isEmpty, !interactive { continue }
      if l.isEmpty, n.role == "AXGroup" || n.role == "AXImage" || n.role == "AXCell" { continue }
      if n.role == "AXRow", whole[i] == nil { whole[i] = [norm(l)] }   // named by its title, so it holds no child text
      label[i] = l
      keep.append(i)
    }

    func plain(_ n: Node) -> Bool { !n.pressable && !n.editable && !n.secure }
    var drop = Set<Int>()
    let kept = Set(keep)
    for i in keep {
      let n = nodes[i], l = norm(label[i]!)
      var p = n.parent
      while p >= 0 {
        if kept.contains(p), !drop.contains(p) {
          let a = nodes[p], same = norm(label[p]!) == l
          // Text that did not fit into the label stays in the list as an element of its own.
          let held = whole[p].map { w in w.contains(l) || whole[i].map { !$0.isEmpty && $0.isSubset(of: w) } ?? false }
          if plain(n), held ?? (absorbing.contains(a.role) || norm(label[p]!).contains(l)) { drop.insert(i); break }
          if same, weak.contains(a.role), !weak.contains(n.role) { drop.insert(p) }        // group around a button
          else if same, a.pressable, n.pressable { drop.insert(i); break }                  // cell inside a button
        }
        p = nodes[p].parent
      }
    }
    // A text next to a control that already carries the same words, such as a field's caption.
    var labelsByParent: [Int: Set<String>] = [:]
    for i in keep where !plain(nodes[i]) && !drop.contains(i) { labelsByParent[nodes[i].parent, default: []].insert(norm(label[i]!)) }
    for i in keep where plain(nodes[i]) && labelsByParent[nodes[i].parent]?.contains(norm(label[i]!)) == true { drop.insert(i) }

    return keep.filter { !drop.contains($0) }.map {
      Element(node: $0, role: nodes[$0].secure ? "password" : roleName(nodes[$0]), label: label[$0]!,
              value: fromValue.contains($0) ? "" : value(nodes[$0], label: label[$0]!))
    }
  }
}
