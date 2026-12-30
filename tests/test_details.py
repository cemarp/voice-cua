"""What a form says against what the user asked for."""

import pytest

from voice_cua import details
from voice_cua.details import Row
from voice_cua.types import Element, Observation


def screen(*els):
    out = []
    for i, (role, label, value, kw) in enumerate(els):
        edit = role in ("textfield", "dropdown")
        out.append(Element(i, role, label, value, (0, 30 * i, 80, 20), editable=edit,
                           pressable=not edit and role not in ("text", "heading"), **kw))
    return Observation(1, "App", "W", (0, 0, 800, 600), out)


PETS = screen(
    ("button", "Biscuit", "", {"chosen": True}), ("button", "Olive", "", {"chosen": False}),
    ("textfield", "Medicine", "fish oil", {"form": 1}), ("dropdown", "How often", "Select (options: Select, Once a day, "
                                                         "Twice a day)", {"form": 1}),
    ("checkbox", "Give with food", "not checked", {"form": 1}), ("button", "Add to record", "", {"form": 1}),
    ("textfield", "Search", "", {"form": 1}), ("textfield", "Vet", "", {"form": 2}), ("button", "Call", "", {"form": 2}))


def test_the_form_of_a_button_and_what_the_page_shows():
    rows = details.form(PETS, PETS.elements[5])
    assert [(r.label, r.value) for r in rows] == [
        ("Selected", "Biscuit"), ("Medicine", "fish oil"), ("How often", "Select"), ("Give with food", "no")]
    assert rows[2].choices == ["Once a day", "Twice a day"]
    ask, rules = details.blank_form(rows, "fish oil for Olive")
    assert "Biscuit / Olive" in ask and "Medicine\n" in ask  # the model never sees what is in the form
    assert rules["properties"]["3"] == {"enum": ["not said", "Once a day", "Twice a day"]}


def test_wrong_record_choice_and_switch():
    rows = details.form(PETS, PETS.elements[5])
    said = {"1": "Olive", "2": "fish oil", "3": "Once a day", "4": "yes"}
    found = details.amiss(rows, said, "Olive has started on fish oil, once a day with food")
    assert [(r.label, w) for r, w in found] == [("Selected", "Olive"), ("How often", "Once a day"), ("Give with food", "yes")]
    assert details.step(*found[0])[0].label == "Olive"
    # the same answers are guesses when the request has no words for them
    assert not details.amiss(rows, said, "start her on fish oil")


@pytest.mark.parametrize("text, n", [
    ("a dozen lavender", 12), ("forty eight cheese scones", 48), ("a hundred and forty pounds", 140),
    ("eighteen pounds forty", 18.4), ("two and a half thousand", 2500), ("number four one seven", 417),
    ("one thousand two hundred", 1200), ("half an hour", .5), ("two point five", 2.5), ("1,200 euros", 1200),
    ("half a dozen eggs", 6), ("a thousand", 1000), ("2.5 kilos", 2.5), ("twenty one", 21)])
def test_numbers_as_spoken(text, n):
    assert n in details.numbers(text)


@pytest.mark.parametrize("label, now, said, words, want", [
    ("Quantity", "20", "35", "make it thirty five", "35"),
    ("Quantity", "35", "35", "make it thirty five", None),
    ("Quantity", "20", "36", "make it thirty five", None),  # not in the request
    ("Estimated hours", "30", "0.5", "it should take thirty minutes", "0.5"),
    ("Estimated hours", "30", "0.5", "it should take half an hour", "0.5"),
    ("Price (£)", "£82", "95", "ninety five pounds a night", "95"),
    ("Phone", "07700 900412", "07700 900413", "my phone is 07700 900412", None),
    ("Remarks", "calm", "queen seen", "I saw the queen and they were calm", None),
    ("Quantity", "", "35", "make it thirty five", None),  # the page says so if it is needed
    ("Signed out by", "Wilf", "not said", "Wilf Tanner from the Explorers is taking three", "Wilf Tanner"),
    ("Contact name", "Per", "Per", "my contact is Per Lindqvist on 07700", "Per Lindqvist"),
    ("First name", "Wilf", "Wilf", "Wilf Tanner is taking three", None),
    ("Name", "Nadia", "Nadia", "put Nadia on the till", None),
    ("Name", "Nadia", "Nadia", "book Nadia Friday", None),
    ("Name", "Nadia", "Nadia", "Nadia Bell called. Put Nadia on the till", None),
    ("Team", "Wilf", "Wilf", "Wilf Tanner is taking three", None)])
def test_text_fields(label, now, said, words, want):
    found = details.amiss([Row(label, now)], {"1": said}, words)
    assert [w for _, w in found] == ([want] if want else [])


