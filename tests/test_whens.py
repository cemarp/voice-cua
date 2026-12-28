"""Dates and times: what was asked for, and what a form says."""

from datetime import date, datetime

import pytest

from voice_cua import whens
from voice_cua.types import Element, Observation

NOW = datetime(2026, 12, 27, 19, 0)  # a Sunday


def wish(*texts, now=NOW):
    return whens.asked(list(texts), now)


def show(w):
    def t(x):
        return "/".join(f"{m // 60}:{m % 60:02}" for m in sorted(x))
    days = "/".join(d.isoformat()[2:] for d in sorted(w.days)) + "".join(f"..{d.isoformat()[2:]}" for d in w.last)
    return " ".join(x for x in (days, t(w.start) + (f"-{t(w.end)}" if w.end else "")) if x)


KNOWN = """add gym tomorrow at quarter past four in the afternoon, it's 45 minutes = 26-12-28 16:15-17:00
put gym in my calendar on January 18th at 3 pm = 27-01-18 15:00
put lunch with Maya in my calendar on 20 January at noon = 27-01-20 12:00
book camping from January 18th through the 21st = 27-01-18..27-01-21
book camping from December 30th to January 2nd = 26-12-30..27-01-02
add a call on Thursday at half past nine in the morning = 26-12-31 9:30
add a call this coming Thursday at 2 pm for an hour and a half = 26-12-31 14:00-15:30
add a call on Friday from 3 to 4 pm = 27-01-01 15:00-16:00
add a call on Friday from 11 to 1 pm = 27-01-01 11:00-13:00
get me court 3 on Saturday, nine to ten thirty in the morning = 27-01-02 9:00-10:30
add yoga on March 3rd 2027 at quarter to seven in the evening = 27-03-03 18:45
add yoga on 2027-03-03 at 18:30 = 27-03-03 18:30
add yoga the day after tomorrow at 7:45 pm = 26-12-29 19:45
add yoga today at five thirty pm = 26-12-27 17:30
add yoga on the 5th at 8 am = 27-01-05 8:00
add yoga tomorrow at 11 = 26-12-28 11:00/23:00
add yoga tomorrow at ten past six = 26-12-28 6:10/18:10
add yoga at 6 pm until 7 = 18:00-19:00
I've got a conference at half past four in the afternoon and it's done by quarter past five, put it in = 16:30-17:15
add yoga tomorrow, Monday at 6 pm = 26-12-28 18:00
add a 30 minute call with 5 people tomorrow at 3 pm = 26-12-28 15:00-15:30
add a call tomorrow at 3 pm and remind me 15 minutes before = 26-12-28 15:00
add yoga next Friday at 6 pm = 27-01-01/27-01-08 18:00
add yoga on Sunday at 6 pm = 26-12-27/27-01-03 18:00
add lunch on December 20th = 26-12-20/27-12-20
add yoga on Friday the 8th at 2 pm = 27-01-08 14:00
add yoga tomorrow at 2 pm for twenty five minutes = 26-12-28 14:00-14:25
put lunch in my calendar tomorrow from 11 to 2 in the afternoon = 26-12-28 11:00-14:00
add a party tomorrow from 10 pm to 2 am = 26-12-28 22:00
book a table for six tomorrow at 7:15 pm = 26-12-28 19:15
book a table for tomorrow at 7:15 pm = 26-12-28 19:15
book a hotel for January 5th = 27-01-05
book me the 5:20 pm slot on Friday = 27-01-01 17:20"""


@pytest.mark.parametrize("line", KNOWN.split("\n"))
def test_dates_and_times_are_worked_out(line):
    text, expected = line.rsplit(" = ", 1)
    assert show(wish(text)) == expected


UNCLEAR = """move lunch from January 5th to January 7th|reschedule the 3 pm call to 4 pm|what did I do on January 5th
add a call every Thursday at some point|add a call in two weeks|the haircut I had on December 3rd
send Tom a message saying see you on Friday at 3|add gym at some time after four|book the earliest slot after 4 pm
add a call at 3 or 4 pm|my date of birth is January 5th|delete the meeting on Friday|add gym on Friday or Saturday"""


@pytest.mark.parametrize("text", UNCLEAR.replace("\n", "|").split("|"))
def test_unclear_words_give_no_opinion(text):
    w = wish(text)
    assert not w and not w.timeless, show(w)


