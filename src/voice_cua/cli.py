"""Command line: run the agent, set up permissions, or check the setup."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from .types import Event

SETTINGS = {"ax": "Accessibility", "screen": "Screen & System Audio Recording", "mic": "Microphone"}


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="voice-cua", description=__doc__)
    sub = p.add_subparsers(dest="cmd")
    run = sub.add_parser("run", help="start the agent (default)")
    run.add_argument("--target", choices=["mac", "chrome"], default="mac",
                     help="mac: the real desktop. chrome: a separate Chrome with an empty profile")
    run.add_argument("--url", default="about:blank", help="first page for --target chrome")
    run.add_argument("--headless", action="store_true", help="no window for --target chrome")
    run.add_argument("--model", help="Hugging Face id of an MLX vision model")
    run.add_argument("--hands-free", action="store_true", help="listen all the time instead of hold-to-talk")
    run.add_argument("--no-mic", action="store_true", help="typed input only")
    run.add_argument("--wav", action="append", default=[], help="speak this audio file as a command, then exit")
    run.add_argument("--text", action="append", default=[], help="run this command, then exit")
    run.add_argument("--apple-speech", action="store_true", help="use only Apple's recognizer, without the MLX one")
    run.add_argument("--trace", action="store_true", help="save prompts and answers (includes screen text) under runs/")
    sub.add_parser("setup", help="ask macOS for the permissions the helper app needs")
    sub.add_parser("doctor", help="show what is ready and what is missing")
    return p


def main() -> None:
    argv = sys.argv[1:]
    if not argv or argv[0].startswith("-") and argv[0] not in ("-h", "--help"):
        argv = ["run", *argv]
    args = _parser().parse_args(argv)
    sys.exit({"run": run, "setup": setup, "doctor": doctor}[args.cmd](args))


def doctor(args) -> int:
    from .mac import APP, Helper

    print(f"helper app: {'ok' if APP.exists() else 'missing, run helper/build.sh'}")
    if not APP.exists():
        return 1
    h = Helper()
    perm = h.call("perm")
    h.close()
    for key, name in SETTINGS.items():
        print(f"{name}: {'granted' if perm.get(key) else 'not granted'}")
    print(f"takeover detection: {'ok' if perm.get('tap') else 'needs Accessibility'}")
    return 0 if all(perm.get(k) for k in SETTINGS) else 1


def setup(args) -> int:
    from .mac import Helper

    h = Helper()
    try:
        for key, name in SETTINGS.items():
            if h.call("perm").get(key):
                print(f"{name}: granted")
                continue
            h.call("perm_request", which=key, timeout=120)
            print(f"{name}: allow VoiceCUA in System Settings > Privacy & Security > {name}")
            for _ in range(120):
                if h.call("perm").get(key):
                    print("  granted")
                    break
                time.sleep(1)
            else:
                print("  still not granted; run setup again after allowing it")
    finally:
        h.close()
    print("Run `voice-cua doctor` to check. Screen recording can need one restart of the helper, which that does.")
    return 0


def run(args) -> int:
    from .actions import schema, system_prompt
    from .agent import Agent
    from .model import DEFAULT_MODEL, LocalModel
    from .speech import Ears

    helper = None
    scripted = [("wav", w) for w in args.wav] + [("text", t) for t in args.text]
    want_mic = not args.no_mic and not scripted
    if args.target == "mac" or want_mic:
        from .mac import Helper, MacTarget

        helper = Helper()
        perm = helper.call("perm")
        need = (["ax", "screen"] if args.target == "mac" else []) + (["mic"] if want_mic else [])
        if missing := [SETTINGS[k] for k in need if not perm.get(k)]:
            print(f"Missing permission for VoiceCUA: {', '.join(missing)}. Run `voice-cua setup`.")
            helper.close()
            return 1
    if args.target == "mac":
        target = MacTarget(helper)
    else:
        from .browser import BrowserTarget

        target = BrowserTarget(args.url, headless=args.headless)
    print("loading the model…", flush=True)
    model = LocalModel(args.model or DEFAULT_MODEL)
    model.warm_up(system_prompt(target.actions), schema([1, 2], [2]))
    ears = Ears(None)
    if (want_mic or args.wav) and not args.apple_speech:
        model.load_speech()
        ears = Ears(model.transcribe)
    trace = None
    if args.trace:
        trace = Path("runs") / f"{datetime.now():%Y%m%d-%H%M%S}.jsonl"
        trace.parent.mkdir(exist_ok=True)
    agent = Agent(target, model, log=lambda s: print(s, flush=True), trace=trace, ears=ears)
    try:
        target.start(agent.handle)
        if helper and args.target == "chrome":
            helper.on_event = agent.handle
        if scripted:
            return _scripted(agent, scripted)
        if helper and want_mic:
            helper.call("listen_mode", mode="open" if args.hands_free else "ptt")
            print("Listening all the time." if args.hands_free else "Hold ctrl+option+space and speak.")
        print("Or type a command here. 'stop' or Esc Esc stops. Ctrl-C quits.")
        for line in sys.stdin:
            agent.handle(Event("final", {"text": line}))
    except KeyboardInterrupt:
        pass
    finally:
        agent.close()
        target.close()
        if helper and args.target == "chrome":
            helper.close()
        model.close()
    return 0


def _scripted(agent, commands: list[tuple[str, str]]) -> int:
    from .mac import read_pcm, transcribe

    ok = True
    for kind, value in commands:
        ms = 0
        if kind == "wav":
            quick, ms = transcribe(value)
            value = agent.ears.best(quick, read_pcm(value))
        print(f"you: {value}" + (f"  (heard in {ms} ms)" if ms else ""))
        task = agent.submit(value)
        if task is None:
            continue
        while not task.finished.wait(0.2):
            if agent.state == "paused":  # a question nobody is here to answer
                agent.submit("stop")
        print(f"{task.turns} turns, first action after {task.first_action_s or 0:.1f} s, "
              f"model {task.model_s:.1f} s, total {time.monotonic() - task.started:.1f} s")
        ok &= task.outcome == "done"
    return 0 if ok else 1


if __name__ == "__main__":
    main()
