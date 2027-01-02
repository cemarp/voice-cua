import AppKit
import Foundation

/// Newline-delimited JSON over a private Unix socket, for one client.
final class Server: @unchecked Sendable {
  private let dir: String, token: String
  private var client: Int32 = -1
  private let out = DispatchQueue(label: "out")           // all writes, so lines never mix
  private let act = DispatchQueue(label: "act", qos: .userInitiated)
  private let look = DispatchQueue(label: "look", qos: .userInitiated)
  private let shots = DispatchQueue(label: "shots", qos: .userInitiated)
  private let misc = DispatchQueue(label: "misc", qos: .userInitiated)
  private let greeted = Locked(false)
  private static let maxLine = 4 << 20

  init(dir: String) throws {
    func bad(_ s: String) -> Fail { Fail("setup", s) }
    var st = stat()
    guard lstat(dir, &st) == 0, st.st_mode & S_IFMT == S_IFDIR else { throw bad("\(dir) is not a directory") }
    guard st.st_uid == getuid(), st.st_mode & 0o077 == 0 else { throw bad("\(dir) must be yours with mode 0700") }
    let t = dir + "/token"
    guard lstat(t, &st) == 0, st.st_mode & S_IFMT == S_IFREG, st.st_uid == getuid(), st.st_mode & 0o077 == 0 else {
      throw bad("\(t) must be your file with mode 0600")
    }
    let s = try String(contentsOfFile: t, encoding: .utf8).trimmingCharacters(in: .whitespacesAndNewlines)
    guard s.count >= 16 else { throw bad("the token is too short (16 characters at least)") }
    self.dir = dir; token = s
  }

  func start() throws {
    let path = dir + "/s"
    let l = socket(AF_UNIX, SOCK_STREAM, 0)
    guard l >= 0 else { throw Fail("setup", "socket: \(String(cString: strerror(errno)))") }
    var addr = sockaddr_un()
    addr.sun_family = sa_family_t(AF_UNIX)
    let bytes = Array(path.utf8) + [0]
    guard bytes.count <= MemoryLayout.size(ofValue: addr.sun_path) else { throw Fail("setup", "the socket path is too long") }
    withUnsafeMutableBytes(of: &addr.sun_path) { $0.copyBytes(from: bytes) }
    var st = stat()
    if lstat(path, &st) == 0 {
      guard st.st_mode & S_IFMT == S_IFSOCK else { throw Fail("setup", "\(path) exists and is no socket") }
      unlink(path)
    }
    let old = umask(0o177)
    let r = withUnsafePointer(to: &addr) {
      $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(l, $0, socklen_t(MemoryLayout<sockaddr_un>.size)) }
    }
    umask(old)
    guard r == 0, chmod(path, 0o600) == 0, listen(l, 4) == 0 else { throw Fail("setup", "bind: \(String(cString: strerror(errno)))") }

