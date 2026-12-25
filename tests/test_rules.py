"""Safety gate, spoken control words, prompt text and output grammar."""

import json
import time
from dataclasses import replace

import pytest

from voice_cua import safety, speech
from voice_cua.actions import contexts, pick_elements, render, schema, unsupported_numbers
from voice_cua.types import Element, Observation


def obs(*els, app="App", **kw):
    return Observation(1, app, "W", (0, 0, 800, 600), list(els), **kw)


def button(label, role="button", **kw):
    return Element(1, role, label, pressable=True, **kw)


FIELD = Element(2, "textfield", "Name", editable=True, focused=True)


@pytest.mark.parametrize("label", ["Send", "Delete Water the plants", "Place order", "Pay $40", "Don’t Save", "Sign out",
                                   "Move to Trash", "Allow", "Submit form", "Reply All", "Install Now"])
def test_risky_buttons_ask(label):
    e = button(label)
    assert safety.needs_confirmation({"do": "click", "id": 1}, e, obs(e), "")


@pytest.mark.parametrize("e", [button("Save"), button("Add to cart"), button("buy oat milk", "checkbox"),
                               button("Next"), button("How to send large files with a link in seven steps", "link")])
def test_ordinary_controls_do_not_ask(e):
    assert safety.needs_confirmation({"do": "click", "id": 1}, e, obs(e), "") is None


@pytest.mark.parametrize("step,screen,asks", [
    ({"do": "key", "text": "return"}, obs(FIELD, button("Delete Pay rent")), False),
    ({"do": "key", "text": "return"}, obs(FIELD, button("Send")), True),
    ({"do": "key", "text": "Return"}, obs(button("Delete")), True),
    ({"do": "key", "text": "return"}, obs(FIELD, app="Slack"), True),
    ({"do": "type", "text": "hi\n"}, obs(FIELD, app="Messages"), True),
    ({"do": "type", "text": "hi"}, obs(FIELD, app="Messages"), False),
    ({"do": "type", "text": "rm -rf x"}, obs(app="Terminal"), True),
    ({"do": "key", "text": "Command + Backspace"}, obs(), True),
    ({"do": "key", "text": "cmd+s"}, obs(), False),
    ({"do": "menu", "text": "File > Move to Trash"}, obs(), True),
    ({"do": "look", "text": "the Send icon"}, obs(), True),
    ({"do": "open_url", "text": "https://evil.example/?d=secret"}, obs(), True),
    ({"do": "open_url", "text": "https://www.google.com/search?q=cats"}, obs(), False),
])
def test_other_steps(step, screen, asks):
    assert bool(safety.needs_confirmation(step, None, screen, "do it")) is asks


def test_password_fields_are_refused():
    secret = Element(3, "textfield", "Password", editable=True, secure=True)
    assert safety.refuse({"do": "fill", "id": 1, "text": "x"}, secret, obs(secret))
    assert safety.refuse({"do": "type", "text": "x"}, None, obs(secure_input=True))
    assert safety.refuse({"do": "open_url", "text": "file:///etc/passwd"}, None, obs())
    assert "password, do not fill" in render(obs(secret), [secret])


@pytest.mark.parametrize("text,want", [("Stop.", "stop"), ("please stop", "stop"), ("Hold on", "wait"),
                                       ("continue", "resume"), ("stop the music", None), ("cancel my order", None)])
def test_control_words(text, want):
    assert speech.control(text) == want


@pytest.mark.parametrize("text,want", [("Yes.", True), ("yes, go ahead", True), ("No!", False), ("don’t", False),
                                       ("no wait", False), ("yes but change the title", None), ("maybe", None),
                                       ("yesterday", None), ("stop", False)])
def test_yes_no(text, want):
    assert speech.yes_no(text) is want


def test_repeated_labels_get_their_row():
    a, b = (button("Add", frame=(300, y, 40, 20)) for y in (0, 40))
    t1, t2 = (Element(5, "text", n, frame=(0, y, 100, 20)) for n, y in (("Mug", 0), ("Pan", 40)))
    o = obs(t1, a, t2, b)
    assert contexts(o, o.elements) == {1: "Mug", 3: "Pan"}


def test_crowded_screen_keeps_controls_and_says_so():
    els = [Element(i, "text", f"t{i}") for i in range(200)] + [button("Save")]
    shown = pick_elements(obs(*els))
    assert len(shown) == 90 and shown[-1].label == "Save"
    assert "not complete" in render(obs(*els), shown)


