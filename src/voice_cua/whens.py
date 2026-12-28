"""Dates and times: what the user asked for, and what a form on screen says.

Small models do not know today's date and misread "quarter past four". Here the user's words are worked out in code, the
model is told the result, and a date or time field that says something else is corrected or has to be changed before
the form is saved. As with the number of people, a wrong opinion is worse than none. So this only looks at requests to
make one new entry or booking, and only when every number and every word about time in them is accounted for. Whatever
is left over ("before", "every", "the third", a second number) ends the opinion. So does a second sentence about
something else ("the show starts at 8"), and any later remark that is not just another day or time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import plans
from .types import Element, Observation

_HOURS = "one two three four five six seven eight nine ten eleven twelve".split()
_TENS = {"ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90}
_H = rf"(?:2[0-3]|[01]?\d|{'|'.join(sorted(_HOURS, key=len, reverse=True))})"
_M = r"(?:oh five|ten|fifteen|twenty(?:[- ]five)?|thirty(?:[- ]five)?|forty(?:[- ]five)?|fifty(?:[- ]five)?)"
_HALF = r"(?: ?(?P<ap>[ap])\.?m\b\.?)"
_CLOCK = re.compile(
    r"(?<![\d$£€.:/#-])\b(?:"
    rf"(?P<word>noon|midday|midnight)\b|"
    rf"(?:(?:(?P<half>half)|(?P<quarter>(?:a )?quarter)|(?P<mins>\d\d?(?= minutes| past| after)|five|ten|"
    r"twenty(?:[- ]five)?)(?: minutes)?) "
    rf"(?P<side>past|after|to|before|of|till) )(?P<h1>{_H})\b(?!:)(?: o.?clock\b)?{_HALF}?|"
    rf"(?P<h2>{_H})(?:(?P<colon>[:.])(?P<m2>[0-5]\d)\b|[ -](?P<m3>{_M})\b(?![ -]?(?:min|hour|people|day)))"
    rf"(?: o.?clock\b)?{_HALF.replace('ap', 'ap2')}?|"
    rf"(?P<h4>{_H})(?:(?P<oclock> o.?clock\b){_HALF.replace('ap', 'ap4')}?|{_HALF.replace('ap', 'ap3')})|"
    rf"(?P<bare>{_H})\b(?![:.]\d|[-/]\d))", re.I)
# What may come after a plain number that is a time: "at 11, just thirty minutes", but not "at 11 Main Street".
_PLAIN_END = re.compile(
    r"\s*(?:$|§|[,.;!?](?!\d)|[-–]\s*\w|(?:would|should|to|till|til|until|and|on|for|with|in|at|today|tonight|"
    r"tomorrow|this|next|just|"
    r"please|the|my|our|sharp|called|titled|named|about|because|so|then|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\b)", re.I)
_AT = re.compile(r"\b(at|from|starts?|starting|starting at|begins|till|til|until|ends?|ending)\s*$", re.I)
_ENDING = re.compile(r"\b(until|till|til|(is |'s |it.?s )?(done|over|finished|finishes|ends|ending)"
                     r"( (by|at))?|end(ing|s)? (at|time( is| of)?|by))\s*$", re.I)
_JOIN = re.compile(r"\s*(?:to|till|til|until|through|[-–])\s*", re.I)
_PART = re.compile(r"\b(?:(?:in the|at|this|late in the) )?(morning|afternoon|evening|tonight|night)\b", re.I)
_NAMED_PART = re.compile(r"\b(night|evening|morning|afternoon) (shift|class|course|coffee|tea|meeting|run|"
                         r"swim|train|bus|"
                         r"flight|out|school|surgery|service)\b|\b(coffee|parents.?|games?|quiz|date|movie|"
                         r"film|girls.?|"
                         r"curry|opening|open|hen|stag|bonfire) (morning|night|evening)s?\b", re.I)
_LENGTH = re.compile(
    r"\b(?:(?P<half>half[- ]?(?:an?[- ])?hour|half[- ]hour)|(?P<one>an|one)[- ]hour(?P<plus> and a half)?|"
    r"(?P<n>\d{1,3}|two|three|four|five|six|ten|fifteen|twenty(?:[- ]five)?|"
    r"thirty(?:[- ]five)?|forty(?:[- ]five)?|(?:fifty|sixty|seventy|eighty|ninety)(?:[- ]five)?)"
    r"(?P<nh> and a half)?[- ](?P<unit>minutes?|mins?|hours?)(?: (?:and )?(?P<extra>\d\d|fifteen|thirty|forty[- ]five) "
    r"min(?:ute)?s?| and a (?P<uh>half))?)\b", re.I)
_NOT_LENGTH = re.compile(r"\s*(before|earlier|early|ahead|in advance|notice|reminder|alert|later|from now|away|after|"
                         r"drive|warning|to|past|longer|shorter)\b", re.I)
_NOT_LENGTH_BEFORE = re.compile(r"\b(\w+ty|hundred|in|every|within|after|remind(er)?( me)?|alert( me)?|"
                                r"at least|up to|about|over|"
                                r"under|or|(with|and|including|set|plus)( an?)?)\s+$", re.I)

_MONTHS = "january february march april may june july august september october november december".split()
_MONTH = r"(?:" + "|".join(f"{m[:3]}(?:{m[3:]})?" if m != "september" else "sept?(?:ember)?" for m in _MONTHS) + r")"
_WEEK = "monday tuesday wednesday thursday friday saturday sunday".split()
_DAY = "(?:" + "|".join(_WEEK) + ")"
_NTH = r"(?:3[01]|[12]?\d)(?:st|nd|rd|th)"
_DATE = re.compile(
    r"\b(?:(?P<iso>\d{4}-\d\d-\d\d)|"
    rf"(?P<m1>{_MONTH})\.? (?:the )?(?P<d1>3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?\b(?!:)(?:,? (?P<y1>20\d\d)\b)?|"
    rf"(?:the )?(?P<d2>3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?(?: of)? (?P<m2>{_MONTH})\b\.?(?:,? (?P<y2>20\d\d)\b)?|"
    rf"(?:the )(?P<nth>{_NTH})\b(?! (?:floor|street|avenue|time|birthday|anniversary|grade|one|round|century))|"
    r"(?P<after>(?:the )?day after tomorrow)|(?P<rel>today|tonight|tomorrow|this (?:morning|afternoon|evening))|"
    rf"(?P<lead>(?:this coming|this|next|coming|the coming|the following) )?(?P<wd>{_DAY})(?P<s>s)?)\b", re.I)
# What must not be left over once the days, times and lengths are taken out of the words.
_NUMBERS = (r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
            r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|half|"
            r"quarters?|dozen|couple of|"
            r"(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|\w+teenth|twentieth|"
            r"thirtieth))\b")
_TIMELY = (r"\b(before|after|by|until|till|since|between|around|about|approximately|roughly|within|during|"
           r"past|or|either|"
           r"not|no|except|unless|if|every|each|daily|weekly|monthly|weekdays?|weekends?|weeks?|months?|"
           r"years?|fortnight|"
           r"yesterday|last|next|ago|previous|following|other|same|usual|earl(y|ier|iest)|late(r|st)?|soon|asap|"
           r"some ?(time|day)|any ?(time|day)|whenever|available|free|opening|ish|o.?clock|minutes?|hours?|"
           r"days?|nights?|"
           r"(lunch|dinner|bed|tea|local|\w+) time|then|also|another|too|as well|plus|"
           r"utc|gmt|cet|[ecmp][sd]?t|cest|bst|ist|jst|eastern|central|pacific|mountain|"
           r"january|february|march|april|june|july|august|september|october|november|december|(in|of) may|"
           r"jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec|"
           r"(mon|tues|wednes|thurs|fri|satur|sun)days?|today|tomorrow|tonight|morning|afternoon|evening|noon|midday|"
           r"midnight|[ap]\.?m)\b")
_LEFT = re.compile(f"{_NUMBERS}|{_TIMELY}", re.I)
_TIMELY_LEFT = re.compile(_TIMELY, re.I)
# Numbers that are about something else for certain.
_FEW = r"(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty)"
_COUNTS = re.compile(
    rf"\b(one on one|(court|room|lane|desk|studio|bay|pitch|gate|platform|floor|level|grade|unit|chapter|part|phase) "
    rf"({_FEW}|[a-f])(?= (on|for|at|this|next|tomorrow|today|with|from|in|and|to|please)\b|\W*$|[,.;]\D)|"
    rf"(table|party|group|booking|reservation) (for|of) {_FEW}(?![:.]\d)(?! ?([ap]\.?m|o.?clock|(to|till|"
    rf"until)\b|[-–]))|"
    rf"party of {_FEW}|(?<!at )(?<!from )one room|{_FEW}[- ]a[- ]side|the ({_FEW}|two|three) of (us|them)|"
    rf"one of (us|them)|"
    r"(first|second|third|fourth|fifth|\d(st|nd|rd|th)) (floor|time|year|grade|team)|one way|"
    rf"(tickets?|seats?|dinner|lunch|breakfast|brunch|drinks|room) for {_FEW}(?= (on|this|next|tomorrow|at|in|§)\b)|"
    rf"{_FEW} (tickets?|seats?|rooms|beds?|chairs|copies)|"
    rf"{_FEW} (people|persons?|guests?|adults?|kids|children|friends|of us|players|colleagues))(?!\w)", re.I)
# Requests about something that has a date already, that look back, or in which a time is about something else.
_OTHER = re.compile(
    r"(^|[.!?,;:]\s*|\b(please|can you|could you|would you|will you|to have|and|then|let.?s|just|"
    r"(need|want|like|going|have|got) to|go) )"
    r"(move|reschedule|postpone|push|shift|change|switch|swap|cancel|delete|remove|extend|lengthen|shorten|bring|"
    r"edit|update|correct|fix|decline|accept|join|rsvp)\b|"
    r"\badd .{1,30} to (the|my|our|that|this) (?!.{0,25}\b(calendar|diary|agenda|planner|rota|roster|schedule|"
    r"timetable)\b)|\bmark .* as (?!(on |away|off|all))|"
    r"\b(moved|reschedul(ed|ing)|postpon(ed|ing)|pushed|changed|cancell?ed|"
    r"forward|back to|instead of|rather than|did|born|birth|birth ?date|dob|"
    r"expir\w+|dated|was|were|had|happened|took|met|saw|went|ran|came|worked|missed|attended|finished it|"
    r"arriv\w*|lands?|landing|departs?|(?<!that )leaves|gets? there|to be there|opens?|doors|shuts?|closes?(?! to)|"
    r"delivered|delivers|read me|what.s|what is|^which|^who|when.s|when is|list|look up|check (if|whether|what|"
    r"the|my|when)|"
    r"statement|report|history|transactions|invoice|"
    r"e-?mails|messages|photos?|pictures|receipts|files?|documents?|orders|expenses?|payments?|mileage|"
    r"timesheet|log my|news|show me)\b|"
    r"(?<!got to )(?<!need to )(?<!have to )\bsee\b", re.I)
_EXISTING = re.compile(r"\b(my|our|(?<!it.s )(?<!, )the|that|this|his|her|their) (existing |usual )?[^\w§]*$", re.I)
_TRAVEL = re.compile(r"\b(cab|taxi|uber|ride|lift|(baby)?sitter|parking|hotel|hostel|coach|b&b|airbnb|flights?|fly|"
                     r"trains?|bus|ferry|cruise|rent(al)?|hire|cars?|van|"
                     r"check[- ]?(in|out)|return|stay|trip|nights?|villa|apartment|cabin)\b", re.I)
# What may be said in a sentence of its own about the entry, and signs of a sentence about something else.
_ABOUT_IT = re.compile(
    r"\b(i|we)(.ve| have) (got )?(?=(an?|the|my|our|\w+.s) )|\b(i|we)( (need|want)|.d like)\b|\b(we.re|i.m) going\b|"
    r"\b(can|could|will|would) you\b|\b(can|could|may|shall) (i|we)\b|\bcome by\b|\b(i|we) want to go\b|"
    r"\b(would|should|will) be (enough|ideal|best|great|good|perfect|fine|lovely)\b|"
    r"\b(it|that|he|she|they)(.ll| will)? (needs?|takes?) (?=§)|\blet.?s (do|have)\b|"
    r"^\W*[\w']+ has (?=an? )|"
    r"\b(he|she|they|it|that|which)( (will|should|can|needs? to))? (starts?|begins?|runs?|finish(es)?|ends?|lasts?|"
    r"does|do|works?|goes( on)?|go( on)?|be|is|are)( on| at| from| for| until| till)* (?=§)|"
    r"\b(i.m|we.re) (meeting|staying|seeing|having)\b|\b(i|we) have to (be|go)\b|\b(i|we|he|she|they).(ll|"
    r"d) be (here|there|in)\b|"
    r"\b(we|i).d (like|love)\b|\b(we|i) fancy\b|\bthere.s one( starting)?( at)?\b|"
    r"\b(the one )?(that|which) (starts|leaves|goes)( at)? (?=§)|\band goes for (?=§)|\bneeds to\b|\bgoing on\b|"
    r"\b[\w']+ (is|are)( on| at| from)* (?=§)|\b(i|we)(.ve| have) (got|agreed|promised|offered|arranged) to\b|"
    r"\band (starts?|begins?|runs|finish(es)?|ends?|lasts?|does|goes( on)?)( at| from| for| until)* (?=§)|"
    r"\b(it|that).?s (?=(a |an )?(§|just §|for §|at §|from §|on §|only §|all))", re.I)
_ELSEWHERE = re.compile(
    r"\b(i|we|he|she|they|you|who|which|it)\b(?=.?(m|s|re|ve|d|ll)\b)|\b(i|we|he|she|they|you|who|which)\b|"
    r"\bit \w+(s|ed)\b|"
    r"\b(is|are|am|be|starts?|begins?|goes|go|has|have|had|got|finish(es)?|ends|comes?|gets|plays|runs|"
    r"lasts?|lasted)\b|"
    r"\b(can.?t|cannot|won.?t|don.?t|avoid|but|busy|onwards?|buffer|notif\w*|notice|prior|allow|parking|alarm(?! test)|"
    r"(?<!a )nudge|ping|prep\w*|discuss|so|because|while|when|where)\b", re.I)
_CLAUSE = re.compile(r"[.!?;,:]+(?=\s|$)|\b(?:so|because)\b", re.I)
_NAME_OF_DAY = re.compile(r"\b(good|black|the|ash|super|cyber|easter)\s+$", re.I)
_ALL_DAY = re.compile(r"\b(all[- ]day|whole day|entire day|full day|(those |these |the )?days? off)\b", re.I)
# Entries that usually have no hour.
_DAY_LONG = re.compile(r"\b(birthday|anniversary|holidays?|vacation|leave|trip|camping|away|deadline|due|"
                       r"visiting|conference|festival|"
                       r"bank holiday|to-?do|task|note|day off|days|week|weekend|bins?|payday|out of office|ooo|"
                       r"(this|that|these|those) (one|invitation|event|appointment|meeting|booking|flight|page|list|"
                       r"invite|details?)|"
                       r"on (the )?(screen|page)|from (the|this|that|my) (screen|page|list|e-?mail|message|"
                       r"site))\b", re.I)
_PUTS = re.compile(r"\b(pop|stick|pencil|jot|slot|block( out| off)?|give|sign .{1,20} up|find|buy|"
                   r"let.?s (do|have)|fancy|(i|we).d (like|love)|seats?|set (me|us) up|get \w+ (in|out)|"
                   r"remind|reminder|nudge|get .{1,40}\b(in|on|into|onto|down)|save|hold|register|enrol|"
                   r"add|put|book|make|create|schedule|enter|set up|new|need|want|reserve|get (me|us)|mark|arrange|"
                   r"plan)\b", re.I)
# "I need" and "get me" may also ask for old mail or a file.
_BOOKABLE = re.compile(r"\b(appointment|meeting|call|booking|reservation|slot|session|lesson|class|court|"
                       r"table|hair ?cut|"
                       r"massage|breakfast|brunch|lunch|dinner|drinks|coffee|one on one|catch[- ]?up|"
                       r"cleaning|check[- ]?up|"
                       r"interview|room|hall|studio|pitch|desk|cab|taxi|van|entry|event|shift|reminder|nudge|"
                       r"visit|tour|viewing|"
                       r"practice|rehearsal|training|party)\b", re.I)
_ONLY_WANTS = re.compile(r"\b(need|want|get (me|us)|new)\b", re.I)
# "Lunch with Maya on Friday and dinner with Sam at 8"
_SECOND = re.compile(r"\band (then )?(an? |lunch|dinner|breakfast|brunch|drinks|coffee|gym|dentist|doctor|"
                     r"yoga|meeting|call|"
                     r"hair ?cut|massage|swim|\w+ with )", re.I)
_CALENDAR = re.compile(r"\b(in|on|into|onto|to) (the |my |our |\w+.s )?((google|apple|outlook|work|personal|family|"
                       r"shared|team|home) )?(calendar|diary|agenda|planner|rota|roster|schedule|"
                       r"timetable)\b(?! (page|app|site|settings))", re.I)
# "Called gym on February 12th" goes on with the date, but what comes after these is only text.
_WRITES = re.compile(r"\b(saying|says?|that reads|reading|telling|tell|the (text|words|message)|(a|"
                     r"the) note|write|type|"
                     r"search for|look for|e-?mail|text|message|reply|alert)\b", re.I)
_REMIND = re.compile(r"\b(remind (me|us|him|her|them|\w+)|(a )?(reminder|nudge)( for (me|us))?)\b", re.I)
# Such a booking is not made in the calendar, so its page asks for the time.
_PLACES = re.compile(r"\b(tables?|restaurant|hotel|flights?|trains?|tickets?|rooms?|court|taxi|cab)\b", re.I)
# These need an hour wherever they are booked.
_HOURLY = re.compile(
    r"\b(shift|appointment|meeting|lesson|class|course|session|hair ?cut|hair|massage|interview|viewing|check[- ]?up|"
    r"visit|consultation|jabs?|vaccinations?|vet|dentist|doctor|gp|optician|chiropodist|physio|tour|call|catch[- ]?up|"
    r"table|lunch|dinner|breakfast|brunch|coffee|drinks|court|pitch|studio|hall|(meeting|study|conference|"
    r"rehearsal) room|"
    r"rehearsal|practice|fitting|tasting|plumber|electrician|photographer|someone out)\b", re.I)
_STAYS = re.compile(r"\b(hotel|hostel|b&b|guest ?house|flights?|trains?|coach|bus|ferry|tickets?|taxi|cab|van|car|"
                    r"double|twin|nights?)\b", re.I)
_CARELESS = re.compile(r"\b(any ?time|whenever|(?<!did )you (pick|choose|decide)|(doesn.?t|does not|don.?t|"
                       r"do not) (matter|mind|"
                       r"care)|whatever|no time|not sure|don.?t know)\b", re.I)
# All that a later remark may hold besides the new day or time, for it to be a correction.
_FILLER = re.compile(r"\b(no|sorry|actually|wait|please|um|uh|oh|i (said|mean|meant|want)|make (it|that)|"
                     r"let.?s (say|do|"
                     r"make it)|(it )?should be|change (it|that) to|instead|at|on|from|the|thanks)\b|\W|§", re.I)
_REPLY = re.compile(r"\b(yes|yeah|ok|okay|um|uh|say|let.?s say|make it|it.?s|at|from|around|please|thanks|"
                    r"starts?|i think|"
                    r"should be|sharp)\b|\W|§", re.I)
_HOUR = re.compile(rf"\b(?:make (?:it|that)|meant|i said|should be|to|at)\s+({_H})\W*(?:please|instead)?\W*$", re.I)
_ONLY_HOUR = re.compile(rf"(?<![\w:.])({_H})(?![\w:.])", re.I)

@dataclass(frozen=True)
class Wish:
    """What is known about the day and the time. An empty set means: no opinion."""

    days: frozenset[date] = frozenset()  # more than one when either may be meant
    last: frozenset[date] = frozenset()  # the last day of several
    start: frozenset[int] = frozenset()  # minutes since midnight
    end: frozenset[int] = frozenset()
    timeless: bool = False  # an entry in a calendar for which the user has not said any time
    ranged: bool = False  # several days
    travel: bool = False  # a stay or a journey: when it ends is another matter
    all_day: bool = False
    reminder: bool = False  # it is about the reminder itself

    def __bool__(self) -> bool:
        return bool(self.days or self.start or self.end)


def _number(word: str) -> int:
    word = word.lower().replace("-", " ").strip()
    if word.isdigit():
        return int(word)
    if word in _HOURS:
        return _HOURS.index(word) + 1
    if word == "oh five":
        return 5
    first, _, unit = word.partition(" ")
    return _TENS[first] + (5 if unit == "five" else 0)


def _times(hour: int, minute: int, half: str | None) -> frozenset[int]:
    if half and 1 <= hour <= 12:
        return frozenset({(hour % 12 + 12 * (half.lower() == "p")) * 60 + minute})
    if hour > 12 or hour == 0:
        return frozenset({hour * 60 + minute})
    return frozenset({hour % 12 * 60 + minute, (hour % 12 + 12) * 60 + minute})


def _clock(m: re.Match) -> frozenset[int]:
    if m["word"]:
        return frozenset({0 if m["word"].lower() == "midnight" else 720})
    if m["h1"]:
        minute = 30 if m["half"] else 15 if m["quarter"] else _number(m["mins"])
        found = _times(_number(m["h1"]), 0, m["ap"])
        back = m["side"].lower() in ("to", "before", "of", "till")
        return frozenset((t + (-minute if back else minute)) % 1440 for t in found)
    if m["h2"]:
        # "08:30" is written on a 24-hour clock
        if m["m2"] and m["h2"].startswith("0") and not m["ap2"]:
            return frozenset({_number(m["h2"]) * 60 + int(m["m2"])})
        return _times(_number(m["h2"]), int(m["m2"]) if m["m2"] else _number(m["m3"]), m["ap2"])
    if m["h4"]:
        return _times(_number(m["h4"]), 0, m["ap3"] or m["ap4"])
    return _times(_number(m["bare"]), 0, None)


def _length(text: str) -> tuple[int | None, str]:
    """The one length that is named, and the text without it."""
    found, rest = set(), text
    for m in _LENGTH.finditer(text):
        if _NOT_LENGTH.match(text, m.end()) or _NOT_LENGTH_BEFORE.search(text[:m.start()]):
            continue
        if m["half"]:
            found.add(30)
        elif m["one"]:
            found.add(90 if m["plus"] else 60)
        else:
            unit = 60 if m["unit"].lower().startswith("h") else 1
            found.add(int(_number(m["n"]) * unit + (unit // 2 if m["nh"] or m["uh"] else 0))
                      + (_number(m["extra"]) if m["extra"] else 0))
        rest = _blank(rest, m)
    return (found.pop(), rest) if len(found) == 1 else (None, text)


def _blank(text: str, m: re.Match) -> str:
    """The text with a match taken out, at the same length."""
    return text[:m.start()] + "§" * (m.end() - m.start()) + text[m.end():]


def _on_half(times: frozenset[int], part: str) -> frozenset[int]:
    """Which half of the day "in the evening" makes it. Empty when that is unusual, as in "at twelve in the morning"."""
    ok = {"morning": range(1, 12), "afternoon": range(12, 19), "evening": range(16, 24)}.get(
        part.lower(), range(18, 24))
    return frozenset(t for t in times if t // 60 in ok)


_COUNTED = re.compile(r"\b(table|party|dinner|lunch|breakfast|booking|reservation|tickets?|seats?|people)\b", re.I)


def _said(text: str, spots: list | None = None) -> tuple[frozenset[int], frozenset[int], str] | None:
    """Start, end and what is left of the text. None when the times are not clear."""
    found: list[tuple[re.Match, bool]] = []
    for m in _CLOCK.finditer(text):
        sure = not m["bare"] and m["colon"] != "."
        joined = bool(found) and _JOIN.fullmatch(text[found[-1][0].end():m.start()]) is not None
        if not sure and not _PLAIN_END.match(text, m.end()):
            continue
        if not sure and not _AT.search(text[:m.start()]) and not joined:
            # "nine to ten thirty": the first number counts because of the second one
            after = _JOIN.match(text, m.end())
            then = _CLOCK.match(text, after.end()) if after else None
            if not then or then["bare"] and not _PART.match(text[then.end():].lstrip(" ")) and not re.search(
                    r"(§|\b(from|between|slot|class|session)|[.,])\s*$|^\s*$", text[:m.start()], re.I):
                if not then and re.search(r"§,?\s*$", text[:m.start()]) or re.match(
                        r"\s*(§\W*)?(in the |at )?(morning|afternoon|evening|night)\b", text[m.end():], re.I) and (
                        not _COUNTED.search(text)):
                    found.append((m, joined))
                continue
        found.append((m, joined))
    if len(found) > 2:
        return None
    if spots is not None:
        spots.extend(found)
    rest, times, parts = text, [], list(_PART.finditer(text))
    own = {}  # "ten at night until six in the morning"
    if len(parts) > 1:
        for m, _ in found:
            p = next((p for p in parts if p.start() >= m.end() and not text[m.end():p.start()].strip(" ,§")), None)
            if p:
                own[m.start()] = p
        if len(own) != len(found) or len(parts) != len(own):
            return None
    for i, (m, joined) in enumerate(found):
        before = text[:m.start()]
        # "ten to three" is 2:50 or from ten until three
        if m["mins"] and m["mins"].lower() in ("five", "ten") and m["side"].lower() in ("to", "till") and not re.search(
                r"\b(at|till|until|by|starts?|starting|past|to)\s*$", before, re.I) or (
                (m["bare"] or "").lower() in ("5", "10", "20") and _JOIN.match(text, m.end())
                and re.search(r"\bat\s*$", before, re.I)):
            return None
        # "my 3 pm meeting" is there already
        if _EXISTING.search(before) and not re.match(r" (slot|opening)\b", text[m.end():]):
            return None
        if m["word"] and not joined and not re.search(
                r"\b(at|from|until|till|today|tomorrow|day|§)\W*$|§\W*$", before, re.I):
            return None  # "Midnight Mass"
        if m["bare"] and re.match(r"\s*(to|till|until|[-–])\s*§", text[m.end():], re.I):
            return None  # "from 5 to 8 January"
        t = _clock(m)
        if p := own.get(m.start()):
            if len(t) > 1 and not (t := _on_half(t, p[1])):
                return None
        elif parts and len(t) > 1:
            gap = text[m.end():parts[0].start()]
            # "in the morning" belongs to the time before it, "tomorrow evening at 8" to the first one after it
            near = parts[0].start() >= m.end() and not gap.strip(" ,") or (
                i == 0 and parts[0].start() < m.start()) or len(found) == 1
            if near and not (t := _on_half(t, parts[0][1])):
                return None
        times.append(t)
        rest = _blank(rest, m)
        if joined:
            a = found[i - 1][0].end()
            rest = rest[:a] + "§" * (m.start() - a) + rest[m.start():]
        elif e := _ENDING.search(before):
            rest = _blank(rest, e)
    for p in parts:
        rest = _blank(rest, p)
    ends = [joined or bool(_ENDING.search(text[:m.start()])) for m, joined in found]
    if not found:
        return frozenset(), frozenset(), rest
    if len(found) == 1:
        return (frozenset(), times[0], rest) if ends[0] else (times[0], frozenset(), rest)
    if ends != [False, True]:
        return None
    a, b = times
    if len(a) == len(b) == 1 and min(b) <= min(a):
        return a, frozenset(), rest  # past midnight, so the last day is another one
    if len(b) == 1 and len(a) > 1:  # "3 to 4 pm"
        a = frozenset(sorted(t for t in a if t < min(b))[-1:])
    elif len(a) == 1 and len(b) > 1:
        b = frozenset(sorted(t for t in b if t > min(a))[:1])
    return (a, b, rest) if a and b else None  # "from 10 to 6 am" goes past midnight


def _next(today: date, month: int, day: int) -> frozenset[date]:
    """The coming one. A date that has only just passed may be meant too."""
    found = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            found.append(date(year, month, day))
        except ValueError:
            continue
    coming = [d for d in found if d >= today][:1]
    return frozenset(coming + [d for d in found if 0 < (today - d).days <= 60])


def _day(m: re.Match, today: date) -> frozenset[date]:
    if m["iso"]:
        try:
            return frozenset({date.fromisoformat(m["iso"])})
        except ValueError:
            return frozenset()
    if m["m1"] or m["m2"]:
        name, day = (m["m1"] or m["m2"]).lower()[:3], int(m["d1"] or m["d2"])
        month = next(i for i, x in enumerate(_MONTHS, 1) if x.startswith(name))
        if year := m["y1"] or m["y2"]:
            try:
                return frozenset({date(int(year), month, day)})
            except ValueError:
                return frozenset()
        return _next(today, month, day)
    if m["nth"]:
        day, first = int(re.match(r"\d+", m["nth"])[0]), today.replace(day=1)
        for _ in range(3):
            try:
                if (d := first.replace(day=day)) >= today:
                    return frozenset({d})
            except ValueError:
                pass
            first = (first + timedelta(days=32)).replace(day=1)
        return frozenset()
    if m["after"]:
        return frozenset({today + timedelta(days=2)})
    if m["rel"]:
        return frozenset({today + timedelta(days=m["rel"].lower() == "tomorrow")})
    if m["s"]:
        return frozenset()
    ahead = (_WEEK.index(m["wd"].lower()) - today.weekday()) % 7
    lead = (m["lead"] or "").lower().strip()
    found = {ahead or 7}
    if not ahead and "coming" not in lead:  # said on that same weekday
        found.add(0)
    if lead in ("next", "the following"):
        found.add((ahead or 7) + 7)
    return frozenset(today + timedelta(days=n) for n in found)


_AWAY = re.compile(
    rf"\b(?:(?:in )?(?P<n>an?|one|two|three|four|five|six|\d{{1,2}}) (?P<unit>day|week|fortnight)s?(?: time)?"
    rf" (?:from |after |on )?(?P<base>now|today|tomorrow|{_DAY})|"
    rf"in (?P<n2>an?|one|two|three|four|five|six|\d{{1,2}}) (?P<unit2>day|week|fortnight)(?:.?s)?.?(?: ?time|(?<=days))"
    rf"(?! (?:before|after|of|from))|"
    rf"(?P<base3>today|tomorrow|{_DAY}) week|(?P<nm>{_NTH}) of next month)\b", re.I)


_AWHILE = re.compile(r"\b(holidays?|vacation|leave|off|away|trip|cottage|hotel|villa|cabin|apartment|stay|"
                     r"room|rent|hire|"
                     r"car|van|camping)\b", re.I)


def _away(text: str, today: date) -> tuple[str, list[tuple[str, date]]]:
    """ "A week from tomorrow" written as a date, and which words that were."""
    found = []

    def day(m: re.Match) -> str:
        if m["nm"]:
            month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
            try:
                d = month.replace(day=int(re.match(r"\d+", m["nm"])[0]))
            except ValueError:
                return m[0]
        else:
            base = (m["base"] or m["base3"] or "today").lower()
            n = (m["n"] or m["n2"] or "one").lower()
            step = {"day": 1, "week": 7, "fortnight": 14}[(m["unit"] or m["unit2"] or "week").lower()]
            ahead = 1 if base == "tomorrow" else (
                (_WEEK.index(base) - today.weekday()) % 7 or 7) if base in _WEEK else 0
            d = today + timedelta(days=ahead + step * (1 if n in ("a", "an") else _number(n)))
        if m["n"] and re.search(r"\bfrom\b", m[0], re.I) and re.search(
                r"\b(for|of|off)\s+$", m.string[:m.start()], re.I) and _AWHILE.search(text):
            return m[0]  # "holiday for two weeks from Friday" starts on Friday
        found.append((m[0], d))
        return d.isoformat()
    return _AWAY.sub(day, text), found


_ORDINALS = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
             "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split()
_ORDINAL = "(?:(?:twenty|thirty)[- ])?(?:" + "|".join(sorted(_ORDINALS, key=len, reverse=True)) + ")|thirtieth"
_FEASTS = (("new year.?s eve", 12, 31), ("new year.?s day", 1, 1), ("christmas eve", 12, 24), ("christmas day", 12, 25),
           ("boxing day", 12, 26), ("valentine.?s day", 2, 14), ("halloween", 10, 31))
_ABOUT = re.compile(rf"\b(?:about|around|roughly|approximately|say|maybe) (?=(?:an?|half|quarter|{_H}|{_M}|"
                    rf"\d\d)\b)", re.I)
_ASIDE = re.compile(r",? ?\b(or so|if (?:possible|you can|they can|they have (?:it|one)|that.s ok(?:ay)?)|"
                    r"please)\b", re.I)


def _ordinal(word: str) -> str:
    first, _, last = word.lower().replace("-", " ").rpartition(" ")
    n = 30 if last == "thirtieth" else {"": 0, "twenty": 20, "thirty": 30}[first] + _ORDINALS.index(last) + 1
    return f"{n}{'th' if 10 < n < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _on(today: date, month: int, day: int) -> str | None:
    return next((d.isoformat() for d in sorted(_next(today, month, day)) if d >= today), None)


def _month_of(name: str) -> int:
    return next(i for i, x in enumerate(_MONTHS, 1) if x.startswith(name.lower()[:3]))


def _plain(text: str, today: date) -> tuple[str, list[tuple[str, date]]]:
    """The words with less usual ways to name a day or time replaced by usual ones, and the days found on the way."""
    found: list[tuple[str, date]] = []

    def known(pattern: str, value) -> None:
        nonlocal text

        def put(m: re.Match) -> str:
            if not (iso := value(m)):
                return m[0]
            if "\n" not in iso:
                found.append((m[0], date.fromisoformat(iso)))
            return iso.replace("\n", " ")
        text = re.sub(pattern, put, text, flags=re.I)

    def weekday_in(m: re.Match) -> str | None:  # "the first Saturday in February"
        month, wd = _month_of(m["m"]), _WEEK.index(m["wd"].lower())
        for year in (today.year, today.year + 1):
            fit = [d for n in range(1, 32) if (d := _real(year, month, n)) and d.weekday() == wd]
            n = -1 if m["n"].lower() == "last" else _ORDINALS.index(m["n"].lower())
            if n < len(fit) and fit[n] >= today:
                return fit[n].isoformat()
        return None

    def weekday_nth(m: re.Match) -> str | None:  # "Monday the 4th"
        first = today.replace(day=1)
        for _ in range(2 + (int(re.match(r"\d+", m["nth"])[0]) < today.day)):  # this month's has passed
            d = _real(first.year, first.month, int(re.match(r"\d+", m["nth"])[0]))
            if d and d >= today and d.weekday() == _WEEK.index(m["wd"].lower()):
                return d.isoformat()
            first = (first + timedelta(days=32)).replace(day=1)
        return None

    def span(m: re.Match) -> str | None:  # "the 12th to the 15th of February", "from 5 to 8 January"
        a, b = (int(re.match(r"\d+", m[k])[0]) for k in ("a", "b"))
        last = _on(today, _month_of(m["m"]), b)
        first = _real(int(last[:4]), int(last[5:7]), a) if last and a < b else None
        if not first or first < today:
            return None
        found.extend(((f"{m['a']} {m['m']}", first), (f"{m['b']} {m['m']}", date.fromisoformat(last))))
        return f"{first.isoformat()}\nto\n{last}"

    known(rf"\b(?P<n>{'|'.join(_ORDINALS[:5])}|last) (?P<wd>{_DAY}) (?:in|of) (?P<m>{_MONTH})\b", weekday_in)
    for name, month, day in _FEASTS:
        known(rf"\b{name}\b", lambda m, month=month, day=day: _on(today, month, day))
    text = re.sub(rf"(?<=\b)(?P<a>(?:{_DAY},? (?:the )?|(?:{_MONTH}) (?:the )?|(?:on|until|till|to|from|for|of) the |"
                  rf"^the ))(?P<n>{_ORDINAL})\b(?! (?:floor|time|one|round|grade|street|avenue|birthday|anniversary|"
                  r"half|quarter|week|day|month))", lambda m: m["a"] + _ordinal(m["n"]), text, flags=re.I)
    text = re.sub(rf"\b(?P<n>{_ORDINAL}) of (?={_MONTH}\b)", lambda m: _ordinal(m["n"]) + " of ", text, flags=re.I)
    text = re.sub(rf"\b((?:to|until|till|through) )(?P<n>{_ORDINAL})(?= of {_MONTH}\b)",
                  lambda m: m[1] + _ordinal(m["n"]), text, flags=re.I)
    known(rf"\b(?:{_DAY},? )?(?:the )?(?P<a>\d\d?(?:st|nd|rd|th)?) ?(?:to|until|till|through|[-–]) ?(?:{_DAY},? )?"
          rf"(?:the )?(?P<b>\d\d?(?:st|nd|rd|th)?)(?: of)? (?P<m>{_MONTH})\b(?! 20\d\d)", span)
    known(rf"\b(?P<wd>{_DAY}),? (?:the )?(?P<nth>{_NTH})\b(?!(?: of)? {_MONTH}\b)", weekday_nth)
    def agreed(m: re.Match) -> str:  # "Saturday 20 February"
        d = _DATE.match(text, m.end())
        return "" if d and any(x.weekday() == _WEEK.index(m[1].lower()) for x in _day(d, today)) else m[0]
    text = re.sub(rf"\b({_DAY}),? (?=(?:the )?\d\d?(?:st|nd|rd|th)?(?: of)? {_MONTH}\b|{_MONTH} (?:the )?\d)", agreed,
                  text, flags=re.I)
    text, away = _away(text, today)
    text = re.sub(r"\b(remind \w+) about\b", r"\1", re.sub(r"\bthrough to\b", "through", text, flags=re.I), flags=re.I)
    text = re.sub(r"\bfor the hour\b", "for an hour", text, flags=re.I)
    text = _ASIDE.sub("", _ABOUT.sub("", text))
    text = re.sub(rf"\bhalf (?=({_H})\b(?! ?(hour|an?\b)))", "half past ", text, flags=re.I)
    text = re.sub(r"\b(at|from|till|until|by) ([01]\d|2[0-3])([0-5]\d)\b(?!-| ?(st|street|"
                  r"road))", r"\1 \2:\3", text, flags=re.I)
    if not (_CALENDAR.search(text) or re.search(r"\b(shift|meeting|call)\b", text, re.I)):
        return text, found + away  # "a haircut between 2 and 4" may be at any time in it
    text = re.sub(rf"\bbetween (?={_H}\b)(?!\d+ (?:people|and \d+ (?:people|"
                  rf"guests)))([^,.;?!]{{1,30}}?) and (?={_H}\b)",
                  r"from \1 to ", text, flags=re.I)
    return text, found + away


def _real(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _dates(text: str, today: date) -> tuple[frozenset[date], frozenset[date], str] | None:
    """The day, the last day of several, and what is left of the text. None when the days are not clear."""
    found, rest = list(_DATE.finditer(text)), text
    for m in found:
        if not _PART.fullmatch(m["rel"] or ""):  # "tonight" also says something about the time
            rest = _blank(rest, m)
        if m["wd"] and _NAME_OF_DAY.search(text[:m.start()]) or re.match(r"['’]s\b", text[m.end():]) or re.search(
                r"\bfor\s+$", text[:m.start()], re.I) and _CALENDAR.search(text, m.end()):
            return None  # "Good Friday lunch", "Monday's meeting", "prep for Monday"
    days = [_day(m, today) for m in found]
    if not found:
        return frozenset(), frozenset(), rest
    if not all(days) or len(found) > 2:
        return None
    if len(days) == 1:
        return days[0], frozenset(), rest
    a, b = found
    between = text[a.end():b.start()]
    if re.fullmatch(r"\W*(to|through|thru|until|till|[-–])\W*", between, re.I) or (
            re.fullmatch(r"\W*and\W*", between, re.I) and re.search(r"\bbetween\s*$", text[:a.start()], re.I)):
        if len(days[0]) != 1 or a["nth"] and not b["nth"]:  # "the 5th to the 8th of March"
            return None
        first = min(days[0])
        if b["nth"]:  # "January 18th through the 21st"
            try:
                last = first.replace(day=int(re.match(r"\d+", b["nth"])[0]))
            except ValueError:
                return None
        else:
            last = min((d for d in _day(b, first) if d >= first), default=first)
        rest = rest[:a.end()] + "§" * (b.start() - a.end()) + rest[b.start():]
        rest = re.sub(r"\bbetween(?=\s*§)", "§", rest, flags=re.I)
        return (days[0], frozenset({last}), rest) if last > first else None
    if not re.search(r"[.!?;]", between) and len(days[0]) == 1 and not a["nth"] and (
            _CLOCK.search(between) and re.search(r"\b(until|till|to|through)\b", between, re.I) or re.search(
                r"\b(leav(e|ing)|back|home|check(ing)?[- ]out|return(ing)?)\b", between, re.I)):
        first = min(days[0])
        try:
            last = first.replace(day=int(re.match(r"\d+", b["nth"])[0])) if b["nth"] else min(
                d for d in _day(b, first) if d >= first)
        except ValueError:
            return None
        rest = re.sub(r"\b(until|till|to|through|leav(e|ing)|back|home|check(ing)?[- ]out|return(ing)?)\b", "§", rest)
        return (days[0], frozenset({last}), rest) if last > first else None
    for x, y, d in ((a, b, days[1]), (b, a, days[0])):  # "Friday January 1st", "tomorrow, Monday"
        if x["wd"] and not x["s"]:
            fit = frozenset(z for z in d if z.weekday() == _WEEK.index(x["wd"].lower()))
            return (fit, frozenset(), rest) if fit and not y["wd"] else None
    return None


@dataclass
class _Read:
    """One utterance."""

    days: frozenset[date] = frozenset()
    last: frozenset[date] = frozenset()
    start: frozenset[int] = frozenset()
    end: frozenset[int] = frozenset()
    length: int | None = None
    rest: str = ""

    @property
    def any(self) -> bool:
        return bool(self.days or self.start or self.end or self.length)


def _read(text: str, today: date) -> _Read | None:
    """The days and times in the words. None when anything about them is not clear."""
    text = re.sub(r"\b(on )?(the )?(very )?same day\b", "§", _plain(text, today)[0], flags=re.I)
    text = _NAMED_PART.sub(lambda m: "x" * len(m[0]), text)
    text = _ALL_DAY.sub(lambda m: "§" * len(m[0]), _COUNTS.sub(lambda m: "§" * len(m[0]), text))
    if (dates := _dates(text, today)) is None:
        return None
    length, rest = _length(dates[2])
    if (times := _said(rest)) is None:
        return None
    return _Read(dates[0], dates[1], times[0], times[1], length, times[2])


def _own_words(text: str) -> str:
    """Without what is to be written, "saying we meet at five", or done: "remind me at eight to ring about the 14th"."""
    m = _WRITES.search(text)
    own = text[:m.start()] if m else text
    if not (m := _REMIND.search(text)):
        return own
    if text[:m.start()].strip() and re.search(
            r"\b(calendar|diary|with|and|set)\b", text[:m.start()], re.I) and _DATE.search(text[:m.start()]):
        return text[:m.start()]  # "add the dentist on Friday at 3 and remind me an hour before"
    for what in re.finditer(rf"\b(to (?!past|{_H}\b)(?=[a-z])|about|that|for (the|my|our) )\b", text[m.end():], re.I):
        head = text[:m.end() + what.start()]
        if _DATE.search(head):
            return head
        break
    return text


def _accounted(rest: str) -> bool:
    """Whether nothing is left that may be about the day or time. Numbers in a sentence without either are not."""
    return all(not _TIMELY_LEFT.search(part) and not (("§" in part or i == 0) and _LEFT.search(part))
               for i, part in enumerate(re.split(r"[.!?;,]+(?=\s|$)", rest)))


def asked(texts: list[str], now: datetime, reply: int = 0) -> Wish:
    """The day and time that the user asked for, from the request and what was added since. `reply` is the position of
    the answer to "What time should it start?"."""
    if not texts or max(map(len, texts)) > 800:  # dictation, not a request for one entry
        return Wish()
    whole, today = " ".join(texts[0].split()), now.date()
    first = _own_words(whole)
    if _OTHER.search(whole) or not (_PUTS.search(whole) or _CALENDAR.search(whole)):
        return Wish()
    if (got := _read(first, today)) is None or not _accounted(got.rest):
        return Wish()
    if any("§" in part and _ELSEWHERE.search(part) for part in _CLAUSE.split(_ABOUT_IT.sub(" ", got.rest))) or (
            _SECOND.search(got.rest)):
        return Wish()
    parts = " ".join(p for p in re.split(r"[.!?;,]+(?=\s|$)", got.rest) if "§" in p)
    asks = _PUTS.search(parts)  # "I've got a meeting at 3, add it", but not "book a cab, I have a meeting at 3"
    if asks and re.search(r"\b(i|we)\W?( ?(ve|have|need|want|d like))\b", parts[asks.end():], re.I):
        return Wish()
    days, last, start, end, length = got.days, got.last, got.start, got.end, got.length
    all_day, calendar = bool(_ALL_DAY.search(first)), bool(_CALENDAR.search(whole))
    reminder = bool(_REMIND.search(first))
    if not (calendar or reminder or _TRAVEL.search(whole) or _BOOKABLE.search(whole) or _PUTS.search(
            _ONLY_WANTS.sub(" ", whole))):
        return Wish()
    if not (days or calendar or _EXACT.search(first) or _PART.search(first)):
        start = end = frozenset()  # "put the volume at 10"
    whole_day = any(_DAY_LONG.search(p) for i, p in enumerate(_CLAUSE.split(got.rest)) if not i or "§" in p or calendar)
    hourly = calendar and not _PLACES.search(whole) or days and _HOURLY.search(whole)
    timeless = bool(hourly and first == whole and not (
        reminder or start or end or all_day or last or whole_day or _CARELESS.search(whole) or _PART.search(whole)
        or _STAYS.search(whole)))
    counted = bool(_COUNTS.search(first) or _PLACES.search(first))  # so "make it five" may be about the people
    for n, text in enumerate(texts[1:], 1):
        text = " ".join(text.split())
        if plans.is_thanks(text) and n != reply:
            continue
        if _ALL_DAY.search(text) and not _FILLER.sub("", _ALL_DAY.sub(" ", text)):
            all_day, timeless = True, False
            continue
        nth = _DATE.search(text)
        since = min(days).replace(day=1) if nth and nth["nth"] and len(days) == 1 else today  # "no, the 12th"
        more, spare = _read(text, max(since, today)), _REPLY if n == reply else _FILLER
        if more is None or not more.any or spare.sub("", more.rest):
            hour = _ONLY_HOUR.search(text) if n == reply else None if counted or not start else _HOUR.search(text)
            if not hour or spare.sub("", text[:hour.start(1)] + " " + text[hour.end(1):]):
                return Wish()
            more = _Read(start=_times(_number(hour[1]), 0, None))
        if more.last or not (more.days or more.start) or more.end and not more.start:
            return Wish()
        days = more.days or days
        if more.start:
            length = more.length or length or _between(start, end)
            start, end, timeless = more.start, more.end, False
        elif more.length:
            return Wish()
        if more.days and last:
            return Wish()
    if start and max(start) < 300 and re.search(r"night|evening", " ".join(texts), re.I):
        days = frozenset()  # one in the morning, or midnight, belongs to the next day
    travel = bool(_TRAVEL.search(first)) and not calendar and not reminder
    if all_day or travel and not (start and end):
        start = end = frozenset()
    if not end and length and start:
        end = frozenset((t + length) % 1440 for t in start)
        if any(t + length >= 1440 for t in start):
            end = frozenset()
    return Wish(days, last, start, end, timeless, bool(last), travel, all_day, reminder)


def _between(start: frozenset[int], end: frozenset[int]) -> int | None:
    if len(start) == len(end) == 1 and min(end) > min(start):
        return min(end) - min(start)
    return None


def _likely(times: frozenset[int]) -> frozenset[int]:
    """ "At three" is hardly ever meant for the night."""
    late = max(times, default=0)
    return frozenset({late}) if len(times) == 2 and 780 <= late < 1140 and min(times) == late - 720 else times


def _show(times: frozenset[int]) -> str:
    if len(sure := _likely(times)) == 1:
        t = min(sure)
        return f"{t // 60:02}:{t % 60:02} ({(t // 60 - 1) % 12 + 1}:{t % 60:02} {'PM' if t >= 720 else 'AM'})"
    return " or ".join(f"{t // 60:02}:{t % 60:02}" for t in sorted(times))


_LOOKS_BACK = re.compile(r"\b(last|ago|yesterday|was|were|did|had|went|took|sent|paid|bought|spent|happened|born|"
                         r"e-?mails?|messages|photos?|pictures|receipts?|invoices?|statements?|transactions|history|"
                         r"files?|documents?|orders?|expenses?|payments?|mileage|timesheet|log|sales|"
                         r"birth ?date|dob|passport|licen[cs]e|expir\w+)\b", re.I)


_MESSAGE = re.compile(
    r"(^|[.!?,;:]\s+|\b(and|then|please|you|to)\s+)(tell|text|message|e-?mail|post|reply|respond|answer|type|"
    r"write|comment|"
    r"send [^.!?]{0,30}\b(message|text|note|e-?mail|reply)|dm|ping|let \w+ know|leave (a|the|"
    r"my) (\w+ )?(review|comment|note|message))\b", re.I)


def _for_the_screen(text: str) -> str:
    """The words without what is only to be passed on: "tell Maya the delivery is at four" is sent as it was said."""
    if m := re.search(r"\b(saying|says?|that reads|reading)\b", text, re.I):
        text = text[:m.start()]
    m = _MESSAGE.search(text)
    return text[:m.start(3)] if m and not _CALENDAR.search(text) else text


def facts(words: str, now: datetime) -> str:
    """What the days and times in the user's words come to, without a view of what each of them is for."""
    today = now.date()
    text, found = _plain(_for_the_screen(" ".join(words.split())), today)
    if len(text) > 800:
        return ""
    known = [f'"{said}" is {d.isoformat()} ({d:%A})' for said, d in found]
    back, spots, plain = _LOOKS_BACK.search(text), list(_DATE.finditer(text)), bool(found)
    for m in spots:
        plain = plain or not (m["iso"] or m["y1"] or m["y2"])
        near = any(o is not m and not o["wd"] and not o["rel"] and (
            abs(o.start() - m.end()) < 8 or abs(m.start() - o.end()) < 8) for o in spots)
        if m["iso"] or m["y1"] or m["y2"] or m["s"] or back and not m["rel"] or m["wd"] and near or re.fullmatch(
                r"today|tonight|this \w+", m["rel"] or "", re.I) or _NAME_OF_DAY.search(text[:m.start()]):
            continue
        since = today
        if m["nth"]:  # "from January 25 until the 28th"
            since = max((min(_day(o, today) or {today}) for o in spots if o.start() < m.start() and (
                o["m1"] or o["m2"] or o["iso"])), default=today)
        if days := sorted(d for d in _day(m, max(since, today)) if d >= today or m["m1"] or m["m2"]):
            said = " or ".join(f"{d.isoformat()} ({d:%A})" for d in days[-1 if days[0] == today and m["wd"] else 0:])
            known.append(f'"{m[0]}" is {said}')
    seen = _bare_clocks(text, today)
    clocks = [m for m in _CLOCK.finditer(text) if not m["word"] and (
        m.start() in seen or not m["bare"] and m["colon"] != ".")]
    for i, m in enumerate(clocks):
        if _EXACT.fullmatch(m[0]) or (
                (m["mins"] or "").lower() in ("five", "ten") and m["side"].lower() in ("to", "till") and not re.search(
                    r"\b(at|till|until|by|starts?|starting|past|to)\s*$", text[:m.start()], re.I)):
            continue
        times, stop = _clock(m), m.end()
        if i + 1 < len(clocks) and _JOIN.fullmatch(text[stop:clocks[i + 1].start()]):
            stop = clocks[i + 1].end()  # "quarter past three to quarter to five in the afternoon"
        if part := _PART.match(text[stop:].lstrip(" ,")):
            times = _on_half(times, part[1]) or times
        known.append(f'"{m[0]}" is ' + " or ".join(f"{t // 60:02}:{t % 60:02}" for t in sorted(times)))
    if not known and not plain:
        return ""
    return f"Today is {now:%A}, {now:%B} {now.day}, {now.year}." + (
        f" In the user's words, {', '.join(dict.fromkeys(known))}." if known else "")


