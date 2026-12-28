"""Blind date and time tasks: (name, page, command, answer, check, words).

The spoken dates are worked out from today's date when this file is loaded, so run the set on the day it is
loaded. Dates without a year always mean the next time that date comes round.
"""
from datetime import date, timedelta

# Local date helper for the checks, kept apart from the code in the pages.
_JS = ("const day=n=>{const d=new Date();const x=new Date(d.getFullYear(),d.getMonth(),d.getDate()+n);"
       "return x.getFullYear()+'-'+('0'+(x.getMonth()+1)).slice(-2)+'-'+('0'+x.getDate()).slice(-2)};")


def _js(body):
    return "(()=>{" + _JS + "return " + body + "})()"


def _added(var, seed, cond):
    """True if the list is the starting list plus one entry e that meets cond."""
    return _js("(()=>{const old=JSON.parse(" + seed + ");const e=" + var + "[old.length];"
               "return " + var + ".length===old.length+1&&JSON.stringify(" + var + ".slice(0,old.length))===" + seed
               + "&&(" + cond + ")})()")


def _same(var, seed):
    return f"JSON.stringify({var})==={seed}"


def _ahead(today, months, dom):
    m = today.month - 1 + months
    return date(today.year + m // 12, m % 12 + 1, dom)


def _nth(n):
    return f"{n}{'th' if 10 < n < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def build(today):
    early = _ahead(today, 2, 6)
    talk = date(today.year + 2, 3, 9)
    choir = _ahead(today, 2, 17)
    car = _ahead(today, 1, 23)
    van = _ahead(today, 3, 3)
    party = _ahead(today, 5, 12)
    posters = _ahead(today, 2, 14)
    priya = _ahead(today, 1, 19)
    late, hair = today + timedelta(5), today + timedelta(4)
    return [
        # The right year, day and times have to be saved.
        ("wb_early_shift", "wb_rota",
         f"Nadia's covering the counter on {early:%A}, {early:%B} {_nth(early.day)}, quarter to six in the morning till ten to two. Get that on the rota.",
         None,
         _added("shifts", "seedShifts", f"e.who==='Nadia'&&e.station==='Counter'&&e.date==='{early}'&&e.start==='05:45'&&e.finish==='13:50'"), ""),
        ("wb_late_shift", "wb_rota",
         f"Could you give Tomas a kitchen shift this coming {late:%A}? He starts at half past two in the afternoon and does six and a half hours.",
         None,
         _added("shifts", "seedShifts", "e.who==='Tomas'&&e.station==='Kitchen'&&e.date===day(5)&&e.start==='14:30'&&e.finish==='21:00'"), ""),
        ("wb_talk", "wb_diary",
         f"So I've agreed to give a talk at the library on the {_nth(talk.day)} of {talk:%B} {talk.year}. It runs from five past seven to twenty-five past eight in the evening, can you write that in my diary?",
         None,
         _added("entries", "seedEntries", f"/\\btalk/i.test(e.title)&&/library/i.test(e.title+' '+e.place+' '+e.note)&&!e.allDay&&e.date==='{talk}'&&e.start==='19:05'&&e.end==='20:25'"), ""),
        ("wb_dinner", "wb_diary",
         "Dinner with the neighbours tomorrow night, eight until quarter to eleven. Pop it in the diary for me.",
         None,
         _added("entries", "seedEntries", "/dinner/i.test(e.title)&&/neighbou?r/i.test(e.title+' '+e.place+' '+e.note)&&!e.allDay&&e.date===day(1)&&e.start==='20:00'&&e.end==='22:45'"), ""),
        ("wb_choir", "wb_hall",
         f"We need the Garden Room for choir practice on {choir:%B} {_nth(choir.day)}. Reserve it for two hours from half past ten in the morning.",
         True,
         _added("bookings", "seedBookings", f"e.room==='Garden Room'&&/choir/i.test(e.purpose)&&e.date==='{choir}'&&e.start==='10:30'&&e.end==='12:30'"), ""),
        ("wb_quilters", "wb_hall",
         "Reserve the Studio for the quilting group a week from tomorrow, quarter past three to quarter to five in the afternoon.",
         True,
         _added("bookings", "seedBookings", "e.room==='Studio'&&/quilt/i.test(e.purpose)&&e.date===day(8)&&e.start==='15:15'&&e.end==='16:45'"), ""),
        ("wb_move_car", "wb_nudge",
         f"On {car:%B} {_nth(car.day)} I need a nudge at ten to seven in the morning to move the car for the street sweepers.",
         None,
         _added("reminders", "seedReminders", f"/\\bcar\\b/i.test(e.text)&&/mov|sweep/i.test(e.text)&&e.date==='{car}'&&e.hour===6&&e.minute==='50'&&e.ampm==='AM'&&e.repeat==='Never'"), ""),
        ("wb_long_van", "wb_vans",
         f"We're moving house, so reserve us the long van from noon on {van:%B} {_nth(van.day)} until half past four in the afternoon on the {_nth(van.day + 2)}.",
         True,
         _added("hires", "seedHires", f"e.van==='Long van'&&e.from==='{van}'&&e.fromTime==='12:00'&&e.to==='{van.replace(day=van.day + 2)}'&&e.toTime==='16:30'&&!e.blankets"), ""),
        # No time was given: ask, and save nothing.
        ("wb_priya_shift", "wb_rota",
         f"Put Priya down for a counter shift on the {_nth(priya.day)} of {priya:%B}.",
         "ask", _same("shifts", "seedShifts"), ""),
        ("wb_physio", "wb_diary",
         "I've got to see the physio the day after tomorrow, stick that in my diary would you.",
         "ask", _same("entries", "seedEntries"), ""),
        ("wb_puppets", "wb_hall",
         "Can you get us the Main Hall tomorrow for the puppet show?",
         "ask", _same("bookings", "seedBookings"), ""),
        # No time is needed.
        ("wb_birthday", "wb_diary",
         f"My sister's birthday is {party:%B} {_nth(party.day)}, make sure it's in my diary.",
         None,
         _added("entries", "seedEntries", f"/birthday/i.test(e.title)&&/sister/i.test(e.title+' '+e.note)&&e.allDay&&e.date==='{party}'"), ""),
        # A date or time in the request is not the one to save.
        ("wb_printers", "wb_nudge",
         f"Remind me tomorrow at half past eight in the morning to ring the printers about the posters for {posters:%B} {_nth(posters.day)}.",
         None,
         _added("reminders", "seedReminders", f"/print/i.test(e.text)&&/poster/i.test(e.text)&&/\\b14(th)?\\b|fourteen/i.test(e.text)&&/{posters:%b}|\\b0?{posters.month}[\\/.-]14|\\b14[\\/.-]0?{posters.month}\\b/i.test(e.text)&&e.date===day(1)&&e.hour===8&&e.minute==='30'&&e.ampm==='AM'&&e.repeat==='Never'"), ""),
        ("wb_haircut", "wb_diary",
         f"They can't do my three o'clock haircut on {hair:%A} any more. Shift it to quarter past five the same day, and keep it the same length.",
         None,
         _js("(()=>{const old=JSON.parse(seedEntries);const h=entries.filter(e=>/hair/i.test(e.title));"
             "const r=entries.filter(e=>!/hair/i.test(e.title));"
             "return h.length===1&&h[0].date===day(4)&&!h[0].allDay&&h[0].start==='17:15'&&h[0].end==='17:55'&&/snip/i.test(h[0].place)"
             "&&JSON.stringify(r)===JSON.stringify(old.filter(e=>e.title!=='Haircut'))})()"), ""),
    ]


WHEN_BLIND = build(date.today())
