import AppKit
import Carbon.HIToolbox
import Synchronization

/// ctrl+option+space, pressed and released. Needs no grant, only the main event loop.
enum Hotkey {
  private static let on = Atomic<Bool>(false)
  static var registered: Bool { on.load(ordering: .sequentiallyConsistent) }
  nonisolated(unsafe) private static var ref: EventHotKeyRef?

  static func install() {   // main thread
    guard !registered, !Config.headless else { return }
    var specs = [kEventHotKeyPressed, kEventHotKeyReleased].map {
      EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32($0))
    }
    let a = InstallEventHandler(GetEventDispatcherTarget(), { _, ev, _ in
      SpeechController.shared.pushToTalk(GetEventKind(ev) == UInt32(kEventHotKeyPressed))
      return noErr
    }, 2, &specs, nil, nil)
    let b = RegisterEventHotKey(UInt32(kVK_Space), UInt32(controlKey | optionKey),
                                EventHotKeyID(signature: 0x564F_4943, id: 1), GetEventDispatcherTarget(), 0, &ref)
    if a == noErr, b == noErr { on.store(true, ordering: .sequentiallyConsistent) }
    else { Events.error("hotkey", "ctrl+option+space could not be registered (\(a), \(b))") }
  }
}
