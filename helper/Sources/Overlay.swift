import AppKit
import Synchronization

/// The status pill at the top centre and the ring around the target. Both let clicks
/// through and are kept out of captures by the capture filter.
enum Overlay {
  private static let shown = Atomic<Bool>(false)
  static var visible: Bool { shown.load(ordering: .sequentiallyConsistent) }

  static func set(state: String, text: String, highlight: CGRect?) throws {
    guard let color = colors[state] else { throw Fail("bad_request", "unknown hud state \(state)") }
    if Config.headless { return }
    shown.store(true, ordering: .sequentiallyConsistent)
    DispatchQueue.main.async { MainActor.assumeIsolated { panels.show(state, color, text, highlight) } }
  }
  static func setTransparent(_ on: Bool) {
    onMain { MainActor.assumeIsolated { panels.hud.alphaValue = on ? 0 : 1; panels.ring.alphaValue = on ? 0 : 1 } }
    if on { usleep(40_000) }   // let the window server draw a frame without us
  }

  static let colors: [String: NSColor] = [
    "idle": .systemGray, "listening": .systemRed, "thinking": .systemPurple, "acting": .systemBlue,
    "confirm": .systemOrange, "done": .systemGreen, "error": .systemYellow]

  @MainActor private static let panels = Panels()

  @MainActor private final class Panels {
    let hud = makePanel(), ring = makePanel()
    private let label = NSTextField(wrappingLabelWithString: "")
    private let dot = NSView()
    private var turn = 0

    init() {
      let v = hud.contentView!
      v.wantsLayer = true
      v.layer?.backgroundColor = NSColor(white: 0.08, alpha: 0.88).cgColor
      v.layer?.cornerRadius = 16
      label.font = .systemFont(ofSize: 14, weight: .medium)
      label.textColor = .white
      label.maximumNumberOfLines = 3
      label.isSelectable = false
      dot.wantsLayer = true
      dot.layer?.cornerRadius = 5
      v.addSubview(label); v.addSubview(dot)
      let r = ring.contentView!
      r.wantsLayer = true
      r.layer?.borderWidth = 3
      r.layer?.cornerRadius = 7
    }
    func show(_ state: String, _ color: NSColor, _ text: String, _ highlight: CGRect?) {
      turn += 1
      let mine = turn
      let mainH = NSScreen.screens.first?.frame.height ?? 0
      if let h = highlight, h.width > 0, h.height > 0 {
        ring.contentView!.layer?.borderColor = color.cgColor
        ring.setFrame(flipRect(h.insetBy(dx: -5, dy: -5), mainHeight: mainH), display: true)
        ring.orderFrontRegardless()
      } else { ring.orderOut(nil) }

      if state == "idle" && text.isEmpty { return hide() }
      let mouse = NSEvent.mouseLocation
      guard let s = NSScreen.screens.first(where: { $0.frame.contains(mouse) }) ?? NSScreen.screens.first else { return }
      label.stringValue = text.isEmpty ? state.capitalized : String(text.prefix(300))
      let size = label.sizeThatFits(NSSize(width: min(620, s.frame.width - 120), height: 60))
      let w = ceil(size.width) + 48, h = max(32, ceil(size.height) + 14)
      hud.setFrame(NSRect(x: s.frame.midX - w / 2, y: s.visibleFrame.maxY - h - 8, width: w, height: h), display: true)
      dot.frame = NSRect(x: 14, y: h / 2 - 5, width: 10, height: 10)
      dot.layer?.backgroundColor = color.cgColor
      label.frame = NSRect(x: 32, y: (h - ceil(size.height)) / 2, width: ceil(size.width) + 2, height: ceil(size.height))
      hud.orderFrontRegardless()
      Overlay.shown.store(true, ordering: .sequentiallyConsistent)
      if let after = ["done": 3.0, "error": 8.0][state] {
        DispatchQueue.main.asyncAfter(deadline: .now() + after) { [weak self] in
          if let self, self.turn == mine { self.ring.orderOut(nil); self.hide() }
        }
      }
    }
    private func hide() {
      hud.orderOut(nil)
      if !ring.isVisible { Overlay.shown.store(false, ordering: .sequentiallyConsistent) }
    }
    static func makePanel() -> NSPanel {
      let p = NSPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
      p.level = .screenSaver
      p.isOpaque = false; p.backgroundColor = .clear; p.hasShadow = false
      p.ignoresMouseEvents = true
      p.hidesOnDeactivate = false; p.isReleasedWhenClosed = false
      p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
      p.animationBehavior = .none
      p.setAccessibilityElement(false)
      return p
    }
  }
}
