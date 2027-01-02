"""For how many people something is booked."""

import time
from dataclasses import replace

import pytest

from voice_cua import people
from voice_cua.types import Element, Observation


@pytest.mark.parametrize("text,want", [
    ("book a table for four on the terrace and ask for a high chair", 4), ("book a table for two inside with no requests", 2),
    ("I need a table for six on the terrace", 6), ("reserve a table for 6 people at 7:30", 6),
    ("book a table, four people, on Friday", 4), ("book a table for the four of us", 4), ("book a four person table", 4),
    ("book a table for a party of twelve on Friday", 12), ("book for a group of 8 tomorrow", 8), ("book a table for one", 1),
    ("book a table for two at 7 pm", 2), ("book a table for two tonight", 2), ("book a table for twenty two", 22),
    ("book a table at Luigi's for four on Friday", 4), ("book a table by the window for four", 4),
    ("book a table on the terrace for four people with a view", 4), ("book for four at seven", 4), ("reserve for two", 2),
    ("book a table for four for eight tomorrow", 4), ("book a table for four for 8 on Friday", 4),
    ("book a table for exactly four", 4), ("book a table for four, no, five", 5), ("book a table for four no five", 5),
    ("book a table for two, actually three", 3), ("book a table for four, no wait, five", 5)])
def test_what_was_asked(text, want):
    assert people.asked([text]) == want


@pytest.mark.parametrize("text", """book a room for four nights|book the court for 7 pm|book a table for four thirty
    book a table for two or three|book a table for 4 to 6 people|book for two adults and three children|book a table
    write to Tom saying we need a table for four|book a table for 5th May|book a table for 5 Sept|book a table for 12/6
    book a table for seven twenty|book a table for five past seven|book a table for 7 this evening|book a table for 7 tonight
    book a meeting room for 10 in the morning|book a cabin for two weekends|book a room for four more nights
    book a room for 3 business days|book a table for one hundred people|book table for 4 - 6|book a table for two couples
    book 3 tickets for the 8 pm show|invite 3 people to the meeting|message two people that lunch is ready
    order pizza for four|search for four star hotels|search for one bedroom apartments|send Tom the list of 3 people
    book a table for six, two people are vegetarian|change my reservation for four on Friday to six people
    change my booking for two at Luigi's to four people|add one more person to my reservation for four on Friday
    book a table for 7 tomorrow, we are four people|book a table for 8 on Friday, party of four|book for me and three guests
    book a table for four and two kids|book a meeting room and invite three people|book the room for two and a half hours
    book a table for three and me
    reserve a table for two and my mother
    book a table for eight, we are four|book a table for 8, we're 4|book a table for 8 with my wife|book for four plus one
    book a table for 7 with my wife on Friday|book a table for four people plus me|book a table for four people and Tom
    book a table for the two of us plus Tom and Anna|book a table, I'm bringing three guests|book a table for more than four people
    book a table with my wife for seven tomorrow|reserve the tennis court for seven tomorrow|book a room for ten tomorrow
    book a table for dinner for seven tomorrow|book a table for the family for seven on Sunday|book a table for lunch for one
    book a table for my mum and dad for seven tomorrow|book a table for my family on Friday, one person is in a wheelchair
    book a table on Friday and add a note that one person is vegan|book a table for four as well as my mother
    book a table for four, my mother too|book a table for the team on Friday, two people are vegetarian
    book a table for eight on Friday with my wife|book a table for seven, just me|book a table for eight for our anniversary
    book a table for seven tomorrow for Tom and Anna|book a table for my family of four without Tom|book for six not four people
    book a table for six rather than four people|book a table for four instead of two people
    I have 3 guests coming, book a table|add two lamps to the cart|wait for 10 minutes then book""".replace("\n", "|").split("|"))
def test_no_opinion_when_in_doubt(text):
    assert people.asked([text.strip()]) is None


