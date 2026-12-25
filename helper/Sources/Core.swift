import AppKit
import Foundation
import Synchronization

typealias JSON = [String: Any]

/// An error that goes back to the client as {"ok":false,"error":code,"detail":...}.
struct Fail: Error {
  let code: String
  let detail: String
  init(_ code: String, _ detail: String = "") { self.code = code; self.detail = detail }
}

/// Start-up options that change what the process may touch.
enum Config {
  /// Tests only: treat every grant as absent, register no hotkey, draw no overlay.
  nonisolated(unsafe) static var headless = false
}

// MARK: - Stop flag and epoch

/// Epoch and stop flag share one atomic word (epoch << 1 | stopped), so no reader can
/// see a new epoch together with an old flag. The word starts as stopped, epoch 0.
final class StopState: Sendable {
  private let word = Atomic<UInt64>(1)

  func arm() -> Int {
    var old = word.load(ordering: .sequentiallyConsistent)
    while true {
      let new = ((old >> 1) + 1) << 1
      let r = word.compareExchange(expected: old, desired: new, ordering: .sequentiallyConsistent)
      if r.exchanged { return Int(new >> 1) }
      old = r.original
    }
  }
  /// Returns true if this call is the one that stopped a running epoch.
  @discardableResult func halt() -> Bool {
    word.bitwiseOr(1, ordering: .sequentiallyConsistent).oldValue & 1 == 0
  }
  var stopped: Bool { word.load(ordering: .sequentiallyConsistent) & 1 == 1 }
  var epoch: Int { Int(word.load(ordering: .sequentiallyConsistent) >> 1) }

  func check(_ e: Int) throws {
    let w = word.load(ordering: .sequentiallyConsistent)
    if Int(w >> 1) != e { throw Fail("stale_epoch", "current epoch is \(w >> 1)") }
    if w & 1 == 1 { throw Fail("stopped") }
  }
}

let stopState = StopState()

// MARK: - Request arguments

struct Args {
  let raw: JSON
  func string(_ k: String) throws -> String {
    guard let s = raw[k] as? String else { throw Fail("bad_request", "\(k) must be a string") }
    return s
  }
  func number(_ k: String) throws -> Double {
    guard let v = try optNumber(k) else { throw Fail("bad_request", "\(k) must be a number") }
    return v
  }
  func optNumber(_ k: String) throws -> Double? {
    guard let v = raw[k], !(v is NSNull) else { return nil }
    guard let n = v as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(), n.doubleValue.isFinite else {
      throw Fail("bad_request", "\(k) must be a number")
    }
    return n.doubleValue
  }
  func int(_ k: String, default d: Int? = nil, in range: ClosedRange<Int>) throws -> Int {
    guard let v = try optNumber(k) else {
      if let d { return d }
      throw Fail("bad_request", "\(k) is missing")
    }
    guard v >= Double(range.lowerBound), v <= Double(range.upperBound) else {
      throw Fail("bad_request", "\(k) must be from \(range.lowerBound) to \(range.upperBound)")
    }
    return Int(v)
  }
  /// A missing epoch counts as stale: an acting request must always name one.
  func epoch() throws -> Int {
    guard let v = try? optNumber("epoch"), v >= 0, v < 1e15 else { throw Fail("stale_epoch", "epoch is missing") }
    return Int(v)
  }
  func rect(_ k: String) throws -> CGRect? {
    guard let v = raw[k], !(v is NSNull) else { return nil }
    let a = (v as? [Any] ?? []).compactMap { ($0 as? NSNumber)?.doubleValue }
    guard a.count == 4, a.allSatisfy({ abs($0) < 1e6 }) else {
      throw Fail("bad_request", "\(k) must be [x,y,w,h]")
    }
    return CGRect(x: a[0], y: a[1], width: a[2], height: a[3])
  }
}

func parseRequest(_ line: Data) throws -> JSON {
  guard let o = try? JSONSerialization.jsonObject(with: line) as? JSON else {
    throw Fail("bad_request", "not a JSON object")
  }
  guard o["op"] is String else { throw Fail("bad_request", "op is missing") }
  return o
}