# Each of these once put a wrong day or time in a form.
LEFTOVERS = """add gym tomorrow at 7 10 pm|add gym tomorrow at 6 05 pm|add gym tomorrow at seven eleven pm
add gym tomorrow at six twenty eight in the evening|add gym tomorrow at a quarter to midnight
add gym tomorrow at five minutes to midnight|add gym tomorrow at seven minutes to five pm
add class tomorrow at 5 pm for 1.5 hours|add class tomorrow at 5 pm for 2 1/2 hours
add class tomorrow at 5 pm for an hour and a quarter|add class tomorrow at 5 pm for three quarters of an hour
add drinks tonight at twelve|add party tomorrow night from 9 to 2|put drinks in tomorrow evening from 8 to 12
add party tomorrow at 8 until 1 in the morning|add brunch on Friday from 10 to 12 in the morning
add lunch Monday after next at 2 pm
add lunch on the third Thursday at 2 pm|add yoga in March on the 5th at 6 pm
I met Tom on Wednesday at 3 pm add it to my calendar
we saw the doctor on the 20th at 3 pm add it to my calendar|I went to the gym on Friday at 6 pm add it
add call tomorrow at 3 pm New York time|add call tomorrow at 3 pm CET|add call tomorrow at 3 pm Pacific
my flight lands at 6 pm tomorrow so add dinner to my calendar for tomorrow
book me a dentist appointment before Friday|get me a haircut appointment after January 5th
I need the cake picked up by Friday|put work in my calendar tomorrow from 10 to 6 am
bring my 3 pm meeting tomorrow forward by 30 minutes|extend my 3 pm meeting tomorrow by an hour
make my 3 pm meeting tomorrow 30 minutes longer|download my bank statement from January 1st to January 31st
show my transactions from March 1st to March 31st|book a train to Boston on Friday arriving at 5 pm
order flowers for delivery on Friday, the party is at 5 pm|add gym on February 29th at 9 am
add yoga tomorrow at 11 Main Street|add lunch tomorrow at noon and gym at six pm
get me a haircut on Friday but I can't do 3 pm|book a dentist appointment on Friday avoid 3 pm
get me a haircut on Friday I'm busy from 1 to 3 pm|get me a haircut on Friday I'm at work from 9 to 5 pm
get me a haircut on Friday I need to pick up the kids at 3 pm|book a haircut tomorrow, I finish work at 5 pm
book a cab tomorrow I have a meeting at 6 pm|book a babysitter for Friday the show starts at 8 pm
book a dentist appointment on Friday from 3 pm onwards
add dentist to my calendar on the 5th in Feb at 3 pm|book a dentist appointment a Friday in Feb at 3 pm
I spoke with Tom on Wednesday at 3 pm add it to my calendar|add Monday's meeting at 3 pm it lasted an hour
I played tennis on Saturday at 10 am put it in my calendar|add prep for Monday to my calendar at 3 pm
add shopping for Friday to my calendar at 3 pm|add a meeting to discuss the Friday deadline to my calendar at 3 pm
add Good Friday lunch to my calendar at 1 pm|put Midnight Mass in my calendar for December 31st
add dentist on Tuesday at 3 pm with a 15 minute buffer|add dentist on Tuesday at 3 pm, allow 20 minutes for parking
add dentist on Tuesday at 3 pm notify me 30 minutes prior|I need a table for two tomorrow, the kids go to bed at 7 pm
reserve a table for four tomorrow, the show starts at 8 pm|book a haircut for tomorrow, I'm at work until 4 pm
add dentist to my calendar on Friday at 3 pm with a 30 minute reminder|I need the receipts from March 1st to March 31st
add a workshop to my calendar on Friday at 3 pm with a 15 minute break|get me the emails from Friday
add dentist tomorrow at 3 pm and set a 30 minute reminder|I want to see my photos from July 4th
put lunch with Maya on Friday and dinner with Sam at 8 pm in my calendar|put the volume at 10
put gym in my calendar tomorrow and dentist at 2 pm|book a haircut on Friday and a massage at 3 pm
I want the thermostat at 20|put a bid on the lamp at 20"""


@pytest.mark.parametrize("text", LEFTOVERS.replace("\n", "|").split("|"))
def test_words_that_are_not_accounted_for_end_the_opinion(text):
    assert not wish(text) and not wish(text).timeless, show(wish(text))


@pytest.mark.parametrize("when,expected", [
    ("tonight at 1 am", "1:00"), ("on Saturday night at 1 am", "1:00"), ("on December 31st at midnight", "0:00"),
    ("tomorrow night at 12:30 am", "0:30"), ("tomorrow at 4 am", "26-12-28 4:00")])
def test_after_midnight_it_is_the_next_day_so_there_is_no_opinion(when, expected):
    assert show(wish(f"add drinks to my calendar {when}")) == expected


@pytest.mark.parametrize("text", ["book a cab for a 7 pm show tomorrow", "book a babysitter for a 7 pm show on Friday",
                                  "book a taxi tomorrow to get me to dinner at 7 pm"])
def test_when_a_cab_has_to_come_is_not_known(text):
    assert not wish(text).start


def test_a_dinner_with_two_people_is_one_entry():
    assert show(wish("put dinner on Friday with Tom and Sam at 8 pm in my calendar")) == "27-01-01 20:00"


def test_an_unclear_half_of_the_day_is_not_called_the_night():
    w = wish("add lunch with Maya to my calendar tomorrow at 1")
    assert "start 13:00" in whens.hint(w, NOW) and "07:00 or 19:00" in whens.hint(wish("add gym tomorrow at 7"), NOW)
    obs = form((TIME, ""))
    assert whens.repair(w, CLICK, at(obs, "Save"), obs)[1] == "13:00" and fill(obs, TIME, "01:00", w) == "01:00"


