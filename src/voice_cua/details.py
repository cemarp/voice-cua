"""Whether a filled-in form says what the user asked for: the right choice, record, name and number.

Asked whether a field is right, a small model agrees with whatever is in it. So it gets the empty form and the request,
and fills it in a second time without seeing the first (`blank_form`). Where the two differ, code decides whether the
request itself has the words for the second answer (`amiss`). Days, times and lengths are left to `whens`, and texts
such as a note or a title to the model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .claims import _re
from .types import Element, Observation

SYSTEM = ("You take down what a user asked for, on a blank form. You are given the user's spoken request and the "
          "fields of the form. Fill in each field only with what the request says about it. If the request does not "
          'say anything about a field, write "not said". Never guess. Write numbers as digits, in the unit that the '
          "label asks for. Reply with one JSON object.")
UNSAID = "not said"
MAX_ROWS = 16
_NONE = _re(r"\W*$|\W*(select|choose|pick|please|none|any|not set|--)\b")
_LOOKS = _re(r"\b(search|find|filter|sort)")
_TIMES = _re(r"\d{1,2}[:.]\d\d\b|\b\d{1,2} ?[ap]\.?m\b|\b(date|time|day|month|year|hour|minute|when|until|"
             r"from|starts?|ends?|finish|begins?|ready by|duration|length|how long|arriv\w*|depart\w*)\b")
_VIEW = _re(r"\W*(day|week|month|year|today|list|grid|map|all|overview|home|settings)( view)?\W*")  # what is shown
_STEPPER = _re(r"\W*$|\W*(more|fewer|less|increase|decrease|plus|minus|one more|"
               r"one (less|fewer)|add one|remove one|up|down)\b")
_RETREATS = _re(r"\W*(cancel|close|back|clear|reset|discard|dismiss|undo|previous|no|not now)\b")


@dataclass
class Row:
    """One question of the form."""

    label: str
    value: str = ""
    options: list[str] = field(default_factory=list)
    at: list[Element] = field(default_factory=list)  # the field, or one control per option
    kind: str = "text"  # text, list, switch or buttons

    @property
    def choices(self) -> list[str]:
        return ["yes", "no"] if self.kind == "switch" else [o for o in self.options if o and not _NONE.match(o)]


def _split(value: str) -> tuple[str, list[str]]:
    now, _, rest = value.partition(" (options: ")
    return now.strip(), [o.strip() for o in rest.removesuffix(")").split(", ")] if rest else []


def on_now(e: Element) -> bool:
    return e.value in ("checked", "selected") or bool(e.chosen)


_STATES = re.compile(r"\b(is|are|was|were|has|have)\b", re.I)


def _one_each(r: Row, obs: Observation) -> bool:
    """Whether each on/off button is about a record of its own, such as "Gwen Pryor is here" in every row of a
    register, and they are no choice between answers, such as "30 min" and "60 min"."""
    words = [o.split() for o in r.options]
    if len(words) < 2:
        return False
    most = min(map(len, words)) - 1  # something has to be left that tells them apart
    head = next((n for n in range(most + 1) if len({w[n].lower() for w in words}) > 1), most)
    tail = next((n for n in range(most - head + 1) if len({w[-1 - n].lower() for w in words}) > 1), most - head)
    if not head + tail:
        return False
    if tail and _STATES.search(" ".join(words[0][-tail:])):
        return True
    others = [o.label for o in obs.elements if o.interactive and o not in r.at]

    def named(n: str) -> bool:
        return any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", o, re.I) for o in others)
    # "Star Cobb Green" beside "Open Cobb Green", and not "Cobb Green" itself
    return all(named(" ".join(w[head:len(w) - tail])) for w in words) and not any(map(named, r.options))


def form(obs: Observation, button: Element | None = None) -> list[Row]:
    """The questions of the form that a button belongs to, and any choice elsewhere of what the page is showing."""
    rows: list[Row] = []
    groups: dict[tuple, Row] = {}
    several: dict[tuple, int] = {}
    heading = ""
    for e in obs.elements:
        if not e.interactive:
            heading = e.label if e.role in ("heading", "text") else heading
            continue
        pressed = e.role == "tab" or e.role == "button" and e.chosen is not None
        mine = button is None or e.form == button.form
        if e.secure or not e.enabled or not mine and not pressed:
            continue
        if e.role == "radio" or pressed:
            key = (e.role, e.group, e.form)
            several[key] = several.get(key, 0) + on_now(e)
            if key not in groups:
                groups[key] = Row(e.group or ("Selected" if pressed else heading), kind="buttons")
                rows.append(groups[key])
            groups[key].options.append(e.label)
            groups[key].at.append(e)
            if on_now(e):
                groups[key].value = e.label
        elif e.role in ("checkbox", "switch"):
            rows.append(Row(e.label, "yes" if e.value == "checked" else "no", at=[e], kind="switch"))
        elif e.editable and not _LOOKS.search(f"{e.role} {e.label}"):
            now, options = _split(e.value)
            rows.append(Row(e.label, now, options, [e], "list" if options else "text"))
    rows = [r for r in rows if not any(n > 1 and r is groups[k] for k, n in several.items())]  # they are not a choice
    rows = [r for r in rows if not (r.kind == "buttons" and r.at[0].role == "button" and _one_each(r, obs))]
    return [r for r in rows if r.label and not _about_time(r) and not (r.kind == "buttons" and len(r.at) < 2)]


def _about_time(r: Row) -> bool:
    label = r.label
    if r.kind == "switch":
        return False
    if r.kind == "buttons" and any(_VIEW.fullmatch(o) for o in r.options):
        return True
    some = [r.value, *r.options]
    if sum(bool(re.search(r"\d{1,2}[:.]\d\d\b|\d{4}", o)) for o in some) > len(some) // 2 or " (like " in label:
        return True
    return r.kind != "buttons" and bool(_TIMES.search(label)) and not re.search(r"\bhours\b", label, re.I)


def is_final(e: Element | None) -> bool:
    """Whether a button may take what is in the form. It need not say "save"."""
    return (e is not None and e.role == "button" and e.chosen is None and e.value not in ("expanded", "collapsed")
            and not _STEPPER.match(e.label) and not _RETREATS.match(e.label))


def blank_form(rows: list[Row], request: str) -> tuple[str, dict]:
    """The prompt, and the rules for the answer."""
    lines, props = [f"Request: {request}", "Fields of the form:"], {}
    for i, r in enumerate(rows, 1):
        kind = " (yes or no)" if r.kind == "switch" else f" (one of: {' / '.join(r.choices)})" if r.choices else ""
        lines.append(f"{i}. {r.label[:100]}{kind}")
        props[str(i)] = {"enum": [UNSAID, *dict.fromkeys(r.choices)]} if r.choices else {
            "type": "string", "pattern": r"^[^\s:,.<>][^<>\n]{0,89}$"}
    return "\n".join(lines), {"type": "object", "properties": props, "required": list(props),
                              "additionalProperties": False}


# --- numbers as they are spoken ---

_UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen".split())} | {"oh": 0}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_WORD = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+(?:['’][^\W\d_]+)?|[½¼¾]")


def numbers(text: str) -> set[float]:
    """Every number that a text may mean, in digits or words: "a dozen", "four one seven", "eighteen pounds forty"."""
    words = [w.lower() for w in _WORD.findall(text[:1500])]
    found: set[float] = set()
    i = 0
    while i < len(words):
        w = words[i]
        if w[0].isdigit():
            try:
                n = float(re.sub(r",(?=\d{3}\b)", "", w).replace(",", "."))
            except ValueError:
                n = None
            i += 1
            if n is not None:
                if i < len(words) and words[i] in (big := {"dozen": 12, "hundred": 100, "thousand": 1000}):
                    n *= big[words[i]]
                    i += 1
                found.add(n)
            continue
        if (w in _UNITS or w in _TENS) and i + 1 < len(words) and words[i + 1] == "dozen":
            found.add(12.0 * (_UNITS.get(w) or _TENS.get(w) or 0))
            i += 2
            continue
        if w in _UNITS or w in _TENS:
            n, digits, k, last = 0.0, [], i, None
            total = 0.0
            while k < len(words):
                x = words[k]
                if x in _UNITS:
                    if last in ("unit", "teen") or last == "ten" and _UNITS[x] > 9:
                        break
                    n += _UNITS[x]
                    last = "teen" if _UNITS[x] > 9 or x in ("zero", "oh") else "unit"
                elif x in _TENS:
                    if last in ("unit", "teen", "ten"):
                        break
                    n, last = n + _TENS[x], "ten"
                elif x == "hundred" and last:
                    n, last = (n or 1) * 100, "hundred"
                elif x == "thousand" and last:
                    total, n, last = total + (n or 1) * 1000, 0.0, "thousand"
                elif x == "and" and last in ("hundred", "thousand") and k + 1 < len(words) and (
                        words[k + 1] in _UNITS or words[k + 1] in _TENS):
                    pass
                else:
                    break
                k += 1
            n += total
            found.add(n)
            if words[k:k + 3] == ["and", "a", "half"]:
                many = {"thousand": 1000, "hundred": 100}.get(words[k + 3] if k + 3 < len(words) else "", 1)
                found.add((n + 0.5) * many)
            if k + 1 < len(words) and words[k] in ("point", "pounds", "pound", "dollars", "euros"):
                cents = numbers(" ".join(words[k + 1:k + 3]))
                found |= {n + c / (10 if words[k] == "point" and c < 10 else 100) for c in cents if 0 < c < 100}
            while i < len(words) and words[i] in _UNITS and _UNITS[words[i]] < 10:  # digits read out one by one
                digits.append(str(_UNITS[words[i]]))
                i += 1
            if len(digits) > 1:
                found.add(float("".join(digits)))
            i = max(i, k)
            continue
        if w in ("dozen", "½", "half", "quarter", "¼", "couple", "pair", "twice", "once", "both", "single"):
            found.add({"dozen": 12, "½": .5, "half": .5, "quarter": .25, "¼": .25, "couple": 2, "pair": 2, "twice": 2,
                       "once": 1, "both": 2, "single": 1}[w])
            if w == "half" and words[i + 1:i + 3] == ["a", "dozen"]:
                found.add(6.0)
        elif w in ("a", "an") and i + 1 < len(words) and words[i + 1] in ("hundred", "thousand"):
            words[i] = "one"
            continue
        i += 1
    return found


def _number(text: str) -> float | None:
    """The one number that a field holds, with at most a unit or a currency beside it."""
    m = re.fullmatch(r"\W*(\d+(?:,\d{3})*(?:[.,]\d+)?)\W*(?:[a-z°]+\.?)?\W*", text.strip(), re.I)
    return float(re.sub(r",(?=\d{3}\b)", "", m[1]).replace(",", ".")) if m else None


def _in_units(label: str, request: str) -> set[float]:
    """The numbers of the request, also as hours when the label asks for hours and minutes were said, or the reverse."""
    found = numbers(request)
    if re.search(r"\bhours?\b", label, re.I) and re.search(r"\bmin(ute)?s?\b", request, re.I):
        found |= {round(n / 60, 4) for n in found if n >= 5}
    if re.search(r"\bmin(ute)?s?\b", label, re.I) and re.search(r"\bhours?\b", request, re.I):
        found |= {n * 60 for n in found}
    return found


# --- words ---

_EMPTY = frozenset("a an the of for to in on at by with and or is are be it its this that my our your his her their "
                   "we i you he she they not no yes do does can will please want wants need needs customer".split())


def _stem(word: str) -> str:
    word = re.sub(r"['’]s?$", "", word.lower())
    for end in ("ing", "ers", "ies", "ed", "es", "er", "ly", "s", "y", "e"):
        if word.endswith("ss") or end == "y" and re.search(r"[aeiou]y$", word):  # "class" and "classes", "stay"
            break
        if word.endswith(end) and len(word) - len(end) >= 3:
            return word[:-len(end)]
    return word


def _stems(text: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(text) if not w[0].isdigit() and w.lower() not in _EMPTY and len(w) > 1}


def _backed(option: str, others: list[str], request: str, label: str = "") -> bool:
    """Whether the request has the words that tell this option from the other ones."""
    if re.fullmatch(r"[A-Z]{1,2}\d?", option.strip()):  # "shelf C"
        return bool(re.search(rf"(?<![\w'’]){re.escape(option.strip())}(?![\w'’])", request))
    common = set.intersection(*(_stems(o) for o in others)) if others else set()
    mine, said = _stems(option) - common, _stems(request)
    if option.lower() in ("yes", "no"):
        return bool(_stems(label) & said)
    figures = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", option)}
    if figures and not figures <= numbers(request) and not mine & said:
        return False
    if figures and any(_stems(o) == _stems(option) for o in others):  # "3 days" or "5 days"
        return figures <= numbers(request)
    return bool(mine & said) or bool(figures) and not mine


_LIGHT = frozenset(map(_stem, "has have had having given gave get gets got add order include give make".split()))
_CALLED = _re(r"\b(product|item|description|article|goods|plant|kit|name|title|model|stock|species|breed|book|dish|"
              r"instrument|subject|course|activity|service|treatment|what|task|to-?do|object|asset)\b")
_LEADS = _re(r"(\W*\b(\d[\d.,]*|an?|the|some|both|of|pair|couple|dozen|" + "|".join([*_UNITS, *_TENS]) + r")\b)+")
_NAME_ENDS = _re(r"[,.;:(]|\b(in|on|at|for|from|with|without|that|which|who|has|needs|it|is|and|as)\b")


def _names(r: Row, rows: list[Row], said: dict) -> list[list[str]]:
    """What the other fields call the thing that the form is about, on screen and as the model noted it: "signal box"
    for "two signal boxes in O gauge"."""
    found = []
    for i, o in enumerate(rows, 1):
        if o is r or o.kind == "switch" or not (o.choices or _CALLED.search(o.label) or _NAME_LABEL.search(o.label)):
            continue
        for text in (o.value, str(said.get(str(i), UNSAID))):
            name = _NAME_ENDS.split(_LEADS.sub("", text, 1) if _LEADS.match(text) else text, 1)[0]
            if name.strip() and not text.lower().startswith(UNSAID):
                found.append(whole := [_stem(w) for w in _WORD.findall(name)])
                if not o.choices:  # "O gauge signal box" for "signal boxes in O gauge"
                    found += [whole[-3:], whole[-2:]]
    return sorted(found, key=len, reverse=True)


def _answered(r: Row, rows: list[Row], said: dict, request: str) -> tuple[bool, bool]:
    """Whether the request may say yes to a question, and whether it plainly does. "Somebody has given us two signal
    boxes" says nothing about "Has its original box": "has" can be about anything, and the boxes are the thing itself.
    What the thing is like may be an answer: "a fragile vase"."""
    words, things = [_stem(w) for w in _WORD.findall(request)], set()
    for name in _names(r, rows, said):
        for at in range(len(words) - len(name), -1, -1):
            if name and words[at:at + len(name)] == name:
                things.add(name[-1])
                words[at:at + len(name)] = [""]
    about, everything = _stems(r.label), _stems(request)
    asks = about - _LIGHT
    told = asks & everything & set(words)
    plain = bool(asks - things) and asks <= told and about <= everything
    whole = bool(about) and about <= everything and not asks & things  # also if it is a part of the name
    exact = bool(re.search(rf"(?<!\w){re.escape(r.label.strip())}(?!\w)", request, re.I))  # "a cake gluten free"
    most = bool(r.choices) or len(told) * 2 >= len(asks)  # "Do you have any allergies that we should know about?"
    return plain or whole or exact or most and bool(told - things), plain


_NAME_LABEL = _re(r"\b(name|by|who|customer|contact|person|member|student|owner|resident|guest|teacher)\b")
_PART_NAME = _re(r"\b(first|given|fore|christian|last|family|sur|nick|user|middle)[ -]?(name)?\b|initials")


def with_article(name: str, request: str) -> bool:
    """Whether the article may belong to a name. It does not in "The Lake Ride is too long", where it starts the
    sentence."""
    return bool(re.search(r"\b(names?|called|renam\w*|titles?|titled|spell\w*|correct\w*)\b", request, re.I)
                or not re.search(rf"(^|[.!?]\s+){re.escape(name)}\s+(is|are|has|needs|should|was)\b", request)
                or len(re.findall(re.escape(name.split(" ", 1)[-1]), request, re.I)) > 1)


def _cut_name(r: Row, want: str, request: str) -> bool:
    """Whether the field has only a part of a name that was given in full."""
    now, full = r.value.split(), want.split()
    if not _NAME_LABEL.search(r.label) or _PART_NAME.search(r.label) or not now or not len(now) < len(full) <= 4:
        return False
    if full[0].lower() == "the" and not with_article(want, request) or not all(
            w[:1].isupper() for w in full):
        return False
    if not re.search(rf"(?<!\w){re.escape(want)}(?!\w)", request, re.I):
        return False
    return [w.lower() for w in now] in ([w.lower() for w in full[:len(now)]], [w.lower() for w in full[-len(now):]])


_NO_NAME = _re(r"(mon|tues|wednes|thurs|fri|satur|sun)day|january|february|march|april|may|june|july|august|september|"
               r"october|november|december|i")


def _whole_name(r: Row, request: str) -> str | None:
    """The full name, if the field has the first name only: "Wilf Tanner" for "Wilf"."""
    now = r.value.strip()
    if not _NAME_LABEL.search(r.label) or _PART_NAME.search(r.label) or not re.fullmatch(r"[^\W\d_]{2,20}", now):
        return None
    last = r"([A-Z][^\W\d_]+(?:-[A-Z][^\W\d_]+)?)(?!['’]?\w)"
    found = set(re.findall(rf"(?<!\w){re.escape(now.capitalize())} {last}", request))
    if len(found) != 1 or _NO_NAME.fullmatch(last := found.pop()) or len(last) > 1 and last.isupper():
        return None
    alone = re.search(rf"(?<!\w){re.escape(now)}(?! {re.escape(last)})(?!\w)", request, re.I)
    return None if alone else f"{now.capitalize()} {last}"


# What a page with a form has beside it. None of these keeps what was filled in.
_ELSE = _re(r"\b(delete|remove|log ?out|sign ?out|copy|print|export|download|share|convert|calculate|search|find|"
            r"filter|preview|upload|edit|amend|call|help|start over|show|view|open|hide|test|try|paste|unsubscribe|"
            r"change|restore|defaults?|deactivate|disable|disconnect|connect|block|manage|sync|verify|"
            r"check(?! in)|forget|new|back)\b|\b(next|continue)\b(?= (?!to\b)\w)")


def ends(obs: Observation, filled: dict[str, str]) -> Element | None:
    """The one button that ends the form that was filled in: the one that sends a real form, or the only one that
    follows the fields in the same part of the page. One field beside one button may be anything, such as a row of a
    list."""
    at = [n for n, e in enumerate(obs.elements) if e.editable and e.form and filled.get(e.label) == e.value]
    forms = [obs.elements[n].form for n in at]
    most = sorted({forms.count(f) for f in forms}, reverse=True)
    if not forms or [forms.count(f) for f in set(forms)].count(most[0]) > 1:
        return None  # as much was filled in in one form as in the other
    mine = max(forms, key=forms.count)
    at = [n for n in at if obs.elements[n].form == mine]
    if len({obs.elements[n].label for n in at}) != len(at):
        return None
    after = [e for e in obs.elements[at[-1] + 1:] if e.form == mine and is_final(e)]
    buttons = [e for e in obs.elements if e.form == mine and is_final(e)]
    if any(_ELSE.search(e.label) for e in (after if len(buttons) == 1 else [b for b in buttons if b.submits])):
        return None
    if real := [e for e in buttons if e.submits]:
        return real[0] if len(real) == 1 and real[0].enabled else None
    if len(at) == 1 and " (options: " in obs.elements[at[0]].value:
        return None  # a list that was set by itself mostly works at once
    several = sum(e.form == mine and (e.editable or e.role in ("checkbox", "switch", "radio")) for e in obs.elements)
    return after[0] if len(after) == len(buttons) == 1 and several > 1 and after[0].enabled else None


_EDITS = _re(r"\W*(edit|change|amend|rename|update|modify) (?P<what>\w.*)")


def leads_on(step: dict, e: Element, obs: Observation, request: str) -> bool:
    """Whether a step is plainly part of a change: "Edit Rye loaf", or a new name typed over the old one."""
    said = _stems(request)
    if step["do"] == "click" and e.role == "button" and _EDITS.fullmatch(e.label):
        fit = {o.label: len(_stems(x["what"]) & said) for o in obs.elements
               if o.role == "button" and (x := _EDITS.fullmatch(o.label))}
        return fit[e.label] > 0 and list(fit.values()).count(fit[e.label]) == 1 and fit[e.label] == max(fit.values())
    old, new = e.value.strip().lower(), step.get("text", "").strip().lower()
    return (step["do"] == "fill" and e.role == "textfield" and old != new and all(
        len(x) > 2 and re.search(rf"(?<!\w){re.escape(x)}(?!\w)", request, re.I) for x in (old, new))
        and bool(re.search(r"[^\W\d_]", old)))


_COUNTS = _re(r"\b(quantity|qty|how many|number of|count|copies|amount|people|guests|places)\b")
_THING = _re(r"\b(product|item|description|article|goods|plant|kit|name of|what)\b")


def _without_count(r: Row, rows: list[Row]) -> str | None:
    """The thing without how many of it, if another field has that: "almond croissants" beside a quantity of 24."""
    counts = {_number(o.value) for o in rows if o is not r and o.kind == "text" and _COUNTS.search(o.label)} - {None}
    words = r.value.split()
    if not counts or not _THING.search(r.label) or not 1 < len(words) <= 8:
        return None
    for n in range(len(words) - 1, 0, -1):
        head, rest = [w.lower().rstrip(",") for w in words[:n]], " ".join(words[n:])
        if all(w.isdigit() or w in _UNITS or w in _TENS or w in ("a", "dozen", "hundred", "and") for w in head) and (
                numbers(" ".join(head)) & counts) and re.match(r"[^\W\d_]{3}", rest):
            return rest
    return None


# The number that belongs into the field has to be worked out: "five more", "split three ways".
_NUM = r"(\d[\d.,]*|" + "|".join([*_UNITS, *_TENS, "hundred", "a few", "a", "half"]) + ")"
_RELATIVE = _re(rf"\b{_NUM} (\w+ )?(more|fewer|less|extra|additional|times|percent|others?)\b|%|\banother\b|"
                rf"\b(up|down|raise|increase|lower|reduce|cut|change|drop|go|goes) (\w+ ){{0,4}}by {_NUM}\b|"
                r"\b(split|divide[ds]?|shared?|double|twice|triple|halve|half the|each|apiece|altogether|in total)\b")


_OFF = _re(r"\b(off|disable|deactivate|stop|without|no|not|never|un[a-z]+|remove|hide|mute|cancel)\b|n['’]?t\b")
_LAST_NAME = _re(r"\b(surname|(last|family) ?name)\b")


def _surname(r: Row, rows: list[Row]) -> str | None:
    """The surname alone, if the first name has a field of its own and was put into both."""
    first = [o.value.strip().lower() for o in rows if _re(r"(first|given) ?name|forename").search(o.label)]
    if len(first) != 1 or not first[0] or not _LAST_NAME.search(r.label):
        return None
    now = r.value.strip()
    return now[len(first[0]):].strip() or None if now.lower().startswith(first[0] + " ") else None


_LENGTHS = [(_re(r"(?<!half )(?<!quarter of )(?<!quarters of )\ban hour\b(?! and)"), 1.0),
            (_re(r"\ban hour and a half\b"), 1.5), (_re(r"\bthree[- ]quarters of an hour\b"), 0.75)]


def in_minutes(r: Row, request: str) -> str | None:
    """The hours that belong into a field which has the minutes instead: "0.5" for 30, after "half an hour"."""
    now, said = _number(r.value), numbers(request) | {n for p, n in _LENGTHS if p.search(request)}
    if (r.kind != "text" or now is None or now < 5 or now in said or not re.search(r"\bhours?\b", r.label, re.I)
            or re.search(r"\bmin(ute)?s?\b", r.label, re.I) or not re.search(r"\bhours?\b", request, re.I)):
        return None
    if any(a * b == now for a in said for b in said if a > 1 and b > 1):
        return None  # the total of more people or days
    return f"{now / 60:g}" if now / 60 in said else None


_MAY_BE_EMPTY = _re(r"\b(optional|if (it|there|you|they|he|she|any|known)\b.*)")
_ID = _re(r"\b(number|no\.?)(?! of)\b")


def unsaid(rows: list[Row], said: dict, request: str, seen: set[str] = frozenset()) -> list[Row]:
    """The fields with a number that was made up: "1" as the running number of something that may have none. Most
    numbers can be looked up or worked out, so this is only about small ones in a field for a number that names a
    thing, which may stay empty and was not mentioned. The second reading of the request has to agree."""
    found = []
    for i, r in enumerate(rows, 1):
        n = _number(r.value) if r.kind == "text" else None
        about = _stems(_MAY_BE_EMPTY.sub(" ", r.label)) - {_stem("number")}
        if (n and n < 10 and _MAY_BE_EMPTY.search(r.label) and _ID.search(r.label) and not about & _stems(request)
                and str(said.get(str(i), "")).strip().lower().startswith(UNSAID)
                and n not in _in_units(r.label, request) and not any(
                    n in numbers(x) and about & _stems(x) for x in seen)):
            found.append(r)
    return found



def amiss(rows: list[Row], said: dict, request: str) -> list[tuple[Row, str]]:
    """The questions whose answer on screen is not what the request says, with what it should be."""
    found = []
    split = any(_LAST_NAME.search(r.label) for r in rows)  # a name has two fields
    for i, r in enumerate(rows, 1):
        want = " ".join(str(said.get(str(i), UNSAID)).split())
        if r.kind == "text" and not split and (whole := _whole_name(r, request)):
            found.append((r, whole))
            continue
        if _number(want) != _number(r.value) and (hours := in_minutes(r, request)):
            found.append((r, hours))
            continue
        if last := _surname(r, rows):
            found.append((r, last))
            continue
        if r.kind == "text" and (bare := _without_count(r, rows)) and want.lower() == bare.lower():
            found.append((r, bare))
            continue
        if not want or want.lower().startswith(UNSAID) or want.lower() == r.value.lower():
            continue
        if r.kind == "switch":
            about = _stems(r.label)
            if want == "yes" and not _OFF.search(request) and about and len(about & _stems(request)) * 2 >= len(
                    about) and _answered(r, rows, said, request)[0]:
                found.append((r, want))
        elif r.choices:
            if want in r.choices and _backed(want, [o for o in r.choices if o != want], request, r.label) and (
                    want.lower() != "yes" or _answered(r, rows, said, request)[0]):
                found.append((r, want))
        elif (n := _number(want)) is not None and r.value:
            now = _number(r.value)
            if now is not None and now != n and n in _in_units(r.label, request) and not _RELATIVE.search(request):
                found.append((r, str(int(n)) if n == int(n) else str(n)))
        elif not split and _cut_name(r, want, request):
            found.append((r, want))
    return found


def made_up(value: str) -> bool:
    """Whether a text that the agent wrote is a placeholder: "[Insert date]". A number may have been looked up."""
    return bool(re.fullmatch(r"\W*[\[<{].*[\]>}]\W*", value))


def _worked_out(label: str, request: str) -> set[float]:
    """Numbers that the request may stand for: "two adults and three children", "me and two friends", "two weeks"."""
    said = sorted(_in_units(label, request))[:12]
    times = {n * m for n in said for m in [*said, 7, 12, 60, 100, 1000]}
    return times | {n + m for n in said for m in said if n != m} | {n + 1 for n in said}


def in_doubt(r: Row, want: str, request: str, again: bool = False, rows: list[Row] = (), said: dict | None = None
             ) -> bool:
    """Whether the request may have words for what the form says as well. `again` is for a second entry."""
    if r.kind == "switch":
        return again or not _answered(r, rows, said or {}, request)[1]
    if r.choices and want.lower() == "yes" and not _answered(r, rows, said or {}, request)[1]:
        return True
    if want.lower().startswith(r.value.lower() + " "):
        return True  # "Mia French" may be about lessons in French
    if r.choices:
        return bool(r.value) and r.value in r.choices and _backed(
            r.value, [o for o in r.choices if o != r.value], request, r.label)
    if in_minutes(r, request) == want:
        return True  # it may be a total, or about something else
    n = _number(r.value)
    return n is not None and n in _in_units(r.label, request) | _worked_out(r.label, request)


def either(r: Row, want: str, request: str, swapped: bool) -> str:
    """The second question about a difference. The answer is A or B."""
    now = r.value or "nothing chosen"
    if r.kind == "switch":
        now, want = ("yes", "no") if r.value == "yes" else ("no", "yes")
    a, b = (want, now) if swapped else (now, want)
    return (f"Request: {request}\nThe form asks: {r.label[:100]}\nA: {a}\nB: {b}\n"
            "Do not plan. Which answer fits the request better? Answer A or B.")


CHECKS = ("You check whether a user's spoken request has been entered completely. You are given the request and the "
          "entry that was sent.")
SURE = 1.0  # at which no request for two entries was taken for one, when this was measured


def anything_else(request: str, entry: dict[str, str], swapped: bool) -> str:
    """Whether a request asks for more than the entry that was sent. The answer is A if not, or B if swapped."""
    sent = "; ".join(f"{k[:60]}: {v[:90]}" for k, v in entry.items() if v)
    both = ["the request asks for nothing else", "the request also asks for something else, which is not in this entry"]
    a, b = reversed(both) if swapped else both
    return (f"Request: {request}\nEntry that was sent: {sent}\nA: {a}\nB: {b}\n"
            "Do not plan. Which is right? Answer A or B.")


def sets(r: Row, want: str, do: dict, e: Element | None) -> bool:
    """Whether a step puts it right."""
    at, right = step(r, want)
    if e is None or (e.role, e.label, e.frame) != (at.role, at.label, at.frame):
        return False
    return do["do"] == "click" if right["do"] == "click" else (
        do["do"] == "fill" and do.get("text", "").strip().lower() == want.lower())


def shows(obs: Observation, r: Row, want: str) -> bool:
    """Whether the form now has it."""
    for e in obs.elements:
        if r.kind == "buttons" and e.label == want and (e.role, e.group) == (r.at[0].role, r.at[0].group):
            return on_now(e)
        if r.kind != "buttons" and (e.role, e.label) == (r.at[0].role, r.at[0].label):
            if r.kind == "switch":
                return (e.value == "checked") == (want == "yes")
            if _split(e.value)[0].lower() == want.lower():
                return True
    return False


def step(r: Row, want: str) -> tuple[Element, dict]:
    """What to do to put it right."""
    if r.kind == "switch":
        return r.at[0], {"do": "click"}
    if r.kind == "buttons":
        return r.at[r.options.index(want)], {"do": "click"}
    return r.at[0], {"do": "fill", "text": want}