    DispatchQueue.global().asyncAfter(deadline: .now() + 20) { [self] in
      if !greeted.with({ $0 }) { log("no client said hello within 20 s"); quit() }
    }
    let t = Thread { [self] in acceptLoop(l) }
    t.name = "server"
    t.start()
  }

  private func log(_ s: String) { FileHandle.standardError.write(Data("VoiceCUA: \(s)\n".utf8)) }
  private func quit() -> Never {
    stopState.halt()
    // Let an action finish its last "up" event; each check now fails, so this is quick.
    _ = act.sync(timeout: 0.5)
    unlink(dir + "/s")
    exit(0)
  }

  private func acceptLoop(_ l: Int32) {
    while true {
      let c = accept(l, nil, nil)
      if c < 0 { if errno == EINTR || errno == ECONNABORTED { continue }; log("accept failed"); quit() }
      var uid: uid_t = 0, gid: gid_t = 0, one: Int32 = 1
      guard getpeereid(c, &uid, &gid) == 0, uid == getuid() else { close(c); continue }
      setsockopt(c, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
      setTimeout(c, SO_RCVTIMEO, 5)    // for the hello only
      setTimeout(c, SO_SNDTIMEO, 10)   // a client that stops reading is gone
      var reader = LineReader(fd: c, limit: Server.maxLine)
      guard let first = reader.next(), let id = hello(first) else { close(c); continue }
      setTimeout(c, SO_RCVTIMEO, 0)
      greeted.with { $0 = true }
      close(l)
      client = c
      reply(id, ["version": 1])
      Events.sink.with { $0 = { [self] e in send(e) } }
      TakeoverTap.shared.startWatching()
      SpeechController.shared.warmUp()
      while let line = reader.next() { handle(line) }
      quit()
    }
  }
  private func setTimeout(_ fd: Int32, _ what: Int32, _ s: Int) {
    var tv = timeval(tv_sec: s, tv_usec: 0)
    setsockopt(fd, SOL_SOCKET, what, &tv, socklen_t(MemoryLayout<timeval>.size))
  }
  private func hello(_ line: Data) -> Any? {
    guard let r = try? parseRequest(line), r["op"] as? String == "hello", let t = r["token"] as? String,
          sameToken(t, token) else { return nil }
    return r["id"] ?? NSNull()
  }

  private func send(_ o: JSON) {
    out.async { [self] in
      let d = encodeLine(o)
      let ok = d.withUnsafeBytes { p -> Bool in
        var n = 0
        while n < p.count {
          let w = write(client, p.baseAddress! + n, p.count - n)
          if w < 0 { if errno == EINTR { continue }; return false }
          n += w
        }
        return true
      }
      if !ok { shutdown(client, SHUT_RDWR) }   // the reader then sees the end and quits
    }
  }
  private func reply(_ id: Any, _ body: JSON) { send(body.merging(["id": id, "ok": true]) { a, _ in a }) }
  private func reply(_ id: Any, _ f: Fail) { send(["id": id, "ok": false, "error": f.code, "detail": f.detail]) }

  private func answer(_ id: Any, _ f: () throws -> JSON) {
    do { reply(id, try f()) } catch let e as Fail { reply(id, e) } catch { reply(id, Fail("failed", error.localizedDescription)) }
  }

  private func handle(_ line: Data) {
    let req: JSON
    do { req = try parseRequest(line) } catch { return reply(NSNull(), error as? Fail ?? Fail("bad_request")) }
    let id = req["id"] ?? NSNull(), op = req["op"] as! String, a = Args(raw: req)
    switch op {
    // These answer at once, on the reading thread.
    case "hello": reply(id, Fail("bad_request", "hello was already said"))
    case "perm": answer(id) { Grants.status() }
    case "perm_request": answer(id) { try Grants.request(try a.string("which")); return Grants.status() }
    case "arm":
      answer(id) {
        guard TakeoverTap.shared.refresh() else { throw Fail("no_tap", Grants.ax ? "the takeover tap is not live" : "Accessibility is not granted") }
        TakeoverTap.shared.resetMovement()
        return ["epoch": stopState.arm(), "secure_input": Grants.secureInput]
      }
    case "halt": stopState.halt(); reply(id, [:])
    case "hud":
      answer(id) {
        try Overlay.set(state: try a.string("state"), text: a.raw["text"] as? String ?? "", highlight: try a.rect("highlight"))
        return [:]
      }
    case "listen_start": answer(id) { try Grants.require(Grants.mic, "mic"); SpeechController.shared.pushToTalk(true); return [:] }
    case "listen_stop": answer(id) { SpeechController.shared.pushToTalk(false); return [:] }
    case "listen_mode":
      answer(id) {
        let m = try a.string("mode")
        guard m == "ptt" || m == "open" else { throw Fail("bad_request", "mode must be ptt or open") }
        if m == "open" { try Grants.require(Grants.mic, "mic") }
        SpeechController.shared.setOpen(m == "open")
        return [:]
      }
    // Reading the screen may overlap with acting; each kind has its own queue.
    case "observe": look.async { [self] in answer(id) { try observe(a) } }
    case "shot":
      shots.async { [self] in
        answer(id) {
          try Grants.require(Grants.screen, "screen")
          let scope = a.raw["scope"] as? String ?? "window", side = try a.int("max_side", default: 1280, in: 16...8192)
          guard scope == "window" || scope == "display" else { throw Fail("bad_request", "scope must be window or display") }
          let s = try Capture.shared.shot(window: frontWindowFrame(), wholeDisplay: scope == "display", maxSide: side)
          return ["jpeg": s.jpeg.base64EncodedString(), "frame": wire(s.frame), "width": s.width, "height": s.height]
        }
      }
    case "apps":
      misc.async { [self] in answer(id) { ["running": Apps.running().keys.sorted(), "installed": Apps.installed().keys.sorted()] } }
    case "transcribe_file":
      misc.async { [self] in
        answer(id) {
          let r = try transcribeFile(try a.string("path"))
          return ["text": r.text, "ms": r.ms]
        }
      }
    case "press", "click", "set_text", "type", "key", "scroll", "open_app", "open_url", "menu":
      act.async { [self] in answer(id) { try Actions.run(op, a) } }
    default: reply(id, Fail("unknown_op", op))
    }
  }
  private func frontWindowFrame() -> CGRect? {
    guard let pid = frontApp()?.processIdentifier else { return nil }
    if Grants.ax, let w = AX.focusedWindow(AXUIElementCreateApplication(pid)), let f = AX.frame(w) { return f }
    return windowsOnScreen(pid).first { $0.layer == 0 }?.frame
  }
}

extension DispatchQueue {
  /// Waits for the queue to drain, but not for ever.
  func sync(timeout: Double) -> Bool {
    let s = DispatchSemaphore(value: 0)
    async { s.signal() }
    return s.wait(timeout: .now() + timeout) == .success
  }
}

/// Splits a byte stream into lines. nil at the end, on an error, or if a line is too long.
struct LineReader {
  let read: (UnsafeMutableRawPointer, Int) -> Int
  let limit: Int
  private var buf = Data()
  private var scanned = 0
  init(limit: Int, read: @escaping (UnsafeMutableRawPointer, Int) -> Int) { self.limit = limit; self.read = read }
  init(fd: Int32, limit: Int) {
    self.init(limit: limit) { p, n in
      while true { let r = Darwin.read(fd, p, n); if r < 0, errno == EINTR { continue }; return r }
    }
  }
  mutating func next() -> Data? {
    var chunk = [UInt8](repeating: 0, count: 65536)
    while true {
      if let i = buf[(buf.startIndex + scanned)...].firstIndex(of: 10) {
        let line = Data(buf[buf.startIndex..<i])
        buf = Data(buf[(i + 1)...]); scanned = 0
        if line.allSatisfy({ $0 == 13 || $0 == 32 }) { continue }
        return line
      }
      scanned = buf.count
      guard buf.count < limit else { return nil }
      let n = chunk.withUnsafeMutableBytes { read($0.baseAddress!, 65536) }
      guard n > 0 else { return nil }
      buf.append(contentsOf: chunk[0..<n])
    }
  }
}