@pytest.mark.parametrize("options, want, words, ok", [
    (["We deliver", "Customer collects"], "We deliver", "we're going to deliver them", True),
    (["3 days", "5 days", "7 days"], "5 days", "hold it for five days", True),
    (["3 days", "5 days", "7 days"], "7 days", "hold it for five days", False),
    (["A", "B", "C"], "C", "move it to shelf C", True),
    (["A", "B", "C"], "A", "move it to a shelf", False),
    (["9 cm", "2 litre"], "2 litre", "in the two litre pots", True),
    (["Waiting", "On the stand"], "On the stand", "move it to the stand", True),
    (["Waiting", "On the stand"], "Waiting", "it can stay where it is", False),
    (["Deck oven", "Rack oven"], "Rack oven", "put them in the oven", False)])
def test_a_choice_needs_words_of_its_own(options, want, words, ok):
    found = details.amiss([Row("Which", "", options, kind="list")], {"1": want}, words)
    assert bool(found) == ok


def test_yes_or_no_is_about_the_question():
    row = Row("Queen seen?", "", ["Yes", "No"], kind="buttons")
    assert details.amiss([row], {"1": "No"}, "no queen seen, four frames")
    assert not details.amiss([row], {"1": "No"}, "four frames of brood")


def test_times_are_left_to_the_other_check():
    obs = screen(("dropdown", "Starts", "10:00 (options: 09:00, 10:00)", {}), ("textfield", "Ready by (like 14:30)", "", {}),
                 ("textfield", "Date", "", {}), ("textfield", "Estimated hours", "2", {}))
    assert [r.label for r in details.form(obs)] == ["Estimated hours"]


FORM = [("textfield", "Customer", "Marjorie", {"form": 1}), ("textfield", "Number", "12", {"form": 1})]


@pytest.mark.parametrize("more, ends", [
    ([("button", "Place order", "", {"form": 1})], "Place order"),
    ([("button", "Hand over", "", {"form": 1}), ("button", "Cancel", "", {"form": 1})], "Hand over"),
    ([("button", "Hand over", "", {"form": 1}), ("button", "Print", "", {"form": 1})], None),
    ([("button", "Send", "", {"form": 1, "submits": True}), ("button", "Print", "", {"form": 1})], "Send"),
    ([("button", "Send", "", {"form": 1, "enabled": False})], None),
    ([("button", "Send", "", {"form": 2})], None)])
def test_the_button_that_ends_a_form(more, ends):
    e = details.ends(screen(*FORM, *more), {"Customer": "Marjorie", "Number": "12"})
    assert (e and e.label) == ends


def test_a_field_beside_a_button_is_no_form():
    obs = screen(("textfield", "On episode", "7", {"form": 1}), ("button", "Note", "", {"form": 1}))
    assert details.ends(obs, {"On episode": "7"}) is None
    assert details.ends(obs, {"On episode": "6"}) is None


@pytest.mark.parametrize("value, bad", [("[Insert date from calendar]", True), ("<name>", True), ("214", False),
                                        ("by the window", False)])
def test_placeholders(value, bad):
    assert details.made_up(value) == bad


@pytest.mark.parametrize("label, now, words", [
    ("Guests", "5", "book a table for two adults and three children"), ("Guests", "3", "a table for me and two friends"),
    ("Rental days", "14", "rent a ladder for two weeks")])
def test_a_number_that_can_be_worked_out_is_in_doubt(label, now, words):
    assert details.in_doubt(Row(label, now), "2", words)


def test_a_name_with_two_fields_is_left_alone():
    assert not details.amiss([Row("Name", "Wilf"), Row("Surname", "Tanner")], {"1": "Wilf", "2": "Tanner"},
                             "add a contact for Wilf Tanner")


def test_a_question_that_shares_one_word_with_the_request():
    row = Row("Has its original box", "no", kind="switch")
    assert not details.amiss([row], {"1": "yes"}, "add two signal boxes")
    assert details.amiss([row], {"1": "yes"}, "it still has the original box")


def test_doubt_only_when_the_request_has_words_for_both():
    rooms = Row("Selected", "Harbour room", ["Harbour room", "Loft room"], kind="buttons")
    assert not details.in_doubt(rooms, "Loft room", "the Loft can sleep four")
    assert details.in_doubt(rooms, "Loft room", "the Loft can sleep four, the Harbour cannot")


@pytest.mark.parametrize("step, target, words, ok", [
    ({"do": "click"}, "Edit Rye loaf", "make it thirty five rye loaves", True),
    ({"do": "click"}, "Edit Sourdough loaf", "make it thirty five rye loaves", False),
    ({"do": "click"}, "Edit Rye loaf", "make it thirty five", False),
    ({"do": "fill", "text": "Blackthorn"}, "Hive name", "the Hedge hive should be called Blackthorn", True),
    ({"do": "fill", "text": "Hazel"}, "Hive name", "the Hedge hive should be called Blackthorn", False),
    ({"do": "fill", "text": "Blackthorn"}, "Frames", "the Hedge hive should be called Blackthorn", False)])
