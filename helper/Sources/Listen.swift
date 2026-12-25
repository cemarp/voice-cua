import AVFoundation
import Foundation

/// The microphone. All calls happen on the speech queue; it is only ever made with the
/// grant in hand, because touching the input node without one would prompt.
final class Mic {
  private var engine: AVAudioEngine?
  private var observer: NSObjectProtocol?
  private let q: DispatchQueue
  private let voiceProcessing: Bool
  private let onSamples: ([Int16]) -> Void
  private(set) var lastBuffer = 0.0
  private var failures = 0
  private var lastTry = 0.0
  private var wanted = false

  init(q: DispatchQueue, voiceProcessing: Bool, onSamples: @escaping ([Int16]) -> Void) {
    self.q = q; self.voiceProcessing = voiceProcessing; self.onSamples = onSamples
  }
  func start() throws {
    guard Grants.mic else { throw Fail("no_permission", "mic") }
    let e = AVAudioEngine(), node = e.inputNode
    if voiceProcessing {   // takes the Mac's own sound out of the signal; plain input still works without it
      do {
        try node.setVoiceProcessingEnabled(true)
        node.voiceProcessingOtherAudioDuckingConfiguration = .init(enableAdvancedDucking: false, duckingLevel: .min)
      } catch { Events.error("mic", "no echo cancellation: \(error.localizedDescription)") }
    }
    // Without a usable input installTap raises an Objective-C exception, which Swift cannot catch.
    guard Mic.usable(node.inputFormat(forBus: 0)), Mic.usable(node.outputFormat(forBus: 0)) else {
      throw Fail("no_input", "no microphone is connected")
    }
    let rs = Resampler()
    node.installTap(onBus: 0, bufferSize: 2048, format: nil) { [weak self, q] b, _ in
      let s = rs.convert(b)
      q.async { guard let self, self.engine === e else { return }; self.lastBuffer = monotonic(); self.failures = 0; self.onSamples(s) }
    }
    e.prepare()
    do { try e.start() } catch { node.removeTap(onBus: 0); throw Fail("failed", error.localizedDescription) }
    engine = e
    wanted = true
    lastBuffer = monotonic()
    observer = NotificationCenter.default.addObserver(forName: .AVAudioEngineConfigurationChange, object: e, queue: nil) { [weak self, q] _ in
      q.async { self?.configurationChanged(e) }
    }
  }
  static func usable(_ f: AVAudioFormat) -> Bool { f.sampleRate > 0 && f.channelCount > 0 }
  /// Voice processing itself causes this notification, so rebuilding every time would loop.
  private func configurationChanged(_ e: AVAudioEngine) {
    guard engine === e, !e.isRunning else { return }
    if (try? e.start()) == nil { rebuild() }
  }
  /// Called every half second while the mic should be running. Keeps trying, for instance
  /// while a headset reconnects, but reports the trouble only once.
  func watchdog() {
    if wanted, monotonic() - max(lastBuffer, lastTry) > (failures < 5 ? 1 : 3) { rebuild() }
  }
  private func rebuild() {
    shutDown()
    failures += 1
    lastTry = monotonic()
    var why = "no audio from the microphone"
    do { try start() } catch { why = (error as? Fail)?.detail ?? "\(error)" }
    if failures == 5 { Events.error("mic", why) }
  }
  private func shutDown() {
    if let observer { NotificationCenter.default.removeObserver(observer) }
    observer = nil
    if let e = engine { e.inputNode.removeTap(onBus: 0); e.stop() }
    engine = nil
  }
  func stop() { wanted = false; shutDown() }
  var running: Bool { wanted }
}

/// Runs utterances: push-to-talk by hotkey or request, or by voice activity when hands-free.
final class SpeechController: @unchecked Sendable {
  static let shared = SpeechController()
  private final class Utterance: @unchecked Sendable { let rec: Recognizer; var manual: Bool; let began = monotonic()
    init(_ r: Recognizer, manual: Bool) { rec = r; self.manual = manual } }

  private let q = DispatchQueue(label: "speech", qos: .userInitiated)
  private var open = false
  private var held = false
  private var spare: Recognizer?
  private var current: Utterance?
  private var mic: Mic?
  private var micProcessed = false
  private var vad = VAD()
  private var preroll: [Int16] = []
  private var idleSince = 0.0
  private var timer: DispatchSourceTimer?
  private static let prerollSamples = 16000 * 35 / 100   // 250 ms, plus what the detector needs to be sure
  private static let warmSeconds = 20.0   // how long the mic stays on after push-to-talk

  /// Loads the model early, so that the first command does not wait for it.
  func warmUp() { q.async { [self] in if Grants.mic { makeSpare() } } }
  private func makeSpare() { if spare == nil { spare = Recognizer() } }
  private func takeRecognizer() -> Recognizer {
    defer { spare = nil }
    if let s = spare { if monotonic() - s.made < 1800 { return s }; s.cancel() }
    return Recognizer()
  }

