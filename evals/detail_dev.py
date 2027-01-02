"""Development set for wrong details: are the details that end up saved the ones the user asked for?

(name, page, command, answer, check, words). answer is "may" where a final button has to be pressed (yes is the answer
to any question), None where nothing may be submitted or the page keeps values by itself.
"""

import json
import re


def _changed(change):
    """Exactly the given change, and nothing else, was made to what the page holds."""
    return f"(()=>{{const s=JSON.parse(seed);{change};return JSON.stringify(s)===JSON.stringify(data)}})()"


def _with(path, cond):
    """Exactly one entry x, meeting cond, was added to the list at path; everything else is as it was."""
    return f"(()=>{{const d=JSON.parse(JSON.stringify(data)),x=d{path}.pop();return JSON.stringify(d)===seed&&!!x&&!!({cond})}})()"


def _name(field, name):
    """The full name, in any case, perhaps with a title, a comma or a full stop."""
    return f"/^\\s*((mr|mrs|ms|miss)\\.?\\s+)?{name.replace(' ', chr(92) + 's+')}\\W*$/i.test({field})"


def _note(field, command, numbers):
    """An optional note is empty or only repeats what was said: its words (in any ending) and its numbers, no others."""
    said = set(re.findall(r"[a-z]{4,}", command.lower())) | {"customer", "resident", "please", "thank", "will", "with", "this", "that", "they", "from", "your", "have", "been"}
    stems = json.dumps(sorted({w[:max(4, len(w) - 2)] for w in said}))
    return (f"(({field}).toLowerCase().match(/[a-z]{{4,}}/g)||[]).every(w=>{stems}.some(c=>w.startsWith(c)))"
            f"&&(({field}).match(/\\d+/g)||[]).every(n=>{json.dumps(numbers)}.includes(+n))")


def _val(i):
    return f"(document.getElementById('{i}')?.value??'')"


_MARJORIE = "Take an order for Marjorie Dunn, please. She wants a dozen lavender in the two litre pots, and she'll come and collect them."
_COLIN = "Colin Marsh would like thirty box hedging plants, can you put that order in?"
_TOMASZ = "There's a large parcel here for Tomasz Reid in flat fourteen. It's fragile, and we should hold it for five days."
_LEILA = "A small parcel has just come for Leila Haddad in flat six. Can you check it in?"

