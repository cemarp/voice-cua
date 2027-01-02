"""A form that was filled in and not sent, or not accepted, is no reason to say "done"."""

import pytest
from test_agent import asked, click, desk, put
from test_agent import make as make

from voice_cua import claims

FORM = [("textfield", "Name", ""), ("textfield", "Pets", "")]
SAID = [{"done": "The visit for Ana Bell and 2 pets is arranged."}] * 4


def run(make, t, request, *steps, said=SAID):
    return asked(make(t, put(1, "Ana Bell"), put(2, "2"), *steps, *said), request)[0]


@pytest.mark.parametrize("button", ["Ask for a visit", "Check my details", "That's all", "Choose a day"])
def test_the_button_was_never_pressed(make, button):
    t = desk([*FORM, ("button", button, "")])
    task = run(make, t, "get the vet round for Ana Bell and two pets")
    assert task.outcome == "failed" and (button in task.result or button in t.did), task.result  # it may be offered


@pytest.mark.parametrize("request_", [
    "fill in the visit form for Ana Bell and two pets", "put in Ana Bell and two pets, but don't send it yet",
    "prepare the visit for Ana Bell and two pets",
    "open the visit form and put in Ana Bell and two pets"])
def test_a_form_that_is_to_stay_open(make, request_):
    assert run(make, desk([*FORM, ("button", "Ask for a visit", "")]), request_).outcome == "done"


@pytest.mark.parametrize("rows", [
    [("text", "Changes are saved as you type", ""), ("button", "Ask for a visit", "")],
    [("button", "Close", "")], [("button", "More pets", "")], [], [("button", "Search", "")]])
def test_nothing_waits_to_be_pressed(make, rows):
    assert run(make, desk([*FORM, *rows]), "get the vet round for Ana Bell and two pets").outcome == "done"


def test_two_buttons_that_may_end_it_say_nothing(make):
    t = desk([*FORM, ("button", "Vaccinations", ""), ("button", "Boarding", "")])
    assert run(make, t, "get the vet round for Ana Bell and two pets").outcome == "done"
    t = desk([*FORM, ("button", "Boarding", ""), ("button", "Ask for a visit", "", {"submits": True})])
    task = run(make, t, "get the vet round for Ana Bell and two pets")
    assert task.outcome == "failed" and "Boarding" not in t.did, task.result


@pytest.mark.parametrize("text, outcome", [
    ("Use digits only, with no spaces", "failed"), ("Pick one of the days", "failed"),
    ("Thank you, we have your request", "done"), ("Visit requested", "done")])
def test_the_page_sent_it_back(make, text, outcome):
    def press(t, e):
        if e.label == "Ask for a visit":
            t.rows.append(["text", text, "", {}])
    t = desk([*FORM, ("button", "Ask for a visit", "")], press)
    task = run(make, t, "get the vet round for Ana Bell and two pets", click(3))
    assert task.outcome == outcome and (outcome == "done" or text in task.result), task.result


@pytest.mark.parametrize("text", [
    "Visit requested. Please allow two days for a reply", "Your reference is VT-88, please keep it",
    "You only pay on the day", "Need to change something? Call us", "Please wait...",
    "We will call you. Please have your card ready"])
def test_a_friendly_remark_is_no_objection(make, text):
    def press(t, e):
        if e.label == "Ask for a visit":
            t.rows.append(["text", text, "", {}])
    t = desk([*FORM, ("button", "Ask for a visit", "")], press)
    assert run(make, t, "get the vet round for Ana Bell and two pets", click(3)).outcome == "done"


@pytest.mark.parametrize("request_, row, value, button, outcome", [
    ("change my display name to Ana Bell", ("textfield", "Display name", "Ann"), "Ana Bell", "Change password", "done"),
    ("set the volume to 50", ("textfield", "Volume", "30"), "50", "Test sound", "done"),
    ("make it 3 oat milks in my basket", ("textfield", "Quantity", "1"), "3", "Proceed to checkout", "done"),
    ("set the maximum price to 900", ("textfield", "Max price", ""), "900", "Email me new ones", "done"),
    ("set my city to Berlin", ("textfield", "City", ""), "Berlin", "Settings", "done"),
    ("translate good morning to German", ("textfield", "Text", ""), "good morning", "Listen", "done"),
    ("turn 10 kilometres into miles", ("textfield", "Kilometres", ""), "10", "Swap", "done"),
    ("subscribe ana@bell.example", ("textfield", "Email", ""), "ana@bell.example", "Request updates", "failed"),
    ("just put Ana Bell in the name box", ("textfield", "Name", ""), "Ana Bell", "Sign up", "done")])
def test_what_counts_at_once(make, request_, row, value, button, outcome):
    a = make(desk([row, ("button", button, "")]), put(1, value), *[{"done": f"It is {value} now."}] * 4)
    assert asked(a, request_, answer="no")[0].outcome == outcome


FIELDS = [("textfield", "City", ""), ("textfield", "Street", "")]


@pytest.mark.parametrize("rest", [
    [("button", "Chat with us", "")], [("button", "Export", "")], [("button", "Change password", "")],
    [("heading", "Need help?", ""), ("button", "Request a call", "")]])
def test_a_button_that_has_nothing_to_do_with_it(make, rest):
    a = make(desk([*FIELDS, *rest]), put(1, "Berlin"), put(2, "Elm 4"), *[{"done": "City and street are set."}] * 4)
    task = asked(a, "set my city to Berlin and my street to Elm 4", answer="no")[0]
    assert task.outcome in ("done", "declined"), task.result  # declined: it asked first, and the answer was no


def test_the_second_next_was_not_pressed(make):
    def go(t, e):
        if e.label == "Next":
            t.rows[:] = [["textfield", "Street", "", {"form": 1}], ["textfield", "Town", "", {"form": 1}],
                         ["button", "Next", "", {"form": 1}]]
    t = desk([*FORM, ("button", "Next", "")], go)
    task = run(make, t, "get the vet round for Ana Bell and two pets at Elm Road in Hythe", click(3),
               put(1, "Elm Road"), put(2, "Hythe"))
    assert task.outcome == "failed" and "I pressed" not in task.result, task.result


def test_a_remark_beside_an_acceptance(make):
    def press(t, e):
        if e.label == "Ask for a visit":
            t.rows += [["text", "Order number 4821", "", {}], ["text", "Please use this number if you call", "", {}]]
    t = desk([*FORM, ("button", "Ask for a visit", "")], press)
    assert run(make, t, "get the vet round for Ana Bell and two pets", click(3)).outcome == "done"


@pytest.mark.parametrize(("request_", "stays"), [
    ("open the contact form and put my name as Lee Park", True),
    ("Please go to the visitor form and put Ana Ruiz as the guest", True),
    ("open the contact form, put my name as Lee Park and send it", False),
    ("open the booking form and book a table for Lee Park", False),
    ("get Lee Park signed up for the class", False),
])
def test_opening_a_form_and_filling_it_in_asks_for_no_more(request_, stays):
    assert claims.leaves_open([request_]) is stays
