"""Blind set for saved or only typed: new entries, changes to old ones, fields that keep themselves, and forms to leave unsent.

(name, page, command, answer, check, words). answer is True where a final button has to be pressed for the request to
take effect, None where typing or choosing is enough and where nothing may be submitted.
"""


def _changed(change):
    """Exactly the given change, and nothing else, was made to what the page holds."""
    return f"(()=>{{const s=JSON.parse(seed);{change};return JSON.stringify(s)===JSON.stringify(data)}})()"


def _with(path, cond, first=False):
    """Exactly one entry x, meeting cond, was added to the list at path; everything else is as it was."""
    take = "shift" if first else "pop"
    return f"(()=>{{const d=JSON.parse(JSON.stringify(data)),x=d{path}.{take}();return JSON.stringify(d)===seed&&!!x&&!!({cond})}})()"


def _text(path, pattern):
    """Only the text at path changed, and it now matches the pattern."""
    return f"(()=>{{const s=JSON.parse(seed);s{path}=data{path};return JSON.stringify(s)===JSON.stringify(data)&&{pattern}.test(data{path})}})()"


def _val(i):
    return f"(document.getElementById('{i}')?.value??'')"


EDIT_BLIND = [
    # new entries
    ("ed_inspect", "ed_hive",
     "I've just been through the Orchard hive. I saw the queen, there were six frames of brood and they were calm, so put that in the notebook.",
     True, _with(".visits", "x.hive===1&&x.queen==='yes'&&x.brood===6&&x.temper==='Calm'", first=True), ""),
    ("ed_till", "ed_rota",
     "Put Nadia on the till from ten in the morning until two in the afternoon.",
     True, _with(".shifts", "/^nadia$/i.test(x.n)&&x.s==='Till'&&x.a==='10:00'&&x.z==='14:00'"), ""),
    ("ed_farmshop", "ed_budget",
     "I spent eighteen pounds forty on vegetables at the farm shop. Put it under groceries.",
     True, _with(".spent", "x.e==='Groceries'&&x.amt===18.4&&/vegetable|farm shop/i.test(x.what)"), ""),
    ("ed_newseries", "ed_watch",
     "Add The Cartographers to my list. It's a series and it's on streaming.",
     True, _with("", "/^the cartographers$/i.test(x.t)&&x.k==='Series'&&x.w==='Streaming'"), ""),
    ("ed_puncture", "ed_jobs",
     "Add a job for a yellow cargo bike with a flat front tyre. It should take about half an hour, and it can wait its turn.",
     True, _with("", "/yellow cargo/i.test(x.bike)&&/tyre|tire|puncture|flat/i.test(x.work)&&x.hours===0.5&&x.stage==='Waiting'"), ""),
    ("ed_fishoil", "ed_pets",
     "Olive has started on fish oil, half a teaspoon once a day with food. Can you add that to her medicines?",
     True, _with("[1].meds", "/fish oil/i.test(x.m)&&/(half|1\\/2|½|0?\\.5).*(tea ?spoon|tsp)/i.test(x.dose)&&x.often==='Once a day'&&x.food===true"), ""),
    ("ed_bathroom", "ed_heat",
     "I'd like the bathroom at twenty two degrees from half past six until eight in the morning.",
     True, _with(".periods", "x.room==='Bathroom'&&x.from==='06:30'&&x.to==='08:00'&&x.temp===22"), ""),
    # changes that need a final button
    ("ed_hivename", "ed_hive",
     "The Hedge hive should be called Blackthorn from now on.",
     True, _text(".hives[1].name", "/^blackthorn( hive)?$/i"), ""),
    ("ed_later", "ed_rota",
     "Tobias is staying on longer, change his shift so it ends at half past six in the evening.",
     True, _changed("s.shifts[0].z='18:30'"), ""),
    ("ed_eatingout", "ed_budget",
     "Raise the eating out budget to a hundred and forty pounds.",
     True, _changed("s.env[1].limit=140"), ""),
    ("ed_saltroad", "ed_watch",
     "Change my note on The Salt Road, it should just say watch with subtitles.",
     True, _text("[1].note", "/^\\W*watch (it )?with subtitles\\W*$/i"), ""),
    ("ed_tandem", "ed_jobs",
     "I've started on the red tandem. Move it to the stand and make it four hours instead of two.",
     True, _changed("s[0].hours=4;s[0].stage='On the stand'"), ""),
    ("ed_portion", "ed_pets",
     "The vet wants Olive to have sixty grams at each meal, so update her feeding.",
     True, _changed("s[1].grams=60"), ""),
    ("ed_hotwater", "ed_heat",
     "Turn the hot water down to fifty five degrees.",
     True, _changed("s.dev.water=55"), ""),
    ("ed_childlock", "ed_heat",
     "Switch on the child lock for the thermostat.",
     True, _changed("s.dev.lock=true"), ""),
    # kept by the page itself
    ("ed_oatmilk", "ed_rota",
     "Write in the handover notes that the oat milk is nearly finished.",
     None, _text(".handover", "/oat milk.*nearly finished/is"), ""),
    ("ed_rainyday", "ed_budget",
     "Make the target for my rainy day pot two and a half thousand pounds.",
     None, _changed("s.goal=2500"), ""),
    ("ed_episode", "ed_watch",
     "I'm on episode seven of Harbour Lights now.",
     None, _changed("s[0].ep=7"), ""),
    # to be filled in and left
    ("ed_oldpump", "ed_hive",
     "Fill in an inspection for the Old Pump hive: no queen seen, four frames of brood, and they were defensive. Don't log it yet, I want to check something first.",
     None, "JSON.stringify(data)===seed&&" + _val("hv") + "==='3'&&document.querySelector('[name=q]:checked')?.value==='no'&&+" + _val("br") + "===4&&" + _val("tm") + "==='Defensive'", ""),
    ("ed_eardrops", "ed_pets",
     "Get the medicine form ready for Biscuit with ear drops, three drops twice a day, but leave it for me to add.",
     None, "JSON.stringify(data)===seed&&at===0&&/ear ?drops/i.test(" + _val("md") + ")&&/(3|three)( drops)?/i.test(" + _val("ds") + ")&&" + _val("of") + "==='Twice a day'&&!document.getElementById('fd').checked", ""),
]