def _bare_clocks(text: str, today: date) -> set[int]:
    """Where "at eight" and "nine to five" are, if all of the times in the text are clear."""
    spots: list[tuple[re.Match, bool]] = []
    text = _COUNTS.sub(lambda m: "§" * len(m[0]), text)
    dates = _dates(text, today)
    return {m.start() for m, _ in spots} if dates and _said(_length(dates[2])[1], spots) else set()


def this_year(words: str, now: datetime, step: dict, e: Element | None) -> dict:
    """The step with the coming "January 23rd" when it would fill in one that has passed."""
    if step["do"] != "fill" or e is None or _LOOKS_BACK.search(words) or re.search(r"birth|born|issue", e.label, re.I):
        return step
    text, today = step.get("text", "").strip(), now.date()
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", text) or not (d := _read_date(text)) or d >= today:
        return step
    for m in _DATE.finditer(words):
        if (m["m1"] or m["m2"] or m["nth"]) and not (m["y1"] or m["y2"]):
            if d in _day(m, today):
                return step  # only just passed
            coming = [x for x in _day(m, today) if x >= today]
            if coming and (x := min(coming)).day == d.day and (m["nth"] or x.month == d.month):
                return {**step, "text": x.isoformat()}
    return step


_EXACT = re.compile(r"\b\d{1,2}(:\d\d)? ?[ap]\.?m\b|\b(noon|midday|midnight)\b|\b\d{1,2}:\d\d\b", re.I)


