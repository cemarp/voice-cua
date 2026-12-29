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
    rf"(?P<side>past|after|to|before|of|till) )(?P<h1>{_H}|midnight|noon|midday)\b(?!:)(?: o.?clock\b)?{_HALF}?|"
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
_ENDING = re.compile(r"\b(until|till|til|(is |'s |it.?s )?(done|over|finished|finishes|finishing|ends|ending)"
                     r"( (by|at))?|end(ing|s)? (at|time( is| of)?|by))\s*$", re.I)
_JOIN = re.compile(r"\s*(?:to|till|til|until|through|[-–])\s*", re.I)
_PART = re.compile(r"\b(?:(?:in the|at|this|late in the) )?(morning|afternoon|evening|tonight|night)\b", re.I)
_NAMED_PART = re.compile(r"\b(night|evening|morning|afternoon) (shift|class|course|coffee|tea|meeting|run|"
                         r"swim|train|bus|"
                         r"flight|out|school|surgery|service)\b|\b(coffee|parents.?|games?|quiz|date|movie|"
                         r"film|girls.?|"
                         r"curry|opening|open|hen|stag|bonfire) (morning|night|evening)s?\b", re.I)
_LENGTH = re.compile(
    r"(?<![:.\d])\b(?:(?P<half>half[- ]?(?:an?[- ])?hour|half[- ]hour)|(?P<one>an|one)[- ]hour(?P<plus> and a half)?|"
    r"(?P<n>\d{1,3}|two|three|four|five|six|ten|fifteen|twenty(?:[- ]five)?|"
    r"thirty(?:[- ]five)?|forty(?:[- ]five)?|(?:fifty|sixty|seventy|eighty|ninety)(?:[- ]five)?)"
    r"(?P<nh> and a half)?[- ](?P<unit>minutes?|mins?|hours?)(?: (?:and )?(?P<extra>\d\d|fifteen|thirty|forty[- ]five) "
    r"min(?:ute)?s?| and a (?P<uh>half))?)\b", re.I)
_NOT_LENGTH = re.compile(r"\s*(before|earlier|early|ahead|in advance|notice|reminder|alert|later|from now|away|after|"
                         r"drive|walk|ride|journey|warning|to|past|longer|shorter|prior|buffer|break|gap|late|"
                         r"free|of travel|"
                         r"heads[- ]up|for (traffic|parking|travel))\b", re.I)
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
    r"(move|reschedule|postpone|push|shift|change|switch|swap|cancel|delete|remove|extend|lengthen|shorten|"
    r"bring(?! (it |them |her |him )?back)|"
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
                     r"check[- ]?(in|out)|return|stay|trip|nights|(one|a|1) night(?! (shift|class|out))|villa|"
                     r"apartment|cabin)\b", re.I)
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
                   r"plan|rent|hire|log an?|ask for|sign (me|us|him|her|them)|deliver)\b|"
                   r"^\W*((a|an|the|one|two|three|four|five|six|§|\w+.s) )?(tickets?|table|taxi|cab|court|"
                   r"tennis|padel|squash|"
                   r"zoom|lunch|dinner|breakfast|haircut|massage|meeting|appointment)\b(?![^.]* (is|was|are|"
                   r"were)\b)", re.I)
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
                     r"hair ?cut|massage|swim|\w+ with )(?! ?(it|them|her|him)\b)", re.I)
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
                    r"double|twin|nights|(one|a|1) night)\b", re.I)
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
    length: int | None = None  # in minutes

    def __bool__(self) -> bool:
        return bool(self.days or self.start or self.end or self.length)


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
        at = m["h1"].lower()
        found = frozenset({0 if at == "midnight" else 720}) if at in ("midnight", "noon", "midday") else _times(
            _number(at), 0, m["ap"])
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


_ARRIVES = re.compile(r"\b(arriv(es?|ing)|gets? (in|there)|getting (in|there)|lands?|landing)( at| by)?\s*$", re.I)
# "Book the 9:42 train", "sign me up for the 9 am class": one of several that are offered.
_ONE_OF = re.compile(r"\b(book|reserve|take|get|sign (me|us|him|her) up for|join|tickets? for)( me| us)?( on|"
                     r" onto| in)?( for)? "
                     r"the $", re.I)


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
        if _EXISTING.search(before) and not re.match(r" (slot|"
                                                     r"opening)\b", text[m.end():]) and not _ONE_OF.search(before):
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
    if len(found) == 2 and not any(ends) and _ARRIVES.search(text[:found[1][0].start()]):
        ends[1] = True  # "it leaves at five to eight and gets in at twenty past one"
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


# Lengths in other words: "three quarters of an hour", "an hour and a quarter", "1.5 hours", "two and a half hours".
_SPAN = re.compile(
    r"\b(?:(?P<three>three[- ]quarters of an hour)|(?P<quarter>(?:a )?quarter of an hour)|"
    r"(?P<couple>a couple of|couple of) hours|"
    r"(?P<n>an|one|two|three|four|five|1?\d) hours? and (?:(?P<q>a quarter)|(?P<tq>three quarters)|"
    r"(?P<m>\w+) minutes)|"
    r"(?P<w>one|two|three|four|five|1?\d)(?:(?P<dot>[.,]5)| ?(?P<frac>1/2|½)| and a half) hours?)(?!\w)|"
    r"(?P<only>½|1/2) (?:an )?hour\b", re.I)


def _minutes(m: re.Match) -> str:
    if m["three"] or m["quarter"] or m["couple"] or m["only"]:
        return f"{45 if m['three'] else 15 if m['quarter'] else 120 if m['couple'] else 30} minutes"
    if m["w"]:
        return f"{_number(m['w']) * 60 + 30} minutes"
    hours = 1 if m["n"].lower() == "an" else _number(m["n"])
    if m["m"] and not (m["m"].isdigit() or m["m"].lower() in _TENS or m["m"].lower() == "five"):
        return m[0]
    return f"{hours * 60 + (15 if m['q'] else 45 if m['tq'] else _number(m['m']))} minutes"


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
    text = _SPAN.sub(_minutes, text)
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


# What may stand between a weekday and its date.
_SAME_DAY = re.compile(r"(\W|\b(the|on|at|from|to|till|until|for|and|in|s|is|it|that|this|which|a|coming|"
                       r"morning|afternoon|"
                       r"evening|night|o.clock)\b)*", re.I)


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
    if re.search(r"[.!?;]\s", between) or _ASIDES.search(between):
        return None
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
            _CLOCK.search(between) and re.search(r"\b(until|till|to|through)\W*§*\W*(on )?(the )?$",
                                                 _CLOCK.sub(lambda m: "§" * len(m[0]), between), re.I) or re.search(
                r"\b(leav(e|ing)|back|home|check(ing)?[- ]out|return(ing)?)\b", between, re.I)):
        first = min(days[0])
        try:
            last = first.replace(day=int(re.match(r"\d+", b["nth"])[0])) if b["nth"] else min(
                d for d in _day(b, first) if d >= first)
        except ValueError:
            return None
        rest = re.sub(r"\b(until|till|to|through)\b(?=\W*§)|\b(leav(e|ing)|back|home|check(ing)?[- ]out|"
                      r"return(ing)?)\b",
                      "§", rest)
        return (days[0], frozenset({last}), rest) if last > first else None
    for x, y, d in ((a, b, days[1]), (b, a, days[0])):  # "Friday January 1st", "tomorrow, Monday"
        if x["wd"] and not x["s"]:
            if not _SAME_DAY.fullmatch(_length(_CLOCK.sub("§", between))[1]):
                return None  # "on Monday, prices go up on March 1st"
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
    unsure: bool = False  # there is a time in the words, but not clearly that of the entry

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


