"""Bookings that are calendar entries, as opposed to tables and flights."""

import pytest
from test_claims import screen

from voice_cua import claims, plans
from voice_cua.claims import Record, owed
from voice_cua.types import Element

# "#" separates what was said later, before anything was saved.
ENTRIES = """make a booking in my calendar|make a booking in my calendar for tomorrow|I need a booking in my calendar
book a slot in my calendar for Friday at 3|reserve Friday afternoon in my calendar|book lunch with Maya in my calendar
book a call with Tom in my calendar on January 25th 2027 at 9 am|book a meeting with Anna in my calendar at two pm
book lunch with Maya in my calendar for January 20th 2027 at noon|in my calendar, book lunch with Maya on Friday
make a booking in my calendar called gym on February 12th 2027 at 3 pm|please book a catch-up with Priya in my calendar
I need a booking in my calendar called gym on January 22nd 2027 at 6 pm|book lunch in my calendar and save it
can you make a booking in my calendar called dentist on Friday at 3|book a 30 minute call with Tom in my work calendar
book an appointment in my calendar for Friday at 3|we need to book a meeting with Tom in our calendar
book a lunch meeting with Dave in my calendar on Thursday|make a booking in my calendar for lunch with Maya on Friday
book an hour slot in my calendar for a call with Tom|make a booking in my calendar tomorrow at one, lunch with Maya
book a meeting in my calendar on Friday, call it Lunch|book a call with Tom in my calendar about the meeting
make a booking in my calendar#a call with Tom at four|make a booking in my calendar#call it gym#at 3
make a booking in my calendar#yes book it|make a booking in my calendar#book it for 3 pm|book lunch in my calendar
make a booking in my calendar#lunch with Maya at one|make a booking in my calendar#gym|make a booking in my calendar#at 3
make a booking in my calendar for Friday#no, Thursday|make a booking in my calendar for Friday#yes, at 3"""
# Everything that is not clearly one entry for "my calendar" stays what it was.
BOOKINGS = """book a table for six and put it in my calendar|book a taxi for the party in my calendar
book a table for six on the terrace for the dinner in my calendar|book tickets for the show in my calendar
book lunch with Maya in my calendar#add a call with Tom at four|book lunch with Maya in my calendar#a call with Tom at four
book lunch with Maya in my calendar#dinner with Tom at seven|book lunch with Maya in my calendar#one with Tom on Monday
book lunch with Maya in my calendar#cancel the one with Anna|book lunch with Maya in my calendar#move the call with Anna to four
make a booking in my calendar#lunch with Maya#a call with Tom|make a booking in my calendar#a call with Tom#add milk to my list
book lunch with Tom in my calendar one with Anna|book a slot for gym in my calendar a slot for yoga
make a booking in my calendar on January 3rd January 5th|make a booking in my calendar for Friday tennis with Tom lunch with Jo
book lunch with Maya in my calendar dinner with Tom|book lunch with Maya in my calendar on Friday, dinner with Tom at seven
book a meeting with Anna in my calendar at three a call with Tom at four|make a booking in my calendar at three gym at four
book a call with Tom in my calendar for Friday, cancel the one with Anna|book a call with Tom in my calendar let Anna know
book lunch with Tom in my calendar move the call with Anna to four|book a haircut in my calendar|book a haircut between meetings in my calendar|book a call at a free time in the calendar
find a free day in my calendar and book a haircut|make a booking at Luigi's for a free evening in my calendar
make a booking in my calendar for two people|book lunch at Luigi's in my calendar|book lunch for six people in my calendar
book a lunch meeting for six of us in my calendar|book a lunch meeting in my calendar on the terrace
book a meeting room in my calendar|make a booking in the calendar for Friday|make a reservation in the calendar
open my calendar and book lunch with Maya on Friday|book a meeting with Anna on Friday|book a call with the doctor
book a call with my bank|book a lunch meeting at Luigi's for a party of six|book a meeting on Friday if my calendar is free
make a booking in my calendar on Booksy|book two meetings in my calendar|book a meeting with the dentist in my calendar
make a booking in my calendar for Friday and the same for Monday|make a booking in my calendar for Friday also Monday
make a booking in my calendar for Friday and Monday|book lunch with Maya in my calendar and a table at Luigi's
book lunch with Maya in my calendar also a table at Luigi's|book lunch with Maya in my calendar and dinner with Tom
book lunch with Tom on Monday and Anna on Tuesday in my calendar|book lunch with Maya in my calendar then a haircut
make a booking in my calendar for Friday and another one for Monday|make a booking in my calendar#a table for two at Luigi's
make a booking in my calendar#and another one for Monday|make a booking in my calendar#also book a haircut
make a booking in my calendar#I need a taxi too|make a booking in my calendar#do the same for Monday
make a booking in my calendar#now find a table at Luigi's and reserve it|make a booking in my calendar#dinner at Luigi's"""


