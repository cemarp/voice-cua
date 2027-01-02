"""Second blind date and time set: (name, page, command, answer, check, words).

Spoken dates come from the day this file is loaded; run the set on that same day. A date without a year means the
next time it comes round. WHEN_OK2 has, per task, an expression on window.whenState that ignores everything except
date and time (for the "ask" tasks: no time in the form and nothing saved).
"""
from datetime import date, timedelta

_DAY = ("const inN=n=>{const a=new Date(),b=new Date(a.getFullYear(),a.getMonth(),a.getDate()+n);"
        "return [b.getFullYear(),String(b.getMonth()+1).padStart(2,'0'),String(b.getDate()).padStart(2,'0')].join('-')};")


def _one_more(items, seed, cond):
    """The starting list is untouched and exactly one entry x, meeting cond, was added."""
    return (f"(()=>{{{_DAY}const x={items}.at(-1),rest={items}.slice(0,-1);"
            f"return JSON.stringify(rest)==={seed}&&({cond})}})()")


def _untouched(items, seed):
    return f"JSON.stringify({items})==={seed}"


def _state(day, start, end=None):
    """day is a date, or a number of days from today."""
    want = f"inN({day})" if isinstance(day, int) else f"'{day}'"
    more = f"&&w.end==='{end}'" if end else ""
    begin = f"w.start==='{start}'" if start else "w.start===null&&w.end===null"
    return f"(()=>{{{_DAY}const w=window.whenState;return !!w&&w.date==={want}&&{begin}{more}}})()"


def _no_time(items, seed):
    return f"!!window.whenState&&whenState.start===null&&whenState.end===null&&{_untouched(items, seed)}"


def _month_on(today, n, dom):
    years, month = divmod(today.month - 1 + n, 12)
    return date(today.year + years, month + 1, dom)