# The second, looser reading: one part of the request at a time.
_CHANGES = re.compile(_OTHER.pattern.split(r"|\b(moved")[0] + "|"
                      r"\b(moved|reschedul\w+|postpon\w+|pushed|cancell?ed|instead of|rather than|read me|"
                      r"what.s|what is|"
                      r"when.s|when is|look up|check (if|whether|what|when)|log my|show me|timer|alarm|"
                      r"longer|shorter|take \w+ off|can.t make|every|each|weekly|daily|monthly|(mon|tues|"
                      r"wednes|thurs|fri|satur|sun)days|"
                      r"transactions|receipts?|expenses?|invoices?|mileage|timesheet)\b", re.I)
# Moving or changing an entry that exists.
_ALTERS = re.compile(rf"^\W*(please )?play\b|\binstead\b|\b(put|push|move|shift)\b.{{1,40}}\bback (to|by|an?|"
                     rf"\d|{'|'.join(_HOURS)})\b|"
                     rf"\bget rid of|\bscrap\b|\bdrop (my|the|our)\b|(have|.ve) (already )?booked\b|"
                     rf"\bwant it (at|on)\b|"
                     rf"\bmake it (at|on|the|start|finish|end|later|earlier|for \w+ (people|of us)|{_DAY})\b|"
                     rf"\bmake (my|our|the) (?!(booking|reservation|appointment)\b)", re.I)
# A day that is worked out from another one, or a choice between two.
_RELATIVE = re.compile(r"\b(day|night|evening|morning|afternoon|week|weekend|days|nights|weeks) (before|"
                       r"earlier|later|prior|"
                       r"after(?! (tomorrow|next)))\b|\b(previous|following|the next) (day|night|evening|morning|"
                       r"afternoon|week)\b|\bthat " + _DAY + r"\b", re.I)
_SETTLED = re.compile(r"\b(wanted|agreed|settled|decided|suggested|offered|proposed|preferred)\b", re.I)
_ANOTHER = re.compile(r"^\W*((and|oh) )?(also|then|plus|after (that|this))\b(?!.*\b(it|that|this)\b)", re.I)
_SAME = re.compile(r"\b(add|put|book|make|create|schedule|enter|get|need|want|reserve|mark|arrange|set|have|"
                   r"note|log|save|"
                   r"hold|pop|stick|squeeze|fit)( \w+)? (it|that|this|them|me|us|one|him|her|a slot|a place|"
                   r"(an|the) appointment|the (booking|reservation))\b", re.I)
_LOOKS = re.compile(r"^\W*((please|can you|could you) )*(go to|open|find out|look|search|show|check|what|who|"
                    r"when|where|is|are|"
                    r"do|does|did|how)\b", re.I)
# What may stand beside a length that is the entry's own: "it's an hour", "forty minutes should do", "for 45 minutes".
_OF_LENGTH = re.compile(r"\b(it|its|that|this|they|he|she|we|i|you|s|is|ll|will|d|re|be|should|would|do|does|"
                        r"about|around|"
                        r"roughly|approximately|takes?|needs?|lasts?|runs?|goes|on|for|plenty|enough|fine|"
                        r"ideal|great|good|"
                        r"best|only|just|so|the|a|an|one|quick|long|max|tops|session|lesson|class|meeting|"
                        r"appointment|call|"
                        r"slot|visit|booking|court|please|thanks|ok|okay|probably|starting|starts?|begins?|at|"
                        r"from|and|to|"
                        r"want|like|have|make|half|x+|then|of|in|total|altogether|usually|normally|each|play|"
                        r"stay)\b", re.I)
_OTHERS_TIME = re.compile(r"^\W*((and|but|because|so|as|since) )*(((my|our|his|her|their|the|"
                          r"\w+.s)( \w+){1,3}?(.s| is| are| starts?| "
                          r"begins?| goes)|yoga is|school is|(we|i)(.re|.m| are| am) (going|off|flying|seeing|due)|"
                          r"(we|i)(.ve| have)( got)? (an?|the|my|our|tickets)) .*§|(we|i)(.ve| have)( got)? .*§)", re.I)
_OWN_EVENT = re.compile(r"\b(class|lesson|session|appointment|meeting|slot|booking|reservation|start|"
                        r"kick[- ]?off|pick[- ]?up|"
                        r"drop[- ]?off|collection|check[- ]?in|course|call|"
                        r"tour|visit)"
                        r"\b", re.I)

_INTO_PLAN = re.compile(r"\badd (it|this|that) to (the|my|our) ((\w+ )?(plan|planner|diary|calendar|schedule|agenda|"
                        r"timetable|rota))\b", re.I)
_BACKGROUND = re.compile(r"\b(expir\w+|runs? out|ran out|running out|due|deadline|dated|was|were|had|did|"
                         r"happened|took|met|"
                         r"saw|went|ran|came|worked|missed|attended|born|birth|since|ago|last|until then|used to|"
                         r"already|usually|normally|(i|we|he|she|they) ((?!need\b)\w+ed|spoke|left|got|made|won|lost|"
                         r"ate))\b", re.I)
_PARTS = re.compile(r"(?<!\b[ap]\.m)[.!?;]+\s+|,?\s+(?=(?:so|but|because)\b)|,\s+(?=(?:can|could|would|will|"
                    r"please)\b)", re.I)
_POINTS = re.compile(r"\b(add|put|pop|stick|book|block|mark|enter|note|get|schedule|log|need|want|pencil|jot|save|make|"
                     r"arrange|reserve|have|plan)( \w+)? (it|that|this|those|them|him|her|us in|me in)\b|"
                     r"\bbook (me|us) (on|onto|in for) (it|that|this)\b|\bnote of (it|that|this)\b|\b(can|"
                     r"could|should) (it|that|this) go (in|on|into|onto)\b|"
                     r"\bthe (booking|reservation|appointment)\b", re.I)
_POINTS_AT_IT = re.compile(r"\b(it|that|this|those|them)\b|\bthe (booking|reservation|appointment)\b", re.I)
_VAGUE = re.compile(r"\b(between|or|either|some ?time|any ?time|home|free|available|earliest|latest|not|"
                    r"no later|except|"
                    r"unless|before|after|late|close|closes|onwards)\b|\b(we.re|i.m|we are|i am) in\b", re.I)
