"""Bookings that are entries in the user's own calendar: "book lunch with Maya in my calendar".

They are made with "Save" or "Create", which a table or a flight is not. Only one plain entry that is said to go in "my
calendar" is read this way. Anything else, or anything more, is an ordinary booking, for which only the booking itself
counts.
"""

from __future__ import annotations

import re

_MY = re.compile(r"\b(in|on|into|onto|to) (my|our) ((google|apple|outlook|work|personal|family|shared) )?"
                 r"(calendar|diary|agenda)\b(?! \w*(invite|invitation|event|entry|page|app|site)s?\b)|"
                 r"\b(in|on|into|to) (my|our) schedule\b", re.I)
_POLITE = r"((please|can you|could you|would you|will you|hey|hi|hello|ok|okay|now|yes)\b\W*)*"
_WHO = r"((i|we)(.d| would)? (need|want|like)( to)?|i.?m going to need|let.?s)"
_SORT = (r"((new|quick|short|long|free|weekly|daily|monthly|regular|recurring|half|\d+|thirty|fifteen|twenty|sixty|"
         r"ninety|one|lunch|dinner|breakfast|brunch|coffee|team|video|phone|zoom|follow|up|project|status|minutes?|"
         r"mins?|hours?|an?)[- ])*")
_DAY = r"(today|tomorrow|(this |next )?\w+day)"
_THING = (rf"((an?|the|my|our) )?{_SORT}(booking|slot|block|event|entry|reminder|meeting|call|catch[- ]?up|"
          rf"appointment|time)\b|((some )?time|{_DAY}( (morning|afternoon|evening))?|"
          r"(an? )?(lunch|dinner|breakfast|brunch|coffee|drinks))\b")
_ASKS = re.compile(rf"\W*{_POLITE}({_WHO} )?((book|reserve|make|create|add|get)( (me|us|in))? )?({_THING})", re.I)
_TITLE = re.compile(r"\b(called|titled|named|(call|name|title) it) ([\w'’]+)", re.I)
_SAVE = re.compile(r"\W*\b(and )?(then )?save (it|this|that)?\W*$", re.I)
# Words that bring up something else, a second entry, a condition, or a table, a room or a site.
_OTHER = re.compile(
    r"\b(and|also|but|or|then|too|as well|plus|another|others?|else|more|same|again|both|each|instead|along|"
    r"twice|two|three (meetings|calls|slots|entries|bookings)|"
    r"if|unless|when|whenever|where|wherever|while|that|which|what|whatever|as|before|after|during|once|since|because|"
    r"check(ing)?|look(ing)?|find|search|pick|choose|available|empty|not|don.?t|no|never|without|until|"
    r"book|reserve|make|create|get|order|buy|pay|open|need|want|"
    r"tables?|restaurant|hotels?|flights?|fly|trains?|bus|ferry|taxi|cab|uber|cars?|rental|tickets?|seats?|cinema|"
    r"concert|show|airbnb|apartment|villa|rooms?|venue|hall|space|desk|court|class|tour|trip|holiday|cruise|dentist|"
    r"doctor.?s?|gp|vet|barber|hairdresser|hair ?cut|salon|massage|parking|cleaner|babysitter|plumber|spa|"
    r"terrace|patio|inside|outside|indoors|outdoors|window|garden|balcony|"
    r"nights?|adults|people|persons?|guests|party|of us|delivery|"
    r"web ?site|webpage)\b|\w\.(com|org|net|co|io)\b", re.I)
# "at Luigi's", but not "at three"
_AT = re.compile(r"\bat (?!\d|(about |around )?(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                 r"noon|midday|midnight|half|quarter|lunch ?time|home|work)\b)", re.I)
_SITE = re.compile(r"\b(via|through|using)\b|\bon (?!(my|our|the|a)\b|zoom|teams|google|skype|"
                   r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\w+days?\b|\d)\w", re.I)
_DAYS = re.compile(r"\b(mon|tues|wednes|thurs|fri|satur|sun)days?\b|\btoday\b|\btomorrow\b", re.I)
_CLOCK_WORD = re.compile(r"\b(at|to|past|till) two\b|\btwo ([ap]\.?m\b|o.?clock|thirty|fifteen)", re.I)
# A second entry or errand in the same breath, as speech has no commas: "lunch with Maya dinner with Tom at seven".
_SORTS = re.compile(r"\b(meeting|call|catch[- ]?up|appointment|lunch|dinner|breakfast|brunch|coffee|drinks)\b", re.I)
_PART_OF_IT = re.compile(r"\b(for|about|regarding) ((an?|the|my|our) )?([\w'’-]+ )?$", re.I)
_ERRAND = re.compile(r"\b(cancel|delete|remove|move|change|tell|let|remind|e-?mail|message|text|send|reschedule|"
                     r"postpone|push|ask|phone|reply|write|set|put|print|play|schedule|add|invite)\b|"
                     r"\bone (with|for|on|at)\b", re.I)
