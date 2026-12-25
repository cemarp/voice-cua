#!/usr/bin/env python3
"""Drives `VoiceCUA --serve` over its socket. Needs no macOS permission and acts on nothing.

usage: test_protocol.py [binary] [--real-grants]
Without --real-grants the helper runs --headless, as if nothing were granted.
"""
import atexit, json, os, shutil, socket, stat, subprocess, sys, tempfile, time

args = [a for a in sys.argv[1:] if not a.startswith("--")]
here = os.path.dirname(os.path.abspath(__file__))
BIN = args[0] if args else f"{here}/build/VoiceCUA.app/Contents/MacOS/VoiceCUA"
HEADLESS = [] if "--real-grants" in sys.argv else ["--headless"]
TOKEN = "0123456789abcdef0123456789abcdef"
fails = 0


def ok(cond, what, got=""):
    global fails
    fails += not cond
    print(("ok   " if cond else "FAIL ") + what + (f"  -> {got}" if got != "" else ""))


class Helper:
    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix="vc")
        atexit.register(shutil.rmtree, self.dir, ignore_errors=True)
        fd = os.open(f"{self.dir}/token", os.O_CREAT | os.O_WRONLY, 0o600)
        os.write(fd, TOKEN.encode()); os.close(fd)
        self.p = subprocess.Popen([BIN, "--serve", self.dir, *HEADLESS])
        self.path, self.n, self.events = f"{self.dir}/s", 1, []
        for _ in range(200):
            if os.path.exists(self.path): break
            time.sleep(0.05)
        time.sleep(0.1)

    def connect(self):
        self.s = socket.socket(socket.AF_UNIX); self.s.settimeout(20); self.s.connect(self.path)
        self.f = self.s.makefile("rb")

    def raw(self, b):
        self.s.sendall(b)
        while line := self.f.readline():
            m = json.loads(line)
            if "ev" not in m: return m
            self.events.append(m)
        return None

    def __call__(self, op, **kw):
        self.n += 1
        r = self.raw(json.dumps({"id": self.n, "op": op, **kw}).encode() + b"\n")
        assert r is None or r["id"] == self.n, r
        return r


h = Helper()
mode = os.stat(h.path).st_mode
ok(stat.S_ISSOCK(mode) and stat.S_IMODE(mode) == 0o600, "socket mode", oct(mode))
for name, line in [("bad token", {"id": 1, "op": "hello", "token": "x" * 32}), ("no hello first", {"id": 1, "op": "perm"})]:
    h.connect(); ok(h.raw(json.dumps(line).encode() + b"\n") is None, f"{name} closes the connection")
h.connect(); ok(h.raw(b"garbage\n") is None, "garbage closes the connection")
h.connect(); r = h.raw(json.dumps({"id": 1, "op": "hello", "token": TOKEN}).encode() + b"\n")
ok(r == {"id": 1, "ok": True, "version": 1}, "hello", r)
try:
    c = socket.socket(socket.AF_UNIX); c.connect(h.path); ok(False, "a second client is refused")
except OSError as e: ok(True, "a second client is refused", e)

r = h("perm"); ok(r["ok"] and {"ax", "screen", "mic", "listen", "tap", "hotkey"} <= r.keys(), "perm", r)
granted = r["ax"]
if not granted:
    r = h("arm"); ok(r["error"] == "no_tap", "arm without a tap", r)
    r = h("observe"); ok(r["error"] == "no_permission", "observe", r)
if not r.get("screen"): r = h("shot", scope="display"); ok(r["error"] in ("no_permission",), "shot", r)
for op, kw in [("click", dict(x=1, y=1)), ("type", dict(text="x")), ("key", dict(combo="return")), ("press", dict(snapshot=1, el=1)),
               ("set_text", dict(snapshot=1, el=1, text="x")), ("scroll", dict(direction="down", amount=1)),
               ("menu", dict(path=["File"])), ("open_app", dict(name="Safari")), ("open_url", dict(url="https://example.com"))]:
    r = h(op, **kw); ok(r["error"] == "stale_epoch", f"{op} without an epoch", r)
    r = h(op, epoch=0, **kw); ok(r["error"] == "stopped", f"{op} with epoch 0, never armed", r["error"])
r = h("click", epoch=99, x=1, y=1); ok(r["error"] == "stale_epoch", "click with a wrong epoch", r)
r = h("halt", why="test"); ok(r["ok"], "halt", r)
r = h("apps"); ok(r["ok"] and "Finder" in r["running"] and "Safari" in r["installed"], "apps", f"{len(r['running'])} running, {len(r['installed'])} installed")
if HEADLESS:
    r = h("hud", state="acting", text="hi", highlight=[1, 2, 3, 4]); ok(r["ok"], "hud", r)
    r = h("listen_start"); ok(r["error"] == "no_permission", "listen_start", r)
    r = h("listen_mode", mode="open"); ok(r["error"] == "no_permission", "listen_mode open", r)
r = h("hud", state="party"); ok(r["error"] == "bad_request", "hud with an unknown state", r)
ok(h("listen_stop")["ok"] and h("listen_mode", mode="ptt")["ok"], "listen_stop, listen_mode ptt")
r = h("nonsense"); ok(r["error"] == "unknown_op", "unknown op", r)
r = h.raw(b"{broken\n"); ok(r["error"] == "bad_request" and r["id"] is None, "broken JSON after hello", r)
r = h("perm_request", which="everything"); ok(r["error"] == "bad_request", "perm_request with a bad kind", r)

wav = f"{h.dir}/x.aiff"
subprocess.run(["say", "-o", wav, "Open Safari and then click the second tab."], check=True)
h.s.sendall(json.dumps({"id": 900, "op": "transcribe_file", "path": wav}).encode() + b"\n")
t = time.time(); h.s.sendall(b'{"id":901,"op":"halt"}\n')
first, second = json.loads(h.f.readline()), json.loads(h.f.readline())
ok(first["id"] == 901, "halt does not wait behind a slow request", first)
ok(second.get("text", "").startswith("Open Safari"), "transcribe_file", second)
r = h("transcribe_file", path="/nope"); ok(r["error"] == "not_found", "transcribe_file, no file", r)

t = time.time(); h.f.close(); h.s.close(); rc = h.p.wait(5)
ok(rc == 0 and not os.path.exists(h.path), "exits when the client leaves", f"rc {rc} after {time.time() - t:.2f} s")

h = Helper(); t = time.time(); rc = h.p.wait(30)
ok(rc == 0 and 15 < time.time() - t < 25, "exits without a hello", f"after {time.time() - t:.1f} s")

h = Helper(); h.p.kill(); h.p.wait(); os.chmod(h.dir, 0o755)
r = subprocess.run([BIN, "--serve", h.dir, *HEADLESS], capture_output=True, text=True)
ok(r.returncode == 2, "refuses an open directory", r.stderr.strip())
print("events:", h.events)
print("FAILED" if fails else "all passed", fails or "")
sys.exit(fails > 0)
