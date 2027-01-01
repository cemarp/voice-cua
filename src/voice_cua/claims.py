"""Whether something the user asked for was really done: sent, saved, deleted or ordered.

Small models write a reply and then report it as sent. So the request says which of these steps are owed, the screen
after each press says whether one happened, and "done" is not accepted while one is missing. A press whose result is
unclear is neither counted nor repeated: the task then ends with "please check", which is the safer mistake.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import plans
from .actions import clipped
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
# An entry in a calendar. Kept apart, since "Create" and "Add" mean something only to those who asked for one.
PLAN = Kind("plan", "saved in the calendar", _re(r"(?!)"), _re(r"\b(book|reserve)\b"), plans.MAKES, plans.OPENS,
            plans.NEWS, _re(r"(?!)"))
_BY_NAME = {k.name: k for k in (*KINDS, PLAN)}

# reading the request -----------------------------------------------------------------

_REMIND = _re(r"\b(don['’]?t|do not|never) forget( to)?\b|\bremember to\b|\bmake sure (to|that you|you)\b")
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
_NOT_A_COMMAND = _re(r"\b(to|how|can|could|i|we|you|they|he|she|will|would|don['’]?t|not|never|did|and|then|didn.?t|"
                     r"without)\W+$")
_BAN = _re(r"\b(do not|don['’]?t|never|without|not to|stop before|instead of|no need to)( (actually|yet|press|"
           r"click|hit|"
           r"the|even))*\s+$")
_BAN_ENDS = _re(rf"\s*({_SAME}|anything|button)?(\s+to (him|her|them|anyone|anybody|[\w']+))?"
                r"(\s*\b(yet|now|for now|at all|please|until\b.*|unless\b.*|just))*"
                r"\s*(?=$|[.;,:!?]|\b(and|then|but|just)\b)")
# "I need a table for six" and "a table for two, please" ask for a booking without saying so. A table in a document, a
# coffee table and an old reservation do not. In doubt it is no booking: `says_booked` still guards the report.
_NUMBER = r"(\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|one)"
_DAY = (r"(tonight|today|tomorrow|(this|next) (week|weekend|evening|afternoon|morning|(mon|tues|wednes|thurs|fri|satur|"
        r"sun)day)|(mon|tues|wednes|thurs|fri|satur|sun)day|lunch|dinner|breakfast|brunch)")
_OUR = (r"(my|our) (\w+ )?(wife|husband|partner|family|friends?|team|kids|mum|mom|dad|parents|boss|girlfriend|"
        r"boyfriend|colleagues|clients?|guests|group|party|birthday|anniversary|date)"
        r"(.s (birthday|anniversary))?")
_PEOPLE = r"(people|persons?|guests?|adults?|diners?|of us)"
# What may follow the number, so that "for 12 months" and "for three products" are no parties.
_THEN = (rf"(?=\W*$|[.,;!?]| (at|on|in|by|near|inside|outside|with|and|but|or|if|for|please|around|about|under|"
         rf"somewhere|night|evening|{_DAY})\b)")
_HOW_MANY = rf"{_NUMBER}( {_PEOPLE}\b| ?(am|pm|o.?clock)\b|{_THEN})"
_KIND_OF = (r"((nice|good|quiet|cosy|private|small|big|large|bigger|larger|window|corner|outdoor|outside|indoor|inside|"
            r"terrace|high|dinner|lunch|restaurant|hotel|table|room|single|double|twin|family)\s+){0,2}")
_WORD = (r"( with a (\w+ )?view| (?!(for|of|with|showing|listing|comparing|that|which|where|cloth|lamp|runner|saw|"
         r"tennis|mat|leg|top|plan|chart)\b)[\w'’]+)")
_TABLE = (rf"{_KIND_OF}table\b(?={_WORD}{{0,5}} for (about |around |the |a (party|group|family) of )?"
          rf"({_HOW_MANY}|(us|me|{_OUR}|{_DAY}){_THEN})"
          rf"|{_WORD}{{0,3}} ({_DAY}(?!['’]s)|(inside|outside)(?! (the|this|that|a|my)\b)|on the terrace|by the window|"
          r"in the garden)\b)")
_ROOM = (rf"{_KIND_OF}room\b(?={_WORD}{{0,5}} for ({_NUMBER} (nights?|{_PEOPLE})|tonight|tomorrow|"
         r"the (night|weekend))\b)")
_BOOKING = (rf"{_KIND_OF}(reservation|booking)\b(?! (number|reference|code|form|page|system|confirmation|app|website|"
            r"site|link|button|sheet|template|report|details|id|fee|tool|calendar|policy|invoice|receipt|history|list|"
            r"summary|letter|agent|office|service|email)\b)")
_WE = r"(i|we)"
_VERY = r"( (really|just|also|still|do|now|urgently|like))*"
_WANTS = (rf"({_WE}(.ll| will| would|.d)?{_VERY} (need|want|require|like|love)( like)?|"
          rf"{_WE}( am| are|.m|.re) (gonna|going to) (need|want)|"
          rf"(can|could|may|might) {_WE}( please)? (get|have)|"
          r"(get|grab|find and book|arrange|organi[sz]e|secure|sort( out)?)( (me|us))?)")
_TO_BOOK = (rf"({_WE}(.ll| will| would|.d)?{_VERY} ((need|want|like|love) to|wanna)|"
            rf"{_WE}( am| are| was| were|.m|.re) (looking|hoping|trying|wanting) to|"
            rf"(can|could|may|might) {_WE}( please)?(?! (book|reserve) (?!(a|an|another) ({_TABLE}|{_ROOM}))))")
_HELLO = r"((hi|hello|hey|good (morning|afternoon|evening))( there)? )?"
_NEEDS = _re(rf"{_HELLO}({_WANTS} (a|an|another) ({_TABLE}|{_ROOM}|{_BOOKING})|"
             rf"({_TO_BOOK} )?(make|get|have|arrange|organi[sz]e|secure)( (me|us))? (a|an|another) {_BOOKING}|"
             rf"{_TO_BOOK} (get|have|arrange|organi[sz]e|secure) (a|an|another) ({_TABLE}|{_ROOM})|"
             rf"{_TO_BOOK} (book|reserve)\b)")
_ONLY_NAMED = _re(rf"{_HELLO}(a |another )?{_KIND_OF}(table|reservation|booking) for {_HOW_MANY}")
# Looking around first, keeping the last step for oneself, changing an old booking, or another sort of table.
_NO_BOOKING = _re(r"\b(what|which|whether|(is|are) there|how (much|many|long)|show me|find out|compare|comparing|"
                  r"see if|check (if|for|on|with)|tell me (?!when|once)|let me|myself|for me to|(just|only) "
                  r"(look|browse|brows)(ing)?|not yet|never ?mind|wait (for|until|till)|ask me|stop there|"
                  r"the rest|leave (it|the|that)|"
                  r"(i.?ll|i will|i can|i.?m going to) (then )?(press|click|finish|do|confirm|book|take|handle|submit|"
                  r"complete|pay|decide)|forget it|"
                  r"(don['’]?t|do not|never|without|before you|stop before) (\w+ ){0,2}(book|reserv|confirm|finish|"
                  r"complet|submit|press|click|commit|do)\w*|"
                  r"(change|update|modify|move|cancel|delete) (my|our|the|it|that)|"
                  r"cancell?(ed|ing)|moved|changed|updated|deleted|refund(ed)?|opened|"
                  r"(put|add|stick|note|write) (it|that|this) (on|in|to|down)\b(?!.*\bcalendar)|"
                  r"columns?|rows?|cells?|spreadsheet|document|template|names|headers?|"
                  r"(open|in|into) (word|excel|pages|numbers|notion|docs|google docs|sheets)|"
                  r"dollars|pounds|euros|wood(en)?|furniture)\b|"
                  r"[$€£]")
# "Can I book a table online" asks about the rules.
_MAY_I = _re(r"^\W*(can|could|may|might) (i|we)\b.*\b(without|(more|less|fewer) than|online|dogs?|pets?|allowed|"
             r"possible|in advance)\b")
_TELL_AFTER = _re(r"\btell me (what|which) (time|one|table|day) (you|it|we)\b")
_WRITING = _re(r"\b(add|note|write|type|search|look for|task|remind(er)?|call(ed)?|post|comment|repl(y|ied)|e-?mail|"
               r"message|tell|text|say(ing)?|titled?|named?|paste|translate|dictate|enter)\b")
_PLANS = _re(r"\b(calendar|events?|meetings?|appointments?|schedule|to-?do|list)\b")
_COUNT = {"two": 2, "three": 3, "four": 4, "five": 5, "both": 2}


def _clauses(text: str) -> list[tuple[int, str]]:
    out, at = [], 0
    for m in [*_SPLIT.finditer(text), None]:
        clause = text[at:m.start() if m else len(text)]
        skip = _POLITE.match(clause).end()
        out.append((at + skip, clause[skip:].strip()))
        at = m.end() if m else at
    return out


def owed(texts: list[str], needs: bool = True, entry: bool = True) -> dict[str, int]:
    """How many steps of each kind a request, with what was added to it, asks for and does not rule out. Without
    `needs`, only commands count: "we need a table by the window" is no order to book once more. Without `entry`,
    nothing is read as a calendar entry."""
    wanted: dict[str, int] = {}
    for text in texts:
        said, text = text, _REMIND.sub(" please ", text)
        for name, n in _asked(text).items():
            wanted[name] = max(n, wanted.get(name, 0))
        # "A table for six" may also be the name of the event or task that the first request was about.
        if needs and needs_booking(said) and (said is texts[0] or not (
                _WRITING.search(texts[0]) or _PLANS.search(texts[0]))):
            wanted.setdefault("buy", 1)
        for name in barred(text):
            wanted.pop(name, None)
    if needs and entry and wanted.get("buy") == 1 and wanted.keys() <= {"buy", "save"} and plans.is_entry(texts):
        return {"plan": 1}  # "and save it" is the same entry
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


def needs_booking(text: str) -> bool:
    """Whether a request asks for a booking in other words than "book", as in "I need a table for six"."""
    text = _TELL_AFTER.sub("", " ".join(text.split()))
    if _NO_BOOKING.search(text) or _MAY_I.search(text):
        return False
    for n, (start, clause) in enumerate(_clauses(text)):
        if _WRITING.search(text[:start]):
            return False  # it may be what to write
        if _NEEDS.match(clause) or n == 0 and _ONLY_NAMED.match(clause):
            return True
    return False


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


def by_user(text: str, plan: bool = False) -> set[str]:
    """Kinds the user reports having done themselves, as in "I sent it myself". `plan` if a calendar entry is owed."""
    did = {k.name for k in KINDS if (m := re.search(r"\bi(.?ve| have)?( already| just)? (\w+)", text, re.I))
           and k.news.fullmatch(m[3])}
    return did | {"plan"} if plan and (did & {"buy", "save"} or plans.BY_USER.search(text)) else did


# reading the screen ------------------------------------------------------------------

_PLACES = _re(r"\b(history|past|previous|track|view|again|another|undo|sent|saved|your orders|my orders|orders|for you|"
              r"unsend|help|about)\b")
_TOPICS = _re(r"\b(details|status|settings|options|policy|preferences)\b")
_VIEWS = _re(r"\b(search|filters?|selection|coupon|code|formatting|sort|query|recent)\b")
_FOLDER = _re(r"\W*(trash|bin|recycle bin|deleted items|drafts?|outbox)( \(?\d+\)?)?\W*")
_AFFIRM = _re(r"\W*(ok|okay|yes|continue|proceed|confirm|done|finish|got it|i.?m sure)\b")
_REFUSE = _re(r"\W*(cancel|no|not now|go back|never ?mind|close|(no|don['’]?t|keep)\b.*)\W*")
_NEXT = _re(r"\W*(next|continue|proceed)\b")
_NOT_YET = _re(r"\b(not|cannot|unsaved|unsent|will|to be|yet|never|before|once|when|if|sure|failed|error|nothing)\b|"
               r"(?:n['’]t|cannot)\b|\?")
_ERROR = _re(r"\b(required|(can.?t|cannot|must not) be (blank|empty)|invalid|not valid|fail(ed|s|ure)?|declined|"
             r"try again|(do not|don['’]?t) have permission|not allowed|error|must (be|have|contain|enter)|"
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
    asking: bool = False  # saving a calendar entry led to a question, such as one about a clash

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
            self.asking = self.asking and k != "plan"
            self.opened.discard(k)
            self.maybe.discard(k)

    def note(self, step: dict, e: Element | None, risk: str | None, before: Observation, after: Observation,
             unsure: bool = False, plan: bool = False) -> None:
        """Learn from one step that changed the screen, or that the app has not answered (`unsure`). `plan` if a
        calendar entry is owed."""
        self.seen |= {(o.role, o.label) for o in before.elements}
        label = ((e.label if e is not None else "") or step.get("text", "")).strip()
        combo = step.get("text", "").lower() if step["do"] == "key" else ""
        field_ = e is not None and e.editable
        presses = step["do"] in _PRESSES and not field_
        if plan and presses and "plan" in self.opened and plans.UNSENT.fullmatch(label) and not _fields(after):
            self.count(["plan"])
            return
        if presses and _REFUSE.fullmatch(label) or combo in ("escape", "esc"):
            self.opened.clear()
            self.asking = False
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
        for kind in (*KINDS, PLAN) if plan else KINDS:
            sure = (presses or step["do"] == "menu") and _does(kind.sure, kind, label, e)
            weak = (presses or step["do"] == "menu") and not sure and _does(kind.weak, kind, label, e)
            if combo:
                sure = (kind.name == "save" and combo in ("cmd+s", "ctrl+s")
                        or kind.name == "send" and combo in _SEND_KEYS
                        or bool(risk) and bool(kind.sure.search(risk)))
            elif risk and yes:  # OK in a dialog that says what it agrees to
                sure = sure or bool(kind.sure.search(risk) or kind.news.search(risk))
            answers = kind.name in self.opened and dialog and bool(yes)
            if kind is PLAN:  # "New event" opens a form also where it is the name of the button that makes it
                rest = [b.label for b in _buttons(after.elements)]
                sure = sure and not plans.unfinished(label, rest)
                weak = weak and not ("plan" in self.opened and sure)
                loses = any(plans.LOSES.search(o.label) for o in before.elements)
                answers = answers and not loses and (self.asking and not _fields(after) or
                                                     bool(combo) and not any(plans.MAKES.fullmatch(x) for x in rest))
                clash = any(plans.CLASH.search(t) for t in texts) or any(
                    plans.OTHER_TIMES.search(o.label) for o in fresh if o.interactive)
                stays = _form_stays(before, after, label)
                home = any(plans.HOME.fullmatch(x) for x in rest) and not _fields(after)
                more = (clash or any(plans.LOST.search(t) for t in texts)
                        or any(plans.SIGN_IN.match(o.label) for o in fresh if o.interactive)
                        # "Book" on somebody's page says little: it takes a word of success, or the calendar again
                        or plans.STARTS.match(label) and not home and not any(plans.THANKS.search(t) for t in texts)
                        or any(o.role == "menuitem" for o in (fresh if _fields(before) else new))
                        or not _fields(before) and "plan" not in self.opened  # a "Create" that opens a menu
                        # "Save anyway" beside a "Cancel" that the form had too
                        or any(plans.BACK.fullmatch(x) for x in rest) and any(
                            _AFFIRM.match(b.label) or re.search(r"\banyway\b", b.label, re.I) for b in _buttons(new))
                        # "Done" beside a choice of times is only the first half of it
                        or (plans.STARTS.match(label) or not home) and (
                            any(plans.PICKS.search(t) for t in texts)
                            or sum(bool(plans.CLOCK.fullmatch(b.label)) for b in _buttons(new)) > 1)
                        or any(plans.MORE.match(b.label) for b in _buttons(fresh)) and not any(
                            plans.TURNS.match(x) for x in rest))
            hit = sure or weak or answers
            link = e is not None and e.role == "link"
            said = not hard and any(_status(kind, t, alone=hit) for t in texts) and (hit or not link)
            said = said and not (kind is PLAN and clash)
            if kind is PLAN and hit and blank(before, whole=True):
                self.opened.add("plan")  # an entry with nothing in it is not the one asked for
            elif said:
                self.count([kind.name])
            elif not hit:
                continue
            elif unsure:
                self.maybe.add(kind.name)
            elif wrong or not _differs(before, after):
                continue  # refused, for example because a field is empty
            elif kind is PLAN and clash and not _asks(after):
                self.maybe.add("plan")  # "that time is no longer available", with nothing to answer
            elif kind is PLAN and more or self._goes_on(kind, fresh, answers or dialog and kind.name in self.opened):
                self.opened.add(kind.name)
                self.asking = self.asking or kind is PLAN and sure and bool(_fields(before))
            elif kind.name == "send" and nothing:
                continue  # an empty form was not sent, whatever the page says about it
            elif kind.name in ("send", "buy", "plan") and still_filled(before, after, label):
                self.maybe.add(kind.name)
            elif kind is PLAN and stays:
                self.opened.add("plan")  # a title is missing, or "Add" only added a guest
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
        if kind is PLAN and any(_does(p, _BY_NAME["buy"], b.label, b) for b in buttons
                                for p in (_BY_NAME["buy"].sure, _BY_NAME["buy"].weak)):
            return True  # a page for making appointments, which has another step
        return kind.name in ("send", "buy", "plan") and any(
            o.editable and o.role not in ("searchbox", "dropdown", "popup")
            and not _re(r"search|find|password").search(o.label) for o in new)


def _fields(obs: Observation) -> set[str]:
    """What there is to fill in, other than a search. An overview may have a dropdown."""
    return {o.label for o in obs.elements if o.editable and o.role not in ("searchbox", "dropdown", "popup")
            and not re.search(r"search|find", o.label, re.I)}


_TITLE = _re(r"\b(title|name|subject|summary)\b")


def blank(obs: Observation, whole: bool = False) -> str | None:
    """A field that has to be filled in before a calendar entry is saved: the title, or any if all are empty."""
    names = _fields(obs)
    fields = [o for o in obs.elements if o.editable and o.label in names]
    empty = [o.label for o in fields if not o.value.strip()]
    if fields and len(empty) == len(fields):
        return next(filter(_TITLE.search, empty), empty[0])
    return None if whole else next(filter(_TITLE.search, empty), None)


def saves_blank(step: dict, e: Element | None, obs: Observation) -> str | None:
    """The empty field, if a step would save the calendar entry without it."""
    if step["do"] not in _PRESSES or e is None or e.editable or not plans.MAKES.fullmatch(
            e.label) or plans.OPENS.fullmatch(e.label):
        return None
    return blank(obs)


def _asks(obs: Observation) -> bool:
    return bool(_fields(obs)) or any(plans.BACK.fullmatch(b.label) for b in _buttons(obs.elements))


def _form_stays(before: Observation, after: Observation, pressed: str) -> bool:
    """Whether the form is still open. A form that is always there, with one button, is emptied by adding something."""
    if not (had := _fields(before)) or not had <= _fields(after):
        return False
    others = [b.label for b in _buttons(after.elements) if b.label != pressed and plans.MAKES.fullmatch(b.label)]
    return bool(others) or not _emptied(before, after)


def goes_on(obs: Observation) -> bool:
    """Whether a button on screen would book, or lead there."""
    return any(_NEXT.match(b.label) or serves({"buy"}, {"do": "click"}, b) for b in _buttons(obs.elements))


def _buttons(elements) -> list[Element]:
    return [o for o in elements if o.role in ("button", "menuitem") and o.enabled]


def _does(pattern: re.Pattern, kind: Kind, label: str, e: Element | None) -> bool:
    m = pattern.search(label)
    if not m or _PLACES.search(label) or _VIEWS.search(label) or _FOLDER.fullmatch(label) and e and e.role != "button":
        return False
    return not _TOPICS.search(label) or kind.name in ("save", "delete") and m.start() == 0


_NO_NEWS = _re(r"\brights reserved\b|\bbooked \d[\d,]* times\b|\breserved (parking|seating)\b")


def _status(kind: Kind, text: str, alone: bool = True) -> bool:
    """Whether a text reports that it happened. `alone` accepts a single word, as next to the button just pressed."""
    text = _NO_NEWS.sub(" ", text)
    if len(text) > 140 or not kind.news.search(text) or _NOT_YET.search(text) or _ERROR.search(text):
        return False
    if kind.name == "plan" and plans.CLASH.search(text) or kind.name != "buy" and _WHEN.search(text):
        return False
    words = len(text.split())
    return bool(_IS.search(text)) or 1 < words <= 6 or alone and words == 1 or text.lower().startswith("thank")


def _facts(o: Observation) -> list[tuple]:
    return [(e.role, e.label, e.value, e.chosen) for e in o.elements]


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
    at = {k.name: m.start() for k in (*KINDS, PLAN) if k.name in kinds and (m := k.bare.search(request))}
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
        _does(p, k, label, e) for k in (*KINDS, PLAN) if k.name in kinds for p in (k.sure, k.weak))


def comes_before(label: str, kinds, request: str) -> bool:
    """Whether the request names this control ahead of the last step of these kinds, as in "tick X, then save"."""
    at = request.lower().find(label.lower())
    return at >= 0 and any(at < m.start() for k in (*KINDS, PLAN) if k.name in kinds for m in k.bare.finditer(request))


def verb(name: str) -> str:
    return _BY_NAME[name].verb


def boasts(report: str, names: set[str]) -> str | None:
    """A step the report claims although it is one of `names`, which did not happen."""
    for k in KINDS:
        m = k.name in names and k.news.search(report)
        if m and not _NOT_YET.search(report[max(0, m.start() - 25):m.start()]):
            return k.verb
    return None


_BOOKED = _re(r"\b(booked|reserved)\b(?! (out|up|by|for (a|the|an)|parking|seating)\b)|"
              r"\b(booking|reservation|table)\b[^.!?]{0,40}?\b(confirmed|secured)\b|"
              r"\b(booking|reservation)\b[^.!?]{0,40}?\b(made|complete|completed|placed|successful|created|done)\b|"
              r"\b(made|placed|completed|confirmed|secured|finished|got) (you )?(a|an|the|your) ([\w-]+ ){0,2}"
              r"(booking|reservation)\b|\bsecured (you )?(a|the|your) ([\w-]+ ){0,2}table\b")
_NOT_BOOKED = _re(r"\b(not|no|nothing|none|never|cannot|unable|will|to be|yet|before|until|once|when|if|can|could|"
                  r"would|fully|already|ready|failed)\b|(?:n['’]t|cannot)\b")
# Requests to get a table, in whatever words. Only for these is "booked" in a report checked: a meeting is "booked" by
# saving it, and "Room A is reserved" may be the answer to a question.
_GETS_TABLE = _re(r"\b(find|get|grab|sort|sort out|need|want|like|love|have|take|arrange|secure|organi[sz]e|make|"
                  rf"line up|try for|see about|pick|choose|there)( (me|us|out))? (a|an|another|some) {_KIND_OF}"
                  rf"(tables?|reservation|booking)\b|{_ONLY_NAMED.pattern}|"
                  rf"\b(are there )?(any|some) {_KIND_OF}tables\b.*\b(grab|get|take|book)\b")
_LOOKUP = _re(r"^\W*((is|are) there|(check|see|find out|tell me|do|did|does|when|what|which|where|how)\b.*"
              r"\b(i|we)( already| still)? (have|had|got))\b(?!.*\b(grab|get|take|book|have it)\b)|"
              r"\b(meeting|conference|pivot|coffee|columns?|"
              r"rows?|spreadsheet)\b")


_NONE_LEFT = _re(r"\b(no|not any|n.t any|n.t a|without) ([\w-]+ ){0,3}(tables?|rooms?|places?|seats?|slots?|times?)\b|"
                 r"\b(fully booked|booked (out|up)|sold out|(not|n.t|un) ?available|(is|are|completely|all) full|"
                 r"no availability|nothing( \w+)? (available|free|left))\b")
_WENT_ON = _re(r"\b(select(ed)?|chose|chosen|picked|filled|set|submitted|completed|entered|instead)\b")


def none_left(texts: list[str], report: str) -> bool:
    """Whether the report answers "can we get a table" with a no. A command to book still has to be carried out."""
    return "buy" not in owed(texts, needs=False) and bool(_NONE_LEFT.search(report)) and not (
        _WENT_ON.search(report) or says_booked(" ".join(texts), report))


_NOTHING_FREE = _re(r"\b(no|not any|n.t any) ([\w-]+ ){0,3}(courts?|lanes?|spots?|spaces?|appointments?|openings?|"
                    r"availability)\b.{0,12}\b(left|free|available|open)\b")


def not_possible(report: str) -> bool:
    """Whether the report says that it could not be done because nothing is free."""
    return any(p.search(report) for p in (_NONE_LEFT, _NOTHING_FREE, plans.CLASH)) and not _WENT_ON.search(report)


def says_booked(request: str, report: str) -> bool:
    """Whether a report claims that a table was booked, after a request to get one."""
    if "plan" in owed([request]):
        return False  # that is checked by what was saved
    if not (m := _GETS_TABLE.search(request)) or _WRITING.search(request[:m.start()]) or _LOOKUP.search(request):
        return False
    return any((m := _BOOKED.search(s)) and not _NOT_BOOKED.search(s[:m.end()])
               for s in re.split(r"[.!?,;]\s+|\b(?:and|but|so)\b", report))


# Buttons that keep what was changed in a form. Submit is not one: a form may be filled in without sending it.
_KEEPS = _re(r"\W*(save|apply|update|keep|done|ok|set|confirm|remember)( (it|this|these|(my |the )?(changes?|settings|"
             r"preferences|details|profile|choices?)))?\W*")
_SAVES = _re(r"\W*save( (it|this|these|(my |the )?(changes?|settings|preferences|details|profile|choices?)))?\W*")
# The user wants to finish it, or to look first.
_HANDS_OFF = _re(r"\b(myself|(i.ll|i will)(?! (also )?(need|want|be|bring|arrive|come|collect|"
                 r"pick (it|them) up|pay (in |by |on |at |with )?"
                 r"(cash|card|arrival|the door))\b)|"
                 r"let me(?! (know|have))|"
                 r"for me to|(stop|and leave) (there|it)|nothing else|"
                 r"don['’]?t (click|press|touch|do)|do not (click|press|touch|do)|leave (it|the|that|everything))\b")
_CHANGES = _re(r"(take|remove|delete|put|add|set|change|turn|switch|make|mark|rename|move|clear|cancel|update|edit|"
               r"unsave|save|star|unstar|book|order|buy|send|post|submit|enable|disable|replace|swap|renew|forget)\b")
_GONE = r"(?!opened|found|shown|displayed|loaded|checked|read|reached|located|navigated|looked|gone|listed|need)"
_CLAIMS = _re(r"(\b((has|have) (now |already )?been|.ve( now)?|i have( now)?|successfully|was|were|"
              r"(is|are) now)( successfully)?( now)? |^\W*(i )?)" + _GONE + r"\w+(ed|en|t|de|ade)\b")


def keeper(obs: Observation) -> str | None:
    """A button on screen that would keep a changed form."""
    labels = [b.label for b in _buttons(obs.elements) if _KEEPS.fullmatch(b.label)]
    return labels[0] if len(labels) == 1 else None  # one of several may belong to something else


# Buttons that keep an entry, whatever they call it: "Save entry", "Add shift", "Book visit", "Set reminder". The user
# is asked before one is pressed, but a needless question is a nuisance too, so every word has to be known or asked for.
_KEEPS_ENTRY = _re(r"\W*(?:(?P<lone>save|book|reserve|schedule|create|add|log|record)|"
                   r"(?:save|add|book|reserve|schedule|log|record|create|set)(?: (?:the|this|an?|my|your|it))?"
                   r"(?P<what>(?: [a-z'’-]+){1,3}))\W*")
_ENTRY = _re(r"(entry|session|shift|job|visit|lesson|event|appointment|booking|reservation|meeting|task)")
# Words of a request that name the place, not the entry: "Add list" does not add something to the list.
_PLACE = _re(r"(lists?|calendars?|diary|diaries|plans?|planner|log|books?|schedule|rota|sheets?|pages?|"
             r"categor\w+|teams?|"
             r"groups?|profiles?|accounts?|sections?|fields?|titles?|names?|notes?|descriptions?|comments?|messages?|"
             r"dates?|times?|days?|slides?|ingredients?|more|another|new|later|for|as|and|with|by|from|on|in|at|of)")
_WANTS_KEPT = _re(r"\b(create|register|(make|start|open) (me )?(a|an|another) new|"
                  r"(write|jot)( down)? (a|an|another) note|note (that|down))\b|"
                  r"\b(add|put|log|book|schedule|reserve|record|remind|set (me )?(a|an) (reminder|alarm)|sign)\b|"
                  r"\b(give|get) [\w']+ ((a|an|another)\b|[a-z]+ \d)|"
                  r"\b(in|on|into) (my|our|the) ([\w-]+ ){0,2}(diary|calendar|list|plan|planner|schedule|rota)\b")
_MAY_ONLY_FILL = _re(r"\b(fill\w*|typ(e|ed|ing)|drafts?|prepar\w+|prefill|paste|enter|compose|fields?|box|boxes|forms?|"
                     r"titles?|cells?|columns?|rows?|just|only|yet|wait(ing)?|hold|pause|stop|first|myself|"
                     r"already|show|"
                     r"shown|see|find|filter|search|without|never|cancel|nothing|sav(e|ed|ing)|submit\w*|publish|post|"
                     r"send|instead|mov(e|ed|ing)|rename|chang\w+|correct\w*|edit\w*|total|sum|plus|numbers?|subject|"
                     r"lines?|caption|tweet|article|text|paragraph|cart|basket|wishlist)\b|\b(not|don['’]?t)\b")
_KEPT = _re(r"\b(added|saved|booked|reserved|scheduled|created|recorded|logged|registered|arranged)\b|"
            r"\b(reminder|alarm|appointment|meeting|event|entry|visit|booking|reservation|shift|session|"
            r"lesson)\b[^.!?]{0,80}"
            r"\b(set|made|confirmed|in place)\b|\b(put|written|wrote|is|it.s|are)\b[^.!?]{0,80}\b(in|on|"
            r"into) (your|the) "
            r"([\w-]+ ){0,2}(calendar|diary|list|plan|schedule|planner|rota)\b|"
            r"\bset [\w'’]+ (shift|session|lesson|appointment|visit)\b")
_NOT_KEPT = _re(r"\b(not|no|nothing|never|cannot|unable|ready|un\w+ed|remains?|still|already|fail\w*|will|once|until|"
                r"after you|before you|press|click|automatic\w*|fields?|box|forms?|can|could|would)\b|"
                r"(?:n['’]t|cannot)\b")
_KEPT_NEWS = _re(r"\b(auto-?sav\w+|kept automatically|up to date|last edit\w*|in the cloud|rings in|saved?|"
                 r"saving|synced|stored|added|created|booked|reserved|scheduled|recorded|updated|"
                 r"confirmed)\b")
_ON = _re(r"\W*(next|continue|proceed|preview|publish|done|ok|okay|finish|complete|submit|send|post|apply|"
          r"update|confirm|"
          r"place order|pay|check ?out|insert|register|enter|finished|yes)\b|\W*(add|create|log|go|make)( it)?\W*$")


# The same for something that exists and was changed.
_WANTS_CHANGE = _re(r"\b(chang\w*|make|set|updat\w*|mov(e|ed)|correct\w*|rename|edit|fix|replace|swap|switch|raise|"
                    r"lower|increase|reduce|cut|bump|push|bring|turn|mark|adjust|assign|extend|want|need|"
                    r"should|needs? to|instead|wrong|"
                    r"is (now|actually|really)|put [^.!?]{1,60}\b(up|down|right|back|at|to|as))\b")
_FILL_ONLY = _re(r"\b(fill\w*|typ(e|ed|ing)|drafts?|prepar\w+|prefill|paste|enter|compose|fields?|forms?|cells?|yet|"
                 r"wait(ing)?|hold|pause|stop|myself|show|shown|find|filter|search|sort|without|never|cancel|nothing|"
                 r"preview|calculat\w+|convert|cart|basket|wishlist|(it|that|look|check) first)\b|"
                 r"\b(not|don['’]?t|won['’]?t)\b")
_CHANGED = _re(r"\b(updated|changed|set|moved|corrected|renamed|edited|fixed|replaced|swapped|switched|raised|lowered|"
               r"increased|reduced|cut|bumped|marked|made|adjusted|modified|assigned|extended|written|noted|"
               r"saved|put|(is|are) now|now)\b")
_KEEPS_CHANGE = _re(r"\W*(?:save|update|change|keep|apply|correct|store|set)(?P<what>(?: [a-z'’-]+){0,3})\W*")
_PLAIN = _re(r"(it|this|these|my|the|new|changes?|settings|preferences|details|profile|choices?|edits?)")
# A status of the whole page, and a remark that may be about another part of it.
_KEPT_BY_ITSELF = _re(r"\bauto-?sav\w+|\b(all|your) changes (are |were |have been )?(saved|kept)\b(?! (after|"
                      r"when|once))|"
                      r"^\W*(synced|saved|up to date)\W*$")
_REMARK = _re(r"\bas you (type|go|change)\b|\b(last|draft|all|edits?|changes?)\b[^.]*\bsaved\b|^\W*saved (to|"
              r"in|just|\d)|"
              r"\b(sav\w+|kept?|keeps|appl(y|ies|ied)|takes? effect)\b[^.]*\b(straight away|immediately|automatically|"
              r"instantly)\b|\b(straight away|immediately|automatically|instantly) (saved|kept|applied)\b")
_ABOUT_ALL = _re(r"\W*((all|your|any) )*(changes|edits|everything)\b(?! (to|in|of|on)\b)")
_DENIES = _re(r"\b(not|never|no|nothing|(after|before|until|once) (you )?sav\w+)\b|(?:n['’]t|cannot)\b")
_GUESSES = _re(r"\W*(preview|example|e\.g|suggest\w*|did you mean)\b")
# Buttons that may keep something. Most others on a page, such as "Export data", have nothing to do with it.
_MAY_KEEP = _re(r"\W*(save|submit|update|apply|rename|register|record|"
                r"log(?! ?(in|out|off))|"
                r"set|keep|store|confirm|done|ok|okay|insert|write(?! an? (comment|reply))|publish changes|"
                r"note|enter|put)\b|"
                r"\W*[✓✔]\W*$")
_KEEPS_NOTHING = _re(r"\W*(save (as|a copy|for later)|apply (to all|(a |the )?(coupon|code|filters?|now|for))|"
                     r"set (as|up|theme)|store (locator|hours|finder)|put on hold|(submit|write|send) (a |"
                     r"your )?(feedback|review)|"
                     r"confirm e-?mail|update (available|app|software|now|payment|billing|password)|"
                     r"insert (row|column|image|picture|table|link|chart|photo)|record (an? )?(audio|video|"
                     r"voice|message))\b")
_THING = _re(r"(item|product|person|expense|reading|record|entry)")
_MAY_MAKE = _re(r"\W*(add|create|make|book|reserve|schedule|continue|next|finish)\b(?P<what>.*)")
_MAKES_ONE = _re(r"\W*(add|create|log|record|book|reserve|schedule|new)\b")
_ASIDE = _re(r"\W*(close|cancel|back|never ?mind|help|delete|remove|edit|clear|reset|discard|undo|print|share|"
             r"copy|open|"
             r"view|choose|select|browse|upload|attach|dismiss|skip)\b")
# Words that sound as if something is only to be typed in, and do not mean it.
_HARMLESS = _re(r"\bdo(n.?t| not) forget to\b|\b(and |but )?not (\d[\w.,:]*|(a|an|the) \w+)|\bwithout chang\w+[^,.]*|"
                r"\b(find|show( me)?|search( for)?)\b[^.!?]*?\b(and|then) (then )?(?=(change|set|update|make|"
                r"add|put|move)\b)|"
                r"\b(is|are) still\b(?! (not|open|un))|\byou can (now )?see\b[^.!?]*")

def _plainly(text: str) -> str:
    return _HARMLESS.sub(" ", text)


def _tells(text: str) -> bool:
    """Whether a text on screen says that something was kept."""
    return any(_KEPT_NEWS.search(s) and not _DENIES.search(s) for s in re.split(r"[.!?;:\n](?=\s|$)", text))


def _targets(word: str, request: str) -> bool:
    """Whether the request only names this as what to change: "add a note to my appointment" makes none."""
    word = re.escape(word)
    aim = (rf"\b(to|on|onto|in|into|for|from|with|of) ((the|my|our|this|that|his|her|their)|[\w-]+['’]s) "
           rf"([\w-]+ ){{0,3}}{word}\b|\b(to|on|for|from|with) {word} \d+\b|"
           rf"\b{word} (link|note|name|type|categor\w+|label|details?|time)\b")
    return bool(re.search(aim, request, re.I)) and not re.search(
        rf"\b(add|book|schedule|reserve|log|record|create|get|give [\w']+) (me |us )?(a|an|another) ([\w-]+ )?"
        rf"{word}\b(?! (link|note|name|type|categor\w+|label|details?|time)\b)", request, re.I)


def keeps_entry(label: str, request: str, edits: bool = False) -> bool:
    """Whether a button seems to keep the entry that the request is about. If something that exists was only edited,
    "Add" would make a second one."""
    if not (m := _KEEPS_ENTRY.fullmatch(label)) or edits and _MAKES_ONE.match(label):
        return False
    if any(_targets(w, request) for w in (
            "appointment", "visit", "booking", "reservation", "meeting", "event", "order")):
        return False
    if m["lone"]:
        if m["lone"].lower() == "record" and not re.search(r"\brecord\b", request, re.I):
            return False  # it may start a recording
        books = m["lone"].lower() in ("book", "reserve", "schedule")
        return bool(re.search(r"\b(book|reserve|schedule)\b" if books else
                              r"\b(book|reserve|schedule|add|put|log|record|create|register|make|start|"
                              r"open)\b", request, re.I))
    words, said = re.findall(r"[\w'’-]+", m["what"].lower()), re.findall(r"[\w'’-]+", request.lower())
    if words[0] == "to":  # "Add to diary"
        return len(words) > 1 and words[-1] in said and not label.lower().startswith(("create", "set"))
    others = {s for s in said if _ENTRY.fullmatch(s) and s != "entry"}
    if others and not others & set(words) and any(_ENTRY.fullmatch(w) and w != "entry" for w in words):
        return False  # "Add task" makes no event
    return all(not _PLACE.fullmatch(w) and not _targets(w, request) and (_ENTRY.fullmatch(w) or any(
        w == s or len(s) > 4 and (w.startswith(s) or s.startswith(w) and len(w) > 3) for s in said)) for w in words)


def keeps_change(label: str, request: str) -> bool:
    """Whether a button seems to keep a change to something that exists. "Add" and "Create" would make a second one."""
    if _KEEPS.fullmatch(label):
        return True
    said = re.findall(r"[\w'’-]+", request.lower())
    m = _KEEPS_CHANGE.fullmatch(label)
    if not m or re.search(r"\bnew( (\w+))?\W*$", label, re.I) and (
            label.lower().rstrip().endswith("new") or _ENTRY.fullmatch(re.findall(r"\w+", label)[-1])):
        return False  # "Save new" and "Save new visit" would make a second one
    return all(
        _PLAIN.fullmatch(w) or _ENTRY.fullmatch(w) or not _PLACE.fullmatch(w) and w in said
        for w in re.findall(r"[\w'’-]+", m["what"].lower()))


def _still_there(obs: Observation, filled: dict[str, str]) -> list[int]:
    return [n for n, e in enumerate(obs.elements) if e.editable and filled.get(e.label) and e.value == filled[e.label]]


def _maybe_kept(obs: Observation, filled: dict[str, str], known: set[str], change: bool = False) -> bool:
    """Whether what was filled in may be kept already. What was on screen before that says nothing about it."""
    values = [v.partition(" (options: ")[0].strip() for v in filled.values()]  # a list shows its choices as well
    names = [v for v in values if re.search(r"[a-z]{3}", v, re.I) or change and re.search(r"\d", v)]
    names = [re.compile(rf"(?<![\w.,:]){re.escape(v)}(?![\w:])", re.I) for v in names]
    saves_all = any(e.role == "button" and re.match(r"\W*save\b", e.label, re.I) for e in obs.elements)
    for e in obs.elements:
        if e.editable:
            if not saves_all and e.label in filled and _WHEN.fullmatch(e.label.strip()):
                return True  # a planner with a field for each day
            continue
        text = f"{e.label} {e.value}"
        if e.role != "button" and _KEPT_BY_ITSELF.search(text) and not _DENIES.search(text):
            return True
        if e.label not in known and (e.role != "button" and _tells(text) or not _GUESSES.match(e.label)
                                     and any(v.search(e.label) for v in names)):
            return True
    return False


def keeping(obs: Observation, filled: dict[str, str], request: str, known: set[str] = frozenset(),
            change: bool = False, edits: bool = False) -> Element | None:
    """The one button that seems to keep what was filled in, if that is still in the form in front of it."""
    at = _still_there(obs, filled)
    if not at or _maybe_kept(obs, filled, known, change):
        return None
    fields = [e.label for e in obs.elements if e.editable]
    if any(fields.count(k) > 1 for k in filled):
        return None  # a list with the same field in every line, and it would have to be the button of the right one
    after = obs.elements[at[-1] + 1:]
    # A field that follows a button is likely to be in another form.
    first = next((n for n, e in enumerate(after) if e.role == "button"), len(after))
    end = next((n for n, e in enumerate(after) if n > first and e.editable), len(after))
    near, after = ([e for e in part if e.role == "button"] for part in (after[:end], after))
    fits = [e for e in near if (keeps_change(e.label, request) if change else keeps_entry(e.label, request, edits))]
    if fits:
        after = near
    elif not change:
        lone = all(_ASIDE.match(e.label) for e in near)  # else "Create" may belong to the other form
        fits = [e for e in obs.elements if e.role == "button" and keeps_entry(e.label, request, edits)
                and (lone or not _KEEPS_ENTRY.fullmatch(e.label)["lone"])]
    if len(fits) != 1 or fits[0] not in after or not fits[0].enabled:
        return None
    return None if any(e is not fits[0] and (_ON.match(e.label) or _KEEPS.fullmatch(e.label) or saves(e.label)
                                             or e.label.lower().startswith("save")) for e in after) else fits[0]


def _remarked(obs: Observation, at: list[int], filled: dict[str, str]) -> bool:
    """Whether the page remarks beside the field, with no button between them, that it is kept by itself."""
    for n, e in enumerate(obs.elements):
        text = f"{e.label} {e.value}"
        if e.interactive or not _REMARK.search(text) or _DENIES.search(text):
            continue
        about = re.search(r"[\"“]([^\"”]+)[\"”]", text)
        if about and not any(about[1].lower() in k.lower() for k in filled):
            continue
        between = [obs.elements[min(n, k):max(n, k)] for k in at]
        if _ABOUT_ALL.match(text) or not all(any(o.role == "button" for o in part) for part in between):
            return True
    return False


def left_open(obs: Observation, filled: dict[str, str], request: str, known: set[str], used: set[str],
              had: set[str]) -> str | None:
    """The field that was filled in last, if it is still there with an unused button that may keep it. That is not
    enough to press it, only to say that it may not be saved."""
    at = _still_there(obs, filled)
    if not at or _maybe_kept(obs, filled, known, True) or _remarked(obs, at, filled):
        return None
    said, adds = re.findall(r"[\w'’-]+", request.lower()), bool(_WANTS_KEPT.search(request))

    def may_keep(e: Element) -> bool:
        if not e.enabled or e.label in used:
            return False
        if e.role != "button":
            return e.role == "link" and bool(_KEEPS.fullmatch(e.label))
        if _KEEPS_NOTHING.match(e.label) and not all(w in said for w in re.findall(r"[\w'’-]+", e.label.lower())[1:]):
            return False
        if re.match(r"\W*(record|log)\b", e.label, re.I) and not adds:
            return False
        if _MAY_KEEP.match(e.label) or re.fullmatch(rf"\W*(assign|replace|change)( ({fields}))?\W*", e.label, re.I):
            return True
        if any(_targets(w, request) for w in re.findall(r"\w+", e.label.lower()) if _ENTRY.fullmatch(w)):
            return False
        if re.match(r"\W*next\b", e.label, re.I) and any(re.match(r"\W*prev", o.label, re.I) for o in obs.elements):
            return False  # it turns the page
        m = _MAY_MAKE.fullmatch(e.label)
        what = re.findall(r"[\w'’-]+", m["what"].lower()) if m else []
        what = [w for w in what if w not in ("it", "the", "a", "an", "new")]
        return bool(m) and (adds or not had & set(filled) and not what) and all(
            _ENTRY.fullmatch(w) or w in said or adds and e is first and not had & set(filled) and _THING.fullmatch(w)
            for w in what)

    first = next((e for e in obs.elements[at[-1] + 1:] if e.role == "button"), None)
    fields = "|".join(re.escape(k) for k in filled)
    left = any(may_keep(e) for e in obs.elements[at[-1] + 1:])
    return next(reversed([k for k in filled if k in {obs.elements[n].label for n in at}])) if left else None


_ONE_FIELD = _re(r"^\W*(please |just |can you |could you )*(type|enter|put|write|fill in|fill)\b.{1,80}"
                 r"\b(field|box|boxes|fields)\b|\bnothing (more|else)\b|\bjust (type|enter|fill in|put)\b")


def only_fills(request: str) -> bool:
    """Whether only fields are to be filled in: "type Ana in the name field"."""
    return bool(_ONE_FIELD.search(request) or _FILL_ONLY.search(_plainly(request)))


_LEAVES_OPEN = _re(r"\b(fill\w*|typ(e(?! \d)|ed|ing)|drafts?|prepar\w+|prefill|paste|compose|yet|myself|find|"
                   r"filter|search|"
                   r"sort(?! (it|this|that|them|something|everything|me) out)|preview|calculat\w+|"
                   r"convert|work out|look up|"
                   r"check(?! (me |us |\w+ )?(in|out)\b)|"
                   r"(but|and) (don['’]?t|do not)|"
                   r"without (\w+ing)|(form|application|report|request)\b.{0,40} (ready|started)|so i can|"
                   r"(complete|in|into) the (form|fields|boxes))\b")
_SHOW = _re(r"(^|[.,;!?]|\b(and|then|please|just|you|to)) *show\b")  # not "on the breakfast show"
_OBJECTS = _re(r"\b(please (enter|type|choose|select|pick|give|use|fill|tick|tell|add|write|complete|correct|provide)|"
               r"digits only|only digits|\w+ digits\b|must|use the form|for example|required|can only|"
               r"^\W*(pick|choose|select|enter|type|tell us|give|say)|missing|format)\b")
_WAITS = _re(r"\b(wait|hold on|moment|processing|checking|reference|we.ll|we will|be in touch|request(ed)? (number|no)|"
             r"requested|booked|reserved|see you|expect you)\b")

_TOOK_IT = _re(r"\b(order|booking|ticket|case|request|confirmation) (number|no\.?|id)?\W*\w*\d|"
              r"\b(is|are|has been|have been) (now )?(registered|arranged|enrolled|open|on (its|the) way)\b|"
              r"^\W*your (visit|appointment|table|order|delivery|class|place) is (on|at|for)\b")


# "Open the contact form and put my name as Lee Park" names the form and what goes in it, and nothing that sends it.
_OPENS_FORM = _re(r"^\W*(please |can you |could you )?(open|go to|bring up|pull up|get) (up )?(the|a|an|my|that|this) "
                  r"([\w'’-]+ ){0,3}form\b(?!.*\b(send|submit|book|order|ask|request|report|register|enrol\w*|sign|"
                  r"apply|save|add|file|post|confirm|finish|complete|place|reserve|buy|pay)\b)")


def leaves_open(texts: list[str]) -> bool:
    """Whether the user may want a form filled in and no more, or only something worked out with it."""
    return any(p.search(t) for t in texts for p in (_LEAVES_OPEN, _SHOW, _ONE_FIELD, _OPENS_FORM))


_BESIDE = _re(r"\W*(test|send (a |me a )?test|preview|manage|continue shopping|next (song|track)|"
              r"change (my |your |the )?(password|photo|picture|avatar|e-?mail|plan|theme)|"
              r"more|fewer|less|increase|decrease|plus|minus|one (more|less|fewer)\W*$|up|down|"
              r"search|find|filter|no|new|"
              r"save (this |my |the )?search|(e-?mail|notify|alert) me|"
              r"(proceed to )?check ?out|(sign|log) ?(in|out|off))\b|\W*$")
_ENDS = _re(r"\W*(next|continue|proceed|carry on|go on|go to|on to|check my|check the|review|read|choose|pick|"
            r"send|submit|book|order|ask|request|report|register|enrol|sign up|enter|apply|finish|confirm|complete|"
            r"done|save|add|create|place|reserve|update|record|that.s|one (more|last) (thing|step|question))\b")


def unsent(obs: Observation, filled: dict[str, str], known: set[str]) -> Element | None:
    """The button that a form still waits for, if it is on screen as it was filled in and nothing seems to keep it.
    A button that neither submits a form nor sounds like the end of one, such as "Chat with us", is not it."""
    at = _still_there(obs, filled)
    if len(at) < len(filled) or _maybe_kept(obs, filled, known, True) or _remarked(obs, at, filled):
        return None
    form = {obs.elements[n].form for n in at}
    if len(form) != 1 or 0 in form:
        return None
    rest = obs.elements[at[-1] + 1:]
    rest = rest[:next((n for n, e in enumerate(rest) if e.role == "heading"), len(rest))]  # another part of the page
    ends = [e for e in rest if e.role == "button" and e.form in form and e.chosen is None
            and e.value not in ("expanded", "collapsed") and not _ASIDE.match(e.label)
            and not _KEEPS_NOTHING.match(e.label)
            and not _BESIDE.match(e.label)]
    sends = [e for e in ends if e.submits]
    end = ends[0] if len(ends) == 1 else sends[0] if len(sends) == 1 else None
    return end if end is not None and (end.submits or _ENDS.match(end.label)) else None


_RETREATS = _re(r"\W*(go back|back|previous|prev|return to|close|cancel|never ?mind|help|delete|remove|clear|"
                r"reset|discard|undo|print|share|copy|upload|attach|dismiss|skip|chat|"
                r"(load|learn|show|see|read) more|view|show|compare|edit|turn|listen|"
                r"export|download|contact us|change (day|date|size))\b")
_SAYS_TAKEN = _re(r"\b(booked|enrolled|submitted|reserved|registered|signed [\w ]{0,30}?\bup|ordered|requested|"
                  r"arranged|lent)\b|\b(order|booking|request)( (is|was|has been))?( now)? placed\b|"
                  r"\bplaced (the|an|your) order\b")
_AS_ASKED = _re(r"\b(as|you|you.ve|you had|you have) (you )?(requested|ordered|arranged)\b|"
                r"\bi(.ve| have)? placed\b(?! (the|an|your) order)")
_NOT_TAKEN = _re(r"\b(not|never|yet|ready|to be|will|before|until|once|cannot)\b|n['’]t\b")
_BUSY = _re(r"^\W*(contacting|connecting|processing|loading|sending|saving|submitting|checking|please wait|one moment|"
            r"working on|just a (moment|second))\b[^.!?]{0,40}(\.\.\.|…)\W*$")


_FINISHES = _re(r"\W*(send|save|set|submit|update|post|log ?in|sign ?in|add|apply|remove|delete|search)\b")


_IS_FINAL = _re(r"\W*(register|join|enrol|book|reserve|order|create|confirm|complete|finish|done|pay|buy|request|"
                r"place|reply|publish|sign me up|count me in)\b")


def final(label: str) -> bool:
    """Whether a press may have ended a whole form, so that what comes next is something else."""
    return bool(_IS_FINAL.match(label) or finishes(label))


def finishes(label: str) -> bool:
    """Whether a button ends what was filled in, and does not lead on to the next part of a form."""
    return bool(_FINISHES.match(label))


_GOES_BACK = _re(r"\W*((go )?back|previous)( (a|one|to the (previous|last)))?( (step|page|question))?\W*$")


def says_taken(report: str, quoted: str = "") -> bool:
    """Whether a report claims that a form went through, as in "the visit is booked". A word that is `quoted` from
    the request or from what was filled in says nothing: "the note says that she ordered a lamp"."""
    report = _SAYS_TAKEN.sub(lambda m: "" if m[0].lower() in quoted.lower() else m[0], report)
    return any(_SAYS_TAKEN.search(s) and not _AS_ASKED.search(s) and not _NOT_TAKEN.search(s)
               for s in re.split(r"[.;!](?=\s|$)", report))


def busy(obs: Observation) -> str:
    """A text that says the page is still at it, such as "Contacting your bank..."."""
    return next((e.label for e in obs.elements if not e.interactive and _BUSY.match(e.label)), "")


def _last_button(obs: Observation, at: list[int]) -> Element | None:
    """The only button that can take a part of a form further, below what was entered there."""
    form = {obs.elements[n].form for n in at}
    if len(form) != 1 or 0 in form:
        return None
    rest = obs.elements[at[-1] + 1:]
    rest = rest[:next((n for n, e in enumerate(rest) if e.role == "heading"), len(rest))]
    ends = [e for e in rest if e.role == "button" and e.form in form and e.chosen is None and e.enabled
            and e.value not in ("expanded", "collapsed") and not _RETREATS.match(e.label)
            and not _KEEPS_NOTHING.match(e.label)
            and (not _BESIDE.match(e.label) or re.match(r"\W*find (a|an|my|your) ", e.label, re.I))]
    sends = [e for e in ends if e.submits]
    return ends[0] if len(ends) == 1 else sends[0] if len(sends) == 1 else None


def _kept_by_page(obs: Observation, known: set[str]) -> bool:
    return any(not e.interactive and e.label not in known and not _DENIES.search(e.label)
               and (_tells(e.label) or _KEPT_BY_ITSELF.search(e.label)) for e in obs.elements)


_STEP_NUMBER = _re(r"\b(step )?\d+ ?(of|/) ?\d+\b|^\W*(step )?\d+ ?[.:)·-] ?[a-z]")


def _in_steps(obs: Observation, form: int) -> bool:
    """Whether a page shows that it is one part of a longer form: a way back, or the number of the step."""
    return any(e.role in ("button", "link") and e.form == form and _GOES_BACK.match(e.label)
               or e.role == "heading" and _STEP_NUMBER.search(e.label)
               or not e.interactive and re.fullmatch(r"\W*step \d+ (of|/) \d+\W*", e.label, re.I)
               for e in obs.elements)


def halfway(obs: Observation, filled: dict[str, str], chosen: set[str], put: dict[str, str], known: set[str],
            stepped: bool, unsent_claim: bool, taken: bool) -> Element | None:
    """Like `unsent`, for a step of a longer form, whatever its button is called, and also if something was only
    chosen in it. `stepped`: there was a step before. `taken`: the report claims that the form went through.
    `unsent_claim`: it claims that, and nothing was ever sent."""
    at = _still_there(obs, filled)
    if len(at) < len(filled) or _kept_by_page(obs, known) or _remarked(obs, at, filled):
        return None
    at = sorted({*at, *(n for n, e in enumerate(obs.elements) if e.label in chosen and (
        e.value == "checked" or e.chosen))})
    end = _last_button(obs, at) if at else None
    if end is None or filled and _maybe_kept(obs, filled, known, True):
        return None
    steps = stepped and _in_steps(obs, end.form)
    if filled:
        return end if end.submits or steps or unsent_claim and len(filled) > 1 else None
    if not taken:  # a tick may count at once, as on a list of things to do
        return None
    below = obs.elements[at[-1] + 1:obs.elements.index(end)]
    if finishes(end.label) and not keeps_edit(end.label) or any(e.editable and not e.value.strip() for e in below):
        return None
    same_page = bool(put) and len(_still_there(obs, put)) >= len(put)
    if not (steps or stepped and (end.submits or same_page)):
        return None
    return end if end.submits or _ENDS.match(end.label) else None


def put_aside(obs: Observation, put: dict[str, str], used: set[str], known: set[str]) -> Element | None:
    """The button that submits a form which still shows what was entered in it, if it was never pressed."""
    if accepted(obs, known) or _kept_by_page(obs, known):
        return None
    for form in {e.form for e in obs.elements if e.form}:
        at = [n for n in _still_there(obs, put) if obs.elements[n].form == form]
        ends = [e for e in obs.elements if e.form == form and e.submits and e.role == "button" and e.enabled]
        if len(at) > 1 and len(ends) == 1 and clipped(ends[0].label) not in used and not (
                _KEEPS_NOTHING.match(ends[0].label) or _BESIDE.match(ends[0].label)
                or re.search(r"\b(voucher|coupon|code)\b", ends[0].label, re.I)):
            return ends[0]
    return None


_OPENS_RECORD = _re(r"\W*(edit|correct|change|amend|modify|fix)\b")
_EDITED = _re(r"\b(i ((have|['’]ve) )?|i['’]ve |(has|have) been |(is|are) now )"
              r"(corrected|changed|updated|edited|fixed|amended|set)\b")


_SAVES_RECORD = _re(r"\W*(save|update)\b( (the |my |your )?(changes?|it|details|edits?))?\W*(.*)")


def opened(e: Element, before: Observation, after: Observation) -> str:
    """The button that saves a record which a press on "Edit ..." just opened."""
    if not _OPENS_RECORD.match(e.label) or re.search(r"\bto\b", e.label, re.I):
        return ""  # "Change to Pro" changes it at once
    had, words = {o.label for o in before.elements}, set(re.findall(r"\w+", e.label.lower())[1:])
    for o in after.elements:
        if o.role == "button" and o.submits and o.label not in had and (m := _SAVES_RECORD.match(o.label)):
            if (not m[5] or words & set(re.findall(r"\w+", m[5].lower()))) and any(
                    f.form == o.form and f.editable and f.value.strip() for f in after.elements):
                return o.label
    return ""


def answered(before: Observation, after: Observation, e: Element, put: dict[str, str]) -> bool:
    """Whether a press may have sent what was filled in: the page now speaks of it, or the button is gone or off
    while the fields are still there."""
    values = [v.partition(" (options: ")[0].strip().lower() for v in put.values()]
    said = [o.label.lower() for o in _new(before, after) if not o.interactive]
    if any(v and v in s for s in said for v in [e.label.lower(), *values]):
        return True
    return bool(put) and len(_still_there(after, put)) >= len(put) and not any(
        o.role == e.role and o.label == e.label and o.enabled for o in after.elements)


def says_done_to_it(report: str) -> bool:
    return bool(_EDITED.search(report)) and not _NOT_TAKEN.search(report)


def keeps_edit(label: str) -> bool:
    """Whether a button beside a field that had a value already is the one that keeps the change."""
    return bool(re.match(r"\W*(save|update|apply|submit|send|confirm|correct|changes?)(?! (password|photo|picture|"
                         r"e-?mail|plan|payment|theme|search))\b", label, re.I))


def still_in(obs: Observation, filled: dict[str, str], label: str) -> bool:
    """Whether a form still holds all that was filled in, with the button that was pressed."""
    return bool(filled) and len(_still_there(obs, filled)) >= len(filled) and any(
        e.role == "button" and e.label == label for e in obs.elements)


def accepted(obs: Observation, known: set[str]) -> bool:
    """Whether a text that is new since the form was begun sounds as if it was taken."""
    return any(not e.interactive and e.label not in known and (_WENT_WELL.search(e.label) or _WAITS.search(e.label))
               for e in obs.elements)


def objection(before: Observation, after: Observation) -> str:
    """What a page newly says about a form that stayed open."""
    texts = [e.label for e in _new(before, after) if not e.interactive]
    if any(_WENT_WELL.search(t) or _WAITS.search(t) or _tells(t) for t in texts):
        return ""
    if any(_TOOK_IT.search(t) and not _DENIES.search(t) and not _OBJECTS.search(t) for t in texts):
        return ""
    return next((t for t in texts if _OBJECTS.search(t)), "")


def forbids(texts: list[str], label: str) -> bool:
    """Whether the user said not to press this one, or not yet: "don't add it yet" for "Add line". "Before you save,
    set the color" is an order of steps, and "don't add the postage" is about something else."""
    if not (m := re.match(r"\W*([a-z]+)", label, re.I)):
        return False
    word = re.escape(m[1])
    request = next((t for t in reversed(texts) if re.search(rf"\b{word}", t, re.I)), "")
    end = r"\W*(?:$|[.,;!]|yet\b|until i\b|for now\b|but\b|though\b|i\b)"
    told = re.search(r"\b(says?|saying|that|tell|message|note|text|comment|email|reminder)\b", request, re.I)
    if told:
        request = request[:told.start()]  # the rest may be what to write
    for no in re.finditer(rf"\b(?:do not|don['’]?t|without|hold off(?: on)?)(?: \w+)? {word}(?:ing)?"
                          rf"(?: (?:it|this|that|them|anything|(?:the|this|that) (?P<what>\w+)))?{end}", request, re.I):
        if not no["what"] or re.search(rf"\b{re.escape(no['what'])}\b", label, re.I):
            return True
    if re.search(rf"\b(?:leave|keep) (?:it|that|this|them|the \w+) (?:open |ready )?for me to {word}\b", request, re.I):
        return True
    mine = re.search(rf"\bi['’]?(?:ll| will) (?:press |click |do the )?{word}(?: (?:it|this|that|them))?"
                     rf"(?:{end}| (?:myself|later|once|when|after)\b)", request, re.I)
    return bool(mine)


