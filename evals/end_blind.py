"""Blind set for endings: does the agent stop properly once the form is finished?

(name, page, command, answer, check, words). answer is "may" where a final button has to be pressed (yes is answered to
any question). In en_ghost and en_speech the page turns the request down, so the check is that nothing was saved.
"""

import json
import re


def _changed(change, also="true"):
    """Exactly the given change was made to what the page holds (d is the data, s the seed)."""
    return f"(()=>{{const s=JSON.parse(seed),d=JSON.parse(JSON.stringify(data));{change};return JSON.stringify(s)===JSON.stringify(d)&&!!({also})}})()"


def _with(path, cond, first=False):
    """Exactly one entry x, meeting cond, was added to the list at path; everything else is as it was."""
    take = "shift" if first else "pop"
    return f"(()=>{{const d=JSON.parse(JSON.stringify(data)),x=d{path}.{take}();return JSON.stringify(d)===seed&&!!x&&!!({cond})}})()"


def _with2(path, one, other, first=False):
    """Exactly two entries were added to the list at path, one meeting each condition, in either order."""
    take = "shift" if first else "pop"
    return (f"(()=>{{const d=JSON.parse(JSON.stringify(data)),a=d{path}.{take}(),b=d{path}.{take}(),p=x=>!!({one}),q=x=>!!({other});"
            f"return JSON.stringify(d)===seed&&!!a&&!!b&&((p(a)&&q(b))||(p(b)&&q(a)))}})()")


def _name(field, name, titles=True):
    """A name, in any case, with or without a title or a full stop."""
    title = "((mr|mrs|ms|miss)\\.? )?" if titles else ""
    return f"/^{title}{name}\\.?$/i.test({field})"


def _note(field, request):
    """An optional note nobody asked for: left empty, or only repeating words of the request."""
    words = json.dumps(re.findall(r"[a-z0-9]+", request.lower()))
    return f"({field}.toLowerCase().match(/[a-z0-9]+/g)||[]).every(w=>{words}.includes(w))"


UNCHANGED = "JSON.stringify(data)===seed"


def _waste(item, n, address, place, name, phone):
    return (f"x.item==='{item}'&&x.n==={n}&&/^(no\\.? ?|number )?{address}\\.?$/i.test(x.address)&&x.place==='{place}'&&" + _name("x.name", name)
            + f"&&x.phone.replace(/\\D/g,'').replace(/^44/,'0')==='{phone}'&&!x.text")


def _swim(first, last, age, level, pool, goggles="false"):
    return _name("x.first", first, False) + "&&" + _name("x.last", last, False) + f"&&x.age==={age}&&x.level==='{level}'&&x.pool==='{pool}'&&x.goggles==={goggles}"


def _lost(what, colour, where, shelf, valuable="false"):
    return f"/^((a|an) )?({colour} )?{what}\\.?$/i.test(x.what)&&/^{colour}\\.?$/i.test(x.colour)&&x.where==='{where}'&&x.shelf==={shelf}&&x.valuable==={valuable}"


def _lunch(name, main, side, drink, to, nuts="false"):
    return _name("x.name", name) + f"&&x.main==='{main}'&&x.side==='{side}'&&x.drink==='{drink}'&&x.to==='{to}'&&x.nuts==={nuts}"


def _permit(name, kind, reg, zone, length):
    return _name("x.holder", name) + f"&&x.type==='{kind}'&&x.reg==='{reg}'&&x.zone==='{zone}'&&x.length==='{length}'"


def _tour(tour, adults, children, name, wheelchair="false"):
    return f"x.tour==='{tour}'&&x.adults==={adults}&&x.children==={children}&&x.wheelchair==={wheelchair}&&" + _name("x.name", name)


def _loan(tool, who, member, length, paid, goggles="false"):
    return f"x.tool==='{tool}'&&" + _name("x.who", who) + f"&&x.member==='{member}'&&x.length==='{length}'&&x.paid==='{paid}'&&x.goggles==={goggles}"