func encodeLine(_ o: JSON) -> Data {
  var d = (try? JSONSerialization.data(withJSONObject: o, options: [.withoutEscapingSlashes]))
    ?? Data(#"{"ev":"error","where":"json","detail":"reply could not be encoded"}"#.utf8)
  d.append(10)
  return d
}

/// Compares without an early exit, so timing says nothing about the token.
func sameToken(_ a: String, _ b: String) -> Bool {
  let x = Array(a.utf8), y = Array(b.utf8)
  guard x.count == y.count, !x.isEmpty else { return false }
  return zip(x, y).reduce(UInt8(0)) { $0 | ($1.0 ^ $1.1) } == 0
}

// MARK: - Coordinates

/// Everything on the wire is in global points with the origin at the top left of the main
/// display. AppKit windows use the bottom left. The conversion is its own inverse.
func flipRect(_ r: CGRect, mainHeight: CGFloat) -> CGRect {
  CGRect(x: r.minX, y: mainHeight - r.minY - r.height, width: r.width, height: r.height)
}
func wire(_ r: CGRect) -> [Int] {
  guard !r.isInfinite, let r = saneRect(r.origin, r.size) else { return [0, 0, 0, 0] }
  let x0 = r.minX.rounded(), y0 = r.minY.rounded()
  return [Int(x0), Int(y0), Int(r.maxX.rounded() - x0), Int(r.maxY.rounded() - y0)]
}
/// Other apps report any number they like, and Int() traps on the wild ones. nil for a
/// position that makes no sense; a huge size is cut to something finite.
func saneRect(_ p: CGPoint, _ s: CGSize) -> CGRect? {
  let far = 1e6
  guard abs(p.x) <= far, abs(p.y) <= far, !s.width.isNaN, !s.height.isNaN else { return nil }
  return CGRect(x: p.x, y: p.y, width: min(max(s.width, 0), far), height: min(max(s.height, 0), far))
}
/// The part of `r` inside `clip` on the display that shows most of it; nil if under one point.
func visiblePart(_ r: CGRect, clip: CGRect, screens: [CGRect]) -> CGRect? {
  let v = clip.isInfinite ? r : r.intersection(clip)
  let parts = screens.map { $0.intersection(v) }.filter { !$0.isNull && $0.width >= 1 && $0.height >= 1 }
  return parts.max { $0.width * $0.height < $1.width * $1.height }
}
func activeDisplays() -> [(id: CGDirectDisplayID, frame: CGRect)] {
  var ids = [CGDirectDisplayID](repeating: 0, count: 16), n: UInt32 = 0
  guard CGGetActiveDisplayList(16, &ids, &n) == .success else { return [] }
  return ids.prefix(Int(n)).map { ($0, CGDisplayBounds($0)) }
}
/// The display that shows most of `r`, otherwise the main display.
func displayFor(_ r: CGRect?) -> (id: CGDirectDisplayID, frame: CGRect) {
  let main = (id: CGMainDisplayID(), frame: CGDisplayBounds(CGMainDisplayID()))
  guard let r else { return main }
  func area(_ d: CGRect) -> CGFloat { let i = d.intersection(r); return i.isNull ? 0 : i.width * i.height }
  guard let best = activeDisplays().max(by: { area($0.frame) < area($1.frame) }), area(best.frame) > 0 else { return main }
  return best
}

// MARK: - Small helpers

func monotonic() -> Double { Double(DispatchTime.now().uptimeNanoseconds) / 1e9 }

func onMain<T>(_ f: () -> T) -> T { Thread.isMainThread ? f() : DispatchQueue.main.sync(execute: f) }

final class Locked<T>: @unchecked Sendable {
  private var v: T
  private let l = NSLock()
  init(_ v: T) { self.v = v }
  func with<R>(_ f: (inout T) throws -> R) rethrows -> R { l.lock(); defer { l.unlock() }; return try f(&v) }
}

/// Runs async work from a plain thread. Returns nil on timeout; the work is left running.
func blocking<T>(timeout: Double, _ op: @escaping () async throws -> T) -> Result<T, Error>? {
  let box = Locked<Result<T, Error>?>(nil), sem = DispatchSemaphore(value: 0)
  Task.detached(priority: .userInitiated) {
    let r: Result<T, Error>
    do { r = .success(try await op()) } catch { r = .failure(error) }
    box.with { $0 = r }
    sem.signal()
  }
  guard sem.wait(timeout: .now() + timeout) == .success else { return nil }
  return box.with { $0 }
}

/// Events for the client. The server installs the sink after hello.
enum Events {
  static let sink = Locked<(@Sendable (JSON) -> Void)?>(nil)
  static func emit(_ e: JSON) { sink.with { $0 }?(e) }
  static func error(_ place: String, _ detail: String) { emit(["ev": "error", "where": place, "detail": detail]) }
}