_TO_SEND = r"(?:send|submit|file|hand in)(?:ting|ing)?|filing|handing in"
_GETS_READY = _re(rf"^\W*(?:{_POLITE.pattern})"
                  r"(?:get (?:\w+\W){1,8}?ready\b|have (?:\w+\W){1,8}?ready\b|fill (?:\w+ ){0,5}?(?:in|out|up)\b|"
                  r"prepare\b|pre-?fill\b|draft\b|write (?:up|out)\b|make out\b|start (?:filling|preparing)\b)")
_IT = r"(?: (?:it|this|that|(?:the|this|that|my|our) (?P<what>\w+)))"
_STOP = (r"(?: (?:off|in|out|away|just|yet|later|for now|right now|now|please|though|actually))*"
         r"(?=\W*$|\s*[.,;!?]|\s+(?:but|because|and|so|i|i['’]\w+|for (?:me|us)|"
         r"(?:until|before|as|since|when) (?:i|we))\b)")
_KEPT_BACK = (
    _re(rf"\b(?:leave|keep){_IT}(?: [\w'’]+){{0,4}}? for (?:me|us) to (?:{_TO_SEND})\b"),
    _re(rf"\bleave the (?:{_TO_SEND}|submission)(?: [\w'’]+)? (?:to|for) (?:me|us)\b"),
    _re(rf"\b(?:do not|don['’]?t|without|stop (?:just |right )?before(?: you)?|wait before|hold off(?: on)?)"
        rf"(?: actually)? (?:{_TO_SEND}){_IT}?{_STOP}"),
    _re(rf"\b(?:i['’]?ll|i will|i['’]?m going to|i am going to|let me|i['’]?d rather) (?:{_TO_SEND}){_IT}"
        rf"(?: off)?(?: later)? (?:myself|on my own){_STOP}"),
    _re(rf"\blet me (?:{_TO_SEND}){_IT}{_STOP}"))
