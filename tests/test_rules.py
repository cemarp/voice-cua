"""Safety gate, spoken control words, prompt text and output grammar."""

import json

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
    *(({"do": "click"}, button(n), obs(button(n)), False) for n in ("Cancel", "Close", "Clear completed", "Continue")),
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
