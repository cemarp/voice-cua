import AppKit
import AVFoundation
import Carbon.HIToolbox

/// Checks that need no grant. Nothing here posts an event, captures or listens.
enum SelfTest {
  nonisolated(unsafe) private static var failed = 0
  nonisolated(unsafe) private static var passed = 0
  private static func ok(_ c: Bool, _ what: String) {
    if c { passed += 1 } else { failed += 1; print("FAIL \(what)") }
  }
  private static func eq<T: Equatable>(_ a: T, _ b: T, _ what: String) { ok(a == b, "\(what): got \(a), want \(b)") }
  private static func code(_ f: () throws -> Void) -> String {
    do { try f(); return "" } catch { return (error as? Fail)?.code ?? "\(error)" }
  }

  static func run() -> Bool {
    for (name, t) in [("protocol", proto), ("stop", stop), ("coordinates", coords), ("keys", keys), ("fuzzy", fuzzy),
                      ("vad", vad), ("takeover", takeover), ("input", input), ("elements", elements),
                      ("recycled", recycled), ("answers", answers), ("wake", wake)] {
      let f = failed, p = passed
      t()
      print("\(failed == f ? "ok  " : "FAIL") \(name) (\(passed - p) checks)")
    }
    print(failed == 0 ? "all \(passed) checks passed" : "\(failed) of \(passed + failed) checks failed")
    return failed == 0
  }