def test_steps_that_are_part_of_a_change(step, target, words, ok):
    obs = screen(("button", "Edit Rye loaf", "", {}), ("button", "Edit Sourdough loaf", "", {}),
                 ("textfield", "Hive name", "Hedge", {}), ("textfield", "Frames", "", {}))
    assert details.leads_on(step, next(e for e in obs.elements if e.label == target), obs, words) == ok


@pytest.mark.parametrize("label, value, count, want", [
    ("Product", "twenty four almond croissants", "24", "almond croissants"),
    ("Product", "24 almond croissants", "24", "almond croissants"),
    ("Item", "a dozen eggs", "12", "eggs"),
    ("Product", "7 Up", "24", None),
    ("Product", "almond croissants", "24", None),
    ("Remarks", "24 almond croissants", "24", None),
    ("Product", "24 almond croissants", "", None)])
def test_how_many_does_not_belong_in_the_name(label, value, count, want):
    found = details.amiss([Row(label, value), Row("Quantity", count)], {"1": want or value},
                          "add twenty four almond croissants")
    assert [w for _, w in found] == ([want] if want else [])


@pytest.mark.parametrize("label, now, said, words", [
    ("Rye loaves", "25", "5", "add five more rye loaves to the order"),
    ("Quantity", "24", "2", "add two dozen eggs"),
    ("Amount each", "30", "90", "ninety pounds split three ways"),
    ("Price", "110", "10", "raise the price by ten pounds"),
    ("Item", "A4 paper", "A4 paper", "add four reams of A4 paper"),
    ("Name", "Nadia", "Nadia", "ask Nadia ASAP")])
def test_what_was_worked_out_or_agrees_is_left_alone(label, now, said, words):
    assert not details.amiss([Row(label, now), Row("Quantity", "4")], {"1": said}, words)


@pytest.mark.parametrize("now, said, words, want", [
    ("125,000", "1250000", "Hill House at 1,250,000 pounds", "1250000"),
    ("12499", "12499.99", "at 12499.99 pounds", "12499.99")])
def test_numbers_are_written_in_full(now, said, words, want):
    assert details.amiss([Row("Price", now)], {"1": said}, words)[0][1] == want


def test_toggles_that_are_on_together_are_no_choice():
    more = [("button", n, "", {"chosen": on, "form": 1}) for n, on in (("Ham", False), ("Cheese", True), ("Veggie", True))]
    assert not details.form(screen(*more, ("button", "Add pizza", "", {"form": 1})))


@pytest.mark.parametrize("label", ["Delete account", "Log out", "Copy", "Search", "Next page",
                                   "Continue shopping", "Change password", "Restore defaults"])
def test_an_unrelated_button_does_not_end_a_form(label):
    obs = screen(*FORM, ("button", label, "", {"form": 1}))
    assert details.ends(obs, {"Customer": "Marjorie", "Number": "12"}) is None


def test_a_view_of_the_page_is_no_detail():
    tabs = [("tab", n, "", {"chosen": n == "Day", "group": "View"}) for n in ("Day", "Week")]
    assert not details.form(screen(*tabs, ("button", "Add task", "", {"form": 1})))


@pytest.mark.parametrize("label", ["Next", "Continue", "Continue to payment"])
def test_the_way_to_the_next_page_of_a_form_is_offered(label):
    obs = screen(*FORM, ("button", label, "", {"form": 1}))
    assert details.ends(obs, {"Customer": "Marjorie", "Number": "12"}).label == label


@pytest.mark.parametrize("first, last, want", [("Beatrix", "Beatrix Holloway", "Holloway"), ("Beatrix", "Holloway", None),
                                               ("", "Beatrix Holloway", None), ("Beatrix", "Beatrix", None)])
def test_the_first_name_does_not_go_into_the_surname(first, last, want):
    found = details.amiss([Row("First name", first), Row("Surname", last)], {}, "add Beatrix Holloway")
    assert [w for _, w in found] == ([want] if want else [])


@pytest.mark.parametrize("words", ["turn off the hallway light", "I don't want the hallway light", "no hallway light"])
def test_a_switch_is_not_turned_on_by_a_request_to_turn_it_off(words):
    assert not details.amiss([Row("Hallway light", "no", kind="switch")], {"1": "yes"}, words)


def test_one_list_beside_a_button_is_no_form():
    obs = screen(("dropdown", "Bedroom", "19 degrees (options: 18 degrees, 19 degrees)", {"form": 1}),
                 ("checkbox", "Night mode", "checked", {"form": 1}), ("button", "Boost for an hour", "", {"form": 1}))
    assert details.ends(obs, {"Bedroom": "19 degrees (options: 18 degrees, 19 degrees)"}) is None