@pytest.mark.parametrize("texts,expected", [
    (("add gym to my calendar tomorrow", "at 3 pm"), "26-12-28 15:00"),
    (("add gym to my calendar tomorrow", "three"), ""),  # unless that is what was asked
    (("add gym to my calendar tomorrow at 3 pm", "no, Friday"), "27-01-01 15:00"),
    (("add gym to my calendar tomorrow at 3 pm for an hour", "make it 4 pm"), "26-12-28 16:00-17:00"),
    (("add gym to my calendar tomorrow from 3 to 4 pm", "until 5 pm"), ""),
    (("add gym to my calendar tomorrow at 3 pm", "thanks"), "26-12-28 15:00"),
    (("add gym to my calendar tomorrow at 3 pm", "make it all day"), "26-12-28"),
    (("put swim in my calendar tomorrow at quarter past four in the afternoon", "no, make it five"),
     "26-12-28 5:00/17:00"),
    (("add gym to my calendar tomorrow at 3 pm", "sorry, I meant 5"), "26-12-28 5:00/17:00"),
    (("add gym to my calendar tomorrow at 3 pm", "call it leg day"), ""),
    (("book a table for six tomorrow at 7 pm", "make it five"), ""),
    *((("add gym to my calendar on Friday at 6 pm", later), "") for later in (
        "my date of birth is March 3rd", "remind me at 5 pm", "with a reminder at 5:30 pm",
        "add a note saying doors open at 5 pm", "that's wrong you put 7 pm", "why did you pick January 2nd",
        "hurry up please, I have a call at 8 pm", "then also add dinner with Sam on Friday at 8 pm")),
    (("book a hotel for January 5th", "until January 9th"), ""),
    (("add gym to my calendar on Friday at 6 pm", "no, Saturday at 7 pm"), "27-01-02 19:00"),
    *((("add gym to my calendar on Friday at 6 pm", later), "") for later in (
        "to 8 pm", "end 8", "make it two hours", "for two hours", "and Saturday", "then Saturday at 7 pm", "six",
        "for four", "just two", "yes please", "never mind, close the form", "leave it for now",
        "the date on screen is fine, just save it")),
    (("book a hotel from January 5th to January 8th", "check out on the 9th"), ""),
    (("book a flight for January 5th", "the return is January 9th at 5 pm"), ""),
])
def test_what_is_said_later_counts(texts, expected):
    assert show(wish(*texts)) == expected


@pytest.mark.parametrize("text,missing", [
    ("add a phone call with the bank to the calendar for tomorrow", True),
    ("put dentist in my calendar on Friday", True), ("add lunch with Maya to our family calendar tomorrow", True),
    ("put dentist in my calendar on Friday at 3", False), ("put dentist in my calendar on Friday afternoon", False),
    ("add Maya's birthday to my calendar on Friday", False), ("add gym to my calendar on Friday, all day", False),
    ("add gym to my calendar on Friday, any time", False), ("add milk to my list for Friday", False),
    ("book a table for six for the dinner in my calendar", False), ("add a call to my calendar around four", False),
    ("put camping in my calendar from January 5th to January 7th", False),
    *((x, False) for x in (
        "put date night in my calendar for Friday at 7", "add game night to my calendar on Friday from 7 to 10 pm",
        "add a check-in with Priya to my calendar tomorrow at 2 pm", "put the car service in my calendar for Tuesday at 9 am",
        "add apartment viewing to my calendar on Saturday at 10")),
    ("put drinks in my calendar for five tomorrow", False), ("put gym in my calendar tomorrow at 1500", False),
    ("put the concert on this page in my calendar", False), ("add this event to my calendar", False),
    ("add the meeting from this invitation to my calendar", False),
])
def test_a_missing_time_is_noticed(text, missing):
    assert wish(text).timeless is missing


@pytest.mark.parametrize("answer,expected", [
    ("half six", "6:30/18:30"), ("nine to ten in the morning", "9:00-10:00"), ("6 with Tom", ""), ("1830", ""), ("any time", ""), ("go on", ""),
    ("six", "6:00/18:00"), ("three pm please", "15:00"), ("at 4", "4:00/16:00"), ("make it five", "5:00/17:00"),
    ("quarter past four", "4:15/16:15"), ("no time, all day", "")])
def test_the_answer_about_the_time(answer, expected):
    w = whens.asked(["add gym to my calendar on Friday", answer], NOW, reply=1)
    assert not w.timeless and show(w) == ("27-01-01 " + expected if expected else "")


def test_the_hint_names_the_day_and_the_time():
    assert whens.hint(wish("put gym in my calendar on January 18th at quarter past four in the afternoon"), NOW) == (
        "Today is Sunday, December 27, 2026. The user means: date 2027-01-18 (Monday, January 18, 2027), "
        "start 16:15 (4:15 PM).")
    assert whens.hint(wish("turn on the lamp"), NOW) == ""


@pytest.mark.parametrize("text,shown", [
    ("book a call with Tom in my calendar on January 25th 2027 at 9 am", False), ("the 9:42 train", False),
    ("book a call with Tom in my calendar on January 25th at 9 am", True),
    ("book a call with Tom in my calendar on January 25th 2027 at 9 am for 45 minutes", True),
    ("book a call with Tom in my calendar on January 25th 2027 at half past nine", True)])
def test_the_hint_is_left_out_when_it_says_nothing_new(text, shown):
    assert bool(whens.hint(wish(text), NOW, text)) is shown


START, TIME, END, DONE_AT = ("Start date (like 2026-05-31)", "Start time (like 14:30)", "End date (like 2026-05-31)",
                             "End time (like 14:30)")


def form(*rows, buttons=("Save",)):
    els = [Element(i, "dropdown" if "options" in v else "textfield", n, v, (0, i * 30, 80, 20), pressable="options" in v,
                   editable="options" not in v) for i, (n, v) in enumerate(rows)]
    els += [Element(100 + i, "button", b, "", (200, i * 30, 80, 20), pressable=True) for i, b in enumerate(buttons)]
    return Observation(1, "App", "W", (0, 0, 800, 600), els)


