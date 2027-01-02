import AppKit
import Foundation

func fail(_ s: String, _ code: Int32) -> Never {
  FileHandle.standardError.write(Data("VoiceCUA: \(s)\n".utf8))
  exit(code)
}
let usage = """
  usage: VoiceCUA --dir <directory>          run for a client (start it with `open`, so that the app owns the grants)
         VoiceCUA --serve <directory>        the same from a shell
         VoiceCUA --transcribe <file>        print one JSON line
         VoiceCUA --rehearse <ptt|open> <file> [--hold-limit s] [down up ...]
                                             play a file as if it came from the microphone; prints events.
                                             The numbers press and release the talk key, in seconds
         VoiceCUA --self-test                run the checks that need no grant
    --headless  with --serve: act as if nothing were granted; no hotkey, no overlay
  """

var args = Array(CommandLine.arguments.dropFirst())
if let i = args.firstIndex(of: "--headless") { args.remove(at: i); Config.headless = true }
AX.setDefaultTimeout()

switch args.first {
case "--self-test": exit(SelfTest.run() ? 0 : 1)

case "--transcribe" where args.count == 2:
  let path = args[1]
  Thread.detachNewThread {
    do {
      let r = try transcribeFile(path)
      FileHandle.standardOutput.write(encodeLine(["ok": true, "text": r.text, "ms": r.ms, "audio_s": (r.seconds * 100).rounded() / 100]))
      exit(0)
    } catch {
      let f = error as? Fail ?? Fail("failed", "\(error)")
      FileHandle.standardOutput.write(encodeLine(["ok": false, "error": f.code, "detail": f.detail]))
      exit(1)
    }
  }
  dispatchMain()

case "--rehearse" where args.count >= 3 && ["ptt", "open"].contains(args[1]):
  var limit: Double?
  if let i = args.firstIndex(of: "--hold-limit"), i + 1 < args.count { limit = Double(args[i + 1]); args.removeSubrange(i...i + 1) }
  let times = args.dropFirst(3).compactMap(Double.init), hold = limit
  var audio: [Int16] = []
  do { try readAudio(args[2]) { audio += $0 } } catch { fail((error as? Fail)?.detail ?? "\(error)", 1) }
  let t0 = monotonic(), samples = audio, open = args[1] == "open"
  Events.sink.with { $0 = { e in
    FileHandle.standardOutput.write(encodeLine(e.merging(["t": ((monotonic() - t0) * 100).rounded() / 100]) { a, _ in a }))
  } }
  Thread.detachNewThread { SpeechController.shared.rehearse(samples, handsFree: open, keys: times, holdLimit: hold); exit(0) }
  dispatchMain()

case "--dir" where args.count == 2, "--serve" where args.count == 2:
  let app = NSApplication.shared
  app.setActivationPolicy(.accessory)
  do { try Server(dir: args[1]).start() } catch { fail((error as? Fail)?.detail ?? "\(error)", 2) }
  Hotkey.install()
  app.run()

default: fail(usage, 64)
}
