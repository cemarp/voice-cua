import Foundation

/// Energy detector on 20 ms frames of 16 kHz audio with an adaptive noise floor.
struct VAD {
  enum Event: Equatable { case start, end(silence: Double), capped }
  static let frame = 320
  static let frameSeconds = 0.02
  var silenceToEnd = 0.7
  var maxSeconds = 20.0

  private(set) var speaking = false
  private(set) var floor = -60.0
  private var recent: [Double] = []     // last 3 s of levels
  private var left: [Int16] = []
  private var voicedRun = 0
  private var silentFrames = 0
  private var frames = 0
  private var carry = 0   // frames left in which speech may still fill `recent`

  mutating func process(_ s: [Int16]) -> [Event] {
    left += s
    var out: [Event] = []
    var i = 0
    while left.count - i >= VAD.frame {
      if let e = step(VAD.level(left[i..<i + VAD.frame])) { out.append(e) }
      i += VAD.frame
    }
    left.removeFirst(i)
    return out
  }
  /// Ends the utterance by hand. Speech that simply goes on then starts a new one at once,
  /// for which the floor must not jump up to the level of that speech.
  mutating func release() {
    if speaking { carry = 150 }
    speaking = false; voicedRun = 0
  }
  static func level(_ s: ArraySlice<Int16>) -> Double {
    let e = s.reduce(0.0) { $0 + Double($1) * Double($1) } / Double(s.count)
    return max(-90, 10 * log10(max(e, 1e-9) / (32768.0 * 32768.0)))
  }
  private mutating func step(_ db: Double) -> Event? {
    recent.append(db)
    if recent.count > 150 { recent.removeFirst() }
    let low = recent.sorted()[recent.count / 10]
    // Follow the quiet part of the signal. While someone speaks the floor may only creep
    // up, so a long sentence does not become "noise", yet a new fan eventually does.
    floor = min(speaking || carry > 0 ? min(low, floor + 0.03) : low, -30)
    carry = max(0, carry - 1)
    guard recent.count >= 10 else { return nil }   // 200 ms to learn the room
    let on = max(floor + 10, -52), off = max(floor + 6, -55)
    if !speaking {
      voicedRun = db > on ? voicedRun + 1 : 0
      guard voicedRun >= 4 else { return nil }
      speaking = true; voicedRun = 0; silentFrames = 0; frames = 0
      return .start
    }
    frames += 1
    silentFrames = db > off ? 0 : silentFrames + 1
    if Double(silentFrames) * VAD.frameSeconds >= silenceToEnd {
      speaking = false
      return .end(silence: Double(silentFrames) * VAD.frameSeconds)
    }
    if Double(frames) * VAD.frameSeconds >= maxSeconds {
      speaking = false
      return .capped
    }
    return nil
  }
}