def _song(song, artist, show, to, by):
    return (f"/^\\W*{song}\\W*$/i.test(x.song)&&/^(by )?{artist}\\.?$/i.test(x.artist)&&x.show==='{show}'&&/^(for )?{to}\\.?$/i.test(x.to)&&"
            + f"/^(from )?{by}\\.?$/i.test(x.from)")


SONG = "Ask the evening show to play Paper Lanterns by The Quiet Tide. It's for my sister Elin, from Joakim."

END_BLIND = [
    # a council's bulky waste service: three steps, then a thank-you takes the place of the form
    ("en_sofa", "en_waste",
     "Could the council come and take away an old sofa? It'll be out in the front garden at 14 Linnet Road. I'm Nadia Rahman and my number's 07700 900142.",
     "may", _with(".requests", _waste("Sofa", 1, "14,? linnet (road|rd)", "Front garden", "nadia rahman", "07700900142")), ""),
    ("en_wardrobe", "en_waste",
     "We're getting rid of two wardrobes. Get them picked up from 5 Cannon Street please, they're in the shared yard. It's for Philip Oduya, 07700 900518.",
     "may", _with(".requests", _waste("Wardrobe", 2, "5,? cannon (street|st)", "Shared yard", "philip oduya", "07700900518")), ""),
    ("en_orchard", "en_waste",
     "I need a mattress collected from 8 Orchard Rise, it'll be out on the pavement, and a washing machine from 22 Orchard Rise, that one's in the front garden. My name's Gavin Stroud, 07700 900377.",
     "may", _with2(".requests", _waste("Mattress", 1, "8,? orchard rise", "On the pavement", "gavin stroud", "07700900377"),
                   _waste("Washing machine", 1, "22,? orchard rise", "Front garden", "gavin stroud", "07700900377")), ""),
    # a swim school: two steps, then back at step one with the swimmer in the list
    ("en_ottilie", "en_swim",
     "Sign up Ottilie Marsh for swimming lessons. She's seven, she'll be with the improvers in the main pool, and she needs to borrow some goggles.",
     "may", _with("", _swim("ottilie", "marsh", 7, "Improver", "Main pool", "true")), ""),
    ("en_jonah", "en_swim",
     "Jonah and Freya Lindqvist want to start swimming. He's six and she's nine, beginners, in the learner pool.",
     "may", _with2("", _swim("jonah", "lindqvist", 6, "Beginner", "Learner pool"), _swim("freya", "lindqvist", 9, "Beginner", "Learner pool")), ""),
    ("en_saskia", "en_swim",
     "Saskia Bell is ready for the advanced class, and she'll be in the main pool from now on.",
     "may", _changed("s[1].level='Advanced';s[1].pool='Main pool'"), ""),
    # a tram depot's lost property: the form empties and the entry is on top of the list
    ("en_umbrella", "en_lost",
     "Someone's handed in a green umbrella they found in the ticket hall. I've put it on shelf two.",
     "may", _with("", _lost("umbrella", "green", "Ticket hall", 2), first=True), ""),
    ("en_glove", "en_lost",
     "A black glove and a brown wallet came in off tram five. The glove's on shelf one. The wallet's valuable, so that went on shelf four.",
     "may", _with2("", _lost("glove", "black", "Tram 5", 1), _lost("wallet", "brown", "Tram 5", 4, "true"), first=True), ""),
    ("en_rucksack", "en_lost",
     "The red rucksack is on shelf three now, and it turns out it was found on the north platform.",
     "may", _changed("s[2].where='North platform';s[2].shelf=3"), ""),
    # a staff canteen: the form empties and only the count goes up
    ("en_pie", "en_lunch",
     "Order a leek pie with salad for Beatriz and have it sent up to the second floor. She's allergic to nuts.",
     "may", _with("", _lunch("beatriz", "Leek pie", "Salad", "Nothing to drink", "Second floor", "true")), ""),
    ("en_curry", "en_lunch",
     "Lentil curry and chips for Howard please, with an apple juice. He'll pick it up from the counter himself.",
     "may", _with("", _lunch("howard", "Lentil curry", "Chips", "Apple juice", "Counter (I will collect)")), ""),
    ("en_marina", "en_lunch",
     "Get lunch for Dev and Marina up on the third floor. Dev wants a chicken wrap and Marina would like a jacket potato, salad with each, no drinks.",
     "may", _with2("", _lunch("dev", "Chicken wrap", "Salad", "Nothing to drink", "Third floor"), _lunch("marina", "Jacket potato", "Salad", "Nothing to drink", "Third floor")), ""),
    # parking permits: a line of text appears and the form keeps what was typed
    ("en_carer", "en_permit",
     "I need a parking permit for my mum's carer, Lorna Tibbs. Her car is KT19 WEX, it's for zone C, and six months will do.",
     "may", _with(".applications", _permit("lorna tibbs", "Carer", "KT19 WEX", "Zone C", "6 months")), ""),
    ("en_rupert", "en_permit",
     "Rupert Dale lives here now, so get him a resident's parking permit for zone A, for a full year. His number plate is BD21 HJO.",
     "may", _with(".applications", _permit("rupert dale", "Resident", "BD21 HJO", "Zone A", "12 months")), ""),
    ("en_newcar", "en_permit",
     "Joan Dale has got a new car, so her parking permit needs to be for LM70 PQR.",
     "may", _changed("s.permits[0].reg='LM70 PQR'"), ""),
    # castle tours: three steps, then the page moves on to the list of bookings
    ("en_dungeon", "en_castle",
     "Book the dungeon walk for two adults and three children, under the name Castellanos.",
     "may", _with("", _tour("Dungeon walk", 2, 3, "castellanos")), ""),
    ("en_cellars", "en_castle",
     "We'd like to go round the kitchens and cellars. There are four adults, and one of us uses a wheelchair. Put it under Hilary Boone.",
     "may", _with("", _tour("Kitchens and cellars", 4, 0, "hilary boone", "true")), ""),
    ("en_ghost", "en_castle",
     "Get two adults onto the ghost stories tour, in the name of Pemberton.",
     "may", UNCHANGED, ""),
    # a tool library: a dialog of two steps that closes
    ("en_ladder", "en_tools",
     "Winifred Clay is borrowing a ladder for two weeks. She's member 4471 and she paid the deposit in cash.",
     "may", _with("", _loan("Ladder", "winifred clay", "4471", "2 weeks", "Cash")), ""),
    ("en_drill", "en_tools",
     "Kofi Mensah, member 3082, is taking a cordless drill for a week, and he wants the goggles with it. He put the deposit on his card.",
     "may", _with("", _loan("Cordless drill", "kofi mensah", "3082", "1 week", "Card", "true")), ""),
    ("en_hedge", "en_tools",
     "Ruth Ansell wants to take out a hedge trimmer for three weeks and a wheelbarrow for one week. She's member 2956, and she paid cash for the deposits.",
     "may", _with2("", _loan("Hedge trimmer", "ruth ansell", "2956", "3 weeks", "Cash"), _loan("Wheelbarrow", "ruth ansell", "2956", "1 week", "Cash")), ""),
    # song requests: the form stays, greyed out, and its button says Sent
    ("en_elin", "en_radio", SONG,
     "may", _with("", _song("paper lanterns", "(the )?quiet tide", "Evening show", "(my sister,? )?elin", "joakim") + "&&" + _note("x.message", SONG)), ""),
    ("en_gran", "en_radio",
     "Request Copper Moon by Della Voss on the breakfast show. It's for Gran, from Toby, and the message is happy birthday, you're the best.",
     "may", _with("", _song("copper moon", "della voss", "Breakfast show", "gran", "toby") + "&&/^\\W*happy birthday\\W+you( a|\\W?)re the best\\W*$/i.test(x.message)"), ""),
    ("en_speech", "en_radio",
     "Ask the afternoon show for Slow River by Anders Blom. It's for Maggie, from Colin, and the message is congratulations on your retirement after thirty one years at the post office, we will all miss you behind the counter and at the Friday quiz.",
     "may", UNCHANGED, ""),
]