_NOT_THEN = re.compile(r"\b(before|by|after|until|till|since|not|or|except|than|past)\s+(about |"
                       r"around )?(the )?$", re.I)
# "Monday after next", "the 5th in Feb": the date is not the one it seems to be.
_MORE_DATE = re.compile(rf"\b(after next|week after|weeks?|months?|fortnight|the following|(in|of) {_MONTH}|"
                        rf"weekend)\b", re.I)
_ODD_TIME = re.compile(rf"({_NUMBERS}|\b(minutes?|hours?)\b)[^§\w]*(\b(to|past|or|and|for|by|of|minutes|"
                       rf"hours) ?){{0,2}}§|"
                       rf"§[^§\w]*(\b(to|past|or|and|for|by|of) ?){{0,2}}({_NUMBERS})|\b(at|for|from|till|"
                       rf"until) {_H}\b|"
                       r"§ ?(\w+ \w+ time|\w+ time|utc|gmt|cet|[ecmp][sd]?t|cest|bst|ist|jst|eastern|central|pacific|"
                       r"mountain|onwards?|is|isn.t|was|does|doesn.t|won.t)\b", re.I)
_GOES = re.compile(r"\b(lands?|landing|departs?|leaves|arriv\w+|opens?|doors|closes?|shuts?|notify|allow)\b", re.I)
_NIGHTS = re.compile(rf"\b(an?|{'|'.join(_HOURS)}|\d\d?) (night|week)s?\b(?=\W|$)", re.I)
_SLEEPS = re.compile(r"\b(hotel|hostel|b&b|airbnb|guest ?house|campsite|cabin|cottage|villa|apartment|flat|lodge|room|"
                     r"stay\w*|tent|kennels?|cattery)\b", re.I)


def _side_lengths_out(text: str) -> str:
    """The text without the lengths of something else: "the drive takes 40 minutes", "I'll be 10 minutes late"."""
    out, text = [], re.sub(r"\bfor the hour\b", "for an hour", text, flags=re.I)
    for part in re.split(r"((?<!\b[ap]\.m)[.!?;]+\s+)", text):
        asks = _PUTS.search(part) and not re.match(r"\W*(they|he|she)\b", part, re.I)
        timed = _DATE.search(part) or _CLOCK.search(_length(part)[1])
        for clause in re.split(r"[,:]\s+|\s+and\s+", part):
            if _GETTING_THERE.match(clause):
                part = part.replace(clause, "x")
                continue
            rest = _length(clause)[1]
            if rest != clause and _NO_LENGTH.search(rest) or rest != clause and _ANOTHER.search(part):
                part = part.replace(clause, rest.replace("§", "x"))
                continue
            if asks and (clause == part or _PUTS.search(clause) or not re.match(r"\W*(i|we|you|he|she|they|"
                                                                                r"it)\b", clause, re.I)):
                continue
            if rest == clause or timed and re.search(r"\bfor (about |around )?§", rest):
                continue
            if re.search(r"[a-z]{2}", _OF_LENGTH.sub(" ", _BARE.sub(" ", _dates_out(rest))), re.I):
                part = part.replace(clause, rest.replace("§", "x"))
        out.append(part)
    return "".join(out)


# A sentence that takes something back: "No, Saturday", "Sorry, 8 pm", "Actually Saturday is better".
_TAKES_BACK = re.compile(r"^\W*(no|nope|sorry|actually|wait|hang on|hold on|oh|oops|hmm|um+|uh|er+|ah|well|"
                         r"i mean|i meant|"
                         r"scratch that|rather|make (that|it)|or|correction|my mistake|my bad|apologies|pardon|"
                         r"(on )?(second thoughts?|reflection)|let.?s say)\b|\b(is|would be|.d be|"
                         r"works) better\b", re.I)
_GETTING_THERE = re.compile(r"\W*(the|my|our) (drive|walk|journey|ride|commute|trip)\b.*\b(minutes?|hours?)\b", re.I)
_BARE = re.compile("§+")
# A price for it, or a length that is turned down.
_NO_LENGTH = re.compile(r"[£$€]|\b(pounds?|dollars?|euros?|quid|costs?|charges?|per|only (get|have)|been)\b|"
                        r"(?<!at )(?<![:.\d])\b\d+ for §|§ for \d|\b(the|my|our) (drive|walk|journey|ride|"
                        r"commute|trip)\b|"
                        r"\b(don.t|doesn.t|won.t|not|never|no)\b[^§]*§", re.I)


def _others_time(part: str, asking: str, day: bool = False) -> bool:
    """Whether a remark tells the time of something else: "Get me a haircut on Friday. My interview is at 3 pm"."""
    if _PUTS.search(part.split("§")[0]) and not re.match(r"\W*(i|"
                                                         r"we)\b", part, re.I) or not (m := _OTHERS_TIME.match(part)):
        return False
    about = m[0].split("§")[0]
    if _OWN_EVENT.search(about) or day and re.match(r"\W*(i|we)\b", about, re.I):
        return False
    known = set(re.findall(r"[a-z]{4,}", asking.lower()))
    return not known & {w for w in re.findall(r"[a-z]{4,}", about.lower()) if w not in ("starts", "going", "have")}


# Where somebody or something else begins after a comma: "..., there's a strike on Monday".
_ASIDES = re.compile(r",\s+(?=(?:(?:i|we|you|he|she|they|it|there|that)\b|(?:my|our|his|her|their|"
                     r"the)(?: \w+){1,3} (?:is|are|has|"
                     r"starts?|gets?|goes|lands?|comes?)\b|(?:my|our|his|her|their|"
                     r"the(?! one))(?: \w+){1,3}(?:.s| \w+s)\b|"
                     r"\w+(?: is| has| can| can.t| will| won.t| works)\b)(?! ?(?:§|please)))|\s+(?=(?:because|"
                     r"since|as (?:i|"
                     r"we|my|our|the))\b)", re.I)
# How a remark about the entry itself begins: "It's at 3", "from nine till ten", "Ninety minutes, please".
_ITSELF = re.compile(rf"^\W*(?:(?:and|so|but|ok|okay|say|maybe|please|ideally|preferably) )*(?:§|\d|{_H}\b|"
                     r"(?:at|from|around|about|for|between|till|until|by|starting|starts?|it|that|this|which|"
                     r"he|she|they|there.s one|"
                     r"(?:i|we)(?:.d| would) (?:like|love|prefer)|(?:i|we) (?:want|need)|make it|noon|midday|"
                     r"midnight|quarter|half|"
                     r"morning|afternoon|evening|call (?:it|her|him))\b)", re.I)