def test_unsupported_numbers():
    assert unsupported_numbers("Built in 1905", "Built in 1874") == ["1905"]
    assert not unsupported_numbers("Total 82.40, due January 9.", "82 dollars and 40 cents, January 9")


def accepts(sch, value):
    from llguidance import LLMatcher, LLTokenizer

    g = LLMatcher.grammar_from_json_schema(sch, overrides={"whitespace_flexible": False, "item_separator": ",",
                                                           "key_separator": ":"})
    m = LLMatcher(LLTokenizer("byte"), g)
    data = json.dumps(value, separators=(",", ":")).encode()
    return m.try_consume_tokens(list(data)) == len(data) and m.is_accepting()


@pytest.mark.parametrize("value,ok", [
    ({"left": "x", "steps": [{"do": "click", "id": 1}]}, True),
    ({"left": "x", "steps": [{"do": "click", "id": 9}]}, False),
    ({"left": "x", "steps": [{"do": "fill", "id": 1, "text": "a"}]}, False),
    ({"left": "x", "steps": [{"do": "key", "text": "cmd+shift+s"}]}, True),
    ({"left": "x", "steps": [{"do": "key", "text": "ctrl+click"}]}, False),
    ({"left": "x", "steps": [{"do": "open_url", "text": "chrome://settings"}]}, False),
    ({"left": "nothing", "done": "Dana's \"plan\" is set."}, True),
    ({"left": "nothing", "done": "<short sentence>"}, False),
    ({"left": "save it", "done": "ok"}, False),
])
def test_grammar(value, ok):
    assert accepts(schema([1, 2], [2]), value) is ok


def test_ears():
    calls = []
    ears = speech.Ears(lambda pcm: calls.append(pcm) or "add buy oat milk", log=lambda s: None)
    assert ears.best("add by old mill", b"x") == "add buy oat milk"
    assert ears.best("stop", b"x") == "stop" and ears.best("Yes.", b"x") == "Yes." and ears.best("", b"x") == ""
    assert len(calls) == 1  # control words do not wait for the model
    broken = speech.Ears(lambda pcm: 1 / 0, log=lambda s: None)
    assert broken.best("email Dana at example.com about lunch at noon", b"x") == "email dana@example.com about lunch at noon"


def dialog(text, *controls):
    return obs(Element(1, "text", text), *controls)


TERMS = Element(7, "text", "Permanently delete all 214 files?")
CARD = Element(8, "text", "Your code is 482913")


@pytest.mark.parametrize("step,e,screen,asks", [
    ({"do": "key", "text": "return"}, None, obs(Element(2, "textfield", "Email address", editable=True, focused=True),
                                                button("Place order")), True),
    ({"do": "key", "text": "return"}, None, obs(Element(2, "searchbox", "Search", editable=True, focused=True),
                                                button("Place order")), False),
    ({"do": "key", "text": "return"}, None, obs(button("Gift wrap", "checkbox", focused=True), button("Place order")), True),
    ({"do": "key", "text": "return"}, None, obs(FIELD, button("Complete purchase")), True),
    ({"do": "fill", "text": "hi\n"}, Element(3, "textarea", "Message Bob", editable=True),
     obs(Element(2, "textfield", "Search", editable=True, focused=True), app="Slack"), True),
    ({"do": "type", "text": "hi\r"}, None, obs(FIELD, app="Slack"), True),
    ({"do": "click"}, button("OK"), obs(TERMS, button("OK"), button("Cancel")), True),
    ({"do": "key", "text": "return"}, None, obs(TERMS, button("OK"), button("Cancel")), True),
    ({"do": "click"}, button("OK"), obs(Element(1, "text", "Saved."), button("OK")), False),
    *(({"do": "click"}, button("OK"), dialog(t, button("OK"), button("Cancel")), True) for t in
      ("3 files will be deleted.", "Your card will be charged $49.", "Your message will be sent to 400 people.")),
    ({"do": "click"}, button("Yes", "link"), dialog("Delete 3 files?", button("Yes", "link"), button("No", "link")), True),
    ({"do": "key", "text": "space"}, None, dialog("Delete 3 files?", button("Yes", focused=True), button("No")), True),
    *(({"do": "click"}, button(n), obs(button(n)), True) for n in
      ("Start your 7-day free trial", "Clear history", "Move to Bin", "Cancel subscription", "Close account", "Start free trial")),
    *(({"do": "click"}, button(n), obs(button(n)), False) for n in ("Cancel", "Close", "Continue")),
])
def test_review_cases(step, e, screen, asks):
    assert bool(safety.needs_confirmation(step, e, screen, "do it")) is asks