@pytest.mark.parametrize("later,want", [
    ("no, make it five", 5), ("change it to five", 5), ("no, five", 5), ("actually six", 6), ("we'll be five", 5),
    ("sorry, five please", 5), ("change it to five people", 5), ("on the terrace", 4), ("at 8 pm", 4), ("yes", 4),
    ("no, I said five", 5), ("I said five people", 5), ("five people", 5), ("seven", None), ("8 please", None),
    ("actually just me", None), ("add another person", None), ("actually, make it a dozen", None), ("by the window", 4),
    ("my wife is coming too", None), ("Sam can't come", None), ("add my mother", None), ("yes please", 4),
    ("tomorrow evening on the terrace", 4), ("add one more person", None), ("make it one more", None), ("there are two vegetarians", None),
    ("there are two of us with allergies", None)])
def test_the_last_word_counts(later, want):
    assert people.asked(["book a table for four", later]) == want


def test_a_number_after_a_wish_may_belong_to_the_wish():
    chair = "book a table for four on the terrace and ask for a high chair"
    assert people.asked([chair, "make it two"]) is people.asked([chair + ", actually two"]) is None
    assert people.asked([chair]) == 4 and people.asked([chair, "make it two people"]) == 2


def test_a_number_after_a_time_may_be_a_time():
    for first, then in (("tomorrow evening", "make it eight"), ("at seven", "make it eight"), (", seven thirty on Friday", "no, eight"), (", half seven", "make it eight"),
                        ("at noon", "no, one")):
        assert people.asked(["book a table for four " + first, then]) is None, first
    assert people.asked(["book a table for four at seven", "make it eight people"]) == 8


def screen(*names, title="How many people?"):
    """Texts and buttons in one row; a name in brackets is a button."""
    els = [Element(0, "text", title, frame=(0, 0, 200, 20))]
    for i, n in enumerate(names, 1):
        b = n.startswith("[")
        els.append(Element(i, "button" if b else "text", n.strip("[]"), frame=(i * 60, 40, 50, 20), pressable=b))
    return Observation(1, "Chrome", "Book", (0, 0, 800, 600), els)


FOUR = ["book a table for four"]


@pytest.mark.parametrize("names", [("[Fewer]", "3", "[More]"), ("[-]", "3", "[+]"), ("[Remove guest]", "3 guests", "[Add guest]")])
def test_the_wrong_number_holds_the_next_step(names):
    obs = screen(*names, "[Next]", "[Back]", "[Book now]")
    _, fewer, _, more, on, back, book = obs.elements
    click = {"do": "click"}
    for e in (on, book, fewer):
        assert "set to 3 people, but the user asked for 4" in people.objection(FOUR, click, e, obs), e.label
    assert people.objection(FOUR, {"do": "key", "text": "return"}, None, obs)
    assert not people.objection(FOUR, click, more, obs) and not people.objection(FOUR, click, back, obs)
    assert people.helps(FOUR, more, obs) and not people.helps(FOUR, fewer, obs)


def test_the_right_number_is_left_alone():
    obs = screen("[Fewer]", "2", "[More]", "[Next]")
    _, fewer, _, more, on = obs.elements
    two = ["book a table for two"]
    assert not people.objection(two, {"do": "click"}, on, obs) and not people.wrong(two, obs)
    for e in (fewer, more):
        assert "already set to 2" in people.objection(two, {"do": "click"}, e, obs)


def page(*rows):
    """Rows of texts, [buttons] and {label=value} fields from top to bottom."""
    els = []
    for y, row in enumerate(rows):
        for x, n in enumerate(row):
            role = "button" if n[0] == "[" else "dropdown" if n[0] == "{" else "text"
            label, _, value = n.strip("[]{}").partition("=") if role == "dropdown" else (n.strip("[]"), "", "")
            els.append(Element(len(els), role, label, value, (x * 90, y * 40, 80, 20), pressable=role != "text"))
    return Observation(1, "Chrome", "Book", (0, 0, 800, 600), els)


