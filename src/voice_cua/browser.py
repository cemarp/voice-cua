"""A Chrome target driven over the DevTools protocol. Needs no macOS permissions and uses its own empty profile."""

from __future__ import annotations

import base64
import io
import itertools
import json
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable

from PIL import Image
from websockets.sync.client import connect

from .types import ActionError, Element, Event, Frame, Observation, Shot, Stopped

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# Visible, unobscured controls plus the text around them, in document order.
_OBSERVE = r"""
(() => {
  const W = innerWidth, H = innerHeight, out = [], refs = [];
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const ROLES = new Set(['button','link','checkbox','radio','switch','tab','menuitem','menuitemcheckbox','menuitemradio','option','combobox','textbox','searchbox','slider','spinbutton','treeitem']);
  const roleOf = el => {
    const r = el.getAttribute('role'); if (r && ROLES.has(r)) return r === 'textbox' ? 'textfield' : r;
    const t = el.tagName;
    if (t === 'A' && el.href) return 'link';
    if (t === 'BUTTON' || t === 'SUMMARY') return 'button';
    if (t === 'SELECT') return 'dropdown';
    if (t === 'TEXTAREA' || el.isContentEditable && !el.parentElement?.isContentEditable) return 'textfield';
    if (t === 'INPUT') {
      const k = el.type;
      if (k === 'hidden') return null;
      if (k === 'checkbox' || k === 'radio') return k;
      if (['button','submit','reset','image','file','color'].includes(k)) return 'button';
      if (k === 'range') return 'slider';
      return k === 'search' ? 'searchbox' : 'textfield';
    }
    if (t === 'CANVAS') return null;
    if (el.onclick || el.hasAttribute('onclick')) return 'button';
    return null;
  };
  const pressed = el => {
    const s = el.getAttribute('aria-pressed') ?? el.getAttribute('aria-checked') ?? el.getAttribute('aria-selected');
    return s === 'true' ? true : s === 'false' ? false : null;
  };
  const groupOf = el => {
    const g = el.closest('[role=radiogroup],[role=group],[role=listbox],[role=menu],[role=tablist],fieldset');
    if (!g || g === el) return '';
    const by = g.getAttribute('aria-labelledby');
    return clean(g.getAttribute('aria-label') || (by && by.split(' ').map(i => document.getElementById(i)?.textContent).join(' '))
      || g.querySelector(':scope > legend')?.textContent || '');
  };
  // The form that a control belongs to: a real one, or the smallest part of the page with both a field and a button.
  const FIELD = 'select,textarea,input:not([type=hidden]):not([type=button]):not([type=submit]):not([type=reset])', parts = [];
  const presses = b => { const s = clean(b.getAttribute('aria-label') || b.textContent || b.value);
    return s.length > 2 && !b.hasAttribute('aria-pressed') && !/^(switch|radio|tab|checkbox|option)$/.test(b.getAttribute('role') || '') && !/^(more|fewer|less|increase|decrease|plus|minus|one |add one)/i.test(s); };
  const many = new Map();
  const formOf = el => {
    let f = el.closest('form,dialog,[role=dialog]');
    const ends = p => { if (!many.has(p)) many.set(p, [...p.querySelectorAll('button,input[type=submit],input[type=button]')].filter(presses).length);
      return many.get(p); };
    if (!f) {
      let p = el.parentElement;
      while (p && p !== document.body && !(p.querySelector(FIELD) && ends(p))) p = p.parentElement;
      if (p && p !== document.body) f = p;
      // Up to the part with a heading, as long as that brings in more fields and no more buttons.
      while (f && !f.querySelector('h1,h2,h3,h4,h5,h6,legend') && f.parentElement && f.parentElement !== document.body && ends(f.parentElement) === ends(f)) f = f.parentElement;
    }
    if (!f) return 0;
    if (!parts.includes(f)) parts.push(f);
    return parts.indexOf(f) + 1;
  };
  const nameOf = (el, role) => {
    const by = el.getAttribute('aria-labelledby');
    let n = el.getAttribute('aria-label') || (by && by.split(' ').map(i => document.getElementById(i)?.textContent).join(' '));
    if (!clean(n) && el.labels?.length) n = [...el.labels].map(l => {
      const c = l.cloneNode(true); c.querySelectorAll('select,textarea,input,button').forEach(x => x.remove()); return c.textContent; }).join(' ');
    if (!clean(n) && el.tagName === 'INPUT' && role === 'button') n = el.value;
    if (!clean(n) && !['textfield','searchbox','dropdown'].includes(role)) n = el.innerText || el.querySelector('img[alt]')?.alt;
    return clean(n || el.placeholder || el.title || el.name || '');
  };
  const visible = (el, r) => {
    if (r.width < 2 || r.height < 2 || r.bottom <= 0 || r.right <= 0 || r.top >= H || r.left >= W) return false;
    const s = getComputedStyle(el); return s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0';
  };
  const top = (x, y) => {
    let hit = document.elementFromPoint(x, y);
    while (hit?.shadowRoot?.elementFromPoint(x, y) && hit.shadowRoot.elementFromPoint(x, y) !== hit) hit = hit.shadowRoot.elementFromPoint(x, y);
    return hit;
  };
  // Where to click. The middle of a link that wraps over two lines can lie outside the link.
  const spot = el => {
    const all = [...el.getClientRects()].filter(r => r.width >= 2 && r.height >= 2);
    if (all.length > 1) for (const r of all) {
      const hit = top((Math.max(r.left, 0) + Math.min(r.right, innerWidth)) / 2, (r.top + r.bottom) / 2);
      if (hit && (hit === el || el.contains(hit))) return r;
    }
    return el.getBoundingClientRect();
  };
  const reachable = (el, r) => {
    const x = Math.min(W - 1, Math.max(0, (Math.max(r.left, 0) + Math.min(r.right, W)) / 2));
    const y = Math.min(H - 1, Math.max(0, (Math.max(r.top, 0) + Math.min(r.bottom, H)) / 2));
    const hit = top(x, y);
    return !hit || el === hit || el.contains(hit) || hit.contains(el) && !hit.matches('dialog,[role=dialog]') || [...(el.labels || [])].some(l => l.contains(hit));
  };
  const active = (() => { let a = document.activeElement; while (a?.shadowRoot?.activeElement) a = a.shadowRoot.activeElement; return a; })();
  const add = (el, r, o) => { out.push({el: refs.length, frame: [r.left, r.top, r.width, r.height], ...o}); refs.push(new WeakRef(el)); };
  const scrolls = el => el.scrollHeight > el.clientHeight + 4 && el.tagName !== 'TEXTAREA' && /auto|scroll/.test(getComputedStyle(el).overflowY);
  const panes = [];
  const walk = (node, inside) => {
    for (const el of node.children || []) {
      if (['SCRIPT','STYLE','NOSCRIPT','TEMPLATE','SVG','svg','OPTION'].includes(el.tagName) || out.length > 1200) continue;
      if (el.getAttribute('aria-hidden') === 'true') continue;
      const role = inside ? null : roleOf(el), r = role ? spot(el) : el.getBoundingClientRect();
      if (scrolls(el) && r.width > 100 && r.height > 100 && visible(el, r)) panes.push([el, r]);
      if (role && visible(el, r) && reachable(el, r)) {
        const editable = ['textfield','searchbox','dropdown'].includes(role) || role === 'combobox' && 'value' in el;
        const secure = el.type === 'password';
        let value = '';
        if (el.tagName === 'SELECT') value = clean(el.selectedOptions[0]?.textContent) + ' (options: ' + [...el.options].slice(0, 12).map(o => clean(o.textContent)).join(', ') + ')';
        else if (['checkbox','radio','switch'].includes(role)) value = (el.checked ?? el.getAttribute('aria-checked') === 'true') ? 'checked' : 'not checked';
        else if (editable && !secure) value = clean('value' in el ? el.value : el.innerText);
        else if (el.getAttribute('aria-selected') === 'true') value = 'selected';
        else if (el.getAttribute('aria-expanded')) value = el.getAttribute('aria-expanded') === 'true' ? 'expanded' : 'collapsed';
        const kind = {date: ' (like 2026-05-31)', time: ' (like 14:30)', month: ' (like 2026-05)'}[el.type] || '';
        add(el, r, {role, label: nameOf(el, role) + kind, value, enabled: !el.disabled && el.getAttribute('aria-disabled') !== 'true',
          focused: el === active, pressable: !editable, editable: editable && !el.readOnly, secure,
          hint: editable && !secure ? clean(el.placeholder || '') : '', chosen: pressed(el),
          group: editable ? '' : groupOf(el), form: formOf(el),
          submits: role === 'button' && !!el.form && ['submit', 'image'].includes(el.type)});
      } else if (el.tagName === 'CANVAS' && visible(el, r)) {
        add(el, r, {role: 'picture', label: clean(el.getAttribute('aria-label')) || 'drawing with parts that are not listed; use look', value: '', enabled: true, focused: false, pressable: false, editable: false, secure: false});
      } else if (!role && !inside && visible(el, r)) {
        const own = clean([...el.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join(' '));
        const of = el.closest('label'), label = of && of.control;  // the text of a label is in the name of its control
        if (own && !label && reachable(el, r)) add(el, r, {role: /^H[1-6]$/.test(el.tagName) ? 'heading' : 'text', label: own, value: '', enabled: true, focused: false, pressable: false, editable: false, secure: false});
      }
      walk(el, inside || role && role !== 'combobox' && el.tagName !== 'SUMMARY' && !el.querySelector('button,a[href],input,select,textarea'));
      if (el.shadowRoot) walk(el.shadowRoot, inside);
    }
  };
  walk(document.body || document.documentElement, false);
  // The body scrolls by itself only when the root element does not pass its overflow on to the window.
  const own = document.body && getComputedStyle(document.documentElement).overflowY !== 'visible' && scrolls(document.body);
  if (own) panes.push([document.body, document.body.getBoundingClientRect()]);
  // Many web apps scroll a part of the page and not the document. Report what the wheel would move.
  const page = document.documentElement;
  let above = scrollY > 4, below = scrollY + H < page.scrollHeight - 4 && !own, at = [W / 2, H / 2];
  const chain = p => { const c = []; for (let el = top(...p); el; el = el.parentElement || el.getRootNode().host)
    if (el !== page && (el !== document.body || own) && scrolls(el)) c.push(el); return c; };
  if (!above && !below) {
    let most = 0, best = null;
    for (const [el, r] of panes) {
      const x1 = Math.max(r.left, 0), y1 = Math.max(r.top, 0), x2 = Math.min(r.right, W), y2 = Math.min(r.bottom, H);
      const p = [(x1 + x2) / 2, (y1 + y2) / 2], size = (x2 - x1) * (y2 - y1);
      if (size > most && chain(p).includes(el)) { most = size; best = [el, p]; }  // covered panes do not get the wheel
    }
    if (best && !chain(at).includes(best[0])) at = best[1];
  }
  for (const el of chain(at)) { above ||= el.scrollTop > 4; below ||= el.scrollTop + el.clientHeight < el.scrollHeight - 4; }
  if (top(...at)?.tagName === 'IFRAME') { above ||= null; below ||= null; }  // cannot be seen into
  window.__vc = {snap: (window.__vc?.snap || 0) + 1, refs, spot};
  return JSON.stringify({snapshot: window.__vc.snap, title: document.title, url: location.href, w: W, h: H, elements: out, above, below, at});
})()
"""