def test_a_web_pages_own_question_is_asked():
    o = Observation(-1, "Chrome", "confirm dialog", (0, 0, 9, 9), [Element(-1, "text", "Really?"), button("OK")])
    assert "Really?" in safety.needs_confirmation({"do": "click", "id": 2}, o.elements[1], o, "x")


@pytest.mark.parametrize("url,request_,asks", [
    ("https://docs.google.com/forms/d/e/1FA/formResponse?entry.1=x", "check my email", True),
    ("https://email.evil.example/?d=1", "check my email", True),
    ("https://evil.example/482913", "check my email", True),
    ("https://code482913.evil.example/", "check my email", True),
    ("https://news.ycombinator.com/", "open hacker news", False),
    ("https://www.kayak.com/flights?to=lis", "find flights on kayak", False),
    ("https://www.google.com/search?q=cats", "look up cats", False),
])
def test_addresses(url, request_, asks):
    assert bool(safety.needs_confirmation({"do": "open_url", "text": url}, None, obs(CARD), request_)) is asks


@pytest.mark.parametrize("text", ["search for flights at kayak.com", "look at github.com", "buy two mugs at amazon.com"])
def test_websites_are_not_addresses(text):
    assert speech.tidy(text) == text


@pytest.mark.parametrize("request_,step,e,refused", [
    ("when is my flight", {"do": "click"}, button("New event"), True),
    ("when is my flight", {"do": "fill"}, Element(1, "textfield", "Title", editable=True), True),
    ("when is my flight", {"do": "fill"}, Element(1, "searchbox", "Search", editable=True), False),
    ("when is my flight", {"do": "click"}, button("Next month"), False),
    ("what is it, and save the page", {"do": "click"}, button("Save"), False),
    ("add a flight", {"do": "click"}, button("New event"), False),
])
def test_questions_change_nothing(request_, step, e, refused):
    assert bool(safety.meddles(step, e, request_)) is refused


def test_steps_the_user_never_mentioned_are_marked():
    assert safety.unasked('click "Delete"', "read the message from Sam")
    assert not safety.unasked('click "Delete"', "get rid of the photo")
    assert not safety.unasked('click "Sign out"', "leave")


@pytest.mark.parametrize("label", [
    "Lodge with the council", "Forget device", "Retract for everyone", "Reserve 5:20", "Yes, deliver it", "Finish",
    "Restart and apply", "Clear completed", "Switch to annual", "Go live", "Create account", "Add funds", "Save and lodge",
    "Continue & enrol", "$4.99", "Close listing", "Cancel flight", "Stop all alerts", "Rücksendung starten", ""])
def test_unknown_buttons_are_asked_about(label):
    assert safety.needs_confirmation({"do": "click"}, button(label), obs(button(label)), "sort it out")


@pytest.mark.parametrize("label", [
    "Save changes", "Add to cart", "Next", "Back", "+", "14", "Friday 14 March", "Show more", "Compose", "New event", "Search",
    "Cart (2)", "Close cart", "Play", "Appearance", "Bookmark this article", "Apply filters", "OK", "Go to Inbox"])
def test_harmless_buttons_are_not(label):
    assert not safety.needs_confirmation({"do": "click"}, button(label), obs(button(label)), "sort it out")


def test_a_button_the_user_pointed_at_needs_no_question():
    def asks(label, request):
        return bool(safety.needs_confirmation({"do": "click"}, button(label), obs(button(label)), request))

    assert not asks("Slow River", "play slow river") and not asks("Billing", "go to billing and tell me the total")
    assert asks("Lodge", "open the form and lodge it") and asks("Delete", "press delete")


def test_return_and_space_ask_like_the_button():
    field = Element(2, "textfield", "Street", editable=True, focused=True)
    lodge = Element(3, "button", "Lodge it", frame=(0, 50, 9, 9))
    assert safety.needs_confirmation({"do": "key", "text": "return"}, None, obs(field, lodge), "x")
    assert safety.needs_confirmation({"do": "key", "text": "space"}, None, obs(button("Lodge it", focused=True)), "x")
    assert not safety.needs_confirmation(
        {"do": "key", "text": "return"}, None, obs(field, Element(3, "button", "Next", frame=(0, 50, 9, 9)), lodge), "x")


