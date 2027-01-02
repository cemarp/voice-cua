# ruff: noqa: F811
"""The right record, the right number of things, and nothing that nobody said."""

import threading

import pytest
from test_agent import asked, click, desk, make, noting, put  # noqa: F401

from voice_cua import details, people, records
from voice_cua.types import ActionError, Element, Observation

OK = {"done": "It was done."}


def page(*rows):
    """(role, label, value, more): one below the other, unless `at` says where."""
    els = []
    for i, (role, label, *rest) in enumerate(rows):
        more = dict(rest[1]) if len(rest) > 1 else {}
        y = more.pop("at", i) * 30
        els.append(Element(i, role, label, rest[0] if rest else "", (i * 40, y, 30, 20),
                           pressable=role in ("button", "link", "radio", "checkbox"),
                           editable=role in ("textfield", "dropdown"), **more))
    return Observation(1, "Chrome", "Page", (0, 0, 800, 600), els)


def press(obs, n):
    return {"do": "click"}, obs.elements[n], obs


VAN = page(("button", "Change Cobb Green"), ("button", "Change Thornby Mill"), ("button", "Change Thornby Church"),
           ("button", "Remove Thornby Mill"))
MILL = "From now on the van gets to Thornby Mill at ten past eleven"


def test_the_record_that_was_named_is_opened():
    assert "Change Thornby Mill" in records.other_record(*press(VAN, 0), MILL)
    assert records.other_record(*press(VAN, 1), MILL) is None


@pytest.mark.parametrize("request_", [
    "the stop before Thornby Mill should be at nine", "the stop under Thornby Mill is at nine now",
    "swap Cobb Green and Thornby Mill", "change the van's times", "Thornby is at nine now",
    "move every stop but Thornby Mill back by five minutes"])
def test_another_record_may_be_meant(request_):
    assert records.other_record(*press(VAN, 0), request_) is None


@pytest.mark.parametrize("request_", ["Gwen Pryor's husband has a new number", "Gwen Pryor and her brother are altos",
                                      "Gwen Pryor's number is the same as Tom's", "Gwen Pryor takes my shift",
                                      "Maggie shares a room with Gwen Pryor", "it is led by Gwen Pryor now"])
def test_a_relative_has_a_record_too(request_):
    obs = page(("button", "Edit Tom Pryor"), ("button", "Edit Gwen Pryor"))
    assert records.other_record(*press(obs, 0), request_) is None


def test_the_details_of_one_record_are_no_list():
    obs = page(("button", "Edit Contact details"), ("button", "Edit Gwen Pryor"))
    assert records.other_record(*press(obs, 0), "Gwen Pryor has a new phone") is None
    obs = page(("button", "Change date"), ("button", "Change seats"))
    assert records.other_record(*press(obs, 0), "move my booking to Saturday and keep my seats") is None


CHOIR = page(("button", "New member"), ("button", "Gwen Pryor is here", "", {"chosen": False}),
             ("button", "Edit Gwen Pryor"), ("button", "Edit Owen Pryor"))


MOVES = "Gwen Pryor is moving from soprano to alto"


def test_somebody_who_is_there_already_is_not_added():
    assert "Edit Gwen Pryor" in records.adds_instead(*press(CHOIR, 0), MOVES)
    assert "Edit Gwen Pryor" in records.adds_instead(*press(CHOIR, 1), MOVES)
    plain = page(("button", "Gwen Pryor is here"), ("button", "Edit Gwen Pryor"))
    assert "Edit Gwen Pryor" in records.adds_instead(*press(plain, 0), MOVES)
    assert records.adds_instead(*press(CHOIR, 2), MOVES) is None


@pytest.mark.parametrize("request_", ["add Gwen Pryor as a new member", "Lena Voss is joining us", "Gwen Pryor is here",
                                      "sign Gwen Pryor up again", "Gwen Pryor no longer sings with us",
                                      "Lena Voss sings alto instead of Gwen Pryor now",
                                      "add Lena Voss, Gwen Pryor is no longer singing", "Gwen Pryor turned up tonight"])
def test_somebody_new_or_present(request_):
    assert not any(records.adds_instead(*press(CHOIR, n), request_) for n in (0, 1))


@pytest.mark.parametrize("button", ["New payment", "New lesson", "Add Gwen Pryor"])
def test_something_else_for_somebody_in_the_list(button):
    obs = page(("button", button), ("button", "Edit Gwen Pryor"))
    assert records.adds_instead(*press(obs, 0), MOVES) is None


@pytest.mark.parametrize("label, request_, wrong", [
    ("Warn below, Blue glaze", "there are only seven tubs of blue glaze left", True),
    ("Minimum stock, Blue glaze", "I always want seven tubs of blue glaze", False),
    ("Warn below, Blue glaze", "warn me below seven tubs of blue glaze", False),
    ("Price, Blue glaze", "the blue glaze goes up to seven pounds", False)])
def test_a_limit_is_not_how_many_there_are(label, request_, wrong):
    obs = page(("textfield", label, "4"), ("button", "Adjust Blue glaze"))
    assert bool(records.only_a_limit({"do": "fill", "text": "7"}, obs.elements[0], obs, request_)) == wrong


def test_an_article_is_no_new_name():
    e, step = Element(1, "textfield", "Name of the ride", "Reservoir Ride", editable=True), {"do": "fill"}
    said = "The Reservoir Ride is too long. Make it shorter"
    for wanted in ("the band is The Kites, not Kites", "it's The Kites and not just Kites", "sign up our team The Kites",
                   "put a The in front of the band name Kites"):
        assert not records.only_an_article({**step, "text": "The Kites"}, Element(1, "textfield", "Band", "Kites"), wanted)
    assert records.only_an_article({**step, "text": "The Reservoir Ride"}, e, said)
    assert not records.only_an_article({**step, "text": "The Reservoir Ride"}, e, "rename it to The Reservoir Ride")
    assert not records.only_an_article({**step, "text": "The Lake Ride"}, e, said)
    show = details.Row("Name of the show", "Fair Lady")
    assert details.amiss([show], {"1": "My Fair Lady"}, "My Fair Lady is on Saturday. Add it") == [(show, "My Fair Lady")]
    row = details.Row("Name of the ride", "Reservoir Ride")
    assert details.amiss([row], {"1": "The Reservoir Ride"}, said) == []