@pytest.mark.parametrize("rows", [
    [["{Party size=2 people (options: 1 person, 2 people)}"]], [["{=Party of 2 (options: Party of 1)}"]], [["{Guests=2}"]],
    [["Guests", "[-]", "2", "[+]"]], [["Number of people"], ["[-]", "2", "[+]"]],
    [["[Decrease guest count]", "2", "[Increase guest count]"]], [["Nights", "[-]", "3", "[+]"], ["Guests", "[-]", "2", "[+]"]]])
def test_counters_for_people(rows):
    assert "set to 2 people, but the user asked for 4" in (people.wrong(FOUR, page(*rows, ["[Next]"])) or "none")


@pytest.mark.parametrize("rows", [
    [["Sleeps up to 6 guests"], ["Nights", "[-]", "2", "[+]"]], [["4 guests"], ["High chairs", "[-]", "0", "[+]"]],
    [["Rooms and guests"], ["Rooms", "[-]", "1", "[+]"]], [["Guests", "4"], ["Hour", "[-]", "7", "[+]"]],
    [["Guests"], ["Adults", "[-]", "2", "[+]"], ["Children", "[-]", "2", "[+]"]],
    [["12 people bought this today"], ["Quantity", "[-]", "1", "[+]"]], [["Guests", "{=4}"], ["High chairs"], ["[-]", "0", "[+]"]],
    [["Additional guests", "[-]", "3", "[+]"]], [["{Guest address=12 High Street}"]], [["{Guest phone=44 20 7946 0000}"]], [["{Party date=12/05/2026}"]],
    [["{Party time=7 pm (options: 6 pm)}"]], [["{Guests=1}"], ["People", "[-]", "2", "[+]"]], [["Mugs", "[-]", "1", "[+]"]]])
def test_other_counters_are_left_alone(rows):
    assert people.wrong(FOUR, page(*rows, ["[Next]"])) is None


def test_a_kids_menu_does_not_switch_the_check_off():
    obs = page(["How many people?"], ["[Fewer]", "2", "[More]"], ["[Kids menu]"], ["We love children and dogs of all ages"])
    assert people.wrong(FOUR, obs)


@pytest.mark.parametrize("label", ["Find a table", "See available times", "7:30 PM", "Agree and book", "Choose a time", "Next"])
def test_every_way_on_waits(label):
    obs = page(["Guests", "[-]", "2", "[+]"], [f"[{label}]", "[Cancel]", "[Accept cookies]"])
    on, cancel, cookies = obs.elements[-3:]
    assert people.objection(FOUR, {"do": "click"}, on, obs) and people.objection(FOUR, {"do": "double_click"}, on, obs)
    assert people.objection(FOUR, {"do": "click"}, replace(on, role="link"), obs)
    for e in (cancel, cookies):
        assert not people.objection(FOUR, {"do": "click"}, e, obs)
    focused = replace(obs, elements=[*obs.elements[:-3], replace(on, focused=True)])
    assert people.objection(FOUR, {"do": "key", "text": "space"}, None, focused)


def test_long_texts_are_quick():
    t0 = time.monotonic()
    for text in ("book a table for four " * 2000, "for " * 5000 + "4", "no actually " * 3000 + "5", "twenty " * 5000, "4 " * 9000):
        people.asked(["book a table for four", text])
    assert time.monotonic() - t0 < 1


def test_picking_from_an_open_menu_is_allowed():
    obs = page(["{Guests=2}"], ["[Book table]"])
    items = [Element(20 + n, "menuitem", str(n), pressable=True) for n in (2, 4, 6)]
    obs.elements += items
    assert not people.objection(FOUR, {"do": "click"}, items[1], obs) and people.helps(FOUR, items[1], obs)
    assert people.objection(FOUR, {"do": "click"}, items[2], obs) and people.objection(FOUR, {"do": "click"}, obs.elements[1], obs)


@pytest.mark.parametrize("text,made", [
    ("Your table is reserved. Reference K7Q2.", True), ("Your booking is confirmed", True), ("Table booked", True),
    ("Booked! Table for 4 on Friday", True), ("Booking successful", True), ("We have reserved your table", True),
    ("Reservation received", True), ("Every booking is confirmed by email", False), ("Booking reference (optional)", False),
    ("Tables cannot be booked online", False), ("Your booking is not confirmed until you pay", False),
    ("That table is already reserved", False), ("Fully booked: no table left, reserved seats only", False), ("Terrace", False)])