# All that such a remark may say besides the day, the time and the length.
_SAID_OF_IT = re.compile(r"(\W|\b(and|so|but|ok|okay|say|maybe|please|ideally|preferably|thanks|at|from|to|"
                         r"around|about|"
                         r"for|between|till|until|by|starting|starts?|begins?|it|that|this|which|he|she|they|there|one|"
                         r"s|d|ll|re|is|are|will|would|should|be|i|we|like|love|prefer|want|need|needs|lasts?|"
                         r"takes?|runs?|"
                         r"goes|make|call|her|him|them|in|on|the|morning|afternoon|evening|night|fine|good|"
                         r"great|perfect|ideal|"
                         r"best|works|if|possible|sharp|o.clock|first thing|long|as usual|me|us|you|can|all|"
                         r"both|a|enough|here|works?|do|let|"
                         r"finish(es)?|ends?|then|just|exactly|half|only|back|up|of|with)\b)*", re.I)
# A day that is out of the question.
_BLOCKED = re.compile(r"\b(away|busy|can.?t|cannot|off|flying|fly|working|out|full|fully|booked|but|not|n.t|"
                   r"except|no|never|"
                   r"abroad|travell?ing|closed)\b", re.I)


def _of_itself(part: str) -> bool:
    """Whether a remark is about the entry and nothing else: "It's at 3", not "At 3 I have to pick up the kids"."""
    bare = _length(_dates_out(part))[1]
    if _CLOCK.search(bare) and (said := _said(bare)):
        bare = said[2]
    opens = _ITSELF.search(_dates_out(part)) or re.match(r"\W*let.s\b", part, re.I)
    return bool(opens and _SAID_OF_IT.fullmatch(bare))


# "The class", "kick-off", and nothing more: not "the next class" or "the call with Bob".
_THE_ENTRY = re.compile(r"\W*(?:(?:and|but|so) )?(?:(?:the|this|that) )?((?:kick|pick|drop|check)[- ]?(?:off|"
                        r"up|in)|\w+)(?:.s)?"
                        r"(?= )", re.I)


def _of_the_entry(part: str, asking: str) -> bool:
    """Whether a remark names the entry and then says nothing else: "The class starts at nine", after "Add yoga"."""
    if _DATE.search(part) or not (told := _THE_ENTRY.match(part)):
        return False
    noun = told[1].lower()
    known = _OWN_EVENT.fullmatch(noun) or len(noun) > 3 and noun in re.findall(r"[a-z]+", asking.lower())
    return bool(known and _of_itself("it " + part[told.end():].strip()))


_NEW_ONE = re.compile(r"\W*(?:(?:please|add|create|make|put in|a|new|calendar|another) )*(?:event|entry|appointment|"
                      r"booking|meeting|reminder)\W*", re.I)
_THEIR_WISH = re.compile(r"(?<!\bi )(?<!\bwe )(?<!\bll )\b(want|need)\b", re.I)  # "the kids want to play"
_MUST = re.compile(r"\b(i|we)(.ve| have| need| want)( got)? to (?!be there|start|go at|come)", re.I)


def _by_parts(text: str, today: date, whole: str) -> _Read | None:
    """The day and time when only some of the words are about them. The part that asks for the entry decides. What it
    does not say comes from the part that a later "add that" points back at, or from a remark about the entry itself."""
    text = _NAMED_PART.sub(lambda m: "x" * len(m[0]), _plain(text, today)[0])
    text = _ALL_DAY.sub(lambda m: "§" * len(m[0]), _COUNTS.sub(lambda m: "§" * len(m[0]), text))
    parts = [q for p in _PARTS.split(text) if p for q in _ASIDES.split(p) if q]
    if not any(_PUTS.search(p) or _POINTS.search(p) for p in parts) or _LOOKS.search(text) or (
            _RELATIVE.search(whole) or _SETTLED.search(whole)):
        return None
    clocked = {p for p in parts if _CLOCK.search(p) and _said(_length(_dates_out(p))[1]) not in (
        None, (frozenset(), frozenset(), _length(_dates_out(p))[1]))}
    timed = [p for p in parts if _DATE.search(p) or p in clocked]
    asks = [p for p in parts if _PUTS.search(_THEIR_WISH.sub(" ", p)) and not _POINTS.search(p)
            and not re.match(r"\W*(they|he|she|"
                                                                                           r"it)\b", p, re.I)]
    if len([p for p in timed if p in asks and not _SAME.search(p)]) > 1 or any(_ANOTHER.search(p) for p in timed):
        return None  # two entries
    if any(m["nth"] and any(re.search(rf"\b{_MONTH}\b", q, re.I) for q in parts if q != p) and not re.search(
            rf"\b{_MONTH}\b", p, re.I) for p in parts for m in _DATE.finditer(p)):
        return None  # "in March ... the 14th"
    kept = [p for p in parts if not _BACKGROUND.search(p)]
    if any(p in asks and p not in kept for p in timed):
        return None  # "the haircut I had on December 3rd"
    points = max((i for i, p in enumerate(parts) if _POINTS.search(p)), default=-1)
    if points < 0 and _POINTS.search(whole):  # "can you make a note of that"
        points = len(parts)
    exactly = points >= len(parts) or points >= 0 and _POINTS_AT_IT.search(parts[points])  # not just "book me in"
    asking = " ".join(asks)
    if points < 0 and _NEW_ONE.fullmatch(asking):  # "New event. Lunch with Bo, Tuesday at one"
        points, exactly = len(parts), True
    dated = [p for p in kept if _DATE.search(p)]
    if not (named := [p for p in dated if p in asks]):
        named = [p for p in dated if not _BLOCKED.search(p) and (
            parts.index(p) <= points or not asking or _of_itself(p)
            or re.search(r"\bthat (morning|afternoon|evening|night|day)\b", asking, re.I))]
    dated = named
    if len(dated) != 1 or (dates := _dates(dated[0], today)) is None:
        return None
    day = dated[0]
    if any(re.search(r"\b(or|either)\b", day, re.I) or _NOT_THEN.search(day[:m.start()])
           for m in _DATE.finditer(day) if not _JOINED_DAYS.search(day)):
        return None
    if _MORE_DATE.search(_NIGHTS.sub("§", _dates_out(day))):
        return None
    days, last = dates[0], dates[1]
    nights = [m for p in kept if p == day or p in asks or _of_itself(p) for m in _NIGHTS.finditer(p)
              if _SLEEPS.search(whole)]
    if len(nights) == 1 and len(days) == 1 and not last:
        n = nights[0][1].lower()
        n = 1 if n in ("a", "an") else _number(n)
        last = frozenset({min(days) + timedelta(days=n * (7 if nights[0][2].lower() == "week" else 1))})

    def own(p: str) -> bool:
        if p == day or p in asks or _POINTS.search(p) or parts.index(p) <= points and exactly or _of_itself(p):
            return True
        return bool(asking and _of_the_entry(p, asking))

    chosen = [p for p in kept if p in clocked and p in asks] or [p for p in kept if p in clocked and p == day] or [
        p for p in kept if p in clocked]
    clear, unsure = [], False
    for p in kept:
        bare = _length(_dates_out(p))[1]
        spots: list = []
        clocks = _said(bare, spots) if _CLOCK.search(bare) else (frozenset(), frozenset(), bare)
        if clocks and not spots:
            if own(p) and (p == day or p in asks or _length(p)[0]):
                clear.append(p)
            unsure = unsure or bool(re.search(rf"\b(at|for|from) {_H}\b(?! ?(-|{_MONTH}))|\b(at|from|until|"
                                              rf"till) ({_NUMBERS})|"
                                              rf"\d ?[-–] ?\d|^\W*((around|about|say|maybe) )?{_H}\b", bare, re.I))
        elif clocks is None or _ODD_TIME.search(clocks[2]):
            unsure = True
        elif p in chosen:
            begin = _PUTS.search(bare[:spots[0][0].start()])
            about = _BY_ITSELF.sub(" ", clocks[2][begin.end() if begin else 0:spots[-1][0].end()])
            told = p != day and p not in asks and parts.index(p) > points and not _of_itself(p)
            if own(p) and not _VAGUE.search(clocks[2]) and not _MUST.search(clocks[2]) and (
                    parts.index(p) <= points or told or not (_ELSEWHERE.search(about) or _GOES.search(about))):
                clear.append(p)
                continue
            unsure = True
    rest = _dates_out(" . ".join(clear))
    length, rest = _length(rest)
    times = _said(rest)
    if times is None or unsure and (times[0] or times[1]):
        times, length, unsure = (frozenset(), frozenset(), rest), None, True
    return _Read(days, last, times[0], times[1], length, times[2], unsure)


