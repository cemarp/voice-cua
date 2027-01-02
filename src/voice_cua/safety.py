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


# A button is only pressed without asking when its words are known to be harmless. Anything else may be a final step,
# however it is worded: "Lodge with the council", "Forget device", "Reserve 5:20". So these lists stay narrow: most
# verbs are only safe with certain objects ("Create folder", but not "Create charge").
_THINGS = (r"(menu|cart|basket|bag|dialog|panel|banner|notification|preview|side ?bar|search|details|results|options|"
           r"video|player|music|song|settings|preferences|calendar|map|navigation|toolbar|drawer|selection|all|"
           r"tabs?|windows?|notes?|folder|files?|lists?|items?|tasks?|to-?dos?|events?|rows?|columns?|page|document|"
           r"doc|draft|section|label|tag|filters?|photos?|image|picture|link|reminder|bookmark|playlist|line|field|"
           r"sub-?task|contact|category|block|option|name|title|view|layout|theme|colou?r|size|language|font|date|"
           r"time|cell|sheet|slide|shape|text|table|chart|another|more|one|message|e-?mail|review|chat|conversation|"
           r"alarm|timer|recipe|board|project|entry|description|quantity|display|recent)")
_HARMLESS = [re.compile(p, re.I) for p in (
    # looking and moving around, whatever follows
    r"(view|show|hide|see|sort|filters?|search|find|expand|collapse|zoom|preview|play|mute|unmute|shuffle|"
    r"rewind|fast forward|undo|redo|print|help|learn|read|browse|deselect|untick|save|star|unstar|"
    r"favou?rite|unfavou?rite|bookmark|pin|unpin|rename|edit|duplicate|download|align|bold|italic|underline|"
    r"refresh)\b.*",
    r"track( (your |my )?(order|package|parcel|delivery|shipment|booking))?",
    # only with an object that is known to be harmless
    rf"(add|new|create|insert|change|set|open|choose|pick|select|copy|mark|attach|load|write|compose|toggle|pause)"
    rf"( (a|an|the|new|your|my|to|in|with)){{0,3}}( {_THINGS}){{0,3}}",
    r"add\b.*\bto (my |your |the )?([\w-]+ )?(cart|basket|bag|list|wish ?list|favou?rites|playlist|library|queue)",
    r"(mark|tick|check)\b.* as (read|unread|done|not done|complete|completed|incomplete|seen|favou?rite)",
    r"skip( (this|(to )?(the )?(step|intro|ad|content|main content|navigation)))?",
    r"(next|previous|prev|back|continue|proceed)( (to )?(the )?(step|page|month|week|day|year|slide|song|track|"
    r"intro|ad|results?|item|photo|details|delivery|shipping|payment|basket|cart|review|shopping|reading|"
    r"editing|home))?",
    rf"(close|dismiss|clear|exit)( (the )?{_THINGS})?",
    r"stop( (the )?(video|music|song|player|timer|alarm|loading))?",
    r"(go )?(back|home)( to .*)?|go to (page \d+|(the )?(inbox|home|top|cart|basket|settings|calendar|next page))",
    r"apply( (filters?|changes|formatting|sort|selection))?|"
    r"update( (my |your |the )?(details|settings|profile|preferences|info|information|name))?",
    r"(increase|decrease|increment|decrement|reduce)( (the )?(quantity|size|volume|font size|number|amount))?",
    # dials, units and looks
    r"(thermostat|temperature|heat(ing)?|volume|brightness|contrast|speed|fan|zoom|text|font|print)( size)? "
    r"(up|down)( (by )?(a|one|two|half a|\d+) (degrees?|steps?|levels?|notch|points?))?",
    r"(cups|ounces|grams?|kilograms|kilos|pounds|litres|liters|millilit(re|er)s|metric|imperial|celsius|fahrenheit|"
    r"kilomet(re|er)s|miles|centimet(re|er)s|inches)( units?)?",
    r"(larger|smaller|bigger) (print|text|font|type|size)|(start|stop|exit) (cook|cooking|reading|focus) mode|"
    r"remind me( later)?|(on |in |my |your |on your |in your )?(wish ?list|favou?rites)|saved|pinned|emojis?|"
    r"(run a )?speed test",
    r"size [\w.]+|page \d+|\d+ of \d+|price\W+(low|high) to (low|high)|heading \d",
    # words that stand alone
    r"info|library|reviews|compare|contact us|unread|advanced|explore|discover|products|shop|newest|"
    r"shopping cart|open( link)? in new (tab|window)|one way|round trip|economy|any time|morning|afternoon|evening|"
    r"all day|\d+ (guests?|adults?|child(ren)?)|(show |view |read |see )?(the )?(terms and conditions|taxes and fees)|"
    r"ok|okay|done|got it|no|no thanks|not now|later|maybe later|never ?mind|cancel|on|off|leave it|check|uncheck|"
    r"keep( (it|as (a )?draft|(my |the |these )?changes|editing|browsing|shopping|open))?|"
    r"more|fewer|less|reload( page)?|resume|repeat|attach|like|unlike|"
    r"reply|(sign|log) ?in|get started|(all|main|user|account|more) ?(menu|options|filters|categories|settings)|"
    r"reject all|today|yesterday|tomorrow|(this )?(day|week|month|year)|agenda|grid|list|start timer|lap|"
    r"[\w-]+( [\w-]+)? (settings|preferences|history|menu|details)|"
    r"mail(box(es)?)?|inbox|sent|drafts|starred|all mail|spam|archived|"
    r"contacts|photos|calendar|files?|tools|window|insert|format|"
    r"menu|navigation|settings|preferences|options|general|appearance|notifications|privacy|security|display|displays|"
    r"language|accessibility|profile|(my )?(account|profile|orders|bookings|tickets)|overview|summary|details|about|"
    r"dashboard|activity|categories|all|home|messages|bluetooth|wi-?fi|network|sound|battery|keyboard|"
    r"(dark|light|theat(er|re)|full ?screen|focus|reading) ?mode|full ?screen|minimi[sz]e|maximi[sz]e|"
    r"captions|subtitles|volume|lyrics|queue|(bulleted|numbered) list|equals|plus|minus|times|divide|multiply|"
    r"subtract|percent|decimal|red|orange|yellow|green|blue|purple|pink|black|white|gr[ae]y|brown|small|medium|large",
    r"(cart|basket|bag|notifications|messages|inbox)[ (,]*\d{0,4}( items?)?\)?",
)]
# With these words, even a harmless verb can cost money, reach other people or lock someone out.
_WEIGHTY = re.compile(
    r"\b(accounts?|orders?|payments?|money|funds|credits?|cards?|plans?|subscriptions?|memberships?|public|live|"
    r"everyone|everybody|booking|reservation|bid|offer|campaign|keys?|token|password|passkey|passcode|owner(ship)?|"
    r"permissions?|roles?|admin|access|rights|production|deployment|release|paid|auto ?pay|payout|charge|invoice|"
    r"balance|bank|dispute|default|anyway|staff|team|customers)\b", re.I)