_AGAIN = re.compile(r"\b(slot|booking|event|entry)\b|\btime for\b", re.I)
_DATE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* \d", re.I)
_AT_TIME = re.compile(r"\bat (about |around )?(\d|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|noon|"
                      r"midday|midnight|half|quarter)", re.I)
_WITH = re.compile(r"\bwith\b", re.I)
_BOOK_IT = re.compile(r"\b(book|save|make|put|add) (it|that|this)\b( in)?", re.I)
_CHAT = re.compile(r"\W*((yes|yeah|yep|ok|okay|no|actually|sure|right|great|please|so|well|just)\b\W*)*", re.I)
# What may be said after it was saved without asking for anything more.
_THANKS = re.compile(r"(\W|no|nope|that.?s|that is|that will be|it|all|everything|for now|"
                     r"(nothing|anything|no) (else|more)|"
                     r"nothing|thanks|thank|you|great|good|perfect|fine|done|ok|okay|we.?re|i.?m)*", re.I)
_ENDS = re.compile(r"\b(no|nope|that.?s|that is|all|everything|nothing|thanks?|done)\b", re.I)
_MADE = re.compile(r"\bi(.?ve| have)?( already| just)? (saved|added|created|booked|made)( (it|this|that|(the|an?|my|"
                   r"our) (event|meeting|booking|entry|appointment|call)))?( (already|myself|now|just now|(to|in|on) "
                   r"(the|my|our) calendar))*", re.I)


def _plain(text: str) -> bool:
    """Whether nothing but one entry and its details is named."""
    text = _CLOCK_WORD.sub(" ", text)
    return not (_OTHER.search(text) or _AT.search(text) or _SITE.search(text)) and len(_DAYS.findall(text)) < 2


def _second(first: str, rest: str) -> bool:
    """Whether the request goes on to another entry or errand after the `first` thing it names."""
    more = [m for m in _SORTS.finditer(rest) if not _PART_OF_IT.search(rest[:m.start()])]
    return (len(more) > (not _SORTS.search(first)) or bool(_ERRAND.search(rest) or _AGAIN.search(rest))
            or any(len(r.findall(rest)) > 1 for r in (_AT_TIME, _DATE, _WITH)))


def is_entry(texts: list[str]) -> bool:
    """Whether the request, with the answers given since, asks for one entry in the user's own calendar."""
    first = " ".join(texts[0].split())
    if len(_MY.findall(first)) != 1:
        return False
    # "in my calendar, book lunch with Maya" says the same
    first = re.sub(r"\W*,\W*", " ", _SAVE.sub("", _MY.sub(" ", first))).strip()
    if not (m := _ASKS.match(" ".join(first.split()))):
        return False
    rest = _TITLE.sub(" ", " ".join(first.split())[m.end():])
    if _second(m[0], rest):
        return False
    answers = [_MY.sub(" ", x[_CHAT.match(x).end():]) for x in texts[1:] if not is_thanks(x)]
    answers = [_BOOK_IT.sub(" ", _TITLE.sub(" ", x)) for x in answers]
    # "A call with Tom" says what the booking is, but after "book lunch with Maya" it is one more.
    known = m[0] + rest
    for x in answers:
        if _second(known, x):
            return False
        known += " " + x
    return _plain(rest) and all(map(_plain, answers))


def is_thanks(text: str) -> bool:
    """Whether nothing more is asked for, apart from saying that the entry was made: "I saved it myself, thanks"."""
    rest = _MADE.sub(" ", text)  # "ok" and "great" may agree to an offer to make another one
    return bool(_THANKS.fullmatch(rest)) and (rest != text or bool(_ENDS.search(rest)))


# Buttons: what makes the entry, and what only opens a form for it.
MAKES = re.compile(r"^\W*(save|create|add|schedule|book|reserve|confirm|send|done|submit|complete|finish)( (it|now|"
    r"this|and close|& close|(the |an? |my )?"
                   r"(new )?(event|meeting|appointment|booking|entry|changes?|call)|to (my |the )?calendar|"
                   r"(the )?(invites?|invitations?|updates?)|anyway))*\W*$", re.I)
