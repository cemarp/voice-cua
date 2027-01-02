"""Where to sit: whether the inside or terrace that the user asked for was really chosen.

Small models press "Next" past such a choice and then report it as made. So while the page offers the place that was
asked for and it is not chosen, steps that move on have to wait. As with the number of people, any doubt about what was
asked or about what the page offers means no opinion.
"""

from __future__ import annotations

import re

from .claims import _CONTENT
from .people import _BOOKS
from .types import Element, Observation

_PLACES = {"inside": r"inside|indoors?", "outside": r"outside|outdoors?|open air|al fresco",
           "terrace": r"terrace", "patio": r"patio", "garden": r"garden", "balcony": r"balcony",
           "veranda": r"verandah?", "deck": r"deck", "rooftop": r"roof ?top", "courtyard": r"courtyard",
           "bar": r"bar|counter", "window": r"window", "booth": r"booth"}
_PLACE = re.compile(r"\b(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _PLACES.items()) + r")\b", re.I)
_OPEN_AIR = {"terrace", "patio", "garden", "balcony", "veranda", "deck", "rooftop", "courtyard"}
_AREAS = r"(terrace|patio|garden|balcony|verandah?|deck|roof ?top|courtyard|window|booth)"
_NAMES = (r"(?! (restaurant|grill|bistro|caf[eé]|hotel|kitchen|bar|inn|room|house|cent(er|re)|lounge|club|terrace|"
          r"garden|called|named)\b)")
# Only words that can hardly mean anything else: "in the garden", but not "at Olive Garden" or "at the wine bar".
_WISH = re.compile(rf"\b(inside|outside)\b(?! (of|the|a|my|our|town|london|city)\b){_NAMES}|"
                   rf"\b(indoors|outdoors|al fresco)\b|"
                   rf"\b(indoor|outdoor|inside|outside|open air) (table|seat|seating|spot)s?\b|"
                   rf"\b(on|in|at|by|near|next to) (the |a )?{_AREAS}\b{_NAMES}|"
                   rf"\b(terrace|patio|garden|balcony|window|booth|bar|counter) (table|seat|seating|spot)s?\b|"
                   rf"\bat the (bar|counter)\b(?=\W*$|[,.;]| (please|for|and|at \d|tonight|tomorrow)\b){_NAMES}", re.I)
_NEGATION = re.compile(r"\b(not|no|nothing|nowhere|never|except|without|avoid|hates?|forget|skip|drop|too|"
                       r"instead of|rather than|"
                       r"cannot|but)\b|(?:n['’]t|cannot)\b", re.I)
# "Outside is too cold" and "it is raining outside" are remarks.
_REMARK = re.compile(r"\W*(is|isn.t|was|are|would|will|won.t|gets|looks|seems)\b"
                     r"(?! (be )?(fine|good|ok|okay|great|better|best|nice|perfect|lovely)\b)", re.I)
_WEATHER = re.compile(r"\b(it.s|it is|cold|hot|warm|wet|windy|rain(s|ing|y)?|snow(s|ing)?|weather)\b", re.I)
_NO_PLACE = re.compile(rf"\b(no|nothing|nowhere)\s+(near |on |in |at )*(the )?{_PLACE.pattern}", re.I)
# A choice, a condition or indifference, and what ends a wish.
_OPEN = re.compile(r"\b(or|either|whether|any ?where|any (table|seat|place|spot)|whatever|whichever|no preference|from|"
                   r"(doesn.t|does not|don.t|do not) (matter|mind|care)|never ?mind|forget|"
                   r"if (?!possible|you can|that.s possible))\b", re.I)
_TURNS = re.compile(r"\b(wait|actually|sorry|i mean|i meant|make it|change (it|that) to|or rather)\b|,? \bno,", re.I)
# A later "no, the terrace" is an instruction. "Is there a terrace" and "you picked inside" are not.
_FILL = (r"(\W|\b(no|yes|yeah|ok|okay|please|actually|sorry|wait|oh|i (said|meant|mean|want|need)|i.d like|we.d like|"
         r"we want|make (it|that)|change (it|that) to|put (us|me)|(to )?sit|let.s|take|choose|pick|select|"
         r"go (with|for)|(is|would be|will be) (fine|good|ok|okay|great|better)|"
         r"then|instead|the|a|on|in|at|by|near|table|seat|"
         r"seating|for \w+( people)?|after all)\b)*")
_REFUSED = _PLACE.pattern.replace("?P<", "?P<x")
_TELLS = re.compile(rf"{_FILL}{_PLACE.pattern}{_FILL}(,? ?\b(and )?not (on |in |at )?(the )?{_REFUSED}\W*)?", re.I)
_SOFT = re.compile(r"\b(if possible|if you can|preferably|ideally|prefer)\b", re.I)
_ON = re.compile(r"\W*(book|reserve|confirm|finish|complete|submit|place|pay|next(?! (day|week|month|year))|continue|"
                 r"proceed|done|(make|request|send)( (a|my|the|your))? (reservation|booking|request|table)|"
                 r"find a table|find tables?|check availability|\d+[:.]\d\d|\d+ ?[ap]m)\b", re.I)
# What may have to be done before a place can be chosen.
_BEFORE = re.compile(r"\W*(\d+[:.]\d\d|\d+ ?[ap]m|find a table|find tables?|check availability)\b", re.I)
_CHOSEN = ("checked", "selected", "on", "true", "1")
_FREE = ("not checked", "not selected", "off", "false", "0", "unchecked", "")  # a Mac app says nothing about these
_ELSE = re.compile(r"\b(what|which) (time|name|day|date)\b|\bhow many\b|\b(phone|e-?mail)\b", re.I)
_ABOUT = re.compile(r"\b(seat(s|ing)?|sit|tables?|full|available|taken)\b", re.I)