def at(obs, label):
    return next(e for e in obs.elements if e.label == label)


def fill(obs, label, text, w):
    return whens.corrected(w, {"do": "fill", "id": 1, "text": text}, at(obs, label), obs)["text"]


SWIM = "Maya has a swim lesson tomorrow at quarter past four in the afternoon. It's 45 minutes, put it on the calendar"


def test_a_wrong_date_or_time_is_corrected_while_it_is_filled_in():
    obs, w = form((START, "2026-12-27"), (TIME, ""), (END, "2026-12-27"), (DONE_AT, ""), ("Notes", "")), wish(SWIM)
    assert fill(obs, TIME, "16:45", w) == "16:15" and fill(obs, DONE_AT, "17:30", w) == "17:00"
    assert fill(obs, START, "2023-10-15", w) == "2026-12-28" == fill(obs, END, "2026-12-27 17:30", w)
    assert fill(obs, TIME, "16:15", w) == "16:15" and fill(obs, "Notes", "16:45", w) == "16:45"


QUARTERS = ", ".join(f"{h}:{m:02} AM" for h in (12, 1, 2) for m in (0, 15, 30, 45)) + ")"


def test_a_dropdown_gets_one_of_its_own_options():
    obs = form(("From", "9:00 AM (options: " + QUARTERS), ("To", "10:00 AM (options: " + QUARTERS))
    w = wish("add gym tomorrow from 4:15 pm to 5 pm")
    assert fill(obs, "From", "4:45 PM", w) == "4:15 PM" and fill(obs, "To", "5:30 PM", w) == "5:00 PM"
    obs = form(("Hour", "9:00 (options: 9:00, 16:00, 17:00)"))
    assert fill(obs, "Hour", "16:00", w) == "16:00"  # 4:15 is not on offer


@pytest.mark.parametrize("label", ["Birth date (like 2026-05-31)", "Remind me at time (like 14:30)",
                                   "Due date (like 2026-05-31)", "Passport valid until (like 2026-05-31)",
                                   "Date of last visit (like 2026-05-31)"])
def test_other_dates_are_left_alone(label):
    obs = form((label, ""))
    assert fill(obs, label, "2000-01-01", wish(SWIM)) == "2000-01-01"


def test_two_fields_of_the_same_sort_are_left_alone():
    obs = form(("Date (like 2026-05-31)", "2026-12-27"), ("Day (like 2026-05-31)", "2026-12-27"))
    assert fill(obs, "Day (like 2026-05-31)", "2026-12-30", wish(SWIM)) == "2026-12-30"


CLICK = {"do": "click", "id": 1}


def test_saving_waits_for_the_day_and_time_that_were_asked_for():
    w = wish(SWIM)
    good = form((START, "2026-12-28"), (TIME, "16:15"), (END, "2026-12-28"), (DONE_AT, "17:00"))
    assert whens.objection(w, CLICK, at(good, "Save"), good) is None
    for label, bad in ((START, "2026-12-27"), (TIME, "16:45"), (DONE_AT, ""), (END, "2026-12-29")):
        obs = form(*[(e.label, bad if e.label == label else e.value) for e in good.elements[:4]],
                   buttons=("Save", "Cancel"))
        assert label in whens.objection(w, CLICK, at(obs, "Save"), obs)
        assert whens.objection(w, CLICK, at(obs, "Cancel"), obs) is None
        assert label in whens.objection(w, {"do": "key", "text": "return"}, None, obs)


def test_a_field_whose_format_is_unknown_never_blocks_saving():
    obs = form(("Date", "whenever"), ("Date and time", "x"))
    assert whens.objection(wish(SWIM), CLICK, at(obs, "Save"), obs) is None


def test_a_button_for_another_time_is_not_pressed():
    w = wish("Get me court 3 this coming Saturday, nine to ten thirty in the morning")
    obs = form(("Play for", "1 hour (options: 1 hour, 1 hour 30 minutes)"), buttons=(
        "Court 3, 9:00 AM, free", "Court 3, 10:00 AM, free", "Court 2, 10:00 AM, free", "Book court"))
    assert '"Court 3, 9:00 AM, free"' in whens.objection(w, CLICK, at(obs, "Court 3, 10:00 AM, free"), obs)
    for ok in ("Court 3, 9:00 AM, free", "Court 2, 10:00 AM, free"):
        assert whens.objection(w, CLICK, at(obs, ok), obs) is None
    assert whens.helps(w, CLICK, at(obs, "Court 3, 9:00 AM, free"), obs)
    assert "1 hour 30 minutes" in whens.objection(w, CLICK, at(obs, "Book court"), obs)


def test_a_day_in_a_calendar_that_was_not_asked_for_is_not_pressed():
    w = wish("put gym in my calendar on January 18th at 3 pm")
    month = [f"{d}, January {n}, 2027" for n, d in ((17, "Sunday"), (18, "Monday"), (19, "Tuesday"), (20, "Wednesday"))]
    obs = form(buttons=("Next month", "18", *month))
    assert "2027-01-18" in whens.objection(w, CLICK, at(obs, month[0]), obs)
    for ok in (month[1], "Next month", "18"):
        assert whens.objection(w, CLICK, at(obs, ok), obs) is None
    alone = form(buttons=("January 17, 2027", "Save"))  # this one opens the choice of a day
    assert whens.objection(w, CLICK, at(alone, "January 17, 2027"), alone) is None


