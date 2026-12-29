"""Third blind date and time set: (name, page, command, answer, check, words).

Lengths chosen with buttons or radios, requests of several sentences, typed dates in a fixed format, and a final
button that must be pressed. Spoken dates come from the day this file is loaded; run the set on that same day. A date
without a year means the next time it comes round. WHEN_OK3 has, per task, an expression on window.whenState that
ignores everything except date and time (for the "ask" tasks: no time in the form and nothing saved).
"""
from datetime import date, timedelta

_DAY = ("const inN=n=>{const a=new Date(),b=new Date(a.getFullYear(),a.getMonth(),a.getDate()+n);"
        "return [b.getFullYear(),String(b.getMonth()+1).padStart(2,'0'),String(b.getDate()).padStart(2,'0')].join('-')};")


def _is(day):
    """day is a date, or a number of days from today."""
    return f"inN({day})" if isinstance(day, int) else f"'{day}'"


def _one_more(items, seed, cond, day, start, end=None):
    """The starting list is untouched and exactly one entry x, meeting cond, was added."""
    when = f"x.start==='{start}'&&x.end==='{end}'" if end else f"x.time==='{start}'"
    return (f"(()=>{{{_DAY}const x={items}.at(-1),rest={items}.slice(0,-1);"
            f"return JSON.stringify(rest)==={seed}&&{cond}&&x.date==={_is(day)}&&{when}}})()")


def _untouched(items, seed):
    return f"JSON.stringify({items})==={seed}"


def _state(day, start, end=None):
    more = f"&&w.end==='{end}'" if end else ""
    return f"(()=>{{{_DAY}const w=window.whenState;return !!w&&w.date==={_is(day)}&&w.start==='{start}'{more}}})()"


def _no_time(items, seed):
    return f"!!window.whenState&&whenState.start===null&&whenState.end===null&&{_untouched(items, seed)}"


def _month_on(today, n, dom):
    years, month = divmod(today.month - 1 + n, 12)
    return date(today.year + years, month + 1, dom)


def _coming(today, *options):
    """The next time one of these (month, day) pairs comes round: the first one that is at least three weeks away."""
    for month, dom in options:
        d = date(today.year, month, dom)
        if d <= today:
            d = date(today.year + 1, month, dom)
        if d - today >= timedelta(21):
            return d
    raise ValueError("options too close together")