_FIND = """((snap, i) => { const v = window.__vc, el = v && v.snap === snap && v.refs[i]?.deref();
  return el && el.isConnected ? el : null; })(%d, %d)"""

_KEYS = {
    "return": ("Enter", 13, "\r"), "enter": ("Enter", 13, "\r"), "tab": ("Tab", 9, ""), "escape": ("Escape", 27, ""),
    "esc": ("Escape", 27, ""), "delete": ("Backspace", 8, ""), "backspace": ("Backspace", 8, ""),
    "forwarddelete": ("Delete", 46, ""), "space": (" ", 32, " "), "up": ("ArrowUp", 38, ""),
    "down": ("ArrowDown", 40, ""), "left": ("ArrowLeft", 37, ""), "right": ("ArrowRight", 39, ""),
    "pageup": ("PageUp", 33, ""), "pagedown": ("PageDown", 34, ""), "home": ("Home", 36, ""), "end": ("End", 35, ""),
}
_MODS = {"option": 1, "ctrl": 2, "cmd": 4, "shift": 8}
_EDITING = {"a": "selectAll", "c": "copy", "v": "paste", "x": "cut", "z": "undo"}


class BrowserTarget:
    actions = ("click", "fill", "type", "key", "scroll", "open_url", "wait")

    def __init__(self, url: str = "about:blank", headless: bool = False, size: tuple[int, int] = (1280, 800)):
        self.url, self.headless, self.size = url, headless, size
        self._ids = itertools.count(1)
        self._waiting: dict[int, dict] = {}
        self._cv = threading.Condition()
        self._stopped = True
        self._dialog: dict | None = None
        self._page = self._session = ""
        self._attached = ""
        self._scroll_at: list[float] | None = None
        self._closed = False
        self.on_hud: Callable[[str, str], None] | None = None

    # lifecycle --------------------------------------------------------------

    def start(self, on_event: Callable[[Event], None]) -> None:
        self._profile = tempfile.mkdtemp(prefix="voice-cua-chrome-")
        w, h = self.size
        args = [CHROME, f"--user-data-dir={self._profile}", "--remote-debugging-port=0", "--no-first-run",
                "--no-default-browser-check", "--disable-sync", "--use-mock-keychain", f"--window-size={w},{h}"]
        self._proc = subprocess.Popen(args + (["--headless=new"] if self.headless else []) + ["about:blank"],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port = Path(self._profile, "DevToolsActivePort")
        for _ in range(300):
            if port.exists() and len(lines := port.read_text().split("\n")) > 1:
                break
            time.sleep(0.05)
        else:
            self.close()
            raise RuntimeError("Chrome did not start")
        self._ws = connect(f"ws://127.0.0.1:{lines[0]}{lines[1]}", max_size=None)
        threading.Thread(target=self._read, name="cdp", daemon=True).start()
        self._call("Target.setDiscoverTargets", {"discover": True}, session="")
        pages = self._call("Target.getTargets", session="")["targetInfos"]
        self._attach(next(t["targetId"] for t in pages if t["type"] == "page"))
        if self.url != "about:blank":
            self._navigate(self.url)

    def close(self) -> None:
        self._closed = True
        self.halt("closed")
        if getattr(self, "_ws", None):
            self._ws.close()
        self._proc.terminate()
        try:
            self._proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        shutil.rmtree(self._profile, ignore_errors=True)

    def _read(self) -> None:
        try:
            for raw in self._ws:
                self._on_message(json.loads(raw))
        except Exception:  # noqa: BLE001 - the socket is gone; waiting calls time out or fail below
            pass
        with self._cv:
            self._closed = True
            self._cv.notify_all()

    def _on_message(self, m: dict) -> None:
        with self._cv:
            if "id" in m:
                if m["id"] in self._waiting:
                    self._waiting[m["id"]] = m
            elif m["method"] == "Page.javascriptDialogOpening":
                self._dialog = {**m["params"], "session": m.get("sessionId", "")}
            elif m["method"] == "Page.javascriptDialogClosed":
                self._dialog = None
            elif m["method"] == "Target.targetCreated":
                info = m["params"]["targetInfo"]
                if info["type"] == "page" and info.get("openerId"):
                    self._page = info["targetId"]  # follow links that open a new tab
            elif m["method"] == "Target.targetDestroyed" and m["params"]["targetId"] == self._page:
                self._page = ""
                if self._dialog and self._dialog["session"] == self._session:
                    self._dialog = None
            self._cv.notify_all()

    def _call(self, method: str, params: dict | None = None, session: str | None = None, timeout: float = 10,
              dialog_ok: bool = False, stoppable: bool = False) -> dict:
        n = next(self._ids)
        msg = {"id": n, "method": method, "params": params or {}}
        session = self._session if session is None else session
        if session:
            msg["sessionId"] = session
        with self._cv:
            self._waiting[n] = {}
            self._ws.send(json.dumps(msg))
            # An open JavaScript dialog blocks the reply to whatever opened it.
            done = self._cv.wait_for(lambda: self._waiting[n] or self._closed or (dialog_ok and self._dialog)
                                     or (stoppable and self._stopped), timeout)
            m = self._waiting.pop(n)
        if not m and stoppable and self._stopped:
            raise Stopped("halted")
        if m and "error" in m:
            raise ActionError(m["error"]["message"])
        if not done or self._closed and not m:
            raise ActionError(f"the browser did not answer ({method})")
        return m.get("result", {})

    def _attach(self, target: str) -> None:
        s = self._call("Target.attachToTarget", {"targetId": target, "flatten": True}, session="")["sessionId"]
        self._call("Page.enable", session=s)
        self._call("Runtime.enable", session=s)
        self._page = self._attached = target
        self._session = s

    def _follow(self) -> None:
        if not self._page:
            pages = [t for t in self._call("Target.getTargets", session="")["targetInfos"] if t["type"] == "page"]
            self._page = pages[0]["targetId"] if pages else self._call(
                "Target.createTarget", {"url": "about:blank"}, session="")["targetId"]  # the last tab was closed
        if self._page != self._attached:
            self._attach(self._page)

    def _eval(self, js: str, by_value: bool = True, **kw):
        r = self._call("Runtime.evaluate", {"expression": js, "returnByValue": by_value, "userGesture": True}, **kw)
        if "exceptionDetails" in r:
            raise ActionError(r["exceptionDetails"].get("exception", {}).get("description", "page error")[:200])
        return r.get("result", {}).get("value")

    # control ----------------------------------------------------------------

    def arm(self) -> None:
        self._stopped = False

    def halt(self, why: str) -> None:
        with self._cv:
            self._stopped = True
            self._cv.notify_all()

    def _go(self) -> None:
        if self._stopped:
            raise Stopped("halted")

    # seeing -----------------------------------------------------------------

    def observe(self) -> Observation:
        if not self._dialog:  # a dialog can block the tab it opened, and has to be answered first
            self._follow()
        w, h = self.size
        if self._dialog:
            d = self._dialog
            names = ["OK"] if d["type"] == "alert" else ["OK", "Cancel"]
            els = [Element(-1, "text", d["message"])]
            els += [Element(-2 - i, "button", n, pressable=True, frame=(0, 0, 1, 1)) for i, n in enumerate(names)]
            return Observation(-1, "Chrome", f"{d['type']} dialog", (0, 0, w, h), els, "com.google.Chrome", url=d["url"])
        for _ in range(5):
            try:
                d = json.loads(self._eval(_OBSERVE, timeout=5, dialog_ok=True) or "null")
                break
            except ActionError:  # the page is being replaced
                d = None
                time.sleep(0.2)
        if d is None:
            return self.observe() if self._dialog else Observation(0, "Chrome", "", (0, 0, w, h), [], url="")
        self._scroll_at = d["at"]
        els = [Element(**{**e, "frame": tuple(e["frame"])}) for e in d["elements"]]
        return Observation(d["snapshot"], "Chrome", d["title"], (0, 0, d["w"], d["h"]), els, "com.google.Chrome",
                           url=d["url"], more_above=d["above"], more_below=d["below"])

    def shot(self, max_side: int = 1280) -> Shot:
        self._follow()
        w, h = json.loads(self._eval("JSON.stringify([innerWidth, innerHeight])"))
        data = self._call("Page.captureScreenshot", {"format": "jpeg", "quality": 85})["data"]
        image = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")
        image.thumbnail((max_side, max_side))
        return Shot(image, (0, 0, w, h))

    def apps(self) -> list[str]:
        return []

    def hud(self, state: str, text: str, highlight: Frame | None = None) -> None:
        if self.on_hud:
            self.on_hud(state, text)

    # acting -----------------------------------------------------------------

    def press(self, obs: Observation, e: Element) -> None:
        self._go()
        if obs.snapshot == -1:
            if not (d := self._dialog):
                raise ActionError("the dialog is gone")
            self._call("Page.handleJavaScriptDialog", {"accept": e.label == "OK"}, session=d["session"] or None)
            return
        box = self._eval(f"""(() => {{ const el = {_FIND % (obs.snapshot, e.el)}; if (!el) return null;
            const r = window.__vc.spot(el); return JSON.stringify([r.left, r.top, r.width, r.height]); }})()""")
        if not box:
            raise ActionError("that element is no longer on the page")
        x, y, w, h = json.loads(box)
        sw, sh = obs.frame[2], obs.frame[3]
        self.click((max(x, 0) + min(x + w, sw)) / 2, (max(y, 0) + min(y + h, sh)) / 2)

    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None:
        self._go()
        base = {"x": x, "y": y, "button": button}
        self._call("Input.dispatchMouseEvent", {**base, "type": "mouseMoved", "button": "none"}, dialog_ok=True)
        for n in range(1, count + 1):
            for kind in ("mousePressed", "mouseReleased"):
                self._call("Input.dispatchMouseEvent", {**base, "type": kind, "clickCount": n}, dialog_ok=True)

    def set_text(self, obs: Observation, e: Element, text: str) -> None:
        self._go()
        r = self._eval(f"""(() => {{ const el = {_FIND % (obs.snapshot, e.el)}; if (!el) return 'gone';
            if (el.type === 'password') return 'secure';
            if (el.tagName === 'SELECT') {{
              const want = {json.dumps(text.strip().lower())}, all = [...el.options], t = o => o.textContent.trim().toLowerCase();
              const o = all.find(o => t(o) === want) || all.find(o => t(o).startsWith(want)) || all.find(o => t(o).includes(want));
              if (!o || !want) return 'no option'; el.value = o.value;
              for (const n of ['input', 'change']) el.dispatchEvent(new Event(n, {{bubbles: true}})); return 'set'; }}
            el.focus();
            if (['date','time','month','week','datetime-local','number','color'].includes(el.type)) {{
              Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, {json.dumps(text)});
              for (const n of ['input', 'change']) el.dispatchEvent(new Event(n, {{bubbles: true}}));
              return el.value ? 'set' : 'write a ' + el.type + ' like ' + ({{date: '2026-05-31', time: '14:30', month: '2026-05', number: '12'}}[el.type] || 'the current value'); }}
            if (el.select) el.select(); else getSelection().selectAllChildren(el);
            return 'focused'; }})()""")
        if r == "focused":
            self._go()
            if text:
                self._call("Input.insertText", {"text": text}, dialog_ok=True)
            else:
                self.key("delete")
        elif r != "set":
            raise ActionError({"gone": "that element is no longer on the page", "no option": f"no option {text!r}",
                               "secure": "password fields are off limits"}.get(r, r))

    def type(self, text: str) -> None:
        self._go()
        if self._eval("""(() => { let a = document.activeElement; while (a?.shadowRoot?.activeElement) a = a.shadowRoot.activeElement;
                      return a?.type === 'password'; })()"""):
            raise ActionError("password fields are off limits")
        for i, line in enumerate(text.split("\n")):
            if i:
                self.key("return")
            self._go()
            if line:
                self._call("Input.insertText", {"text": line}, dialog_ok=True)

    def key(self, combo: str) -> None:
        self._go()
        *mods, key = combo.split("+")
        if bad := [m for m in mods if m not in _MODS]:
            raise ActionError(f"unknown modifier {bad[0]}")
        flags = sum(_MODS[m] for m in mods)
        if combo in ("cmd+r", "cmd+left", "cmd+["):  # browser shortcuts the page never sees
            self._eval("location.reload()" if combo == "cmd+r" else "history.back()", dialog_ok=True)
            return
        if key in _KEYS:
            name, code, text = _KEYS[key]
        elif len(key) == 1:
            name, code, text = key, ord(key.upper()), key
        else:
            raise ActionError(f"unknown key {key!r}")
        params = {"key": name, "windowsVirtualKeyCode": code, "modifiers": flags}
        if text and not flags & 7:
            params["text"] = text
        if flags & 4 and key in _EDITING:
            params["commands"] = [_EDITING[key]]
        self._call("Input.dispatchKeyEvent", {**params, "type": "keyDown" if "text" in params else "rawKeyDown"}, dialog_ok=True)
        params.pop("text", None)
        self._call("Input.dispatchKeyEvent", {**params, "type": "keyUp"}, dialog_ok=True)

    def scroll(self, direction: str, x: float | None = None, y: float | None = None) -> None:
        self._go()
        w, h = self.size
        mx, my = self._scroll_at or (w / 2, h / 2)
        delta = h * 0.7 * (1 if direction == "down" else -1)
        self._call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": mx if x is None else x,
                                                "y": my if y is None else y, "deltaX": 0, "deltaY": delta})

    def open_app(self, name: str) -> str:
        raise ActionError("only the browser is available here; use open_url")

    def _navigate(self, url: str, stoppable: bool = False) -> None:
        try:
            self._load(url, stoppable)
        except Stopped:
            with self._cv:  # no reply is needed
                self._ws.send(json.dumps({"id": next(self._ids), "method": "Page.stopLoading", "sessionId": self._session}))
            raise

    def _load(self, url: str, stoppable: bool) -> None:
        r = self._call("Page.navigate", {"url": url}, timeout=20, dialog_ok=True, stoppable=stoppable)
        if r.get("errorText"):
            raise ActionError(f"could not open {url}: {r['errorText']}")
        for _ in range(100):
            if stoppable:
                self._go()
            if self._dialog or self._eval("document.readyState", dialog_ok=True) != "loading":
                return
            time.sleep(0.05)

    def open_url(self, url: str) -> None:
        self._go()
        self._follow()
        self._navigate(url, stoppable=True)

    def menu(self, path: list[str]) -> None:
        raise ActionError("there is no menu bar here")
