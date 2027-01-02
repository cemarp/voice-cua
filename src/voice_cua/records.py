"""Which record of a page a step is about, and how many of something two buttons with a number between them say.

A small model often opens the first record of a list, makes a new one where an old one was to be changed, or leaves a
number that two buttons set as it was. The page and the request mostly have the words to notice that, so these checks
compare them. They stay quiet in any doubt: a right step that is held back is worse than a wrong one that is not seen.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import details, people
from .claims import _re
from .types import Element, Observation

_CHANGES = _re(r"\W*(edit|change|amend|rename|update|modify|adjust|correct)\W+(?P<name>\w.*)")
# A record that is mentioned only to say where or whose the other one is, or that it is not the one.
_RELATED = _re(r"\b(before|after|above|below|under|over|next|following|previous|opposite|beside|between|except|not|"
               r"instead|other|another|same|like|than|first|second|third|last|all|every|each|both|swap\w*|"
               r"replac\w+|husband|wife|partner|brother|sister|son|daughter|mother|father|mum|mom|dad|child|kids?|"
               r"friend|neighbou?r|boss|team|class|group)\b|n['’]t\b")
_MOVES = _re(r"\b(mov(es?|ed|ing)|chang(es?|ed|ing)|switch(es|ed|ing)?|goes|going|went) (\w+ )?from\b|"
             r"\binstead of\b")
_JOINS = _re(r"\b(add\w*|new|join\w*|sign\w*|create\w*|another)\b")
# A part of one record, such as "Edit Contact details", and no record of its own.
_SECTION = _re(r"\b(details?|contacts?|address|phone|e-?mail|photo|password|settings|profile|payments?|delivery|"
               r"billing|preferences|notes?|dates?|times?|seats?|availability|information|info|name)\b")
_NEW_PERSON = _re(r"\W*(new|add|create)( (a|new))? (member|person|contact|customer|client|student|player|patient|"
                  r"user|volunteer|employee)\W*")
_LIMIT = _re(r"\b(warn|warning|alert|reorder)\b")
_LEFT = _re(r"\b(stock ?(count|take)|counted|left|remaining)\b")
_OF_LIMITS = _re(r"\b(warn\w*|alert\w*|tell|remind\w*|notify|below|under|limit\w*|least|most|min\w*|max\w*|"
                 r"re-?order\w*|order (point|level|at|when|once|quantity)|(next|each|at a) time|let me know|"
                 r"heads[- ]up|threshold\w*|trigger\w*|flag (it|the|me|this|that|a|up)|low[- ](stock|level|point)\w*|"
                 r"(safety|critical|alarm) (stock|level)\w*|fewer|less|when|if|always)\b")


def _stems(text: str) -> set[str]:
    return details._stems(text)


def _named(obs: Observation, request: str, as_written: bool = True) -> list[tuple[Element, str]]:
    """The buttons that open a record whose name was said, as a name: "Thornby Mill", but not "date"."""
    found = []
    for o in obs.elements:
        if o.role in ("button", "link") and o.enabled and (m := _CHANGES.fullmatch(o.label)):
            name = m["name"].rstrip(" .:")
            if as_written:  # "with Tom Reed" is about somebody else
                said = name[:1].isupper() and re.search(
                    rf"(?<!\w)(?<!with )(?<!by )(?<!for )(?<!from ){re.escape(name)}(?!\w|['’]s\b)", request)
            else:
                said = len(_stems(name)) > 1 and _stems(name) <= _stems(request)
            if said:
                found.append((o, name))
    return found


def changes(label: str) -> bool:
    """Whether a button opens something that is there already, to change it."""
    return bool(_CHANGES.fullmatch(label))


def other_record(step: dict, e: Element | None, obs: Observation, request: str) -> str | None:
    """Why a press has to wait: it opens one record, and the user named another one of the same list."""
    if step["do"] != "click" or e is None or e.role not in ("button", "link") or not (m := _CHANGES.fullmatch(e.label)):
        return None
    if (re.search(r"\bto\b", e.label, re.I) or not m["name"][0].isupper() or _SECTION.search(m["name"])
            or _RELATED.search(request) or re.search(r"\b(my|mine|me|I)\b", request)):
        return None
    verb = e.label[:m.start("name")]
    fit = [(o, name) for o, name in _named(obs, request) if o.label[:len(verb)] == verb and o.role == e.role]
    if len(fit) != 1 or fit[0][0].label == e.label or details.numbers(m["name"]) & details.numbers(request) or (
            _stems(m["name"]) - _stems(fit[0][1])) & _stems(request):
        return None  # this one was mentioned as well
    return f'that is for "{m["name"][:50]}", but the user named {fit[0][1][:50]}. Use "{fit[0][0].label[:60]}" instead'


def adds_instead(step: dict, e: Element | None, obs: Observation, request: str) -> str | None:
    """Why a press has to wait: it starts a new person, or ticks something in the row of one, and the user said what
    changes about somebody who is in the list."""
    if step["do"] != "click" or e is None or e.role not in ("button", "link") or not _MOVES.search(
            request) or _JOINS.search(request):
        return None
    fit = _named(obs, request)
    if len(fit) != 1 or _RELATED.search(request.replace("instead of", "")):
        return None
    at, name = fit[0]
    if f"instead of {name}" in request:
        return None  # somebody else takes over
    if _NEW_PERSON.fullmatch(e.label):
        return f'{name[:50]} is in the list already. To change that, use "{at.label[:60]}"'
    rest = re.sub(rf"{re.escape(name)}( (is|was)\b)?", " ", e.label)
    toggle = e.chosen is not None or re.match(rf"{re.escape(name)} (is|was)\b", e.label)
    words = {w.lower() for w in _WORDS.findall(rest)}
    if toggle and rest != e.label and words and not words & {w.lower() for w in _WORDS.findall(request)} and not (
            _stems(rest) & _stems(request)):
        return f'that only says "{" ".join(rest.split())[:40]}" for {name[:50]}. To change more, use "{at.label[:60]}"'
    return None


def instead_of_limit(step: dict, e: Element | None, obs: Observation, request: str) -> tuple[Element, str] | None:
    """The button that opens the count of a thing, and its name, if a step sets when to warn about it although the user
    said how many there are."""
    if (step["do"] != "fill" or e is None or e.role != "textfield" or not _LIMIT.search(e.label)
            or not re.fullmatch(r"\s*\d+\s*", step.get("text", ""))
            or _OF_LIMITS.search(request) or not _LEFT.search(request)):
        return None
    fit = [(o, name) for o, name in _named(obs, request, as_written=False) if name.lower() in e.label.lower()]
    return fit[0] if len(fit) == 1 else None


def only_a_limit(step: dict, e: Element | None, obs: Observation, request: str) -> str | None:
    """Why such a step has to wait."""
    if (right := instead_of_limit(step, e, obs, request)) is None:
        return None
    return f'that is a limit for {right[1][:50]}, and not how many there are. Use "{right[0].label[:60]}"'


def only_an_article(step: dict, e: Element | None, request: str) -> bool:
    """Whether a name would be typed again with no more than "the" before it, and that is not the point."""
    if step["do"] != "fill" or e is None or e.role != "textfield" or len(e.value.strip()) < 3:
        return False
    return bool(re.fullmatch(rf"the\s+{re.escape(e.value.strip())}", step.get("text", "").strip(), re.I)
                ) and not details.with_article(step["text"].strip(), request)


_NO_PERSON = _re(r"\b(number|no|id|code|phone|mobile|tel\w*|ref\w*|how many|age|count|size|file|user|domain|e-?mail)\b")


def no_name(step: dict, e: Element | None, obs: Observation) -> str | None:
    """Why a text does not belong into a field: a small number is no name, if the page has a place for a number."""
    if (step["do"] == "fill" and e is not None and e.role == "textfield" and re.search(r"\bname\b", e.label, re.I)
            and not _NO_PERSON.search(e.label) and re.fullmatch(r"\d{1,2}", step.get("text", "").strip())
            and counts(obs)):
        return "a name belongs there, not a number. Look for the two buttons that set the number"
    return None


# --- a number between two buttons ---

_UP = _re(r"\W*(\+|(one more|more|increase|increment|plus|add one)\b)")
_DOWN = _re(r"\W*([-−–]|(one (fewer|less)|fewer|less|decrease|decrement|minus|remove one)\b)")
_PLAIN = _re(r"\W*(quantity|qty|how many|number|count|amount|items?|pieces?|units?)?\W*")
# The number may be a part, a limit, an old one or one that was taken back.
_UNSURE = _re(r"\b(more|fewer|less|extra|another|each|apiece|per|every|times|twice|half|dozen|not|no|never|at least|"
              r"at most|up to|minimum|maximum|or|if|unless|whether|instead|rather|from|actually|sorry|wait|meant|left|"
              r"only|already|otherwise|then|arrived|broken?|ago|last (week|month|time|year))\b|n['’]t\b|"
              r"\b(up|down|rais\w+|increas\w+|lower\w*|reduc\w+|cut|chang\w+) (\w+ ){0,4}by\b")
_NO_COUNT = _re(r"(\d|size|type|number|no\.?|model|version|room|page|at|by|x|of|with|in|have|has|had|got|until|till|"
                r"on|the|after|before)")
_ASKS = _re(r"(^|[.!?,]\s+)(?!(so |and |please )?(can|could|would|will|may|might) (you|i|we)\b)[^.!?]*\?")
_BUYS = _re(r"[$£€]|\b(price|cost|pay|bid|donat\w+|tip)\b")


@dataclass
class Count:
    now: int
    up: Element
    down: Element
    name: str  # what it counts, or "" if the page only says "Quantity"


def counts(obs: Observation) -> list[Count]:
    """Every number on screen that is set with a button on each side."""
    found = []
    for i, t in enumerate(obs.elements):
        if t.interactive or not re.fullmatch(r"\d{1,3}", t.label.strip()) or not 0 < i < len(obs.elements) - 1:
            continue
        down, up = obs.elements[i - 1], obs.elements[i + 1]
        if down.role != "button" or up.role != "button" or not (_DOWN.match(down.label) and _UP.match(up.label)):
            continue
        if abs(down.center[1] - up.center[1]) > 20 or up.submits or down.submits or up.form != down.form:
            continue
        rest = [re.sub(r"^\W+|\W+$", "", p.sub("", b.label, count=1)) for p, b in ((_DOWN, down), (_UP, up))]
        if rest[0].lower() != rest[1].lower():
            continue
        name = rest[1] or up.group or (
            obs.elements[i - 2].label if i > 1 and obs.elements[i - 2].role == "text" else "")
        found.append(Count(int(t.label), up, down, "" if _PLAIN.fullmatch(name) else name.strip(" :")))
    return found


def _how_many(thing: str, request: str) -> int | None:
    """The one number that stands right before the name of a thing: 9 for "nine dinner plates"."""
    words, want = people._digits(request).split(), _stems(thing)
    if not want or len(want) != len(_WORDS.findall(thing)):
        return None
    found = []
    for i, w in enumerate(words):
        after = words[i + 1:i + 1 + len(want)]
        if {details._stem(a.strip(",.;:!?")) for a in after} != want or any(a[-1:] in ",.;:!?" for a in after[:-1]):
            continue
        end = words[i + len(want)][-1:] in ",.;:!?"
        if not end and words[i + 1 + len(want):] and not _GOES_ON.fullmatch(words[i + 1 + len(want)].strip(",.;:!?")):
            return None  # "two tea towels" are no tea
        if not re.fullmatch(r"\d{1,2}", w) or i and _NO_COUNT.fullmatch(words[i - 1].strip(",;")):
            return None  # "a 12 inch pizza", or "the copies" once more
        found.append(int(w))
    return found[0] if len(found) == 1 else None


_GOES_ON = _re(r"for|in|and|of|to|on|onto|with|at|from|please|by|as|off|until|till|this|next|tomorrow|today|tonight")
_ONE_OF_THEM = _re(r"\b(1|one)(?= (for|in|is|on|to|blue|red|green|black|white|of them)\b|[.,]|$)|"
                   r"\b(a|an) (\w+ )?one\b")
_PACKED = _re(r"\b(box|pack|packet|case|set|tray|bag|bundle|dozen)(e?s)? of \d")
_WORDS = re.compile(r"[^\W\d_]+")


def miscounted(obs: Observation, request: str, form: int, things: list[str],
               starts: dict[str, int] | None = None) -> list[tuple[Count, int]]:
    """The numbers of a form that started at 0 or 1 and are lower than what the user said, and the right ones. Others
    are left alone: they may be about a change, such as two more nights. `starts` has the first value of those that
    were changed, and `things` is what the form is filled in for, which tells what a mere "Quantity" counts."""
    if _UNSURE.search(request) or _ASKS.search(request) or _ONE_OF_THEM.search(request) or any(
            _PACKED.search(o.label) for o in obs.elements) or (
            people.asked([request]) is not None and people.counter(obs) is not None):
        return []  # that is for `people`
    mine, found = [c for c in counts(obs) if c.up.form == form], []
    for c in mine:
        if _BUYS.search(f"{c.name} {c.up.label}") or people._of_people(c.name) or (
                [o.name.lower() for o in mine].count(c.name.lower()) > 1):
            continue
        want = {n for t in ([c.name] if c.name else things) if (n := _how_many(t, request)) is not None}
        if len(want) == 1 and (starts or {}).get(c.name, c.now) < 2 and c.now < (n := want.pop()) <= 30:
            found.append((c, n))
    return found


def counted(request: str, things: list[str]) -> list[str]:
    """The things that the user gave a number for."""
    return [t for t in things if _how_many(t, request) is not None]


def same_count(obs: Observation, c: Count) -> Count | None:
    fit = [o for o in counts(obs) if (o.up.label, o.up.form, o.name) == (c.up.label, c.up.form, c.name)]
    return fit[0] if len(fit) == 1 else None