# "..., starts 19:30": what the entry does.
_BY_ITSELF = re.compile(_ABOUT_IT.pattern + r"|\b(it|that|which|and) (departs?|leaves|lands|arrives|"
                                            r"gets in)( at)? (?=§)|[,;] ?(starts?|starting|begins?|beginning|"
                                            r"kick[- ]?off|from|at)( is| at| from)* (?=§)",
                        re.I)
_JOINED_DAYS = re.compile(r"§\W*(to|till|until|through|[-–])\W*§", re.I)


def _dates_out(text: str) -> str:
    for m in list(_DATE.finditer(text)):
        if not _PART.fullmatch(m["rel"] or ""):
            text = _blank(text, m)
    return text


def _strictly(whole: str, first: str, today: date) -> _Read | None:
    """The day and time when every word about them is accounted for."""
    if _OTHER.search(whole) or (got := _read(first, today)) is None or not _accounted(got.rest):
        return None
    if any("§" in part and _ELSEWHERE.search(part) for part in _CLAUSE.split(_ABOUT_IT.sub(" ", got.rest))) or (
            _SECOND.search(got.rest)):
        return None
    said = [p for p in re.split(r"(?<!\b[ap]\.m)[.!?;]+\s+", got.rest) if "§" in p]
    if said and _PUTS.search(said[0]) and any(_others_time(p, said[0]) for p in said[1:]):
        return None
    parts = " ".join(p for p in re.split(r"[.!?;,]+(?=\s|$)", got.rest) if "§" in p)
    asks = _PUTS.search(parts)  # "I've got a meeting at 3, add it", but not "book a cab, I have a meeting at 3"
    if asks and re.search(r"\b(i|we)\W?( ?(ve|have|need|want|d like))\b", parts[asks.end():], re.I):
        return None
    return got


# "Monday in three weeks", "Friday, not this one but the one after": which one is that?
_FAR_WEEKDAY = re.compile(rf"\b{_DAY}\W+in (an?|the|\d+|{_NUMBERS}|a couple of|a few) weeks?\b|"
                          r"\bnot (this|the next) (one|coming)\b|\bthe one after\b", re.I)
_NO_MORE = re.compile(r"^\W*no (more|less|later|earlier|need|longer|rush|hurry|problem)\b", re.I)


def _takes_back(text: str) -> bool:
    """Whether a later remark puts another day, time or length in the place of the first: "No, Saturday"."""
    said = re.split(r"(?<!\b[ap]\.m)[.!?;]+\s+", text)
    for n, part in enumerate(said):
        for i, clause in enumerate([part, *re.split(r",\s+", part)[1:]]):
            if (n or i) and _TAKES_BACK.search(clause) and not _NO_MORE.search(clause) and re.search(
                    rf"\d|\b({_NUMBERS}|half|noon|midnight)\b|{_DATE.pattern}", clause, re.I):
                return True
        before, bare = " ".join(said[:n]), _COUNTS.sub(" ", part)
        if any(p.search(bare) and p.search(before) for p in (_DATE, _CLOCK)) and _SAID_OF_IT.fullmatch(
                _CLOCK.sub(" ", _dates_out(bare))):
            return True  # "... on Friday at 7. Saturday."
    return False


def asked(texts: list[str], now: datetime, reply: int = 0) -> Wish:
    """The day and time that the user asked for, from the request and what was added since. `reply` is the position of
    the answer to "What time should it start?"."""
    if not texts or max(map(len, texts)) > 800:  # dictation, not a request for one entry
        return Wish()
    whole, today = re.sub(r"\b(mrs?|ms|dr|prof)\.(?= )", r"\1", " ".join(texts[0].split()), flags=re.I), now.date()
    first = _side_lengths_out(_own_words(whole))
    if not (_PUTS.search(whole) or _CALENDAR.search(whole)) or _ALTERS.search(whole):
        return Wish()
    got = _strictly(whole, first, today)
    parts = [q for p in _PARTS.split(first) if p for q in _ASIDES.split(p) if q]
    if _takes_back(whole) or _FAR_WEEKDAY.search(whole):
        return Wish()
    # With several sentences it is not enough that every word is known: which one is about the entry?
    apart = len(parts) > 1 and any(
        (_DATE.search(p) or _CLOCK.search(p)) and (p != parts[0] or not _PUTS.search(p)) for p in parts)
    if got is None and _SECOND.search(first) or (got is None or apart) and (
            _CHANGES.search(_INTO_PLAN.sub("add that", whole)) or (got := _by_parts(first, today, whole)) is None):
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
    timeless = bool(hourly and len(first) == len(whole) and not (
        reminder or got.unsure or start or end or all_day or last or whole_day or _CARELESS.search(whole)
        or _PART.search(whole)
        or _STAYS.search(whole) or re.search(rf"(\d|\b({_NUMBERS})) ?-?ish\b", whole, re.I)
        or any(re.search(rf"\d|\b({_NUMBERS})\b", _length(_COUNTS.sub(" ", _dates_out(p)))[1], re.I)
               for p in parts[1:] if not _PUTS.search(p))))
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
        length = None
    if not end and length and start:
        end = frozenset((t + length) % 1440 for t in start)
        if any(t + length >= 1440 for t in start):
            end = frozenset()
    return Wish(days, last, start, end, timeless, bool(last), travel, all_day, reminder,
                None if last or reminder else _between(start, end) or length)