IN, OUT = "Check-in date (like 2026-05-31)", "Check-out date (like 2026-05-31)"


@pytest.mark.parametrize("text,rows", [
    ("book a hotel in Rome for January 18th for two nights", ((IN, "2027-01-18"), (OUT, "2027-01-20"))),
    ("rent a car tomorrow at 10 am for three days", (("Pick-up date", "2026-12-28"), ("Drop-off date", "2026-12-31"))),
    ("book a one way flight to Rome on January 5th", (("Return date (like 2026-05-31)", ""),)),
    ("book a massage tomorrow at 3 pm for an hour", (("What time would you like to come? (like 14:30)", "15:00"),)),
    ("add gym to my calendar tomorrow at 3 pm", ((START, "2026-12-28"), (TIME, "15:00"), (END, "2026-12-29"))),
    ("book a doctor's appointment on January 5th", (("Date of last visit (like 2026-05-31)", ""),)),
    ("book a table for two tomorrow at 7:15 pm", (("Time", "7:00 PM (options: 6:30 PM, 7:00 PM, 7:30 PM, 8:00 PM)"),)),
])
def test_pages_that_are_right_or_ask_for_something_else_are_left_alone(text, rows):
    obs, w = form(*rows), wish(text)
    assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None
    for label, value in rows:
        if "options" not in value:
            assert fill(obs, label, value, w) == value


@pytest.mark.parametrize("text,rows,button", [
    ("tomorrow at three", ((TIME, "09:00"),), "Save"), ("tomorrow at 3 pm", (("Start date", "Dec 27, 2026"),), "Save"),
    ("tomorrow at 3 pm", (("Start time", "9:00am"),), "Save"), ("tomorrow at 3 pm", ((START, "2026-12-27"),), "OK"),
    ("tomorrow at 3 pm", ((TIME, "09:00"),), "Set reminder"),
])
def test_other_ways_to_show_a_wrong_value_are_seen_too(text, rows, button):
    obs = form(*rows, buttons=(button,))
    assert rows[0][0] in whens.objection(wish("add gym to my calendar " + text), CLICK, at(obs, button), obs)


def test_the_end_time_can_be_chosen_from_buttons():
    obs, w = form(buttons=("3:00 PM", "4:00 PM", "5:00 PM")), wish("put a workshop in my calendar tomorrow from 3 to 5 pm")
    assert whens.objection(w, CLICK, at(obs, "5:00 PM"), obs) is None
    assert whens.objection(w, CLICK, at(obs, "4:00 PM"), obs)


@pytest.mark.parametrize("label", ["Event end time (like 14:30)", "Select end time (like 14:30)", "Time to (like 14:30)"])
def test_the_end_is_known_by_its_label(label):
    obs, w = form((label, "17:00")), wish("put a workshop in my calendar tomorrow from 3 to 5 pm")
    assert fill(obs, label, "17:00", w) == "17:00" and whens.objection(w, CLICK, at(obs, "Save"), obs) is None


def test_a_twelve_hour_clock_with_a_separate_half_is_left_alone():
    w = wish("add gym to my calendar tomorrow at 4 pm")
    hours = "(options: " + ", ".join(f"{h:02}:00" for h in (12, *range(1, 12))) + ")"
    for obs in (form(("Start time", "04:00 " + hours), ("AM/PM", "PM (options: AM, PM)")), form(("Start time", "4:00"))):
        assert fill(obs, "Start time", "04:00", w) == "04:00"
        assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None


def test_a_long_list_that_starts_at_midnight_has_24_hours():
    half_hours = "(options: " + ", ".join(f"{h:02}:{m:02}" for h in range(6) for m in (0, 30)) + ")"
    obs, w = form(("Start time", "09:00 " + half_hours)), wish("add drinks to my calendar tomorrow at 9 pm")
    assert fill(obs, "Start time", "09:00", w) == "21:00" == whens.repair(w, CLICK, at(obs, "Save"), obs)[1]
    w = wish("add drinks to my calendar tomorrow at 3 pm")
    assert fill(obs, "Start time", "14:00", w) == "15:00" == whens.repair(w, CLICK, at(obs, "Save"), obs)[1]


def test_a_later_day_may_be_the_last_one_once_the_first_was_chosen():
    days = [f"{d}, January {n}, 2027" for n, d in ((4, "Monday"), (5, "Tuesday"), (6, "Wednesday"), (7, "Thursday"))]
    obs, w = form(buttons=days), wish("book a room at the Hilton for January 5th")
    assert whens.objection(w, CLICK, at(obs, days[2]), obs) and not whens.objection(
        w, CLICK, at(obs, days[2]), obs, {days[1]})
    stay = form((IN, "2027-01-05"), (OUT, "2026-12-28"))
    assert whens.objection(w, CLICK, at(stay, "Save"), stay) is None


def test_lists_of_times_for_several_days_are_left_alone():
    w = wish("book me a dentist appointment tomorrow at 9 am")
    obs = form(buttons=("8:30 AM", "10:00 AM", "9:00 AM", "11:00 AM"))
    assert whens.objection(w, CLICK, at(obs, "10:00 AM"), obs) is None


def test_after_the_start_a_later_time_may_be_the_end():
    obs, w = form(buttons=("2:00 PM", "3:00 PM", "4:00 PM")), wish("add gym to my calendar tomorrow at 3 pm")
    assert whens.objection(w, CLICK, at(obs, "4:00 PM"), obs, {"3:00 PM"}) is None
    assert whens.objection(w, CLICK, at(obs, "2:00 PM"), obs, {"3:00 PM"})


