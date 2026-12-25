import AppKit
import ImageIO
import ScreenCaptureKit
import UniformTypeIdentifiers

struct Shot { var jpeg: Data; var frame: CGRect; var width: Int; var height: Int }

/// One capture at a time, each with a time limit: ScreenCaptureKit is known to hang.
final class Capture: @unchecked Sendable {
  static let shared = Capture()
  private let q = DispatchQueue(label: "capture", qos: .userInitiated)   // the one-at-a-time gate
  private var content: SCShareableContent?
  private var stamp = 0.0
  /// Start time of a capture that ran out of time and has still not come back.
  private let stuckSince = Locked<Double?>(nil)

  func probe() {
    do { _ = try q.sync { try grab(CGDisplayBounds(CGMainDisplayID()), maxSide: 16) } }
    catch let f as Fail { Events.error("capture", "probe: \(f.code) \(f.detail)") } catch {}
  }

  /// `area` is in global points; nil means the display with the front window.
  func shot(window: CGRect?, wholeDisplay: Bool, maxSide: Int) throws -> Shot {
    let d = displayFor(window)
    var area = d.frame
    if !wholeDisplay {
      guard let window else { throw Fail("no_window", "the front app has no window") }
      area = window.intersection(d.frame).integral.intersection(d.frame)
    }
    guard area.width >= 1, area.height >= 1 else { throw Fail("no_window", "the window is off screen") }
    let img = try q.sync { try grab(area, maxSide: maxSide) }
    let out = NSMutableData()
    guard let dst = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil) else {
      throw Fail("capture_failed", "no JPEG encoder")
    }
    CGImageDestinationAddImage(dst, img, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
    guard CGImageDestinationFinalize(dst) else { throw Fail("capture_failed", "JPEG encoding failed") }
    return Shot(jpeg: out as Data, frame: area, width: img.width, height: img.height)
  }

  private func fetchContent() throws -> SCShareableContent {
    let r = try run { try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true) }
    content = r; stamp = monotonic()
    return r
  }
  private func grab(_ area: CGRect, maxSide: Int) throws -> CGImage {
    let id = displayFor(area).id
    var c = try (monotonic() - stamp < 1 ? content : nil) ?? fetchContent()
    func me() -> [SCRunningApplication] { c.applications.filter { $0.processID == getpid() } }
    // The cached list may be older than our overlay or than a display change.
    if (Overlay.visible && me().isEmpty) || !c.displays.contains(where: { $0.displayID == id }) { c = try fetchContent() }
    guard let d = c.displays.first(where: { $0.displayID == id }) else { throw Fail("capture_failed", "display not found") }
    let hide = Overlay.visible && me().isEmpty   // cannot be filtered out, so make it invisible
    if hide { Overlay.setTransparent(true) }
    defer { if hide { Overlay.setTransparent(false) } }

    let f = SCContentFilter(display: d, excludingApplications: me(), exceptingWindows: [])
    f.includeMenuBar = true
    let cfg = SCStreamConfiguration()
    let k = min(CGFloat(f.pointPixelScale), CGFloat(maxSide) / max(area.width, area.height))
    cfg.width = max(1, Int((area.width * k).rounded()))
    cfg.height = max(1, Int((area.height * k).rounded()))
    let bounds = CGDisplayBounds(id)
    if area != bounds { cfg.sourceRect = area.offsetBy(dx: -bounds.minX, dy: -bounds.minY) }
    cfg.showsCursor = false
    cfg.captureResolution = .best
    return try run { try await SCScreenshotManager.captureImage(contentFilter: f, configuration: cfg) }
  }
  private func run<T>(_ op: @escaping () async throws -> T) throws -> T {
    if let t = stuckSince.with({ $0 }), monotonic() - t < 10 { throw Fail("busy", "an earlier capture has not returned") }
    let token = monotonic()
    guard let r = blocking(timeout: 2, { [stuckSince] in
      defer { stuckSince.with { if $0 == token { $0 = nil } } }
      return try await op()
    }) else {
      stuckSince.with { $0 = token }
      throw Fail("timeout", "screen capture took more than 2 s")
    }
    switch r {
    case .success(let v):
      Grants.captureWorked.with { $0 = true }
      return v
    case .failure(let e):
      content = nil
      if (e as NSError).domain == SCStreamErrorDomain, (e as NSError).code == SCStreamError.Code.userDeclined.rawValue {
        Grants.captureWorked.with { $0 = false }
        throw Fail("no_permission", "screen")
      }
      throw Fail("capture_failed", e.localizedDescription)
    }
  }
}
