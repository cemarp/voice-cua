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
LEFTOVERS = """add lunch Monday after next at 2 pm
add lunch on the third Thursday at 2 pm|add yoga in March on the 5th at 6 pm
I met Tom on Wednesday at 3 pm add it to my calendar
we saw the doctor on the 20th at 3 pm add it to my calendar|I went to the gym on Friday at 6 pm add it
book me a dentist appointment before Friday|get me a haircut appointment after January 5th
I need the cake picked up by Friday
bring my 3 pm meeting tomorrow forward by 30 minutes|extend my 3 pm meeting tomorrow by an hour
make my 3 pm meeting tomorrow 30 minutes longer|download my bank statement from January 1st to January 31st
show my transactions from March 1st to March 31st
order flowers for delivery on Friday, the party is at 5 pm|add gym on February 29th at 9 am
add lunch tomorrow at noon and gym at six pm
add dentist to my calendar on the 5th in Feb at 3 pm|book a dentist appointment a Friday in Feb at 3 pm
I spoke with Tom on Wednesday at 3 pm add it to my calendar|add Monday's meeting at 3 pm it lasted an hour
I played tennis on Saturday at 10 am put it in my calendar|add prep for Monday to my calendar at 3 pm
add shopping for Friday to my calendar at 3 pm|add a meeting to discuss the Friday deadline to my calendar at 3 pm
add Good Friday lunch to my calendar at 1 pm
I need the receipts from March 1st to March 31st
get me the emails from Friday
I want to see my photos from July 4th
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
    (("put holiday in my calendar for two weeks from Friday",), "27-01-01"),
    (("book a cottage for a week from Saturday",), "27-01-02..27-01-09"),
    (("book a haircut tomorrow between 2 and 4 pm",), "26-12-28"),
    (("Marguerite wants a piano lesson tomorrow at noon. Forty minutes is plenty, so add that to the planner.",),
     "26-12-28 12:00-12:40"),
    (("The boiler's cover runs out on February 28th. Book an engineer for Friday, we're in between ten and noon.",),
     "27-01-01"),
    (("I'm worried about Pickle's teeth, book her a visit to the vet two weeks from today at quarter to five in the "
      "afternoon.",), "27-01-10 16:45"),
    (("Book us a hotel room in Leeds for two nights from the 20th of January. One double.",), "27-01-20..27-01-22"),
    (("Book me a table at Osteria Nove, tomorrow night, 8:30, party of two.",), "26-12-28 20:30"),
    (("My train goes at five to eight in the morning on the 11th of March and it gets in at twenty past one in the "
      "afternoon. Add it to the trip plan.",), "27-03-11 7:55-13:20"),
    (("The show starts at 8 on Friday. Book a cab for Thursday.",), "26-12-31"),
    *(((x,), "") for x in (
        "log my run on Saturday at 8 am", "add a taxi expense from October 12th", "add a meeting on Monday the 5th at 3 pm",
        "add Priya to the lunch on Friday",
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


# Only some of the words are about the entry, or the time is not clear while the day is.
PARTLY = """get me a haircut on Friday I need to pick up the kids at 3 pm = 27-01-01
I need a table for two tomorrow, the kids go to bed at 7 pm = 26-12-28
add gym tomorrow at 7 10 pm = 26-12-28
add gym tomorrow at 6 05 pm = 26-12-28
add gym tomorrow at seven eleven pm = 26-12-28
add gym tomorrow at six twenty eight in the evening = 26-12-28
add gym tomorrow at a quarter to midnight = 26-12-28 23:45
add gym tomorrow at five minutes to midnight = 26-12-28 23:55
add gym tomorrow at seven minutes to five pm = 26-12-28
add class tomorrow at 5 pm for 1.5 hours = 26-12-28 17:00-18:30
add class tomorrow at 5 pm for 2 1/2 hours = 26-12-28 17:00-19:30
add class tomorrow at 5 pm for an hour and a quarter = 26-12-28 17:00-18:15
add class tomorrow at 5 pm for three quarters of an hour = 26-12-28 17:00-17:45
add drinks tonight at twelve = 26-12-27
add party tomorrow night from 9 to 2 = 26-12-28
put drinks in tomorrow evening from 8 to 12 = 26-12-28
add party tomorrow at 8 until 1 in the morning = 26-12-28
add brunch on Friday from 10 to 12 in the morning = 27-01-01
add call tomorrow at 3 pm New York time = 26-12-28
add call tomorrow at 3 pm CET = 26-12-28
add call tomorrow at 3 pm Pacific = 26-12-28
my flight lands at 6 pm tomorrow so add dinner to my calendar for tomorrow = 26-12-28
put work in my calendar tomorrow from 10 to 6 am = 26-12-28
book a train to Boston on Friday arriving at 5 pm = 27-01-01
add yoga tomorrow at 11 Main Street = 26-12-28
get me a haircut on Friday but I can't do 3 pm = 27-01-01
book a dentist appointment on Friday avoid 3 pm = 27-01-01
get me a haircut on Friday I'm busy from 1 to 3 pm = 27-01-01
get me a haircut on Friday I'm at work from 9 to 5 pm = 27-01-01
book a haircut tomorrow, I finish work at 5 pm = 26-12-28
book a cab tomorrow I have a meeting at 6 pm = 26-12-28
book a babysitter for Friday the show starts at 8 pm = 27-01-01
book a dentist appointment on Friday from 3 pm onwards = 27-01-01
put Midnight Mass in my calendar for December 31st = 26-12-31
add dentist on Tuesday at 3 pm with a 15 minute buffer = 26-12-29 15:00
add dentist on Tuesday at 3 pm, allow 20 minutes for parking = 26-12-29
add dentist on Tuesday at 3 pm notify me 30 minutes prior = 26-12-29 15:00
reserve a table for four tomorrow, the show starts at 8 pm = 26-12-28
book a haircut for tomorrow, I'm at work until 4 pm = 26-12-28
add dentist to my calendar on Friday at 3 pm with a 30 minute reminder = 27-01-01 15:00
add a workshop to my calendar on Friday at 3 pm with a 15 minute break = 27-01-01 15:00
add dentist tomorrow at 3 pm and set a 30 minute reminder = 26-12-28 15:00"""


@pytest.mark.parametrize("line", PARTLY.split("\n"))
def test_what_is_clear_is_kept_when_the_rest_is_not(line):
    text, _, expected = line.partition(" = ")
    assert show(wish(text)) == expected and not wish(text).timeless


HOURS = ("30 minutes", "45 minutes", "1 hour", "1 hour 30 minutes", "2 hours")


def lengths(chosen, role="radio", labels=HOURS, known=True):
    obs = form(("Date (like 2026-05-31)", "2026-12-30"), ("Time (like 14:30)", "18:45"))
    obs.elements.insert(2, Element(49, "text", "Duration"))
    for i, label in enumerate(labels):
        on = label == chosen
        obs.elements.insert(3 + i, Element(50 + i, role, label, ("checked" if on else "not checked") if role == "radio" else "",
                                    (300, i * 30, 80, 20), pressable=True, chosen=on if known else None))
    return obs


COURT = "Reserve court two for us on Wednesday, starting quarter to seven in the evening, for an hour and a half."


@pytest.mark.parametrize("role,known", [("radio", True), ("button", True), ("button", False)])
def test_the_length_is_chosen_before_saving(role, known):
    obs, w = lengths("1 hour", role, known=known), wish(COURT)
    assert "1 hour 30 minutes" in whens.objection(w, CLICK, at(obs, "Save"), obs)
    e, text = whens.repair(w, CLICK, at(obs, "Save"), obs)
    assert e.label == "1 hour 30 minutes" and text is None and whens.helps(w, CLICK, e, obs)
    assert whens.objection(w, CLICK, e, obs) is None
    assert "instead" in whens.objection(w, CLICK, at(obs, "2 hours"), obs)
    done = lengths("1 hour 30 minutes", role, known=known)
    assert whens.objection(w, CLICK, at(done, "Save"), done, {"1 hour 30 minutes"}) is None


def test_a_length_that_is_not_offered_or_not_asked_for_is_left_alone():
    obs = lengths("30 minutes", labels=HOURS[:3])
    assert whens.objection(wish(COURT), CLICK, at(obs, "Save"), obs) is None
    obs = lengths("1 hour")
    assert whens.objection(wish("Reserve court two on Wednesday at 6:45 pm"), CLICK, at(obs, "2 hours"), obs) is None


def test_the_length_follows_from_the_end_also_when_the_half_of_the_day_is_open():
    w = wish("The kids want to play tennis on the 21st of February. Reserve court four from half past nine to quarter past "
             "ten that morning.")
    obs = lengths("1 hour")
    assert whens.repair(w, CLICK, at(obs, "Save"), obs)[0].label == "45 minutes"


@pytest.mark.parametrize("label,minutes", [
    ("90 min", 90), ("1h30", 90), ("1h 30m", 90), ("1.5 hours", 90), ("1½ hours", 90), ("Half an hour", 30),
    ("45 mins (£30)", 45), ("1 hour – $45.00", 60), ("three quarters of an hour", 45), ("2 people", None), ("30", None),
    ("Hour", None), ("Book", None)])
def test_lengths_on_buttons(label, minutes):
    assert whens._read_length(label) == minutes


@pytest.mark.parametrize("label,hint,typed,right", [
    ("Date of visit (DD/MM/YYYY)", "", "08/01", "08/01/2027"), ("Date of visit", "DD.MM.YYYY", "8 January", "08.01.2027"),
    ("Date (MM/DD/YYYY)", "", "08/01/2027", "01/08/2027"), ("Date (D/M/YY)", "", "8/1", "8/1/27"),
    ("MM/DD/YYYY", "MM/DD/YYYY", "January 8", "01/08/2027"), ("Date (YYYY-MM-DD)", "", "08/01/2027", "2027-01-08")])
def test_a_typed_date_is_written_the_way_the_field_wants_it(label, hint, typed, right):
    obs, w = form((label, "")), wish("Book him in at the vet for Friday the 8th of January at quarter past eleven")
    obs.elements.insert(0, Element(90, "text", "Date of the visit"))
    at(obs, label).hint = hint
    assert fill(obs, label, typed, w) == right
    at(obs, label).value = typed if "/" in typed else ""
    assert whens.helps(w, {"do": "fill", "text": right}, at(obs, label), obs)
    assert whens.repair(w, CLICK, at(obs, "Save"), obs)[1] == right
    at(obs, label).value = right
    assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None


def test_a_date_of_birth_is_not_the_day_of_the_visit():
    obs, w = form(("Date of birth (DD/MM/YYYY)", "")), wish("Book him in at the vet for Friday the 8th of January at 3 pm")
    assert fill(obs, "Date of birth (DD/MM/YYYY)", "01/02/2020", w) == "01/02/2020"
    assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None


def test_a_date_that_could_be_read_two_ways_fits_when_one_of_them_does():
    obs, w = form(("Date", "")), wish("Book him in at the vet for Friday the 8th of January at 3 pm")
    assert fill(obs, "Date", "08/01/2027", w) == "08/01/2027" == fill(obs, "Date", "08/01/2027", w)


# What an independent review found: each of these once gave the day or time of something else.
REVIEWED = """The wedding is on March 20th. Book a hotel for the night before
My flight is on March 5th at 7 am. Book an airport hotel for the night before
The party is on March 20th. Add a reminder two days earlier
The party is on March 20th. Put cleaning in my calendar for the day after at 10 am
I've a meeting in London on Tuesday. Book me a train the evening before
Remind me the day before Tom's birthday on March 3rd
Add a meeting two days after the wedding on March 5th
The conference starts on March 15th. Book me a hotel from the 14th to the 17th
The wedding is on March 20th. Book a hotel for two nights from the 19th
We move on March 27th. Book the cleaner for the 25th at 9 am
We're in Rome in March. Book a table for the 14th at 8 pm
Easter is on March 28th this year. Book a table for the 28th at 1 pm
Jo wanted Monday but we agreed on Tuesday at 2 pm. Add a call with her
My boss wanted Thursday but we settled on Friday at 4 pm. Put it in my calendar
My dentist appointment is on Friday at 3 pm. Can you make it Monday instead?
My haircut on Friday is at 3 pm. Can you put it back an hour?
I have a call with Jo on Friday at 3 pm. I want it on Monday
I've booked a table for Friday at 7 pm. Make it for six people
Scrap Friday's lunch. Put it on Monday at 1 pm
Put my dentist appointment on Friday back to 4 pm
Put the meeting tomorrow back by 30 minutes
Make my Friday meeting start at 4 pm
Get rid of the 3 pm call on Friday in my calendar
Add gym tomorrow at 6 pm. Also dinner with Sam on Friday at 8 pm
Add gym tomorrow at 6 pm. Then add dinner at 8 pm
Put the dentist in for Monday at 9 am. Put the vet in for 11 am
Book a table for Friday at 7 pm. Book a cab for 6:30 pm
What time is my meeting on Friday? I need to book a cab
Go to March 5th in my calendar
Open the 3 pm event on Friday in my calendar"""


@pytest.mark.parametrize("text", REVIEWED.split("\n"))
def test_other_days_changes_and_several_entries_give_no_opinion(text):
    assert not whens.asked([text], datetime(2027, 2, 10, 10))


BESIDE = """Book a table tomorrow at 7 pm. I'll be 10 minutes late
Book a table for Friday at 7 pm. They hold it for 15 minutes
Add a dentist appointment on Friday at 9 am. They charge if you're 15 minutes late
Add a swim on Friday at 7 am. The pool is a 10 minute walk
Add the dentist on Friday at 9 am. Allow 40 minutes for traffic
Schedule a call with Ben tomorrow at 11 am. Keep 15 minutes free after it
Add a scan on Friday at 9 am. I mustn't eat for 6 hours
Add a scan on Friday at 9 am. I have to fast for 12 hours
Add a meeting tomorrow at 3 pm. The one before lasts 45 minutes
Add a meeting tomorrow at 3 pm. The drive takes 40 minutes
Add a dentist appointment on Friday at 9 am. The journey is 25 minutes
Schedule a call with Ben tomorrow at 11 am. Give me a 10 minute heads up
Put lunch in my calendar for Sunday at noon. The roast takes 3 hours
Add a scan on Friday at 9 am. Results take 2 hours"""


@pytest.mark.parametrize("text", BESIDE.split("\n"))
def test_the_length_of_something_else_is_not_taken(text):
    w = whens.asked([text], datetime(2027, 2, 10, 10))
    assert w.days and len(w.start) == 1 and not w.end and w.length is None


@pytest.mark.parametrize("text", [
    'Get me a haircut on Friday. My interview is at 3 pm',
    "Book a hairdresser for Friday morning. The wedding's at 1 pm",
    "Book a haircut for Saturday. The party's from 7 pm to 11 pm",
    "Book a table for Saturday. We're going to the theatre at 8 pm",
    'Book a table for Saturday. Our show is at 8 pm',
    'Add coffee with Ann to my calendar tomorrow. Her train is at 4 pm',
    'Book a massage for Friday. Yoga is at 6 pm',
])
def test_the_time_of_something_else_is_not_taken(text):
    w = whens.asked([text], datetime(2027, 2, 10, 10))
    assert w.days and not w.start and not w.end and not w.timeless


@pytest.mark.parametrize("text,start,length", [
    ("Add football on Friday. Kick-off is at 3 pm", 900, None), ("Add a call on Friday at 1430 hours", 870, None),
    ("Book me a haircut tomorrow at 4 pm. It's 45 minutes", 960, 45),
    ("Add a meeting tomorrow at 3 pm. It'll take an hour and a half", 900, 90),
    ("Add yoga on Friday at 9 am. The class lasts 75 minutes", 540, 75),
    ("I need a haircut on Friday. Book me in for 3 pm", 900, None),
    ("Add the school concert on Friday. The concert starts at 8 pm", 1200, None),
    ("Put Maya's swimming in for tomorrow. It starts at quarter past four in the afternoon and lasts 45 minutes",
     975, 45)])
def test_a_remark_about_the_entry_itself_counts(text, start, length):
    w = whens.asked([text], datetime(2027, 2, 10, 10))
    assert w.start == {start} and w.length == length


def test_a_time_that_is_not_understood_is_not_asked_for():
    for time in ("on Friday at fourteen thirty", "on Friday at fifteen hundred", "on 25 Feb, 3-4:30 pm"):
        assert not whens.asked([f"Add a meeting {time}"], datetime(2027, 2, 10, 10)).timeless


def page(*rows, start="15:00"):
    """A form with the day and start filled in, and below it (role, label, value) in the order of the page."""
    obs = form((START, "2026-12-28"), (TIME, start), buttons=())
    rows = (*rows, ("button", "Save", ""))
    obs.elements += [Element(40 + i, r, n, v, (0, 300 + i * 30, 80, 20), pressable=r not in ("text", "heading", "textfield"),
                             editable=r == "textfield") for i, (r, n, v) in enumerate(rows)]
    return obs


def radios(*labels, on=0):
    return [("radio", x, "checked" if i == on else "not checked") for i, x in enumerate(labels)]


HOUR = "book the room tomorrow at 3 pm for an hour"


@pytest.mark.parametrize("request_,rows", [
    ("add a call tomorrow at 3 pm for an hour and remind me 10 minutes before",
     [("dropdown", "Duration", "1 hour (options: 30 minutes, 1 hour)"), ("text", "Remind me", ""),
      *radios("10 minutes", "30 minutes", "1 hour")]),
    (HOUR, [("text", "Remind me", ""), *radios("10 minutes", "30 minutes", "1 hour")]),
    (HOUR, [("text", "Parking", ""), *radios("No parking", "1 hour (£2.00)", "2 hours (£4.00)")]),
    (HOUR, [("text", "Extras", ""), *radios("None", "30 minutes", "1 hour")]),
    (HOUR, [("dropdown", "Duration", "1 hour (options: 30 minutes, 1 hour)"), ("text", "Equipment hire", ""),
            ("button", "30 minutes", ""), ("button", "1 hour", "")]),
    (HOUR, [("text", "Cooking time", ""), *radios("30 minutes", "1 hour", "2 hours")]),
    (HOUR.replace("an hour", "15 minutes"),
     [("text", "Duration", ""), *radios("30 minutes", "45 minutes", "1 hour"), ("text", "Remind me", ""),
      *radios("5 minutes", "10 minutes", "15 minutes")]),
    (HOUR.replace("an hour", "30 minutes"),
     [("text", "Duration: 30 min", ""), ("button", "+15 min", ""), ("button", "+30 min", "")]),
    (HOUR.replace("an hour", "50 minutes"), [("text", "Lane", ""), *radios("25 m", "50 m")]),
    (HOUR, [("textfield", "Duration", "1"), ("dropdown", "Unit", "hours (options: minutes, hours)")]),
    (HOUR, [("textfield", "Length", "120"), ("textfield", "Width", "40")]),
])
def test_other_lengths_on_the_page_are_left_alone(request_, rows):
    obs, w = page(*rows), wish(request_)
    assert w.length and whens.objection(w, CLICK, at(obs, "Save"), obs) is None
    for e in obs.elements:
        assert e.role not in ("radio", "button") or whens.misses(w, e, obs) is None
        assert not e.editable or e.el < 40 or fill(obs, e.label, e.value, w) == e.value


def test_the_length_is_found_beside_a_reminder():
    obs = page(("text", "How long?", ""), *radios("30 min", "1 hour", "90 min"), ("textfield", "Notes", ""))
    assert whens.repair(wish(HOUR), CLICK, at(obs, "Save"), obs)[0].label == "1 hour"


@pytest.mark.parametrize("before,label,hint,value", [
    ("Date of birth", "DD/MM/YYYY", "DD/MM/YYYY", "14/03/2019"), ("Details", "DD/MM/YYYY", "DD/MM/YYYY", "14/03/2019"),
    ("", "Start", "DD/MM/YYYY HH:MM", "08/01/2027 15:00"),
    ("", "Date", "DD/MM/YYYY - DD/MM/YYYY", "08/01/2027 - 09/01/2027")])
def test_other_dates_and_longer_formats_are_left_alone(before, label, hint, value):
    obs, w = form((label, value)), wish("book him in at the vet on Friday the 8th of January at 3 pm")
    obs.elements.insert(0, Element(90, "text", before))
    at(obs, label).hint = hint
    assert fill(obs, label, value, w) == value and whens.objection(w, CLICK, at(obs, "Save"), obs) is None


# The second review: another sentence has a day, a time or a length of its own.
ASIDES = """I need a haircut on Friday at 3 pm. The wedding is on Saturday. = 02-12 15:00-
We need a babysitter on Saturday from 6 to 11 pm. The kids have a party on Sunday. = 02-13 18:00-23:00
I need a dentist appointment on March 3rd at 2 pm. I go on holiday on March 10th. = 03-03 14:00-
We need a table on Friday at 7 pm. Mum lands on Thursday. = 02-12 19:00-
Book a table on Saturday at 7 pm. We move house on the 27th. = 02-13 19:00-
The auditors come on March 4th. Put a review meeting in my calendar for Thursday at 2 pm. = 02-11 14:00-
Schedule a call with Ana on Monday at 10 am. The report goes to the board on the 22nd. = 02-15 10:00-
Put lunch with Priya in my calendar for Saturday at half twelve. My parents are visiting from the 20th. = 02-13 0:30/12:30-
Schedule a call tomorrow from 2 to 3 pm, there's a strike on Monday. = 02-11 14:00-15:00
Book the studio tomorrow from 4 to 6 pm because our gig is on Saturday. = 02-11 16:00-18:00
Book a massage on Friday at 3 pm, I'm back at work on Monday. = 02-12 15:00-
Book the vet on Friday at 3 pm, we're leaving on Sunday. = 02-12 15:00-
I rang them this morning. Schedule a call with the bank tomorrow from 2 to 2:30 pm. = 02-11 14:00-14:30
Add a meeting on Friday at 9. I'm out tonight. = 02-12 9:00/21:00-
Add a dentist appointment on Tuesday at quarter past ten. Send the confirmation tonight. = 02-16 10:15/22:15-
My exam is on March 5th. Add drinks to my calendar for the next day at 7 pm. = -
Lee is off on Monday. Schedule a call with him at 10 am the next day. = -
Mum's birthday is on March 5th. Add lunch to my calendar for that Sunday at 1 pm. = -
Book me a haircut on Friday at 3 pm, it costs 60 pounds an hour. = 02-12 15:00-
Book the court tomorrow at 6 pm. £8 an hour is fine. = 02-11 -
Book the court tomorrow at 6 pm. It's 8 pounds for an hour. = 02-11 18:00-
Book me a haircut on Friday at 3 pm, I only get 30 minutes for lunch. = 02-12 15:00-
Schedule a call on Tuesday at 11 am. We don't need an hour. = 02-16 11:00-
Add yoga to my calendar tomorrow at 6:30 pm. Then block 30 minutes for a shower. = 02-11 18:30-
Book the vet for Monday. I've got to pick up the kids at 4. = 02-15 -
Book the vet for Monday. Sam has a meeting at 11 am that day. = 02-15 -
Book the vet for Monday. I've a call at 11 am. = 02-15 -
Book the vet for Monday. Happy hour is from 5 to 7 pm. = 02-15 -
Get me a dentist appointment on Tuesday. Opening hours are 9 am to 5 pm. = 02-16 -
Book the vet for Monday. My shift finishes at 2 pm. = 02-15 -
Book the vet for Monday. Dinner is at 8 pm. = 02-15 -
Book the vet for Monday. Rosa will join us at 4 pm. = 02-15 -
Book the vet for Monday. There's a fire drill at 2 pm. = 02-15 -
Get me a dentist appointment on Tuesday. 10 would be perfect. = 02-16 -
Get me a dentist appointment on Tuesday. Around 10 if possible. = 02-16 -
Get me a haircut. The wedding is on Saturday. = -
My train gets in at 6 pm tomorrow. Book me a cab to the hotel for 6:30. = -"""


@pytest.mark.parametrize("line", ASIDES.split("\n"))
def test_the_sentence_that_asks_for_the_entry_decides(line):
    text, _, expected = line.partition(" = ")
    w = whens.asked([text], datetime(2027, 2, 10, 10))

    def clock(times):
        return "/".join(f"{t // 60}:{t % 60:02}" for t in sorted(times))
    days = " ".join(f"{d:%m-%d}" for d in sorted(w.days)) + ".." * bool(w.last)
    assert f"{days} {clock(w.start)}-{clock(w.end)}".strip() == expected and not w.timeless


@pytest.mark.parametrize("rows", [
    [("text", "Would you like a foot massage as well?", ""), *radios("No thanks", "30 minutes", "1 hour")],
    [("heading", "Reminder", ""), ("text", "We will send you a text message.", ""), ("button", "10 minutes", ""),
     ("button", "30 minutes", ""), ("button", "1 hour", "")],
    [("heading", "Time scale", ""), ("button", "15 min", ""), ("button", "30 min", ""), ("button", "1 hour", "")],
    [("button", "Duration: 1 hour", "collapsed"), ("button", "Alert: none", "expanded"), ("option", "10 minutes", ""),
     ("option", "30 minutes", ""), ("option", "1 hour", "")],
    [("button", "Reminder: none", "expanded"), ("option", "10 minutes", ""), ("option", "1 hour", "")],
    [("heading", "Duration", ""), ("button", "1 hour 30 €", ""), ("button", "2 hours 55 €", "")],
])
@pytest.mark.parametrize("long", ["an hour", "an hour and a half"])
def test_choices_that_do_not_say_how_long_the_booking_is(rows, long):
    obs, w = page(*rows), wish(HOUR.replace("an hour", long))
    if rows[0][1] == "Duration" and long == "an hour":
        assert whens.repair(w, CLICK, at(obs, "Save"), obs)[0].label == "1 hour 30 €"
        return
    assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None
    assert not any(whens.misses(w, e, obs) for e in obs.elements)


@pytest.mark.parametrize("label,hint,value", [
    ("Date (like 2026-05-31)", "DD/MM/YYYY", "2027-01-08"), ("Date", "DD/MM/YYYY", "08 / 01 / 2027"),
    ("Date", "DD/MM/YYYY", "2027-01-08"), ("When", "DD/MM/YYYY", "08/01/2027 - 09/01/2027")])
def test_a_right_date_in_another_form_is_left_alone(label, hint, value):
    obs, w = form((label, value)), wish("book him in at the vet on Friday the 8th of January at 3 pm")
    at(obs, label).hint = hint
    assert fill(obs, label, value, w) == value and whens.objection(w, CLICK, at(obs, "Save"), obs) is None


def test_a_heading_is_not_the_name_of_a_field():
    obs, w = form(("DD/MM/YYYY", "14/03/1985")), wish("book him in at the vet on Friday the 8th of January at 3 pm")
    obs.elements.insert(0, Element(90, "heading", "Your appointment"))
    at(obs, "DD/MM/YYYY").hint = "DD/MM/YYYY"
    assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None


# The third review: corrections, days that are out of the question, other people's times and lengths.
OTHERS = """Book a table for Friday at 7 pm. No, Saturday. = -
Book a table for Friday at 7 pm. Sorry, 8 pm. = -
Book a table for Friday at 7 pm. I mean 8 pm. = -
Book a table for Friday at 7 pm. Actually Saturday is better. = -
Book a table for Friday at 7 pm. Saturday would be better. = -
Put a catch-up with Dana in my calendar on Monday at 2 pm. Sorry, I meant Tuesday. = -
Put a catch-up with Dana in my calendar on Monday at 2 pm. No wait, 3 pm. = -
Add a viewing on Thursday at 5 pm. Scratch that, 5:30. = -
Book a haircut on Friday at 3 pm. Wait, no, Saturday at 3 pm. = -
Schedule a call with Lena for tomorrow at 2 pm for an hour. No, half an hour. = -
Schedule a call with Lena on February 25th from 2 to 3 pm to discuss the launch on Monday. = -
Book the meeting room on February 25th from 2 to 4 pm to prepare for the board meeting on March 2nd. = -
Add lunch on Friday from 12 to 1 pm to talk about Monday. = -
Schedule a meeting tomorrow from 10 to 11 am to plan the party on Saturday. = -
Schedule a call with Lena on February 25th from 2 to 3 pm, payday is Friday. = 02-25 14:00-15:00
Get me a slot with the physio on March 2nd at 9:15, Nadia is free from 2 to 4 pm on Thursday. = 03-02 9:15/21:15-
Book the studio tomorrow at 10 am to rehearse for the gig on Saturday = -
I'm away on Friday. Book me a haircut at 3 pm. = -
I can't do Friday. Book me a haircut at 3 pm. = -
I'm busy on Friday. Book me a haircut at 3 pm. = -
We're flying to Spain on Friday. Book me a haircut at 3 pm. = -
Tuesday is fully booked. Get me a dentist appointment at 10 am. = -
Anything but Tuesday. Book me a cleaner at 10 am. = -
Book me a haircut because I fly on Saturday. = -
I've got an interview on Tuesday. Get me a haircut at 10 am = -
Need a haircut, the wedding's on Saturday = -
Schedule a dentist appointment on Monday. At 9 am I have school drop-off. = 02-15 -
Schedule a dentist appointment on Monday. From 2 to 4 pm the kids are at football. = 02-15 -
Book a dentist appointment for Friday. At 9 am I have a meeting. = 02-12 -
My lunch break is from 12 to 1, so book the small meeting room tomorrow. = 02-11 -
Book the small meeting room tomorrow, the baby naps from 1 to 3 pm. = 02-11 -
Get us a table for two on Friday, the film ends at 9 pm. = 02-12 -
Book me a haircut on Friday at 3 pm, Tom can't come because he works until 8 pm. = 02-12 15:00-
Schedule a dentist appointment on Monday. My meeting with Jo is at 3 pm. = 02-15 -
Book me a haircut on Friday at 3 pm. They told me it's 60 euros for the hour. = 02-12 15:00-
Book the hall for Sunday at 2 pm. I've been on hold for an hour. = 02-14 14:00-
Book me a massage on Friday at 3 pm. It's 70 for an hour. = 02-12 15:00-
Book a massage on Tuesday at 2 pm. They do an hour for 60. = 02-16 14:00-
Book me a haircut on Friday at 3 pm, the drive there is about 25 minutes. = 02-12 15:00-
Schedule a call on Friday. 1700 hours. = 02-12 -
Schedule a call on Friday. The time is five. = 02-12 -
Add a call with Jo to my calendar on Friday. The usual time, five. = 02-12 -
Schedule a call on Friday. 17h30. = 02-12 -
Schedule a call on Friday. 5ish. = 02-12 -
Schedule a call on Friday. She can do five. = 02-12 -
Schedule a call on Friday. How about five? = 02-12 -
Schedule a call on Friday. We said five. = 02-12 -
Schedule a call on Friday. Bring the two contracts. = -
Schedule a call on Friday with Ann. = 02-12 - ask
Book a table for Friday at 7 pm. No rush though. = 02-12 19:00-
Add a course from March 3rd at 9 am until March 5th at 4 pm to my calendar = -
Book me a haircut. Friday at three would be ideal. = 02-12 3:00/15:00-"""


# The fourth: more ways to take something back, and times of something else in front of the request.
OTHERS += """
Book a table for Friday at 7 pm, I mean Saturday. = -
Book a table for Friday at 7 pm, I mean 8 pm. = -
Book a table for Friday at 7 pm. Um, Saturday. = -
Book a table for Friday at 7 pm. Well, 8 pm. = -
Book a table for Friday at 7 pm. Ah no, 8 pm. = -
Book a table for Friday at 7 pm. My mistake, Saturday. = -
Book a table for Friday at 7 pm. On reflection 8 pm. = -
Book a table for Friday at 7 pm. Let's say Saturday. = -
Book a table for Friday at 7 pm. Saturday. = -
I finish work at 5:30. Book me in with the physio on Monday. = 02-15 -
Maya finishes school at 3:15. Get her a dentist appointment on Tuesday. = 02-16 -
Maya has piano at 5 pm. Get her a haircut on Tuesday. = 02-16 -
The film starts at 9. Book me in with the physio on Monday. = 02-15 -
I'll leave the office at 2, so book me in with the physio on Monday. = 02-15 -
Rain is forecast from 4 pm. Book me in with the physio on Monday. = 02-15 -
Room 4 is taken until 3. Book me in with the physio on Monday. = 02-15 -
The dentist opens at 8 am. Book me in for Tuesday. = 02-16 -
Maya naps at 1 pm. Book me in with the physio on Monday. = 02-15 -
Get me a haircut on Thursday morning. The next class is on Saturday at 9 am. = 02-11 -
Add a parents' evening to my calendar on February 25th. The other meeting is on Friday at 4 pm. = 02-25 -
Add a meeting with HR on Friday. My first meeting is at 9 am. = 02-12 -
Add a call with Ann on Friday. The call with Bob starts at 2 pm. = 02-12 -
Book a piano lesson on Monday. The piano tuner is coming at 2 pm. = 02-15 -
Book a swim lesson on Monday. The swim club starts at 7 pm. = 02-15 -
Book a meeting room on Monday. The room gets locked at 7 pm. = 02-15 -
Book a tour of the castle on Sunday. The castle opens at 10 am. = 02-14 -
Book the court for Saturday. The course next door finishes at 4 pm. = 02-13 -
Book a piano lesson on Monday. The lesson starts at 2 pm. = 02-15 14:00-
Book a cleaner for Monday at 9 am for two hours, prices go up on March 1st. = -
Book me in with the physio on Monday, prices go up on March 1st. = -
Book me a cleaner on Monday at 9 am, relatives come on March 1st. = -
Book me a haircut on Friday at 3 pm, schools break up on the 19th. = -
Book me a haircut on Friday the 19th at 3 pm. = 02-19 15:00-
Add drinks with Sam to my calendar on Monday in three weeks at 6 pm. = -
Book the vet for Tuesday in two weeks at 9 am. = -
Add drinks to my calendar on Friday, not this one but the one after, at 6 pm. = -
Pencil in coffee with Uma Thursday 11 ish. = 02-11 -
Add coffee with Uma to my calendar on Thursday 11ish. = 02-11 -"""


@pytest.mark.parametrize("line", OTHERS.split("\n"))
def test_only_what_is_surely_about_the_entry_counts(line):
    text, _, expected = line.partition(" = ")
    w = whens.asked([text], datetime(2027, 2, 10, 10))

    def clock(times):
        return "/".join(f"{t // 60}:{t % 60:02}" for t in sorted(times))
    said = f"{' '.join(f'{d:%m-%d}' for d in sorted(w.days))} {clock(w.start)}-{clock(w.end)}{' ask' * w.timeless}"
    assert said.strip() == expected and not w.last


@pytest.mark.parametrize("rows", [
    [("heading", "Group lesson", ""), *radios("60 min"), ("heading", "Private lesson", ""), *radios("30 min", "1 hour")],
    [("text", "Do you need childcare during your visit?", ""), *radios("30 min", "1 hour", "2 hours")],
    [("text", "Extend your session by", ""), *radios("30 min", "1 hour")],
    [("text", "Session length: 60 minutes", ""), ("heading", "Floodlights", ""), *radios("30 min", "1 hour")],
    [("text", "Session length: 60 minutes", ""), ("checkbox", "Floodlights", ""), *radios("30 min", "1 hour")],
    [("text", "How long can we hold the court if you are late?", ""), *radios("15 min", "30 min", "1 hour")],
    [("text", "Show slots every", ""), ("button", "30 min", ""), ("button", "1 hour", "")],
    [("heading", "Parking", ""), ("text", "Duration", ""), *radios("30 min", "1 hour")],
    [("heading", "Projector", ""), ("text", "Duration", ""), *radios("30 min", "1 hour")],
    [("heading", "Reminder", ""), ("text", "How long?", ""), *radios("10 min", "30 min", "1 hour")],
    [*radios("10 min", "30 min", "1 hour")]])
def test_lengths_of_something_else(rows):
    obs, w = page(*rows), wish(HOUR)
    assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None
    assert not any(whens.misses(w, e, obs) for e in obs.elements)


@pytest.mark.parametrize("before,label", [(("text", "Date of birth", ""), "DD/MM/YYYY"),
                                          (("textfield", "Signature", "Bo"), "Date")])
def test_dates_of_something_else(before, label):
    obs, w = page(before, ("text", "*", ""), ("textfield", label, "14/03/1985")), wish(
        "book him in at the vet tomorrow at 3 pm")
    at(obs, label).hint = "DD/MM/YYYY"
    assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None
    assert fill(obs, label, "14/03/1985", w) == "14/03/1985"


def test_the_name_of_the_group_counts_as_its_heading():
    obs, w = page(*radios("30 min", "1 hour")), wish(HOUR)
    for name, wanted in (("Reminder", False), ("Duration", True)):
        for e in obs.elements:
            e.group = name if e.role == "radio" else ""
        assert bool(whens.objection(w, CLICK, at(obs, "Save"), obs)) == wanted


@pytest.mark.parametrize("form_", ["DD/MM/YYYY", "D.M.YY", "MM/DD/YYYY", "YYYY/MM/DD", "YYYY.MM.DD", "YYYY-MM-DD", "dd-mm-yy"])
def test_what_is_written_is_read_back(form_):
    e = Element(1, "textfield", "Date", editable=True, hint=form_)
    d = date(2027, 1, 8)
    written = whens._write_as(whens._format(e), d)
    assert whens._read_as(whens._format(e), written) == d == whens._read_as(whens._format(e), written + ".")


@pytest.mark.parametrize("before,label,request_", [
    (("text", "When did your symptoms begin?", ""), "Date", "book me in at the clinic tomorrow at 3 pm"),
    (("heading", "Insurance", ""), "Start date", "book me in at the clinic tomorrow at 3 pm"),
    (("text", "Hello", ""), "Departure date", "book me in at the travel clinic tomorrow at 3 pm"),
    (("text", "Hello", ""), "Event date", "book a cake tasting tomorrow at 3 pm")])
def test_other_typed_dates(before, label, request_):
    obs, w = page(before, ("textfield", label, "14/12/2025")), wish(request_)
    obs.elements = [e for e in obs.elements if not e.label.startswith("Start date (like")]
    at(obs, label).hint = "DD/MM/YYYY"
    assert whens.objection(w, CLICK, at(obs, "Save"), obs) is None and fill(obs, label, "14/12/2025", w) == "14/12/2025"


def test_a_birth_date_in_three_lists():
    w = wish("book me in at the clinic on January 8th")
    for name, wanted in (("Date of birth", False), ("Date", True)):
        obs = page(("text", name, ""), ("dropdown", "Day", "14 (options: 1, 2, 8, 14)"),
                   ("dropdown", "Month", "March (options: January, March)"), ("dropdown", "Year", "2026 (options: 2026, 2027)"))
        obs.elements = [e for e in obs.elements if not e.label.startswith("Start date")]
        assert bool(whens.repair(w, CLICK, at(obs, "Save"), obs)) == wanted


def test_a_break_is_not_the_booking():
    obs, w = form(("Length of break (minutes)", "10"), ("Length (minutes)", "10")), wish(HOUR)
    assert fill(obs, "Length of break (minutes)", "10", w) == "10" and fill(obs, "Length (minutes)", "10", w) == "60"


@pytest.mark.parametrize("end,wrong", [("11:00", True), ("17:00", False)])
def test_an_end_before_the_start_is_looked_at_again(end, wrong):
    obs = form((START, "2026-12-28"), (TIME, "16:15"), ("End time (like 14:30)", end))
    assert whens.backwards(wish("put swim in my calendar tomorrow at 4:15 pm"), obs) == wrong