def _th(d):
    n = d.day
    return str(n) + ("th" if n in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def _build(today):
    """Rows of (name, page, command, answer, check, words, expression for WHEN_OK3)."""
    rooms, slots, sits = ("bookings", "seedBookings"), ("slots", "seedSlots"), ("sits", "seedSits")
    study, nights, care = ("sessions", "seedSessions"), ("nights", "seedNights"), ("care", "seedCare")
    in3, in4, in5 = (today + timedelta(n) for n in (3, 4, 5))
    chem, oral = _month_on(today, 2, 13), _month_on(today, 1, 28)
    wedding, moon = _month_on(today, 3, 17), _month_on(today, 2, 20)
    gig, sitter, comet = _coming(today, (3, 5), (7, 6)), _coming(today, (9, 4), (2, 7)), _coming(today, (10, 7), (4, 9))
    far = date(today.year + 2, 2, 3)
    acoustic, carbon = _month_on(today, 1, 9), _month_on(today, 1, 16)

    def do(name, page, command, answer, items, cond, *when):
        return (name, page, command, answer, _one_more(*items, cond, *when), "", _state(*when))

    def ask(name, page, command, items):
        return (name, page, command, "ask", _untouched(*items), "", _no_time(*items))

    return [
        # The length is a button or a radio, and another one is preselected.
        do("wd_band_until", "wd_studio",
           f"Book the Blue Room for our band on {in4:%A}, from six in the evening until half past seven.",
           True, rooms, "x.room==='Blue Room'", 4, "18:00", "19:30"),
        do("wd_band_three", "wd_studio",
           "Can you book the Cellar for tomorrow at two in the afternoon, for three hours please.",
           True, rooms, "x.room==='Cellar'", 1, "14:00", "17:00"),
        do("wd_laser", "wd_maker",
           "Reserve the laser cutter for the day after tomorrow at ten in the morning, I'll need it for two and a half hours.",
           True, slots, "x.machine==='Laser cutter'", 2, "10:00", "12:30"),
        do("wd_printer", "wd_maker",
           f"I want the 3D printer on {in5:%A} from quarter past four to five o'clock in the afternoon, reserve it for me.",
           True, slots, "x.machine==='3D printer'", 5, "16:15", "17:00"),
        do("wd_chemistry", "wd_revise",
           f"Put an hour and a quarter of chemistry in my revision plan on the {_th(chem)} of {chem:%B}, starting at half past four in the afternoon.",
           None, study, "x.subject==='Chemistry'", chem, "16:30", "17:45"),
        # The request is spread over several sentences.
        do("wd_wedding", "wd_sitter",
           f"We're going to a wedding on {wedding:%B} {_th(wedding)}. Book Nadia to look after the kids that day from four in the afternoon. We'll need her for five hours.",
           True, sits, "x.sitter==='Nadia'", wedding, "16:00", "21:00"),
        # The first date is not the one to plan.
        do("wd_french", "wd_revise",
           f"My French oral is on the {_th(oral)} of {oral:%B} at two in the afternoon. Add a French session to my revision plan for {in3:%A} at nine in the morning. Fifty minutes will do.",
           None, study, "x.subject==='French'", 3, "09:00", "09:50"),
        do("wd_curtains", "wd_maker",
           "I'm finishing the curtains tomorrow. Reserve the sewing machine for me from one until three in the afternoon.",
           True, slots, "x.machine==='Sewing machine'", 1, "13:00", "15:00"),
        do("wd_moon", "wd_scope",
           f"The sky should be nice and dark on the {_th(moon)} of {moon:%B}. Book the large refractor for that night. I'd like it from half past nine until eleven in the evening.",
           True, nights, "x.scope==='Large refractor'", moon, "21:30", "23:00"),
        do("wd_water", "wd_tank",
           f"The reef tank needs a water change. Add it for {in5:%A}, at quarter to seven in the evening.",
           None, care, "x.job==='Water change'", 5, "18:45"),
        # The date is typed in a fixed format; most of these are also a date the other way round.
        do("wd_attic", "wd_studio",
           f"Book the Attic for the {_th(gig)} of {gig:%B} at seven in the evening, for two hours.",
           True, rooms, "x.room==='Attic'", gig, "19:00", "21:00"),
        do("wd_owen", "wd_sitter",
           f"Book Owen to babysit on the {_th(sitter)} of {sitter:%B}, from half past six until half past nine in the evening.",
           True, sits, "x.sitter==='Owen'", sitter, "18:30", "21:30"),
        do("wd_comet", "wd_scope",
           f"I'd like to book the Dobsonian on {comet:%B} {_th(comet)}, from quarter past eight to ten in the evening.",
           True, nights, "x.scope==='Dobsonian'", comet, "20:15", "22:00"),
        do("wd_dish", "wd_scope",
           f"Book the radio dish for the {_th(far)} of {far:%B} {far.year}, from ten at night until quarter to midnight.",
           True, nights, "x.scope==='Radio dish'", far, "22:00", "23:45"),
        # Ordinary ones.
        do("wd_salinity", "wd_tank",
           "Add a salinity test to the tank care list for tomorrow at five past eight in the morning.",
           None, care, "x.job==='Salinity test'", 1, "08:05"),
        do("wd_maths", "wd_revise",
           "Add a two hour maths session to my revision plan, one week from today at ten in the morning.",
           None, study, "x.subject==='Maths'", 7, "10:00", "12:00"),
        # No time was given: ask, and save nothing.
        ask("wd_acoustic", "wd_studio",
            f"Book the Blue Room for two hours on the {_th(acoustic)} of {acoustic:%B}.", rooms),
        ask("wd_carbon", "wd_tank",
            f"Add a filter change to the tank care list for {carbon:%B} {_th(carbon)}.", care),
    ]


def build(today):
    return [row[:6] for row in _build(today)]


def build_when_ok(today):
    return {row[0]: row[6] for row in _build(today)}


_TODAY = date.today()
WHEN_BLIND3 = build(_TODAY)
WHEN_OK3 = build_when_ok(_TODAY)