  private static func proto() {
    eq((try? parseRequest(Data(#"{"id":1,"op":"perm"}"#.utf8)))?["op"] as? String, "perm", "request")
    for bad in ["", "[]", "{}", "{\"op\":3}", "nope"] { eq(code { _ = try parseRequest(Data(bad.utf8)) }, "bad_request", "bad \(bad)") }
    let line = encodeLine(["id": 7, "ok": true, "text": "a\nb é"])
    eq(line.filter { $0 == 10 }.count, 1, "one newline per message")
    let a = Args(raw: ["x": 1.5, "b": true, "n": 3, "s": "t", "r": [1, 2, 3, 4], "epoch": 4])
    eq(try? a.number("x"), 1.5, "number")
    eq(code { _ = try a.number("b") }, "bad_request", "a bool is no number")
    eq(try? a.int("missing", default: 9, in: 0...10), 9, "default")
    eq(code { _ = try a.int("n", in: 0...2) }, "bad_request", "range")
    eq(try? a.rect("r"), CGRect(x: 1, y: 2, width: 3, height: 4), "rect")
    eq(try? a.epoch(), 4, "epoch")
    eq(code { _ = try Args(raw: [:]).epoch() }, "stale_epoch", "missing epoch")
    ok(sameToken("abc", "abc") && !sameToken("abc", "abd") && !sameToken("abc", "ab") && !sameToken("", ""), "token compare")
    // Lines cut and joined by the transport.
    var chunks = ["{\"a\"", ":1}\n{\"b\":2}\r\n\n{\"c\"", ":3}\npart"].map { Array($0.utf8) }
    var r = LineReader(limit: 1000) { p, _ in
      guard !chunks.isEmpty else { return 0 }
      let c = chunks.removeFirst()
      p.copyMemory(from: c, byteCount: c.count)
      return c.count
    }
    var got: [String] = []
    while let l = r.next() { got.append(String(decoding: l, as: UTF8.self)) }
    eq(got, ["{\"a\":1}", "{\"b\":2}\r", "{\"c\":3}"], "line reader")
    var endless = LineReader(limit: 200_000) { p, n in memset(p, 97, n); return n }
    ok(endless.next() == nil, "an endless line is refused")
    eq(code { _ = try Apps.webURL("file:///etc/passwd") }, "bad_request", "file url")
    eq(code { _ = try Apps.webURL("javascript:alert(1)") }, "bad_request", "javascript url")
    eq(code { _ = try Apps.webURL("https:///x") }, "bad_request", "no host")
    eq((try? Apps.webURL(" https://example.com/a?b=c "))?.absoluteString, "https://example.com/a?b=c", "https url")
  }

  private static func stop() {
    let s = StopState()
    ok(s.stopped, "starts stopped")
    eq(code { try s.check(0) }, "stopped", "epoch 0 cannot act")
    let e = s.arm()
    eq(e, 1, "first epoch")
    eq(code { try s.check(e) }, "", "armed")
    eq(code { try s.check(e + 1) }, "stale_epoch", "future epoch")
    ok(s.halt() && !s.halt(), "only the first halt reports")
    eq(code { try s.check(e) }, "stopped", "halted")
    let e2 = s.arm()
    eq(code { try s.check(e) }, "stale_epoch", "old epoch after a new arm")
    eq(code { try s.check(e2) }, "", "new epoch")
    let wins = Locked(0), epochs = Locked(Set<Int>())
    DispatchQueue.concurrentPerform(iterations: 64) { _ in if s.halt() { wins.with { $0 += 1 } } }
    eq(wins.with { $0 }, 1, "one winner among parallel halts")
    DispatchQueue.concurrentPerform(iterations: 1000) { _ in let v = s.arm(); epochs.with { _ = $0.insert(v) } }
    eq(epochs.with { $0.count }, 1000, "parallel arms get distinct epochs")
  }

  private static func coords() {
    let r = CGRect(x: 100, y: 50, width: 200, height: 30)
    eq(flipRect(r, mainHeight: 1000), CGRect(x: 100, y: 920, width: 200, height: 30), "flip")
    eq(flipRect(flipRect(r, mainHeight: 1000), mainHeight: 1000), r, "flip twice")
    eq(flipRect(CGRect(x: 0, y: -500, width: 10, height: 10), mainHeight: 1000).minY, 1490, "display above")
    eq(wire(CGRect(x: 0.6, y: 10.4, width: 10, height: 5)), [1, 10, 10, 5], "rounding")
    eq(wire(.null), [0, 0, 0, 0], "null rect")
    let big = CGFloat.greatestFiniteMagnitude
    for (r, want) in [(CGRect(x: 0, y: 0, width: big, height: 20), [0, 0, 1_000_000, 20]),
                      (CGRect(x: 5, y: 0, width: CGFloat.infinity, height: 20), [5, 0, 1_000_000, 20]),
                      (CGRect(x: 0, y: 0, width: CGFloat.nan, height: 20), [0, 0, 0, 0]),
                      (CGRect(x: big, y: 0, width: 10, height: 20), [0, 0, 0, 0]), (.infinite, [0, 0, 0, 0])] {
      eq(wire(r), want, "wild rect")
    }
    let screens = [CGRect(x: 0, y: 0, width: 1000, height: 800), CGRect(x: 1000, y: 0, width: 500, height: 800)]
    func part(_ r: CGRect, _ clip: CGRect = .infinite) -> CGRect? { visiblePart(r, clip: clip, screens: screens) }
    eq(part(CGRect(x: 1300, y: 10, width: 600, height: 20)), CGRect(x: 1300, y: 10, width: 200, height: 20), "off the right edge")
    eq(part(CGRect(x: 900, y: 10, width: 400, height: 20)), CGRect(x: 1000, y: 10, width: 300, height: 20), "across two displays")
    eq(part(CGRect(x: 0, y: 700, width: 100, height: 500), CGRect(x: 50, y: 0, width: 100, height: 900)),
       CGRect(x: 50, y: 700, width: 50, height: 100), "clipped and off the bottom")
    ok(part(CGRect(x: 2000, y: 0, width: 50, height: 50)) == nil && part(.null) == nil, "nowhere")
  }

  private static func keys() {
    func p(_ s: String) -> KeyStroke? { try? Keys.parse(s, layout: Keys.us) }
    func k(_ c: Int, _ f: CGEventFlags = []) -> KeyStroke { KeyStroke(code: CGKeyCode(c), flags: f) }
    eq(p("cmd+shift+s"), k(kVK_ANSI_S, [.maskCommand, .maskShift]), "cmd+shift+s")
    eq(p("return"), k(kVK_Return), "return")
    eq(p("Cmd + C"), k(kVK_ANSI_C, .maskCommand), "spaces and case")
    eq(p("cmd++"), k(kVK_ANSI_Equal, [.maskCommand, .maskShift]), "cmd++")
    eq(p("cmd+plus"), k(kVK_ANSI_Equal, [.maskCommand, .maskShift]), "cmd+plus")
    eq(p("cmd+-"), k(kVK_ANSI_Minus, .maskCommand), "cmd+-")
    eq(p("-"), k(kVK_ANSI_Minus), "-")
    eq(p("?"), k(kVK_ANSI_Slash, .maskShift), "?")
    eq(p("page_down"), k(kVK_PageDown), "page_down")
    eq(p("ctrl+opt+f5"), k(kVK_F5, [.maskControl, .maskAlternate]), "ctrl+opt+f5")
    eq(p("cmd+["), k(kVK_ANSI_LeftBracket, .maskCommand), "cmd+[")
    for bad in ["", "cmd+", "hyper+a", "cmd+nokey", "+a"] { ok(p(bad) == nil, "refuses '\(bad)'") }
    let now = Keys.currentLayout()
    ok(now.count > 30 && now["a"] != nil, "current layout has \(now.count) characters")
  }

  private static func fuzzy() {
    let apps = ["Safari", "Google Chrome", "Ghostty", "Visual Studio Code", "Xcode", "System Settings", "Mail", "Messages",
                "Notes", "Slack", "Finder", "Microsoft Word", "Photos", "Photo Booth", "Music", "Terminal", "TextEdit", "zoom.us"]
    for (q, want) in [("safari", "Safari"), ("chrome", "Google Chrome"), ("Ghosti", "Ghostty"), ("vs code", "Visual Studio Code"),
                      ("vscode", "Visual Studio Code"), ("system preferences", "System Settings"), ("the mail app", "Mail"),
                      ("photos", "Photos"), ("photo booth", "Photo Booth"), ("word", "Microsoft Word"), ("ex code", "Xcode"),
                      ("text edit", "TextEdit"), ("zoom", "zoom.us"), ("slak", "Slack"), ("Google Chrome browser", "Google Chrome")] {
      eq(Fuzzy.best(q, apps), want, "app \(q)")
    }
    for q in ["", "banana", "photoshop", "!!"] { eq(Fuzzy.best(q, apps), nil, "no app for '\(q)'") }
    eq(Fuzzy.menuKey("Export…"), Fuzzy.menuKey("export..."), "menu titles")
    eq(Fuzzy.distance(Array("kitten"), Array("sitting")), 3, "distance")
  }

  private static func vad() {
    var seed: UInt64 = 42
    func noise(_ s: Double, _ amp: Double) -> [Int16] {
      (0..<Int(s * 16000)).map { _ in
        seed = seed &* 6364136223846793005 &+ 1442695040888963407
        return Int16((Double(seed >> 33) / Double(1 << 30) - 1) * amp)
      }
    }
    func voice(_ s: Double, _ amp: Double) -> [Int16] {   // a 150 Hz buzz with a syllable every 250 ms
      (0..<Int(s * 16000)).map { i in
        let t = Double(i) / 16000, env = 0.15 + 0.85 * abs(sin(.pi * t * 4))
        return Int16(amp * env * (sin(2 * .pi * 150 * t) + 0.5 * sin(2 * .pi * 450 * t)) / 1.5)
      }
    }
    func run(_ s: [Int16], chunk: Int = 1000) -> [(Double, VAD.Event)] {
      var v = VAD(), out: [(Double, VAD.Event)] = [], i = 0
      while i < s.count {
        let e = min(s.count, i + chunk)
        out += v.process(Array(s[i..<e])).map { (Double(e) / 16000, $0) }
        i = e
      }
      return out
    }
    ok(run(noise(5, 60)).isEmpty, "a quiet room does not trigger")
    ok(run([Int16](repeating: 0, count: 80000)).isEmpty, "digital silence does not trigger")
    ok(run(noise(6, 1500)).isEmpty, "a loud steady fan does not trigger")
    for (bg, amp) in [(30.0, 3000.0), (300.0, 6000.0)] {
      let r = run(noise(1, bg) + zip(voice(2, amp), noise(2, bg)).map { $0 + $1 } + noise(1.5, bg))
      eq(r.count, 2, "one utterance over noise \(bg)")
      if r.count == 2 {
        eq(r[0].1, .start, "start"); ok(abs(r[0].0 - 1.15) < 0.15, "start time \(r[0].0)")
        ok(abs(r[1].0 - 3.7) < 0.2, "end time \(r[1].0)")
        if case .end(let q) = r[1].1 { ok(abs(q - 0.7) < 0.03, "silence \(q)") } else { ok(false, "ends by silence") }
      }
    }
    eq(run(noise(1, 30) + voice(1, 3000) + noise(0.4, 30) + voice(1, 3000) + noise(1, 30)).count, 2, "a 0.4 s pause does not split")
    eq(run(noise(1, 30) + voice(1, 3000) + noise(1, 30) + voice(1, 3000) + noise(1, 30)).count, 4, "a 1 s pause does")
    let long = run(noise(1, 30) + voice(22, 3000))
    ok(long.count >= 2 && long[1].1 == .capped && abs(long[1].0 - 21.1) < 0.3, "20 s cap")
    ok(run(noise(1, 30) + noise(0.04, 9000) + noise(1, 30)).isEmpty, "a click does not trigger")
    // The talk key is released in the middle of hands-free speech.
    for before in [0.5, 4.0, 12.0] {
      var v = VAD()
      eq(v.process(noise(1, 30) + voice(before, 3000)), [.start], "speech before the release")
      v.release()
      ok(!v.speaking, "released")
      eq(v.process(voice(0.5, 3000)), [.start], "speech goes on after \(before) s")
      var w = VAD()
      _ = w.process(noise(1, 30) + voice(before, 3000))
      w.release()
      eq(w.process(noise(3, 30)), [], "silence after the release")
    }
  }

  private static func takeover() {
    typealias S = TakeoverFilter.Sample
    var f = TakeoverFilter()
    eq(f.judge(S(type: .leftMouseDown, tag: eventTag)), .ignore, "own click")
    eq(f.judge(S(type: .keyDown, tag: eventTag, key: kVK_Escape)), .ignore, "own escape")
    eq(f.judge(S(type: .leftMouseDown)), .takeover("click"), "click")
    eq(f.judge(S(type: .scrollWheel)), .takeover("scroll"), "scroll")
    eq(f.judge(S(type: .scrollWheel, momentum: true)), .ignore, "coasting")
    eq(f.judge(S(type: .keyDown, key: 0)), .takeover("key"), "key")
    eq(f.judge(S(type: .keyDown, key: kVK_Space, flags: [.maskControl, .maskAlternate])), .ignore, "push-to-talk")
    eq(f.judge(S(type: .keyDown, key: kVK_Space, autorepeat: true)), .ignore, "push-to-talk repeat")
    eq(f.judge(S(type: .keyDown, key: kVK_Space)), .takeover("key"), "plain space")
    for i in 0..<20 { eq(f.judge(S(type: .mouseMoved, dx: 1, now: Double(i) * 0.1)), .ignore, "slow jitter \(i)") }
    f.resetMovement()
    eq(f.judge(S(type: .mouseMoved, dx: 5, now: 10)), .ignore, "5 points")
    eq(f.judge(S(type: .rightMouseDragged, dx: 0, dy: 2, now: 10.05)), .takeover("mouse"), "7 points in 50 ms")
    f.resetMovement()
    eq(f.judge(S(type: .mouseMoved, dx: 2, now: 10.06)), .ignore, "after a new arm")
    eq(f.judge(S(type: .keyDown, key: kVK_Escape, now: 20)), .takeover("key"), "first escape")
    eq(f.judge(S(type: .keyDown, key: kVK_Escape, autorepeat: true, now: 20.3)), .takeover("key"), "held escape")
    eq(f.judge(S(type: .keyDown, key: kVK_Escape, now: 20.6)), .escStop, "second escape")
    eq(f.judge(S(type: .keyDown, key: kVK_Escape, now: 20.9)), .takeover("key"), "third starts over")
    eq(f.judge(S(type: .keyDown, key: kVK_Escape, now: 22.5)), .takeover("key"), "too slow")
  }

  /// A fake sink takes the events, so nothing reaches the desktop.
  private static func input() {
    var events: [CGEvent] = [], stopAfter = Int.max, secure = false
    let i = Input { if events.count >= stopAfter { throw Fail("stopped") } }
    i.sink = { events.append($0) }
    i.pause = { _ in }
    i.secureInput = { secure }
    func types() -> [CGEventType] { events.map(\.type) }
    func reset(_ n: Int = .max) { events = []; stopAfter = n }

    ok((try? i.click(CGPoint(x: 5, y: 6), count: 2)) != nil, "double click")
    eq(types(), [.mouseMoved, .leftMouseDown, .leftMouseUp, .leftMouseDown, .leftMouseUp], "double click events")
    eq(events.map { $0.getIntegerValueField(.mouseEventClickState) }, [0, 1, 1, 2, 2], "click counts")
    ok(events.allSatisfy { $0.getIntegerValueField(.eventSourceUserData) == eventTag }, "all tagged")
    ok(events.allSatisfy { $0.location == CGPoint(x: 5, y: 6) }, "location")
    ok(events.allSatisfy { $0.flags.intersection([.maskControl, .maskAlternate, .maskCommand, .maskShift]).isEmpty }, "no modifiers")
    reset(2)
    eq(code { try i.click(.zero) }, "", "stop while the button is down")
    eq(types().last, .leftMouseUp, "the button is released after a stop")
    reset(1)
    eq(code { try i.click(.zero) }, "stopped", "stop before the button")
    eq(types(), [.mouseMoved], "nothing after the stop")
    reset()
    eq(code { try i.click(.zero, button: "wheel") }, "bad_request", "unknown button")

    eq(try? i.type("aé👩‍👩‍👧‍👦\r\nb\t"), 6, "typed characters")
    eq(events.count, 12, "one pair per character")
    eq(events.map { $0.getIntegerValueField(.keyboardEventKeycode) }.enumerated().filter { $0.offset % 2 == 0 }.map(\.element),
       [0, 0, 0, 36, 0, 48], "return and tab are real keys")
    var n = 0, buf = [UniChar](repeating: 0, count: 32)
    events[4].keyboardGetUnicodeString(maxStringLength: 32, actualStringLength: &n, unicodeString: &buf)
    eq(String(decoding: buf[0..<n], as: UTF16.self), "👩‍👩‍👧‍👦", "an emoji stays whole")
    reset(5)
    eq(code { try i.type("abcdef") }, "stopped", "stop inside a text")
    eq(events.count, 6, "the third key comes up, the fourth is never pressed")
    reset()
    i.sink = { events.append($0); if events.count == 4 { secure = true } }
    eq(code { try i.type("abcdef") }, "secure_input", "secure input comes on inside a text")
    eq(events.count, 4, "nothing typed after it")
    eq(code { try i.key(KeyStroke(code: 36, flags: [])) }, "secure_input", "no key either")
    secure = false; i.sink = { events.append($0) }
    i.focus = { .secure }
    reset()
    eq(code { try i.type("x") }, "secure_input", "a password field has the focus")
    eq(events.count, 0, "nothing typed")
    // The focus moves to a password box by itself inside a text.
    i.focus = { events.count >= 6 ? .secure : .open }
    eq(code { try i.type("abcdef") }, "secure_input", "a password field takes the focus")
    eq(events.count, 6, "not one character goes into it")
    // The app is busy after a tab, and then turns out to have moved to a password field.
    reset()
    var asked = 0
    i.focus = { if events.count < 10 { return .open }; asked += 1; return asked < 4 ? .unknown : .secure }
    eq(code { try i.type("user\tsecret") }, "secure_input", "busy app after a tab")
    eq(events.count, 10, "nothing typed while the focus is unknown")
    reset()
    i.focus = { .unknown }
    eq(code { try i.type("x") }, "timeout", "an app that never answers")
    eq(code { try i.key(KeyStroke(code: 1, flags: [])) }, "timeout", "no key either")
    reset(0)
    eq(code { try i.type("x") }, "stopped", "a stop ends the waiting")
    reset()
    i.focus = { .open }
    // Another app comes to the front.
    i.target = { if events.count >= 4 { throw Fail("not_focused") } }
    eq(code { try i.type("ab\ncd") }, "not_focused", "another app in front inside a text")
    eq(events.count, 4, "the return does not reach it")
    eq(code { try i.key(KeyStroke(code: 0, flags: .maskCommand)) }, "not_focused", "no shortcut either")
    i.target = {}
    reset()
    i.field = { throw Fail("not_focused") }
    eq(code { try i.key(KeyStroke(code: 0, flags: .maskCommand)) }, "not_focused", "cmd+a needs the field")
    eq(code { try i.type("x") }, "not_focused", "so does the text")
    i.field = {}
    // While secure keyboard entry is on, the keyboard cannot stop the agent: nothing starts.
    secure = true
    eq(code { try i.click(.zero) }, "secure_input", "no click")
    eq(code { try i.scroll(dx: 0, dy: 3) }, "secure_input", "no scrolling")
    eq(events.count, 0, "nothing posted")
    i.sink = { events.append($0); if $0.type == .leftMouseDown { secure = true } }
    secure = false
    eq(code { try i.click(.zero, count: 2) }, "secure_input", "secure input comes on with the first click")
    eq(types(), [.mouseMoved, .leftMouseDown, .leftMouseUp], "the button still comes up")
    secure = false; i.sink = { events.append($0) }
    reset()
    ok((try? i.key(KeyStroke(code: 1, flags: .maskCommand))) != nil, "shortcut")
    ok(events.count == 2 && events.allSatisfy { $0.flags.contains(.maskCommand) }, "flags on both events")
    reset()
    ok((try? i.scroll(dx: 0, dy: -7)) != nil, "scroll")
    eq(events.map { $0.getIntegerValueField(.scrollWheelEventDeltaAxis1) }, [-3, -3, -1], "scroll steps")
  }

  private static func elements() {
    var t: [Node] = []
    @discardableResult func add(_ role: String, _ parent: Int, _ set: (inout Node) -> Void = { _ in }) -> Int {
      var n = Node()
      n.role = role; n.parent = parent
      n.frame = CGRect(x: 0, y: t.count * 20, width: 100, height: 18)
      n.pressable = ["AXButton", "AXLink", "AXRow", "AXCheckBox"].contains(role)
      set(&n)
      t.append(n)
      if parent >= 0 { t[parent].children.append(t.count - 1) }
      return t.count - 1
    }
    let w = add("AXWindow", -1)
    add("AXButton", w) { $0.sub = "AXCloseButton" }
    let b = add("AXButton", w)
    add("AXStaticText", b) { $0.value = "Save  draft" }
    add("AXStaticText", w) { $0.value = "Email" }
    add("AXTextField", w) { $0.titleText = "Email"; $0.value = "a@b.c"; $0.editable = true }
    add("AXTextField", w) { $0.sub = "AXSecureTextField"; $0.value = "hunter2"; $0.editable = true }
    let row = add("AXRow", w) { $0.selected = true }
    for s in ["Report.pdf", "Today"] {
      let c = add("AXCell", row) { $0.pressable = true }
      add("AXTextField", c) { $0.value = s }
    }
    let g = add("AXGroup", w) { $0.pressable = true }
    let l = add("AXLink", g) { $0.title = "Docs" }
    add("AXStaticText", l) { $0.value = "Docs" }
    let h = add("AXHeading", w)
    add("AXLink", h) { $0.title = "News" }
    add("AXCheckBox", w) { $0.title = "Dark mode"; $0.value = "1" }
    add("AXStaticText", w) { $0.value = "Hidden"; $0.frame = .null }
    add("AXImage", w)
    add("AXStaticText", w) { $0.value = "Plain text" }
    add("AXButton", w) { $0.placeholder = ""; $0.help = "Reload this page" }
    let got = ElementList.build(t, roots: [w]).map { "\($0.role)|\($0.label)|\($0.value)" }
    eq(got, ["button|Close window|", "button|Save draft|", "textfield|Email|a@b.c", "password|Password|", "row|Report.pdf Today|selected",
             "link|Docs|", "link|News|", "checkbox|Dark mode|on", "text|Plain text|", "button|Reload this page|"], "element list")

    // A wide table row: what does not fit into the label must still be listed.
    t = []
    let table = add("AXTable", -1), wide = add("AXRow", table)
    let texts = (1...8).map { "Column \($0) " + String(repeating: "x", count: 25) } + ["5"]
    for s in texts { add("AXStaticText", add("AXCell", wide)) { $0.value = s } }
    let split = add("AXHeading", add("AXCell", wide))   // its two texts are listed once
    for s in ["Total", "42"] { add("AXStaticText", split) { $0.value = s } }
    let rows = ElementList.build(t, roots: [table])
    ok(rows[0].role == "row" && rows[0].label.hasSuffix("…"), "the row comes first")
    for s in texts + ["Total 42"] { ok(rows.contains { $0.label == s } || rows[0].label.contains(s + " "), "'\(s)' is listed") }
    eq(rows.filter { $0.label.contains("Column 1 ") }.count, 1, "text in the label is not repeated")
    t = []
    let short = add("AXRow", -1), head = add("AXHeading", short)
    for s in ["Total", "42"] { add("AXStaticText", head) { $0.value = s } }
    eq(ElementList.build(t, roots: [short]).map(\.label), ["Total 42"], "a short row is one element")
    t = []
    let titled = add("AXRow", -1) { $0.desc = "Message" }
    add("AXStaticText", titled) { $0.value = "Invoice" }
    eq(ElementList.build(t, roots: [titled]).map(\.label), ["Message", "Invoice"], "a titled row keeps its text")

    // A terminal with a long scrollback.
    let log = (0..<200_000).map { "line \($0)" }.joined(separator: "\n") as NSString
    let t0 = monotonic()
    t = []
    add("AXTextArea", -1) { $0.value = AX.value(log) { nil } }
    let e = ElementList.build(t, roots: [0])
    ok(monotonic() - t0 < 0.1, "a \(log.length) character text takes \(monotonic() - t0) s")
    ok(e.count == 1 && e[0].label.hasSuffix("line 199999") && e[0].label.count <= 240 && e[0].value.isEmpty, "the newest lines are the label")
    let seen = AX.value(log) { let r = log.range(of: "line 500\nline 501"); return CFRange(location: r.location, length: r.length) }
    eq(seen, "line 500\nline 501", "only the visible range")
    ok(AX.value(log) { CFRange(location: log.length - 1, length: 99) }.hasPrefix("line 0"), "a wrong range is ignored")
    ok(AX.value(log) { CFRange(location: 5, length: .max) }.hasPrefix("line 0"), "an absurd range is ignored")
    eq(AX.ends(String(repeating: "👩‍👩‍👧‍👦", count: 500) as NSString).contains("\u{FFFD}"), false, "no broken characters")
    eq(AX.value(NSNumber(value: 3)) { nil }, "3", "a number")
    ok(WebWake.familyByID("com.google.Chrome.canary") && !WebWake.familyByID("com.apple.Safari"), "Chromium family")
  }

  /// A list reuses its rows, so an element must be checked by what the client knew it by.
  private static func recycled() {
    func row(_ texts: [String]) -> [Node] {
      var r = Node(); r.role = "AXRow"
      var t = [r]
      for s in texts {
        var n = Node(); n.role = "AXStaticText"; n.value = s; n.parent = 0
        t.append(n); t[0].children.append(t.count - 1)
      }
      return t
    }
    func inner(_ t: [Node]) -> [String] { ElementList.innerParts(t, 0, limit: 4000) }
    let a = row(["Bob", "Invoice"]), b = row(["Eve", "Lunch"])
    ok(ElementList.same(a[0], b[0]) && ElementList.knownByChildren(a[0]), "rows differ only by their children")
    ok(ElementList.sameInner(inner(a), cut: false, inner(a), cut: false), "the same row")
    ok(!ElementList.sameInner(inner(a), cut: false, inner(b), cut: false), "a recycled row")
    ok(!ElementList.sameInner(inner(a), cut: false, inner(row(["Bob", "Invoice", "x"])), cut: false), "a changed row")
    ok(!ElementList.sameInner(inner(a), cut: false, [], cut: true), "nothing read is no match")
    ok(ElementList.sameInner(["Bob"], cut: true, inner(a), cut: false), "a walk that was cut short")
    ok(!ElementList.sameInner(["Bob"], cut: true, inner(b), cut: false), "cut short and recycled")
    let far = String(repeating: "word ", count: 40)
    ok(!ElementList.sameInner(inner(row([far, "one"])), cut: false, inner(row([far, "two"])), cut: false), "a difference beyond the label")
    var x = Node(); x.role = "AXButton"; x.title = "Save"
    var y = x; y.value = "1"
    ok(ElementList.same(x, y) && !ElementList.knownByChildren(x), "a titled button")
    y.title = "Delete"
    ok(!ElementList.same(x, y), "another title")
    x = Node(); x.role = "AXStaticText"; x.value = "One"; y = x; y.value = "Two"
    ok(!ElementList.same(x, y), "another text")
    x = Node(); x.role = "AXButton"; x.help = "Reply"; y = x; y.help = "Delete"
    ok(!ElementList.same(x, y), "another tooltip")
  }

  /// "Did not answer" must never look like "there is none". The reads are faked.
  private static func answers() {
    let app = AXUIElementCreateApplication(1), field = AXUIElementCreateApplication(2)
    func focus(_ e1: AXError, _ e2: AXError = .success, _ sub: String = "") -> Focus {
      AX.focus(1) { _, a in
        if a == "AXFocusedUIElement" { return (e1 == .success ? field : nil, e1) }
        return (e2 == .success ? sub as CFString : nil, e2)
      }
    }
    eq(focus(.success, .success, "AXSecureTextField"), .secure, "password field")
    eq(focus(.success, .success, "AXSearchField"), .open, "search field")
    eq(focus(.success, .noValue), .open, "no subrole")
    eq(focus(.noValue), .open, "nothing has the focus")
    eq(focus(.cannotComplete), .unknown, "busy app")
    eq(focus(.success, .cannotComplete), .unknown, "busy at the second question")
    eq(focus(.success, .invalidUIElement), .unknown, "the field vanished")
    var asked = 0
    let busy = Lookup { _, _ in asked += 1; return (nil, .cannotComplete) }
    ok(AX.focusedWindow(app, busy) == nil && busy.hung && busy.failed, "a hanging app is noticed")
    eq(asked, 1, "and asked only once")
    let none = Lookup { _, _ in (nil, .noValue) }
    ok(AX.focusedWindow(app, none) == nil && !none.hung && !none.failed, "an app without windows")
    let main = Lookup { _, a in a == "AXMainWindow" ? (field, .success) : (nil, .noValue) }
    ok(AX.focusedWindow(app, main) != nil, "falls back to the main window")
    var e = AXError.cannotComplete
    ok(AX.timedOut(AXValueCreate(.axError, &e)!), "a slot that timed out")
    e = .noValue
    ok(!AX.timedOut(AXValueCreate(.axError, &e)!) && !AX.timedOut("x" as CFString), "an empty slot")
    ok(!Mic.usable(AVAudioFormat()) && Mic.usable(speechFormat), "microphone format")
  }

  private static func wake() {
    var s = WakeState(launched: nil)
    for i in 0..<5 {   // too busy to answer
      ok(s.due(Double(i * 3), treeMissing: false), "asks again after a timeout \(i)")
      s.ask(Double(i * 3)); s.answered(.cannotComplete)
      ok(!s.due(Double(i * 3) + 1, treeMissing: true), "but not at once")
    }
    eq(s.tries, 0, "timeouts do not count")
    s.ask(20); s.answered(.success)
    ok(!s.due(24, treeMissing: false) && s.due(24, treeMissing: true), "asks again only without a page")
    s.ask(24); s.answered(.success); s.ask(28); s.answered(.attributeUnsupported)
    ok(!s.due(99, treeMissing: true), "gives up after three answers")
    s.sawPage()
    ok(s.due(99, treeMissing: true) && !s.due(99, treeMissing: false), "a page brings the tries back")
  }
}