def _each(texts):
    return [t.split("#") for t in texts.replace("\n", "|").split("|")]


@pytest.mark.parametrize("texts", _each(ENTRIES))
def test_one_clear_entry_in_my_calendar(texts):
    assert owed(texts) == {"plan": 1}
    assert "buy" in owed(texts, entry=False)


@pytest.mark.parametrize("texts", _each(BOOKINGS))
def test_anything_else_is_an_ordinary_booking(texts):
    assert "buy" in owed(texts) and "plan" not in owed(texts)


def test_a_booking_that_is_not_to_be_made_yet():
    assert "plan" not in owed(["make a booking in my calendar but don't save it yet"])
    assert not owed(["what is in my calendar on Friday"]) and not owed(["add a meeting to my calendar"])


@pytest.mark.parametrize("text,thanks", [("no thanks", True), ("that's all", True), ("no, that's it, thank you", True),
                                         ("great, thanks", True), ("great", False), ("ok", False), ("more", False), ("nothing more", True),
                                         ("I saved it myself", True), ("I added it to my calendar, thanks", True),
                                         ("I saved it myself, now a call with Anna on Monday", False),
                                         ("I already saved it, do Monday now", False), ("do the same for Monday", False), ("one more on Monday", False),
                                         ("and on Monday too", False), ("a table for two at Luigi's please", False)])
def test_what_ends_the_task_and_what_asks_for_more(text, thanks):
    assert plans.is_thanks(text) is thanks


def test_other_words_about_it():
    assert not claims.says_booked("make a booking in my calendar", "The booking has been made.")
    assert claims.says_booked("make a booking for six", "The booking has been made.")
    for done in ("I saved it myself", "I added it", "I've already created the event", "I added it to my calendar, thanks"):
        assert "plan" in claims.by_user(done, True) and "plan" not in claims.by_user(done), done
    for part in ("I added Anna as a guest", "I already added the title", "I've added the title, carry on", "I added a note"):
        assert not claims.by_user(part, True), part


FORM = screen("field Title=Lunch", "button Save", "button Cancel")


def press(record, before, label, after):
    e = next(e for e in before.elements if e.label == label)
    record.note({"do": "click"}, e, None, before, after, plan=True)
    return record


@pytest.mark.parametrize("before,label,after,taken", [
    (FORM, "Save", screen("Lunch on Friday", "button New event"), True),
    (FORM, "Save", screen("Event saved", "button Create"), True),
    (screen("field Title=Lunch", "button Create", "button Cancel"), "Create", screen("Lunch", "button New event"), True),
    (screen("field Title=Lunch", "button Add"), "Add", screen("Lunch"), True),
    (FORM, "Cancel", screen("button New event"), False),
    (FORM, "Save", screen("field Title=Lunch", "button Save", "button Cancel", "Please enter a date"), False),
    (FORM, "Save", screen("field Title=Lunch", "button Save", "button Cancel", "One moment"), False),
    (screen("button New event"), "New event", FORM, False),
    (screen("button Create"), "Create", FORM, False),  # opens the form
    (screen("field Title=Lunch", "button Done", "button Save"), "Done", screen("field Title=Lunch", "button Save"), False),
    (screen("button Confirm"), "Confirm", screen("button Pay $20"), False),
    (screen("button Add guests"), "Add guests", screen("Guests"), False),
    (screen("button Book"), "Book", screen("Your meeting is booked"), True)])
def test_when_it_is_in_the_calendar(before, label, after, taken):
    assert bool(press(Record(), before, label, after).taken.get("plan")) is taken