_PAPER = _re(r"request|report|application|claim|booking|entry")
# "Don't send it" and "I'll send it in myself" may be about the thing itself.
_GOODS = _re(r"\b(collect|pick\w* ?up|deliver\w*|by post|in store|come (by|in|over)|fetch|grab|repair|return|warranty|"
             r"trade.?in|swap|exchange|replacement|donat\w+|label|parcel|package|courier|order|buy)\b")
_SENDS_OFF = _re(r"\W*(?:yes,? )?(?:send|submit|file|post|publish|lodge|hand in|place order|finish|complete)\b"
                 r"(?! (?:\w+ )?(?:code|photo|picture|test)\b)|.*\b(?:and|&) (?:send|submit)\b")
# In "there is a receipt, I'll send it myself" and "I closed it without sending it", something else was mentioned last.
_ASIDE_FIRST = _re(r"[,.;]\s*(?!leave it\b)\w[^,.;]*[,.;]?\s*$")
_ANOTHER_JOB = _re(r"(?:^\W*|\b(?:and|then) )(?:then |please )?"
                   r"(?:send|submit|post|file|apply|book|register|order|hand|get|fill|prepare|draft|write|make)\b")
_STILL_NOT = _re(rf"\b(?:not|never|don['’]?t|did you|have you|(?:until|before) i)(?:['’]ve| have)?(?: \w+)?"
                 rf" (?:{_TO_SEND}|sent|submitted|filed|do|press|hit|click)\b")