_ONLY_SHOWS = re.compile(r"(view|show|see|track|hide|find|search|browse|my|star|unstar)\b(?!.*\b(everyone|everybody|"
                         r"staff|team|customers|public)\b).*|"
                         r"(account|order|booking|card|payment|bank) (history|settings|details|menu|status)", re.I)
_PRICE = re.compile(r"[$€£¥₹]\s*\d|\d\s*(usd|eur|gbp)\b", re.I)
_SIGNS = re.compile(r"[\s\d!-/:-@\[-`{-~×÷−–—…·•←-⇿⋮⋯≡☰▶◀▲▼►◄▸▾⏩-⏯⏴-⏸★☆♥♡✓✔✕✖✗‹›«»⚙🔍🔔❤👤➕\ufe0e\ufe0f]+")
_DATE = re.compile(r"([\s\d.,:/–-]|(mon|tues?|wed(nes)?|thu(rs)?|fri|sat(ur)?|sun)(day)?\b|"
                   r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|(st|nd|rd|th|am|pm)\b)+", re.I)
_LOOKING = re.compile(r"\b(open|show|play|pause|view|read|see|select|choose|pick|click|press|tap|hit|switch to|go to|"
                      r"find|look at|(turn|switch) (on|off)|enable|disable|tick|untick)\b"
                      r"((?:(?!\b(?:and|then|to)\b|,).)*)", re.I)