def _in(text: str) -> set[str]:
    return {m.lastgroup for m in _PLACE.finditer(text)}


def _clash(places: set[str]) -> bool:
    return len(places & (_OPEN_AIR | {"inside"})) > 1 or {"inside", "outside"} <= places


def _first(text: str) -> set[str]:
    if content := _CONTENT.search(text):  # "saying we love the terrace" is what to write
        text = text[:content.start()]
    if _OPEN.search(text):
        return set()
    found: list[tuple[int, set[str]]] = []
    for m in _WISH.finditer(text):
        clause = re.split(r"[,.;]|\band\b", text[:m.start()])[-1]
        if _REMARK.match(text, m.end()) or _WEATHER.search(clause):
            continue
        if not _NEGATION.search(clause):
            found.append((m.start(), _in(m[0])))
        elif re.search(r"\bno\W*(on |in )?(the )?$", clause, re.I) and found:
            return set()  # "on the terrace, no inside" may be a correction or a refusal
    turn = max((m.end() for m in _TURNS.finditer(text)), default=0)  # "on the terrace, actually at the bar"
    if _in(text[turn:]):
        found = [f for f in found if f[0] >= turn]
    want = set().union(*(places for _, places in found))
    return set() if _clash(want) else want


def asked(texts: list[str]) -> set[str]:
    """The places named last, as in "inside by the window". None when there is any doubt."""
    if not texts or not _BOOKS.search(texts[0]):
        return set()
    want = _first(texts[0])
    for text in texts[1:]:
        if re.search(r"\bno\s(?!the\b)", text, re.I) and _NO_PLACE.search(text):
            want = set()  # "no terrace please", but not "no, the terrace"
        elif m := _TELLS.fullmatch(text):
            want = {k for k in _PLACES if m[k]}
        elif _in(text) or _OPEN.search(text):
            want = set()
    return want


def _fits(label: str, want: set[str]) -> bool:
    has = _in(label)
    return bool(has & want or "outside" in want and has & _OPEN_AIR)


def _options(value: str) -> tuple[str, list[str]]:
    now, _, rest = value.partition(" (options: ")
    return now, [o.strip() for o in rest.rstrip(")").split(",")] if rest else []


def _open_choice(want: set[str], obs: Observation, used: set[str]) -> tuple[Element, str] | None:
    """The control that offers a place that was asked for, and how to choose it, unless one is chosen already."""
    for e in obs.elements:
        if e.role in ("dropdown", "popup"):
            now, options = _options(e.value)
            fit = [o for o in options if _fits(o, want)]
            if len([o for o in options if _in(o)]) > 1 and len(fit) == 1 and not _fits(now, want):
                return e, f'Set "{e.label or now}" to "{fit[0]}" first'
    for role in ("radio", "button"):
        offers = [e for e in obs.elements if e.role == role and _in(e.label) and len(e.label.split()) <= 8]
        fit = [e for e in offers if _fits(e.label, want)]
        if len(offers) < 2 or not fit or len(fit) == len(offers):
            continue
        if role == "radio":
            if any(e.value.lower() in _CHOSEN or e.value.lower() not in _FREE for e in fit):
                return None
            if any(not e.value and e.label in used for e in fit):  # it was pressed, and the app does not say more
                return None
        elif any(e.label in used for e in fit):  # a button does not say whether it is the chosen one
            return None
        if len(fit) > 1:  # such as one for each time, so only the user's other words can tell which
            return fit[0], "Choose the one for that place that also fits the rest of the request first"
        return fit[0], f'Choose "{fit[0].label}" first'
    return None


def objection(texts: list[str], step: dict, e: Element | None, obs: Observation, used: set[str]) -> str | None:
    """Why a step has to wait: it moves on although the place that was asked for is not chosen."""
    want = asked(texts)
    if not want or not (found := _open_choice(want, obs, used)):
        return None
    if step["do"] == "key":
        if step.get("text", "").lower().split("+")[-1] not in ("return", "enter", "space"):
            return None
        e = obs.focused
        if e is not None and e.role not in ("button", "link", "menuitem"):
            return None
    elif step["do"] not in ("click", "double_click") or e is None or e.role not in ("button", "link", "menuitem"):
        return None
    if e is not None and (not _ON.match(e.label) or _fits(e.label, want)):
        return None  # "7:00 PM Terrace" makes the choice itself
    at, how = found
    if not at.enabled and (_SOFT.search(" ".join(texts)) or e is not None and _BEFORE.match(e.label)):
        return None
    return f"the user asked for {' or '.join(sorted(want))}, and that is not chosen yet. {how}"


def helps(texts: list[str], e: Element | None, obs: Observation, used: set[str]) -> bool:
    """Whether this is the control that makes the choice."""
    want = asked(texts)
    found = _open_choice(want, obs, used) if want and e is not None else None
    return found is not None and found[0] is e and (e.role not in ("radio", "button") or sum(
        o.role == e.role and _fits(o.label, want) for o in obs.elements) == 1)


def settled(said: list[str]) -> bool:
    """Whether the user may have agreed to another place in the answer to a question."""
    return any(x.startswith("asked the user") and (
        _in(x) or _ABOUT.search(x) and not _ELSE.search(x)) for x in said)