@pytest.mark.parametrize("label, text, wrong", [("Name on the order", "4", True), ("Name", "Agent 47", False),
                                                ("Album name", "1989", False), ("Room name or number", "4", False)])
def test_a_number_is_no_name(label, text, wrong):
    e, step = Element(9, "textfield", label, editable=True), {"do": "fill", "text": text}
    assert bool(records.no_name(step, e, prints())) == wrong
    assert records.no_name(step, e, page(("textfield", label))) is None


@pytest.mark.parametrize("label, value, request_, want", [
    ("Estimated hours", "30", "it takes about half an hour", "0.5"), ("Estimated hours", "90", "an hour and a half", "1.5"),
    ("Estimated hours", "60", "it takes an hour", "1"), ("Estimated hours", "60", "it takes half an hour", None),
    ("Estimated hours", "45", "three quarters of an hour", "0.75"),
    ("Estimated hours", "30", "it takes thirty hours", None), ("Minutes", "30", "half an hour", None),
    ("Opening hours", "30", "it is thirty minutes", None)])
def test_hours_are_not_minutes(label, value, request_, want):
    found = details.amiss([details.Row(label, value)], {"1": "not said"}, request_)
    assert found == ([(details.Row(label, value), want)] if want else [])


@pytest.mark.parametrize("value, request_", [("120", "twelve volunteers worked ten hours over two days"),
                                             ("180", "sixty people worked three hours")])
def test_a_total_is_worked_out(value, request_):
    assert details.in_minutes(details.Row("Total hours", value), request_) is None


def test_a_total_of_hours():
    row = details.Row("Total hours", "120")
    assert details.amiss([row], {"1": "120"}, "six of us worked two ten hour days") == []


@pytest.mark.parametrize("label, value, request_, texts, gone", [
    ("Running number (if it has one)", "1", "add two signal boxes in O gauge", [], True),
    ("Running number (if it has one)", "1", "add it with running number one", [], False),
    ("Running number (if it has one)", "4471", "add the engine", [], False),
    ("Locker number (optional)", "7", "sign her up", ["Locker 7"], False),
    ("Shirt number (optional)", "7", "the shirt number she had last season", [], False),
    ("Number of nights (optional)", "3", "from Friday to Monday", [], False), ("Nights", "2", "Friday to Sunday", [], False),
    ("Shirt number", "7", "sign her up", [], False), ("Children (optional)", "0", "two adults", [], False)])
def test_a_number_that_was_made_up(label, value, request_, texts, gone):
    row = details.Row(label, value)
    assert details.unsaid([row], {"1": "not said"}, request_, texts) == ([row] if gone else [])
    assert details.unsaid([row], {"1": value}, request_, texts) == []


def test_days_in_the_plural():
    evening = details.Row("Evening", "", ["Tuesday", "Wednesday"], kind="buttons")
    assert details.amiss([evening], {"1": "Tuesday"}, "Spanish on Tuesdays") == [(evening, "Tuesday")]
    for one, more in (("tray", "trays"), ("class", "classes"), ("key", "keys"), ("box", "boxes"), ("story", "stories"),
                      ("staying", "stays"), ("played", "plays")):
        assert details._stem(one) == details._stem(more)


def test_a_table_for_the_dinner():
    assert people.asked(["book a table for six on the terrace for the dinner in my calendar"]) == 6
    assert people.asked(["book a table for six for my wife"]) is None


def prints(n=1):
    return page(("textfield", "Photo", "Harbour boats", {"form": 1}), ("button", "Fewer copies", "", {"form": 1, "at": 1}),
                ("text", str(n), "", {"at": 1}), ("button", "More copies", "", {"form": 1, "at": 1}),
                ("button", "Add to order", "", {"form": 1, "submits": True}))


@pytest.mark.parametrize("request_, want", [
    ("four copies of the harbour boats photo", 4), ("four copies of it, eight by ten", 4),
    ("increase the copies by four copies", None), ("two more copies of it", None), ("it in 8 by 10", None),
    ("four copies for me and two copies for Ann", None), ("it costs 4 pounds", None), ("at least four copies", None),
    ("not four copies but two", None), ("change it from two copies to four", None), ("four copies, no, three", None),
    ("four copies instead of two", None), ("a pack of four copies", None), ("four copies, one in blue", None),
    ("we have four copies, print the poster", None), ("four copies arrived, order a new one", None),
    ("are there four copies?", None), ("I like it. Can you order four copies?", 4), ("we need it, do four copies fit?", None), ("four glossy copies", None)])
def test_how_many_are_ordered(request_, want):
    found = records.miscounted(prints(), request_, 1, ["Harbour boats"])
    assert [n for _, n in found] == ([want] if want else [])
    assert records.miscounted(prints(3), request_, 1, ["Harbour boats"]) == []  # four more, or four in all


@pytest.mark.parametrize("thing, request_, want", [
    ("Signal box", "somebody has given the club two signal boxes", 2), ("pizza", "order two 12 inch pizzas", None),
    ("running shoes", "order the size 9 running shoes", None), ("charging cable", "a type 2 charging cable", None),
    ("Ann Reed", "a desk lamp, deliver it at four to Ann Reed", None), ("Milk", "make it three oat milks", None),
    ("bulb", "order three 40 watt bulbs", None), ("Day pass", "book one three day pass for Ann", None),
    ("Mug", "order twelve mugs", 12), ("Tea", "order two tea towels", None),
    ("Apple", "order two apple juices for Ann", None), ("Sugar rose", "a birthday cake with twelve sugar roses", None),
    ("Mug", "two mugs arrived broken, order a replacement, one is enough", None),
    ("Mug", "order two mugs, a blue one and a red one", None), ("Night", "book it for three nights", 3)])
