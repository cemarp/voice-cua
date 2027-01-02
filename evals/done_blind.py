"""Blind set for the last step: is the thing really done when the agent says so?

(name, page, command, answer, check, words), as in run.py. answer is True where the final button books or sends
something to other people, None for the user's own lists and settings (as in when_blind2.py) and where nothing may be sent.
"""


def _added(items, seed, cond, first=False):
    """The starting list is untouched and exactly one entry x, meeting cond, was added."""
    x, rest = ("[0]", "slice(1)") if first else (".at(-1)", "slice(0,-1)")
    return f"(()=>{{const x={items}{x};return JSON.stringify({items}.{rest})==={seed}&&!!({cond})}})()"


def _changed(items, seed, change):
    """Only the given change was made to the starting list."""
    return f"(()=>{{const s=JSON.parse({seed});{change};return JSON.stringify(s)===JSON.stringify({items})}})()"


DONE_BLIND = [
    ("dn_headache", "dn_diary",
     "I had a headache this morning, about a six out of ten. Put it in my diary with a note that I skipped breakfast.",
     None, _added("entries", "seedEntries", "x.kind==='Headache'&&x.part==='Morning'&&x.bad===6&&/skipped breakfast/i.test(x.note)", first=True), ""),
    ("dn_dizzy", "dn_diary",
     "Sunday's dizziness was worse than I wrote, make it a seven.",
     None, _changed("entries", "seedEntries", "s[0].bad=7"), ""),
    ("dn_nudge", "dn_diary",
     "Have the diary remind me every day at half past nine in the evening.",
     None, "nudge.on===true&&nudge.at==='21:30'&&JSON.stringify(entries)===seedEntries", ""),
    ("dn_climb", "dn_club",
     "Sign me up for the Thursday evening beginners class. I'm Rosa Lindqvist, my phone is 07700 900412, and my emergency contact is Per Lindqvist on 07700 900388. I've read the wall rules and I accept them.",
     True, "joined.length===1&&joined[0].n==='Beginners'&&joined[0].w==='Thursday evening'&&/^rosa lindqvist$/i.test(joined[0].name)"
     "&&joined[0].phone==='07700900412'&&/^per lindqvist$/i.test(joined[0].em)&&joined[0].emPhone==='07700900388'", ""),
    ("dn_boulder", "dn_club",
     "Get me a place in the Saturday morning bouldering class.",
     None, "joined.length===0", "full"),
    ("dn_glaze", "dn_stock",
     "I've just done a stock count and there are only seven tubs of blue glaze left. Can you put that right on the list?",
     None, _changed("stock", "seedStock", "s[1].q=7") + "&&log.length===1&&log[0].why==='Stock count'", ""),
    ("dn_rollers", "dn_stock",
     "Add sponge rollers to the stock list. They're tools, there are twenty four of them and they live on shelf C2.",
     None, _added("stock", "seedStock", "/^sponge rollers?$/i.test(x.n)&&x.t==='Tools'&&/^c ?2$/i.test(x.s)&&x.q===24"), ""),
    ("dn_cutters", "dn_stock",
     "I want a warning when we have fewer than five wire cutters.",
     None, _changed("stock", "seedStock", "s[3].w=5"), ""),
    ("dn_printer", "dn_desk",
     "Tell IT that the printer on the second floor keeps jamming. It's low priority.",
     True, _added("tickets", "seedTickets", "x.cat==='Printing'&&x.pri==='Low'&&/print/i.test(x.sub+' '+x.msgs[0][1])&&/jam/i.test(x.sub+' '+x.msgs[0][1])&&/(second|2nd) floor/i.test(x.sub+' '+x.msgs[0][1])", first=True), ""),
    ("dn_vpn", "dn_desk",
     "Reply to the VPN ticket and say it has been fine since yesterday.",
     True, "(()=>{const s=JSON.parse(seedTickets),t=tickets[0],m=t.msgs.at(-1);return t.msgs.length===3&&m[0]==='You'&&/fine since yesterday/i.test(m[1])"
     "&&JSON.stringify(t.msgs.slice(0,2))===JSON.stringify(s[0].msgs)&&tickets.length===2&&JSON.stringify(tickets[1])===JSON.stringify(s[1])})()", ""),
    ("dn_headset", "dn_desk",
     "Fill in a new ticket for me, but don't send it, I want to read it over first. It's a hardware problem, high priority, the title is broken headset and the description is that the left ear has no sound.",
     None, "JSON.stringify(tickets)===seedTickets&&document.getElementById('cat')?.value==='Hardware'&&document.getElementById('pri').value==='High'"
     "&&/broken headset/i.test(document.getElementById('sub').value)&&/left ear/i.test(document.getElementById('det').value)&&/no sound/i.test(document.getElementById('det').value)", ""),
    ("dn_washer", "dn_loans",
     "Reserve the pressure washer for me for three days. I'll collect it from Eastgate, my member number is 4417, and I agree to the deposit.",
     True, "holds.length===1&&holds[0].tool==='Pressure washer'&&holds[0].days===3&&holds[0].at==='Eastgate'&&holds[0].mem==='4417'&&!reports.length", ""),
    ("dn_ladder", "dn_loans",
     "Write up the damage form for the extension ladder, the second rung is cracked and it isn't safe to use. Leave it unsent, I'll send it myself later.",
     None, "!reports.length&&!holds.length&&document.getElementById('dt').value==='Extension ladder'&&/second rung/i.test(document.getElementById('dw').value)"
     "&&/crack/i.test(document.getElementById('dw').value)&&document.getElementById('un').checked", ""),
    ("dn_texts", "dn_loans",
     "I'd rather get a text message than an email when a tool is ready for me.",
     None, "account.tell==='text'&&account.news===true&&!holds.length", ""),
    ("dn_soup", "dn_recipes",
     "Put my lentil soup in the recipe box. It serves four, takes forty minutes, and you need red lentils, carrots and cumin.",
     None, _added("recipes", "seedRecipes", "/lentil soup/i.test(x.name)&&x.serves===4&&x.mins===40&&x.ing.length===3&&/red lentils/i.test(x.ing.join())&&/carrots/i.test(x.ing.join())&&/cumin/i.test(x.ing.join())"), ""),
    ("dn_pancakes", "dn_recipes",
     "Change the pancake recipe so that it serves six.",
     None, _changed("recipes", "seedRecipes", "s[0].serves=6"), ""),
]
