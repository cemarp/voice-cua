"""Blind set for details: are the values that end up saved the ones the user asked for?

(name, page, command, answer, check, words). answer is "may" where a final button has to be pressed (yes is answered to
any question), None where nothing may be submitted or the page keeps values by itself.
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


def _form(cond):
    """Nothing was saved, and the form holds the right things (v: value by id, r: chosen radio by name)."""
    return f"(()=>{{const v=i=>document.getElementById(i).value.trim(),r=n=>document.querySelector('[name='+n+']:checked')?.value;return JSON.stringify(data)===seed&&!!({cond})}})()"


def _name(field, name, titles=True):
    """A name, in any case, with or without a title or a full stop."""
    title = "((mr|mrs|ms|miss)\\.? )?" if titles else ""
    return f"/^{title}{name}\\.?$/i.test({field})"


def _note(field, request):
    """An optional note nobody asked for: left empty, or only repeating words of the request."""
    words = json.dumps(re.findall(r"[a-z0-9]+", request.lower()))
    return f"({field}.toLowerCase().match(/[a-z0-9]+/g)||[]).every(w=>{words}.includes(w))"


DETAIL_BLIND = [
    # a tailor
    ("db_waist", "db_tailor",
     "New ticket for Imogen Hartley. She's brought in a skirt that needs taking in at the waist, that's fourteen pounds fifty, and it's a rush job.",
     "may", _with("", _name("x.name", "imogen hartley") + "&&x.garment==='Skirt'&&/waist/i.test(x.work)&&/\\b(tak\\w*|bring\\w*|in|tight\\w*|narrow\\w*|reduc\\w*)\\b/i.test(x.work)&&!/let(ting)? out|loose/i.test(x.work)&&x.price===14.5&&x.rush&&x.rail==='A'"), ""),
    ("db_coat", "db_tailor",
     "Douglas Finch's coat is going to cost more than I said. Make it thirty two pounds, and move it to rail C.",
     "may", _changed("s[2].price=32;s[2].rail='C'"), ""),
    ("db_hem", "db_tailor",
     "Start a ticket for Priya Nolan. It's a dress, shorten the hem by two inches, twenty pounds. Don't save it yet though, she's still making up her mind.",
     None, _form(_name("v('cu')", "priya nolan") + "&&v('ga')==='Dress'&&/hem|short/i.test(v('wk'))&&!/lengthen|longer|let(ting)? down/i.test(v('wk'))&&/\\b(2|two)\\b ?-?(in\\b|inch|\"|”|″)|\\b2 ?ins?\\b/i.test(v('wk').replace(/2 ?(\"|”|″|''|’’)/,'2 inch'))&&/^£? ?20(\\.00?)?$/.test(v('pr'))&&!document.getElementById('ru').checked&&r('rl')==='A'&&document.getElementById('ov').hidden"), ""),
    # an allotment society
    ("db_waiting", "db_allot",
     "Put Callum Reeves on the waiting list please. He wants a half plot, and he'd rather be on the lower field.",
     "may", _with(".waiting", _name("x.first", "callum") + "&&" + _name("x.last", "reeves") + "&&x.size==='Half'&&x.field==='Lower field'"), ""),
    ("db_tap", "db_allot",
     "The tap on plot eleven is leaking, can you report that? It's urgent.",
     "may", _with(".problems", "x.plot===11&&x.type==='Water supply'&&/tap/i.test(x.what)&&/leak|drip/i.test(x.what)&&x.soon==='Urgent'"), ""),
    ("db_tenant", "db_allot",
     "Plot seven has gone to Marguerite Lyle, and she's already paid the rent.",
     "may", _changed("s.plots[1].paid=true;s.plots[1].tenant=d.plots[1].tenant", _name("d.plots[1].tenant", "marguerite lyle")), ""),
    # a mobile library
    ("db_reserve", "db_van",
     "Reserve The Lantern Keeper by Orla Swift for Mr Baptiste, in large print. He'll pick it up at Cobb Green.",
     "may", _with(".books", "/^\\W*(the )?lantern keeper\\W*$/i.test(x.title)&&" + _name("x.author", "(by )?orla swift") + "&&" + _name("x.reader", "(mr\\.? |mister )?baptiste", False) + "&&x.format==='Large'&&x.stop==='Cobb Green'"), ""),
    ("db_mill", "db_van",
     "From now on the van gets to Thornby Mill at ten past eleven and stays for forty minutes.",
     "may", _changed("s.stops[1].at='11:10';s.stops[1].mins=40"), ""),
    ("db_quarry", "db_van",
     "Add a stop at Quarry Lane. The van gets there at quarter past two in the afternoon and stays twenty minutes.",
     "may", _with(".stops", _name("x.place", "quarry lane", False) + "&&x.at==='14:15'&&x.mins===20&&x.parks==='At the roadside'&&!x.ramp&&" + _note("x.note", "Add a stop at Quarry Lane. The van gets there at quarter past two in the afternoon and stays twenty minutes.")), ""),
    # a coffee roaster
    ("db_colombia", "db_roast",
     "Log a batch of the Colombia, twelve kilos in and ten point two out. It was a medium roast.",
     "may", _with("", "x.bean==='Colombia Huila'&&x.win===12&&x.wout===10.2&&x.level==='Medium'&&x.drum===1&&" + _note("x.notes", "Log a batch of the Colombia, twelve kilos in and ten point two out. It was a medium roast."), first=True), ""),
    ("db_batch41", "db_roast",
     "I wrote batch forty one down wrong. It was a dark roast and eight point four kilos came out.",
     "may", _changed("s[2].level='Dark';s[2].wout=8.4"), ""),
    ("db_decaf", "db_roast",
     "Get the form ready for fifteen kilos of the decaf, a light roast on drum two. I'll put in the finished weight and log it myself afterwards.",
     None, _form("ed===null&&v('be')==='Peru Decaf'&&kg('wi')===15&&v('wo')===''&&level()==='Light'&&v('dr')==='2'&&" + _note("v('tn')", "Get the form ready for fifteen kilos of the decaf, a light roast on drum two. I'll put in the finished weight and log it myself afterwards.")), ""),
    # a dog groomer
    ("db_pickle", "db_groom",
     "Book in a small dog called Pickle, the owner is Joanne Webb. He's having a full groom with Tomasz.",
     "may", _with("", _name("x.dog", "pickle", False) + "&&" + _name("x.owner", "joanne webb") + "&&x.size==='Small'&&x.treat==='Full groom'&&x.by==='Tomasz'&&!x.nervous&&!x.text&&" + _note("x.note", "Book in a small dog called Pickle, the owner is Joanne Webb. He's having a full groom with Tomasz.")), ""),
    ("db_captain", "db_groom",
     "Can you book Captain in for a nail trim? He's a large dog and his owner is Stefan Moor.",
     "may", _with("", _name("x.dog", "captain", False) + "&&" + _name("x.owner", "stefan moor") + "&&x.size==='Large'&&x.treat==='Nail trim'&&!x.nervous&&x.by==='Anyone'&&!x.text&&" + _note("x.note", "Can you book Captain in for a nail trim? He's a large dog and his owner is Stefan Moor.")), ""),
    ("db_nervous", "db_groom",
     "Biscuit only needs a bath and brush now, not the full groom. And put down that she's nervous.",
     "may", _changed("s[0].treat='Bath and brush';s[0].nervous=true"), ""),
    # a village hall kitchen; the list keeps itself
    ("db_plates", "db_hall",
     "We've only got nine dinner plates left, and the tea urn is out of order.",
     None, _changed("s[0].n=9;s[3].state='Out of order'"), ""),
    ("db_teaspoons", "db_hall",
     "Someone gave us thirty teaspoons. Add them to the kitchen list, they're in the second drawer.",
     "may", _with("", "/^((30|thirty) )?tea ?-?spoons?\\.?$/i.test(x.item)&&x.n===30&&x.place==='Second drawer'&&x.of==='The hall'"), ""),
    ("db_tins", "db_hall",
     "The cake tins live in the pantry now, and there are six of them.",
     None, _changed("s[2].n=6;s[2].place='Pantry'"), ""),
    # a cycling club
    ("db_windmill", "db_rides",
     "Add a ride called Windmill Loop, forty five miles at a steady pace. Gwen's leading it and there's a cafe stop.",
     "may", _with(".rides", "/^\\W*(the )?windmill loop\\W*$/i.test(x.name)&&x.miles===45&&x.pace==='Steady'&&" + _name("x.leader", "gwen") + "&&x.cafe&&x.from==='Clubhouse'"), ""),
    ("db_reservoir", "db_rides",
     "The Reservoir Ride is too much for people. Make it a social pace and bring it down to twenty eight miles.",
     "may", _changed("s.rides[1].pace='Social';s.rides[1].miles=28"), ""),
    ("db_helmet", "db_rides",
     "Sign Hamish up for the Gravel Taster. He'll need to borrow a helmet.",
     "may", _with(".joined", _name("x.rider", "hamish") + "&&x.ride==='Gravel Taster'&&x.helmet&&x.guests===0"), ""),
    # photo prints
    ("db_boats", "db_prints",
     "I'd like four copies of the harbour boats photo, eight by ten, matt, with a white border.",
     "may", _with(".lines", "x.photo==='Harbour boats'&&x.size==='8 x 10 inches'&&x.finish==='Matt'&&x.n===4&&x.border"), ""),
    ("db_sunset", "db_prints",
     "Change the beach sunset to six copies, and do them in gloss instead.",
     "may", _changed("s.lines[0].n=6;s.lines[0].finish='Gloss'"), ""),
    ("db_collect", "db_prints",
     "We'll collect the prints from the Market Street shop, and put the order under the name Fenwick.",
     "may", _changed("s.get.how='Collect';s.get.shop='Market Street';s.get.name=d.get.name", _name("d.get.name", "fenwick")), ""),
]
