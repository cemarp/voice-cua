import AppKit
import Carbon.HIToolbox

struct KeyStroke: Equatable { var code: CGKeyCode; var flags: CGEventFlags }

enum Keys {
  static let named: [String: Int] = [
    "return": kVK_Return, "enter": kVK_Return, "tab": kVK_Tab, "space": kVK_Space, "spacebar": kVK_Space,
    "delete": kVK_Delete, "backspace": kVK_Delete, "forwarddelete": kVK_ForwardDelete, "del": kVK_ForwardDelete,
    "escape": kVK_Escape, "esc": kVK_Escape, "left": kVK_LeftArrow, "right": kVK_RightArrow, "up": kVK_UpArrow,
    "down": kVK_DownArrow, "arrowleft": kVK_LeftArrow, "arrowright": kVK_RightArrow, "arrowup": kVK_UpArrow,
    "arrowdown": kVK_DownArrow, "home": kVK_Home, "end": kVK_End, "pageup": kVK_PageUp, "pagedown": kVK_PageDown,
    "f1": kVK_F1, "f2": kVK_F2, "f3": kVK_F3, "f4": kVK_F4, "f5": kVK_F5, "f6": kVK_F6, "f7": kVK_F7, "f8": kVK_F8,
    "f9": kVK_F9, "f10": kVK_F10, "f11": kVK_F11, "f12": kVK_F12, "f13": kVK_F13, "f14": kVK_F14, "f15": kVK_F15,
    "f16": kVK_F16, "f17": kVK_F17, "f18": kVK_F18, "f19": kVK_F19, "f20": kVK_F20,
    "plus": -1, "minus": -2, "comma": -3, "period": -4, "slash": -5,
  ]
  static let namedChars: [Int: Character] = [-1: "+", -2: "-", -3: ",", -4: ".", -5: "/"]
  static let modifiers: [String: CGEventFlags] = [
    "cmd": .maskCommand, "command": .maskCommand, "meta": .maskCommand, "super": .maskCommand, "⌘": .maskCommand,
    "ctrl": .maskControl, "control": .maskControl, "⌃": .maskControl,
    "opt": .maskAlternate, "option": .maskAlternate, "alt": .maskAlternate, "⌥": .maskAlternate,
    "shift": .maskShift, "⇧": .maskShift, "fn": .maskSecondaryFn,
  ]
  /// US layout, used when the current layout cannot produce the character (e.g. Greek).
  static let us: [Character: (Int, Bool)] = {
    var m: [Character: (Int, Bool)] = [:]
    let plain: [(String, [Int])] = [
      ("abcdefghijklmnopqrstuvwxyz", [0, 11, 8, 2, 14, 3, 5, 4, 34, 38, 40, 37, 46, 45, 31, 35, 12, 15, 1, 17, 32, 9, 13, 7, 16, 6]),
      ("0123456789", [29, 18, 19, 20, 21, 23, 22, 26, 28, 25]),
      ("-=[]\\;',./`", [27, 24, 33, 30, 42, 41, 39, 43, 47, 44, 50]),
    ]
    for (chars, codes) in plain { for (c, k) in zip(chars, codes) { m[c] = (k, false) } }
    for (c, base) in zip("!@#$%^&*()_+{}|:\"<>?~", "1234567890-=[]\\;',./`") { m[c] = (m[base]!.0, true) }
    return m
  }()

  /// Character to key for the current keyboard layout, so cmd+z is right on AZERTY or QWERTZ.
  static func currentLayout() -> [Character: (Int, Bool)] {
    onMain {   // the TIS calls assert that they run on the main thread
      guard let src = TISCopyCurrentKeyboardLayoutInputSource()?.takeRetainedValue(),
            let p = TISGetInputSourceProperty(src, kTISPropertyUnicodeKeyLayoutData) else { return [:] }
      let data = Unmanaged<CFData>.fromOpaque(p).takeUnretainedValue() as Data
      var out: [Character: (Int, Bool)] = [:]
      data.withUnsafeBytes { raw in
        let layout = raw.bindMemory(to: UCKeyboardLayout.self).baseAddress!
        for shift in [false, true] {
          for code in 0..<51 where code != kVK_Return && code != kVK_Tab && code != kVK_Space {
            var dead: UInt32 = 0, n = 0
            var buf = [UniChar](repeating: 0, count: 4)
            let mods = shift ? UInt32(shiftKey >> 8) : 0
            guard UCKeyTranslate(layout, UInt16(code), UInt16(kUCKeyActionDown), mods, UInt32(LMGetKbdType()),
                                 OptionBits(kUCKeyTranslateNoDeadKeysMask), &dead, 4, &n, &buf) == noErr, n == 1,
                  let u = Unicode.Scalar(buf[0]), u.value > 32 else { continue }
            if out[Character(u)] == nil { out[Character(u)] = (code, shift) }
          }
        }
      }
      return out
    }
  }

  static func parse(_ combo: String, layout: [Character: (Int, Bool)]) throws -> KeyStroke {
    var s = combo.trimmingCharacters(in: .whitespaces)
    var parts: [String] = []
    if s == "+" { parts = ["+"]; s = "" }
    if s.hasSuffix("++") { parts = ["+"]; s = String(s.dropLast(2)) }   // cmd++
    if !s.isEmpty {
      parts = s.split(separator: "+", omittingEmptySubsequences: false).map { $0.trimmingCharacters(in: .whitespaces) } + parts
    }
    guard let last = parts.last, !last.isEmpty else { throw Fail("bad_request", "empty key combo") }
    var flags: CGEventFlags = []
    for m in parts.dropLast() {
      guard let f = modifiers[m.lowercased()] else { throw Fail("bad_request", "unknown modifier \(m)") }
      flags.insert(f)
    }
    let k = last.lowercased().filter { $0 != "_" && $0 != " " && $0 != "-" || last.count == 1 }
    var ch: Character?
    if let code = named[k] {
      if code >= 0 { return KeyStroke(code: CGKeyCode(code), flags: flags) }
      ch = namedChars[code]
    } else if last.count == 1 { ch = Character(last.lowercased()) }
    guard let ch, let (code, shift) = layout[ch] ?? us[ch] else { throw Fail("bad_request", "unknown key \(last)") }
    if shift { flags.insert(.maskShift) }
    return KeyStroke(code: CGKeyCode(code), flags: flags)
  }
}
