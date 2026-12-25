import Foundation

/// Matches spoken app names ("ghosti", "chrome", "vs code") to real ones.
enum Fuzzy {
  static let aliases: [String: String] = [
    "vscode": "visualstudiocode", "systempreferences": "systemsettings", "preferences": "systemsettings",
    "settings": "systemsettings", "word": "microsoftword", "excel": "microsoftexcel", "powerpoint": "microsoftpowerpoint",
    "imessage": "messages", "texts": "messages", "itunes": "music", "applemusic": "music", "email": "mail",
  ]
  static func words(_ s: String) -> [String] {
    s.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "en_US"))
      .split { !$0.isLetter && !$0.isNumber }.map(String.init)
  }
  static func distance(_ a: [Character], _ b: [Character]) -> Int {
    if a.isEmpty || b.isEmpty { return max(a.count, b.count) }
    var row = Array(0...b.count)
    for i in 1...a.count {
      var diag = row[0]
      row[0] = i
      for j in 1...b.count {
        let t = row[j]
        row[j] = min(row[j] + 1, row[j - 1] + 1, diag + (a[i - 1] == b[j - 1] ? 0 : 1))
        diag = t
      }
    }
    return row[b.count]
  }
  static func squeeze(_ s: String) -> [Character] {   // double letters are inaudible
    s.reduce(into: []) { if $0.last != $1 { $0.append($1) } }
  }
  /// "vscode" = v + s + code: one non-empty prefix of every word, in order.
  static func isAbbreviation(_ q: Substring, _ w: ArraySlice<String>) -> Bool {
    guard let first = w.first else { return q.isEmpty }
    var n = zip(q, first).prefix { $0 == $1 }.count
    while n > 0 {
      if isAbbreviation(q.dropFirst(n), w.dropFirst()) { return true }
      n -= 1
    }
    return false
  }
  static func score(_ query: String, _ name: String) -> Double {
    var q = words(query)
    let n = words(name)
    if q.count > 1, q.first == "the" { q.removeFirst() }
    if q.count > 1, ["app", "application", "browser"].contains(q.last!), n.last != q.last { q.removeLast() }
    let qj = q.joined(), nj = n.joined()
    guard !qj.isEmpty, !nj.isEmpty else { return 0 }
    if qj == nj { return 1 }
    if aliases[qj] == nj { return 0.99 }
    if q.allSatisfy(n.contains) { return 0.9 - 0.02 * Double(n.count - q.count) }
    if qj.count >= 3, nj.hasPrefix(qj) { return 0.85 }
    if n.count > 1, isAbbreviation(Substring(qj), n[...]) { return 0.82 }
    if n.allSatisfy(q.contains) { return 0.8 }
    let a = squeeze(qj), b = squeeze(nj)
    let sim = 1 - Double(distance(a, b)) / Double(max(a.count, b.count))
    return sim >= 0.7 ? 0.8 * sim : 0
  }
  static func best(_ query: String, _ names: [String], running: Set<String> = []) -> String? {
    var top: (String, Double)?
    for n in names {
      let raw = score(query, n)
      guard raw > 0 else { continue }
      let s = raw + (running.contains(n) ? 0.005 : 0)
      if top == nil || s > top!.1 { top = (n, s) }
    }
    return top?.0
  }
  /// For menu titles: "Export..." and "export…" are the same item.
  static func menuKey(_ s: String) -> String {
    s.replacingOccurrences(of: "…", with: "").replacingOccurrences(of: "...", with: "")
      .trimmingCharacters(in: .whitespaces).lowercased()
  }
}