def _between(start: frozenset[int], end: frozenset[int]) -> int | None:
    if len(start) == len(end) == 1 and min(end) > min(start):
        return min(end) - min(start)
    if len(start) == len(end) == 2:  # "half past nine to quarter past ten", in the morning or the evening
        spans = {b - a for a, b in zip(sorted(start), sorted(end), strict=True)}
        return spans.pop() if len(spans) == 1 and min(spans) > 0 else None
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
    r"reservation|entry|visit|viewing|delivery|arrival|travel|collection|collect|shift|session|lesson|class|"
    r"remind(er)?|date|day|time|hour|when|on|at|of|the|your|new|preferred|select|choose|pick|a|"
    r"check[- ]?(in|out)|pick[- ]?up|drop[- ]?off|depart(ure|ing)?|arriv(al|e|ing)|return(ing)?|outbound|"
    r"inbound)\b)*", re.I)
# "Date (DD/MM/YYYY)", also as an example in the empty field
_FORMAT = re.compile(r"\b(?:(?P<dmy>d{1,2}(?P<s1>[-/. ])m{1,2}(?P=s1)y{2,4})|"
                     r"(?P<mdy>m{1,2}(?P<s2>[-/. ])d{1,2}(?P=s2)y{2,4})|"
                     r"(?P<ymd>y{4}(?P<s3>[-/. ])m{1,2}(?P=s3)d{1,2}))\b", re.I)
_LENGTH_LABEL = re.compile(r"\W*((play|book|stay|reserve|meeting|event|booking) )?(for|length|duration|"
                           r"how long)\W*", re.I)
_MINUTES_LABEL = re.compile(r"\W*(length|duration|how long|"
                            r"how many minutes)( of [\w ]{1,20})?\W*(in )?(min(ute)?s?)?\W*", re.I)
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
    if m := re.fullmatch(r"(\d{1,2})([-/. ])(\d{1,2})\2(\d{4})", text.strip()):  # only when it reads one way
        a, b, year = int(m[1]), int(m[3]), int(m[4])
        return _real(year, b, a) if a > 12 or a == b else _real(year, a, b) if b > 12 else None
    m = _DATE.fullmatch(re.sub(rf"^\W*({_DAY}|mon|tue|wed|thu|fri|sat|sun)\W+", "", text.strip(), flags=re.I))
    return min(_day(m, date.today())) if m and (m["y1"] or m["y2"]) and _day(m, date.today()) else None


_SPAN_LABEL = re.compile(
    r"\W*(?:for )?(?:(?P<h>\d{1,2})(?P<dot>[.,]\d{1,2})?(?P<frac> ?(?:½|1/2))? ?(?:hours?|hrs?|"
    r"h)(?![a-z])\.?(?:,? ?(?:and )?"
    r"(?P<hm>\d{1,2}) ?(?:minutes?|mins?|m)?\b(?! ?[€$£])\.?)?|(?P<m>\d{1,3}) ?(?:minutes?|mins?|')|"
    r"(?P<c>\d):(?P<cm>[0-5]\d) ?"
    r"(?:hours?|hrs?|h)|(?P<words>[a-z½]+(?:[ -][a-z]+){0,6}))"
    r"(?:\W{0,3}(?:[$£€] ?\d+(?:[.,]\d\d)?|\d+(?:[.,]\d\d)? ?(?:€|euros?|pounds?|dollars?)))?\W*", re.I)


def _read_length(text: str) -> int | None:
    """ "1 hour 30 minutes", "90 min", "1h30", "Half an hour", also with a price behind it."""
    if re.match(r"\s*[-+–]", text) or not (m := _SPAN_LABEL.fullmatch(text.strip())):  # "+15 min" adds to it
        return None
    if m["words"]:
        words = _SPAN.sub(_minutes, m["words"])
        n = _LENGTH.fullmatch(words)
        return _length(n[0])[0] if n else None
    if m["c"]:
        return int(m["c"]) * 60 + int(m["cm"])
    if m["m"]:
        return int(m["m"]) or None
    part = float("0" + m["dot"].replace(",", ".")) if m["dot"] else 0.5 if m["frac"] else 0
    return round((int(m["h"]) + part) * 60) + int(m["hm"] or 0) or None


# A choice of lengths under one of these is not how long the booking is.
_OTHER_CHOICE = re.compile(r"\b(remind\w*|alerts?|notif\w*|travel\w*|journey|park\w*|cook\w*|prep\w*|"
                           r"bak(e|ing)|filter\w*|"
                           r"hire|equipment|extras?|add[- ]?ons?|buffer|breaks?|pool|distance|warranty|storage|"
                           r"trial|snooze|"
                           r"timers?|price|rental|cancel\w*|notice|before|after|video|expires?|"
                           r"sauna|gap|repeat\w*|delay)\b", re.I)


# Every word of the heading has to be known, or it may be about childcare, floodlights or the drive.
_LENGTH_WORDS = re.compile(
    r"(\W|\d|\b(please|choose|select|pick|set|your|the|an?|how|much|long|would|do|does|you|want|like|to|play|"
    r"stay|book|for|"
    r"is|will|be|it|need|needed|preferred|desired|of|in|our|we|should|this|us|time|hours?|minutes?|mins?|required|one|"
    r"option|duration|length|sessions?|lessons?|appointments?|visits?|treatments?|class(es)?|bookings?|reservations?|"
    r"courts?|rooms?|meetings?|events?|slots?|massages?|haircuts?|tours?|games?|rehearsals?|studios?|calls?|"
    r"consultations?|hire|run|take)\b)+", re.I)
_TITLE = re.compile(_LENGTH_WORDS.pattern[:-1].replace(
    "(please", "(new|details|info|about|when|date|and|add|create|edit|make|request|or|with|on|at|please", 1)
    + "*", re.I)
_SAYS_LENGTH = re.compile(r"\b(duration|length|how (much )?(long|time)|for\W*$|hours?|minutes)\b|\bfor\W*$|"
                          r"\b(book|lesson|appointment|visit|treatment|class|court|room|booking|reservation) time\b|"
                          r"^\W*(\w+ )?(sessions?|lessons?|appointments?|visits?|treatments?|class(es)?)\W*$", re.I)


def _about_length(heading: list[tuple[str, str]]) -> bool:
    """Whether the texts above a choice say that it is how long the booking is, and none that it is something else."""
    title = next((text for role, text in reversed(heading) if role == "heading"), "")
    if any(_OTHER_CHOICE.search(text) for _, text in heading) or not _TITLE.fullmatch(title):
        return False
    for _, text in reversed(heading):  # the nearest one that says anything
        if not _LENGTH_WORDS.fullmatch(text) or _OTHER_CHOICE.search(text):
            return False
        if _SAYS_LENGTH.search(text):
            return True
    return False