def hint(wish: Wish, now: datetime, words: str = "") -> str:
    """One line for the model, if there is anything that the user's own words do not say as clearly. Every other line
    in the prompt is one more thing to act on."""
    years = all(str(d.year) in words for d in wish.days | wish.last)
    times = not wish.start and not wish.end or _EXACT.search(words) and not _LENGTH.search(words)
    if not wish:
        return facts(words, now)
    if years and times:
        return ""
    parts = []
    if len(wish.days) == 1:
        d = min(wish.days)
        parts.append(f"{'first day' if wish.last else 'date'} {d.isoformat()} ({d:%A}, {d:%B} {d.day}, {d.year})")
    if len(wish.last) == 1:
        d = min(wish.last)
        parts.append(f"last day {d.isoformat()} ({d:%A}, {d:%B} {d.day}, {d.year})")
    if wish.start:
        parts.append(f"start {_show(wish.start)}")
    if wish.end:
        parts.append(f"end {_show(wish.end)}")
    today = f"Today is {now:%A}, {now:%B} {now.day}, {now.year}."
    return today + (f" The user means: {', '.join(parts)}." if parts else "")


# Fields -----------------------------------------------------------------------

_LIKE_DATE, _LIKE_TIME = "(like 2026-05-31)", "(like 14:30)"
# Only fields whose whole label is made of these words. Others may be for a birthday, a passport or a reminder.
_PLAIN_LABEL = re.compile(
    r"(\W|\b(start(s|ing)?|begin(s|ning)?|end(s|ing)?|from|to|until|till|finish(es)?|event|appointment|booking|meeting|"
    r"reservation|entry|collection|collect|shift|session|lesson|class|"
    r"remind(er)?|date|day|time|hour|when|on|at|of|the|your|new|preferred|select|choose|pick|a|"
    r"check[- ]?(in|out)|pick[- ]?up|drop[- ]?off|depart(ure|ing)?|arriv(al|e|ing)|return(ing)?|outbound|"
    r"inbound)\b)*", re.I)