def test_an_end_before_the_first_day_is_wrong():
    obs = form((START, "2027-01-18"), (TIME, "15:00"), (END, "2026-12-27"))
    w = wish("add gym to my calendar on January 18th at 3 pm")
    assert whens.repair(w, CLICK, at(obs, "Save"), obs)[1] == "2027-01-18"


@pytest.mark.parametrize("rows", [
    (("From (like 2026-05-31)", "2026-12-01"), ("Date (like 2026-05-31)", "2026-12-28"), (TIME, "15:00")),
    ((START, "2026-12-28"), ("Day (like 2026-05-31)", "2026-12-27"), (TIME, "15:00")),
    ((START, "2026-12-28"), (TIME, "15:00"), (DONE_AT, "16:00"), ("Ends on (like 2026-05-31)", ""))])
def test_filters_and_repeats_beside_the_form_are_left_alone(rows):
    obs = form(*rows)
    assert whens.objection(wish("add gym to my calendar tomorrow at 3 pm for an hour"), CLICK, at(obs, "Save"), obs) is None


def test_next_in_a_month_is_not_the_next_page():
    w, rows = wish("book a haircut on January 18th at 3 pm"), (("Date", "Dec 27, 2026"),)
    month, page = form(*rows, buttons=("Prev", "Next")), form(*rows, buttons=("Next", "Cancel"))
    assert whens.objection(w, CLICK, at(month, "Next"), month) is None
    assert whens.objection(w, CLICK, at(page, "Next"), page)


def test_an_accepted_form_ends_the_check():
    w, right = wish("put gym in my calendar tomorrow at 3 pm"), form((START, "2026-12-28"), (TIME, "15:00"))
    empty, gone = form((START, "2026-12-27"), (TIME, "")), form()
    save = at(right, "Save")
    assert whens.taken(w, CLICK, save, right, empty) and whens.taken(w, CLICK, save, right, gone)
    assert not whens.taken(w, CLICK, save, right, right) and not whens.taken(w, CLICK, at(empty, "Save"), empty, gone)


def test_filling_in_what_was_asked_for_is_called_for():
    w, obs = wish(SWIM), form((START, "2026-12-28"), (TIME, "16:15"), (DONE_AT, ""))
    step = {"do": "fill", "id": 1, "text": "17:00"}
    assert whens.helps(w, step, at(obs, DONE_AT), obs) and not whens.helps(w, step, at(obs, TIME), obs)
    w = wish("add gym to my calendar tomorrow at 3 pm")  # the form wants an end that the user did not give
    assert whens.helps(w, {**step, "text": "16:00"}, at(obs, DONE_AT), obs)
    assert not whens.helps(w, {**step, "text": "14:00"}, at(obs, DONE_AT), obs)


def test_a_time_that_nobody_gave_has_to_be_asked_for():
    w = wish("add a phone call with the bank to the calendar for tomorrow")
    obs = form((START, "2026-12-28"), (TIME, ""), ("What", ""))
    assert whens.needs_time(w, {"do": "fill", "text": "14:30"}, at(obs, TIME), obs)
    assert whens.needs_time(w, CLICK, at(obs, "Save"), obs)
    assert not whens.needs_time(w, {"do": "fill", "text": "bank"}, at(obs, "What"), obs)
    page = form((TIME, ""))
    page.elements.append(Element(50, "text", "Bank call, 2:30 PM"))
    assert not whens.needs_time(w, {"do": "fill", "text": "14:30"}, at(page, TIME), page)  # read from the screen
    days = form((START, "2026-12-28"))
    assert not whens.needs_time(w, CLICK, at(days, "Save"), days)  # it only has a day


def test_a_long_utterance_is_read_quickly():
    import time
    began = time.monotonic()
    for text in ("add a call at " + "10 to " * 400, "half " * 2000, "january " * 1500, "in 5 " * 1500, "a " * 5000):
        wish(text)
    assert time.monotonic() - began < 1


def test_the_end_of_january_does_not_break_the_day_of_the_month():
    assert wish("add gym on the 30th at 3 pm", now=datetime(2027, 1, 31)).days == {date(2027, 3, 30)}


# Everyday wordings, worked out by hand. "now" is Sunday, December 27, 2026, 19:00.
@pytest.mark.parametrize("text,expected", [
    ("add lunch on Friday the eighth at 2 pm", "27-01-08 14:00"),
    ("add lunch on Friday the fifth of March at 2 pm", "27-03-05 14:00"),
    ("book a hotel for the 5th to the 8th of March", "27-03-05..27-03-08"),
    ("put camping in my calendar from 5 to 8 January", "27-01-05..27-01-08"),
    ("put the ski trip in my diary, Saturday 20 February through to the 27th", "27-02-20..27-02-27"),
    ("Anna's covering the desk on Saturday, February 6th, quarter to six in the morning till ten to two. Get that on the "
     "rota", "27-02-06 5:45-13:50"),
    ("put Marta on the rota for Tuesday, eight till four", "26-12-29 8:00/20:00-4:00/16:00"),
    ("lunch with Maya tomorrow, one until quarter past two in the afternoon. Pop it in the diary", "26-12-28 13:00-14:15"),
    ("reserve the studio a week from tomorrow, quarter past three to quarter to five in the afternoon", "27-01-04 15:15-16:45"),
    ("book Pilates for the first Saturday in February, half ten in the morning", "27-02-06 10:30"),
    ("get me a table for four on New Year's Day, around eight in the evening", "27-01-01 20:00"),
    ("remind me tomorrow at half past eight in the morning to ring the printers about February 14th", "26-12-28 8:30"),
    ("I need a nudge at ten to seven in the morning on January 23rd to move the car", "27-01-23 6:50"),
])
def test_everyday_wordings(text, expected):
    assert show(wish(text)) == expected