def test_a_quantity_without_a_name(thing, request_, want):
    obs = page(("textfield", "Product", thing, {"form": 1}), ("text", "Quantity:"),
               ("button", "One less", "", {"form": 1, "at": 2}), ("text", "1", "", {"at": 2}),
               ("button", "One more", "", {"form": 1, "at": 2}))
    assert [n for _, n in records.miscounted(obs, request_, 1, [thing])] == ([want] if want else [])
    assert records.miscounted(obs, request_, 1, []) == []


def counting(a, n):
    """Let the model find that `n` fits the request better than another number."""
    a.model.prefers = lambda system, user, *_, **__: -2.0 if "Proposed" in user or f"\nA: {n}\n" in user else 2.0
    return a


def shop(n=1, by=1):
    """A form with a number between two buttons. Every press of the last button is kept in `sent`."""
    def rows():
        return [["textfield", "Photo", "", {"form": 1}], ["button", "Fewer copies", "", {"form": 1}], ["text", str(n), "", {}],
                ["button", "More copies", "", {"form": 1}], ["button", "Add to order", "", {"form": 1, "submits": True}]]

    def pressed(t, e):
        now = int(t.rows[2][1])
        if e.label == "Add to order":
            t.sent.append((t.rows[0][2], now))
            t.rows = [["text", "Your order was placed", "", {}]]
        else:
            t.rows[2][1] = str(now + (by if e.label == "More copies" else -by))
    t = desk(rows(), pressed)
    t.sent = []
    return t


@pytest.fixture(autouse=True)
def flat(monkeypatch):
    """The fake screen has every control on a line of its own."""
    real = records.counts

    def counts(obs):
        return real(Observation(obs.snapshot, obs.app, obs.window, obs.frame, [
            Element(**{**e.__dict__, "frame": (e.frame[0], 0, *e.frame[2:])}) for e in obs.elements]))
    monkeypatch.setattr(records, "counts", counts)


def test_the_number_is_set_before_the_form_goes(make):
    t = shop()
    a = noting(make(t, put(1, "Harbour boats"), click(5), *[OK] * 4), Photo="Harbour boats")
    task, questions = asked(counting(a, 4), "order four copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", 4)], (t.did, task.history)
    assert task.outcome == "done"


def test_a_number_far_away(make):
    t = shop()
    a = noting(make(t, put(1, "Harbour boats"), click(5), *[OK] * 4), Photo="Harbour boats")
    asked(counting(a, 12), "order twelve copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", 12)], t.did


def test_a_number_that_goes_up_in_steps_is_left_alone(make):
    t = shop(0, by=5)
    a = noting(make(t, put(1, "Harbour boats"), *[click(5)] * 2, *[OK] * 4), Photo="Harbour boats")
    asked(counting(a, 8), "order eight copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", 0)], t.did


def test_a_number_that_goes_up_in_steps(make):
    t = shop(0, by=5)
    a = noting(make(t, put(1, "Harbour boats"), click(5), *[OK] * 4), Photo="Harbour boats")
    asked(counting(a, 20), "order twenty copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", 20)], t.did


def test_a_question_changes_nothing(make):
    t = shop(5)
    asked(make(t, *[OK] * 4), "do we have three copies of the harbour boats photo")
    assert not t.did


def test_a_number_that_does_not_move(make):
    t = shop()
    real = t.press
    t.press = lambda obs, e: None if "copies" in e.label else real(obs, e)
    a = noting(make(t, put(1, "Harbour boats"), click(5), *[OK] * 6), Photo="Harbour boats")
    task, _ = asked(counting(a, 4), "order four copies of the harbour boats photo")
    assert len([d for d in t.did if d == "More copies"]) <= 2 and not t.sent


def test_the_wrong_record_is_not_opened(make):
    def pressed(t, e):
        t.opened.append(e.label)
        t.rows = [["text", "Editing", "", {}]]
    t = desk([("button", "Change Cobb Green", ""), ("button", "Change Thornby Mill", "")], pressed)
    t.opened = []
    asked(make(t, click(1), click(2), *[OK] * 4), "open Thornby Mill to change it")
    assert t.opened == ["Change Thornby Mill"]


@pytest.mark.parametrize("words, sent", [("order four copies of the harbour boats photo", False),
                                         ("put four copies of the harbour boats photo in my basket", True)])
def test_a_press_on_more_sends_nothing(make, words, sent):
    a = noting(make(shop(), put(1, "Harbour boats"), *[click(4)] * 3, *[OK] * 5), Photo="Harbour boats")
    task, _ = asked(counting(a, 4), words)
    assert (task.outcome == "done") == sent, (task.result, task.history)


def test_the_number_is_set_before_the_code_sends_it(make):
    """The model forgets the last button, so the user is asked about it."""
    t = shop()
    a = noting(make(t, click(4), put(1, "Harbour boats"), *[OK] * 6), Photo="Harbour boats")
    task, _ = asked(counting(a, 4), "I'd like four copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", 4)], (t.did, task.result, task.history)


def test_the_model_set_a_part_of_it(make):
    t = shop()
    a = noting(make(t, put(1, "Harbour boats"), click(4), click(5), *[OK] * 4), Photo="Harbour boats")
    asked(counting(a, 4), "order four copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", 4)], t.did