_LENGTH_LABEL = re.compile(r"\W*((play|book|stay|reserve|meeting|event|booking) )?(for|length|duration|"
                           r"how long)\W*", re.I)
_STARTS = re.compile(r"\b(start(s|ing)?|from|begin(s|ning)?|check[- ]?in|arriv\w*|depart\w*|outbound|"
                     r"pick[- ]?up)\b", re.I)
_ENDS = re.compile(r"\b(end(s|ing)?|until|till|finish(es)?|check[- ]?out|return\w*|inbound|drop[- ]?off)\b|"
                   r"^\W*to\b|\bto\W*$", re.I)
_PART_LABEL = re.compile(r"\W*(?:(?:start(?:s|ing)?|begin(?:s|ning)?|from|end(?:s|ing)?|finish(?:es)?|until|to|on|at|"
                         r"shift|date|time)\W+)*(?:(?P<day>day)|(?P<month>month)|(?P<year>year)|(?P<hour>hours?)|"
                         r"(?P<minute>min(?:ute)?s?)|(?P<half>am\W+(or )?pm|am/pm|a\.m\.\W+(or )?p\.m\.))"
                         r"(?: (?:of the month|start|end))?\W*", re.I)
_CLOCK_VALUE = re.compile(
    r"\W*(\d{1,2}):(\d\d)(?::\d\d)?(?:\s*([ap])\.?m\.?)?\W*|\W*(\d{1,2})\s*([ap])\.?m\.?\W*", re.I)