@pytest.mark.parametrize("answer", ["Send", "Don't send"])
def test_the_question_about_invitations_comes_after_saving(answer):
    ask = screen("Would you like to send invitations?", "button Send", "button Don't send", "button Back to editing",
                 "button Cancel")
    r = press(Record(), FORM, "Save", ask)
    assert not r.taken.get("plan") and press(r, ask, answer, screen("Lunch on Friday")).taken["plan"] == 1


def test_a_calendar_button_counts_only_for_calendar_requests():
    r = Record()
    r.note({"do": "click"}, Element(0, "button", "Create", "", (0, 0, 9, 9)), None, screen("button Create"), screen("New"))
    assert not r.taken
    assert not claims.serves({"buy"}, {"do": "click"}, Element(0, "button", "Create", "", (0, 0, 9, 9)))


OVERVIEW = screen("Lunch on Friday", "button Create", "button Today")
MENU = screen("button Create", "button Today", "menuitem Event", "menuitem Task")


def test_a_create_button_that_opens_a_menu_makes_nothing():
    r = press(Record(), screen("button Create", "button Today"), "Create", MENU)
    r = press(r, MENU, "Event", FORM)
    r = press(r, screen("button Create", "button Today"), "Create", MENU)  # and once more
    assert not r.taken.get("plan")
    assert press(r, FORM, "Save", OVERVIEW).taken["plan"] == 1


@pytest.mark.parametrize("out", ["Cancel", "Go back"])
@pytest.mark.parametrize("yes", ["Save anyway", "Yes", "OK", "Continue"])
def test_a_question_about_a_clash_has_to_be_answered(yes, out):
    ask = screen("This overlaps with Dentist", f"button {yes}", f"button {out}")
    r = press(press(Record(), screen("button New event"), "New event", FORM), FORM, "Save", ask)
    assert not r.taken.get("plan")
    assert press(r, ask, yes, OVERVIEW).taken.get("plan") == 1
    r = press(press(Record(), FORM, "Save", ask), ask, out, FORM)
    assert not r.taken.get("plan")


def test_agreeing_to_something_else_saves_nothing():
    date = screen("Pick a date", "button OK", "button Cancel")
    r = press(press(Record(), screen("button New event"), "New event", FORM), date, "OK", FORM)
    assert not press(r, date, "OK", OVERVIEW).taken.get("plan")
    lose = screen("Discard your changes?", "button Yes", "button No")
    assert not press(press(r, FORM, "Save", lose), lose, "Yes", OVERVIEW).taken.get("plan")


@pytest.mark.parametrize("text", ["Sorry, that time is no longer available", "This time slot is already taken",
                                  "You already have an event at this time", "Another event is already booked then", "That time has been taken",
                                  "Sorry, this time is no longer free", "This time slot is full",
                                  "There is a scheduling conflict", "Please pick again"])
def test_a_time_that_was_taken_meanwhile_is_not_booked(text):
    form = screen("field Name=Ann", "button Schedule Event")
    r = press(Record(), form, "Schedule Event", screen(text, "button View other times"))
    assert not r.taken.get("plan")


@pytest.mark.parametrize("extra", ["button No thanks", "button Close", "field Search=", "button OK"])
def test_other_controls_do_not_make_an_overview_a_form(extra):
    home, menu = screen("button Create", "button Today", extra), screen("button Create", "button Today", extra, "menuitem Event")
    r = press(Record(), home, "Create", menu)
    assert not press(press(r, menu, "Event", FORM), home, "Create", menu).taken.get("plan")
    assert press(r, FORM, "Save", home).taken["plan"] == 1


@pytest.mark.parametrize("button", ["Submit", "Complete booking", "Finish", "Book now", "Schedule Event"])
@pytest.mark.parametrize("text", ["Your meeting is confirmed", "Booking confirmed", "Thank you, see you on Friday"])
def test_a_page_for_appointments(button, text):
    assert press(Record(), screen("field Name=Ann", f"button {button}"), button, screen(text)).taken["plan"] == 1