_CONTENT_FOLLOWS = _re(r"\b(says?|saying|tell|telling|reads?|explain(ing)?|"
                       r"ask(ing)? (\w+ )?(why|if|whether|when|not to)|"
                       r"let(ting)? \w+( \w+)? know)\b|"
                       r"\b(message|note|text|comment|email|reminder)\b[^.,;]*?( that\b|:)|:")


def kept_back(texts: list[str], label: str) -> bool:
    """Whether the user wants a form made ready and keeps the sending for themselves, and this button seems to be
    that, also if it uses another word: "get it ready, but leave it for me to send off" and "File report". It has to
    be plain, because the button is refused then. In doubt the user is asked before it is pressed, as always, so
    whatever they say later ends it, unless they say again not to."""
    if not texts or not _SENDS_OFF.match(label) or any(not _STILL_NOT.search(t) for t in texts[1:]):
        return False
    request = texts[0]
    if told := _CONTENT_FOLLOWS.search(request):
        request = request[:told.start()]  # the rest may be what to write
    if not (ready := _GETS_READY.search(request)):
        return False
    for n, pattern in enumerate(_KEPT_BACK):
        for m in pattern.finditer(request):
            before, what = request[ready.end():m.start()], m.groupdict().get("what")
            if (re.search(r"(\b(not|never|no need to|\w+n['’]t|dont)( \w+){0,3}|"
                          r"\b(if|unless|in case|otherwise|or else|should|when|whenever)\b[^.;!?]*|"
                          r"\b(they|he|she|we|people|why)) *$", before, re.I)  # "don't leave it for me to send"
                    or what and what.lower() != "form" and not (  # "I'll send the photos myself"
                        _PAPER.fullmatch(what) and re.search(rf"\b{what}\b", request[:m.start()], re.I))
                    or (n == 3 or m[0].lower().startswith("without")) and _ASIDE_FIRST.search(before)
                    or _ANOTHER_JOB.search(before.lstrip()) or n != 1 and _GOODS.search(request)
                    or re.search(r"\b(then|after that|afterwards|go ahead)\b", request[m.end():], re.I)
                    or _ANOTHER_JOB.search(" and " + request[m.end():].lstrip(" ,.;!")) or re.search(
                        rf"\b(?:and|then) (?:{_TO_SEND})\b", request[m.end():], re.I)):
                continue
            return True
    return False