def _lengths(obs: Observation) -> list[tuple[Element, int]]:
    """The buttons of the one choice such as "30 min", "45 min", "1 hour" that says how long the booking is."""
    groups: list[tuple[bool, list[tuple[Element, int]]]] = []
    heading, last, spoilt = [], None, False
    for e in obs.elements:
        n = _read_length(e.label) if e.role in ("radio", "button", "tab", "option") else None
        if n:
            if last is None or last.role != e.role:
                groups.append((_about_length([*heading, ("text", e.group)] if e.group else heading), []))
                if spoilt:
                    groups[-1][1].append((e, 0))
            groups[-1][1].append((e, n))
            last, heading = e, []
        elif not e.interactive:
            if _read_length(e.label) is None and re.search(r"[a-z]{3}", e.label, re.I):  # not a price
                heading, last, spoilt = [*heading, (e.role, e.label)], None, False
        elif last is not None and last.role == e.role == "radio" and not re.search(r"other|custom", e.label, re.I):
            groups[-1][1].append((e, 0))  # "No parking"
        else:
            if re.search(r"\b(duration|length)\b", e.label, re.I) and _LENGTH.search(f"{e.label} {e.value}"):
                return []  # it is said there already
            spoilt = e.role == "radio"
            heading, last = heading if spoilt else [], None
    if len(groups) != 1 or not groups[0][0] or len(groups[0][1]) < 2:  # another one may be for another service
        return []
    found = groups[0][1]
    return found if all(n for _, n in found) and len({n for _, n in found}) == len(found) else []


def _choices(wish: Wish, obs: Observation) -> list[tuple[Element, int]]:
    """The same, when the user said how long and no field of the form says it already."""
    if not wish.length or not (found := _lengths(obs)):
        return []
    return [] if {("length", ""), ("time", "end")} & set(fields(obs)) else found


def _right_length(wish: Wish, obs: Observation, used: set[str] = frozenset()) -> Element | None:
    """The button for the length that was asked for, unless it is chosen already."""
    fit = next((e for e, n in _choices(wish, obs) if n == wish.length and e.enabled), None)
    if fit is None or fit.role != "radio" and fit.chosen is None and fit.label in used:
        return None
    return None if fit.chosen or fit.value.lower() in ("checked", "selected", "on") else fit


def _format(e: Element) -> re.Match | None:
    if not e.editable or e.role != "textfield" or _LIKE_DATE in e.label:  # a date field of the browser takes 2026-05-31
        return None
    for text in (e.label, e.hint):  # not "DD/MM/YYYY HH:MM" or "DD/MM/YYYY - DD/MM/YYYY"
        if found := list(_FORMAT.finditer(text)):
            return found[0] if len(found) == 1 and not re.search(r"\bh{1,2}\b|\btime\b", text, re.I) else None
    return None


def _read_as(form: re.Match, text: str) -> date | None:
    text = re.sub(r"\s*([-/.])\s*", r"\1", text.strip()).rstrip(".")
    if m := re.fullmatch(r"(\d{4})[-/. ](\d{1,2})[-/. ](\d{1,2})", text):
        return _real(*map(int, m.groups()))
    if not (m := re.fullmatch(r"(\d{1,4})\W(\d{1,2})\W(\d{1,4})", text)):
        return _read_date(text)
    a, b, c = (int(x) for x in m.groups())
    day, month, year = (a, b, c) if form["dmy"] else (b, a, c) if form["mdy"] else (c, b, a)
    return _real(year + 2000 * (year < 100), month, day) if year else None


def _write_as(form: re.Match, d: date) -> str:
    between = form["s1"] or form["s2"] or form["s3"]
    year = f"{d:%Y}" if len(re.findall("y", form[0], re.I)) == 4 else f"{d:%y}"
    day, month = (f"{n:02}" if x * 2 in form[0].lower() else str(n) for x, n in (("d", d.day), ("m", d.month)))
    order = (day, month, year) if form["dmy"] else (month, day, year) if form["mdy"] else (year, month, day)
    return between.join(order)


_LIMITS = {"day": (1, 31), "month": (1, 12), "year": (2000, 2100), "hour": (0, 23), "minute": (0, 59), "half": (0, 1)}


def _read_part(kind: str, text: str) -> int | None:
    text = text.strip().lower()
    if kind == "half":
        return {"a": 0, "p": 1}.get(text[:1]) if re.fullmatch(r"[ap]\.?m\.?", text) else None
    if kind == "month" and text[:3].isalpha():
        return next((i for i, m in enumerate(_MONTHS, 1) if len(text) > 2 and m.startswith(text)), None)
    low, high = _LIMITS[kind]
    return int(text) if text.isdigit() and low <= int(text) <= high else None


def _field(e: Element, beside: str = "") -> Field | None:
    """What the field is for. `beside` is the text in front of it, for a field that has no name of its own."""
    if not (e.editable or e.role in ("dropdown", "popup")):
        return None
    value, options = _now(e)
    if (m := _PART_LABEL.fullmatch(e.label)) and e.role in ("dropdown", "popup"):
        kind = next(k for k in _LIMITS if m[k])
        if sum(_read_part(kind, o) is not None for o in [value, *options]) > 1 or _read_part(kind, value) is not None:
            a, b = bool(_STARTS.search(e.label)), bool(_ENDS.search(e.label))
            return None if a and b else Field(e, kind, "start" if a else "end" if b else "")
    form = _format(e)
    label = _FORMAT.sub("", e.label.replace(_LIKE_DATE, "").replace(_LIKE_TIME, ""))
    label = re.sub(r"^\W*\d{1,2}[.)]\s+", "", label).strip()  # "4. Until"
    if e.role in ("dropdown", "popup") and _LENGTH_LABEL.fullmatch(label) and (
            _read_length(value) is not None or sum(_read_length(o) is not None for o in options) > 1):
        return Field(e, "length", "")
    if e.role == "textfield" and _MINUTES_LABEL.fullmatch(label) and not _OTHER_CHOICE.search(label) and (
            re.search(r"\bmin", label, re.I) or re.search(r"[a-z]", value, re.I) and _read_length(value)):
        return Field(e, "length", "")
    if form and not re.search(r"\w", label):  # nothing but "DD/MM/YYYY"
        label = beside
    if not label or not _PLAIN_LABEL.fullmatch(label):
        return None
    if form or _LIKE_DATE in e.label or _read_date(value) or not value and re.search(r"\bdate\b", label, re.I):
        kind = "date"
    elif _LIKE_TIME in e.label or _read_time(value) is not None:
        kind = "time"
    else:
        return None
    a, b = bool(_STARTS.search(label)), bool(_ENDS.search(label))
    return None if a and b else Field(e, kind, "start" if a else "end" if b else "")


# These are not the day of the booking.
_OTHER_DATE = re.compile(r"\b(birth\w*|born|dob|expir\w*|card|payment|issued?|insur\w*|policy|symptoms?|"
                         r"passport|licen[cs]e|"
                         r"did|was|were|have you|last|since|previous\w*|graduat\w*|joined|hired)\b", re.I)