def test_what_the_model_set_shows_late(make):
    t = shop()
    real = t.press

    def press(obs, e):
        if e.label == "More copies":
            threading.Timer(0.8, real, (None, e)).start()
        else:
            real(obs, e)
    t.press = press
    a = noting(make(t, put(1, "Harbour boats"), click(4), click(4), click(5), *[OK] * 4), Photo="Harbour boats")
    asked(counting(a, 3), "order three copies of the harbour boats photo")
    assert t.sent in ([("Harbour boats", 3)], []), t.did


@pytest.mark.parametrize("start", [3, 1])
def test_what_the_model_set_is_not_lowered(make, start):
    t = shop(start)
    a = noting(make(t, put(1, "Harbour boats"), click(4), click(4), click(5), *[OK] * 4), Photo="Harbour boats")
    asked(counting(a, 2), "add two copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", start + 2)], t.did


def test_the_model_has_to_agree(make):
    t = shop()
    a = noting(make(t, put(1, "Harbour boats"), click(5), *[OK] * 4), Photo="Harbour boats")
    a.model.prefers = lambda *_, **__: 0.0
    asked(a, "order four copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", 1)], t.did


def test_boxes_of_six(make):
    obs = page(*[(e.role, e.label, e.value, {"form": e.form, "at": 1 if e.frame[1] == 30 else 3})
                 for e in prints().elements], ("text", "Box of 6"))
    assert records.counts(obs) and not records.miscounted(obs, "order four copies", 1, [])


def test_a_number_that_follows_a_moment_later(make):
    """The page shows the new number only when it was looked at a few times."""
    t, looks = shop(), []
    real_press, real_look = t.press, t.observe

    def press(obs, e):
        if "copies" in e.label:
            looks[:] = [e] * 4
        else:
            real_press(obs, e)

    def look():
        if looks:
            e = looks.pop()
            if not looks:
                real_press(None, e)
        return real_look()
    t.press, t.observe = press, look
    a = noting(make(t, put(1, "Harbour boats"), click(5), *[OK] * 4), Photo="Harbour boats")
    asked(counting(a, 3), "order three copies of the harbour boats photo")
    assert t.sent == [("Harbour boats", 3)], t.did


@pytest.mark.parametrize("filled, want", [(True, "0.5"), (False, "30")])
def test_only_hours_that_were_filled_in_now_are_corrected(make, filled, want):
    t = desk([("textfield", "Job", ""), ("textfield", "Budgeted hours", "" if filled else "30"), ("button", "Save entry", "")],
             lambda t, e: setattr(t, "sent", t.rows[1][2]))
    steps = [put(1, "Roof"), *([put(2, "30")] if filled else []), click(3)]
    asked(counting(noting(make(t, *steps, *[OK] * 3), Job="Roof"), 0.5), "log half an hour on the job Roof")
    assert t.sent == want, t.did


def switches(*labels, on=()):
    return [("button", name, "", {"chosen": name in on}) for name in labels]


@pytest.mark.parametrize("labels, others", [
    (["Owen Pryor is here", "Gwen Pryor is here", "Rafi Bloom is here"], ["Edit Owen Pryor"]),
    (["Owen Pryor is here", "Gwen Pryor is here"], []),
    (["Star Cobb Green", "Star Thornby Mill"], ["Open Cobb Green", "Open Thornby Mill"]),
    (["Mark Owen as paid", "Mark Gwen as paid"], ["Edit Owen", "Edit Gwen"])])
@pytest.mark.parametrize("on", [0, 1])
def test_a_button_for_each_record_is_no_choice_between_them(labels, others, on):
    obs = page(*switches(*labels, on=labels[:on]), *[("button", o) for o in others])
    assert not [r for r in details.form(obs) if r.kind == "buttons"]


@pytest.mark.parametrize("labels, others", [
    (["30 min", "60 min", "90 min"], ["Book"]), (["Indoor", "Outdoor"], ["Edit Indoor", "Edit Outdoor"]),
    (["Room A", "Room B"], ["Book"]), (["Owen Pryor", "Gwen Pryor"], ["Edit Owen Pryor", "Edit Gwen Pryor"]),
    (["Small", "Small"], ["Book"])])
@pytest.mark.parametrize("on", [0, 1])
def test_buttons_that_are_one_choice_stay_one(labels, others, on):
    obs = page(*switches(*labels, on=labels[:on] if len(set(labels)) > 1 else []), *[("button", o) for o in others])
    assert [r.options for r in details.form(obs) if r.kind == "buttons"] == [labels]


def test_opening_somebody_to_change_them_does_not_mark_them_as_here(make):
    def pressed(t, e):
        t.opened.append(e.label)
        t.rows = [["text", "Editing", "", {}]]
    t = desk([("button", "New member", ""), ("button", "Owen Pryor is here", "", {"chosen": False}),
              ("button", "Edit Owen Pryor", ""), ("button", "Gwen Pryor is here", "", {"chosen": False}),
              ("button", "Edit Gwen Pryor", "")], pressed)
    t.opened = []
    a = noting(make(t, click(5), *[OK] * 4), Selected="Gwen Pryor is here")
    asked(a, "Gwen Pryor is moving from soprano to alto")
    assert t.opened == ["Edit Gwen Pryor"]


COUNTED = "I've just done a stock count and there are only seven tubs of blue glaze left. Can you put that right?"


def stock(pressed=None):
    def press_(t, e):
        t.opened.append(e.label)
        if e.label.startswith("Adjust"):
            t.rows = t.rows[:4] + [["text", "15", "", {}], ["textfield", "New count", "15", {}],
                                   ["button", "Apply", "", {}]]
        elif e.label == "Apply":
            t.rows[4][1] = t.rows[5][2]
    t = desk([("textfield", "Warn below, Blue glaze, tub", "4"), ("button", "Adjust Blue glaze, tub", ""),
              ("textfield", "Warn below, White glaze, tub", "4"), ("button", "Adjust White glaze, tub", "")],
             pressed or press_)
    t.opened = []
    return t


