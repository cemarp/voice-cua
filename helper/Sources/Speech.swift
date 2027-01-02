import AVFoundation
import Speech

let speechFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!

/// One analyzer for one utterance. Reusing an analyzer garbles later utterances, and
/// finalize(through:) can hang, so it is made, fed, finished and thrown away.
final class Recognizer: @unchecked Sendable {
  let made = monotonic()
  private let transcriber: SpeechTranscriber
  private let analyzer: SpeechAnalyzer
  private let input: AsyncStream<AnalyzerInput>.Continuation
  private let stream: AsyncStream<AnalyzerInput>
  private let text = Locked((finals: "", partial: ""))
  private let ready = Locked(false)
  private var prepared: Task<Void, Error>!
  private var started: Task<Void, Error>?
  private var reader: Task<Void, Error>?
  private(set) var fed = 0   // samples
  private(set) var heard: [Int16] = []   // the utterance itself, for a second recognizer on the client side

  init() {
    transcriber = SpeechTranscriber(locale: Locale(identifier: "en_US"), transcriptionOptions: [],
                                    reportingOptions: [.volatileResults, .fastResults], attributeOptions: [])
    analyzer = SpeechAnalyzer(modules: [transcriber], options: .init(priority: .userInitiated, modelRetention: .processLifetime))
    (stream, input) = AsyncStream<AnalyzerInput>.makeStream()
    prepared = Task.detached(priority: .userInitiated) { [self] in
      if await !SpeechTranscriber.installedLocales.contains(where: { $0.identifier(.bcp47) == "en-US" }),
         let r = try await AssetInventory.assetInstallationRequest(supporting: [transcriber]) {
        try await r.downloadAndInstall()
      }
      try await analyzer.prepareToAnalyze(in: speechFormat)
      ready.with { $0 = true }
    }
  }
  var best: String { text.with { ($0.finals + $0.partial).trimmingCharacters(in: .whitespacesAndNewlines) } }

  /// Audio may be fed right away; it waits in the stream until the analyzer is ready.
  func start(onPartial: @escaping @Sendable (String) -> Void) {
    // Without a little silence first, the opening word is often lost.
    if let b = AVAudioPCMBuffer(pcmFormat: speechFormat, frameCapacity: 4800) {
      b.frameLength = 4800
      b.int16ChannelData![0].update(repeating: 0, count: 4800)
      push(b)
    }
    reader = Task.detached(priority: .userInitiated) { [self] in
      var last = ""
      for try await r in transcriber.results {
        let s = String(r.text.characters)
        text.with { if r.isFinal { $0.finals += s; $0.partial = "" } else { $0.partial = s } }
        let now = best
        if now != last, !now.isEmpty { last = now; onPartial(now) }
      }
    }
    started = Task.detached(priority: .userInitiated) { [self] in
      try await prepared.value
      try await analyzer.start(inputSequence: stream)
    }
  }
  func feed(_ s: [Int16]) {
    guard !s.isEmpty, let b = AVAudioPCMBuffer(pcmFormat: speechFormat, frameCapacity: AVAudioFrameCount(s.count)) else { return }
    b.frameLength = AVAudioFrameCount(s.count)
    s.withUnsafeBufferPointer { b.int16ChannelData![0].update(from: $0.baseAddress!, count: s.count) }
    fed += s.count
    if heard.count < 60 * 16000 { heard += s }
    push(b)
  }
  private func push(_ b: AVAudioPCMBuffer) {
    input.yield(AnalyzerInput(buffer: b))
  }
  func cancel() {
    input.finish()
    Task.detached { [self] in await analyzer.cancelAndFinishNow() }
  }
  /// Ends the utterance. After `timeout` it settles for the last partial text.
  func finish(timeout: Double = 1.5) async -> (text: String, problem: String?) {
    input.finish()
    if fed < 1600 { cancel(); return ("", nil) }   // under 0.1 s there is nothing to hear
    let limit = ready.with { $0 } ? timeout : timeout + 3   // a cold model still has to load
    return await withCheckedContinuation { c in
      let once = Locked<CheckedContinuation<(text: String, problem: String?), Never>?>(c)
      @Sendable func done(_ problem: String?) -> Bool {
        guard let c = once.with({ let c = $0; $0 = nil; return c }) else { return false }
        c.resume(returning: (best, problem))
        return true
      }
      Task.detached(priority: .userInitiated) { [self] in
        do {
          try await started?.value
          try await analyzer.finalizeAndFinishThroughEndOfInput()
          try await reader?.value
          _ = done(nil)
        } catch { _ = done(error.localizedDescription) }
      }
      Task.detached(priority: .userInitiated) { [self] in
        try? await Task.sleep(for: .seconds(limit))
        if done("the recognizer did not finish within \(limit) s") { await analyzer.cancelAndFinishNow() }
      }
    }
  }
}

/// Turns any input format into 16 kHz mono Int16.
final class Resampler {
  private var converter: AVAudioConverter?
  private var mono: AVAudioFormat?

  func convert(_ b: AVAudioPCMBuffer) -> [Int16] {
    guard let ch = b.floatChannelData, b.frameLength > 0 else { return [] }
    if mono?.sampleRate != b.format.sampleRate {
      mono = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: b.format.sampleRate, channels: 1, interleaved: false)
      converter = mono.flatMap { AVAudioConverter(from: $0, to: speechFormat) }
      converter?.primeMethod = .none
    }
    // Only channel 0: with voice processing the others hold reference signals.
    guard let mono, let converter, let m = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: b.frameLength),
          let out = AVAudioPCMBuffer(pcmFormat: speechFormat, frameCapacity:
            AVAudioFrameCount(Double(b.frameLength) * 16000 / mono.sampleRate) + 64) else { return [] }
    m.frameLength = b.frameLength
    let step = b.format.isInterleaved ? Int(b.format.channelCount) : 1
    for i in 0..<Int(b.frameLength) { m.floatChannelData![0][i] = ch[0][i * step] }
    var given = false
    var err: NSError?
    converter.convert(to: out, error: &err) { _, status in
      if given { status.pointee = .noDataNow; return nil }
      given = true
      status.pointee = .haveData
      return m
    }
    return Array(UnsafeBufferPointer(start: out.int16ChannelData![0], count: Int(out.frameLength)))
  }
}

/// Reads a sound file as 16 kHz mono, in pieces. Returns its length in seconds.
@discardableResult func readAudio(_ path: String, _ use: ([Int16]) -> Void) throws -> Double {
  let f: AVAudioFile
  do { f = try AVAudioFile(forReading: URL(fileURLWithPath: path)) } catch { throw Fail("not_found", "cannot read \(path)") }
  let rs = Resampler()
  while f.framePosition < f.length {
    guard let b = AVAudioPCMBuffer(pcmFormat: f.processingFormat, frameCapacity: 8192) else { break }
    do { try f.read(into: b, frameCount: 8192) } catch { break }
    if b.frameLength == 0 { break }
    use(rs.convert(b))
  }
  return Double(f.length) / f.processingFormat.sampleRate
}

func transcribeFile(_ path: String) throws -> (text: String, ms: Int, seconds: Double) {
  let rec = Recognizer()
  rec.start { _ in }
  let seconds: Double
  do { seconds = try readAudio(path, rec.feed) } catch { rec.cancel(); throw error }
  let t = monotonic()
  guard case .success(let r)? = blocking(timeout: 70 + seconds, { await rec.finish(timeout: 60 + seconds) }) else {
    throw Fail("timeout", "transcription did not finish")
  }
  if let p = r.problem { throw Fail("failed", p) }
  return (r.text, Int((monotonic() - t) * 1000), seconds)
}