def test_when_a_booking_was_made(text, made):
    assert people.made(page(["Hello"]), page(["Hello"], [text])) is made
    assert not people.made(page([text]), page([text], ["More"]))


def test_a_form_that_only_mentions_bookings_is_not_a_booking():
    form = page(["Guests", "[-]", "2", "[+]"], ["Your table is reserved for 5 minutes"], ["[Book table]"])
    assert not people.made(page(["[Book a table]"]), form)


def test_a_number_after_a_time_was_shown_may_be_a_time():
    slots, plain = page(["[Reserve 7:00 PM]"]), page(["[Next]"])
    assert people.unsure(["book a table for four", "make it eight"], slots, [])
    assert people.unsure(["book a table for four", "eight"], plain, ["asked the user: What time?"])
    assert not people.unsure(["book a table for four", "make it eight"], plain, [])
    assert not people.unsure(["book a table for four", "make it eight people"], slots, [])


def test_a_counter_that_does_not_work_yet_holds_nothing_back():
    obs = page(["Guests", "[-]", "2", "[+]"], ["[Friday]"])
    off = replace(obs, elements=[replace(e, enabled=e.label not in "-+") for e in obs.elements])
    assert people.wrong(FOUR, obs) and not people.wrong(FOUR, off)
    top = replace(obs, elements=[replace(e, enabled=e.label != "+") for e in obs.elements])
    assert people.wrong(FOUR, top)  # the maximum: this must not book for two
    friday, book = obs.elements[-1], Element(30, "button", "Book table", pressable=True)
    assert not people.objection(FOUR, {"do": "click"}, friday, top) and people.objection(FOUR, {"do": "click"}, book, top)


def test_the_number_on_screen_can_be_the_users_own_affair():
    two, none = page(["Guests", "[-]", "2", "[+]"]), page(["Guests", "[-]", "0", "[+]"])
    assert people.settled(none, []) and not people.settled(two, ['asked the user: Shall I press "Next"?'])
    assert people.settled(two, ["asked the user: The largest table is for three. Shall I book it?"])


def test_a_list_with_an_apply_button_can_be_closed():
    obs = page(["{Guests=2}"], ["[Apply]"], ["[Book table]"])
    assert not people.objection(FOUR, {"do": "click"}, obs.elements[1], obs)
    assert people.objection(FOUR, {"do": "click"}, obs.elements[2], obs)


def test_the_way_to_a_larger_table_is_open():
    obs = page(["Guests", "[-]", "2", "[+]"], ["[Larger party]"])
    assert not people.objection(FOUR, {"do": "click"}, obs.elements[-1], obs)


def test_a_field_with_buttons_beside_it():
    obs = page(["[-]", "{Guests=2}", "[+]"], ["[Book table]"])
    minus, field, plus, book = obs.elements
    obs.elements[1] = replace(field, role="textfield", editable=True)
    assert not people.objection(FOUR, {"do": "click"}, plus, obs) and people.helps(FOUR, plus, obs)
    assert people.objection(FOUR, {"do": "click"}, minus, obs) and people.objection(FOUR, {"do": "click"}, book, obs)


def test_an_open_ended_option_and_a_day_can_be_picked():
    obs = page(["{Party size=2 people}"], ["[15]"], ["[Reserve]"])
    option = Element(9, "menuitem", "8+ people", pressable=True)
    obs.elements.append(option)
    assert not people.objection(["book a table for eight"], {"do": "click"}, option, obs)
    assert people.objection(["book a table for six"], {"do": "click"}, option, obs)
    top = page(["Guests", "[-]", "2", "[+]"], ["[15]"])
    top.elements[3] = replace(top.elements[3], enabled=False)
    assert not people.objection(FOUR, {"do": "click"}, top.elements[4], top)