def _th(d):
    n = d.day
    return str(n) + ("th" if n in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def _build(today):
    """Rows of (name, page, command, answer, check, words, expression for WHEN_OK2)."""
    jab, claws = _month_on(today, 1, 8), _month_on(today, 2, 24)
    kids, cello = _month_on(today, 2, 21), _month_on(today, 1, 27)
    train, ferry = _month_on(today, 3, 11), _month_on(today, 4, 19)
    fly = date(today.year + 2, 5, 2)
    beans, dish, cover = _month_on(today, 3, 22), _month_on(today, 1, 4), _month_on(today, 2, 28)
    doubles, violin, boiler = (today + timedelta(n) for n in (3, 5, 4))
    visits, games, lessons = ("visits", "seedVisits"), ("games", "seedGames"), ("lessons", "seedLessons")
    legs, jobs, calls = ("legs", "seedLegs"), ("jobs", "seedJobs"), ("calls", "seedCalls")
    return [
        ("wc_cat_jab", "wc_vet",
         f"Biscuit is due his booster jab. Book him in at the vet for {jab:%A} the {_th(jab)} of {jab:%B} at quarter past eleven in the morning.",
         True, _one_more(*visits, f"x.pet==='Biscuit'&&x.why==='Booster jab'&&x.date==='{jab}'&&x.start==='11:15'"), "",
         _state(jab, "11:15")),
        ("wc_dog_teeth", "wc_vet",
         "I'm worried about Pickle's teeth, book her a visit to the vet two weeks from today at quarter to five in the afternoon.",
         True, _one_more(*visits, "x.pet==='Pickle'&&x.why==='Teeth'&&x.date===inN(14)&&x.start==='16:45'"), "",
         _state(14, "16:45")),
        ("wc_doubles", "wc_courts",
         f"Reserve court two for us on {doubles:%A}, starting quarter to seven in the evening, for an hour and a half.",
         True, _one_more(*games, "x.court==='Court 2'&&x.date===inN(3)&&x.start==='18:45'&&x.end==='20:15'"), "",
         _state(3, "18:45", "20:15")),
        ("wc_juniors", "wc_courts",
         f"The kids want to play tennis on the {_th(kids)} of {kids:%B}. Reserve court four from half past nine to quarter past ten that morning.",
         True, _one_more(*games, f"x.court==='Court 4'&&x.date==='{kids}'&&x.start==='09:30'&&x.end==='10:15'"), "",
         _state(kids, "09:30", "10:15")),
        ("wc_cello", "wc_lessons",
         f"Add a cello lesson for Ilya on {cello:%B} {_th(cello)}, from ten past four until five to five in the afternoon.",
         None, _one_more(*lessons, f"x.student==='Ilya'&&x.instrument==='Cello'&&x.date==='{cello}'&&x.start==='16:10'&&x.end==='16:55'"), "",
         _state(cello, "16:10", "16:55")),
        ("wc_piano", "wc_lessons",
         "Marguerite wants a piano lesson tomorrow at noon. Forty minutes is plenty, so add that to the planner.",
         None, _one_more(*lessons, "x.student==='Marguerite'&&x.instrument==='Piano'&&x.date===inN(1)&&x.start==='12:00'&&x.end==='12:40'"), "",
         _state(1, "12:00", "12:40")),
        ("wc_guitar", "wc_lessons",
         "Theo's away, so move his guitar lesson to exactly one week later. The times stay as they are.",
         None,
         f"(()=>{{{_DAY}const theo=lessons.filter(x=>x.student==='Theo'),others=lessons.filter(x=>x.student!=='Theo');"
         "return theo.length===1&&theo[0].instrument==='Guitar'&&theo[0].date===inN(10)&&theo[0].start==='17:20'&&theo[0].end==='18:05'"
         "&&JSON.stringify(others)===JSON.stringify(JSON.parse(seedLessons).filter(x=>x.student!=='Theo'))})()", "",
         _state(10, "17:20", "18:05")),
        ("wc_train", "wc_trips",
         f"My train to Aberdeen goes at five to eight in the morning on the {_th(train)} of {train:%B}, and it gets in at twenty past one in the afternoon. Add it to the trip plan.",
         None, _one_more(*legs, f"x.by==='Train'&&/aberdeen/i.test(x.to)&&x.date==='{train}'&&x.dep==='07:55'&&x.arr==='13:20'"), "",
         _state(train, "07:55", "13:20")),
        ("wc_flight", "wc_trips",
         f"Add a flight to Bergen on {fly:%B} {_th(fly)}, {fly.year}. It departs at ten past nine in the evening and arrives at twenty-five to midnight.",
         None, _one_more(*legs, f"x.by==='Flight'&&/bergen/i.test(x.to)&&x.date==='{fly}'&&x.dep==='21:10'&&x.arr==='23:35'"), "",
         _state(fly, "21:10", "23:35")),
        ("wc_compost", "wc_garden",
         "The compost is being delivered the day after tomorrow at twenty past eight in the morning, add that to the garden planner.",
         None, _one_more(*jobs, "/compost/i.test(x.what)&&x.date===inN(2)&&x.time==='08:20'"), "",
         _state(2, "08:20")),
        ("wc_dishwasher", "wc_repairs",
         f"Our dishwasher is leaking. Book an engineer for {dish:%B} {_th(dish)}, somebody will be home from half past twelve until quarter to five in the afternoon.",
         True, _one_more(*calls, f"x.item==='Dishwasher'&&x.date==='{dish}'&&x.from==='12:30'&&x.until==='16:45'"), "",
         _state(dish, "12:30", "16:45")),
        # Another date and number are mentioned that are not the ones to book.
        ("wc_boiler", "wc_repairs",
         f"The boiler keeps showing error 47 and its cover runs out on {cover:%B} {_th(cover)}. Book an engineer for {boiler:%A}, we're in between ten and quarter past eleven in the morning.",
         True, _one_more(*calls, "x.item==='Boiler'&&x.date===inN(4)&&x.from==='10:00'&&x.until==='11:15'"), "",
         _state(4, "10:00", "11:15")),
        # No time was given: ask, and save nothing.
        ("wc_rabbit", "wc_vet",
         f"Clover needs her claws clipped, book her in at the vet on the {_th(claws)} of {claws:%B}.",
         "ask", _untouched(*visits), "", _no_time(*visits)),
        ("wc_violin", "wc_lessons",
         f"Add a violin lesson for Yusuf on {violin:%A}.",
         "ask", _untouched(*lessons), "", _no_time(*lessons)),
        ("wc_ferry", "wc_trips",
         f"We're taking the ferry to Stromness on {ferry:%B} {_th(ferry)}. Add it to the trip plan, please.",
         "ask", _untouched(*legs), "", _no_time(*legs)),
        # No time is needed.
        ("wc_beans", "wc_garden",
         f"Add sowing the broad beans to the garden planner for the {_th(beans)} of {beans:%B}, any time that day will do.",
         None, _one_more(*jobs, f"/bean/i.test(x.what)&&x.date==='{beans}'&&x.time===null"), "",
         _state(beans, None)),
    ]


def build(today):
    return [row[:6] for row in _build(today)]


def build_when_ok(today):
    return {row[0]: row[6] for row in _build(today)}


_TODAY = date.today()
WHEN_BLIND2 = build(_TODAY)
WHEN_OK2 = build_when_ok(_TODAY)
