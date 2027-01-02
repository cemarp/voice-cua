"""A form of several steps that was left before its last one is no reason to say "done"."""

import pytest
from test_agent import asked, click, desk, put
from test_agent import make as make

from voice_cua import claims

F = {"form": 1}


def steps(*pages):
    """A form whose buttons lead to the next page. The last press leaves a thank you."""
    at = [0]

    def press(t, e):
        if e.role == "button" and e.label not in ("Previous", "Back"):
            at[0] += 1
            t.rows[:] = [[r, n, v, {**F, **(x[0] if x else {})}] for r, n, v, *x in (
                pages[at[0]] if at[0] < len(pages) else [("text", "Thank you, we have your request", "")])]
    return desk(pages[0], press)


def run(make, t, request, *moves, said):
    return asked(make(t, *moves, *[{"done": said}] * 4), request)[0]


NAME = ("textfield", "Your name", "")
DAY = ("radio", "With a bicycle", "", {"chosen": False})


@pytest.mark.parametrize("button, beside", [
    ("Lend it", "Back"), ("Reserve places", "Previous"), ("Describe the parcel", "Back"), ("Find a time", "Go back"),
    ("Choose a class", "Back"), ("Carry on", "Back"), ("Check if I qualify", "Back")])
def test_a_later_step_was_not_sent(make, button, beside):
    t = steps([("textfield", "Member", ""), ("button", "Next", "")],
              [NAME, ("button", beside, ""), ("button", button, "")])
    task = run(make, t, "get a ladder for member 4471, Ana Bell", put(1, "4471"), click(2), put(1, "Ana Bell"),
               said="Everything is set for Ana Bell.")
    assert task.outcome == "failed" and button in task.result, task.result


def test_only_a_choice_was_made_in_the_last_step(make):
    t = steps([("textfield", "Member", ""), ("button", "Next", "")], [DAY, ("button", "Carry on", "")])
    task = run(make, t, "get member 4471 on the ferry with a bicycle", put(1, "4471"), click(2), click(1),
               said="The ferry is booked for member 4471 with a bicycle.")
    assert "Carry on" in t.did or task.outcome == "failed" and "Carry on" in task.result, task.result  # it may offer it


@pytest.mark.parametrize("request_", [
    "Can you sort that out for Ana Bell?", "Ask for Copper Moon on the breakfast show, from Ana Bell",
    "Put me down for the sale. I'm Ana Bell and I'll need a table"])
def test_words_that_do_not_mean_leave_it_open(make, request_):
    t = steps([NAME, ("button", "Send to the studio", "", {"submits": True})])
    task = run(make, t, request_, put(1, "Ana Bell"), said="I put in Ana Bell.")
    assert "Send to the studio" in t.did or task.outcome == "failed", (task.result, t.did)


def test_all_steps_were_taken(make):
    t = steps([("textfield", "Member", ""), ("button", "Next", "")], [NAME, ("button", "Lend it", "")])
    task = run(make, t, "lend a ladder to member 4471, Ana Bell", put(1, "4471"), click(2), put(1, "Ana Bell"),
               click(2), said="The ladder is lent to Ana Bell.")
    assert task.outcome == "done" and "Lend it" in t.did, task.result


@pytest.mark.parametrize("request_, row, move, button, said", [
    ("turn on dark mode", ("switch", "Dark mode", "", {"chosen": False}), click(1), "Export", "Dark mode is on."),
    ("turn on dark mode", ("switch", "Dark mode", "", {"chosen": False}), click(1), "Change password", "It is on now."),
    ("set my city to Berlin", ("textfield", "City", ""), put(1, "Berlin"), "Listen", "The city is Berlin."),
    ("tick milk on the list", ("checkbox", "Milk", "", {"chosen": False}), click(1), "Add item", "Milk is ticked.")])
def test_what_counts_at_once_still_does(make, request_, row, move, button, said):
    assert run(make, desk([row, ("button", button, "")]), request_, move, said=said).outcome == "done"