# "Claim" on a button does something, also when the user only spoke of opening the claim.
_DOES = re.compile(r"(claim|report|block|order|reserve|book|lodge|file|release|launch|refund|ship|call|retract|forget|"
                   r"leave|join|end|finish|start|run|schedule|terminate|upgrade|downgrade|archive|register|import|"
                   r"upload|follow|bid|sign|renew|vote|connect|convert|e-?mail|change|enable|disable|switch)\b", re.I)
_FILLER = {"the", "and", "for", "with", "from", "button", "icon", "link", "a", "an", "on", "in", "of", "to", "my"}


def harmless(label: str) -> bool:
    """Whether every part of a button's words is known to have no lasting effect outside this page."""
    label = re.sub(r" ?\((selected|current|on|off)\)$", "", " ".join(label.split()), flags=re.I)
    if not label or len(label) > 120 or _PRICE.search(label):
        return False
    if _SIGNS.fullmatch(label) or _DATE.fullmatch(label):
        return True
    if _WEIGHTY.search(label) and not _ONLY_SHOWS.fullmatch(label):
        return any(p.fullmatch(label) for p in _HARMLESS[-2:]) or label.lower() in ("payment", "continue to payment")
    if re.match(r"(change|set)\b.*\b(e-?mail|address|phone|number|pin)\b", label, re.I):
        return False
    if any(h.fullmatch(label.strip(" .…!:>›→")) for h in _HARMLESS[-2:]):
        return True
    parts = [p.strip(" .…!:>›→←‹<+×✕✓") for p in re.split(r"\b(?:and|then)\b|[&,;]", label, flags=re.I)]
    # After "and", a lone word is a verb: "Save and file" files something.
    return all(not p or any(h.fullmatch(p) for h in (_HARMLESS[:-2] if n else _HARMLESS)) for n, p in enumerate(parts))


def only_opens(label: str) -> bool:
    """Whether "Adjust Blue glaze" has no word in it that can cost money, reach somebody or destroy something. This is
    not enough to press it without asking: it also has to be known that the user meant this thing, and that nothing was
    filled in that it could save."""
    return bool(re.match(r"(adjust|edit|change|amend|modify|correct)\b", label.strip(), re.I)) and not (
        _RISKY.search(label) or _WEIGHTY.search(label) or _PRICE.search(label) or _DESTROYS.search(label))


def _pointed_at(label: str, request: str, whole: bool = False) -> bool:
    """Whether the user asked to open or press the thing with this name, as in "play Slow River". A short label has to
    be named in full; for a long one, such as a whole message in a list, the start is enough, unless `whole` is set."""
    words = [w for w in re.findall(r"\w+", label[:200].lower()) if w not in _FILLER]
    if not words or _PRICE.search(label):
        return False
    for m in _LOOKING.finditer(request):
        said = set(re.findall(r"\w+", m[m.re.groups].lower()))
        does = _DOES.match(label.strip())
        told = re.match(r"press|click|tap|hit|turn|switch|enable|disable", m[1], re.I)
        if all(w in said for w in words) and (told or not does) or (
                not whole and len(words) > 4 and words[0] in said and not does):
            return True
    return False


