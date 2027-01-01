"""The number of people a booking is for: what the user asked, and what the screen says.

Small models press "More" once and move on, whatever number was asked for. Here the two numbers are compared in code.
Steering towards a wrong number is worse than not checking. So this only has an opinion about a clear booking request
("a table for four") and one counter that is clearly for people. A number it does not understand ends its opinion.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .claims import _CONTENT
from .safety import consents
from .types import Element, Observation

_UNITS = "one two three four five six seven eight nine".split()
_TEENS = ("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_VALUE = {w: i for i, w in enumerate([*_UNITS, *_TEENS], 1)} | {w: 10 * i for i, w in enumerate(_TENS, 2)}
_SPOKEN = re.compile(rf"\b(?:({'|'.join(_TENS)})(?:[ -]({'|'.join(_UNITS)}))?|"
                     rf"({'|'.join([*_TEENS, *_UNITS])}))\b", re.I)

_BOOKS = re.compile(r"\b(book|reserve|reservation|booking|table|tables)\b", re.I)
_WHO = r"(?:people|persons?|guests?|diners?|of us)"
_ABOUT = r"(?:about |around |exactly |just |the |a (?:party|group|family|table) of )?"
# What may follow the number in "for 4 ...". Nights, clock times, dates and ranges are not on this list.
_AFTER = (r"(?=\s*(?:$|[.,;!?](?!\d)|(?:and|but|for|on|at|by|near|inside|outside|with|under|please|tomorrow|today|next|"
          r"including|if|as|where|who|"
          r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|in(?! the (?:morning|afternoon|evening)))\b))")
# "For 7" is a number of people right after the table. "With my wife for 7" and "the court for 7" are times.
_TABLE = (r"\b(?:table|reservation|booking|(?<=book )|(?<=reserve ))"
          r"(?: (?:inside|outside|indoors|outdoors|(?:on|in|by|near) the \w+|"
          r"at (?!lunch|dinner|noon|\d)(?:the )?[a-z'’]+(?: (?!for\b)[a-z'’]+)?))? ?")
_FOR = re.compile(rf"\bfor {_ABOUT}(\d+)[ -]{_WHO}\b|{_TABLE}\bfor {_ABOUT}(\d+){_AFTER}", re.I)
_SOME = re.compile(rf"(?<!for )(?<!for the )\b\d+[ -]{_WHO},? (?:is|are|has|have|needs?|"
                   r"who|with|wants?|can|can.t|cannot|will|"
                   r"won.t|do|does|don.t|doesn.t|eats?|in an?|on an?)\b", re.I)
_TONIGHT = re.compile(rf"\bfor {_ABOUT}(\d+) (?:tonight|this (?:evening|morning|afternoon))\b", re.I)
_PARTY = re.compile(rf"\b(?:party|group|family) of (\d+)\b|"
                    rf"(?<![:.,/\d-])(?<!to )(?<!or )(?<!- )\b(\d+)[ -]{_WHO}\b", re.I)
_CLOCK = re.compile(r"\b\d+[:.]\d\d\b|\b\d+ ?(?:am|pm|a\.m\.?|p\.m\.?|o.?clock)\b|\b\d+ [1-5]\d\b|"
                    r"\b(?:half|quarter) (?:past |to )?\d+\b|\b(?:noon|midday|midnight)\b|"
                    r"\b(?:at|by|around|from|until|till|before|after|past) \d+(?:[:.]\d\d)?\b(?! people)"
                    r"(?: ?(?:am|pm|a\.m\.?|p\.m\.?|o.?clock)\b)?", re.I)
_TURN = re.compile(r"\b(?:no,? wait|no,? \d|actually|i mean|or rather|sorry|make (?:it|that)|"
                   r"change (?:it|that) to)\b", re.I)
_OPENS = re.compile(r"\b(?:no|oh|wait|well|hmm|sorry|actually)\b", re.I)  # nothing was said yet
# "No, five", "make it five", "I said five people". A number alone may answer another question, such as the time.
_FIXES = re.compile(r"(?:\W|\b(?:oh|please|yes|wait|for|a table|a party of)\b)*"
                    r"(?P<says>(?:\b(?:no|wait|actually|sorry|i mean|i meant|i said|or rather|make (?:it|that)|"
                    r"change (?:it|that) to|we are|we.re|we will be|we.ll be|there are|there will be)\b\W*)+)?"
                    rf"(?:\W|\b(?:for|a table|a party of)\b)*(?P<n>\d+)(?P<who> {_WHO})?"
                    r"(?:\W|\b(?:please|instead|now|then|after all|in total|not \d+)\b)*", re.I)
# Follow-ups that say nothing about the number. After anything else, such as "my wife is coming too", it is in doubt.
_ASIDE = re.compile(r"(?:\W|\b(?:yes|yeah|yep|ok|okay|sure|please|thanks|thank you|continue|go on|go ahead|carry on|"
                    r"and|on|in|at|by|near|the|a|terrace|patio|garden|balcony|window|bar|inside|outside|indoors|outdoors|"
                    r"tonight|today|tomorrow|this|next|week|evening|"
                    r"morning|afternoon|lunch|dinner|early|late|"
                    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b)*", re.I)
_SHARE = re.compile(r"\b(me|us|myself) and\b|"
                    r"\band (me|my|i|his|her|our|their)\b|\b(and|plus|with|including)( my| our| a| the| \d+)* "
                    r"(kids?|child(ren)?|bab(y|ies)|toddlers?|infants?|friends?|others?|more|extra|guests?|people)\b|"
                    r"\band a half\b|\bplus\b|\bas well\b|\btoo\b|"
                    r"\b(without|except|minus|(not|rather than|instead of) (for )?\d+)\b|"
                    r"\b(bring|bringing|coming|joining|join|more than|less than|fewer than|"
                    r"at least|at most|up to|over|under)\b", re.I)
_WE_ARE = re.compile(r"\b(?:we are|we.re|we will be|we.ll be|there are|there will be) (?:\w+ )?(\d+)\b", re.I)
# "For four and ask for a high chair" goes on with the task. "For four and Tom" goes on with the people.
_JOINED = re.compile(r"\W*(?:and (?!(?:then |also |please )*(?:ask|add|request|say|choose|pick|make|put|note|"
                     r"confirm|write|"
                     r"select|enter|book|reserve|order|leave|set|mention|find|show|send|get|check|use|include|don.t)\b)|"
                     r"with (?!(?:a|an|the|no|some|good|high|extra|outdoor|outside|window|sea)\b))", re.I)
# "For eight on Friday with my wife": the eight is a time after all.
_WHO_ELSE = re.compile(r"\b(with (?!(a|an|the|no|some|good|high|extra|outdoor|outside|"
                       r"window|sea)\b)|just|only|our|my(?! (calendar|diary|name)\b)|we|"
                       r"for (?!\d|(a|an|some|more)\b|"
                       r"((the|our|my) )?(breakfast|brunch|lunch|dinner|supper|birthday|anniversary)\b))", re.I)
_THINGS = re.compile(r"\b(with|and|ask|add|request|note|order)\b", re.I)  # "make it two" may be two of these
_TIME = re.compile(r"\d:\d\d|\d ?[ap]\.?m\b|\b(evening|tonight|night|dinner|lunch|breakfast|brunch|"
                   r"morning|afternoon|noon|"
                   r"midday|times?|hour|early|late)\b|o.clock", re.I)
# An existing booking has an old number and a new one, and other people may be told about it.
_EXISTING = re.compile(r"\b(my|our|the|existing) (current |existing )?(booking|reservation)\b|"
                       r"\b(change|update|modify|amend|cancel|invite|tell|message|e-?mail|remind)\b", re.I)


def _digits(text: str) -> str:
    def value(m):
        return str(_VALUE[m[3].lower()] if m[3] else _VALUE[m[1].lower()] + (_VALUE[m[2].lower()] if m[2] else 0))
    return _SPOKEN.sub(value, " ".join(text[:600].split()))


def _first(text: str) -> int | None:
    """The number in a request to book. Two different numbers are no answer."""
    if _SHARE.search(text) or _EXISTING.search(text) or _SOME.search(text):
        return None
    clock = _CLOCK.search(text)  # "for 7 tonight" may be a time
    if any(_JOINED.match(text, m.end()) for r in (_FOR, _TONIGHT, _PARTY) for m in r.finditer(text)):
        return None
    if any(m[2] and _WHO_ELSE.search(text, m.end()) for m in _FOR.finditer(text)):
        return None
    found = {int(m[1] or m[2]) for m in _FOR.finditer(text)} | {int(m[1]) for m in _WE_ARE.finditer(text)}
    found |= {int(m[1] or m[2]) for m in _PARTY.finditer(text)}
    found |= {int(m[1]) for m in _TONIGHT.finditer(text) if clock or int(m[1]) < 5}
    return found.pop() if len(found) == 1 else None


def unsure(texts: list[str], obs: Observation, said: list[str]) -> bool:
    """Whether a number that the user gave later, such as "make it eight", may be a time that was just shown."""
    bare = any((m := _FIXES.fullmatch(_digits(t))) and not m["who"] for t in texts[1:])
    shown = [x for x in said if "-> not yet" not in x] + [e.label for e in obs.elements]
    return bare and any(_TIME.search(x) for x in shown)


def settled(obs: Observation, said: list[str]) -> bool:
    """Whether the number on screen is not for this to judge. The user may have agreed to another number in the answer
    to a question, and a counter that starts at zero may leave out the user."""
    if any(x.startswith("asked the user") and re.search(r"\d", _digits(x)) for x in said):
        return True
    at = counter(obs)
    return at is not None and at.now == 0


def asked(texts: list[str]) -> int | None:
    """For how many people the user wants to book. None when there is any doubt."""
    parts: list[str] = []
    for n, text in enumerate(texts):
        if n == 0 and (content := _CONTENT.search(text)):  # "saying a table for four" is what to write
            text = text[:content.start()]
        text, at = _digits(text), 0
        for m in _TURN.finditer(text):  # "for two, actually three"
            if re.search(r"\w", _OPENS.sub("", text[at:m.start()])):
                parts.append(text[at:m.start()])
                at = m.start()
        parts.append(text[at:])
    if not parts or not _BOOKS.search(parts[0]):
        return None
    want = _first(parts[0])
    other = (_CLOCK, _TIME, _THINGS)  # what a later number may be about instead
    clock = len(re.findall(r"\d+", parts[0])) > 1 or any(r.search(parts[0]) for r in other)
    for part in parts[1:]:
        if want is None:
            return None
        rest = _CLOCK.sub(" ", part)
        fixed = _FIXES.fullmatch(rest)
        # After "at seven", "make it eight" may be the time.
        if fixed and (fixed["who"] or fixed["says"] and not clock):
            want = int(fixed["n"])
        elif not _ASIDE.fullmatch(rest[:200]):
            return None
        clock = clock or any(r.search(part) for r in other)
    return want if want and want < 100 else None


_LABEL = re.compile(r"\b(people|persons?|guests?|diners|party size|covers)\b", re.I)
_OTHER = re.compile(r"\d|\b(additional|extra|other|more than|"
                    r"rooms?|nights?|chairs?|hours?|child(ren)?|kids?|infants?|adults?|pets?|address|phone|"
                    r"names?|e-?mail|date|times?|notes?|requests?|beds?|code|id|list|reviews?|bought|"
                    r"favou?rite)\b", re.I)
_SPLIT_UP = re.compile(r"\W*(\d+ )?(adults?|children|kids|infants)\b"
                       r"(\W+\S+){0,3}\W*", re.I)
_SAYS_PEOPLE = re.compile(r"party of|table for|\d+ (people|guests)", re.I)
_UP = re.compile(r"\+|[+ ]*(more|one more|plus|increase|increment|add|add one)", re.I)
_DOWN = re.compile(r"[-−–]|[-−– ]*(fewer|less|one (fewer|less)|"
                   r"minus|decrease|decrement|reduce|remove|remove one)", re.I)
_UP_WHO = re.compile(r"[+ ]*(more|plus|increase|increment|add)\b", re.I)
_DOWN_WHO = re.compile(r"[-−– ]*(fewer|less|minus|decrease|decrement|reduce|remove)\b", re.I)
_COUNT = re.compile(rf"(?:party of |table for )?(\d{{1,2}})( {_WHO})?(?: \(options.*)?", re.I | re.S)
_ON = re.compile(r"\W*(book|reserve|confirm|finish|complete|submit|place|pay|next|continue|proceed|go|find|search|see|"
                 r"check|agree|\d+[:.]\d|\d+ ?[ap]m)", re.I)
_LARGE = re.compile(r"\b(large|larger|big|bigger) (part(y|ies)|groups?|tables?)\b", re.I)
_RETREATS = re.compile(r"\W*(back|go back|cancel|close|no|not now|dismiss|clear|undo|previous|change|edit)\b", re.I)


def _of_people(label: str) -> bool:
    return bool(_LABEL.search(label)) and not _OTHER.search(label) and len(label.split()) <= 9


@dataclass
class Counter:
    now: int
    up: Element | None = None
    down: Element | None = None
    field: Element | None = None  # a text field or dropdown, instead of two buttons


def _heading(obs: Observation, i: int, row: list[Element]) -> str:
    """The text that names a number: in its own row, or else the one just before that row."""
    number = obs.elements[i]
    beside = [t for t in row if not t.interactive and t is not number and re.search(r"[^\W\d]", t.label)]
    if beside:
        return min(beside, key=lambda t: abs(t.center[0] - number.center[0])).label
    above = [t for t in obs.elements[:i] if not any(t is r for r in row) and (t.label or t.interactive)]
    return above[-1].label if above and not above[-1].interactive else ""


def _pick(buttons: list[Element], plain: re.Pattern, with_who: re.Pattern) -> Element | None:
    return next((b for b in buttons if plain.fullmatch(b.label.strip())
                 or with_who.match(b.label) and _of_people(b.label)), None)


def counter(obs: Observation) -> Counter | None:
    """The one place on screen that says for how many people it is."""
    found = []
    for i, e in enumerate(obs.elements):
        if e.role not in ("button", "link", "menuitem", "tab") and _SPLIT_UP.fullmatch(e.label[:80]):
            return None  # adults and children are counted apart
        if not e.enabled and e.role != "text":
            continue  # it may work after another choice, such as the day
        row = [b for b in obs.elements if abs(b.center[1] - e.center[1]) < 20]
        near = sorted((b for b in row if b.role == "button"), key=lambda b: abs(b.center[0] - e.center[0]))
        up, down = _pick(near, _UP, _UP_WHO), _pick(near, _DOWN, _DOWN_WHO)
        if e.editable or e.role in ("dropdown", "popup"):
            m = _COUNT.fullmatch(e.value.strip())
            if m and (_of_people(e.label) or not e.label and _SAYS_PEOPLE.match(e.value)):
                found.append(Counter(int(m[1]), *((up, down) if up and down else ()), field=e))
            continue
        if e.interactive or not (m := _COUNT.fullmatch(f"{e.label} {e.value}".strip())):
            continue
        if up and down and (up.enabled or down.enabled) and (_of_people(up.label) or _of_people(_heading(obs, i, row))):
            found.append(Counter(int(m[1]), up, down))
    return found[0] if len(found) == 1 else None


def _same(a: Element | None, b: Element | None) -> bool:
    return a is not None and b is not None and (a.el, a.label) == (b.el, b.label)


def _chosen(e: Element, want: int) -> bool:
    """An option in the open menu of a counter: "4", "4 people" or, for eight people or more, "8+"."""
    if m := re.fullmatch(rf"(\d{{1,2}})\+( {_WHO})?", e.label.strip(), re.I):
        return want >= int(m[1])
    m = _COUNT.fullmatch(e.label.strip())
    return m is not None and int(m[1]) == want


def wrong(texts: list[str], obs: Observation) -> str | None:
    """What to do about a number on screen that is not the one asked for."""
    want = asked(texts)
    at = counter(obs) if want is not None else None
    if at is None or at.now == want:
        return None
    if at.field is not None:
        how = f'Set "{at.field.label or at.field.value[:20]}" to {want}'
    else:
        times = abs(want - at.now)
        how = f'Press "{(at.up if want > at.now else at.down).label}" {times} more time{"s" * (times > 1)}'
    return f"it is set to {at.now} people, but the user asked for {want}. {how} first"


def objection(texts: list[str], step: dict, e: Element | None, obs: Observation) -> str | None:
    """Why a step has to wait: it moves on with the wrong number, or it would make the number wrong."""
    want = asked(texts)
    at = counter(obs) if want is not None else None
    if at is None:
        return None
    if step["do"] == "key":
        if step.get("text", "").lower().split("+")[-1] not in ("return", "enter", "space"):
            return None
        e = obs.focused
        if e is not None and e.editable and step["text"].lower().endswith("space"):
            return None
        if e is None or e.role not in ("button", "menuitem", "link"):
            return wrong(texts, obs)
    elif step["do"] not in ("click", "double_click") or e is None or e.role not in ("button", "menuitem", "link"):
        return None
    if _chosen(e, want):
        return None
    if _same(e, at.up) and want > at.now or _same(e, at.down) and want < at.now:
        return None
    if _same(e, at.up) or _same(e, at.down):
        return wrong(texts, obs) or f"it is already set to {want} people, as asked. Leave it and go on"
    label = e.label.strip()
    need = at.field or (at.up if want > at.now else at.down)
    if at.now != want and not need.enabled and not _ON.match(label):
        return None  # another choice, such as the terrace, may allow more people
    if at.field is not None and re.fullmatch(r"\W*(apply|ok|okay|done|set|save|select)\W*", label, re.I):
        return None  # closes the list that the number was picked from
    accepts = consents(label) and not re.search(r"\b(book|reserve|continue|confirm)\b", label, re.I)
    if _RETREATS.match(label) or _LARGE.search(label) or accepts:
        return None
    return wrong(texts, obs)


_MADE = re.compile(r"\b(table|booking|reservation|room|place|seats?|order)\b.{0,40}\b(booked|reserved|"
                   r"confirmed|complete|"
                   r"successful|received)\b|^\W*(booked|reserved)\b|\b(have|.ve) (booked|reserved)\b|"
                   r"\breference\W+(?=\S*\d)|\byou.?re (all )?(booked|set)\b", re.I)
_NOT_MADE = re.compile(r"\b(not|no longer|until|once|when|if|already|cannot|before|please|will|to be|fully|"
                       r"every|optional|"
                       r"instantly|by (e-?mail|text|phone|sms))\b|(?:n['’]t|cannot)\b|\?", re.I)
_TO_GO = re.compile(r"\W*(book|reserve|confirm|finish|complete|submit|place|pay)\b", re.I)


def confirmed(obs: Observation) -> bool:
    """Whether a text on screen says that a booking was made."""
    return any(_MADE.search(e.label) and not _NOT_MADE.search(e.label) for e in obs.elements
               if not e.interactive and len(e.label) < 200 and "rights reserved" not in e.label.lower())


def made(before: Observation, after: Observation) -> bool:
    """Whether the screen newly says that the booking was made. A form that just opened has a button to make it."""
    had = {e.label for e in before.elements}
    said = any(_MADE.search(e.label) and not _NOT_MADE.search(e.label) for e in after.elements
               if not e.interactive and e.label not in had and len(e.label) < 200)
    to_go = any(e.role in ("button", "link") and _TO_GO.match(e.label) for e in after.elements)
    return said and (counter(before) is not None or not to_go)


def helps(texts: list[str], e: Element | None, obs: Observation) -> bool:
    """Whether using this brings the number closer to the one asked for."""
    want = asked(texts)
    at = counter(obs) if want is not None else None
    if at is None or at.now == want:
        return False
    if e is not None and e.role == "menuitem" and _chosen(e, want):
        return True
    return _same(e, at.field) or _same(e, at.up if want > at.now else at.down)


def moved(before: Observation, after: Observation) -> bool:
    a, b = counter(before), counter(after)
    return a is not None and b is not None and a.now != b.now


def done_with(texts: list[str], e: Element | None, obs: Observation, risk: str | None) -> bool:
    """Whether this press took the number asked for with it: "4 people", or "Book table" at the right number."""
    want = asked(texts)
    if want is None or e is None or e.role not in ("button", "link", "radio"):
        return False
    if (one := _COUNT.fullmatch(e.label.strip())) and int(one[1]) == want:
        return True
    at = counter(obs)
    return bool(risk) and at is not None and at.now == want and bool(_TO_GO.match(e.label))