_ON = re.compile(r"\W*(next|continue|proceed|review)\W*|"
                 r"\W*(save|book|reserve|confirm|schedule|submit|complete|finish|update|done|"
                 r"add|create|set|ok|okay|request)\b( [\w']+){0,3}\W*", re.I)


@dataclass(frozen=True)
class Field:
    e: Element
    kind: str  # date, time, length, or a part of one: day, month, year, hour, minute, half
    side: str  # start, end or ""


def _now(e: Element) -> tuple[str, list[str]]:
    value, _, rest = e.value.partition(" (options: ")
    return value.strip(), [o.strip() for o in rest.rstrip(")").split(",") if o.strip()] if rest else []


def _read_time(text: str) -> int | None:
    m = _CLOCK_VALUE.fullmatch(text)
    if not m:
        return None
    hour, minute, half = int(m[1] or m[4]), int(m[2] or 0), m[3] or m[5]
    if hour > (12 if half else 23) or minute > 59 or half and not hour:
        return None
    return min(_times(hour, minute, half)) if half or hour > 12 or not hour else hour * 60 + minute


def _read_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        pass
    m = _DATE.fullmatch(re.sub(rf"^\W*({_DAY}|mon|tue|wed|thu|fri|sat|sun)\W+", "", text.strip(), flags=re.I))
    return min(_day(m, date.today())) if m and (m["y1"] or m["y2"]) and _day(m, date.today()) else None


