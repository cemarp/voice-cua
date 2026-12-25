import AppKit
import ApplicationServices
import AVFoundation
import Carbon.HIToolbox
import ScreenCaptureKit
import Synchronization

/// Status checks never prompt. Only `request` may.
enum Grants {
  static var ax: Bool { !Config.headless && AXIsProcessTrusted() }
  static var listen: Bool { !Config.headless && CGPreflightListenEventAccess() }
  static var mic: Bool { !Config.headless && AVCaptureDevice.authorizationStatus(for: .audio) == .authorized }
  /// A real capture knows better than the preflight call, once there has been one.
  static let captureWorked = Locked<Bool?>(nil)
  static var screen: Bool { !Config.headless && CGPreflightScreenCaptureAccess() && captureWorked.with { $0 } != false }

  static func status() -> JSON {
    let tap = TakeoverTap.shared.refresh()
    return ["ax": ax, "screen": screen, "mic": mic, "listen": listen, "tap": tap, "hotkey": Hotkey.registered,
            "secure_input": secureInput]
  }
  /// While this is on, macOS keeps key presses from the takeover tap; only open_app and open_url work.
  static var secureInput: Bool { onMain { IsSecureEventInputEnabled() } }
  static func require(_ ok: Bool, _ name: String) throws {
    if !ok { throw Fail("no_permission", name) }
  }
  static func request(_ which: String) throws {
    guard ["ax", "screen", "mic"].contains(which) else { throw Fail("bad_request", "which must be ax, screen or mic") }
    if Config.headless { return }
    switch which {
    case "ax": _ = AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary)
    case "screen":
      DispatchQueue.global().async {   // the reading thread must stay free for halt
        guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else { return }
        // The probe brings up the separate direct-capture alert now and not in mid-task.
        captureWorked.with { $0 = nil }
        Capture.shared.probe()
      }
    default:
      AVCaptureDevice.requestAccess(for: .audio) { ok in if ok { SpeechController.shared.warmUp() } }
    }
  }
}
