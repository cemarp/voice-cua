"""Deterministic checks between the model and the computer.

A step that sends, buys, deletes, installs or submits needs an explicit yes, whatever the model says.
Silence is a no. This list errs towards asking.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

from .types import Element, Observation

_RISKY = re.compile(
    r"\b(send|sends|submit|publish|post|tweet|reply all|share|invite|"
    r"delete|remove|erase|trash|discard|don.?t save|empty|reset|wipe|revoke|uninstall|format|"
    r"buy|pay|purchase|order now|place (your )?order|checkout|check out|subscribe|donate|transfer|withdraw|book now|"
    r"install|update now|restart|shut ?down|log ?out|sign ?out|"
    r"allow|authori[sz]e|grant|approve|accept|agree|confirm|merge|deploy|overwrite|replace|permanently|"
    r"clear (all|history|data|everything|cache|cookies|browsing)|move to (the )?bin|start ([\w-]+ ){0,4}trial|"
    r"(cancel|close|deactivate|end) ([\w-]+ ){0,3}(subscription|account|plan|order|membership|booking|reservation))\b",
    re.I,
)
# What Return in a text field can set off, as opposed to a Delete button elsewhere on the page.
_SUBMITS = re.compile(r"((confirm|complete|finish|submit|place|make|review|and|your|my|the|a) )*(send|submit|publish|"
                      r"post|tweet|reply|share|invite|buy|pay|payment|purchase|order|"
                      r"check ?out|subscribe|donate|transfer|withdraw|book|deploy|merge)\b", re.I)
# How a dialog describes the same things in a sentence.
_WARNS = re.compile(r"\b(delet(ed|es|ing)|remov(ed|es|ing)|eras(ed|es|ing)|discarded|lost|sent|sending|shared|"
                    r"published|charged?|paid|purchased|ordered|subscribed|transferred|cancell?ed|"
                    r"(cannot|can.?t|can not) be undone|permanent|irreversible)\b", re.I)
_AFFIRM = re.compile(r"(ok|okay|yes|continue|proceed|done)\b", re.I)
_REFUSE = re.compile(r"(cancel|no|not now|don.?t|keep|go back)\b", re.I)
_CONSENT = re.compile(r"\b(agree|accept|authori[sz]e|consent|allow|grant)\b", re.I)
_CONTENT_ROLES = ("checkbox", "radio", "option", "row", "cell", "tab", "treeitem", "switch")
_RISKY_KEYS = {
    "cmd+delete", "cmd+backspace", "cmd+option+delete", "cmd+shift+delete", "cmd+q", "cmd+option+escape",
    "cmd+return", "cmd+enter", "ctrl+return", "ctrl+enter", "cmd+shift+d", "cmd+shift+q", "cmd+ctrl+q",
}
_MESSAGING = re.compile(r"slack|messages|mobilesms|discord|teams|whatsapp|telegram|signal|zoom|mail|outlook|messenger|"
                        r"gemini|chatgpt|claude", re.I)
_TERMINAL = re.compile(r"terminal|iterm|ghostty|warp|kitty|alacritty|wezterm|script editor|shortcuts|automator", re.I)
_SEARCH = re.compile(r"\b(search|find|filter|url|address bar)\b", re.I)
_SEARCH_PAGES = {("google.com", "/search"), ("google.com", "/maps"), ("duckduckgo.com", ""), ("bing.com", "/search"),
                 ("youtube.com", "/results"), ("github.com", "/search"), ("en.wikipedia.org", "/w/index.php")}
_MODIFIERS = {"command": "cmd", "meta": "cmd", "control": "ctrl", "alt": "option", "opt": "option"}


def normalize_combo(combo: str) -> str:
    parts = [_MODIFIERS.get(p, p) for p in re.split(r"\s*\+\s*", combo.strip().lower())]
    order = {"cmd": 0, "ctrl": 1, "option": 2, "shift": 3}
    mods = sorted((p for p in parts[:-1]), key=lambda p: order.get(p, 9))
    return "+".join([*mods, parts[-1]])


_RISKY_KEYS = {normalize_combo(k) for k in _RISKY_KEYS}


def _dialog_reason(obs: Observation) -> str | None:
    """What an OK button agrees to, when the screen is a question about something risky."""
    if obs.snapshot == -1 and obs.window.startswith(("confirm", "beforeunload")):  # a web page's own dialog
        return f'answer OK to "{obs.elements[0].label[:100]}"'
    controls = [e for e in obs.elements if e.interactive]
    if len(controls) <= 8 and any(_REFUSE.match(e.label) for e in controls):
        said = next((e for e in obs.elements if not e.interactive and (
            _RISKY.search(f"{e.label} {e.value}") or _WARNS.search(f"{e.label} {e.value}"))), None)
        if said:
            return f'agree to "{(said.label or said.value)[:100]}"'
    return None


def _named(host: str, request: str) -> bool:
    """Whether the user said this address: every part of the host, apart from www and the ending."""
    parts = host.removeprefix("www.").split(".")
    ending = 2 if len(parts) > 2 and parts[-2] in ("co", "com", "org", "net", "ac", "gov") else 1
    said = re.sub(r"\W", "", request.lower())
    names = [re.sub(r"\W", "", p) for p in parts[:-ending]]
    return bool(names) and len(names[-1]) > 2 and all(n in said for n in names)


def _carries_screen(address: str, obs: Observation, request: str) -> bool:
    """Whether an address holds a code or long word that is on screen and that the user did not say."""
    seen = " ".join([obs.window, *(f"{e.label} {e.value}" for e in obs.elements)]).lower()
    return any(t in seen and t not in request.lower() for t in re.findall(r"\d{4,}|\w{12,}", address.lower()))


def _return_reason(obs: Observation, field: Element | None = None) -> str | None:
    where = f"{obs.app} {obs.bundle}"
    if _TERMINAL.search(where):
        return f"run this in {obs.app}"
    focus = field or obs.focused
    if focus and _SEARCH.search(f"{focus.role} {focus.label}"):
        return None
    if _MESSAGING.search(where) or (focus and re.search(r"message|reply|comment|chat|post", focus.label, re.I)):
        return f"press Return in {obs.app}, which may send it"
    if focus and focus.pressable and (_RISKY.search(focus.label) or focus.role in ("button", "link", "menuitem")):
        return f'press "{focus.label[:60]}"' if _RISKY.search(focus.label) else (
            _dialog_reason(obs) if _AFFIRM.match(focus.label) else None)
    if asked := _dialog_reason(obs):
        return asked
    # In a text field, Return can submit the form. With no known focus, it hits a dialog's default button.
    matches = _SUBMITS.match if focus and focus.editable else _RISKY.search
    risky = next((e for e in obs.elements if e.role in ("button", "menuitem") and e.enabled
                  and matches(e.label)), None)
    if risky:
        return f'press Return, which may trigger "{risky.label[:40]}"'
    return None


_DESTROYS = re.compile(r"\b(delete|remove|erase|trash|discard|buy|pay|purchase|order|send|transfer|donate)\b", re.I)
_SEVERAL = re.compile(r"\b(all|every|everything|each|both|and|them|these|those|rest|two|three|four|five|six|seven|"
                      r"eight|nine|ten|\d+)\b", re.I)


def repeats(risk: str, agreed: list[str], request: str) -> bool:
    """Whether this would do a second destructive thing when the user asked for one."""
    kind = {w.lower() for w in _DESTROYS.findall(risk)}
    return not _SEVERAL.search(request) and any(kind & {w.lower() for w in _DESTROYS.findall(a)} for a in agreed)


_KINDS = [re.compile(rf"\b({w})", re.I) for w in (
    "delet|remov|eras|trash|discard|clear|bin|wipe|get rid|throw",
    "buy|pay|purchas|order|check ?out|donat|transfer|book",
    "send|sent|submit|reply|e-?mail|messag|post|shar|publish|invit|tweet|writ")]
_ASKS = re.compile(r"\W*(what|when|where|which|who|whose|why|how|is|are|was|were|does|did)\b", re.I)
_MAKES = re.compile(r"(new|create|add|save|submit|send|delete|remove|book|order|buy|rename)\b", re.I)


def unasked(risk: str, request: str) -> bool:
    """Whether a risky step is of a kind the request never mentions, as when text on screen gave the idea."""
    return any(k.search(risk) and not k.search(request) for k in _KINDS)


def asked_for(risk: str, request: str) -> bool:
    """Whether the request itself mentions this kind of risky step."""
    return any(k.search(risk) and k.search(request) for k in _KINDS)


def only_asks(request: str) -> bool:
    """A plain question, with nothing to do besides answering it."""
    return bool(_ASKS.match(request)) and not re.search(r"\b(and|then)\b", request, re.I)


def meddles(step: dict, e: Element | None, request: str) -> str | None:
    """A plain question is answered by looking. Small models otherwise create the thing they were asked about."""
    if not only_asks(request) or e is None:
        return None
    if (step["do"] == "fill" and e.role not in ("dropdown", "popup") and not _SEARCH.search(f"{e.role} {e.label}")
            or step["do"] == "click" and e.role == "button" and _MAKES.match(e.label)):
        return "the user asked a question, so nothing may be changed. Look for the answer on screen or scroll to it"
    return None


def needs_confirmation(step: dict, e: Element | None, obs: Observation, request: str) -> str | None:
    """A plain description of the risky effect, or None when the step may run without asking."""
    do, text = step["do"], step.get("text", "")
    if do in ("click", "double_click", "right_click") and e is not None:
        label = f"{e.label} {e.value if not e.editable else ''}"
        # A link or list row with a long title is content; a short one is a command.
        pattern = _CONSENT if e.role in _CONTENT_ROLES else _RISKY
        if not e.editable and pattern.search(label) and (
                e.role in ("button", "menuitem", *_CONTENT_ROLES) or len(label.split()) <= 6):
            return f'{do.replace("_", " ")} "{(e.label or e.value)[:60]}"'
        if e.role in ("button", "link", "menuitem") and _AFFIRM.match(e.label):
            return _dialog_reason(obs)
    elif do == "look" and _RISKY.search(text):
        return f'click "{text[:60]}"'
    elif do == "menu" and _RISKY.search(text):
        return f'choose "{text[:80]}" from the menu'
    elif do == "key":
        combo = normalize_combo(text)
        if combo in _RISKY_KEYS:
            return f"press {combo}"
        if combo.split("+")[-1] in ("return", "enter"):
            return _return_reason(obs)
        focus = obs.focused
        if combo == "space" and focus and focus.pressable and _RISKY.search(focus.label):
            return f'press "{focus.label[:60]}"'
        if combo == "space" and focus and focus.pressable and _AFFIRM.match(focus.label):
            return _dialog_reason(obs)
        if combo in ("delete", "backspace") and not (focus and focus.editable):
            return "press Delete with no text field focused"
    elif do in ("type", "fill"):
        if do == "fill" and e is not None and len(e.value) > 120 and e.role not in ("dropdown", "popup"):
            return f'replace all the text in "{(e.label or e.role)[:40]}"'
        if _TERMINAL.search(f"{obs.app} {obs.bundle}"):
            return f'type "{text[:80]}" in {obs.app}'
        if "\n" in text or "\r" in text:
            return _return_reason(obs, e if do == "fill" else None)
    elif do == "open_url":
        u = urlparse(text)
        host = (u.hostname or "").lower()
        # A link the user did not name can carry screen content out in any part of its address.
        if (host.removeprefix("www."), u.path.rstrip("/")) in _SEARCH_PAGES or _named(host, request):
            return None
        if u.query or u.fragment or u.username or len(u.path) > 40 or _carries_screen(host + u.path, obs, request):
            return f"open {text[:100]}"
    return None


def refuse(step: dict, e: Element | None, obs: Observation) -> str | None:
    """Things the agent never does, even with a yes."""
    if e is not None and e.secure:
        return "that is a password field; the user has to fill it in"
    if step["do"] in ("type", "fill") and (obs.secure_input or (obs.focused and obs.focused.secure)):
        return "a password field is active; the user has to type there"
    if step["do"] == "open_url" and urlparse(step.get("text", "")).scheme not in ("http", "https"):
        return "only http and https links can be opened"
    return None