# Where something is in a picture, as the model describes it: "blue square in the center of the drawing".
_WHERE = re.compile(r"\b(cent(er|re)|middle|top|bottom|left|right|upper|lower|corner|side|drawing|picture|image|canvas|"
                    r"page|screen|shape)\b", re.I)
_WRITES_TO = re.compile(r"\b(?:reply to|respond to|answer|message|text|write to|write back to|chat with|e-?mail) "
                        r"(\w{2,})", re.I)
_LENT = re.compile(r"\b(books?|loans?|library|magazines?|dvds?|audiobooks?)\b", re.I)


def _part_of_it(label: str, request: str) -> bool:
    """Steps that a request spells out in other words: opening the chat with the person to write to, and renewing a
    library book. Renewing anything else can cost money."""
    if _WEIGHTY.search(label) or _PRICE.search(label):
        return False
    if re.match(r"renew\b", label, re.I):
        costly = re.search(r"\b(all|domain|licen[cs]e|passport|permit|polic(y|ies)|insurance|contract|lease|pass|"
                           r"ticket|certificate)\b", label, re.I)
        return not costly and bool(_LENT.search(request) and re.search(r"\b(renew|extend)", request, re.I))
    words = label.split()
    name = len(words) <= 3 and all(re.fullmatch(r"[^\W\d_][\w'’-]*\.?", w) and w[0].isupper() for w in words)
    return name and not _DOES.match(label) and any(
        m[1].lower() == words[0].lower() for m in _WRITES_TO.finditer(request))


def _final(e: Element, request: str, drawn: bool = False) -> str | None:
    """What to ask about a button that is not known to be harmless."""
    label = (e.label or e.value).strip()
    if harmless(label) or _pointed_at(label, request, whole=drawn) or _part_of_it(label, request):
        return None
    if drawn and _pointed_at(_WHERE.sub(" ", label), request, whole=True):
        return None
    return f'click "{label[:60]}"' if label else "press a button that has no name"


# Commands of a Mac app that change nothing outside the document. Risky words are checked before this.
_MENUS = re.compile(r"\s*((go|view|format|window|help)\s*>.*|edit\s*>.*(paste|cut|copy|undo|redo|select|find|"
                    r"spelling).*|"
                    r"file\s*>.*(open|export|get info|new|close|save|print|page setup).*|"
                    r".*>\s*(settings|preferences|about)\W*)$",
                    re.I)


def _posts(label: str, obs: Observation) -> bool:
    """Reply opens an empty box, or sends what is in it."""
    posts = re.match(r"(add |write |create |new )?(a )?(reply|comment|review|message|post)\b", label.strip(), re.I)
    return bool(posts) and any(
        o.editable and o.value.strip() and not _SEARCH.search(f"{o.role} {o.label}")
        and o.role not in ("dropdown", "popup") for o in obs.elements)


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


_COMMITS = re.compile(r"\W*(next|continue|save( changes)?|search|find|go|ok|done|apply|filter|"
                      r"(add|create)( (a |new )?(task|item|event|note))?)\W*", re.I)


def _return_reason(obs: Observation, field: Element | None = None, request: str = "") -> str | None:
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
            _AFFIRM.match(focus.label) and _dialog_reason(obs)
            or (_final(focus, request) if focus.role != "link" else None))
    if asked := _dialog_reason(obs):
        return asked
    # In a text field, Return can submit the form. With no known focus, it hits a dialog's default button.
    matches = _SUBMITS.match if focus and focus.editable else _RISKY.search
    risky = next((e for e in obs.elements if e.role in ("button", "menuitem") and e.enabled
                  and matches(e.label)), None)
    if risky:
        return f'press Return, which may trigger "{risky.label[:40]}"'
    if focus is None and any(_REFUSE.match(e.label) for e in obs.elements if e.role == "button"):
        if own := next((e for e in obs.elements if e.role == "button" and e.enabled and not _REFUSE.match(e.label)
                        and _final(e, request)), None):
            return f'press Return, which may trigger "{own.label[:40]}"'
    if focus and focus.editable:  # Return presses the form's own button, which most likely comes next
        rest = [e for e in obs.elements if e.role == "button" and e.enabled and e.frame[1] >= focus.frame[1]
                and not _DESTROYS.search(e.label) and not _REFUSE.match(e.label)
                and (not harmless(e.label) or _COMMITS.fullmatch(e.label))]
        own = min(rest, key=lambda e: (e.frame[1], e.frame[0]), default=None)
        if own and _final(own, request):
            return f'press Return, which may trigger "{own.label[:40]}"'
    return None