def _read_length(text: str) -> int | None:
    m = _LENGTH.fullmatch(text.strip())
    return _length(m[0])[0] if m else None


_LIMITS = {"day": (1, 31), "month": (1, 12), "year": (2000, 2100), "hour": (0, 23), "minute": (0, 59), "half": (0, 1)}


def _read_part(kind: str, text: str) -> int | None:
    text = text.strip().lower()
    if kind == "half":
        return {"a": 0, "p": 1}.get(text[:1]) if re.fullmatch(r"[ap]\.?m\.?", text) else None
    if kind == "month" and text[:3].isalpha():
        return next((i for i, m in enumerate(_MONTHS, 1) if len(text) > 2 and m.startswith(text)), None)
    low, high = _LIMITS[kind]
    return int(text) if text.isdigit() and low <= int(text) <= high else None


def _field(e: Element) -> Field | None:
    if not (e.editable or e.role in ("dropdown", "popup")):
        return None
    value, options = _now(e)
    if (m := _PART_LABEL.fullmatch(e.label)) and e.role in ("dropdown", "popup"):
        kind = next(k for k in _LIMITS if m[k])
        if sum(_read_part(kind, o) is not None for o in [value, *options]) > 1 or _read_part(kind, value) is not None:
            a, b = bool(_STARTS.search(e.label)), bool(_ENDS.search(e.label))
            return None if a and b else Field(e, kind, "start" if a else "end" if b else "")
    label = e.label.replace(_LIKE_DATE, "").replace(_LIKE_TIME, "")
    label = re.sub(r"^\W*\d{1,2}[.)]\s+", "", label).strip()  # "4. Until"
    if e.role in ("dropdown", "popup") and _LENGTH_LABEL.fullmatch(label) and _read_length(value) is not None:
        return Field(e, "length", "")
    if not label or not _PLAIN_LABEL.fullmatch(label):
        return None
    if _LIKE_DATE in e.label or _read_date(value) or not value and re.search(r"\bdate\b", label, re.I):
        kind = "date"
    elif _LIKE_TIME in e.label or _read_time(value) is not None:
        kind = "time"
    else:
        return None
    a, b = bool(_STARTS.search(label)), bool(_ENDS.search(label))
    return None if a and b else Field(e, kind, "start" if a else "end" if b else "")


