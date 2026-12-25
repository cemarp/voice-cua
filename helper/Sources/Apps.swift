import AppKit

enum Apps {
  static let cache = Locked<(at: Double, apps: [String: URL])?>(nil)

  static func installed() -> [String: URL] {
    if let c = cache.with({ $0 }), monotonic() - c.at < 60 { return c.apps }
    let fm = FileManager.default
    var out: [String: URL] = ["Finder": URL(fileURLWithPath: "/System/Library/CoreServices/Finder.app")]
    func scan(_ dir: String, _ depth: Int) {
      for n in (try? fm.contentsOfDirectory(atPath: dir)) ?? [] where !n.hasPrefix(".") {
        let p = dir + "/" + n
        if n.hasSuffix(".app") {
          let name = String(n.dropLast(4))
          if out[name] == nil { out[name] = URL(fileURLWithPath: p) }
        } else if depth > 0, (n as NSString).pathExtension.isEmpty { scan(p, depth - 1) }
      }
    }
    scan("/Applications", 1)
    scan(NSHomeDirectory() + "/Applications", 1)
    scan("/System/Applications", 1)
    out["VoiceCUA"] = nil
    cache.with { $0 = (monotonic(), out) }
    return out
  }
  static func running() -> [String: NSRunningApplication] {
    let list = onMain { NSWorkspace.shared.runningApplications }
    return Dictionary(list.filter { $0.activationPolicy == .regular && !$0.isTerminated }.compactMap { a in
      a.localizedName.map { ($0, a) }
    }, uniquingKeysWith: { a, _ in a })
  }

  static func open(_ name: String, check: () throws -> Void) throws -> JSON {
    let run = running(), inst = installed()
    guard let hit = Fuzzy.best(name, Array(Set(run.keys).union(inst.keys)).sorted(), running: Set(run.keys)) else {
      throw Fail("not_found", "no app like \(name)")
    }
    guard let url = run[hit]?.bundleURL ?? inst[hit] else { throw Fail("not_found", hit) }
    try check()
    let cfg = NSWorkspace.OpenConfiguration()
    cfg.activates = true
    guard let r = blocking(timeout: 10, { try await NSWorkspace.shared.openApplication(at: url, configuration: cfg).processIdentifier }) else {
      throw Fail("timeout", "\(hit) did not open within 10 s")
    }
    let pid: pid_t
    do { pid = try r.get() } catch { throw Fail("failed", error.localizedDescription) }
    for _ in 0..<40 where !stopState.stopped && frontApp()?.processIdentifier != pid { usleep(50_000) }   // up to 2 s
    return ["app": hit, "pid": Int(pid), "front": frontApp()?.processIdentifier == pid]
  }
  static func webURL(_ s: String) throws -> URL {
    guard let u = URL(string: s.trimmingCharacters(in: .whitespacesAndNewlines)),
          ["http", "https"].contains(u.scheme?.lowercased() ?? ""), u.host()?.isEmpty == false else {
      throw Fail("bad_request", "only http and https addresses can be opened")
    }
    return u
  }
}