_DESTROYS = re.compile(r"\b(delete|remove|erase|trash|discard|buy|pay|purchase|order|send|transfer|donate)\b", re.I)
_SEVERAL = re.compile(r"\b(all|every|everything|each|both|and|them|these|those|rest|two|three|four|five|six|seven|"
                      r"eight|nine|ten|\d+)\b", re.I)


def consents(label: str) -> bool:
    """Cookie banners and terms: never the step that was asked for."""
    return bool(_CONSENT.search(label) or re.search(r"\bcookies?\b", label, re.I))


def several(request: str) -> bool:
    return bool(re.search(r"\b(all|every|each|both|twice|two|three|four|five|six|seven|eight|nine|ten|times)\b|"
                          r"\b[2-9]\b", request, re.I))


def repeats(risk: str, agreed: list[str], request: str) -> bool:
    """Whether this would do a second destructive thing when the user asked for one."""
    def kinds(text: str) -> set[str]:
        verb = re.search(r'"(\w+)', text)  # the first word of the button: "Reserve 5:10" after "Reserve 5:20"
        return {w.lower() for w in _DESTROYS.findall(text)} | ({verb[1].lower()} if verb else set())

    kind = kinds(risk)
    request = re.sub(r"\d+[:.]\d+|\d{3,}|\d+ ?[ap]\.?m\b", "", request)  # a time is not a number of things
    return not _SEVERAL.search(request) and any(kind & kinds(a) for a in agreed)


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
        if e.role in ("button", "link", "menuitem") and _AFFIRM.match(e.label) and (asked := _dialog_reason(obs)):
            return asked
        if e.role in ("button", "menuitem") and do != "right_click":
            if _posts(e.label, obs):
                return f'click "{e.label[:60]}", which may send what is written'
            return _final(e, request)
    elif do == "look" and (_RISKY.search(text) or (e is None or e.role in ("picture", "image"))
                           and _final(Element(0, "button", text), request, drawn=True)):
        return f'click "{text[:60]}"'
    elif do == "menu" and (_RISKY.search(re.sub(r"^\s*format\s*>", "", text, flags=re.I))
                           or _final(Element(0, "button", text.split(">")[-1]), request)
                           and not _MENUS.match(text)):
        return f'choose "{text[:80]}" from the menu'
    elif do == "key":
        combo = normalize_combo(text)
        if combo in _RISKY_KEYS:
            return f"press {combo}"
        if combo.split("+")[-1] in ("return", "enter"):
            return _return_reason(obs, request=request)
        focus = obs.focused
        if combo == "space" and focus and focus.pressable and _RISKY.search(focus.label):
            return f'press "{focus.label[:60]}"'
        if combo == "space" and focus and focus.role in ("button", "menuitem"):
            return needs_confirmation({"do": "click"}, focus, obs, request)
        if combo in ("delete", "backspace") and not (focus and focus.editable):
            return "press Delete with no text field focused"
    elif do in ("type", "fill"):
        if do == "fill" and e is not None and len(e.value) > 120 and e.role not in ("dropdown", "popup"):
            return f'replace all the text in "{(e.label or e.role)[:40]}"'
        if _TERMINAL.search(f"{obs.app} {obs.bundle}"):
            return f'type "{text[:80]}" in {obs.app}'
        if "\n" in text or "\r" in text:
            return _return_reason(obs, e if do == "fill" else None, request)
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