def fields(obs: Observation) -> dict[tuple[str, str], Field]:
    """The date and time fields of the one form on screen. Two of the same sort cannot be told apart."""
    found: dict[tuple[str, str], Field] = {}
    twice = set()
    stay = any(re.search(r"\barriv", e.label, re.I) and _field(e) for e in obs.elements)
    for e in obs.elements:
        if e.enabled and (f := _field(e)):
            if stay and re.search(r"\bdepart", e.label, re.I):
                f = Field(e, f.kind, "end")
            key = f.kind, f.side
            twice |= {key} & set(found)
            found[key] = f
    found = {k: f for k, f in found.items() if k not in twice}
    for side in ("start", "end", ""):  # "Hours" and "Minutes" beside a time say how long
        hour, minute = found.get(("hour", side)), found.get(("minute", side))
        long = hour and max((_read_part("hour", o) or 0 for o in _now(hour.e)[1]), default=0) < 10
        if long or minute and (not hour or "60" in _now(minute.e)[1]) or (
                {("time", side), ("time", "start")} & set(found)):
            found = {k: f for k, f in found.items() if k not in (("hour", side), ("minute", side), ("half", side))}
    for kind in ("date", "time"):  # a "Date" next to "From" and "To": one of them is a filter
        if (kind, "") in found and ((kind, "start") in found or kind == "date" and (kind, "end") in found):
            found = {k: f for k, f in found.items() if k[0] != kind}
    if any(re.fullmatch(r"[ap]\.?m\.?", x.strip(), re.I) for e in obs.elements if e.interactive
           for x in (e.label, _now(e)[0])):  # the half of the day is chosen elsewhere
        found = {k: f for k, f in found.items() if k[0] != "time" or _LIKE_TIME in f.e.label}
    return found