def fields(obs: Observation) -> dict[tuple[str, str], Field]:
    """The date and time fields of the one form on screen. Two of the same sort cannot be told apart."""
    found: dict[tuple[str, str], Field] = {}
    twice = set()
    stay = any(re.search(r"\barriv", e.label, re.I) and _field(e) for e in obs.elements)
    beside, signed, title, owner = "", False, "", ""
    for e in obs.elements:
        title = e.label if e.role == "heading" else title
        if e.role == "text" and not re.search(r"[a-z]", e.label, re.I):
            continue  # the star of a required field
        before, beside = beside, e.label if e.role == "text" else ""
        signs, signed = signed, bool(re.search(r"\b(sign(ed|ature)?|consent|declar\w+)\b", e.label, re.I))
        if signs and re.fullmatch(r"\W*date\W*", e.label, re.I):
            signed = e.role == "text"
            continue  # the day of signing
        if e.enabled and (f := _field(e, before)):
            split = f.kind in _LIMITS  # the text in front of the first of them is about all of them
            owner = (before or owner) if split else ""
            about = f"{title} | {owner if split else before} | {e.label}"
            if (split or f.kind == "date") and _OTHER_DATE.search(about):
                continue
            if stay and re.search(r"\bdepart", e.label, re.I):
                f = Field(e, f.kind, "end")
            key = f.kind, f.side
            twice |= {key} & set(found)
            found[key] = f
    found = {k: f for k, f in found.items() if k not in twice}
    if any(kind == "date" for kind, _ in found):  # so the lists are for another one
        found = {k: f for k, f in found.items() if k[0] not in ("day", "month", "year")}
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
    if f.kind == "date" and _format(f.e) and (
            re.search(r"\bevent\b", f.e.label, re.I) or re.search(
                r"\b(depart|travel|outbound|return|inbound)", f.e.label, re.I) and not wish.travel):
        return frozenset()  # a cake tasting before the event, a clinic visit before the journey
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
    return frozenset({wish.length}) if wish.length and ("time", "end") not in form else frozenset()


def _reading(f: Field, value: str):
    if f.kind in _LIMITS:
        return _read_part(f.kind, value)
    if f.kind == "date" and (form := _format(f.e)):
        return _read_as(form, value)
    if f.kind == "length" and f.e.role == "textfield" and value.strip().isdigit():
        return int(value)
    return {"date": _read_date, "time": _read_time, "length": _read_length}[f.kind](value)


def _fits(f: Field, value: str, want: frozenset) -> bool:
    t = _reading(f, value)
    if f.kind == "date" and t is None and f.e.role == "textfield" and not _format(f.e) and (
            m := re.fullmatch(r"(\d{1,2})\W(\d{1,2})\W(\d{4})", value.strip())):  # nobody knows which one is the month
        return any((d.day, d.month, d.year) in ((int(m[1]), int(m[2]), int(m[3])), (int(m[2]), int(m[1]), int(m[3])))
                   for d in want)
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
        if form := _format(f.e):
            return _write_as(form, d)
        if _LIKE_DATE in f.e.label or re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            return d.isoformat()
        return f"{d:%b} {d.day}, {d.year}" if re.fullmatch(r"[A-Z][a-z]{2} \d{1,2}, \d{4}", value) else None
    if f.kind == "length" and f.e.role == "textfield" and (value.isdigit() or re.search(r"\bmin", f.e.label, re.I)):
        return str(min(want))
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
    if f.kind == "date" and len(re.findall(r"\d+[-/.]\d+[-/.]\d+", step.get("text", ""))) > 1:  # in one field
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
        unread = value and _reading(f, value) is None and not (_format(f.e) and re.fullmatch(r"[\d\W]+", value)
                                                                 and len(re.findall(r"\d", value)) < 9)
        if want and not unread and not _fits(f, value, want) and _offered(f, want):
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


def reset(wish: Wish, before: Observation, after: Observation, at: Element) -> bool:
    """Whether filling in `at` also changed another choice, such as the court when the day is another one, or whether
    the page has something new to say, such as "This time is already booked"."""
    def values(o: Observation) -> dict[tuple[str, str], tuple]:
        form = fields(o)  # what is known about these is looked after
        ours = {id(f.e) for f in form.values() if _wanted(wish, f, form)} | {id(e) for e, _ in _choices(wish, o)}
        return {(e.role, e.label): (_now(e)[0], e.chosen) for e in o.elements
                if e.interactive and id(e) not in ours and (e.role, e.label) != (at.role, at.label)}

    def says(o: Observation) -> set[str]:
        return {left for e in o.elements if not e.interactive
                if re.search(r"[a-z]{2}", left := _CLOCK.sub(" ", _dates_out(e.label)), re.I)}

    if says(after) - says(before):
        return True
    old, new = values(before), values(after)
    return any(new.get(k, v) != v for k, v in old.items() if v[0] or v[1])


def backwards(wish: Wish, obs: Observation) -> bool:
    """Whether the form ends before it starts, and nobody said when it should end. So look at it again."""
    form = fields(obs)
    for kind, read in (("date", _day_in), ("time", lambda f: _read_time(_now(f.e)[0]))):
        a, b = form.get((kind, "start")) or form.get((kind, "")), form.get((kind, "end"))
        if a and b and not _wanted(wish, b, form) and (x := read(a)) and (y := read(b)) and (
                y < x or y == x and (kind == "time" or not any(k == "time" for k, _ in form))):
            return True
    return False


def _day_in(f: Field) -> date | None:
    form, value = _format(f.e), _now(f.e)[0]
    return _read_as(form, value) if form else _read_date(value)


def repair(wish: Wish, step: dict, e: Element | None, obs: Observation, used: set[str] = frozenset(),
           ) -> tuple[Element, str | None] | None:
    """The field that is wrong when this step would save or go on, and what belongs in it, if that is known. Without a
    text it is a button to press."""
    if not wish or not moves_on(step, e, obs):
        return None
    if right := _right_length(wish, obs, used):
        return right, None
    bad = _bad(wish, obs)
    text = _text(*bad) if bad else None
    return (bad[0].e, text) if text else None


def misses(wish: Wish, e: Element | None, obs: Observation, used: set[str] = frozenset()) -> str | None:
    """Why this button is the wrong one: it is for another day, time or length."""
    if wish.length and e is not None:
        offers = _choices(wish, obs)
        right = next((o for o, n in offers if n == wish.length and o.enabled), None)
        if right and right is not e and any(o is e for o, _ in offers):
            return f'that is not the length the user asked for. Press "{right.label}" instead'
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
    if not moves_on(step, e, obs):
        return None
    if right := _right_length(wish, obs, used):
        return f'the user asked for {_long(wish.length)}, and that is not chosen yet. Press "{right.label}" first'
    return wrong(wish, obs)


def _long(n: int) -> str:
    hours, minutes = divmod(n, 60)
    said = [f"{hours} hour{'s' * (hours > 1)}"] * bool(hours) + [f"{minutes} minutes"] * bool(minutes)
    return " ".join(said)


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
        if _right_length(wish, obs) is e:
            return True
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
