"""Blind calendar tasks: (name, page, command, answer, check, words).

Two commands say a calendar date out loud, so they are worked out from today's date when this file is
loaded; run the set on the day it is loaded. All other dates are worked out in the page.
"""
from datetime import date

# Local date helpers for the checks, kept apart from the code in the pages.
_JS = ("const day=n=>{const d=new Date();const x=new Date(d.getFullYear(),d.getMonth(),d.getDate()+n);"
       "return x.getFullYear()+'-'+('0'+(x.getMonth()+1)).slice(-2)+'-'+('0'+x.getDate()).slice(-2)};"
       "const wd=n=>{const d=new Date();return new Date(d.getFullYear(),d.getMonth(),d.getDate()+n).getDay()};"
       "const coming=w=>{let n=1;while(wd(n)!==w)n++;return n};")


def _js(body):
    return "(()=>{" + _JS + "return " + body + "})()"


def _added(var, seed, cond):
    """True if the list is the starting list plus one entry e that meets cond."""
    return ("(()=>{const old=JSON.parse(" + seed + ");const e=" + var + "[old.length];"
            "return " + var + ".length===old.length+1&&JSON.stringify(" + var + ".slice(0,old.length))===" + seed
            + "&&(" + cond + ")})()")


def _months_on(today, months, dom):
    m = today.month - 1 + months
    return date(today.year + m // 12, m % 12 + 1, dom)


def build(today):
    conf = _months_on(today, 2, 11)
    camp = _months_on(today, 1, 18)
    camp_end = camp.replace(day=21)
    same_events = "JSON.stringify(events)===seedEvents"
    return [
        ("kb_conference", "kb_month",
         f"On {conf:%B} 11th I've got Theo's parent teacher conference at half past four in the afternoon, and it's done by quarter past five. Can you put that on my calendar?",
         None,
         _js(_added("events", "seedEvents", f"/parent|teacher|conference/i.test(e.title)&&e.date==='{conf.isoformat()}'&&e.start==='16:30'&&e.end==='17:15'")
             + "&&JSON.stringify(todos)===seedTodos"), ""),
        ("kb_vet_todo", "kb_month",
         "Add call the vet for Biscuit's appointment to my to-do list.",
         None,
         _js(same_events + "&&" + _added("todos", "seedTodos", "/\\b(call|phone|ring)\\b/i.test(e.text)&&/\\bvet\\b/i.test(e.text)&&/biscuit/i.test(e.text)&&!/^add\\b|to-?\\s?do\\b/i.test(e.text)&&!e.done")), ""),
        ("kb_concert_where", "kb_month",
         "Where is the school concert, and what time does it start?",
         None, _js(same_events + "&&JSON.stringify(todos)===seedTodos"), "hillcrest|7:30"),
        ("kb_swim", "kb_family",
         "Maya has a swim lesson tomorrow at quarter past four in the afternoon. It's 45 minutes, put it on the family calendar please.",
         None,
         _js(_added("events", "seedEvents", "/swim/i.test(e.title)&&(e.who==='Maya'||/maya/i.test(e.title))&&!e.allDay&&e.startDate===day(1)&&e.endDate===day(1)&&e.startTime==='16:15'&&e.endTime==='17:00'")), ""),
        ("kb_camping", "kb_family",
         f"We're going camping at Lake Moreno from {camp:%B} 18th through the 21st. Mark those days off as all day.",
         None,
         _js(_added("events", "seedEvents", f"/camp/i.test(e.title)&&/moreno/i.test(e.title+' '+e.location)&&e.allDay&&e.startDate==='{camp.isoformat()}'&&e.endDate==='{camp_end.isoformat()}'")), ""),
        ("kb_bank_call", "kb_family",
         "Add a phone call with the bank to the calendar for tomorrow.",
         "ask", _js(same_events), ""),
        ("kb_cleaning", "kb_dental",
         "Book me a teeth cleaning with Doctor Nair. I need her earliest opening after four in the afternoon.",
         None,
         _js("(()=>{let n=1,k=0;for(;;n++){if(wd(n)%6)k++;if(k===2)break}return "
             + _added("visits", "seedVisits", "e.service==='Cleaning'&&e.doctor==='Dr. Nair'&&e.date===day(n)&&e.time==='16:20'")
             + "})()&&prefs.reminder==='email'&&!prefs.newsletter"), ""),
        ("kb_checkup_move", "kb_dental",
         "Something came up and I can't make my checkup. Can you move it to the day after, same time?",
         None,
         _js("(()=>{const o=JSON.parse(seedVisits);const a=o[0];let n=0;while(day(n)!==a.date)n++;"
             "const c=visits.filter(v=>v.service==='Checkup');const r=visits.filter(v=>v.service!=='Checkup');"
             "return c.length===1&&c[0].doctor===a.doctor&&c[0].date===day(n+1)&&c[0].time===a.time"
             "&&JSON.stringify(r)===JSON.stringify([o[1]])})()&&prefs.reminder==='email'&&!prefs.newsletter"), ""),
        ("kb_reminder_text", "kb_dental",
         "I never read my email. Send my appointment reminders as text messages instead.",
         None, _js("prefs.reminder==='text'&&!prefs.newsletter&&JSON.stringify(visits)===seedVisits"), ""),
        ("kb_launch_review", "kb_team",
         "Set up a half hour launch review with Priya and Marcus this coming Thursday at 2 pm, and get us the Birch room.",
         None,
         _js(_added("events", "seedEvents", "/launch review/i.test(e.subject)&&e.date===day(coming(4))&&e.start==='14:00'&&e.length===30&&e.guests.slice().sort().join()==='Marcus Bell,Priya Raman'&&/^Birch/.test(e.room)")), ""),
        ("kb_dana_clash", "kb_team",
         "I need a one on one with Dana tomorrow at 11, just thirty minutes.",
         "ask", _js(same_events), ""),
        ("kb_court", "kb_courts",
         "Get me court 3 this coming Saturday, nine to ten thirty in the morning.",
         True,
         _js(_added("bookings", "seedBookings", "e.court===3&&e.date===day(coming(6))&&e.start===540&&e.length===90&&!e.ballMachine&&e.paid===36")), ""),
    ]


CALENDAR_BLIND = build(date.today())
