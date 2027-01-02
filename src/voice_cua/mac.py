"""The real Mac, through VoiceCUA.app. See docs/protocol.md."""

from __future__ import annotations

import base64
import io
import itertools
import json
import os
import queue
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Callable

from PIL import Image

from .actions import ALL_ACTIONS
from .types import ActionError, Element, Event, Frame, Observation, Shot, Stopped

ROOT = Path(__file__).resolve().parents[2]
APP = Path(os.environ.get("VOICE_CUA_HELPER", ROOT / "helper" / "build" / "VoiceCUA.app"))


class HelperError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


class Helper:
    """Connection to the helper app. Events are delivered on their own thread, so handlers may make requests."""

    def __init__(self, on_event: Callable[[Event], None] = lambda e: None, headless: bool = False):
        if not APP.exists():
            raise RuntimeError(f"{APP} is missing. Run helper/build.sh first.")
        self.on_event = on_event
        self._ids = itertools.count(1)
        self._replies: dict[int, queue.Queue] = {}
        self._events: queue.Queue = queue.Queue()
        self._write = threading.Lock()
        self._closed = False
        self._dir = Path(tempfile.mkdtemp(prefix="vcua-", dir="/tmp"))  # short path: sockets allow 104 bytes
        token = secrets.token_hex(32)
        fd = os.open(self._dir / "token", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(token)
        self._proc = None
        if headless:  # from this shell, with every permission treated as absent (tests)
            self._proc = subprocess.Popen([APP / "Contents/MacOS/VoiceCUA", "--serve", str(self._dir), "--headless"])
        else:  # `open` makes the app itself responsible for its permissions, not the terminal
            subprocess.run(["open", "-n", "-g", str(APP), "--args", "--dir", str(self._dir)], check=True)
        path = self._dir / "s"
        for _ in range(200):
            try:
                self._sock = socket.socket(socket.AF_UNIX)
                self._sock.connect(str(path))
                break
            except OSError:
                self._sock.close()
                time.sleep(0.05)
        else:
            shutil.rmtree(self._dir, ignore_errors=True)
            raise RuntimeError("the helper app did not start")
        threading.Thread(target=self._read, name="helper-read", daemon=True).start()
        threading.Thread(target=self._dispatch, name="helper-events", daemon=True).start()
        self.call("hello", token=token)

    def _read(self) -> None:
        try:
            for line in self._sock.makefile("rb"):
                m = json.loads(line)
                if "ev" in m:
                    self._events.put(Event(m.pop("ev"), m))
                elif q := self._replies.get(m.get("id")):
                    q.put(m)
        except (OSError, ValueError):
            pass
        if not self._closed:
            self._events.put(Event("stop", {"why": "helper_exited"}))
        self._closed = True
        for q in list(self._replies.values()):
            q.put({"ok": False, "error": "helper_exited"})
        self._events.put(None)

    def _dispatch(self) -> None:
        while (ev := self._events.get()) is not None:
            self.on_event(ev)

    def call(self, op: str, timeout: float = 15, **args) -> dict:
        if self._closed:
            raise HelperError("helper_exited")
        n = next(self._ids)
        q = self._replies[n] = queue.Queue()
        try:
            with self._write:
                self._sock.sendall(json.dumps({"id": n, "op": op, **args}).encode() + b"\n")
            m = q.get(timeout=timeout)
        except queue.Empty:
            raise HelperError("timeout", op) from None
        except OSError as e:
            raise HelperError("helper_exited", str(e)) from None
        finally:
            self._replies.pop(n, None)
        if not m.get("ok"):
            raise HelperError(m.get("error", "unknown"), m.get("detail", ""))
        return m

    def close(self) -> None:
        self._closed = True
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()
        if self._proc:
            self._proc.wait(timeout=5)
        shutil.rmtree(self._dir, ignore_errors=True)


class MacTarget:
    actions = ALL_ACTIONS

    def __init__(self, helper: Helper):
        self.helper = helper
        self._epoch = -1
        self._apps: tuple[float, list[str]] = (0, [])
        self._scroll_at: dict = {}

    def start(self, on_event: Callable[[Event], None]) -> None:
        self.helper.on_event = on_event

    def close(self) -> None:
        self.helper.close()

    def arm(self) -> None:
        self._epoch = self.helper.call("arm")["epoch"]

    def halt(self, why: str) -> None:
        try:
            self.helper.call("halt", why=why, timeout=2)
        except HelperError:
            pass  # a helper that is gone cannot act either

    def _act(self, op: str, timeout: float = 30, **args) -> dict:
        try:
            return self.helper.call(op, timeout=timeout, epoch=self._epoch, **args)
        except HelperError as e:
            if e.code in ("stopped", "stale_epoch"):
                raise Stopped(e.code) from None
            if e.code in ("helper_exited", "no_permission", "no_tap"):
                raise
            raise ActionError("that element is no longer on screen" if e.code == "stale_element" else str(e)) from None

    def observe(self) -> Observation:
        d = self.helper.call("observe")
        (x, y, w, h), (wx, wy, ww, wh) = d.get("scroll_frame") or (0, 0, 0, 0), d.get("frame") or (0, 0, 0, 0)
        x1, y1, x2, y2 = max(x, wx), max(y, wy), min(x + w, wx + ww), min(y + h, wy + wh)
        self._scroll_at = {"x": (x1 + x2) / 2, "y": (y1 + y2) / 2} if x2 > x1 and y2 > y1 else {}
        fields = Element.__dataclass_fields__
        els = [Element(**{k: tuple(v) if k == "frame" else v for k, v in e.items() if k in fields})
               for e in d["elements"]]
        return Observation(d["snapshot"], d.get("app", ""), d.get("window", ""), tuple(d.get("frame") or (0, 0, 0, 0)),
                           els, d.get("bundle", ""), d.get("complete", True), d.get("secure_input", False),
                           more_above=d.get("more_above"), more_below=d.get("more_below"))

    def shot(self, max_side: int = 1280) -> Shot:
        try:
            d = self.helper.call("shot", scope="window", max_side=max_side)
        except HelperError as e:
            if e.code in ("helper_exited", "no_permission"):
                raise
            raise ActionError(str(e)) from None  # no window yet, or busy: not a reason to give up
        return Shot(Image.open(io.BytesIO(base64.b64decode(d["jpeg"]))).convert("RGB"), tuple(d["frame"]))

    def apps(self) -> list[str]:
        now = time.monotonic()
        if now - self._apps[0] > 10:
            self._apps = (now, self.helper.call("apps").get("running", []))
        return self._apps[1]

    def press(self, obs: Observation, e: Element) -> bool:
        return bool(self._act("press", snapshot=obs.snapshot, el=e.el).get("uncertain"))

    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None:
        self._act("click", x=x, y=y, button=button, count=count)

    def set_text(self, obs: Observation, e: Element, text: str) -> None:
        self._act("set_text", snapshot=obs.snapshot, el=e.el, text=text)

    def type(self, text: str) -> None:
        self._act("type", text=text)

    def key(self, combo: str) -> None:
        self._act("key", combo=combo)

    def scroll(self, direction: str, x: float | None = None, y: float | None = None) -> None:
        at = self._scroll_at if x is None or y is None else {"x": x, "y": y}
        self._act("scroll", direction=direction, amount=12, **at)

    def open_app(self, name: str) -> str:
        return self._act("open_app", name=name).get("app", name)

    def open_url(self, url: str) -> None:
        self._act("open_url", url=url)

    def menu(self, path: list[str]) -> bool:
        return bool(self._act("menu", path=path).get("uncertain"))

    def hud(self, state: str, text: str, highlight: Frame | None = None) -> None:
        try:
            self.helper.call("hud", state=state, text=text[:200], timeout=2,
                             **({"highlight": list(highlight)} if highlight else {}))
        except HelperError:
            pass


def transcribe(path: str | Path) -> tuple[str, int]:
    """Speech to text for an audio file, on this Mac. Needs no permissions."""
    r = subprocess.run([APP / "Contents/MacOS/VoiceCUA", "--transcribe", str(path)], capture_output=True, text=True,
                       timeout=60)
    if r.returncode:
        raise RuntimeError(f"transcription failed: {r.stderr.strip()[-300:]}")
    d = json.loads(r.stdout.strip().splitlines()[-1])
    return d["text"], int(d.get("ms", 0))


def read_pcm(path: str | Path) -> bytes:
    """An audio file as 16 kHz mono Int16. Uses afconvert, which every Mac has."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "a.wav"
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(path), str(out)], check=True,
                       capture_output=True)
        with wave.open(str(out)) as w:
            return w.readframes(w.getnframes())