@pytest.mark.parametrize("before,label,after", [
    (screen("Pick a time", "button 3:00 PM", "button Confirm"), "Confirm", screen("Review", "button Continue", "button Back")),
    (screen("field Name=Ann", "button Confirm"), "Confirm", screen("Review", "button Next")),
    (screen("field Title", "button Save"), "Save", screen("field Title", "button Save", "Enter a title")),
    (screen("field Title", "field Date", "button Save"), "Save", screen("Event saved", "(No title)", "button Create")),
    (screen("field Title", "field Guest=Tom", "button Add", "button Save"), "Add",
     screen("field Title", "field Guest", "button Add", "button Save", "Tom"))])
def test_more_to_do_before_it_is_saved(before, label, after):
    assert not press(Record(), before, label, after).taken.get("plan")


def test_a_calendar_to_leaf_through_and_a_form_that_is_always_there():
    after = screen("Lunch on Friday", "button Today", "button Previous", "button Next")
    assert press(Record(), FORM, "Save", after).taken["plan"] == 1
    before, after = screen("field Event=Lunch", "button Add"), screen("field Event", "button Add", "Lunch")
    assert press(Record(), before, "Add", after).taken["plan"] == 1


@pytest.mark.parametrize("after", [
    screen("Choose a time", "button 10:00", "button 11:30"), screen("button 10:00", "button 11:30"),
    screen("Choose your stylist", "button Anna", "button Marco"), screen("Check your email to confirm your booking"),
    screen("We sent you a text message. Reply YES to complete the booking")])
@pytest.mark.parametrize("button", ["Book", "Confirm", "Schedule Event"])
def test_a_page_that_wants_something_first(button, after):
    assert not press(Record(), screen("field Name=Ann", f"button {button}"), button, after).taken.get("plan")


def test_not_sending_leaves_the_form_open():
    ask = screen("Send this invitation without a title?", "button Send", "button Don't send")
    r = press(Record(), FORM, "Save", ask)
    assert not press(r, ask, "Don't send", FORM).taken.get("plan")


@pytest.mark.parametrize("page,label,empty", [
    (screen("field Title", "field Date", "button Save"), "Save", "Title"),
    (screen("field Title", "field Date=May 3", "button Save"), "Save", "Title"),  # the date was there from the start
    (screen("field Title=Gym", "field Notes", "button Save"), "Save", None),
    (screen("search Search", "button Create"), "Create", None), (screen("field Title", "button New event"), "New event", None)])
def test_an_empty_form_is_not_saved(page, label, empty):
    e = next(e for e in page.elements if e.label == label)
    assert claims.saves_blank({"do": "click"}, e, page) == empty


@pytest.mark.parametrize("text", ["Your event was not saved", "Event not saved", "You are offline. Your changes were not saved",
                                  "No internet connection", "Something went wrong", "Your session has expired"])
def test_a_page_that_says_it_was_not_saved(text):
    assert not press(Record(), FORM, "Save", screen(text, "button New event", "button Today")).taken.get("plan")


@pytest.mark.parametrize("after", [
    screen("Log in to continue", "button Log in"), screen("Which doctor would you like?", "button Dr Smith"),
    screen("Available times", "button 10:00 AM - 10:30 AM"), screen("Please verify your email address"),
    screen("There is no availability this week"), screen("Review your booking", "button Back", "button Edit")])
@pytest.mark.parametrize("button", ["Book", "Book now", "Schedule Event"])
def test_book_on_a_page_takes_a_word_of_success(button, after):
    assert not press(Record(), screen("field Name=Ann", f"button {button}"), button, after).taken.get("plan")


@pytest.mark.parametrize("text", ["Your meeting has been booked", "Your call has been scheduled", "Your event has been booked"])
@pytest.mark.parametrize("button", ["Book", "Confirm", "Save"])
def test_a_success_message_is_no_clash(button, text):
    assert press(Record(), screen("field Name=Ann", f"button {button}"), button, screen(text)).taken.get("plan")


@pytest.mark.parametrize("after", [screen("Choose a time", "button 10:00 AM", "button 11:00 AM"),
                                   screen("button 10:00 AM", "button 11:00 AM")])
@pytest.mark.parametrize("button", ["Save", "Done", "Add", "Create"])
def test_a_time_still_has_to_be_chosen(button, after):
    assert not press(Record(), screen("field Name=Ann", f"button {button}"), button, after).taken.get("plan")