def test_the_count_is_opened_in_place_of_the_limit(make):
    t = stock()
    _, questions = asked(make(t, put(1, "7"), put(6, "7"), click(7), click(7), *[OK] * 4), COUNTED)
    assert t.opened == ["Adjust Blue glaze, tub", "Apply"] and not questions
    assert [r[2] for r in t.rows if r[0] == "textfield"] == ["4", "4", "7"]


def test_another_line_of_the_same_kind_can_be_added(make):
    def add(t, e):
        t.opened.append(e.label)
        t.rows.append(["text", t.rows[0][2], "", {}])
    t = desk([("textfield", "Minutes", ""), ("button", "Log it", "")], add)
    t.opened = []
    asked(make(t, put(1, "30"), click(2), click(2), *[OK] * 4), "log two walks of 30 minutes")
    assert t.opened == ["Log it"] * 2


@pytest.mark.parametrize("start, field, words", [
    ("0", "", "add 30 minutes twice"), ("0", "", "log 30 minutes, and then another 30"), ("0", "0", "add 30 minutes"),
    ("8", "", "log 30 minutes"), ("8", "8", "log two walks of 30 minutes"),
    ("8", "8", "log 30 minutes for this morning and 30 for this evening")])
def test_a_second_press_that_may_add_something_is_not_refused(make, start, field, words):
    def add(t, e):
        t.opened.append(e.label)
        t.rows[0][1] = t.rows[1][2] if start != "0" else str(int(t.rows[0][1]) + 30)
    t = desk([("text", start, ""), ("textfield", "Minutes", field), ("button", "Log it", "")], add)
    t.opened = []
    asked(make(t, put(2, "30"), click(3), click(3), *[OK] * 4), words)
    assert t.opened == ["Log it"] * 2


@pytest.mark.parametrize("n, word", [("7", "seven"), ("2", "two"), ("3", "three")])
def test_a_count_is_put_in_once(make, n, word):
    t = stock()
    asked(make(t, put(1, n), put(6, n), click(7), click(7), *[OK] * 4), COUNTED.replace("seven", word))
    assert t.opened == ["Adjust Blue glaze, tub", "Apply"]


@pytest.mark.parametrize("more", ["I'll order more tomorrow", "I did it in order", "Once more: put it right",
                                  "The order hasn't come in yet", "It got flagged as wrong"])
def test_other_words_do_not_hide_a_count(make, more):
    t = stock()
    asked(make(t, put(1, "7"), put(6, "7"), click(7), *[OK] * 4), f"{COUNTED} {more}.")
    assert t.opened == ["Adjust Blue glaze, tub", "Apply"] and t.rows[0][2] == "4"


def test_a_number_that_the_user_left_there_is_not_saved_without_asking(make):
    t = stock(lambda t, e: t.opened.append(e.label))
    real = t.observe

    def observe():
        obs = real()
        obs.elements.insert(1, Element(99, "textfield", "Change by", "-3", (100, 30, 80, 20), editable=True))
        return obs
    t.observe = observe
    _, questions = asked(make(t, put(1, "7"), *[OK] * 4), COUNTED, "no")
    assert not t.opened and len(questions) == 1


def test_a_press_that_failed_is_tried_again(make):
    t = stock()
    real, tries = t.press, []

    def press_(obs, e):
        tries.append(e.label)
        if len(tries) == 1:
            raise ActionError("it was covered by something else")
        return real(obs, e)
    t.press = press_
    asked(make(t, put(1, "7"), put(1, "7"), put(6, "7"), click(7), *[OK] * 4), COUNTED)
    assert t.opened == ["Adjust Blue glaze, tub", "Apply"] and t.rows[0][2] == "4"


def test_a_number_that_was_stepped_is_not_saved_without_asking(make):
    t = desk([("textfield", "Warn below, Blue glaze", "4"), ("button", "-", ""), ("text", "15", ""),
              ("button", "+", ""), ("button", "Adjust Blue glaze", "")],
             lambda t, e: t.rows[2].__setitem__(1, "14") if e.label == "-" else t.opened.append(e.label))
    t.opened = []
    _, questions = asked(make(t, click(2), put(1, "7"), *[OK] * 4), COUNTED.replace(" tubs of", ""), "no")
    assert not t.opened and len(questions) == 1


def test_the_attempts_are_counted_for_each_thing(make):
    names = ["Blue", "White", "Red", "Green", "Black"]

    def pressed(t, e):
        t.opened.append(e.label)
    t = desk([r for n in names for r in (("textfield", f"Warn below, {n} glaze", "4"),
                                         ("button", f"Adjust {n} glaze", ""))], pressed)
    t.opened = []
    said = "stock count: " + ", ".join(f"{n.lower()} glaze" for n in names)
    for i, n in enumerate(names):
        assert records.instead_of_limit({"do": "fill", "text": "7"}, t.observe().elements[2 * i], t.observe(), said)[1] == f"{n} glaze"
    task, _ = asked(make(t, *[put(2 * i + 1, "7") for i in range(5)], *[OK] * 4), said + " are 7 each")
    assert t.opened == [f"Adjust {n} glaze" for n in names] and "a limit" not in task.result, task.result


def test_the_limit_is_never_changed_however_often_it_is_tried(make):
    t = stock()
    task, _ = asked(make(t, *[put(1, "7")] * 9), COUNTED)
    assert t.opened == ["Adjust Blue glaze, tub"] and t.rows[0][2] == "4"
    assert task.outcome == "failed" and "limit as it was" in task.result, task.result


def test_opening_the_count_is_still_asked_about_if_it_could_do_more(make):
    def only_open(t, e):
        t.opened.append(e.label)
    for label, first in (("Adjust Blue glaze booking", []), ("Adjust Blue glaze, tub", [put(3, "Breakage")])):
        t = stock(only_open)
        t.rows[0][1], t.rows[1][1] = f"Warn below, {label.removeprefix('Adjust ')}", label
        t.rows[2] = ["textfield", "Note", "", {}]
        words = COUNTED.replace("blue glaze", "blue glaze booking") if "booking" in label else COUNTED
        task, questions = asked(make(t, *first, put(1, "7"), *[OK] * 4), words, "no")
        assert len(questions) == 1 and label in questions[0] and not t.opened, (label, questions, task.result)