def test_a_record_was_opened_and_not_changed(make):
    t = steps([("button", "Correct batch 41", "")],
              [("textfield", "Weight", "10"), ("button", "Save batch 41", "", {"submits": True})])
    task = run(make, t, "batch 41 is wrong, it was 8.4 kilos", click(1), said="I corrected batch 41 to 8.4 kg.")
    assert task.outcome == "failed" and "Save batch 41" in task.result, task.result


def test_a_record_that_was_only_opened(make):
    t = steps([("button", "Edit batch 41", "")],
              [("textfield", "Weight", "10"), ("button", "Save batch 41", "", {"submits": True})])
    assert run(make, t, "open batch 41", click(1), said="Batch 41 is open.").outcome == "done"


def test_it_waits_for_a_page_that_is_still_at_it(make):
    t = desk([("button", "Pay 18.40", "")])
    real, n = t.observe, [0]

    def press(t_, e):
        n[0] = 1
        t.rows[:] = [["text", "Contacting your bank...", "", {}]]

    def observe():
        if n[0]:
            n[0] += 1
        if n[0] > 30:
            t.rows[:] = [["text", "Your ticket is booked", "", {}]]
        return real()
    t2 = desk([("button", "Pay 18.40", "")], press)
    t.__dict__.update({k: v for k, v in t2.__dict__.items() if k != "observe"})
    real = t2.observe
    t2.observe = observe
    t = t2
    task = run(make, t, "buy the ticket", click(1), said="The ticket is booked.")
    assert any("has gone on since" in h for h in task.history) and task.outcome == "done", (task.history, task.result)


@pytest.mark.parametrize("report, yes", [
    ("The visit is booked for Friday.", True), ("I signed Ana Bell up for the class.", True),
    ("It has been submitted.", True), ("The form is ready to be submitted.", False),
    ("It is not booked yet.", False), ("The city is Berlin.", False)])
def test_what_a_report_claims(report, yes):
    assert claims.says_taken(report) is yes


S, G = {"submits": True}, {"group": "Delivery"}
NAMES = [("textfield", "Name", ""), ("textfield", "Day", "")]


def keeping(button, *after, label=None):
    """A form that keeps what was filled in once it is sent, and says so or changes its button."""
    def press(t, e):
        if e.label == button:
            t.rows[2][1:3] = [label or button, ""]
            t.rows += [["text", a, "", F] for a in after]
    return desk([*NAMES, ("button", button, "", S)], press)


@pytest.mark.parametrize("t", [
    keeping("Book", "Booking confirmed", label="Update booking"), keeping("Request a call", label="Requested"),
    keeping("Agree to the terms and request a call from our service team", "Thank you, we will ring you")])
def test_a_form_that_was_sent_and_keeps_its_fields(make, t):
    task = run(make, t, "get the vet round for Ana Bell on Friday", put(1, "Ana Bell"), put(2, "Friday"), click(3),
               said="The visit is booked for Ana Bell on Friday.")
    assert task.outcome == "done", task.result


def test_a_form_that_was_sent_with_the_enter_key(make):
    t = desk([*NAMES, ("button", "Ask for a visit", "", S)])
    t.key = lambda text: (t._go(text), t.rows.append(["text", "Thank you, we have your request", "", F]))
    task = run(make, t, "get the vet round for Ana Bell on Friday", put(1, "Ana Bell"), put(2, "Friday"),
               {"steps": [{"do": "key", "text": "enter"}]}, said="The visit is requested for Ana Bell on Friday.")
    assert task.outcome == "done", task.result