_UNSENT = _re(r"(\b(not|never|to)|n['’]t)( yet)?( been| be)?( yet)? "
              r"(sent|submitted|filed|lodged|handed in|pressed?|clicked)\b")
_WENT_OFF = _re(r"\b(sent|submitted|filed|lodged|handed in|pressed|clicked)\b")


def says_ready(report: str) -> bool:
    """Whether a report says itself that the form is not sent yet."""
    rest = _UNSENT.sub(" ", report)
    return not _WENT_OFF.search(rest) and (rest != report or bool(re.search(r"\b(ready|for you to)\b", report, re.I)))


def remarked(obs: Observation, filled: dict[str, str]) -> bool:
    """Whether the page seems to keep the fields by itself, or to have kept them already."""
    at = _still_there(obs, filled)
    return not at or _remarked(obs, at, filled)


def complaint(before: Observation, after: Observation, filled: dict[str, str]) -> str:
    """What a page says about a form that it did not accept."""
    return next(iter(_complaints(before, after, filled)), "")


def _complaints(before: Observation, after: Observation, filled: dict[str, str]) -> list[str]:
    """What is wrong with a form. A question such as "When must it be ready?" is one only right beside the fields, and
    not when something else says that it went well."""
    texts = [e for e in _new(before, after) if not e.interactive]
    fields = [e for e in after.elements if e.editable and e.label in filled]
    form = {e.form for e in fields} - {0}
    part = [e.frame for e in after.elements if e.form in form] or [e.frame for e in fields]
    well = any(_tells(e.label) or _WENT_WELL.search(e.label) for e in texts)
    top, end = min((y for _, y, _, _ in part), default=0) - 40, max((y + h for _, y, _, h in part), default=-1) + 40
    return [e.label for e in texts if _FORM_ERROR.search(e.label)
            or not well and fields and _ASKS_BACK.match(e.label) and top <= e.frame[1] <= end]


