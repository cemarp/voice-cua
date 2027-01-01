"""A send that the user wanted to do themselves is left to them."""

import pytest
from test_agent import asked, click, desk, put
from test_agent import make as make

from voice_cua import claims

FORM = [("textfield", "Name", ""), ("textfield", "Pets", "")]


def run(make, t, request, *steps, said):
    return asked(make(t, put(1, "Ana Bell"), put(2, "2"), *steps, *said), request)[0]


READY = "get the report ready for Ana Bell, but leave it for me to send off"


@pytest.mark.parametrize("texts, label, no", [
    (["Get the report ready, but leave it for me to send off, I want to check it first"], "File report", True),
    (["Get the report ready, but leave it for me to send off"], "Next step", False),
    (["Get the report ready, but leave it for me to send off"], "Read it through", False),
    (["Get the report ready, but leave it for me to send off"], "Save draft", False),
    (["Fill it in but don't submit it yet"], "Submit the permit", True),
    (["Fill it in but don't submit it yet", "ok, go ahead"], "Apply for the permit", False),
    (["Fill it in, I'll send it off myself"], "Send request", True),
    (["Order the soup, but don't order the bread roll with it"], "Place order", False),
    (["Report the lost bag"], "File report", False),
    (["Send Tom a message that says don't send it yet"], "Send", False),
    (["Don't book the early one, book the late one"], "Book", False)])
def test_the_user_wants_to_send_it(texts, label, no):
    assert claims.kept_back(texts, label) == no


def test_it_is_left_for_the_user(make):
    t = desk([*FORM, ("button", "File report", "")])
    task = run(make, t, "get the report ready for Ana Bell and two pets, but leave it for me to send off", click(3),
               said=[{"done": "The report for Ana Bell and 2 pets is ready for you to send."}] * 4)
    assert "File report" not in t.did and task.outcome == "done", (t.did, task.result)


@pytest.mark.parametrize("texts, label, no", [
    (["order the salad for Ana Bell, don't order the soup"], "Place order", False),
    (["book the room for Ana Bell without paying the deposit"], "Book room", False),
    (["book the hall for Ana Bell, I'll order the food later"], "Book hall", False),
    (["apply for the permit for Ana Bell, I'll send the photos later"], "Apply", False),
    (["order a pizza for Ana Bell, I'll pay later"], "Place order", False),
    (["order a birthday card for Ana Bell, I'll send it myself"], "Place order", False),
    (["register Ana Bell with 2 pets, I will pay later"], "Register", False),
    (["get a pickup for Ana Bell, 2 parcels, I'll post them myself"], "Ask for a pickup", False),
    (["if it costs more than 50 don't submit it, otherwise order it for Ana Bell"], "Place order", False),
    (["write to the landlord as Ana Bell: don't send it yet"], "Send", False),
    (["I'd like to send this application off for Ana Bell"], "Submit application", False),
    (["let me send this message off to Ana Bell"], "Send message", False),
    (["buy a birthday card for Ana Bell, I'll send it myself"], "Place order", False),
    (["don't send it yet, add Ana Bell first, and then send it"], "File report", False),
    ([READY, "ok submit"], "File report", False), ([READY, "send"], "File report", False),
    ([READY, "it's fine, place the order"], "File report", False), ([READY, "call her Ann"], "File report", False),
    ([READY], "File report", True), ([READY, "thanks, that looks good"], "File report", False),
    ([READY, "ok, do it now"], "File report", False), ([READY, "yes, go on"], "File report", False),
    ([READY, "make it three pets, then you can do it"], "File report", False),
    ([READY, "ok send it"], "File report", False), ([READY, "make it three pets"], "File report", False),
    (["write a message about Ana Bell but leave it for me to send off"], "Send message", False),
    (["get the form ready but let me send it off"], "Submit visit", True),
    (["get the form ready and leave the sending to me"], "Submit visit", True),
    (["get the form ready and stop before sending it"], "Submit visit", True),
    (["get the form ready so that I can send it off"], "Submit visit", False)])
def test_whose_step_it_is(texts, label, no):
    assert claims.kept_back(texts, label) == no


def test_a_choice_is_enough_to_leave_the_rest(make):
    t = desk([("radio", "Small", "", {"chosen": False}), ("button", "File report", "")])
    a = make(t, click(1), click(2), *[{"done": "The small size is chosen, and the report is ready for you."}] * 4)
    asked(a, "get the report ready in the small size but leave it for me to send off")
    assert "File report" not in t.did, (t.did, a.task and a.task.history)


def test_a_search_does_not_begin_the_form(make):
    def go(t, e):
        if e.label == "Apply now":
            t.rows[:] = [["textfield", "Name", "", {"form": 1}], ["button", "Submit application", "", {"form": 1}]]
    t = desk([("textfield", "Search", ""), ("button", "Apply now", "")], go)
    a = make(t, put(1, "gardener"), click(2), put(1, "Ana Bell"), click(2),
             *[{"done": "The application for Ana Bell is ready."}] * 4)
    asked(a, "find the gardener job and fill in the application for Ana Bell but don't submit it")
    assert "Apply now" in t.did and "Submit application" not in t.did, t.did