@pytest.mark.parametrize("button, request_, said, page", [
    ("Invoice 41", "open invoice 41 and tell me when it was sent", "Invoice 41 was sent on 3 May.",
     [("text", "Sent on 3 May", ""), ("textfield", "Customer", "Ana Bell"), ("button", "Save invoice", "", S)]),
    ("Assign to me", "assign ticket 41 to me", "Ticket 41 has been assigned to you.",
     [("text", "Assigned to Ana Bell", ""), ("textfield", "Title", "Lamp"), ("button", "Save changes", "", S)]),
    ("Add to basket", "add the blue mug to my basket", "The blue mug was added to your basket.",
     [("heading", "Your basket", ""), ("text", "Blue mug", ""), ("textfield", "Quantity", "1"),
      ("button", "Update basket", "", S)]),
    ("Unsubscribe", "unsubscribe me from the weekly digest", "You have been unsubscribed.",
     [("text", "You have been unsubscribed", ""), ("checkbox", "News", ""), ("button", "Update preferences", "", S)])])
def test_a_press_that_shows_a_form_is_no_edit(make, button, request_, said, page):
    task = run(make, steps([("button", button, "")], page), request_, click(1), said=said)
    assert task.outcome == "done", task.result


@pytest.mark.parametrize("rows, request_, n, said", [
    ([("checkbox", "Milk", ""), ("checkbox", "Eggs", ""), ("textfield", "New item", ""), ("button", "Add", "", S)],
     "tick off milk on my shopping list", 1, "Milk is ticked off."),
    ([("checkbox", "Call the vet", ""), ("textfield", "New task", ""), ("button", "Add task", "")],
     "mark call the vet as done", 1, "Call the vet is marked as completed."),
    ([("checkbox", "Vegan", ""), ("button", "Load more", "")], "only vegan dishes please", 1,
     "The Vegan filter is applied."),
    ([("switch", "Dark mode", "", {"chosen": False}), ("button", "Add a device", "")], "turn on dark mode", 1,
     "Dark mode has been applied."),
    ([("radio", "Standard delivery", "checked", G), ("radio", "Express delivery", "not checked", G),
      ("button", "Place order", "", S)],
     "choose express delivery", 2, "Express delivery is selected."),
    ([("checkbox", "Gift wrap", ""), ("button", "Continue to payment", "", S)], "tick gift wrap", 1,
     "Gift wrap is ticked.")])
def test_a_tick_that_counts_at_once(make, rows, request_, n, said):
    task = run(make, desk(rows), request_, click(n), said=said)
    assert task.outcome == "done", task.result


@pytest.mark.parametrize("button, beside", [("Set branch", "Opening hours"), ("Send", "Learn more")])
def test_a_switch_on_the_page_after_a_form(make, button, beside):
    t = steps([("textfield", "Postcode", ""), ("button", button, "")],
              [("switch", "Text alerts", "", {"chosen": False}), ("button", beside, "")])
    task = run(make, t, "set my branch to HY1 2AB and turn on text alerts", put(1, "HY1 2AB"), click(2), click(1),
               said="The branch is set and text alerts are on.")
    assert task.outcome == "done", task.result


def test_the_last_part_opened_below_the_others(make):
    def press(t_, e):
        if e.label == "Pick a day":
            t_.rows += [["radio", "Tuesday 12 January", "not checked", {**F, "group": "Day"}],
                        ["button", "Order logs", "", F]]
    t = desk([("textfield", "Customer", ""), ("button", "Pick a day", "")], press)
    task = run(make, t, "get half a load of birch to Yusuf Demir on Tuesday", put(1, "Yusuf Demir"), click(2), click(3),
               said="The order for Tuesday has been submitted.")
    assert "Order logs" in t.did or task.outcome == "failed" and "Order logs" in task.result, task.result


def joined(button, *page):
    return steps([NAME, ("button", button, "")], [*page])


SWITCH = ("switch", "Text reminders", "", {"chosen": False})


@pytest.mark.parametrize("t, request_, n, said", [
    (joined("Join", SWITCH, ("button", "Choose a mat", "")), "sign Ana Bell up and turn on text reminders", click(1),
     "Ana Bell is signed up and text reminders are on."),
    (joined("Register", ("textfield", "Nickname", ""), ("button", "Invite a friend", "")),
     "register Ana Bell and set the nickname to Annie", put(1, "Annie"),
     "Ana Bell is registered and the nickname is Annie."),
    (joined("Continue", ("textfield", "Nickname", ""), ("button", "Enable two-step login", "")),
     "log in as Ana Bell and set my nickname to Annie", put(1, "Annie"),
     "You are logged in and your nickname is Annie.")])