def reports_kept(before: Observation, after: Observation) -> bool:
    """Whether a new text on screen speaks of something being saved or added."""
    return any(_tells(f"{e.label} {e.value}") for e in _new(before, after)
               if not e.interactive and not _ERROR.search(e.label))


def refused(before: Observation, after: Observation, filled: dict[str, str]) -> bool:
    """Whether a form was visibly not accepted: it says what is wrong with it, and it still holds what was filled in."""
    now = {e.label: e.value for e in after.elements if e.editable}
    return all(now.get(k) == v for k, v in filled.items()) and bool(_complaints(before, after, filled))


_FORM_ERROR = _re(r"\b(required|blank|empty|invalid|not valid|must|please (enter|choose|select|fill|give|add)|"
                  r"missing)\b|"
                  r"^\W*(enter|choose|select|pick|fill in|give|say) (a|an|the|your|this|it|how|when|which|what|"
                  r"who|where)\b")
_ASKS_BACK = _re(r"\W*(who|what|when|where|which|how)\b[^.!?]{3,80}\?\W*$")
_WENT_WELL = _re(r"\b(thanks|thank you|done|sent|applied|success\w*|received|confirmed|all set|we have your)\b")
# "Add 15 and 27" and "add 45 minutes to 10:30" are sums.
_SUM = _re(r"\badd (a )?\d[\d.,:]*( ?%| [a-z]+){0,3} (and|to) \d")