OPENS = re.compile(r"^\W*((new|create|add|make)( an?| new)* (event|meeting|appointment|booking|entry)|new)\W*$", re.I)
# "Would you like to send invitations?" comes after saving, and either answer keeps the entry.
UNSENT = re.compile(r"\W*(don.?t|do not) (send|notify|invite)\b.*|\W*save without sending\W*", re.I)
NEWS = re.compile(r"\b(event|meeting|appointment|booking|entry|call|slot|invitations?)\b.{0,40}\b(saved|created|added|"
                  r"scheduled|booked|"
                  r"confirmed|sent)\b|\b(saved|added) to (your |the |my )?calendar\b|^\W*(saved|created|added|"
                  r"scheduled|booked)\W*$|\byou.?( a)?re (now )?(scheduled|booked)\b", re.I)
# The time turned out to be taken, or there is something else then.
CLASH = re.compile(
    r"\b(no longer|not|n.t) (available|free|open|possible)\b|\bunavailable\b|\bno availability\b|"
    r"\balready (been )?(taken|booked|reserved|scheduled|full)\b|\bjust (been )?(taken|booked|reserved|filled)\b|"
    r"\b(that|this|the) (time|slot|time slot) (has|is|was) (been )?(taken|booked|reserved|full|gone|busy)\b|"
    r"\bbeen (taken|filled)\b|\bdouble[- ]?book|\bscheduling conflict\b|"
    r"\balready have (an?|another|something) ?(event|meeting|appointment|booking|entry|planned)?\b|"
    r"\b(overlaps?|conflicts?) with\b|\bis busy (at|during|then)\b", re.I)
# Nothing was saved, or the page wants to know first who is asking.
LOST = re.compile(r"\b(not|n.t) (been )?(saved|created|added|booked|scheduled)\b|\b(you are|you.re|"
                  r"currently) offline\b|"
                  r"\bno (internet|network|connection)\b|\bwent wrong\b|\bsession (has )?(expired|timed out)\b|"
                  r"\b(sign|log) in\b", re.I)
SIGN_IN = re.compile(r"\W*(sign|log) in\b", re.I)
THANKS = re.compile(r"\bthank(s| you)\b|\ball set\b|\bsee you\b", re.I)
HOME = re.compile(r"\W*(today|create|(new|add|create)( an?| new)? (event|meeting|appointment|booking|entry))\W*", re.I)
# After "Book" or "Confirm": the page wants a choice or an answer to a message first.
PICKS = re.compile(r"\b(choose|select|pick) (a|an|your|the|another)\b|\bto (confirm|complete|finish)\b|"
                   r"\b(check|see) your (e-?mail|inbox|messages|phone)\b", re.I)
CLOCK = re.compile(r"\W*\d{1,2}([:.]\d\d)?( ?[ap]\.?m\.?)?\W*", re.I)
STARTS = re.compile(r"\W*(book|reserve|confirm|schedule|submit|complete|finish|request)\b", re.I)
OTHER_TIMES = re.compile(r"\b(other|another|different|new) (times?|slots?|dates?|days?)\b", re.I)
# A question with a way out, but not a banner with "No thanks".
BACK = re.compile(r"\W*(cancel|no|go back|back|back to editing|keep editing|don.?t save)\W*", re.I)
MORE = re.compile(r"\W*(continue|proceed)\b|\W*next\W*$|\W*next step\b", re.I)
TURNS = re.compile(r"\W*(today|prev(ious)?|back|month|week)\b", re.I)  # beside "Next", a calendar to leaf through
LOSES = re.compile(r"\b(discard|unsaved|lose|lost|leave|delete)\b", re.I)
# "I added it myself", but not "I added Anna as a guest"
BY_USER = re.compile(r"\bi(.?ve| have)?( already| just)? (added|created)( (it|this|that|(the|an?|my|our) (event|"
                     r"meeting|"
                     r"booking|entry|appointment|call)))?( (already|myself|now|just now|(to|in|on) (the|my|our) "
                     r"calendar))*\W*($|[,.;]|\band\b)", re.I)
_FINISHES = re.compile(r"\W*(save|create|add|schedule|book|send|submit)\b", re.I)


def unfinished(pressed: str, labels: list[str]) -> bool:
    """Whether "Done" or "Confirm" only closed a part of the form, such as the choice of a date."""
    return not _FINISHES.match(pressed) and any(_FINISHES.match(x) and MAKES.fullmatch(x) for x in labels)