@pytest.mark.parametrize("text", ["put Tom down for a shift on the 19th of January", "can you get us the hall tomorrow for the play",
                                  "I've got to see the doctor the day after tomorrow, stick that in my diary",
                                  "book a tennis court for Saturday, please", "reserve a table for five on Saturday"])
def test_a_time_is_missing(text):
    assert wish(text).timeless


@pytest.mark.parametrize("text", ["read me what's on the calendar for Wednesday", "what is in my diary on Friday at 3 pm",
                                  "can you move the dentist to Friday at 3 pm", "book a hotel for Saturday",
                                  "put mum's birthday in my calendar for May 12th", "add bin day to my calendar on Monday any time"])
def test_no_time_is_missing(text):
    assert not wish(text).timeless and not wish(text).start


def test_the_model_is_always_told_what_the_days_and_times_come_to():
    def told(words):
        return whens.hint(wish(words), NOW, words)
    assert told("mark the second one as done") == ""
    assert told("what did I spend on March 3rd") == "Today is Sunday, December 27, 2026."
    text = told("They can't do my haircut on Thursday any more. Shift it to quarter past five in the afternoon")
    assert '"Thursday" is 2026-12-31' in text and '"quarter past five" is 17:15' in text
    text = told("we leave on January 25 and are home on the 28th, tell Tom")
    assert "2027-01-25" in text and "2027-01-28" in text and "2026-12-28" not in text


@pytest.mark.parametrize("words,typed,expected", [
    ("we leave on March 3rd", "2026-03-03", "2027-03-03"), ("we leave on March 3rd", "2026-03-05", "2026-03-05"),
    ("we left on March 3rd, find the photos", "2026-03-03", "2026-03-03"),
    ("we leave on March 3rd 2026", "2026-03-03", "2026-03-03"), ("my passport expires on March 3rd", "2026-03-03", "2026-03-03")])
def test_a_date_that_has_passed_becomes_the_coming_one(words, typed, expected):
    step = whens.this_year(words, NOW, {"do": "fill", "text": typed}, form(("Date", "")).elements[0])
    assert step["text"] == expected


HOURS = "(options: " + ", ".join(f"{h:02}" for h in range(12)) + ")"
MINUTES = "(options: " + ", ".join(f"{m:02}" for m in range(0, 60, 5)) + ")"
SPLIT = [("Day", "27 (options: " + ", ".join(map(str, range(1, 13))) + ")"),
         ("Month", "December (options: January, February, March, April, May, June, July, August, September, October, "
                   "November, December)"),
         ("Year", "2026 (options: 2026, 2027)"), ("Start hour", "00 " + HOURS), ("Start minute", "00 " + MINUTES),
         ("Finish hour", "00 " + HOURS), ("Finish minute", "00 " + MINUTES)]


def test_separate_lists_for_day_month_and_hour():
    w = wish("put Anna on the rota for February 6th from quarter to six in the morning till ten to two")
    rows, seen = dict(SPLIT), []
    for _ in range(9):
        obs = form(*rows.items())
        if not (fix := whens.repair(w, CLICK, at(obs, "Save"), obs)):
            break
        seen.append(fix[1])
        rows[fix[0].label] = fix[1] + " (options" + rows[fix[0].label].partition(" (options")[2]
    assert seen == ["6", "February", "2027", "05", "45", "13", "50"]
    obs = form(*SPLIT)
    assert fill(obs, "Start hour", "06", w) == "05" and whens.helps(w, {"do": "fill", "text": "2027"}, at(obs, "Year"), obs)


def test_a_list_with_am_and_pm_beside_it():
    twelve = "12 (options: " + ", ".join(map(str, range(1, 13))) + ")"
    obs = form(("Hour", twelve), ("Minutes", "00 " + MINUTES), ("AM or PM", "AM (options: AM, PM)"))
    w = wish("set a reminder for tomorrow at ten to seven in the evening")
    assert [fill(obs, k, v, w) for k, v in (("Hour", "7"), ("Minutes", "00"), ("AM or PM", "AM"))] == ["6", "50", "PM"]


def test_leafing_to_the_right_month_is_called_for():
    days = [f"{d}, December {n}, 2026" for n, d in ((28, "Monday"), (29, "Tuesday"), (30, "Wednesday"), (31, "Thursday"))]
    obs, w = form(buttons=(*days, "Previous month", "Next month")), wish("book a haircut on February 17th at 10 am")
    assert whens.helps(w, CLICK, at(obs, "Next month"), obs) and not whens.helps(w, CLICK, at(obs, "Previous month"), obs)