def says_kept(request: str, report: str) -> bool:
    """Whether a report claims that the entry asked for was kept, and neither leaves room for another meaning."""
    request, report = _plainly(request), _plainly(report)
    return bool(_WANTS_KEPT.search(request) and not _MAY_ONLY_FILL.search(request) and not _SUM.search(request)
                and _KEPT.search(report) and not _NOT_KEPT.search(report))


def says_changed(request: str, report: str) -> bool:
    """Whether a report claims that the change asked for was made."""
    request, report = _plainly(request), _plainly(report)
    return bool(_WANTS_CHANGE.search(request) and not _FILL_ONLY.search(request) and not _SUM.search(request)
                and _CHANGED.search(report) and not _NOT_KEPT.search(report))


def says_either(request: str, report: str) -> bool:
    """The same for adding or changing, if it is only to be said that it may not be saved."""
    request, report = _plainly(request), _plainly(report)
    return bool((_WANTS_KEPT.search(request) or _WANTS_CHANGE.search(request)) and not _FILL_ONLY.search(request)
                and not _SUM.search(request) and (_KEPT.search(report) or _CHANGED.search(report))
                and not _NOT_KEPT.search(report))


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
    return bool(re.search(r"\bif\b", text, re.I) and re.search(r"\b(no|not|none|nothing)\b|(?:n['’]t|"
                          r"cannot)\b", report, re.I))