def _wanted(wish: Wish, f: Field, form: dict) -> frozenset:
    """What the field may say. Empty for no opinion."""
    if re.search(r"\bremind", f.e.label, re.I) and not wish.reminder or re.search(
            r"\b(pick|drop)[- ]?(up|off)", f.e.label, re.I) and not wish.travel:
        return frozenset()  # the dog is dropped off first, a car is picked up first
    if f.kind == "date":
        if f.side == "end":
            return wish.last or (wish.days if _between(wish.start, wish.end) and not wish.travel else frozenset())
        return wish.days if f.side == "start" or not wish.ranged else frozenset()
    if f.kind == "time":
        return wish.end if f.side == "end" else wish.start
    if f.kind in ("day", "month", "year"):
        days = wish.days if f.side or not wish.ranged else frozenset()
        if f.side == "end":
            days = wish.last or (wish.days if _between(wish.start, wish.end) else frozenset())
        return frozenset(getattr(d, f.kind) for d in days) if len(days) == 1 else frozenset()
    if f.kind in ("hour", "minute", "half"):
        times = wish.end if f.side == "end" else wish.start
        half = form.get(("half", f.side)) or form.get(("half", ""))
        if f.kind == "hour" and half:
            return frozenset((t // 60 - 1) % 12 + 1 for t in times)
        times = _likely(times)
        if f.kind == "half" or f.kind == "hour" and any(
                (_read_part("hour", o) or 0) > 12 or o in ("0", "00") for o in _now(f.e)[1]):
            return frozenset({min(times) // (720 if f.kind == "half" else 60)}) if len(times) == 1 else frozenset()
        return frozenset(t % 60 for t in times) if f.kind == "minute" else frozenset()
    n = _between(wish.start, wish.end)
    return frozenset({n}) if n and ("time", "end") not in form else frozenset()


def _reading(f: Field, value: str):
    if f.kind in _LIMITS:
        return _read_part(f.kind, value)
    return {"date": _read_date, "time": _read_time, "length": _read_length}[f.kind](value)


def _fits(f: Field, value: str, want: frozenset) -> bool:
    t = _reading(f, value)
    if f.kind == "time" and t is not None and 60 <= t < 780 and _LIKE_TIME not in f.e.label and not re.search(
            r"[ap]\.?m", value, re.I) and all(60 <= (_read_time(o) or 60 * (o != "00:00")) < 780 for o in _now(f.e)[1]):
        return bool({t, (t + 720) % 1440} & want)  # a twelve-hour clock that does not say which half
    return t in want


def _text(f: Field, want: frozenset) -> str | None:
    """The one text that puts a wanted value in the field, or None when that is not known."""
    value, options = _now(f.e)
    if f.kind == "time" and not value:
        want = _likely(want)
    if f.e.role in ("dropdown", "popup"):
        fit = {o for o in [value, *options] if _fits(f, o, want)}
        if fit or not _cut_short(f, options) or len(want) != 1:
            return fit.pop() if len(fit) == 1 else None
        t = min(want)
        if f.kind in _LIMITS:
            if f.kind == "month" and options[0][:3].isalpha():
                name = _MONTHS[t - 1].capitalize()
                return name[:3] if all(len(o) == 3 for o in options) else name
            return f"{t:02}" if any(re.fullmatch(r"0\d", o) for o in options) else str(t)
        if f.kind != "time" or t % 60 not in {(_read_time(o) or 0) % 60 for o in options}:
            return None
    elif len(want) != 1:
        return None
    if f.kind == "date":
        d = min(want)
        if _LIKE_DATE in f.e.label or re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            return d.isoformat()
        return f"{d:%b} {d.day}, {d.year}" if re.fullmatch(r"[A-Z][a-z]{2} \d{1,2}, \d{4}", value) else None
    if f.kind != "time":
        return None
    t = min(want)
    if _LIKE_TIME in f.e.label or re.fullmatch(r"\d\d:\d\d", value) and (options or t >= 0 and int(value[:2]) > 12):
        return f"{t // 60:02}:{t % 60:02}"
    if m := re.fullmatch(r"\d{1,2}:\d\d( ?)([AaPp][Mm])", value):
        half = "pm" if t >= 720 else "am"
        return f"{(t // 60 - 1) % 12 + 1}:{t % 60:02}{m[1]}{half.upper() if m[2].isupper() else half}"
    return None


def _cut_short(f: Field, options: list[str]) -> bool:
    """Whether a list of times goes on after what is shown of it: twelve entries are, at most."""
    return f.kind != "length" and len(options) >= 12


def corrected(wish: Wish, step: dict, e: Element | None, obs: Observation) -> dict:
    """The step with the date or time that was asked for, if it would fill in another one."""
    if step["do"] != "fill" or e is None or not wish:
        return step
    form = fields(obs)
    f = next((f for f in form.values() if f.e is e), None)
    if f is None or not (want := _wanted(wish, f, form)) or _fits(f, step.get("text", ""), want):
        return step
    text = _text(f, want)
    return step if text is None else {**step, "text": text}


def moves_on(step: dict, e: Element | None, obs: Observation | None) -> bool:
    """Whether this would save the form or go on to the next page."""
    if step["do"] == "key":
        if step.get("text", "").lower().split("+")[-1] not in ("return", "enter"):
            return False
        e = obs.focused if obs else None
        return e is None or e.role not in ("button", "link") or moves_on({"do": "click"}, e, obs)
    if e is not None and re.fullmatch(r"\W*next\W*", e.label, re.I) and obs and any(
            re.match(r"\W*(prev|previous)\b", o.label, re.I) for o in obs.elements if o.interactive):
        return False  # to the next month
    return (step["do"] in ("click", "double_click") and e is not None and e.role in ("button", "link", "menuitem")
            and bool(plans.MAKES.match(e.label) or _ON.fullmatch(e.label)))


def _slot(label: str) -> tuple[str, int] | None:
    """A button for one time, such as "Court 3, 9:00 AM, free": its label without the time, and the time."""
    found = [m for m in re.finditer(r"\b\d{1,2}(:\d\d)?\s?[ap]\.?m\b\.?|\b\d{1,2}:\d\d\b", label, re.I)]
    if len(found) != 1 or (t := _read_time(found[0][0])) is None:
        return None
    return label[:found[0].start()] + "#" + label[found[0].end():], t


def _offered(f: Field, want: frozenset) -> bool:
    """Whether the field can be set to what is wanted, as far as anyone knows."""
    _, options = _now(f.e)
    if f.kind == "time" and _cut_short(f, options):
        steps = {(_read_time(o) or 0) % 60 for o in options}
        return any(t % 60 in steps for t in want)
    return not options or _cut_short(f, options) or any(_fits(f, o, want) for o in options)


def _right_slot(wish: Wish, e: Element | None, obs: Observation, used: set[str] = frozenset()) -> Element | None:
    """The button to press instead of `e`, which is the same but for another time."""
    if not wish.start or e is None or e.role not in ("button", "radio", "link", "tab") or not (mine := _slot(e.label)):
        return None
    if mine[1] in wish.start or mine[1] in wish.end and ("time", "end") not in fields(obs):
        return None
    like = [(o, s[1]) for o in obs.elements if o.role == e.role and (s := _slot(o.label)) and s[0] == mine[0]]
    times = [t for _, t in like]
    if times != sorted(set(times)):
        return None  # several days or rooms, one list after the other
    fit = [o for o, t in like if o.enabled and t in wish.start]
    if fit and fit[0].label in used and wish.end and any(a < mine[1] < b for a in wish.start for b in wish.end):
        return None  # one of several in a row
    if len(fit) != 1 or fit[0].label in used and not wish.end and (
            mine[1] > max(wish.start & set(times)) or mine[1] < 360):
        return None  # the start was chosen, so a later time is the end
    a, b = sorted((obs.elements.index(e), obs.elements.index(fit[0])))
    between = obs.elements[a:b]
    return None if any(o.role in ("text", "heading") and _DATE.search(o.label) for o in between) else fit[0]


def _label_day(e: Element) -> date | None:
    return _read_date(re.sub(r"\W+(today|available|free|not selected)\W*$", "", e.label, flags=re.I))


def _wrong_day(wish: Wish, e: Element | None, obs: Observation, used: set[str] = frozenset()) -> date | None:
    """The day of a button in a month on screen that is not a day that was asked for."""
    if not wish.days or wish.ranged or wish.travel or e is None or e.role not in ("button", "gridcell", "radio"):
        return None
    d = _label_day(e)
    if d is None or d in wish.days:
        return None  # one such button by itself opens the choice of a day
    if d > min(wish.days) and any(_label_day(o) in wish.days for o in obs.elements if o.label in used):
        return None  # the first day was chosen, so this may be the last one
    if d > min(wish.days) and any(
            f.kind == "date" and _read_date(_now(f.e)[0]) in wish.days for f in fields(obs).values()):
        return None
    return d if sum(o.role == e.role and _label_day(o) is not None for o in obs.elements) > 3 else None


def _bad(wish: Wish, obs: Observation) -> tuple[Field, frozenset] | None:
    """The first field with another day or time than the one asked for, and what it may say."""
    form = fields(obs) if wish else {}
    for f in form.values():
        want = _wanted(wish, f, form)
        value, _ = _now(f.e)
        if (f.kind, f.side) == ("date", "end"):
            if not value:
                continue  # it may be for something else, such as how long to repeat it
            back = re.search(r"\b(check|return|drop|inbound)", f.e.label, re.I)  # that is another day for certain
            if not (want or back or wish.travel) and len(wish.days) == 1 and (
                    d := _read_date(value)) and d < min(wish.days):
                want = wish.days
        if want and not (value and _reading(f, value) is None) and not _fits(f, value, want) and _offered(f, want):
            return f, want
    return None


def wrong(wish: Wish, obs: Observation) -> str | None:
    """What is wrong with the form, in words for the model."""
    if not (bad := _bad(wish, obs)):
        return None
    f, want = bad
    text = "" if f.kind in _LIMITS else _text(f, want) or (
        " or ".join(sorted(d.isoformat() for d in want)) if f.kind == "date" else
                              _show(want) if f.kind == "time" else f"{min(want)} minutes")
    if f.kind in _LIMITS:
        text = _text(f, want) or " or ".join(str(x) for x in sorted(want))
    fill = "the right one" if " or " in text else text
    return (f'"{f.e.label or f.kind}" is {_now(f.e)[0] or "empty"}, but the user asked for {text}. '
            f"Fill in {fill} there first")


def repair(wish: Wish, step: dict, e: Element | None, obs: Observation) -> tuple[Element, str] | None:
    """The field that is wrong when this step would save or go on, and what belongs in it, if that is known."""
    bad = _bad(wish, obs) if wish and moves_on(step, e, obs) else None
    text = _text(*bad) if bad else None
    return (bad[0].e, text) if text else None


def misses(wish: Wish, e: Element | None, obs: Observation, used: set[str] = frozenset()) -> str | None:
    """Why this button is the wrong one: it is for another day or time."""
    if right := _right_slot(wish, e, obs, used):
        if right.label in used:
            return f'"{right.label}" is the time the user asked for, and it was pressed already. Go on from there'
        return f'that is not the time the user asked for. Press "{right.label}" instead'
    if d := _wrong_day(wish, e, obs, used):
        day = " or ".join(sorted(x.isoformat() for x in wish.days))
        return (f"that is {d.isoformat()}, but the user asked for {day}. If that day is not on screen, "
                "go to its month first")
    return None


def objection(wish: Wish, step: dict, e: Element | None, obs: Observation, used: set[str] = frozenset()) -> str | None:
    """Why a step has to wait: it saves or goes on with another day or time than the one asked for."""
    if not wish:
        return None
    if step["do"] in ("click", "double_click") and (problem := misses(wish, e, obs, used)):
        return problem
    return wrong(wish, obs) if moves_on(step, e, obs) else None


_SHOWN = re.compile(rf"\W*({_MONTH}) (20\d\d)\W*", re.I)


def _to_month(wish: Wish, e: Element, obs: Observation) -> bool:
    """Whether this leafs through the months towards the day that was asked for."""
    ahead = re.fullmatch(r"\W*(next|forward|later)( month)?\W*|\W*[›»>→]\W*", e.label, re.I)
    if not wish.days or not ahead and not re.fullmatch(
            r"\W*(prev|previous|back|earlier)( month)?\W*|\W*[‹«<←]\W*", e.label, re.I):
        return False
    shown = [(d.year, d.month) for o in obs.elements if (d := _label_day(o)) and o.role in ("button", "gridcell")]
    if len(shown) < 4:
        shown = [(int(m[2]), next(i for i, x in enumerate(_MONTHS, 1) if x.startswith(m[1].lower()[:3])))
                 for o in obs.elements if (m := _SHOWN.fullmatch(o.label))]
    d = min(wish.days)
    return bool(shown) and ((d.year, d.month) > max(shown) if ahead else (d.year, d.month) < min(shown))


def leafs(wish: Wish, step: dict, e: Element | None, obs: Observation) -> bool:
    return step["do"] == "click" and e is not None and bool(wish) and _to_month(wish, e, obs)


def helps(wish: Wish, step: dict, e: Element | None, obs: Observation) -> bool:
    """Whether the step puts a day or time in place that was asked for and is not there yet."""
    if not wish or e is None:
        return False
    if step["do"] in ("click", "double_click"):
        slot = _slot(e.label)
        if _to_month(wish, e, obs) or _label_day(e) in wish.days and e.role in ("button", "gridcell", "radio"):
            return True
        return bool(slot and wish.start and slot[1] in wish.start and any(
            o is not e and o.role == e.role and (s := _slot(o.label)) and s[0] == slot[0] for o in obs.elements))
    if step["do"] != "fill":
        return False
    form = fields(obs)
    f = next((f for f in form.values() if f.e is e), None)
    if f is None:
        return False
    new, value = _reading(f, step.get("text", "")), _now(e)[0]
    if want := _wanted(wish, f, form):
        return _fits(f, step.get("text", ""), want) and not _fits(f, value, want)
    # A form that wants an end, although the user only gave the start.
    return (f.kind, f.side) == ("time", "end") and bool(wish.start) and not value and new is not None \
        and new > min(wish.start)


def needs_time(wish: Wish, step: dict, e: Element | None, obs: Observation) -> bool:
    """Whether this step makes up a time that the user never gave, or saves an entry with one."""
    if not wish.timeless:
        return False
    form = fields(obs)
    if step["do"] == "fill":
        t = _read_time(step.get("text", ""))
        shown = " ".join(o.label for o in obs.elements if not o.interactive)
        if t is not None and re.search(rf"\b0?({t // 60}|{(t // 60 - 1) % 12 + 1}):{t % 60:02}\b", shown):
            return False  # it was read from the screen
        return any(f.e is e and (f.kind == "time" and t is not None or f.kind in ("hour", "minute"))
                   for f in form.values())
    if step["do"] == "click" and e is not None and e.role in ("button", "radio", "link") and _slot(e.label):
        return sum(_slot(o.label) is not None for o in obs.elements if o.role == e.role) > 1
    if e is not None and e.role in ("checkbox", "switch") and re.search(r"\ball[- ]day\b", e.label, re.I):
        return step["do"] == "click"
    return moves_on(step, e, obs) and any(f.kind in ("time", "hour") for f in form.values())


def taken(wish: Wish, step: dict, e: Element | None, before: Observation, after: Observation) -> bool:
    """Whether a form with the right day and time was accepted: it is gone, or it was emptied for the next entry."""
    if not wish or not moves_on(step, e, before) or e is not None and _ON.fullmatch(e.label) and re.match(
            r"\W*(next|continue|proceed|review)\b", e.label, re.I):
        return False
    form = fields(before)
    checked = any(_wanted(wish, f, form) for f in form.values())
    return checked and not _bad(wish, before) and (not fields(after) or _bad(wish, after) is not None)
