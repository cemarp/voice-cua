"""Whether the seating that was asked for is chosen before moving on."""

import pytest

from voice_cua import seats
from voice_cua.types import Element, Observation


@pytest.mark.parametrize("texts,want", [
    ("book a table for one inside", "inside"), ("I need a table for six on the terrace", "terrace"),
    ("table for two indoors please", "inside"), ("we'd like a table outside", "outside"),
    ("book a table inside by the window", "inside window"), ("book a table on the terrace, not inside", "terrace"),
    ("book a table inside, actually on the terrace", "terrace"), ("book a table inside|no, the terrace", "terrace"),
    ("book a table on the terrace|for four people", "terrace"), ("book a table on the terrace|inside is fine", "inside"),
    ("book a table inside or on the terrace", ""), ("book a table on the terrace, or inside if it is full", ""),
    ("book a table on the terrace|it doesn't matter where", ""), ("book a table at the Garden Grill", ""),
    ("book a table for four", ""), ("tell me if there is a terrace", ""), ("book a table anywhere but the bar", ""),
    ("book a table and leave a note saying we love the terrace", ""), ("book a table for two or three|inside", "inside"),
    ("book a table on the terrace if possible", "terrace"), ("get us a window table", "window"),
    ("book a table for two, don't put us outside", ""), ("book a table, but not too close to the bar", ""),
    ("book a table, we hate sitting outside", ""), ("book a table for two, not inside, on the terrace", "terrace"),
    ("book a table inside|don't book the terrace", ""), ("book a table on the terrace|forget the terrace", ""),
    ("book a table at the Rooftop Bar", ""), ("book a table at Bar Italia for two", ""), ("book a table at Harry's Bar", ""),
    ("book a table at Olive Garden for four", ""), ("book a table at the wine bar on Main Street", ""),
    ("book two seats at the bar", "bar"), ("book a table inside|is there a terrace", ""),
    ("book a table on the terrace|you picked inside", ""), ("book a table on the terrace, wait, inside", "inside"),
    ("book a table outside, no, inside", "inside"), ("book a table on the terrace, no inside", ""),
    ("change my booking from the terrace to inside", ""), ("book a table inside|the terrace, not inside", "terrace"),
    ("book a table|no terrace please", ""), ("book a table inside|I said no terrace", ""),
    ("book a table on the terrace|no, the terrace", "terrace"), ("book a table inside|no the terrace", "terrace"),
    ("book a table for two, outside is too cold", ""), ("it's raining outside, book a table for two", ""),
    ("book a table inside, outside is too cold", "inside"), ("book a table for two, inside would be better", "inside"),
    ("book a table, nowhere near the window", ""), ("book a table on the terrace, actually at the bar", "bar"),
    ("book a table on the terrace, sorry, a booth", ""), ("book a table on the terrace, actually for four", "terrace"),
    ("book a table outside of town", ""), ("book a table on the terrace|okay, any table is fine", ""),
    ("book a table inside|I said on the terrace please", "terrace")])
def test_what_was_asked(texts, want):
    assert seats.asked(texts.split("|")) == set(want.split())


def page(*items):
    """'radio Inside=not checked', 'button Next', 'dropdown Seating=Any (options: Any, Inside)' or plain text."""
    out = []
    for i, item in enumerate(items):
        role, _, label = item.partition(" ")
        if role not in ("radio", "button", "dropdown", "link"):
            role, label = "text", item
        label, _, value = label.partition("=")
        out.append(Element(i, role, label.rstrip("!"), value, (0, i * 30, 80, 20), enabled=not label.endswith("!"),
                           pressable=role in ("radio", "button", "link"), editable=role == "dropdown"))
    return Observation(1, "App", "W", (0, 0, 800, 600), out)


NO, YES = "=not checked", "=checked"
ON_TERRACE = ["book a table on the terrace"]


@pytest.mark.parametrize("items,held", [
    (["radio Inside" + NO, "radio Terrace" + NO, "button Next"], True),
    (["radio Inside" + YES, "radio Terrace" + NO, "button Next"], True),
    (["radio Inside" + NO, "radio Terrace" + YES, "button Next"], False),
    (["radio Inside" + NO, "radio Heated terrace (+2)" + NO, "button Reserve"], True),
    (["radio Inside=selected", "radio Terrace", "button Next"], True),  # as Mac apps say it
    (["radio Inside", "radio Terrace=selected", "button Next"], False),
    (["radio Lunch" + NO, "radio Terrace" + NO, "button Next"], False),  # nothing to choose between
    (["radio Inside" + NO, "radio Bar" + NO, "button Next"], False),  # not offered
    (["dropdown Seating=Any (options: Any, Inside, Terrace)", "button Next"], True),
    (["dropdown Seating=Terrace (options: Any, Inside, Terrace)", "button Next"], False),
    (["button Inside", "button Terrace", "button Next"], True),
    (["link Inside", "link Terrace", "button Next"], False),  # pages of the site
    (["radio Inside" + NO, "radio Terrace" + NO, "button Back"], False),
    (["radio Inside" + NO, "radio Terrace" + NO, "button Next month"], False),
    (["radio Inside" + NO, "radio Terrace" + NO, "button Make reservation"], True),
    (["radio Inside" + NO, "radio Terrace" + NO, "button 7:00 PM"], True),
    (["radio Inside" + NO, "radio Terrace!" + NO, "button 7:00 PM"], False),  # may open up the terrace
    (["button 7:00 PM Inside", "button 7:00 PM Terrace"], False),
    (["button Reserve terrace", "button Reserve inside"], True),
    (["radio Inside" + NO, "radio Terrace!" + NO, "button Next"], True)])
def test_moving_on_waits_for_the_choice(items, held):
    obs = page(*items)
    assert bool(seats.objection(ON_TERRACE, {"do": "click"}, obs.elements[-1], obs, set())) is held


def test_details():
    obs = page("button Inside", "button Terrace", "button Next")
    assert not seats.objection(ON_TERRACE, {"do": "click"}, obs.elements[2], obs, {"Terrace"})
    assert seats.helps(ON_TERRACE, obs.elements[1], obs, set()) and not seats.helps(ON_TERRACE, obs.elements[0], obs, set())
    obs = page("radio Inside" + NO, "radio Terrace" + NO, "button Next")
    assert seats.objection(["book a table outside"], {"do": "click"}, obs.elements[2], obs, set())
    assert seats.objection(ON_TERRACE, {"do": "key", "text": "return"}, None, obs, set())
    full = page("radio Inside" + NO, "radio Terrace!" + NO, "button Next")
    assert not seats.objection(["book a table on the terrace if possible"], {"do": "click"}, full.elements[2], full, set())
    assert seats.settled(["asked the user: The terrace is full. Is inside fine?"])


def test_the_hint_names_no_slot_when_several_fit():
    obs = page("button 7:00 PM Inside", "button 7:00 PM Terrace", "button 8:00 PM Inside", "button 8:00 PM Terrace")
    said = seats.objection(ON_TERRACE, {"do": "click"}, obs.elements[2], obs, set())
    assert said and "7:00" not in said and not seats.helps(ON_TERRACE, obs.elements[1], obs, set())


@pytest.mark.parametrize("question,want", [
    ("What time would you like the table?", False), ("How many people is the table for?", False),
    ("That is fully booked. Shall I take another table?", True), ("Would you like to sit inside?", True)])
def test_which_questions_settle_the_seating(question, want):
    assert seats.settled([f"asked the user: {question}"]) is want