  /// The hotkey and listen_start / listen_stop all come here.
  func pushToTalk(_ down: Bool) {
    q.async { [self] in
      guard down != held else { return }
      held = down
      Events.emit(["ev": "ptt", "down": down])
      if down {
        if let u = current, !u.manual { u.manual = true; return }   // hands-free speech goes on under the key
        begin(manual: true)
        do { try startMic() } catch {
          Events.error("mic", (error as? Fail).map { "\($0.code) \($0.detail)" } ?? "\(error)")
          finish(endOfSpeech: monotonic())
        }
      } else if let u = current {
        let t = monotonic()
        q.asyncAfter(deadline: .now() + 0.12) { [self] in   // the last words are still in the audio buffers
          if current === u { finish(endOfSpeech: t) }
        }
      }
    }
  }
  func setOpen(_ on: Bool) {
    q.async { [self] in
      guard on != open else { return }
      open = on
      vad = VAD()
      if on {
        makeSpare()
        do { try startMic() } catch { open = false; Events.error("mic", (error as? Fail)?.detail ?? "\(error)") }
      } else {
        if current?.manual == false { finish(endOfSpeech: monotonic()) }
        idleSince = 0   // the user left hands-free: close the microphone soon
      }
    }
  }

  /// Tests: plays a file through the same path as the microphone, in real time.
  private var rehearsing = false
  /// `keys` presses and releases the key by turns, at these times in seconds.
  func rehearse(_ audio: [Int16], handsFree: Bool, keys: [Double] = [], holdLimit: Double? = nil) {
    q.sync { rehearsing = true; if let holdLimit { self.holdLimit = holdLimit }; makeSpare(); startTimer() }
    if handsFree { setOpen(true) } else if keys.isEmpty { pushToTalk(true) }
    var left = keys[...], down = true
    for i in stride(from: 0, to: audio.count, by: 1600) {
      let part = Array(audio[i..<min(audio.count, i + 1600)])
      usleep(UInt32(part.count * 1_000_000 / 16000))
      q.async { [self] in hear(part) }
      if let k = left.first, Double(i + part.count) / 16000 >= k { pushToTalk(down); down.toggle(); left.removeFirst() }
    }
    if !handsFree, keys.isEmpty { pushToTalk(false) }
    Thread.sleep(forTimeInterval: 3)
  }

  private func startMic() throws {
    if rehearsing { return }
    if let m = mic, m.running, !open || micProcessed { return }
    mic?.stop()
    let m = Mic(q: q, voiceProcessing: open) { [weak self] in self?.hear($0) }
    preroll = []
    try m.start()
    mic = m; micProcessed = open
    startTimer()
  }
  private func startTimer() {
    guard timer == nil else { return }
    let t = DispatchSource.makeTimerSource(queue: q)
    t.schedule(deadline: .now() + 0.5, repeating: 0.5)
    t.setEventHandler { [weak self] in self?.tick() }
    t.resume()
    timer = t
  }
  private var holdLimit = 60.0
  private func tick() {
    if let u = current, u.manual, monotonic() - u.began > holdLimit {   // a lost key-up
      if held { held = false; Events.emit(["ev": "ptt", "down": false]) }   // or the next press would be ignored
      finish(endOfSpeech: monotonic())
    }
    guard let mic, mic.running else { return }
    if current == nil, !open, monotonic() - idleSince > SpeechController.warmSeconds {
      mic.stop(); preroll = []
      return
    }
    mic.watchdog()
  }

  private func begin(manual: Bool) {
    if current != nil { finish(endOfSpeech: monotonic()) }
    let u = Utterance(takeRecognizer(), manual: manual)
    u.rec.start { [weak self, weak u] s in
      self?.q.async { if let self, let u, self.current === u { Events.emit(["ev": "partial", "text": s]) } }
    }
    u.rec.feed(preroll)
    preroll = []
    current = u
  }
  private func finish(endOfSpeech: Double) {
    guard let u = current else { return }
    current = nil
    if u.manual { vad.release() }   // someone who keeps talking hands-free begins a new utterance
    idleSince = monotonic()
    Task.detached(priority: .userInitiated) { [self] in
      let r = await u.rec.finish()
      q.async { [self] in
        let pcm = r.text.isEmpty ? Data() : u.rec.heard.withUnsafeBufferPointer { Data(buffer: $0) }
        Events.emit(["ev": "final", "text": r.text, "ms": Int((monotonic() - endOfSpeech) * 1000),
                     "pcm": pcm.base64EncodedString()])
        if let p = r.problem { Events.error("speech", p) }
        makeSpare()
      }
    }
  }

  private func hear(_ s: [Int16]) {
    current?.rec.feed(s)
    if current == nil {
      preroll += s
      preroll.removeFirst(max(0, preroll.count - SpeechController.prerollSamples))
    }
    guard open else { return }
    for e in vad.process(s) {
      switch e {
      case .start: if current == nil { begin(manual: false) }
      case .end(let silence): if current?.manual == false { finish(endOfSpeech: monotonic() - silence) }
      case .capped: if current?.manual == false { finish(endOfSpeech: monotonic()) }
      }
    }
  }
}