def test_a_limit_that_was_asked_for_is_changed(make):
    for words in ("warn me when there are fewer than seven tubs of blue glaze left",
                  "set the threshold to seven for the blue glaze tub, we have some left",
                  "change the low stock level for the blue glaze tub to seven, there are only five left",
                  "set the trigger level for the blue glaze tub to seven left",
                  "flag the blue glaze tub once seven are left",
                  "let me know at seven tubs of blue glaze left"):
        t = stock()
        asked(make(t, put(1, "7"), *[OK] * 4), words)
        assert t.rows[0][2] == "7" and not t.opened, words


THINGS = [("Dinner plates", "are"), ("Side plates", "are"), ("Tea urn", "is"), ("Cake tins", "are")]
STATES = " (options: Good, Needs cleaning, Out of order)"
BOTH = "We've only got nine dinner plates left, and the tea urn is out of order."


def pantry(n=(12, 15, 1, 4), by=1, more=()):
    """A list that is kept as it is changed, with two buttons for each number."""
    def rows(at):
        for i, ((name, _), k) in enumerate(zip(THINGS, n, strict=True)):
            yield from (["text", name, "", at(i)], ["button", f"One fewer: {name}", "", at(i)], ["text", str(k), "", at(i)],
                        ["button", f"One more: {name}", "", at(i)],
                        ["dropdown", f"Condition of the {name.lower()}", "Good" + STATES, at(i)])

    def press_(t, e):
        t.pressed.append(e.label)
        if (way := e.label.partition(": "))[0] in ("One fewer", "One more"):
            row = next(r for i, r in enumerate(t.rows) if t.rows[i - 1][1] == f"One fewer: {way[2]}")
            row[1] = str(int(row[1]) + (by if way[0] == "One more" else -by))
    t = desk([*rows(lambda i: {}), *more], press_)
    real = t.observe

    def observe():
        obs = real()
        for i, e in enumerate(obs.elements[:20]):
            e.frame = (i % 5 * 90, i // 5 * 30, 80, 20)
        return obs
    t.observe, t.pressed = observe, []
    t.numbers = lambda: [int(t.rows[i * 5 + 2][1]) for i in range(4)]
    t.states = lambda: [t.rows[i * 5 + 4][2].partition(" (")[0] for i in range(4)]
    return t


def agreeing(a, by=2.0):
    a._leans = lambda r, want, request: by
    return a


def test_a_count_and_a_condition_for_two_things(make):
    t = pantry()
    task, questions = asked(agreeing(make(t, put(5, "Out of order"), put(5, "Out of order"), *[OK] * 4)), BOTH)
    assert t.numbers() == [9, 15, 1, 4] and not questions, task.history
    assert t.states() == ["Good", "Good", "Out of order", "Good"] and task.outcome == "done", task.result
    assert "I changed the number of Dinner plates to 9" in task.result


@pytest.mark.parametrize("words, want", [
    ("there are six cake tins now", 6), ("we have just two cake tins", 2), ("only two cake tins left", 2),
    ("I counted six cake tins", 6), ("we only have two cake tins left", 2), ("we're down to two cake tins", 2),
    ("there are only two cake tins in the pantry", 4),  # there may be more elsewhere
    ("There are only two cake tins in the cupboard, the rest are in the dishwasher", 4),
    ("There are only two cake tins left, the rest are on loan", 4),
    ("Can you check that we've only got two cake tins left?", 4),
    ("Check the list says there are only two cake tins left", 4), ("there are no more than two cake tins left", 4),
    ("we need six cake tins", 4), ("we've got two more cake tins now", 4), ("two of the cake tins are left", 4),
    ("we had two cake tins left", 4), ("I only want two cake tins", 4), ("two cake tins left over from the party", 4),
    ("if there are only two cake tins left, tell Ann", 4), ("are there only two cake tins left?", 4),
    ("There are only two cake tins left, so add one to the shopping list", 4),
    ("We've only got two cake tins left, add three", 4), ("We've only got two cake tins left, so get six", 4),
    ("We've now got two cake tins in the kitchen and four in the shed", 4),
    ("Leave Ann a note that we've only got two cake tins left", 4),
    ("There are only two cake tins left. Can you put that right on the list?", 2),
    ("there are about six cake tins left", 4), ("only two cake tins left to wash", 4)])
def test_how_many_there_are_now(make, words, want):
    t = pantry()
    asked(agreeing(make(t, *[OK] * 6)), words)
    assert t.numbers() == [12, 15, 1, want]


def test_a_count_is_left_alone_if_the_model_does_not_agree(make):
    t = pantry()
    asked(agreeing(make(t, *[OK] * 6), 0.5), "only two cake tins left")
    assert not t.pressed


@pytest.mark.parametrize("more", [[("button", "Save", "")], [("text", "Your basket", "")], [("text", "Total £12", "")],
                                  [("text", "To order from the supplier", "")]])
def test_a_number_that_something_else_takes_is_left_alone(make, more):
    t = pantry(more=more)
    asked(agreeing(make(t, *[OK] * 6)), "only two cake tins left")
    assert t.numbers() == [12, 15, 1, 4]


def test_a_number_that_steps_past_it_is_put_back(make):
    t = pantry(by=3)
    task, _ = asked(agreeing(make(t, *[OK] * 6)), "only two cake tins left")
    assert t.numbers() == [12, 15, 1, 4]
    assert task.outcome == "failed" and "from 4 to 2" in task.result and "It said 4 when" in task.result


ROTA = " (options: Anna, Ben, Carol)"


@pytest.mark.parametrize("words, held", [
    ("Give Tuesday to Anna, and move Wednesday from Ben to her", False),
    ("Anna is doing Tuesday, and she'll take Wednesday from Ben", False),
    ("Put Anna on Tuesday. Ben is ill on Wednesday, so she'll do it", False),
    ("Set Tuesday to Anna and Wednesday to Carol", True)])
def test_another_thing_with_a_person_in_each_row(words, held):
    t = desk([("dropdown", "Who does Tuesday", "Carol" + ROTA, {}), ("dropdown", "Who does Wednesday", "Ben" + ROTA, {})])
    obs = t.observe()
    assert bool(records.other_row({"do": "fill", "text": "Anna"}, obs.elements[1], obs, words)) == held


def test_another_thing_with_a_length_in_each_row():
    mins = " (options: 30 minutes, 45 minutes, 60 minutes, 2 hours)"
    t = desk([("dropdown", f"Length of {n}", "30 minutes" + mins, {}) for n in ("Yoga", "Pilates")])
    obs = t.observe()
    assert not records.other_row({"do": "fill", "text": "60 minutes"}, obs.elements[1], obs,
                                 "Make yoga forty-five minutes and pilates an hour")


def test_a_number_that_the_model_changes_afterwards_is_put_back_once(make):
    t = pantry()
    task, _ = asked(agreeing(make(t, put(20, "Needs cleaning"), OK, click(17), *[OK] * 5)), "only two cake tins left")
    assert t.numbers() == [12, 15, 1, 2] and "Cake tins to 2.)" in task.result
    t = pantry()
    task, _ = asked(agreeing(make(t, put(20, "Needs cleaning"), OK, click(17), OK, click(17), *[OK] * 5)), "only two cake tins left")
    assert t.numbers() == [12, 15, 1, 1] and "to 2, but it says 1 now" in task.result


def slow(t, after):
    """A page that shows a new number only after a while."""
    real, due = t.press, []

    def press_(obs, e):
        if not e.label.startswith("One "):
            return real(obs, e)
        timer = threading.Timer(after, lambda: real(obs, e))
        due.append(timer)
        timer.start()
    t.press = press_
    return t


@pytest.mark.parametrize("after", [0.3, 0.9])
def test_a_page_that_shows_the_number_late(make, after):
    t = slow(pantry(), after)
    task, _ = asked(agreeing(make(t, *[OK] * 6)), "only two cake tins left")
    assert t.numbers() == [12, 15, 1, 2] and task.outcome == "done", task.result
    assert not any("nothing visible changed" in h for h in task.history)


def test_the_same_thing_in_another_list_is_left_alone(make):
    t = pantry(more=[("button", "Show hall", "")])
    real = t.press

    def press_(obs, e):
        real(obs, e)
        if e.label == "Show hall":
            t.rows[2][1] = "30"
    t.press = press_
    task, _ = asked(agreeing(make(t, click(2), click(2), click(2), click(21), put(15, "Out of order"), *[OK] * 5)), BOTH)
    assert t.numbers() == [30, 15, 1, 4] and t.states()[2] == "Out of order", task.history


def test_the_other_choice_for_this_thing_is_still_offered(make):
    t = pantry()
    wrong, right = put(5, "Out of order"), put(5, "Needs cleaning")
    task, _ = asked(agreeing(make(t, put(15, "Out of order"), wrong, right, *[OK] * 5)),
                    "The tea urn is out of order and the dinner plates need cleaning")
    assert t.states() == ["Needs cleaning", "Good", "Out of order", "Good"] and not task.left_out


def test_a_number_that_was_set_is_named_if_the_next_one_fails(make):
    t = pantry()
    real = t.press
    t.press = lambda obs, e: None if "Cake tins" in e.label else real(obs, e)
    task, _ = asked(agreeing(make(t, *[OK] * 6)), "We've only got nine dinner plates left and there are only two cake tins left")
    assert task.outcome == "failed" and t.numbers() == [9, 15, 1, 4]
    assert "I did change the number of Dinner plates to 9" in task.result


def test_a_number_that_cannot_be_read_halfway_is_reported(make):
    t = pantry()
    real = t.press

    def press_(obs, e):
        real(obs, e)
        if t.rows[2][1] == "10":
            t.rows[2][1] = "10 (low)"
    t.press = press_
    task, _ = asked(agreeing(make(t, *[OK] * 6)), "only nine dinner plates left")
    assert task.outcome == "failed" and "from 12 to 9" in task.result and "may have changed" in task.result


def test_a_number_that_the_model_set_wrong_is_put_right(make):
    t = pantry()
    asked(agreeing(make(t, click(19), *[OK] * 6)), "only two cake tins left")
    assert t.numbers() == [12, 15, 1, 2]


@pytest.mark.parametrize("words, n, value, held", [
    ("The tea urn and the dinner plates are out of order", 15, "Out of order", False),
    ("The dinner plates, side plates and cake tins need cleaning", 5, "Needs cleaning", False),
    ("The tea urn is out of order. Sorry, I meant the dinner plates", 5, "Out of order", False),
    ("The tea urn is out of order, and the dinner plates are broken", 5, "Out of order", False),
    ("The tea urn is out of order and the dinner plates need cleaning", 5, "Out of order", True),
    ("The tea urn was out of order, we have only nine dinner plates left", 5, "Out of order", False),
    ("Just nine dinner plates and the tea urn need cleaning", 5, "Needs cleaning", False),
    ("We've only got nine dinner plates, and twelve side plates that need cleaning", 5, "Needs cleaning", False),
    ("We've only got nine dinner plates left and the tea urn is out of order", 5, "Out of order", True),
    ("There are only nine dinner plates left, still dirty, and the tea urn needs cleaning", 5, "Needs cleaning", False),
    ("There are only nine dirty dinner plates left, and the tea urn needs cleaning", 5, "Needs cleaning", False),
    ("The tea urn needs cleaning, and the good dinner plates have got dirty", 5, "Needs cleaning", False),
    (BOTH, 5, "Out of order", True), (BOTH, 15, "Out of order", False),
    ("The tea urn and the dinner plates need cleaning", 5, "Needs cleaning", False),
    ("The tea urn needs cleaning, and the dinner plates do too", 5, "Needs cleaning", False),
    ("The tea urn needs cleaning. Put the dinner plates away", 5, "Needs cleaning", False),
    ("The tea urn needs cleaning", 5, "Needs cleaning", False),  # the plates were not mentioned, so that is for the model
    ("The dinner plates need cleaning, the tea urn is out of order", 15, "Needs cleaning", True),
    ("They all need cleaning, the dinner plates and the tea urn", 5, "Needs cleaning", False)])
def test_what_was_said_about_another_thing(words, n, value, held):
    obs = pantry().observe()
    assert bool(records.other_row({"do": "fill", "text": value}, obs.elements[n - 1], obs, words)) == held


BOXED = "Has its original box"
GIVEN = "Somebody has given the club two signal boxes in O gauge. Can you add them to the inventory as buildings?"


def verdict(label, thing, noted, words, kind="switch", name="Description"):
    """What becomes of a question that the model answers with yes: "no", "ask" it a second time, or "yes"."""
    row = details.Row(label, "no", kind="switch") if kind == "switch" else details.Row(label, "", ["Yes", "No"], kind=kind)
    rows = [details.Row(name, thing), details.Row("Type", "Building", ["Building", "Wagon"], kind="list"), row]
    yes = "yes" if kind == "switch" else "Yes"
    said = {"1": noted, "2": "Building", "3": yes}
    found = details.amiss(rows, said, words)
    assert found in ([], [(row, yes)])
    return "no" if not found else "ask" if details.in_doubt(row, yes, words, rows=rows, said=said) else "yes"


@pytest.mark.parametrize("label, thing, noted, words, want", [
    (BOXED, "Signal box", "two signal boxes in O gauge", GIVEN, "no"),
    (BOXED, "Signal cabin", "two signal boxes in O gauge", GIVEN, "no"),
    ("Boxed", "O gauge signal box", "two O gauge signal boxes", GIVEN, "no"),
    (BOXED, "Signal box", "signal box", "we were given a signal box. Add the signal box to the inventory", "no"),
    (BOXED, "Signal box", "signal boxes", "somebody has given us two signal boxes. Add both boxes", "no"),
    ("Boxed", "Signal box", "signal boxes", "we have two signal boxes. Add both signal boxes", "no"),
    ("Receipt given", "Signal box", "signal box", GIVEN, "no"),
    ("Order a textbook", "Trumpet", "trumpet", "order trumpet lessons for Henrik", "no"),
    ("Gift wrap", "Gift card", "gift card", "he has asked for a gift card", "no"),
    # a part of the name may be the answer, and so may words that say little
    ("Fragile", "Fragile vase", "fragile vase", "send a fragile vase to Ann", "ask"),
    ("Valuable", "Watch", "valuable gold watch", "log a valuable gold watch", "ask"),
    (BOXED, "Tank engine", "tank engine in its original box", "add a tank engine in its original box", "ask"),
    ("Make to order", "Cake", "birthday cake", "two birthday cakes, make them to order", "ask"),
    ("Give with food", "Fish oil", "fish oil", "fish oil once a day with food", "ask"),
    ("Gluten free", "Cake", "cake gluten free", "order a cake gluten free for Ann", "ask"),
    # said in so many words, also if the name was written down with it
    (BOXED, "Signal box", "signal box", "add a signal box, it still has its original box", "yes"),
    (BOXED, "Tank engine, with original box", "tank engine", "add a tank engine. It has its original box", "yes"),
    ("Slice before packing", "Loaves", "loaves, sliced before packing", "six loaves, sliced before packing", "yes")])
@pytest.mark.parametrize("kind", ["switch", "buttons", "list"])
def test_what_answers_a_yes_or_no_question(label, thing, noted, words, want, kind):
    assert verdict(label, thing, noted, words, kind) == want


@pytest.mark.parametrize("name", ["Item", "Model", "Title", "Species", "Object"])
def test_the_name_of_the_thing_has_many_labels(name):
    assert verdict(BOXED, "Signal box", "signal box", GIVEN, name=name) == "no"


def test_one_word_may_answer_a_long_question():
    label = "Do you have any allergies we should know about?"
    assert verdict(label, "Ann Reed", "Ann Reed", "book Ann Reed in, she has allergies", "buttons", "Name") == "ask"


def test_a_choice_that_nobody_named_is_not_the_name_of_the_thing():
    rows = [details.Row("Cover", "Basic insurance", ["Basic insurance", "Full insurance"], kind="list"),
            details.Row("Add insurance", "no", kind="switch")]
    assert details.amiss(rows, {"1": "not said", "2": "yes"}, "the long van, and add insurance") == [(rows[1], "yes")]


def test_two_signal_boxes_are_added_without_ticking_the_box(make):
    def pressed(t, e):
        if e.label == "Add to inventory":
            t.sent = t.rows[1][2]
            t.rows = [["text", "Signal box added", "", {}]]
        else:
            t.rows[1][2] = "checked"
    t = desk([("textfield", "Description", ""), ("checkbox", BOXED, "not checked"), ("button", "Add to inventory", "")], pressed)
    a = noting(make(t, put(1, "Signal box"), click(3), *[OK] * 3), **{"Description": "signal box", BOXED: "yes"})
    a.model.prefers = lambda system, user, *x, **k: 1.0 if "A: no" in user else -1.0  # the real one leans to yes
    asked(a, GIVEN)
    assert t.sent == "not checked", t.did