@pytest.mark.parametrize("request_, label", [
    ("Order a cake for Ana Bell, don't send it, I'll collect it", "Submit"),
    ("Get the blue mug for Ana Bell, don't send it, I'll pick it up", "Place order"),
    ("Order a card for Ana Bell and leave it for me to send", "Place order"),
    ("Fill in the order for the mug, don't send it, I'll collect it in store", "Place order"),
    ("Don't leave it for me to send, submit it yourself, the name is Ana Bell", "Submit"),
    ("Wait before sending, add Ana Bell, then go ahead", "File report"),
    ("Fill in the form, don't submit it yet, add the phone number and submit it after that", "File report"),
    ("Put Ana Bell down for swimming, I'll hand in the form later", "Register"),
    ("Schedule a visa appointment for Ana Bell, I'll submit the application myself", "Book appointment"),
    ("Start a return for the blue jacket, I'll send it off on Monday", "Request return"),
    ("Fill in the enrolment for Ana Bell, I'll send the photos later", "Enrol"),
    ("put in a leave request for Ana Bell on Friday, I'll send the report later", "Submit request"),
    ("get me a copy of the birth certificate so I can send it off with my passport", "Request copy"),
    ("get me two tickets for Ana Bell. There's an old coupon, don't apply it.", "Buy tickets"),
    ("Fill in the form and if it costs more than 50 don't send it", "File report")])
def test_what_was_asked_for_is_still_done(request_, label):
    assert not claims.kept_back([request_], label)


@pytest.mark.parametrize("later, held", [
    ("okay, submit the claim now", False), ("all good, hit submit", False), ("sure, get it sent", False),
    ("looks right, press File report", False), ("that's fine, proceed", False), ("fine, post it", False),
    ("okay finish it", False), ("yep", False), ("don't wait, send it", False),
    ("no, don't do it yet", True), ("do not press it", True), ("I want to check the date before I send it", True),
    ("did you send it", True), ("please don't do that", True), ("tick yes for insurance", False),
    ("make it two pets", False)])
def test_what_gives_it_back(later, held):
    texts = ["fill in the claim for Ana Bell, but leave it for me to send", later]
    assert claims.kept_back(texts, "File claim") == held


@pytest.mark.parametrize("rest, label", [
    (". They don't need the coach. Don't send it yet though", "File claim"),
    (". It isn't safe. Leave it unsent, I'll send it myself later", "File claim"), (", I'm going to send it myself", "File claim"),
    (", leave the submission to me", "File claim"), (", don't submit the claim", "File claim"),
    (", don't submit it please", "File claim"), (", don't send it off just yet", "File claim"),
    (" but stop before you submit it", "File claim"),     (" but don't send it", "Agree and submit")])
def test_other_ways_to_keep_it(rest, label):
    assert claims.kept_back(["Fill in the claim for Ana Bell" + rest], label)


def test_return_does_not_send_it_either(make):
    t = desk([*FORM, ("button", "Submit report", "")])
    a = make(t, put(1, "Ana Bell"), {"steps": [{"do": "key", "text": "return"}]},
             *[{"done": "The report for Ana Bell is ready for you."}] * 4)
    assert asked(a, READY)[0].outcome == "done"
    assert t.did == ["Name=Ana Bell"], t.did


def test_it_does_not_say_that_it_was_sent(make):
    t = desk([*FORM, ("button", "File report", "")])
    task = run(make, t, READY, click(3), said=[{"done": "The report for Ana Bell was filed."}] * 4)
    assert "File report" not in t.did and "for you to press" in task.result, task.result


def test_logging_in_does_not_begin_the_form(make):
    def go(t, e):
        if e.label == "Log in":
            t.rows[:] = [["button", "Report damage", "", {}]]
        if e.label == "Report damage":
            t.rows[:] = [["textfield", "Name", "", {"form": 1}], ["button", "File report", "", {"form": 1}]]
    t = desk([("textfield", "Customer number", ""), ("button", "Log in", "")], go)
    a = make(t, put(1, "4471"), click(2), click(1), put(1, "Ana Bell"), click(2),
             *[{"done": "The report for Ana Bell is ready."}] * 4)
    asked(a, "get the damage report ready for Ana Bell, customer number 4471, "
             "but leave it for me to send off")
    assert "Report damage" in t.did and "File report" not in t.did, t.did


READY_FORM = "Fill in the form for Ana Bell, but leave it for me to send"