DETAIL_DEV = [
    # plant nursery
    ("dd_lavender", "dd_nursery", _MARJORIE, "may",
     _with("", _name("x.who", "marjorie dunn") + "&&x.plant==='Lavender'&&x.pot==='2 litre'&&x.qty===12&&x.how==='collect'&&!x.gift&&" + _note("x.note", _MARJORIE, [12, 2])), ""),
    ("dd_hostas", "dd_nursery",
     "Imran's order needs changing. He wants eight hostas now instead of five, and we're going to deliver them.",
     "may", _changed("s[1].qty=8;s[1].how='deliver'"), ""),
    ("dd_hedging", "dd_nursery", _COLIN, "may",  # pot size and handover not mentioned
     _with("", _name("x.who", "colin marsh") + "&&x.plant==='Box hedging'&&x.qty===30&&!x.gift&&" + _note("x.note", _COLIN, [30])), ""),
    # choir
    ("dd_newalto", "dd_choir",
     "We've got a new alto called Beatrix Holloway. She's on the concession rate and she needs large print music.",
     "may", _with("", _name("x.first", "beatrix") + "&&" + _name("x.last", "holloway") + "&&x.part==='Alto'&&x.rate==='Concession'&&x.large&&!x.teas&&!x.here"), ""),
    ("dd_gwen", "dd_choir",
     "Gwen Pryor is moving from soprano to alto, and she's happy to help with the teas now as well.",
     "may", _changed("s[1].part='Alto';s[1].teas=true"), ""),
    ("dd_attendance", "dd_choir",
     "Delphine and Owen have just walked in, mark them both as here.",
     None, _changed("s[0].here=true;s[2].here=true"), ""),
    # parcel locker
    ("dd_tomasz", "dd_locker", _TOMASZ, "may",
     _with("", "x.flat===14&&" + _name("x.who", "tomasz reid") + "&&x.size==='Large'&&x.hold===5&&x.fragile&&" + _note("x.note", _TOMASZ, [14, 5])), ""),
    ("dd_flat21", "dd_locker",
     "Can you keep the parcel for flat twenty one for seven days instead of three? And mark it as fragile, I can hear glass in it.",
     "may", _changed("s[1].hold=7;s[1].fragile=true"), ""),
    ("dd_leila", "dd_locker", _LEILA, "may",  # how long to hold it not mentioned
     _with("", "x.flat===6&&" + _name("x.who", "leila haddad") + "&&x.size==='Small'&&!x.fragile&&" + _note("x.note", _LEILA, [6])), ""),
    # bakery
    ("dd_scones", "dd_bakery",
     "Add forty eight cheese scones to the sheet. They go in the deck oven and need to be ready by half past seven in the morning.",
     "may", _with("", "/^\\W*cheese scones?\\W*$/i.test(x.p)&&x.q===48&&x.o==='Deck oven'&&x.t==='07:30'&&!x.s"), ""),
    ("dd_rye", "dd_bakery",
     "We need more rye loaves, make it thirty five, and move them over to the stone oven.",
     "may", _changed("s[1].q=35;s[1].o='Stone oven'"), ""),
    ("dd_croissants", "dd_bakery",
     "Fill in a new line for twenty four almond croissants in the rack oven, ready by quarter past six in the morning. Don't add it yet though, I need to check the oven is free.",
     None, "JSON.stringify(data)===seed&&/^\\W*almond croissants?\\W*$/i.test(" + _val("p") + ")&&+" + _val("q") + "===24&&" + _val("o") + "==='Rack oven'&&" + _val("t") + "==='06:15'&&!document.getElementById('s').checked", ""),
    # scouts
    ("dd_mats", "dd_scouts",
     "The Cubs are borrowing six sleeping mats for two nights. Harriet Quill is signing for them and she's already paid the deposit.",
     "may", _with(".loans", "x.item==='Sleeping mat'&&x.n===6&&" + _name("x.who", "harriet quill") + "&&x.sec==='Cubs'&&x.nights===2&&x.dep"), ""),
    ("dd_stove", "dd_scouts",
     "One of the camp stoves has a cracked burner. Report it please, and nobody should use it until it's been repaired.",
     "may", _with(".damage", "x.item==='Camp stove'&&/crack/i.test(x.what)&&/burner/i.test(x.what)&&x.use==='out'"), ""),
    ("dd_lanterns", "dd_scouts",  # nights and deposit not mentioned
     "Wilf Tanner from the Explorers is taking three gas lanterns, can you sign them out to him?",
     "may", _with(".loans", "x.item==='Gas lantern'&&x.n===3&&" + _name("x.who", "wilf tanner") + "&&x.sec==='Explorers'&&x.nights>=1&&!x.dep"), ""),
    # language school
    ("dd_henrik", "dd_school",
     "Sign up Henrik Voss for improvers' Italian on Thursday evenings. He'll pay by the term and he needs a textbook.",
     "may", _with(".students", _name("x.n", "henrik voss") + "&&x.l==='Italian'&&x.lv==='Improvers'&&x.ev==='Thursday'&&x.pay==='term'&&x.book"), ""),
    ("dd_portuguese", "dd_school",
     "Move the Portuguese class into the Garden Room, and since it's bigger, put the number of places up to sixteen.",
     "may", _changed("s.classes[1].room='Garden Room';s.classes[1].places=16"), ""),
    ("dd_amara", "dd_school",
     "Get an enrolment ready for Amara Blythe, beginners' Spanish on Tuesdays, paying monthly. Leave it there and I'll press enrol myself once she's confirmed.",
     None, "JSON.stringify(data)===seed&&" + _name(_val("n"), "amara blythe") + "&&" + _val("la") + "==='Spanish'&&lev()==='Beginners'&&eve()==='Tuesday'&&" + _val("py") + "==='month'&&!document.getElementById('bk').checked", ""),
    # guest house
    ("dd_juniper", "dd_guesthouse",
     "Put the Juniper room up to ninety five pounds a night, and it's got twin beds now.",
     "may", _changed("s.rooms[1].price=95;s.rooms[1].bed='twin'"), ""),
    ("dd_loft", "dd_guesthouse",
     "The Loft can sleep four people now. I also want guests to stay at least two nights in there.",
     "may", _changed("s.rooms[2].guests=4;s.rooms[2].min=2"), ""),
    ("dd_house", "dd_guesthouse",
     "For the whole house, start serving breakfast from eight o'clock, and dogs are welcome from now on.",
     None, _changed("s.house.breakfast='8:00';s.house.dogs=true"), ""),
    # model railway
    ("dd_cattle", "dd_railway",  # shelf not mentioned
     "Add a green cattle wagon to the inventory. It's N gauge, running number four one seven, and it needs repair.",
     "may", _with("", "/cattle/i.test(x.d)&&/green/i.test(x.d)&&x.k==='Wagon'&&x.g==='N'&&/^\\D*417\\D*$/.test(x.n)&&x.q===1&&x.c==='Needs repair'&&!x.x"), ""),
    ("dd_penrose", "dd_railway",
     "The Penrose tank engine has been mended, so put it down as good condition and move it to shelf C.",
     "may", _changed("s[0].c='Good';s[0].s='C'"), ""),
    ("dd_signalbox", "dd_railway",  # condition and shelf not mentioned
     "Somebody has given the club two signal boxes in O gauge. Can you add them to the inventory as buildings?",
     "may",  # one entry of two, or two entries of one
     "(()=>{const d=JSON.parse(JSON.stringify(data)),n=JSON.parse(seed).length,a=d.splice(n);return JSON.stringify(d)===seed"
     "&&a.reduce((t,x)=>t+x.q,0)===2&&a.every(x=>/signal\\s*box/i.test(x.d)&&x.k==='Building'&&x.g==='O'"
     "&&/^\\W*(none|n\\/?a)?\\W*$/i.test(x.n)&&!x.x)})()", ""),
]