def test_something_small_after_a_form_that_was_sent(make, t, request_, n, said):
    task = run(make, t, request_, put(1, "Ana Bell"), click(2), n, said=said)
    assert task.outcome == "done", task.result


@pytest.mark.parametrize("button, says, save", [
    ("Change to yearly", "You pay yearly", "Update billing email"), ("Change to 7C", "Seat 7C", "Save meal")])
def test_a_press_that_changes_something_at_once(make, button, says, save):
    t = steps([("button", button, "")], [("text", says, ""), ("textfield", "More", "x"), ("button", save, "", S)])
    task = run(make, t, button.lower(), click(1), said=f"{says.split()[-1]} has been set.")
    assert task.outcome == "done", task.result


def test_another_button_of_the_form_did_it(make):
    def press(t_, e):
        if e.label == "Table 4":
            t_.rows += [["text", "Table 4 is yours, Ana Bell", "", F]]
    t = desk([*NAMES, ("button", "Table 4", ""), ("button", "Join the waiting list", "", S)], press)
    task = run(make, t, "get table 4 on Friday for Ana Bell", put(1, "Ana Bell"), put(2, "Friday"), click(3),
               said="Table 4 is reserved for Ana Bell.")
    assert "waiting" not in task.result, task.result


@pytest.mark.parametrize("more", ["and let me know when it's done", "and I'll pay in cash", "I'll collect it on Friday"])
def test_side_remarks_do_not_mean_leave_it_open(make, more):
    t = steps([("textfield", "Member", ""), ("button", "Next", "")],
              [NAME, ("button", "Back", ""), ("button", "Lend it", "", S)])
    task = run(make, t, f"get a ladder for member 4471, Ana Bell, {more}", put(1, "4471"), click(2),
               put(1, "Ana Bell"), said="The ladder is lent to Ana Bell.")
    assert "Lend it" in t.did or task.outcome == "failed", task.result


BACK = ("button", "Back", "")


@pytest.mark.parametrize("t, request_, moves, said", [
    (steps([("textfield", "Town", ""), ("button", "See prices", "")],
           [("checkbox", "Extra driver", ""), ("text", "Total 84.00", ""), BACK, ("button", "Reserve this van", "")]),
     "get me the price of a van in Leeds with an extra driver", [put(1, "Leeds"), click(2), click(1)],
     "A van in Leeds with an extra driver costs 84.00."),
    (steps([("checkbox", "Chop the onions", ""), ("button", "Next step", "")],
           [("heading", "Step 2 of 6", ""), ("checkbox", "Melt the butter", ""), ("button", "Next step", "")]),
     "tick off the first two steps of the recipe", [click(1), click(2), click(2)], "The first two are ticked off."),
    (steps([NAME, ("button", "Register", "")],
           [SWITCH, ("button", "Back to shop", ""), ("button", "Read the terms", "")]),
     "register Ana Bell and turn on text reminders", [put(1, "Ana Bell"), click(2), click(1)],
     "Ana Bell is registered and text reminders are on."),
    (desk([("textfield", "Notes", ""), ("button", "Call", "")]), "note on her page that she ordered two lamps",
     [put(1, "she ordered two lamps")], "The note says that she ordered two lamps."),
    (steps([("button", "Change booking", "")], [("textfield", "People", "4"), ("button", "Update booking", "", S)]),
     "change my booking to 4 people", [click(1)], "Your booking has been set to 4 people.")])
def test_more_that_was_finished(make, t, request_, moves, said):
    task = run(make, t, request_, *moves, said=said)
    assert task.outcome == "done", task.result


def test_a_word_from_the_request_is_no_claim():
    assert not claims.says_taken("The note says that room 4 is booked.", "note that room 4 is booked")
    assert claims.says_taken("Room 4 is booked.", "book room 4")