@pytest.mark.parametrize("request_, label", [
    ("Fill in the leave form for Friday and submit it, I'll file the report later", "Submit request"),
    ("Fill out the accident report and submit it so I can file the claim", "File report"),
    ("Fill out the accident report so I can file the claim", "File report"),
    ("Draft an email to Sam and send it, don't send it as a reply", "Send"),
    ("Fill in the form and don't submit it until you have ticked the newsletter box", "Submit"),
    ("Fill in the enquiry form, and please don't send it until you've put in my number", "Send"),
    ("Fill in the repair form for my watch and I'll send it in myself", "Submit"),
    ("Get a shipping label ready for the parcel so I can send it off", "Submit"),
    ("Submit the claim and leave the form for Tom for me to submit", "Submit"),
    ("fill in the holiday request for Friday and send it, then get the expense report ready and leave it for me to "
     "submit", "Send request"),
    ("fill in and send the leave request, then draft the expense report but don't submit it", "Send request"),
    (READY_FORM, "Apply now"), (READY_FORM, "Create invoice"), (READY_FORM, "Book a table"),
    (READY_FORM, "Apply code"), (READY_FORM, "Submit photo"), (READY_FORM, "Next step")])
def test_when_in_doubt_the_user_is_asked_instead(request_, label):
    assert not claims.kept_back([request_], label)


@pytest.mark.parametrize("later", [
    "can you send it for me", "could you send it for me please", "yes send it for me", "I want you to send it",
    "I'd like you to submit it now", "looks good to me send it", "I've checked it you can send it",
    "I changed my mind send it", "send it before five", "no need to check send it", "actually I want it sent",
    "yes please do", "please do", "yes that's right", "carry on", "go ahead", "looks good, ship it"])
def test_any_plain_go_ahead_gives_it_back(later):
    assert not claims.kept_back([READY_FORM, later], "File report")


@pytest.mark.parametrize("said", [
    "Your report was submitted and nothing else is needed.", "The report has gone through.",
    "I sent the report for you."])
def test_no_wording_of_a_false_report_gets_through(make, said):
    t = desk([*FORM, ("button", "File report", "")])
    assert "for you to press" in run(make, t, READY, click(3), said=[{"done": said}] * 4).result


@pytest.mark.parametrize("request_, label", [
    ("Report the street light for Ana Bell, then get the expense form ready and leave it for me to send",
     "Submit report"),
    ("Sign Ana Bell up for swimming and get the absence note ready, but leave it for me to send", "Submit"),
    ("Fill in the contact form as Ana Bell, then get the expense report ready and leave it for me to submit",
     "Send message"),
    ("Fill in the absence form, mention the doctor's letter, and I'll send the letter in myself", "Submit absence"),
    ("Fill in the insurance claim for my camera, I'll send the camera in myself", "Submit claim"),
    ("Fill in the contact form as Ana Bell and ask why they don't send it out", "Send message"),
    ("Fill in the cancellation form for the catalogue so they don't send it", "Submit cancellation"),
    ("Draft a reply to Ana Bell letting her know I'll submit the form myself", "Send reply"),
    ("Fill in the job application, don't send it yet, put 2 for pets, then apply", "Submit application")])
def test_two_jobs_or_something_else(request_, label):
    assert not claims.kept_back([request_], label)


@pytest.mark.parametrize("later", ["please hand it in", "I want to send it now", "ok we can send it now",
                                   "yes, you can", "don't wait for me", "let me send it now", "turn it in",
                                   "you don't have to leave it for me", "it's fine, apply", "thanks"])
def test_whatever_is_said_later_ends_it(later):
    assert not claims.kept_back([READY_FORM, later], "File report")


@pytest.mark.parametrize("said, kept", [
    ("The claim is on its way to the office.", False), ("All done, the office has your claim now.", False),
    ("The form is ready for you to send.", True), ("It is filled in but was not submitted.", True),
    ("The report has not been sent.", True), ("The report was sent and is ready.", False),
    ("The report is ready: I've filed it.", False), ("It hasn't been sent.", True),
    ("I filled in the report and pressed File claim, it's ready.", False)])
def test_the_report_names_the_button_that_is_left(make, said, kept):
    t = desk([*FORM, ("button", "File claim", "")])
    task = run(make, t, "get the claim ready for Ana Bell, but leave it for me to send off", click(3),
               said=[{"done": said}] * 4)
    assert (said in task.result) == kept and (kept or '"File claim" for you to press' in task.result), task.result


@pytest.mark.parametrize("request_", [
    "Fill in the claim form for Ana Bell's broken phone, I have the receipt, I'll send it in myself",
    "Fill in the absence form for Ana Bell for Tuesday, there's a doctor's note, I'll send that in myself",
    "Fill in the form for Ana Bell, there's a receipt, I'll send it myself",
    "Fill in the tax extension form for Ana Bell, I'll file it myself in October",
    "Fill in the refund form for Ana Bell, it has to be under 50 euros, otherwise don't send it",
    "Fill in the form for Ana. When something is missing, don't send it, ask me",
    "Fill in the contact form again for Ana Bell, last time I closed it without sending it"])
def test_a_remark_about_something_else(request_):
    assert not claims.kept_back([request_], "Submit claim")
