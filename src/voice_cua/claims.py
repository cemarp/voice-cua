"""Whether something the user asked for was really done: sent, saved, deleted or ordered.

Small models write a reply and then report it as sent. So the request says which of these steps are owed, the screen
after each press says whether one happened, and "done" is not accepted while one is missing. A press whose result is
unclear is neither counted nor repeated: the task then ends with "please check", which is the safer mistake.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .safety import harmless
from .types import Element, Observation


def _re(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


@dataclass(frozen=True)
class Kind:
    name: str
    verb: str  # for "I have not seen it being ..."
    command: re.Pattern  # how a request asks for it, at the start of a clause
    bare: re.Pattern  # the same as a single verb, as in "... delete it"
    sure: re.Pattern  # controls that do it
    weak: re.Pattern  # controls that may only open a form or a menu
    news: re.Pattern  # what the screen says once it has happened
    doing: re.Pattern  # the verb in "without ...ing"


KINDS = (
    Kind("send", "sent",
         _re(r"(send|submit|post(?! (office|code|box))|publish|repl(y|ies)|respond|write back|"
             r"e-?mail(?! (settings|notif|address|preferences))|message(?! (settings|notif))|"
             r"text(?! (size|field|box|colou?r|is))|"
             r"tweet|forward|share(?! (price|market|settings))|"
             r"tell (?!me\b|us\b|siri\b)[\w']+|let (?!me\b|us\b)[\w']+( [\w']+)? know|"
             r"(drop|shoot|give) [\w']+( [\w']+)? an? (message|e-?mail|text|line|note)|"
             r"(leave|add|write|post) a (comment|reply))\b"),
         _re(r"\b(send|submit|post|publish|email|message|tweet|forward|share)\b"),
         _re(r"\b(send|submit|post|publish|tweet|hand in)\b"),
         _re(r"\b(reply|respond|comment|share|forward|invite|message)\b"),
         _re(r"\b(sent|submitted|posted|published|shared|(have |.ve )?received your (message|form|request|application)|"
             r"thanks? (you )?for (your (message|reply|comment|feedback|enquiry)|contacting|getting in touch))\b"),
         _re(r"\b(send(ing)?|submit(ting)?|post(ing)?|publish(ing)?|repl(y|ying)|shar(e|ing))\b")),
    Kind("save", "saved",
         _re(r"(save|apply)\b"),
         _re(r"\b(save|apply)\b"),
         _re(r"\b(save|apply|update|bookmark|favou?rite|star|add to [\w ]*(list|saved|favou?rites|later))\b"),
         _re(r"\b(keep|store)\b"),
         _re(r"\b(saved|updated|applied|(changes|settings) (are |were |have been )?(stored|kept)|bookmarked|"
             r"added to [\w ]*(list|favou?rites|saved))\b"),
         _re(r"\b(sav(e|ing)|apply(ing)?)\b")),
    Kind("delete", "deleted",
         _re(r"((delete|erase|discard|trash|bin|get rid of|(throw|chuck) (away|out)|empty the (trash|bin))\b|"
             r"(clear|remove)\b"
             r"(?!.*\b(search|filters?|box|field|tick|check ?mark|selection|formatting|sort)\b)|"
             r"(move|put) .*\b(to|in) (the )?(trash|bin)\b|"
             r"take (?!me\b|us\b|a (photo|picture|screenshot|look|note)\b)"
             r"[\w' -]+? (out of my\b|(out of|off) (my|the|our|this|that) ([\w'-]+ ){0,2}(lists?|basket|cart|bag|"
             r"calendar|favou?rites|saved|recipes|library|playlist|queue|collection|schedule|plan|network)\b))"),
         _re(r"\b(delete|remove|erase|discard|trash|bin)\b"),
         _re(r"\b(delete|remove|erase|discard|trash|bin|clear|empty|get rid of|throw away)\b"),
         _re(r"(?!)"),
         _re(r"\b(deleted|removed|erased|discarded|cleared|emptied|moved to (the )?(bin|trash)|"
             r"no longer (saved|listed|(in|on) your))\b"),
         _re(r"\b(delet(e|ing)|remov(e|ing)|eras(e|ing)|discard(ing)?|clear(ing)?)\b")),
    Kind("buy", "ordered",
         _re(r"(buy|purchase|pay(?! attention)|"
             r"order(?! ((them|it|these|those) )?"
             r"([\w ]+ )?(by|from (low|high|cheap|most|least|new|old|a\b)\w*)\b)"
             r"(?! (history|status|number|details))|"
             r"(place|complete|submit|finish) ((the|my|an|this) )?(order|purchase)|put (the|my|this) order through|"
             r"check ?out(?! (the|this|that|these|those|what|how)\b)|"
             r"book(?! (reviews?|clubs?|pages?|titles?|lists?)\b)|"
             r"reserve)\b"),
         _re(r"\b(buy|purchase|order(?! \w+ (by|from)\b)|book|reserve)\b"),
         _re(r"\b(place( \w+)? order|pay|confirm|complete|finish|submit)\b"),
         _re(r"\b(buy|purchase|order|check ?out|book|reserve)\b"),
         _re(r"\b(ordered|purchased|booked|reserved|"
             r"order (is |was |has been )?(placed|confirmed|received|complete)|"
             r"(booking|reservation|payment|purchase) (is |was )?"
             r"(confirmed|received|complete|successful)|"
             r"thanks? (you )?for (your|the) (order|purchase|booking)|thank you.{0,12}order|order (number|no\.?|#))"),
         _re(r"\b(buy(ing)?|purchas(e|ing)|pay(ing)?|order(ing)?|plac(e|ing)( \w+)? order|check(ing)? ?out|"
             r"book(ing)?|reserv(e|ing))\b")),
)
_BY_NAME = {k.name: k for k in KINDS}

# reading the request -----------------------------------------------------------------

_REMIND = _re(r"\b(don.?t|do not|never) forget( to)?\b|\bremember to\b|\bmake sure (to|that you|you)\b")
_POLITE = _re(r"\W*((please|now|also|just|next|finally|first|okay|ok|so|hey|but|um+|uh+|er+m?|hm+|well|right|"
              r"all ?right|yeah|yes|yep|"
              r"actually|quickly|kindly|maybe|once more|again|after that|go ahead and|try to|"
              r"(can|could|would|will) you|i (want|need|would like|.?d like)( you)? to|i.?d like( you)? to|"
              r"i wanna|let.?s|you can)\b\W*)*")
_SPLIT = _re(r"\b(?:and|then|but|before you|so that you)\b|[.;,:!?]")
_PRESS = _re(r"(press|click|hit|tap|push|select|choose|use)( on)?( the)? ")
# From here on the words are what to write, not what to do.
_CONTENT = _re(r"\b(called|named|titled|saying|says?|said|telling|subject|message (is|that)|the message|asking|reading|"
               r"which reads|tell (?!me\b|us\b)[\w']+|let (?!me\b|us\b)[\w']+( [\w']+)? know|that i|know (that )?i)\b"
               r"|[\"“”]")
# An object that means what was just written or made, rather than one more thing.
_SAME = (r"(it|this|that|them|these|(the|my|this|your|that) ((new|whole) )?(message|e-?mail|reply|text|comment|post|"
         r"form|request|changes?|settings?|order|purchase|booking|draft|note))")
_SOON = r"(please|now|off|through|straight ?away|right (away|now)|for me|when (you.?re )?(done|finished)|too|as well)"
_ENDING = _re(rf"\s*({_SAME}|both|all|(the|my|these|those|your) [\w-]+)?(\s+(to|for) [\w.@']+)?(\s*\b{_SOON})*\s*")
_BARE = _re(r"\s*(it|this|that|them)\b")
_NOT_A_COMMAND = _re(r"\b(to|how|can|could|i|we|you|they|he|she|will|would|don.?t|not|never|did|and|then|didn.?t|"
                     r"without)\W+$")
_BAN = _re(r"\b(do not|don.?t|never|without|not to|stop before|instead of|no need to)( (actually|yet|press|click|hit|"
           r"the|even))*\s+$")
_BAN_ENDS = _re(rf"\s*({_SAME}|anything|button)?(\s+to (him|her|them|anyone|anybody|[\w']+))?"
                r"(\s*\b(yet|now|for now|at all|please|until\b.*|unless\b.*|just))*"
                r"\s*(?=$|[.;,:!?]|\b(and|then|but|just)\b)")
_COUNT = {"two": 2, "three": 3, "four": 4, "five": 5, "both": 2}


def _clauses(text: str) -> list[tuple[int, str]]:
    out, at = [], 0
    for m in [*_SPLIT.finditer(text), None]:
        clause = text[at:m.start() if m else len(text)]
        skip = _POLITE.match(clause).end()
        out.append((at + skip, clause[skip:].strip()))
        at = m.end() if m else at
    return out


def owed(texts: list[str]) -> dict[str, int]:
    """How many steps of each kind a request, with what was added to it, asks for and does not rule out."""
    wanted: dict[str, int] = {}
    for text in texts:
        text = _REMIND.sub(" please ", text)
        for name, n in _asked(text).items():
            wanted[name] = max(n, wanted.get(name, 0))
        for name in barred(text):
            wanted.pop(name, None)
    return wanted


def _asked(text: str) -> dict[str, int]:
    content = _CONTENT.search(text)
    # "tell Tom ..." is itself a command, and what follows it is what to say
    inside = content.end() if content else len(text)
    wanted: dict[str, int] = {}
    for start, clause in _clauses(text):
        for kind in KINDS:
            press = _PRESS.match(clause)
            if press:
                rest = clause[press.end():]
                if (m := kind.sure.match(rest)) and re.fullmatch(r"\s*(button|key)?( \w+)?\s*", rest[m.end():], re.I):
                    wanted[kind.name] = max(1, wanted.get(kind.name, 0))
                    break  # "submit" sends a form, unless the request also speaks of an order
                continue
            if not (m := kind.command.match(clause)):
                continue
            rest = clause[m.end():]
            if start > inside and not _ENDING.fullmatch(rest):
                continue  # "saying I will call and buy milk" asks for no purchase
            if re.fullmatch(rf"\s*({_SAME})?(\s+to [\w.@']+)?(\s*\b{_SOON})*\s*", rest, re.I):
                wanted[kind.name] = max(1, wanted.get(kind.name, 0))  # "and send it" is the same message
            else:
                n = next((_COUNT[w] for w in re.findall(r"\w+", rest.lower()[:30]) if w in _COUNT), 1)
                wanted[kind.name] = wanted.get(kind.name, 0) + (n if kind.name == "delete" else 1)
    for kind in KINDS:  # speech has no commas: "find the email from Nina delete it"
        for m in kind.bare.finditer(text):
            if m.start() < inside and _BARE.match(text[m.end():]) and not _NOT_A_COMMAND.search(text[:m.start()]):
                wanted.setdefault(kind.name, 1)
    return wanted


def barred(text: str) -> set[str]:
    """Kinds the user said not to do. A ban on something else, as in "don't reply all", is not one."""
    text = _REMIND.sub(" please ", text)
    content = _CONTENT.search(text)
    named = {w.lower() for w in re.findall(r"\bto ([\w']+)", text)}
    out = set()
    for kind in KINDS:
        for m in kind.doing.finditer(text):
            if not (ban := _BAN.search(text[:m.start()])):
                continue
            if content and ban.start() > content.start() and re.match("repl|respond", m[0], re.I):
                continue  # "saying don't reply" is part of the message
            end = _BAN_ENDS.match(text[m.end():])
            other = re.search(r"\bto ([\w']+)", end[0]) if end else None
            if end and not (other and other[1].lower() not in ("him", "her", "them", "anyone", "anybody")
                            and len(named) > 1):
                out.add(kind.name)
    if re.search(r"\b(leave|leaving|left|keep|keeping)\b.{0,30}\bunsent\b|"
                 r"\b(save|keep|leave|write|as)\b.{0,40}\b(as|in) (a |my |the )?drafts?\b", text, re.I):
        out.add("send")
    if re.search(r"\b(leave|leaving|left|keep|keeping)\b.{0,30}\bunsaved\b", text, re.I):
        out.add("save")
    return out


def by_user(text: str) -> set[str]:
    """Kinds the user reports having done themselves, as in "I sent it myself"."""
    return {k.name for k in KINDS if (m := re.search(r"\bi(.?ve| have)?( already| just)? (\w+)", text, re.I))
            and k.news.fullmatch(m[3])}


# reading the screen ------------------------------------------------------------------

_PLACES = _re(r"\b(history|past|previous|track|view|again|another|undo|sent|saved|your orders|my orders|orders|for you|"
              r"unsend|help|about)\b")
_TOPICS = _re(r"\b(details|status|settings|options|policy|preferences)\b")
_VIEWS = _re(r"\b(search|filters?|selection|coupon|code|formatting|sort|query|recent)\b")
_FOLDER = _re(r"\W*(trash|bin|recycle bin|deleted items|drafts?|outbox)( \(?\d+\)?)?\W*")
_AFFIRM = _re(r"\W*(ok|okay|yes|continue|proceed|confirm|done|finish|got it|i.?m sure)\b")
_REFUSE = _re(r"\W*(cancel|no|not now|go back|never ?mind|close|(no|don.?t|keep)\b.*)\W*")
_NEXT = _re(r"\W*(next|continue|proceed)\b")
_NOT_YET = _re(r"\b(not|cannot|unsaved|unsent|will|to be|yet|never|before|once|when|if|sure|failed|error|nothing)\b|"
               r"n.t\b|\?")
_ERROR = _re(r"\b(required|(can.?t|cannot|must not) be (blank|empty)|invalid|not valid|fail(ed|s|ure)?|declined|"
             r"try again|(do not|don.?t) have permission|not allowed|error|must (be|have|contain|enter)|"
             r"please (enter|choose|select|fill|provide|complete|add|correct)|could ?n.t|could not|unable to)\b")
_HARD = _re(r"\b(declined|fail(ed|s|ure)?|invalid|not valid|unable|could ?n.t|could not|cannot|can.?t|error|"
            r"try again)\b")
_WHEN = _re(r"\d{1,2}:\d\d|\bago\b|\b(yesterday|today|last|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
            r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|"
            r"\b(posted|sent|updated|shared) (by|on|in|from)\b")
_IS = _re(r"\b(is|are|was|were|has|have|been|successfully|now|.ve)\b")
_WRITES = _re(r"\W*(compose|write|draft|new (message|e-?mail|chat|mail|post|note))\b")
_PRESSES = ("click", "double_click", "look")
_SEND_KEYS = ("cmd+return", "ctrl+return", "cmd+enter", "ctrl+enter", "cmd+shift+d")


@dataclass
class Record:
    """What is known about the steps of one task."""

    taken: dict[str, int] = field(default_factory=dict)  # happened
    opened: set[str] = field(default_factory=set)  # started, and waiting for another press
    maybe: set[str] = field(default_factory=set)  # pressed, but the screen does not say what came of it
    seen: set[tuple[str, str]] = field(default_factory=set)  # controls on earlier screens, so not a new step

    def missing(self, want: dict[str, int]) -> set[str]:
        return {k for k in want if not self.taken.get(k)}

    def short(self, want: dict[str, int]) -> dict[str, tuple[int, int]]:
        """Kinds that happened, but fewer times than the request seems to ask for."""
        return {k: (self.taken[k], n) for k, n in want.items() if 0 < self.taken.get(k, 0) < n}

    def forget(self, kinds) -> None:
        for k in kinds:
            self.taken.pop(k, None)
            self.opened.discard(k)
            self.maybe.discard(k)

    def count(self, kinds) -> None:
        for k in kinds:
            self.taken[k] = self.taken.get(k, 0) + 1
            self.opened.discard(k)
            self.maybe.discard(k)

    def note(self, step: dict, e: Element | None, risk: str | None, before: Observation, after: Observation,
             unsure: bool = False) -> None:
        """Learn from one step that changed the screen, or that the app has not answered (`unsure`)."""
        self.seen |= {(o.role, o.label) for o in before.elements}
        label = ((e.label if e is not None else "") or step.get("text", "")).strip()
        combo = step.get("text", "").lower() if step["do"] == "key" else ""
        field_ = e is not None and e.editable
        presses = step["do"] in _PRESSES and not field_
        if presses and _REFUSE.fullmatch(label) or combo in ("escape", "esc"):
            self.opened.clear()
            return
        if not presses and not combo and step["do"] != "menu":
            return
        dialog = before.snapshot == -1 or any(_REFUSE.fullmatch(b.label) for b in _buttons(before.elements))
        had = {(o.role, o.label) for o in before.elements}
        new = [o for o in after.elements if (o.role, o.label) not in had]
        fresh = [o for o in new if (o.role, o.label) not in self.seen]  # not the page behind a cart that closed
        texts = [f"{o.label} {o.value}".strip() for o in new if not o.interactive]
        wrong = any(_ERROR.search(t) for t in texts)
        hard = any(_HARD.search(t) for t in texts)  # an order number beside "card declined" is no success
        nothing = _nothing_written(before, after, label)
        yes = _AFFIRM.match(label) if presses else combo in ("return", "enter")
        for kind in KINDS:
            sure = (presses or step["do"] == "menu") and _does(kind.sure, kind, label, e)
            weak = (presses or step["do"] == "menu") and not sure and _does(kind.weak, kind, label, e)
            if combo:
                sure = (kind.name == "save" and combo in ("cmd+s", "ctrl+s")
                        or kind.name == "send" and combo in _SEND_KEYS
                        or bool(risk) and bool(kind.sure.search(risk)))
            elif risk and yes:  # OK in a dialog that says what it agrees to
                sure = sure or bool(kind.sure.search(risk) or kind.news.search(risk))
            answers = kind.name in self.opened and dialog and bool(yes)
            hit = sure or weak or answers
            link = e is not None and e.role == "link"
            said = not hard and any(_status(kind, t, alone=hit) for t in texts) and (hit or not link)
            if said:
                self.count([kind.name])
            elif not hit:
                continue
            elif unsure:
                self.maybe.add(kind.name)
            elif wrong or not _differs(before, after):
                continue  # refused, for example because a field is empty
            elif self._goes_on(kind, fresh, second=answers or dialog and kind.name in self.opened):
                self.opened.add(kind.name)
            elif kind.name == "send" and nothing:
                continue  # an empty form was not sent, whatever the page says about it
            elif kind.name in ("send", "buy") and still_filled(before, after, label):
                self.maybe.add(kind.name)
            elif sure or answers or kind.name == "send" and _emptied(before, after):
                self.count([kind.name])
            else:
                self.opened.add(kind.name)

    def _goes_on(self, kind: Kind, new: list[Element], second: bool) -> bool:
        """Whether the new screen asks for more before anything happens."""
        buttons = _buttons(new)
        if any(_REFUSE.fullmatch(b.label) for b in buttons):
            return True
        if kind.name == "buy" and any(_NEXT.match(b.label) for b in buttons):
            return True
        if second and kind.name != "buy":
            return False  # the page behind the dialog has come back, and its buttons say nothing
        if any(_does(kind.sure, kind, b.label, b) for b in buttons):
            return True
        return kind.name in ("send", "buy") and any(
            o.editable and o.role not in ("searchbox", "dropdown", "popup")
            and not _re(r"search|find|password").search(o.label) for o in new)


def _buttons(elements) -> list[Element]:
    return [o for o in elements if o.role in ("button", "menuitem") and o.enabled]


def _does(pattern: re.Pattern, kind: Kind, label: str, e: Element | None) -> bool:
    m = pattern.search(label)
    if not m or _PLACES.search(label) or _VIEWS.search(label) or _FOLDER.fullmatch(label) and e and e.role != "button":
        return False
    return not _TOPICS.search(label) or kind.name in ("save", "delete") and m.start() == 0


def _status(kind: Kind, text: str, alone: bool = True) -> bool:
    """Whether a text reports that it happened. `alone` accepts a single word, as next to the button just pressed."""
    if len(text) > 140 or not kind.news.search(text) or _NOT_YET.search(text) or _ERROR.search(text):
        return False
    if kind.name != "buy" and _WHEN.search(text):
        return False
    words = len(text.split())
    return bool(_IS.search(text)) or 1 < words <= 6 or alone and words == 1 or text.lower().startswith("thank")


def _facts(o: Observation) -> list[tuple]:
    return [(e.role, e.label, e.value) for e in o.elements]


def _differs(before: Observation, after: Observation) -> bool:
    """Whether more than the focus or a position changed."""
    return (before.window, before.url, _facts(before)) != (after.window, after.url, _facts(after))


def focus_only(before: Observation, after: Observation) -> bool:
    return before.app == after.app and not _differs(before, after)


def _written(o: Observation) -> set[tuple[str, str]]:
    return {(e.label, e.value) for e in o.elements if e.editable and e.value.strip() and e.role in (
        "textfield", "textarea", "searchbox")}


def still_filled(before: Observation, after: Observation, label: str) -> bool:
    return bool(_written(before) & _written(after)) and any(b.label == label for b in _buttons(after.elements))


def _nothing_written(before: Observation, after: Observation, label: str) -> bool:
    """Whether the button was pressed under an empty text field, and both are still there."""
    def empty(o: Observation) -> set[str]:
        return {e.label for e in o.elements
                if e.editable and not e.value.strip() and e.role in ("textfield", "textarea")}

    return not _written(before) and bool(empty(before) & empty(after)) and any(
        b.label == label for b in _buttons(after.elements))


def _emptied(before: Observation, after: Observation) -> bool:
    return bool(_written(before)) and not _written(before) & _written(after)


def went_wrong(before: Observation, after: Observation) -> bool:
    had = {e.label for e in before.elements}
    return any(_ERROR.search(e.label) for e in after.elements if not e.interactive and e.label not in had)


def _new(before: Observation, after: Observation) -> list[Element]:
    had = {(e.role, e.label) for e in before.elements}
    return [e for e in after.elements if (e.role, e.label) not in had]


def bounced(before: Observation, after: Observation) -> bool:
    """Whether the screen says that a press was not accepted, and does not also say that something happened."""
    texts = [f"{e.label} {e.value}".strip() for e in _new(before, after) if not e.interactive]
    return went_wrong(before, after) and (
        any(_HARD.search(t) for t in texts) or not any(_status(k, t) for k in KINDS for t in texts))


def question(before: Observation, after: Observation) -> set[str]:
    """The buttons of a question that a press brought up: a way out beside something else to press."""
    buttons = [b for b in _new(before, after) if b.role in ("button", "menuitem")]
    out = [b for b in buttons if _REFUSE.fullmatch(b.label) and not _re(r"\W*close\W*").fullmatch(b.label)]
    on = [b for b in buttons if not _REFUSE.fullmatch(b.label) and (_AFFIRM.match(b.label) or not harmless(b.label))]
    return {b.label for b in out + on} if out and on else set()


_SENDS = _re(r"\b(send|submit|post|publish|tweet|hand in|e-?mail|message|text|reply|respond|forward|share)\b")
_SEND_ON = _re(r"\W*((yes|ok|confirm|and|now|anyway|it|this|that|them|the|my|your|to|send|submit|post|publish|"
               r"tweet|hand|in|message|e-?mail|reply|text|comment|form|request|response|draft|copy of)\b\W*)+")
_ANOTHER = _re(r"\b(an?|another|new|more)\b")


def sends(label: str) -> bool:
    """Whether a button sends something, as opposed to "Delete message"."""
    start = re.sub(r"^\W*((yes|ok|okay|confirm|and|now|go ahead)\b\W*)*", "", label, flags=re.I)
    return bool(_SENDS.match(start) or re.search(r"\bsend\b", label, re.I))


def finishes_send(label: str, pressed: str, request: str) -> bool:
    """Whether a button would finish the sending that `pressed` started. "Send" on a preview does. "Send a reminder"
    is a different message, unless the request speaks of a reminder."""
    if not _SENDS.search(label):
        return False
    if _SENDS.search(pressed):  # it may well be sent already, so only the plain step itself counts
        if _ANOTHER.search(label) or not _BY_NAME["send"].sure.search(label):
            return False
    said = set(re.findall(r"\w+", request.lower()))
    rest = " ".join(w for w in re.findall(r"[\w-]+", label) if w.lower() not in said and w.lower() not in ("a", "an"))
    return not rest or bool(_SEND_ON.fullmatch(rest))


def leads_on(before: Observation, after: Observation, kinds, pressed: str, request: str = "") -> bool:
    """Whether a press opened the way to the real step, as opposed to being that step. Only what was not there before
    counts: the other "Reserve" buttons in a list are not the next step."""
    if question(before, after):
        return True
    first = (re.findall(r"\w+", pressed) or [""])[0].lower()
    for o in _new(before, after):
        if o.editable and o.role not in ("searchbox", "dropdown", "popup") and not _re(
                r"search|find|filter").search(o.label):
            return True
        if o.role == "link" and _re(r"\b(check ?out|continue|next)\b").search(o.label):
            return True
        if "send" in kinds and sends(o.label) and not _WRITES.match(o.label) and not finishes_send(
                o.label, pressed, request):
            continue
        if o.role in ("button", "menuitem") and not _PLACES.search(o.label) and (  # also while it is still disabled
                _NEXT.match(o.label) or "send" in kinds and _WRITES.match(o.label) or serves(kinds, {"do": "click"}, o)
                or first and o.label.lower().startswith(first)):
            return True
    return False


def first(kinds, request: str) -> str | None:
    """The kind that the request speaks of first."""
    at = {k.name: m.start() for k in KINDS if k.name in kinds and (m := k.bare.search(request))}
    return min(at, key=at.get) if at else next(iter(sorted(kinds)), None)


def shown(kinds: set[str], obs: Observation) -> set[str]:
    """Which of these the current screen reports as done."""
    return {k for k in kinds if any(_status(_BY_NAME[k], f"{e.label} {e.value}".strip(), alone=False)
                                    for e in obs.elements if not e.interactive)}


# reading steps and reports ---------------------------------------------------------------


def serves(kinds, step: dict, e: Element | None) -> bool:
    """Whether a proposed step looks like one that is still owed."""
    label = (e.label if e is not None else "") or step.get("text", "")
    return step["do"] in (*_PRESSES, "menu") and any(
        _does(p, k, label, e) for k in KINDS if k.name in kinds for p in (k.sure, k.weak))


def comes_before(label: str, kinds, request: str) -> bool:
    """Whether the request names this control ahead of the last step of these kinds, as in "tick X, then save"."""
    at = request.lower().find(label.lower())
    return at >= 0 and any(at < m.start() for k in KINDS if k.name in kinds for m in k.bare.finditer(request))


def verb(name: str) -> str:
    return _BY_NAME[name].verb


def boasts(report: str, names: set[str]) -> str | None:
    """A step the report claims although it is one of `names`, which did not happen."""
    for k in KINDS:
        m = k.name in names and k.news.search(report)
        if m and not _NOT_YET.search(report[max(0, m.start() - 25):m.start()]):
            return k.verb
    return None


# Buttons that keep what was changed in a form. Submit is not one: a form may be filled in without sending it.
_KEEPS = _re(r"\W*(save|apply|update|keep|done|ok|set|confirm|remember)( (it|this|these|(my |the )?(changes?|settings|"
             r"preferences|details|profile|choices?)))?\W*")
_SAVES = _re(r"\W*save( (it|this|these|(my |the )?(changes?|settings|preferences|details|profile|choices?)))?\W*")
# The user wants to finish it, or to look first.
_HANDS_OFF = _re(r"\b(myself|i.ll|i will|let me|for me to|(stop|and leave) (there|it)|nothing else|"
                 r"don.?t (click|press|touch|do)|do not (click|press|touch|do)|leave (it|the|that|everything))\b")
_CHANGES = _re(r"(take|remove|delete|put|add|set|change|turn|switch|make|mark|rename|move|clear|cancel|update|edit|"
               r"unsave|save|star|unstar|book|order|buy|send|post|submit|enable|disable|replace|swap|renew|forget)\b")
_GONE = r"(?!opened|found|shown|displayed|loaded|checked|read|reached|located|navigated|looked|gone|listed|need)"
_CLAIMS = _re(r"(\b((has|have) (now |already )?been|.ve( now)?|i have( now)?|successfully|was|were|"
              r"(is|are) now)( successfully)?( now)? |^\W*(i )?)" + _GONE + r"\w+(ed|en|t|de|ade)\b")


def keeper(obs: Observation) -> str | None:
    """A button on screen that would keep a changed form."""
    labels = [b.label for b in _buttons(obs.elements) if _KEEPS.fullmatch(b.label)]
    return labels[0] if len(labels) == 1 else None  # one of several may belong to something else


def saves(label: str) -> bool:
    """Whether a button says itself that it saves. "Apply" may send an application, and "Done" may tick off a task."""
    return bool(_SAVES.fullmatch(label))


def hands_off(request: str) -> bool:
    return bool(_HANDS_OFF.search(request))


def keeps(label: str) -> bool:
    return bool(_KEEPS.fullmatch(label))


def only_moved(step: dict, e: Element | None, before: Observation, after: Observation) -> bool:
    """Whether a step just opened another page or part of one."""
    if step["do"] in ("scroll", "wait", "open_url", "open_app"):
        return True
    if step["do"] != "click" or e is None or e.role not in ("link", "tab") and not (
            e.role == "button" and harmless(e.label)):
        return False
    there = (before.url, before.window) != (after.url, after.window) or e.role == "tab"
    return there and not serves([k.name for k in KINDS if k.name != "save"], step, e)


def claims_a_change(request: str, report: str) -> bool:
    asked = any(_CHANGES.match(clause) for _, clause in _clauses(request))
    return asked and bool(_CLAIMS.search(report)) and not re.search(r"\b(already|not|no|n.t)\b", report, re.I)


def says_no(text: str, report: str) -> bool:
    """The request had a condition, and the report says that it was not met."""
    return bool(re.search(r"\bif\b", text, re.I) and re.search(r"\b(no|not|none|nothing)\b|n.t\b", report, re.I))