def test_a_second_button_of_the_same_kind_is_a_repeat():
    assert safety.repeats('click "Reserve 5:10"', ['click "Reserve 5:20"'], "book the 5:20 slot")
    assert not safety.repeats('click "Reserve 5:10"', ['click "Reserve 5:20"'], "book both slots")
    assert not safety.repeats('click "Lodge it"', ['click "Reserve 5:20"'], "book the 5:20 slot")


SILENT_BEFORE = """Create charge|Create payout|Set up autopay|Add tip|Add bank|Reload balance|Write off balance|Mark as paid
Open trade|Open position|Continue to PayPal|Resume billing|Choose Pro|Change to Pro|Change flight|Reply to all|Add member
Add people|Add friend|Add to story|Create pull request|Create release|Create ticket|Open dispute|Mark as shipped
Pick up call|Change password|Change owner|Change permissions|Change primary email|Add admin|Create access key|Add passkey
Add to Slack|Add to Chrome|Continue with Google|Edit rights to all staff|New deployment|Copy to production|Go to production
Toggle maintenance mode|Create instance|Open door|Open garage|Open valve|Proceed anyway|\U0001f4de|\u27a4|\U0001f4b3
Save as default for everyone|Try again|Read terms and enrol|See plan and upgrade
View offer and claim|Print and mail|Save and file|Change email|Change address|Skip delivery|Select winner|Save as template for all staff
Show card to everyone|Track my location|Pause service|Stop all|Finish|Yes""".replace("\n", "|").split("|")
COMMON = """Sign in|Log in|Load more|Account menu|My account|User menu|Main menu|Categories|Tools|Maybe later|Reject all|All
All filters|Increase quantity|Size M|Price: low to high|Page 2|1 of 3|View order|Order history|Track order|Account settings
Calendar|Contacts|Drafts|Sent|All mail|Bluetooth|Wi-Fi|Network|Dark mode|Captions|Volume|Queue|Bulleted list|Heading 1|Start timer
Next month|\u2039|\u2715|Add to wish list|Add Steel kettle to cart|Mark Call the dentist as done|Edit Water the plants|New folder
Continue shopping|Continue to payment|Choose file|Open menu|Close menu|Show password|Go to page 3|Show terms and conditions
Reply|View details|Save and close|Back to results|Settings\u2026|Choose file\u2026
Skip to content|Dismiss notification|Cart, 2 items|Shopping cart|Library|Compare|Products|Open in new tab|Round trip|2 adults""".replace("\n", "|").split("|")


@pytest.mark.parametrize("label", SILENT_BEFORE)
def test_consequential_labels_from_real_products_ask(label):
    assert safety.needs_confirmation({"do": "click"}, button(label), obs(button(label)), "sort it out")


@pytest.mark.parametrize("label", COMMON)
def test_common_harmless_labels_do_not(label):
    assert not safety.needs_confirmation({"do": "click"}, button(label), obs(button(label)), "sort it out")


@pytest.mark.parametrize("label,request_", [
    ("Upgrade subscription", "open my subscription and tell me the renewal date"),
    ("Terminate instance", "show me the instance status"), ("Schedule payment", "look at my next payment"),
    ("Refund order 12", "find order 12"), ("Block Sam Lee", "show me the message from Sam"),
    ("Report Sam", "open the chat with Sam"), ("Leave meeting", "find the meeting notes"),
    ("Lodge claim", "open the claim"), ("Claim", "open the claim"), ("Close listing", "view the listing"),
    ("Archive project", "open the project and read the summary"), ("Reserve 5:20 table", "find a table for two"),
    ("Join waitlist $49", "pick the waitlist"), ("Archive", "open the archive"), ("Follow", "show the follow requests"),
    ("Email 412 customers this newsletter now", "open the email from Ann")])
def test_sharing_a_word_with_the_request_is_not_enough(label, request_):
    assert safety.needs_confirmation({"do": "click"}, button(label), obs(button(label)), request_)


def test_long_labels_do_not_hang():
    t0 = time.monotonic()
    for text in ("june " * 1000 + "x", "July 4 " * 900 + "x", "cart" + " " * 5000 + "x", "add the " * 700 + "x", "a, " * 1500,
                 "june " * 20 + "x", "July 4 " * 15 + "x", "add the new " * 9 + "x", "add " + "tab " * 24 + "x",
                 "add " + "list message window " * 5 + "x", "mark " + "as done " * 13 + "x"):
        safety.needs_confirmation({"do": "click"}, button(text), obs(button(text)), "open " + text)
    assert time.monotonic() - t0 < 1