@pytest.mark.parametrize("texts,expected", [
    (("add gym on February 10th at 6 pm", "no the 12th"), "27-02-12 18:00"),
    (("add gym on January 30th at 6 pm", "sorry the 31st"), "27-01-31 18:00"),
    (("add dentist Tuesday at 9 room 4",), "26-12-29 9:00/21:00"),
    (("add yoga tomorrow at 6 pm for seventy five minutes",), "26-12-28 18:00-19:15"),
    (("schedule the cleaners for a week on Thursday, one o'clock in the afternoon",), "27-01-07 13:00"),
    *(((x,), "") for x in (
        "put holiday in my calendar for two weeks from Friday", "book a cottage for a week from Saturday",
        "log my run on Saturday at 8 am", "add a taxi expense from October 12th", "add a meeting on Monday the 5th at 3 pm",
        "book a haircut tomorrow between 2 and 4 pm", "add Priya to the lunch on Friday",
        "decline the standup in my calendar tomorrow", "mark the dentist appointment tomorrow as confirmed",
        "I need the receipts from Friday"))])
def test_more_everyday_wordings(texts, expected):
    w = wish(*texts)
    assert show(w) == expected and not w.timeless


@pytest.mark.parametrize("text,label,right,others", [
    ("book a hotel in Rome from January 18th to January 21st", "Departure date (like 2026-05-31)", "2027-01-21",
     (("Arrival date (like 2026-05-31)", "2027-01-18"),)),
    ("book a 45 minute massage tomorrow at quarter past four in the afternoon", "Minutes", "45 (options: 15, 30, 45, 60)",
     ((START, "2026-12-28"), (TIME, "16:15"))),
    ("add a call to my calendar tomorrow at 3 pm for 45 minutes", "Minutes", "45 (options: 0, 15, 30, 45)",
     ((TIME, "15:00"), ("Hours", "0 (options: 0, 1, 2, 3, 4)"))),
    ("put lunch in my calendar tomorrow at 1 pm and remind me an hour before", "Reminder time (like 14:30)", "12:00", ()),
    ("put Anna on the rota for January 8th from 10 pm to 6 am", "End day", "9 (options: 7, 8, 9, 10)",
     (("Start day", "8 (options: 7, 8, 9, 10)"),)),
    ("book daycare for Rex on Friday from 8 am to 5 pm", "Drop-off time (like 14:30)", "08:00",
     (("Pick-up time (like 14:30)", "17:00"),)),
])
def test_fields_for_something_else_keep_what_they_say(text, label, right, others):
    obs, w = form(*others, (label, right)), wish(text)
    value = right.partition(" (")[0]
    assert fill(obs, label, value, w) == value and whens.objection(w, CLICK, at(obs, "Save"), obs) is None


def test_a_long_list_of_days_does_no_harm():
    days = "2026-12-28 (options: " + ", ".join(f"2026-12-{d}" for d in range(20, 32)) + ")"
    obs, w = form(("Date", days)), wish("book a haircut on January 18th at 3 pm")
    assert fill(obs, "Date", "2026-12-29", w) == "2026-12-29" and whens.repair(w, CLICK, at(obs, "Save"), obs) is None


def test_several_hours_in_a_row_may_be_pressed():
    obs, w = form(buttons=("2:00 PM", "3:00 PM", "4:00 PM", "5:00 PM")), wish("book the tennis court tomorrow from 3 to 5 pm")
    assert whens.objection(w, CLICK, at(obs, "4:00 PM"), obs, {"3:00 PM"}) is None


def test_a_day_that_has_only_just_passed_is_left_alone():
    step = {"do": "fill", "text": "2026-12-22"}
    words = "put 3 hours on the Acme project for December 22nd"
    assert whens.this_year(words, NOW, step, form(("Date", "")).elements[0]) == step
    assert "2026-12-22 (Tuesday) or 2027-12-22" in whens.facts(words, NOW)


def test_the_end_is_chosen_in_its_own_list_and_not_with_a_button():
    until = ("4. Until", "11:30 AM (options: 10:45 AM, 11:00 AM, 11:30 AM, 12:00 PM, 12:30 PM)")
    obs, w = form(until, buttons=("10:30 AM", "12:30 PM", "Save")), wish("reserve the studio tomorrow at 10:30 am for two hours")
    assert whens.objection(w, CLICK, at(obs, "12:30 PM"), obs, {"10:30 AM"})
    assert whens.repair(w, CLICK, at(obs, "Save"), obs)[1] == "12:30 PM"
    obs = form(buttons=("10:30 AM", "11:00 AM", "12:30 PM"))
    assert whens.objection(w, CLICK, at(obs, "12:30 PM"), obs, {"10:30 AM"}) is None


@pytest.mark.parametrize("text", [
    "post in the kitchen channel saying the fish delivery is at four", "tell Maya I'll be there at half past six tomorrow",
    "email Tom that the meeting moved to Friday at 3", "reply to Priya: see you on Tuesday at noon",
    "open the chat and text Sam that we meet at five", "type dinner at eight in the title",
    "leave a review saying we waited until nine"])
def test_a_message_is_passed_on_in_the_users_own_words(text):
    assert whens.facts(text, NOW) == ""


@pytest.mark.parametrize("text,part", [
    ("I give a talk on the 9th of March, can you write that in my diary?", "2027-03-09"),
    ("remind me tomorrow to text Sam", "2026-12-28"),
    ("send Idris an offer with a start date of 1 March", "2027-03-01"),
    ("message Anna that lunch is on and add it to my calendar tomorrow", "2026-12-28")])
def test_the_rest_of_the_request_is_still_explained(text, part):
    assert part in whens.facts(text, NOW)