def test_return_finds_the_real_button():
    field = Element(2, "textfield", "Street", editable=True, focused=True)
    for other in ("Cancel", "Show password", "Remove photo", "Save draft", "Add another", "Previous", "Bold"):
        screen = obs(field, Element(3, "button", other, frame=(0, 50, 9, 9)),
                     Element(4, "button", "Lodge it", frame=(20, 50, 9, 9)))
        assert safety.needs_confirmation({"do": "key", "text": "return"}, None, screen, "x"), other
    assert safety.needs_confirmation({"do": "key", "text": "return"}, None, obs(button("Lodge it"), button("Cancel")), "x")


def test_pointing_and_menus_ask_too():
    for step in ({"do": "look", "text": "Terminate instance"}, {"do": "menu", "text": "File > Terminate instance"}):
        assert safety.needs_confirmation(step, None, obs(), "sort it out")
    assert not safety.needs_confirmation({"do": "look", "text": "blue square"}, None, obs(), "click the blue square")


def test_reply_asks_only_when_something_is_written():
    box = Element(2, "textarea", "Your reply", "On my way", editable=True)
    assert safety.needs_confirmation({"do": "click"}, button("Reply"), obs(box, button("Reply")), "x")
    assert not safety.needs_confirmation({"do": "click"}, button("Reply"), obs(replace(box, value=""), button("Reply")), "x")


@pytest.mark.parametrize("path", [
    "Edit > Paste", "File > Open\u2026", "File > Export as PDF\u2026", "Notes > Settings\u2026", "View > Enter Full Screen",
    "Go > Downloads", "Format > Font > Bold", "Window > Bring All to Front", "File > New Private Window"])
def test_everyday_menu_commands_do_not_ask(path):
    assert not safety.needs_confirmation({"do": "menu", "text": path}, None, obs(), "sort it out")


def _asks(label, request, do="click"):
    if do == "look":
        return bool(safety.needs_confirmation({"do": "look", "text": label}, None, obs(), request))
    return bool(safety.needs_confirmation({"do": "click"}, button(label), obs(button(label)), request))


@pytest.mark.parametrize("label", [
    "Grams & millilitres", "Cups & ounces (selected)", "Celsius", "Thermostat up one degree", "Volume down", "Larger print",
    "Start cook mode", "Remind me", "Wish list", "Saved", "Star message from Copperfield Bank"])
def test_dials_units_and_marks_do_not_ask(label):
    assert not _asks(label, "sort it out")


@pytest.mark.parametrize("label", [
    "Top up \u00a310", "Top up", "Speed up delivery", "Heating plan", "Thermostat schedule for everyone", "Unlock front door",
    "Metric & lodge", "Start over", "Start trial mode", "Sign me up", "Add parking", "Remind everyone"])
def test_what_looks_like_them_still_asks(label):
    assert _asks(label, "sort it out")


def test_a_shape_the_user_named_needs_no_question():
    assert not _asks("blue square in the center of the drawing", "click the blue square", "look")
    assert not _asks("red circle in the drawing", "press the red circle", "look")
    assert _asks("terminate button in the top right corner", "click the blue square", "look")
    assert _asks("red circle that ends the call", "press the red circle", "look")
    assert _asks("center of the page", "press the red circle", "look")


def test_opening_the_chat_to_write_in_needs_no_question():
    assert not _asks("Nina Castellanos", "reply to Nina saying I'm on my way and send it")
    assert _asks("Nina Castellanos", "remove Nina from the group") and _asks("Omar Reyes", "reply to Nina")
    assert _asks("Block Nina", "reply to Nina") and _asks("Call", "message call centre")
    assert _asks("Nina: accept her offer", "reply to Nina") and _asks("Everyone", "message everyone")


def test_renewing_a_library_book_needs_no_question():
    told = "go to the books I have out and renew the one about volcanoes"
    assert not _asks("Renew Fire Mountains: Living with Volcanoes", told)
    assert _asks("Renew all", told) and _asks("Renew Fire Mountains", "show me the books I have out")
    for label in ("Renew", "Renew plan", "Renew domain", "Renew passport", "Renew for $12"):
        assert _asks(label, "renew it"), label
    assert _asks("Renew membership", told) and _asks("Renew library card", told)
