"""Agent behaviour with a scripted model and a fake screen: interruption, steering, confirmation, honesty."""

import json
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from voice_cua import safety
from voice_cua.actions import ALL_ACTIONS
from voice_cua.agent import Agent
from voice_cua.types import ActionError, Element, Event, Observation, Stopped


class FakeTarget:
    actions = ALL_ACTIONS

    def __init__(self, *labels, role="button"):
        self.labels, self.role = list(labels), role
        self.values = {}
        self.did = []
        self.stopped = True
        self.tick = 0
        self.inert = set()

    def _go(self, what):
        if self.stopped:
            raise Stopped("halted")
        self.did.append(what)
        self.tick += 1

    def start(self, on_event): ...
    def close(self): ...
    def arm(self): self.stopped = False
    def halt(self, why): self.stopped = True
    def apps(self): return []
    def hud(self, *a): ...

    def shot(self, *a):
        raise ActionError("no picture")

    def observe(self):
        els = [Element(i, "textfield" if n.startswith("field") else self.role, n, self.values.get(n, ""),
                       (0, i * 30, 80, 20), pressable=not n.startswith("field"), editable=n.startswith("field"))
               for i, n in enumerate(self.labels)]
        return Observation(self.tick, "App", f"Window {self.tick}", (0, 0, 800, 600), els)

    def press(self, obs, e):
        if self.stopped:
            raise Stopped("halted")
        self.did.append(e.label)
        if e.label not in self.inert:
            self.tick += 1

    def set_text(self, obs, e, text):
        if text == "bad":
            raise ActionError("bad value")
        self._go(f"{e.label}={text}")
        self.values[e.label] = text

    def key(self, combo): self._go(combo)
    def type(self, text): self._go(text)
    def scroll(self, d, x=None, y=None): self._go(d)


class FakeModel:
    """Replies from a list; a callable reply can block, like a slow model, until cancelled."""

    def __init__(self, *replies):
        self.replies, self.prompts, self.rules = list(replies), [], []
        self.uncalled = lambda step: False

    def decide(self, system, user, schema, image=None, cancel=None, **kw):
        self.prompts.append(user)
        self.rules.append(schema)
        r = self.replies.pop(0) if self.replies else {"left": "nothing", "done": "ok"}
        return r(cancel) if callable(r) else r

    def prefers(self, system, user, a, b, cancel=None):
        if "Entry that was sent" in user:
            one = " and Otto" not in user.split("\n")[0] and " and buns" not in user.split("\n")[0]
            return 2.0 if one != ("A: the request also" in user) else -2.0
        step = user.split("Proposed next step: ")[1].split("\n")[0]
        return 2.0 if self.uncalled(step) else -2.0


def slow(cancel):
    if cancel.wait(5):
        raise Stopped("cancelled")
    raise AssertionError("was not cancelled")


def click(*ids):
    return {"left": "x", "steps": [{"do": "click", "id": i} for i in ids]}


DONE = {"left": "nothing", "done": "all good"}


def until(cond, timeout=5):
    end = time.monotonic() + timeout
    while not cond():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


# Names with no meaning, for tests that are not about what a button does.
PLAIN = {"One", "Two", "Other", "Bad", "Lamp", "Map", "Same", "Department", "Message", "Newsletter", "Price", "Start"}


@pytest.fixture
def make(monkeypatch):
    agents = []
    real = safety.harmless
    monkeypatch.setattr(safety, "harmless", lambda label: label in PLAIN or real(label))

    def _make(target, *replies, **kw):
        a = Agent(target, FakeModel(*replies), log=lambda s: None, **kw)
        agents.append(a)
        return a

    yield _make
    for a in agents:
        a.close()


def asking(make, *labels, reply=None, **kw):
    """An agent that is waiting for a yes."""
    t = FakeTarget(*labels)
    a = make(t, reply or click(1), DONE, **kw)
    task = a.submit("finish the job")
    until(lambda: a.state == "confirming")
    return t, a, task


def finish(task, outcome):
    assert task.finished.wait(5), "task did not finish"
    assert task.outcome == outcome, (task.outcome, task.result)
    return task


def test_runs_steps_then_finishes(make):
    t = FakeTarget("One", "Two")
    finish(make(t, click(1, 2), DONE).submit("press both"), "done")
    assert t.did == ["One", "Two"]


def test_stop_word_cancels_the_model_at_once(make):
    a = make(FakeTarget("One"), slow)
    task = a.submit("press one")
    until(lambda: a.model.prompts)
    t0 = time.monotonic()
    a.handle(Event("final", {"text": "Stop!"}))
    finish(task, "stopped")
    assert time.monotonic() - t0 < 0.3 and a.target.stopped and a.state == "idle"


def test_partial_stop_halts_before_the_sentence_ends(make):
    a = make(FakeTarget("One"), slow)
    a.submit("press one")
    until(lambda: a.model.prompts)
    a.handle(Event("partial", {"text": "stop"}))
    assert a.target.stopped and a.state == "paused"


def test_steering_replaces_the_plan(make):
    t = FakeTarget("One", "Two")
    a = make(t, slow, click(2), DONE)
    task = a.submit("press one")
    until(lambda: a.model.prompts)
    a.handle(Event("ptt", {"down": True}))
    a.handle(Event("final", {"text": "no, press two instead"}))
    finish(task, "done")
    assert t.did == ["Two"] and "press two instead" in a.model.prompts[-1]


def test_empty_utterance_resumes(make):
    t = FakeTarget("One")
    a = make(t, slow, click(1), DONE)
    task = a.submit("press one")
    until(lambda: a.model.prompts)
    a.handle(Event("ptt", {"down": True}))
    a.handle(Event("final", {"text": ""}))
    finish(task, "done")


def test_takeover_waits_for_the_user_even_if_the_key_is_tapped(make):
    t = FakeTarget("One")
    a = make(t, slow, click(1), DONE)
    task = a.submit("press one")
    until(lambda: a.model.prompts)
    a.handle(Event("takeover", {"why": "mouse"}))
    a.handle(Event("final", {"text": ""}))
    time.sleep(0.2)
    assert a.state == "paused" and not t.did
    a.submit("continue")
    finish(task, "done")
    assert t.did == ["One"] and not task.added


def test_halt_by_the_target_without_an_event_pauses(make):
    t = FakeTarget("One")

    def halted(cancel):
        t.stopped = True
        return click(1)

    a = make(t, halted)
    a.submit("press one")
    until(lambda: a.state == "paused")
    assert not t.did


@pytest.mark.parametrize("answer,did", [("yes", ["Send"]), ("no", [])])
def test_risky_step_needs_a_yes(make, answer, did):
    t = FakeTarget("Send")
    a = make(t, click(1), DONE)
    task = a.submit("send it")
    until(lambda: a.state == "confirming")
    assert t.stopped and not t.did
    a.handle(Event("final", {"text": answer}))
    finish(task, "done" if did else "declined")
    assert t.did == did


def test_silence_is_a_no(make):
    t = FakeTarget("Send")
    finish(make(t, click(1), confirm_timeout=0.1).submit("send it"), "declined")
    assert not t.did


def test_other_words_while_confirming_redirect(make):
    t = FakeTarget("Send", "Save")
    a = make(t, click(1), click(2), DONE)
    task = a.submit("send it")
    until(lambda: a.state == "confirming")
    a.handle(Event("ptt", {"down": True}))
    a.handle(Event("final", {"text": "yes but save it as a draft first"}))
    finish(task, "done")
    assert t.did == ["Save"]


def test_wait_is_not_an_answer(make):
    a = make(FakeTarget("Send"), click(1))
    a.submit("send it")
    until(lambda: a.state == "confirming")
    a.submit("wait")
    time.sleep(0.1)
    assert a.state == "confirming" and not a.target.did


def test_confirmed_button_that_changed_is_not_pressed(make):
    t = FakeTarget("Send")
    a = make(t, click(1), *[DONE] * 6)
    task = a.submit("send it")
    until(lambda: a.state == "confirming")
    t.labels = ["Pay now"]
    a.submit("yes")
    finish(task, "failed")  # nothing was sent, whatever the model says
    assert not t.did


def test_batch_stops_after_a_failed_step(make):
    t = FakeTarget("field date", "Create")
    a = make(t, {"left": "x", "steps": [{"do": "fill", "id": 1, "text": "bad"}, {"do": "click", "id": 2}]})
    a.submit("create it")
    until(lambda: len(a.model.prompts) > 1)
    assert "failed: bad value" in a.model.prompts[1] and "Create" not in t.did


def test_done_after_nothing_happened_is_not_believed(make):
    t = FakeTarget("One")
    t.inert.add("One")
    a = make(t, click(1), DONE, DONE, DONE, DONE)
    finish(a.submit("press one"), "failed")


def test_invented_numbers_are_not_reported(make):
    a = make(FakeTarget("Built in 1874"), {"left": "nothing", "done": "It was built in 1905."},
             {"left": "nothing", "done": "It was built in 1874."})
    assert finish(a.submit("when was it built"), "done").result.endswith("1874.")


def test_useless_element_is_not_offered_again(make):
    t = FakeTarget("One", "Two")
    t.inert.add("One")
    a = make(t, click(1), click(2), DONE)
    seen = []
    real = a.model.decide
    a.model.decide = lambda s, u, schema, **k: seen.append(str(schema)) or real(s, u, schema, **k)
    finish(a.submit("press it"), "done")
    assert "'enum': [1, 2]" in seen[0] and "'enum': [2]" in seen[1]


def test_question_pauses_and_the_answer_continues(make):
    t = FakeTarget("One")
    a = make(t, {"left": "x", "ask": "Which one?"}, click(1), DONE)
    task = a.submit("press it")
    until(lambda: a.state == "paused")
    a.submit("the first one")
    finish(task, "done")
    assert "the first one" in a.model.prompts[1]


def test_circles_end_in_a_question(make):
    a = make(FakeTarget("One"), *[click(1)] * 9)
    a.submit("press one")
    until(lambda: a.state == "paused")
    assert len(a.target.did) == 5


def test_hammering_from_many_threads_never_acts_after_stop(make):
    t = FakeTarget("One")
    a = make(t, *[click(1, 1, 1, 1)] * 50)
    for _ in range(20):
        a.submit("press one")
        ts = [threading.Thread(target=a.handle, args=(Event(k, d),)) for k, d in
              (("ptt", {"down": True}), ("takeover", {}), ("final", {"text": "stop"}))]
        [x.start() for x in ts]
        [x.join() for x in ts]
        a.submit("stop")
        n = len(t.did)
        time.sleep(0.02)
        assert a.state == "idle" and len(t.did) == n


def test_history_says_what_disappeared(make):
    t = FakeTarget("Old photo", "Remove")
    t.press = lambda obs, e: (t._go(e.label), t.labels.remove("Old photo"))
    t.observe = lambda real=t.observe: replace(real(), window="W")
    a = make(t, click(2), DONE)
    task = a.submit("take away the photo")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    finish(task, "done")
    assert "no longer on screen: Old photo" in a.model.prompts[1]


@pytest.mark.parametrize("second,did", [("yes", ["Delete", "Delete"]), ("no", ["Delete"])])
def test_a_second_deletion_is_asked_about_as_such(make, second, did):
    t, said = FakeTarget("Delete", "Other"), []
    a = make(t, click(1), click(1), DONE)
    a.log = said.append
    task = a.submit("delete the photo")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    until(lambda: "again, after" in said[-1])
    a.submit(second)
    finish(task, "done" if second == "yes" else "declined")
    assert t.did == did


def test_doing_nothing_is_not_done(make):
    t = FakeTarget("Lamp")
    a = make(t, DONE, click(1), DONE)
    finish(a.submit("switch the lamp off"), "done")
    assert t.did == ["Lamp"]


def test_the_example_question_is_not_passed_on(make):
    t = FakeTarget("Lamp")
    a = make(t, {"left": "x", "ask": "Which of the two files?"}, click(1), DONE)
    finish(a.submit("switch the lamp off"), "done")
    assert t.did == ["Lamp"]


def test_a_yes_does_not_cover_a_changed_amount(make):
    t, a, task = asking(make, "Pay $40")
    t.labels = ["Pay $4000"]
    a.submit("yes")
    finish(task, "done")
    assert not t.did


@pytest.mark.parametrize("comes_back", [True, False])
def test_a_yes_is_for_the_app_that_was_asked_about(make, comes_back):
    t = FakeTarget("Doc")
    app, real = ["TextEdit"], t.observe
    t.observe = lambda: replace(real(), app=app[0])

    def open_app(name):
        if not comes_back:
            raise ActionError("no")
        app[0] = name

    t.open_app = open_app
    sent = []
    t.key = lambda combo: sent.append((app[0], combo))
    a = make(t, {"left": "x", "steps": [{"do": "key", "text": "cmd+q"}]}, DONE)
    a.submit("quit this")
    until(lambda: a.state == "confirming")
    app[0] = "Terminal"  # where the user types yes
    a.submit("yes")
    until(lambda: len(a.model.prompts) > 1)
    assert sent == ([("TextEdit", "cmd+q")] if comes_back else [])


@pytest.mark.parametrize("why", ["takeover", "wait", "question"])
def test_tapping_the_key_does_not_end_other_pauses(make, why):
    t = FakeTarget("One")
    a = make(t, {"left": "x", "ask": "Which?"} if why == "question" else slow, click(1), DONE)
    a.submit("press one")
    until(lambda: a.model.prompts)
    if why == "takeover":
        a.handle(Event("takeover", {"why": "mouse"}))
    elif why == "wait":
        a.submit("wait")
    until(lambda: a.state == "paused")
    a.handle(Event("ptt", {"down": True}))
    a.handle(Event("final", {"text": ""}))
    time.sleep(0.15)
    assert a.state == "paused" and not t.did


def test_an_interrupted_step_is_remembered(make):
    t = FakeTarget("Send")
    real = t.press

    def press(obs, e):
        real(obs, e)
        a.handle(Event("takeover", {"why": "mouse"}))

    t.press = press
    a = make(t, click(1), click(1), DONE)
    said = []
    a.log = said.append
    a.submit("send the message")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    until(lambda: a.state == "paused")
    a.submit("continue")
    until(lambda: a.state == "confirming")
    assert "it may have happened" in a.model.prompts[1] and "again, after" in said[-1] and t.did == ["Send"]


def test_words_from_before_the_question_do_not_answer_it(make):
    t = FakeTarget("Send")
    go = threading.Event()
    a = make(t, lambda cancel: go.wait(5) and click(1), DONE)
    task = a.submit("finish the job")
    until(lambda: a.model.prompts)
    a.handle(Event("partial", {"text": "okay"}))
    go.set()
    until(lambda: a.state == "confirming")
    a.handle(Event("final", {"text": "okay", "ms": 5}))
    time.sleep(0.1)
    assert a.state == "confirming" and not t.did
    a.handle(Event("partial", {"text": "yes"}))
    a.handle(Event("final", {"text": "yes", "ms": 5}))
    finish(task, "done")
    assert t.did == ["Send"]


def test_pausing_right_after_yes_takes_it_back(make):
    for _ in range(10):
        t, a, task = asking(make, "Send")
        a.handle(Event("final", {"text": "yes"}))
        a.handle(Event("ptt", {"down": True}))
        time.sleep(0.03)
        held = list(t.did)
        time.sleep(0.03)
        assert t.did == held  # nothing starts while the key is held
        a.submit("stop")


def test_time_does_not_run_out_while_the_user_answers(make):
    t, a, task = asking(make, "Send", confirm_timeout=0.2)
    a.handle(Event("ptt", {"down": True}))
    time.sleep(0.4)
    a.handle(Event("final", {"text": "yes"}))
    finish(task, "done")
    assert t.did == ["Send"]


def test_a_late_yes_is_not_a_request(make):
    a = make(FakeTarget("Send"))
    assert a.submit("yes") is None and a.submit("no") is None and not a.model.prompts
    assert a.submit("send it") is not None


def test_a_screen_without_a_window_is_not_a_failure(make):
    t = FakeTarget()

    def no_window(*a):
        raise ActionError("no_window")

    t.shot = no_window
    t.open_app = lambda name: t.labels.append(name)
    a = make(t, {"left": "x", "steps": [{"do": "open_app", "text": "Safari"}]}, DONE)
    finish(a.submit("open Safari"), "done")
    assert t.labels == ["Safari"]


def test_look_judges_what_is_there_after_looking(make):
    from PIL import Image

    from voice_cua.types import Shot

    t = FakeTarget("Loading")
    real = t.observe
    t.observe = lambda: replace(real(), complete=False)
    t.shot = lambda *a: Shot(Image.new("RGB", (80, 20)), (0, 0, 80, 20))
    a = make(t, {"left": "x", "look": "the yellow button", "do": "click"}, DONE)

    def ground(*args, **kw):
        t.labels = ["Buy now"]
        return 0.5, 0.5

    a.model.ground = ground
    a.submit("press the yellow button")
    until(lambda: len(a.model.prompts) > 1)
    assert not t.did and "the screen changed meanwhile" in a.model.prompts[1]


def test_an_unanswered_press_is_not_repeated_blindly(make):
    t = FakeTarget("Send")
    t.press = lambda obs, e: True
    a = make(t, click(1), *[DONE] * 6)
    task = a.submit("send it")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    finish(task, "failed")
    assert "check before trying again" in task.result
    assert "do not repeat it" in a.model.prompts[1] and task.agreed


def test_a_dead_helper_is_reported_when_idle(make):
    a, said = make(FakeTarget()), []
    a.log = said.append
    a.handle(Event("stop", {"why": "helper_exited"}))
    assert "Restart" in said[0]


def test_nothing_builds_on_an_unanswered_press(make):
    t = FakeTarget("New note")
    t.press = lambda obs, e: True
    a = make(t, {"left": "x", "steps": [{"do": "click", "id": 1}, {"do": "key", "text": "cmd+a"}]}, DONE)
    finish(a.submit("make a note"), "done")
    assert not t.did


@pytest.mark.parametrize("text", ["do not disturb", "don't let the screen sleep", "no sound please, mute it"])
def test_requests_that_start_like_a_no(make, text):
    assert make(FakeTarget("One")).submit(text) is not None


def test_a_yes_still_counts_when_the_other_button_is_gone(make):
    rows = ["Ann", "Bob"]

    def observe():
        els = []
        for i, n in enumerate(rows):
            els += [Element(2 * i, "text", n, "", (0, i * 30, 80, 20)),
                    Element(2 * i + 1, "button", "Delete", "", (100, i * 30, 80, 20), pressable=True)]
        return Observation(0, "App", "W", (0, 0, 800, 600), els)

    t = FakeTarget()
    t.observe = observe
    t.press = lambda obs, e: rows.remove(next(x.label for x in obs.elements if x.frame[1] == e.frame[1]))
    a = make(t, click(2), click(2), DONE)
    task = a.submit("delete both Ann and Bob")
    for left in (1, 0):
        until(lambda: a.state == "confirming")
        a.submit("yes")
        until(lambda n=left: len(rows) == n)
    finish(task, "done")


def test_a_clock_in_the_title_does_not_block_looking(make):
    from PIL import Image

    from voice_cua.types import Shot

    t = FakeTarget("Map")
    real, n = t.observe, iter(range(9999))
    t.observe = lambda: replace(real(), complete=False, window=f"Timer 0:{next(n)}")
    t.shot = lambda *a: Shot(Image.new("RGB", (80, 20)), (0, 0, 80, 20))
    t.click = lambda x, y, **k: t._go("click")
    a = make(t, {"left": "x", "look": "the star", "do": "double_click"}, DONE)
    a.model.ground = lambda *args, **kw: (0.5, 0.5)
    finish(a.submit("open the star"), "done")
    assert t.did == ["click"]


def test_added_words_do_not_hide_that_it_was_sent(make):
    t, said = FakeTarget("Send"), []
    a = make(t, click(1), slow, click(1), DONE)
    a.log = said.append
    a.submit("send it to Bob")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    until(lambda: len(a.model.prompts) == 2)
    a.submit("and be quick")
    until(lambda: a.state == "confirming")
    assert "again, after" in said[-1]


def test_stops_at_a_step_nobody_asked_for(make):
    t = FakeTarget("Learn more", "Subscribe")
    a = make(t, click(1), click(2), {"left": "nothing", "done": "The page is open."})
    a.model.uncalled = lambda step: "Subscribe" in step
    task = finish(a.submit("open the information page"), "done")
    assert t.did == ["Learn more"] and task.result == "The page is open."
    assert "left out" in task.history[-1] and "left out" not in a.model.prompts[-1]


def test_stops_in_the_middle_of_a_plan(make):
    t = FakeTarget("Song", "Next")
    t.press = lambda obs, e: (t._go(e.label), t.values.update(Song="playing"))
    a = make(t, click(1, 2), DONE)
    a.model.uncalled = lambda step: "Next" in step
    finish(a.submit("play the song"), "done")
    assert t.did == ["Song"]


def test_the_first_step_is_never_left_out(make):
    t = FakeTarget("One")
    a = make(t, click(1), DONE)
    a.model.uncalled = lambda step: True
    finish(a.submit("press one"), "done")
    assert t.did == ["One"]


def test_a_wrong_idea_does_not_end_the_task(make):
    t = FakeTarget("Department", "Message", "Newsletter")
    a = make(t, click(1), click(2), click(3), DONE)
    a.model.uncalled = lambda step: "Message" in step
    finish(a.submit("set the department and tick the newsletter"), "done")
    assert t.did == ["Department", "Newsletter"]


def test_two_steps_nobody_asked_for_end_the_task(make):
    t = FakeTarget("Learn more", "Subscribe", "Share")
    a = make(t, click(1), click(2), click(3), DONE)
    a.model.uncalled = lambda step: "Learn more" not in step
    finish(a.submit("open the information page"), "done")
    assert t.did == ["Learn more"] and len(a.model.prompts) == 4


def test_what_was_left_out_is_reported(make):
    t = FakeTarget("Learn more", "Subscribe", "Share")
    a = make(t, click(1), click(2), click(3), DONE)
    a.model.uncalled = lambda step: "Learn more" not in step
    task = finish(a.submit("open the information page"), "done")
    assert "I left out" in task.result and "Share" in task.result


def test_a_failed_step_is_not_forgotten_when_another_is_left_out(make):
    t = FakeTarget("Edit", "Save", "Newsletter")
    t.press = lambda obs, e: (t.did.append(e.label), e.label == "Edit" and t._go(e.label))[0]
    a = make(t, click(1), click(2), click(3), *[DONE] * 8)
    a.model.uncalled = lambda step: "Newsletter" in step
    finish(a.submit("edit it and save"), "failed")


def test_a_rejected_claim_is_not_evidence_and_reopens_the_menu(make):
    t = FakeTarget("One", "Bad", "Worse")
    claim = {"left": "nothing", "done": "The total is 4711."}
    a = make(t, click(1), click(2), click(3), claim, claim, DONE)
    a.model.uncalled = lambda step: "One" not in step
    task = finish(a.submit("press one"), "done")
    assert "4711" not in task.result


def test_go_ahead_answers_a_question_about_a_step(make):
    t = FakeTarget("One", "Bad")
    a = make(t, click(1), click(2), {"left": "x", "ask": "Should I press Bad?"}, click(2), DONE)
    a.model.uncalled = lambda step: "Bad" in step
    task = a.submit("press one")
    until(lambda: a.state == "paused")
    a.submit("go ahead")
    finish(task, "done")
    assert t.did == ["One", "Bad"]


def test_a_requested_risky_step_is_asked_about_not_left_out(make):
    t = FakeTarget("Open cart", "Delete item")
    a = make(t, click(1), click(2), DONE)
    a.model.uncalled = lambda step: True
    task = a.submit("open the cart then delete the item")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    finish(task, "done")
    assert t.did == ["Open cart", "Delete item"]


def test_the_first_step_after_a_correction_is_not_left_out(make):
    t = FakeTarget("One", "Other")
    a = make(t, click(1), {"left": "x", "ask": "Is that right?"}, click(2), DONE)
    a.model.uncalled = lambda step: "Other" in step
    task = a.submit("press one")
    until(lambda: a.state == "paused")
    a.submit("no, the other one")
    finish(task, "done")
    assert t.did == ["One", "Other"]


def test_a_question_is_left_to_look_around(make):
    t = FakeTarget("Sort by", "Price")
    a = make(t, click(1), click(2), DONE)
    a.model.uncalled = lambda step: True
    finish(a.submit("what is the most expensive product"), "done")
    assert t.did == ["Sort by", "Price"]


@pytest.mark.parametrize("role,outcome", [("link", "done"), ("button", "failed")])
def test_a_link_to_the_open_page_does_not_spoil_the_report(make, role, outcome):
    t = FakeTarget("Protocols", "Same", role=role)
    t.press = lambda obs, e: (t.did.append(e.label), e.label == "Protocols" and t._go(e.label))[0]
    finish(make(t, click(1), click(2), *[DONE] * 8).submit("go to the protocols page"), outcome)


def test_a_look_that_is_left_out_does_not_allow_blind_keys(make):
    t = FakeTarget("Start")
    t.press = lambda obs, e: (t._go(e.label), setattr(t, "labels", []))
    t.shot = lambda *a: SimpleNamespace(image=None)
    a = make(t, click(1), {"left": "x", "look": "red star", "do": "click"}, *[DONE] * 6)
    a.model.uncalled = lambda step: True
    finish(a.submit("start it"), "done")
    assert '"key"' not in json.dumps(a.model.rules[2])


def test_written_is_not_sent(make):
    t = FakeTarget("field Reply", "Send")
    t.press = lambda obs, e: (t._go(e.label), t.values.clear())[0]
    a = make(t, {"left": "x", "steps": [{"do": "fill", "id": 1, "text": "On my way"}]},
             {"left": "nothing", "done": "I sent it."}, click(2), {"left": "nothing", "done": "I sent it."})
    task = a.submit("reply to Nina saying on my way and send it")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    finish(task, "done")
    assert t.did == ["field Reply=On my way", "Send"]


def test_never_claims_an_unsent_message(make):
    t = FakeTarget("field Reply", "Send")
    a = make(t, {"left": "x", "steps": [{"do": "fill", "id": 1, "text": "On my way"}]},
             *[{"left": "nothing", "done": "I sent it."}] * 6)
    task = finish(a.submit("reply to Nina saying on my way and send it"), "failed")
    assert "could not confirm that it was sent" in task.result


def test_a_forbidden_step_is_not_claimed(make):
    t = FakeTarget("field Reply", "Send")
    a = make(t, {"left": "x", "steps": [{"do": "fill", "id": 1, "text": "Hi"}]},
             {"left": "nothing", "done": "The reply was sent."}, {"left": "nothing", "done": "The reply is written."})
    task = finish(a.submit("write a reply saying hi but do not send it"), "done")
    assert task.result == "The reply is written."


def test_a_step_the_user_did_themselves_counts(make):
    t = FakeTarget("field Reply", "Send")
    a = make(t, {"left": "x", "steps": [{"do": "fill", "id": 1, "text": "Hi"}]}, slow, DONE)
    task = a.submit("reply to Nina saying hi and send it")
    until(lambda: t.did and a.model.prompts[1:])
    a.handle(Event("takeover", {}))
    a.submit("I sent it myself, continue")
    finish(task, "done")
    assert t.did == ["field Reply=Hi"]


def test_only_part_of_it_is_reported(make):
    t = FakeTarget("Delete dog", "Home")
    a = make(t, click(1), *[DONE] * 3)
    task = a.submit("delete two photos")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    finish(task, "done")
    assert "only saw 1 of 2 being deleted" in task.result


def test_a_form_that_refuses_is_not_sent(make):
    t = FakeTarget("Send")
    t.press = lambda obs, e: (t._go(e.label), setattr(t, "labels", ["Send", "Email is required"]))[0]
    a = make(t, click(1), *[DONE] * 6)
    task = a.submit("send the contact form")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    t.role = "text"
    finish(task, "failed")


def test_a_named_control_is_not_left_out(make):
    t = FakeTarget("Desktop alerts", "Email alerts")
    a = make(t, click(1), click(2), click(2), DONE)
    a.model.uncalled = lambda step: True
    finish(a.submit("turn off email alerts and turn on desktop alerts"), "done")
    assert t.did == ["Desktop alerts", "Email alerts"]  # once each


def switches(*labels):
    """A settings page with switches and a Save button, which remembers what was on when it was saved."""
    t = FakeTarget(*labels, "Save")
    t.on, t.saved = {x: False for x in labels}, []

    def observe():
        els = [Element(i, "checkbox" if n in t.on else "button", n, "checked" if t.on.get(n) else "not checked"
                       if n in t.on else "", (0, i * 30, 80, 20), pressable=True) for i, n in enumerate(t.labels)]
        return Observation(t.tick, "App", "Settings", (0, 0, 800, 600), els + [
            Element(9, "text", f"Saved {len(t.saved)}" if t.saved else "Edit", "", (0, 300, 80, 20))])

    def press(obs, e):
        t._go(e.label)
        if e.label in t.on:
            t.on[e.label] = not t.on[e.label]
        else:
            t.saved.append(dict(t.on))

    t.observe, t.press = observe, press
    return t


ALERTS = "turn on email alerts, turn on desktop alerts, then save"


def test_a_skipped_switch_is_caught_before_saving(make):
    t = switches("Email alerts", "Desktop alerts")
    a = make(t, click(2), click(3), click(1), click(3), DONE)
    finish(a.submit(ALERTS), "done")
    assert t.did == ["Desktop alerts", "Email alerts", "Save"] and all(t.saved[-1].values())


def test_a_switch_that_is_already_right_is_mentioned_once(make):
    t = switches("Email alerts", "Desktop alerts")
    t.on["Email alerts"] = True
    a = make(t, click(2), click(3), click(3), DONE)
    finish(a.submit(ALERTS), "done")
    assert t.did == ["Desktop alerts", "Save"]


def test_a_change_after_saving_is_saved_again(make):
    t = switches("Email alerts", "Desktop alerts")
    a = make(t, click(2), click(3), click(3), click(1), DONE, click(3), DONE)
    finish(a.submit(ALERTS), "done")
    assert t.did == ["Desktop alerts", "Save", "Email alerts", "Save"] and all(t.saved[-1].values())


def test_other_switches_are_not_mentioned(make):
    t = switches("Email alerts", "Sounds")
    finish(make(t, click(1), click(3), DONE).submit("turn on email alerts and save"), "done")
    assert t.did == ["Email alerts", "Save"]


def slots():
    """A list of times, where taking another one replaces the first and nothing says "booked" in known words."""
    t = FakeTarget("Reserve 5:10", "Reserve 5:20", "Reserve 5:30")
    t.mine = None

    def observe():
        els = [Element(i, "button", n, "", (0, i * 30, 80, 20), pressable=True) for i, n in enumerate(t.labels)
               if n != t.mine]
        said = [Element(9, "text", f"{t.mine[8:]} is yours", "", (0, 300, 80, 20))] if t.mine else []
        return Observation(t.tick, "App", "Evening", (0, 0, 800, 600), els + said)

    def press(obs, e):
        t._go(e.label)
        t.mine = e.label

    t.observe, t.press = observe, press
    return t


def test_an_unclear_booking_is_not_made_twice(make):
    t = slots()
    a = make(t, click(2), DONE, click(1), click(2), DONE)
    task = a.submit("book the 5:20 slot")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    finish(task, "failed")
    assert t.did == ["Reserve 5:20"] and 'pressed "Reserve 5:20"' in task.result and "check" in task.result


def test_another_of_the_same_kind_is_asked_about_as_a_repeat(make):
    t = slots()
    lines = []
    a = make(t, click(2), click(1), DONE)
    a.log = lines.append
    task = a.submit("book the 5:20 slot")
    until(lambda: a.state == "confirming")
    a.submit("yes")
    until(lambda: a.state == "confirming" and t.did)
    assert any(" again, after " in x for x in lines)
    a.submit("no")
    finish(task, "declined")
    assert t.did == ["Reserve 5:20"]


def test_a_second_question_on_the_page_is_still_answered(make):
    t = FakeTarget("Retract")

    def press(obs, e):
        t._go(e.label)
        t.labels = {"Retract": ["Leave it", "Cancel", "Retract for everyone"]}.get(e.label, ["Home"])

    t.press = press
    a = make(t, click(1), DONE, click(3), *[DONE] * 4)
    task = a.submit("delete my message")
    for n in (0, 1):
        until(lambda n=n: a.state == "confirming" and len(t.did) == n)
        a.submit("yes")
    finish(task, "failed")  # it was done, but nothing on screen says so
    assert t.did == ["Retract", "Retract for everyone"] and "Retract for everyone" in task.result


def test_a_form_that_was_not_accepted_can_be_sent_after_a_change(make):
    t = FakeTarget("field Words", "field Name", "Publish")
    t.ok = False

    def observe():
        els = [Element(i, "textfield" if n.startswith("field") else "button", n, t.values.get(n, ""), (0, i * 30, 80, 20),
                       pressable=not n.startswith("field"), editable=n.startswith("field")) for i, n in enumerate(t.labels)]
        said = "Your review was published." if t.ok else "It needs a name and a few words." if "Publish" in t.did else "Hi"
        return Observation(t.tick, "App", "Reviews", (0, 0, 800, 600), els + [Element(9, "text", said, "", (0, 300, 9, 9))])

    def press(obs, e):
        t._go(e.label)
        if len(t.values) == 2:
            t.ok = True
            t.values.clear()

    t.observe, t.press = observe, press

    def fill(i, text):
        return {"left": "x", "steps": [{"do": "fill", "id": i, "text": text}]}

    a = make(t, fill(1, "lovely"), click(3), fill(2, "Robin"), click(3), DONE)
    task = a.submit("publish a review saying lovely")
    for n in (1, 2):
        until(lambda n=n: a.state == "confirming" and t.did.count("Publish") == n - 1)
        a.submit("yes")
    finish(task, "done")
    assert t.did.count("Publish") == 2 and t.ok


def test_pressing_a_finished_save_again_does_not_block_the_report(make):
    t = FakeTarget("Roadworks", "Save", role="button")
    real = t.press
    t.press = lambda obs, e: t.did.append(e.label) if e.label in t.did else real(obs, e)
    a = make(t, click(1), click(2), click(2), DONE)
    finish(a.submit("turn on roadworks and save"), "done")


def pages(**screens):
    """An app in which each button leads to a screen: {"Checkout": ["field Address", "Continue"]}."""
    t = FakeTarget(*screens.pop("start"))
    t.role = "button"
    real = t.observe

    def observe():
        o = real()
        for i, e in enumerate(o.elements):
            if e.label.startswith("say "):
                o.elements[i] = Element(i, "text", e.label[4:], "", e.frame)
        return o

    def press(obs, e):
        t._go(e.label)
        if e.label in screens["go"]:
            t.labels = screens["go"][e.label]
            t.values = {}

    t.observe, t.press = observe, press
    return t


def fill(i, text="hello"):
    return {"left": "x", "steps": [{"do": "fill", "id": i, "text": text}]}


def run_with_yes(a, request):
    task = a.submit(request)
    end = time.monotonic() + 10
    while not task.finished.wait(0.01):
        assert time.monotonic() < end, "did not finish"
        if a.state == "confirming" and a._answer is None:
            a.submit("yes")
    return task


FLOWS = {
    # a detour through a page with an unknown name
    "email sam hello": (dict(start=["Pigeonholes"], go={"Pigeonholes": ["Compose"], "Compose": ["field Body", "Send"],
                                                    "Send": ["say Message sent", "Compose"]}),
                        [click(1), DONE, click(1), fill(1), click(2), DONE], "Send"),
    # a form behind a button that asks
    "send a message saying hi": (dict(start=["Contact"], go={"Contact": ["field Name", "field Note", "Cancel", "Submit"],
                                                              "Submit": ["say Message sent"]}),
                                 [click(1), fill(1), DONE, fill(2), click(4), DONE], "Submit"),
    "buy the lamp": (dict(start=["Checkout"], go={"Checkout": ["field Address", "Continue"], "Continue": ["Place order"],
                                                  "Place order": ["say Order placed"]}),
                     [click(1), DONE, fill(1), click(2), click(1), DONE], "Place order"),
    # a cookie banner is not the step that was asked for
    "email sam a hello": (dict(start=["Accept all cookies"], go={"Accept all cookies": ["Compose"], "Compose": [
        "field To", "field Body", "Send"], "Send": ["say Message sent"]}),
        [click(1), click(1), fill(1), DONE, fill(2), click(3), DONE], "Send"),
    # a page that loads slowly
    "send a message saying hey": (dict(start=["Contact"], go={"Contact": ["say Loading", "More"], "More": [
        "field Name", "Submit"], "Submit": ["say Message sent"]}),
        [click(1), click(2), fill(1), DONE, click(2), DONE], "Submit"),
    # an offer beside the success
    "book a room": (dict(start=["Book now"], go={"Book now": ["say Booking confirmed", "No thanks", "Add insurance"]}),
                    [click(1), DONE], "Book now"),
    # success, with new buttons beside it
    "book the room": (dict(start=["Book now"], go={"Book now": ["say Booking confirmed", "Close", "Track booking",
                                                                 "Invite friends"]}),
                      [click(1), DONE], "Book now"),
}


@pytest.mark.parametrize("request_", FLOWS)
def test_an_early_done_does_not_end_a_longer_task(make, request_):
    screens, replies, last = FLOWS[request_]
    t = pages(**screens)
    task = run_with_yes(make(t, *replies), request_)
    assert task.outcome == "done" and t.did[-1] == last, (task.outcome, task.result, t.did, task.history)


def test_the_second_half_is_done_and_the_unclear_first_half_reported(make):
    t = pages(start=["Reserve 5:20", "Compose"], go={
        "Reserve 5:20": ["say 5:20 is yours", "Compose"], "Compose": ["field Body", "Send"],
        "Send": ["say Message sent", "Compose"]})
    a = make(t, click(1), DONE, click(2), fill(1), click(2), DONE)
    task = run_with_yes(a, "book the 5:20 slot and email Sam")
    assert t.did == ["Reserve 5:20", "Compose", "field Body=hello", "Send"], t.did
    assert task.outcome == "failed" and "Reserve 5:20" in task.result and "sent" not in task.result


def test_a_setting_that_saves_itself_is_saved(make):
    t = switches("Dark mode")
    real, press = t.observe, t.press
    t.press = lambda obs, e: (press(obs, e), t.saved.append(1))
    t.observe = lambda: replace(real(), elements=[*real().elements[:-1], Element(
        9, "text", "Changes saved" if t.saved else "Edit", "", (0, 300, 80, 20))])
    finish(make(t, click(1), *[DONE] * 5).submit("turn on dark mode and save"), "done")


@pytest.mark.parametrize("request_,label", [("mark the Acme invoice as paid", None), ("add two lamps to the cart", "Add to cart")])
def test_a_repeat_that_did_nothing_is_no_proof(make, request_, label):
    t = FakeTarget(label or "Invoices")
    real = t.press
    t.press = lambda obs, e: t.did.append(e.label) if t.did else real(obs, e)
    t.scroll = lambda d, x=None, y=None: t.did.append(d) if t.did else t._go(d)
    step = click(1) if label else {"left": "x", "steps": [{"do": "scroll", "text": "down"}]}
    finish(make(t, step, step, *[DONE] * 8).submit(request_), "failed")


def test_an_accepted_form_that_stays_is_not_called_rejected(make):
    t = pages(start=["field Text", "Submit"], go={"Submit": ["field Text", "Submit", "say Case number 4471"]})
    press = t.press
    t.press = lambda obs, e: (lambda kept: (press(obs, e), t.values.update(kept)))(dict(t.values))
    task = run_with_yes(make(t, fill(1), click(2), DONE), "submit the complaint")
    assert t.did.count("Submit") == 1 and "not accepted" not in " ".join(task.history)
    assert task.outcome == "failed" and 'pressed "Submit"' in task.result


def test_an_empty_form_was_not_sent(make):
    t = pages(start=["field Note", "Submit"], go={"Submit": ["field Note", "Submit", "say The note is blank"]})
    task = run_with_yes(make(t, click(2), *[DONE] * 5), "send the note")
    assert task.outcome == "failed", task.history


@pytest.mark.parametrize("request_,button,after", [
    ("play slow river", "Slow River", ["say Playing Slow River", "Not now", "Try Premium"]),
    ("reply to Sam saying ok but don't send it", "Reply", ["field Body", "Cancel", "Send"])])
def test_an_offer_or_a_new_form_is_no_open_question(make, request_, button, after):
    t = pages(start=[button], go={button: after})
    finish(make(t, click(1), *([fill(1)] if "field Body" in after else []), DONE, DONE).submit(request_), "done")
    assert "Send" not in t.did


def test_late_proof_counts(make):
    t = pages(start=["Reserve 5:20"], go={"Reserve 5:20": ["say Please hold on"]})
    t.scroll = lambda d, x=None, y=None: (t._go(d), setattr(t, "labels", ["say Your table is booked"]))
    a = make(t, click(1), {"left": "x", "steps": [{"do": "scroll", "text": "down"}]}, DONE)
    task = run_with_yes(a, "book the 5:20 slot")
    assert task.outcome == "done", (task.result, task.history)


def test_a_declined_payment_is_not_an_order(make):
    t = pages(start=["Place order"], go={"Place order": ["say Your card was declined", "say Order number 88121", "Help"]})
    task = run_with_yes(make(t, click(1), *[DONE] * 6), "buy the lamp")
    assert task.outcome == "failed"


def test_answering_the_page_is_not_a_repeat(make):
    t = pages(start=["Retract"], go={"Retract": ["say Sure?", "Go back", "Retract for everyone"],
                                      "Retract for everyone": ["say Message deleted"]})
    lines = []
    a = make(t, click(1), click(3), DONE)
    a.log = lines.append
    task = run_with_yes(a, "delete my message")
    assert task.outcome == "done" and t.did == ["Retract", "Retract for everyone"], task.history
    assert not any(" again, after " in x for x in lines)


def form(*buttons, kept=()):
    t = pages(start=["field Servings", *buttons], go={b: ["say Remembered"] for b in kept})
    return t


def test_a_changed_setting_is_kept(make):
    t = form("Done", kept=["Done"])
    a = make(t, fill(1, "6"), DONE, click(2), DONE)
    a.model.uncalled = lambda step: True  # the stop check does not stand in the way
    task = a.submit("make my usual servings six")
    until(lambda: a.state == "confirming")  # nobody knows what "Done" does here
    a.submit("yes")
    finish(task, "done")
    assert t.did == ["field Servings=6", "Done"]


def test_a_setting_that_was_not_kept_is_reported(make):
    task = make(form("Done"), fill(1, "6"), *[DONE] * 3).submit("make my usual servings six")
    finish(task, "done")
    assert 'did not press "Done"' in task.result


@pytest.mark.parametrize("request_,button", [
    ("put six as my servings but don't save it", "Save"), ("change my servings to six, I will save it myself", "Save"),
    ("put six as my servings and let me check it first", "Save"), ("put six as my servings and stop there", "Save"),
    ("put six as my servings but don't click anything after that", "Done"), ("open the form and put six as my servings", "Submit form")])
def test_a_form_is_left_alone_when_nobody_asked_to_keep_it(make, request_, button):
    t = form(button)
    task = make(t, fill(1, "6"), {"left": "nothing", "done": "I filled in 6."}).submit(request_)
    finish(task, "done")
    assert t.did == ["field Servings=6"] and "did not press" not in task.result


def test_opening_pages_removes_nothing(make):
    t = pages(start=["Saved"], go={"Saved": ["Plum cake", "Bin it: Plum cake"], "Plum cake": ["Saved"],
                                   "Bin it: Plum cake": ["say Plum cake is no longer saved."]})
    real = t.observe

    def observe():
        o = real()
        for e in o.elements:
            e.role = "link" if e.label in ("Saved", "Plum cake") else e.role
        return o

    t.observe = observe
    claim = {"left": "nothing", "done": "The plum cake has been removed."}
    a = make(t, click(1), click(1), claim, click(1), click(2), claim)
    a.model.uncalled = lambda step: "Saved" in step  # going back is allowed after the claim was refused
    task = run_with_yes(a, "take the plum cake out of my saved recipes")
    assert task.outcome == "done" and t.did[-1] == "Bin it: Plum cake", (task.result, task.history)


def test_a_change_that_no_word_list_knows_is_not_believed_after_only_opening_pages(make):
    t = pages(start=["Garage"], go={"Garage": ["Bike", "Swap"]})
    t.role = "link"
    claim = {"left": "nothing", "done": "The bike has been moved to the shed."}
    task = run_with_yes(make(t, click(1), *[claim] * 5), "move the bike to the shed")
    assert task.outcome == "failed" and t.did == ["Garage"]


def test_save_needs_no_question_but_add_has_already_kept_it(make):
    t = form("Save", kept=["Save"])
    finish(make(t, fill(1, "6"), DONE, click(2), DONE).submit("make my usual servings six"), "done")
    assert t.did[-1] == "Save"
    t = pages(start=["field New task", "Add", "Done"], go={"Add": ["field New task", "Add", "Done", "say Call mum"]})
    finish(make(t, fill(1, "call mum"), click(2), DONE).submit("add call mum to my tasks"), "done")
    assert t.did[-1] == "Add"


def test_typed_text_counts_as_a_change(make):
    t = form("Done")
    real = t.observe
    t.observe = lambda: (lambda o: (setattr(o.elements[0], "focused", True), o)[1])(real())
    a = make(t, {"left": "x", "steps": [{"do": "type", "text": "6"}]}, *[DONE] * 3)
    task = a.submit("make my usual servings six")
    finish(task, "done")
    assert 'did not press "Done"' in task.result


def test_success_beside_no_payment_required(make):
    t = pages(start=["Book now"], go={"Book now": ["say Booking confirmed", "say No payment required today", "Book now"]})
    task = run_with_yes(make(t, click(1), DONE, DONE), "book the room")
    assert task.outcome == "done" and t.did == ["Book now"], task.history


def test_no_longer_in_stock_is_not_removed(make):
    t = pages(start=["Lamp"], go={"Lamp": ["say No longer in stock", "Remove"]})
    t.role = "link"
    assert run_with_yes(make(t, click(1), *[DONE] * 6), "remove the lamp from my basket").outcome == "failed"


@pytest.mark.parametrize("request_,report", [
    ("tell me my order status", "Your order has been shipped."), ("has my order been shipped", "Yes, it has been shipped."),
    ("read me the update about the office move", "The move has been delayed."),
    ("turn on email alerts", "Email alerts have already been turned on.")])
def test_correct_answers_after_only_looking(make, request_, report):
    t = pages(start=["Page"], go={"Page": ["say Hello", "Not now", "Try Premium"]})
    t.role = "link"
    finish(make(t, click(1), {"left": "nothing", "done": report}).submit(request_), "done")


@pytest.mark.parametrize("report", ["It has been cancelled.", "The class was cancelled.", "Cancelled the spin class."])
def test_cancelling_takes_more_than_opening_the_calendar(make, report):
    t = pages(start=["Calendar"], go={"Calendar": ["Spin class"]})
    finish(make(t, click(1), *[{"left": "nothing", "done": report}] * 5).submit("cancel my spin class"), "failed")


@pytest.mark.parametrize("here,went", [("Send", ["To Priya"]), ("Print", ["To Priya", "To Osei"])])
def test_other_links_are_only_tried_while_the_step_is_not_on_this_page(make, here, went):
    t = FakeTarget("To Priya", "To Osei", role="link")

    def observe():
        obs = FakeTarget.observe(t)
        return replace(obs, elements=[*obs.elements, Element(9, "button", here, "", (0, 300, 80, 20), pressable=True)])

    t.observe = observe
    a = make(t, click(1), click(2), {"left": "x", "ask": "Which one?"})
    a.model.uncalled = lambda step: "Osei" in step
    a.submit("open my draft to Priya and send it")
    until(lambda: a.state != "thinking" and len(a.model.prompts) >= 3)
    assert t.did == went


INVOICE = {"start": ["Email to client", "Mark as paid"], "go": {
    "Email to client": ["say Emailed to Harbour Cafe", "Send a reminder", "Mark as paid"],
    "Send a reminder": ["say Reminder went out", "Send a reminder"]}}


@pytest.mark.parametrize("replies", [(DONE, click(2), DONE), (click(2), DONE)])
def test_nothing_more_is_sent_while_the_first_result_is_unclear(make, replies):
    t = pages(**INVOICE)
    task = run_with_yes(make(t, click(1), *replies), "send the draft invoice to Harbour Cafe")
    assert t.did == ["Email to client"] and task.outcome == "failed", (t.did, task.outcome, task.history)
    assert 'I pressed "Email to client"' in task.result and "Please check" in task.result


def test_a_preview_is_still_sent(make):
    t = pages(start=["Email to client"], go={"Email to client": ["say Preview", "Send"], "Send": ["say Message sent"]})
    task = run_with_yes(make(t, click(1), DONE, click(2), DONE), "send the draft invoice to Harbour Cafe")
    assert t.did == ["Email to client", "Send"] and task.outcome == "done", (t.did, task.result, task.history)


def party(most=20, stays=False):
    """A counter for people that starts at two, then a last page, or the same page as at the start if it `stays`."""
    t = FakeTarget()
    t.n, t.booked = 2, None

    def observe():
        names = ["Your table is reserved."] * (t.booked is not None)
        if stays or not names:
            names = ["How many people?", "Fewer", str(t.n), "More", "Next", *names]
        els = [Element(i, "button" if n in ("Fewer", "More", "Next") else "text", n, "", (i * 60, 40, 50, 20),
                       pressable=n in ("Fewer", "More", "Next")) for i, n in enumerate(names)]
        return Observation(t.tick, "App", "Book", (0, 0, 800, 600), els)

    def press(obs, e):
        t._go(e.label)
        t.n = min(most, t.n + {"More": 1, "Fewer": -1}.get(e.label, 0))
        if e.label == "Next":
            t.booked, t.n = t.n, 2

    t.observe, t.press = observe, press
    return t


@pytest.mark.parametrize("request_,count,replies", [
    ("book a table for four", 4, [click(4, 5), click(5), click(4), click(5)]),
    ("book a table for two", 2, [click(4, 5), click(5)]), ("book a table for one", 1, [click(5), click(2), click(5)])])
def test_a_table_is_booked_for_the_number_asked_for(make, request_, count, replies):
    t = party()
    a = make(t, *replies, DONE)
    a.model.uncalled = lambda step: "More" in step  # the counter is right to press, whatever the model thinks
    task = run_with_yes(a, request_)
    assert t.booked == count and task.outcome == "done", (t.did, task.result, task.history)


def test_nothing_is_booked_when_the_number_cannot_be_set(make):
    t = party(most=3)
    task = run_with_yes(make(t, click(4), *[click(5)] * 9), "book a table for four")
    assert t.booked is None and task.outcome == "failed" and "number of people to 4" in task.result


def test_a_held_back_button_is_no_longer_offered(make):
    t = party()
    a = make(t, click(5), click(4), click(4), click(5), DONE)
    run_with_yes(a, "book a table for four")
    offered = [json.dumps(r) for r in a.model.rules]
    assert '"enum": [2, 4, 5]' in offered[0] and '"enum": [4]' in offered[1], offered[:2]
    assert t.booked == 4


def test_a_counter_far_away_is_set_without_giving_up(make):
    t = party()
    task = run_with_yes(make(t, click(5), *[click(4)] * 6, click(5), DONE), "book a table for eight")
    assert t.booked == 8 and task.outcome == "done", (t.did, task.result)


def test_a_counter_that_starts_again_does_not_undo_the_booking(make):
    t = party(stays=True)
    task = run_with_yes(make(t, click(5), click(4), click(4), click(5), *[DONE] * 4), "book a table for four")
    assert t.did.count("Next") == 1 and t.booked == 4 and task.outcome == "done", (t.did, task.result, task.history)


def test_a_correction_halfway_is_followed(make):
    t = party()

    def corrected(cancel):
        threading.Timer(0.05, a.submit, ["no, five"]).start()
        return slow(cancel)

    a = make(t, click(4), click(4), corrected, click(4), click(5), DONE)
    run_with_yes(a, "book a table for four")
    assert t.booked == 5, t.did


def test_pointing_at_the_button_waits_too(make):
    t = party()
    see = t.observe
    t.observe = lambda: replace(see(), complete=False)
    t.shot = lambda *a: SimpleNamespace(image=None, frame=(0, 0, 100, 100))
    a = make(t, {"left": "x", "look": "blue button on the right", "do": "click"}, click(4), click(4), click(5), DONE)
    a.model.ground = lambda *a, **k: (2.65, 0.5)
    run_with_yes(a, "book a table for four")
    assert t.booked == 4, t.did


@pytest.mark.parametrize("label", ["Book a table", "Reserve a table", "Agree and continue", "Confirm location"])
def test_agreeing_to_an_opening_button_does_not_switch_the_check_off(make, label):
    t = party()
    see, press, first = t.observe, t.press, [True]

    def observe():
        if first:
            return Observation(t.tick, "App", "Welcome", (0, 0, 800, 600), [Element(0, "button", label, pressable=True)])
        return see()

    t.observe = observe
    t.press = lambda obs, e: (first.clear(), t._go(e.label)) if first else press(obs, e)
    run_with_yes(make(t, click(1), click(5), click(4), click(4), click(5), DONE), "book a table for four")
    assert t.booked == 4, t.did


def seats(go, start):
    """Pages with a counter that keeps its number: "#" is where [Fewer] n [More] goes."""
    t = FakeTarget()
    t.n, t.page, t.booked = 2, start, []

    def observe():
        names = [x for n in t.page for x in (["Guests", "Fewer", str(t.n), "More"] if n == "#" else [n])]
        text = [n in ("Guests", str(t.n)) or n.startswith("say ") for n in names]
        return Observation(t.tick, "App", "Book", (0, 0, 800, 600), [
            Element(i, "text" if s else "button", n.removeprefix("say "), "",
                    (i * 60, 40 if n in ("Guests", "Fewer", str(t.n), "More") else 100, 50, 20), pressable=not s)
            for i, (n, s) in enumerate(zip(names, text, strict=True))])

    def press(obs, e):
        t._go(e.label)
        t.n += {"More": 1, "Fewer": -1}.get(e.label, 0)
        if e.label in go:
            books, t.page, reset = go[e.label]
            t.booked += [t.n] * books
            t.n = 2 if reset else t.n

    t.observe, t.press = observe, press
    return t


def test_an_agreed_choice_on_the_way_does_not_end_the_check(make):
    t = seats({"Book table": (1, ["say Your table is booked"], 0)}, ["#", "Terrace", "Book table"])
    run_with_yes(make(t, click(4), click(4), click(5), click(4), click(6), DONE), "book a table for four on the terrace")
    assert t.booked == [4], t.did


def test_a_refused_booking_is_made_again_for_the_right_number(make):
    sorry = ["#", "say Error: that time is no longer available. Please try again.", "Book table"]
    t = seats({"Book table": (0, sorry, 1)}, ["#", "Book table"])
    a = make(t, click(4), click(4), click(5), click(6), DONE)
    run_with_yes(a, "book a table for four")
    assert t.did.count("Book table") == 1 and any("set to 2 people" in p for p in a.model.prompts), t.did


def test_a_counter_on_the_last_page_does_not_undo_the_booking(make):
    t = seats({"4 people": (0, ["say Table for 4", "Book table"], 0),
               "Book table": (1, ["say Your table is booked", "#", "Find a table"], 0)}, ["2 people", "4 people"])
    task = run_with_yes(make(t, click(2), click(2), *[DONE] * 4), "book a table for four")
    assert len(t.booked) == 1 and task.outcome == "done", (t.did, task.result, task.history)


@pytest.mark.parametrize("says", ["Booked! Table for 4", "Booking successful", "Thank you, see you on Friday", "All done"])
def test_any_confirmation_ends_the_check_without_a_second_booking(make, says):
    t = seats({"Book table": (1, [f"say {says}", "#", "Book table"], 1)}, ["#", "Book table"])
    a = make(t, click(4), click(4), click(5), *[DONE] * 5)
    task = run_with_yes(a, "book a table for four")
    assert t.booked == [4] and not any("set to 2 people, but" in h for h in task.history), task.history


def test_a_later_time_is_not_a_number_of_people(make):
    t = seats({"Reserve 8:00 PM": (1, ["say Your table is booked"], 0)}, ["#", "Reserve 7:00 PM", "Reserve 8:00 PM"])

    def corrected(cancel):
        threading.Timer(0.05, a.submit, ["make it eight"]).start()
        return slow(cancel)

    a = make(t, click(4), click(4), corrected, click(6), DONE)
    run_with_yes(a, "book a table for four")
    assert t.booked == [4], t.did


def test_yes_to_another_number_is_followed(make):
    t = seats({"Book table": (1, ["say Your table is booked"], 0)}, ["#", "Book table"])
    ask = {"left": "x", "ask": "The largest table is for 3. Shall I book for 3?"}
    a = make(t, click(4), ask, click(5), DONE)
    task = a.submit("book a table for four")
    until(lambda: a.state == "paused")
    a.submit("yes")
    until(lambda: a.state == "confirming" or t.booked)
    if not t.booked:
        a.submit("yes")
    finish(task, "done")
    assert t.booked == [3], t.did


def test_a_number_set_by_hand_is_kept(make):
    t = seats({"Next": (1, ["say Your table is booked"], 0)}, ["#", "Next"])
    a = make(t, click(4), slow, click(5), DONE)
    task = a.submit("book a table for four")
    until(lambda: len(a.model.prompts) == 2)
    a.handle(Event("takeover", {"why": "mouse"}))
    until(lambda: a.state == "paused")
    t.n = 5
    a.submit("continue")
    until(lambda: a.state == "confirming" or t.booked)
    if not t.booked:
        a.submit("yes")
    finish(task, "done")
    assert t.booked == [5], t.did


def test_the_rest_of_the_request_goes_on_after_a_booking(make):
    after = ["#", "say Thank you for your reservation!", "Add to calendar"]
    t = seats({"Book table": (1, after, 1)}, ["#", "Book table"])
    run_with_yes(make(t, click(4), click(4), click(5), click(6), *[DONE] * 5),
                 "book a table for four and add it to my calendar")
    assert t.did == ["More", "More", "Book table", "Add to calendar"] and t.booked == [4]


def test_the_number_can_be_a_button_of_its_own(make):
    t = seats({"4": (0, ["#", "say Table for 4", "Reserve"], 0), "Reserve": (1, ["say Your table is booked"], 0)},
              ["#", "4", "Reserve"])
    run_with_yes(make(t, click(5), click(6), DONE), "book a table for four")
    assert t.did == ["4", "Reserve"]


def test_a_button_that_does_not_count_ends_in_a_question(make):
    t = seats({}, ["#", "Book table"])
    see, press = t.observe, t.press
    t.observe = lambda: replace(see(), elements=[*see().elements, Element(9, "text", f"Session ends in {99 - t.tick} s")])
    t.press = lambda obs, e: press(obs, replace(e, label="inert"))
    a = make(t, *[click(4)] * 20)
    a.submit("book a table for four")
    until(lambda: a.state == "paused")
    assert len(t.did) < 14


BOOKED = {"left": "nothing", "done": "The table for six is now booked."}


def last_page():
    return pages(start=["Next"], go={"Next": ["say Any requests?", "field Requests", "Finish"],
                                     "Finish": ["say Your table is reserved."]})


@pytest.mark.parametrize("request_", ["I need a table for six", "we'd like a table for six", "table for six please"])
def test_needing_a_table_is_not_done_before_it_is_booked(make, request_):
    t = last_page()
    a = make(t, click(1), BOOKED, click(3), BOOKED)
    a.model.uncalled = lambda step: "Finish" in step or "Requests" in step  # it has to be pressed all the same
    task = run_with_yes(a, request_)
    assert t.did == ["Next", "Finish"] and task.outcome == "done", (t.did, task.result, task.history)


def test_a_booking_in_other_words_is_not_called_unmentioned(make):
    t = pages(start=["Book table"], go={"Book table": ["say Your table is booked"]})
    a = make(t, click(1), BOOKED)
    said = []
    a.log = said.append
    run_with_yes(a, "I need a table for six")
    assert t.did == ["Book table"] and not any("did not mention" in x for x in said), said


def test_booked_is_not_believed_when_the_request_was_not_understood(make):
    t = last_page()
    task = run_with_yes(make(t, click(1), *[BOOKED] * 6), "find us a table for six")
    assert t.did == ["Next"] and task.outcome == "failed" and "anything was booked" in task.result, task.result


def test_booked_is_believed_after_a_step_the_user_agreed_to(make):
    t = pages(start=["Reserve 5:20"], go={"Reserve 5:20": ["say 5:20 is yours"]})
    task = run_with_yes(make(t, click(1), BOOKED), "find us a table for six")
    assert t.did == ["Reserve 5:20"] and task.outcome == "done", (task.result, task.history)


@pytest.mark.parametrize("first", ["Check availability", "Terrace", "6 people", "Use my location"])
def test_a_yes_to_another_step_does_not_make_booked_true(make, first):
    t = pages(start=[first], go={first: ["say Any requests?", "field Requests", "Finish"]})
    task = run_with_yes(make(t, click(1), *[BOOKED] * 6), "find us a table for six")
    assert t.did == [first] and task.outcome == "failed", (task.result, task.history)


def test_a_meeting_may_be_called_booked(make):
    t = pages(start=["New event"], go={"New event": ["field Title", "Save"], "Save": ["say Friday", "Meeting"]})
    replies = [click(1), fill(1), click(2), {"left": "x", "done": "The meeting with Anna is booked for tomorrow."}]
    assert run_with_yes(make(t, *replies), "schedule a meeting with Anna tomorrow").outcome == "done"


def test_saying_the_need_again_does_not_book_twice(make):
    t = pages(start=["Book table"], go={"Book table": ["say Your table is booked", "Book table", "Close"]})
    ask = {"left": "x", "ask": "Anything else?"}
    a = make(t, click(1), ask, *[BOOKED] * 5)
    task = a.submit("I need a table for six")
    end = time.monotonic() + 10
    while not task.finished.wait(0.01) and time.monotonic() < end:
        if a.state == "confirming" and a._answer is None:
            a.submit("yes")
        elif a.state == "paused":
            a.submit("we need a table by the window")
    assert t.did == ["Book table"] and task.outcome == "done", (t.did, task.result, task.history)


def test_what_is_left_out_twice_is_not_offered_again(make):
    t = last_page()
    t.labels = ["field Name", "Next"]
    a = make(t, fill(1), click(2), *[click(2), BOOKED] * 2, click(3), BOOKED)
    a.model.uncalled = lambda step: "Requests" in step
    task = run_with_yes(a, "I need a table for six")
    assert t.did[1:] == ["Next", "Finish"] and task.outcome == "done", (t.did, task.result, task.history)
    first, second = json.dumps(a.model.rules[4]), json.dumps(a.model.rules[6])  # after each refused "done"
    assert '"enum": [2, 3]' in first and '"enum": [2, 3]' not in second and '"enum": [3]' in second


def test_no_tables_left_is_an_answer(make):
    t = pages(start=["Search"], go={"Search": ["say No tables left tonight"]})
    replies = [click(1), {"left": "x", "done": "There are no tables left tonight."}]
    assert run_with_yes(make(t, *replies), "can we get a table for six tonight").outcome == "done"
    t = pages(start=["Accept all cookies"], go={"Accept all cookies": ["Check availability"],
                                                "Check availability": ["say Sorry"]})
    replies = [click(1), click(1), {"left": "x", "done": "There is no availability tonight."}]
    assert run_with_yes(make(t, *replies), "can we get a table for six tonight").outcome == "done"


@pytest.mark.parametrize("says", [BOOKED["done"], "The form is filled in with the full name and six people.",
                                  "The terrace is full, so I selected a table inside for six.",
                                  "No table was free on the terrace, so a table inside was chosen."])
def test_an_open_form_is_not_an_answer(make, says):
    replies = [{"left": "x", "done": says}] * 6
    assert run_with_yes(make(last_page(), click(1), *replies), "I need a table for six tonight").outcome == "failed"


def test_a_footer_is_no_confirmation(make):
    t = pages(start=["Next"], go={"Next": ["field Name", "Finish", "say © The Corner Table. All rights reserved."]})
    assert run_with_yes(make(t, click(1), *[BOOKED] * 6), "find us a table for six").outcome == "failed"


def test_a_form_that_loads_late_is_no_booking(make):
    t = pages(start=["Reserve"], go={"Reserve": ["say Loading"]})
    t.scroll = lambda *_: setattr(t, "labels", ["field Name", "Finish"]) or t._go("down")
    a = make(t, click(1), {"left": "x", "steps": [{"do": "scroll", "text": "down"}]}, *[BOOKED] * 6)
    task = run_with_yes(a, "find us a table for six")
    assert t.did == ["Reserve", "down"] and task.outcome == "failed", (t.did, task.result, task.history)


def test_what_was_left_out_comes_back_when_the_user_or_the_form_needs_it(make):
    for ask in (True, False):
        t = pages(start=["field Phone", "field Name", "Send"], go={"Send": ["say Message sent"]})
        press = t.press
        t.press = lambda obs, e, t=t, press=press: press(obs, e) if t.values.get("field Name") else t._go("empty")
        real = t.observe
        t.observe = lambda real=real, t=t: replace(real(), window="Form")
        between = {"left": "x", "ask": "Which name?"} if ask else click(3)
        a = make(t, fill(1), *[fill(2), {"left": "x", "done": "It was sent."}] * 2, between, fill(2, "Anna"), click(3),
                 {"left": "x", "done": "It was sent."})
        seen = []
        a.model.uncalled = lambda step, seen=seen: "Name" in step and (seen.append(1) or len(seen) < 3)
        task = a.submit("send a message to Sam")
        end = time.monotonic() + 10
        while not task.finished.wait(0.01) and time.monotonic() < end:
            if a.state == "confirming" and a._answer is None:
                a.submit("yes")
            elif a.state == "paused":
                a.submit("the name is Anna")
        assert '"enum": [1, 2]' in json.dumps(a.model.rules[6]), (ask, task.history)


@pytest.mark.parametrize("start,later", [(["Reserve"], ["field Name", "Finish"]), (["Terrace", "Reserve"], None), (["Terrace", "Next"], None),
                                         (["6 people", "Reserve"], None)])
def test_a_form_that_goes_on_is_no_booking(make, start, later):
    t = pages(start=start, go={start[0]: ["say Loading"] if later else [*start, "say Selected"]})
    replies = [click(1), {"left": "x", "steps": [{"do": "wait"}]}] if later else [click(1)]
    a = make(t, *replies, *[BOOKED] * 6)
    if later:
        run = a._run
        a._run = lambda step, *r: setattr(t, "labels", later) or t._go("wait") if step["do"] == "wait" else run(step, *r)
    task = run_with_yes(a, "find us a table for six")
    assert task.outcome == "failed" and t.did[0] == start[0], (t.did, task.result, task.history)


def seating(*closed):
    """A choice of where to sit, which "Next" does not insist on, and then a last page."""
    t = FakeTarget()
    t.where, t.booked, t.page = None, None, 0

    def observe():
        names = [["Where would you like to sit?", "Inside", "Terrace", "Next"], ["Any requests?", "Finish"],
                 ["Your table is reserved."]][t.page]
        els = [Element(i, "radio" if n in ("Inside", "Terrace") else "button" if n in ("Next", "Finish") else "text", n,
                       ("checked" if t.where == n else "not checked") if n in ("Inside", "Terrace") else "",
                       (0, i * 30, 80, 20), enabled=n not in closed, pressable=n in ("Inside", "Terrace", "Next", "Finish"))
               for i, n in enumerate(names)]
        return Observation(t.tick, "App", "Book", (0, 0, 800, 600), els)

    def press(obs, e):
        t._go(e.label)
        if e.role == "radio":
            t.where = e.label
        else:
            t.page += 1
            t.booked = t.where or "nowhere" if e.label == "Finish" else None

    t.observe, t.press = observe, press
    return t


@pytest.mark.parametrize("request_,where,i", [("book a table for two inside", "Inside", 2),
                                              ("I need a table for two on the terrace", "Terrace", 3)])
def test_the_seating_asked_for_is_chosen(make, request_, where, i):
    t = seating()
    a = make(t, click(4), click(i), click(4), click(2), BOOKED)
    a.model.uncalled = lambda step: where in step
    task = run_with_yes(a, request_)
    assert t.booked == where and task.outcome == "done", (t.did, task.result, task.history)
    assert '"enum": [2, 3]' in json.dumps(a.model.rules[1])  # Next is off the menu until then


def test_no_seating_is_forced_on_anyone(make):
    t = seating()
    assert run_with_yes(make(t, click(4), click(2), BOOKED), "book a table for two").outcome == "done"
    assert t.did == ["Next", "Finish"]


def test_nothing_is_booked_when_the_seating_is_not_available(make):
    t = seating("Terrace")
    task = run_with_yes(make(t, *[click(4)] * 9), "book a table for two on the terrace")
    assert t.booked is None and task.outcome == "failed" and "seating" in task.result, (task.result, task.history)


@pytest.mark.parametrize("answer", ["yes please", "never mind the terrace", "okay, any table is fine", "inside is fine"])
def test_another_table_can_be_agreed_on(make, answer):
    t = seating("Terrace")
    a = make(t, {"left": "x", "ask": "That is fully booked. Shall I take another table?"}, click(2), click(4), click(2),
             BOOKED)
    task = a.submit("book a table for two on the terrace")
    end = time.monotonic() + 10
    while not task.finished.wait(0.01) and time.monotonic() < end:
        if a.state == "confirming" and a._answer is None:
            a.submit("yes")
        elif a.state == "paused":
            a.submit(answer)
    assert t.booked == "Inside" and task.outcome == "done", (t.did, task.result, task.history)


def calendar(last="Create"):
    t = FakeTarget()
    t.page, t.saved = 0, []

    def observe():
        names = [["New event", *t.saved], ["field Title", last, "Cancel"]][t.page]
        els = [Element(i, "textfield" if n.startswith("field") else "text" if n in t.saved else "button", n,
                       t.values.get(n, ""), (0, i * 30, 80, 20), pressable=n not in t.saved,
                       editable=n.startswith("field")) for i, n in enumerate(names)]
        return Observation(t.tick, "App", "Calendar", (0, 0, 800, 600), els)

    def press(obs, e):
        t._go(e.label)
        if e.label == last:
            t.saved.append(t.values.pop("field Title", "") + " on Friday")
        t.page = int(e.label == "New event")

    t.observe, t.press = observe, press
    return t


@pytest.mark.parametrize("last", ["Create", "Save", "Add"])
def test_a_booking_in_the_calendar_is_done_once_it_is_saved(make, last):
    t = calendar(last)
    said = {"left": "nothing", "done": "The booking has been made."}
    task = run_with_yes(make(t, click(1), said, fill(1, "Lunch"), click(2), said), "book lunch in my calendar for Friday")
    assert task.outcome == "done" and t.saved == ["Lunch on Friday"], (task.result, task.history)
    assert "not saved in the calendar yet" in " ".join(task.history)


def test_a_booking_in_the_calendar_that_was_not_saved_is_not_reported(make):
    said = {"left": "nothing", "done": "The booking has been made."}
    task = run_with_yes(make(calendar(), click(1), *[said] * 8), "make a booking in my calendar for Friday")
    assert task.outcome != "done", (task.result, task.history)


@pytest.mark.parametrize("answer,report", [("book it for 3 pm", "The booking has been made."),
                                           ("yes book it", "I've booked it in your calendar for Friday."),
                                           ("lunch with Maya at one", "Your booking has been created.")])
def test_an_answer_that_says_book_again_is_about_the_same_entry(make, answer, report):
    t, said = calendar(), {"left": "nothing", "done": report}
    a = make(t, click(1), {"left": "when", "ask": "When is it?"}, fill(1, "Lunch"), click(2), said, said)
    task = a.submit("make a booking in my calendar for Friday")
    end = time.monotonic() + 10
    while not task.finished.wait(0.01) and time.monotonic() < end:
        if a.state == "confirming" and a._answer is None:
            a.submit("yes")
        elif a.state == "paused":
            a.submit(answer)
    assert task.outcome == "done" and t.saved == ["Lunch on Friday"], (task.result, task.history)


@pytest.mark.parametrize("more,outcome", [("no thanks", "done"), ("that's all", "done"), *((x, "failed") for x in (
    "do the same for Monday", "ok", "go ahead", "one more on Monday", "and on Monday too", "yes, a call with Anna on Monday", "for Monday",
    "yes, one with Anna on Monday", "a table for two at Luigi's please", "but also a table at Luigi's", "a taxi"))])
def test_something_more_after_the_entry_is_not_reported_as_made(make, more, outcome):
    t, said = calendar("Save"), {"left": "nothing", "done": "Everything has been booked."}
    a = make(t, click(1), fill(1, "Lunch"), click(2), {"left": "more", "ask": "Anything else?"}, *[said] * 8)
    task = a.submit("make a booking in my calendar for Friday")
    end = time.monotonic() + 10
    while not task.finished.wait(0.01) and time.monotonic() < end:
        if a.state == "confirming" and a._answer is None:
            a.submit("yes")
        elif a.state == "paused":
            a.submit(more)
    assert (task.outcome, t.saved) == (outcome, ["Lunch on Friday"]), (task.result, task.history)


@pytest.mark.parametrize("told,outcome", [("I saved it myself", "done"), ("I added it to my calendar, thanks", "done"), (
    "I saved it myself, now a call with Anna on Monday", "failed"), ("I've saved it, now one with Tom on Monday", "failed")])
def test_an_entry_that_the_user_made(make, told, outcome):
    t, said = calendar("Save"), {"left": "nothing", "done": "Everything is in your calendar."}
    a = make(t, click(1), {"left": "title", "ask": "What is it called?"}, *[said] * 8)
    task = a.submit("make a booking in my calendar for Friday")
    end = time.monotonic() + 10
    while not task.finished.wait(0.01) and time.monotonic() < end:
        if a.state == "paused":
            a.submit(told)
    assert task.outcome == outcome, (task.result, task.history)


@pytest.mark.parametrize("again", ["I added it, now send it again", "I've added that, please send it again"])
def test_adding_something_is_no_sending(make, again):
    t = pages(start=["field Message", "Send"], go={"Send": ["say Message sent", "field Message", "Send"]})
    said = {"left": "nothing", "done": "The message was sent again."}
    a = make(t, fill(1, "Hi"), click(2), {"left": "more", "ask": "Anything else?"}, *[said] * 8)
    task = a.submit("send a message to Sam")
    end = time.monotonic() + 10
    while not task.finished.wait(0.01) and time.monotonic() < end:
        if a.state == "confirming" and a._answer is None:
            a.submit("yes")
        elif a.state == "paused":
            a.submit(again)
    assert task.outcome != "done", (task.result, task.history)


def test_an_empty_calendar_entry_is_filled_in_before_it_is_saved(make):
    t, said = calendar("Save"), {"left": "nothing", "done": "The booking has been made."}
    task = run_with_yes(make(t, click(1), click(2), fill(1, "Gym"), click(2), said), "I need a booking in my calendar on Friday")
    assert task.outcome == "done" and t.saved == ["Gym on Friday"], (task.result, task.history)


class Planner(FakeTarget):
    """A calendar form with a start date and a start time, which are saved as they are."""

    DAY, TIME = "Start date (like 2026-05-31)", "Start time (like 14:30)"

    def __init__(self):
        super().__init__("What", self.DAY, self.TIME, "Save")
        self.values, self.saved = {self.DAY: "2026-12-27"}, []

    def observe(self):
        els = [Element(i, "button" if n == "Save" else "textfield", n, self.values.get(n, ""), (0, i * 30, 80, 20),
                       pressable=n == "Save", editable=n != "Save") for i, n in enumerate(self.labels)]
        if self.saved:
            els = [Element(9, "text", "Event saved")]
        return Observation(self.tick, "App", "Planner", (0, 0, 800, 600), els)

    def press(self, obs, e):
        super().press(obs, e)
        self.saved.append((self.values.get(self.DAY), self.values.get(self.TIME)))


SAVED = {"left": "nothing", "done": "The entry is in the calendar."}


def planning(make, monkeypatch, *replies):
    import datetime as dt

    from voice_cua import agent
    start = agent.Task.__init__

    def on_the_same_day(self, *args, **kw):
        start(self, *args, **kw)
        self.now = dt.datetime(2026, 12, 27, 19)
    monkeypatch.setattr(agent.Task, "__init__", on_the_same_day)
    t = Planner()
    return t, make(t, *replies)


def test_the_model_is_told_the_day_and_a_wrong_time_is_corrected(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(2, "2023-10-15"), fill(3, "16:45"), click(4), SAVED)
    task = a.submit("put swim in my calendar tomorrow at quarter past four in the afternoon")
    assert task.finished.wait(5) and task.outcome == "done", task.history
    assert t.saved == [("2026-12-28", "16:15")]
    assert "start 16:15" in a.model.prompts[-1] or "start 16:15" in a.model.prompts[1]


def test_the_wrong_day_is_put_right_before_it_is_saved(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4), click(4), SAVED)
    task = a.submit("put swim in my calendar tomorrow at 4:15 pm")
    assert task.finished.wait(5) and t.saved == [("2026-12-28", "16:15")], task.history


def test_a_missing_time_is_asked_for_once(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Bank"), fill(3, "14:30"), fill(3, "14:30"), fill(2, "2026-12-28"),
                    click(4), SAVED)
    task = a.submit("add a call with the bank to my calendar tomorrow")
    end = time.monotonic() + 5
    while a.state != "paused" and time.monotonic() < end:
        time.sleep(0.01)
    assert a.state == "paused" and not t.saved and "What time should it start?" in task.history[-1]
    a.submit("three pm")
    assert task.finished.wait(5) and t.saved == [("2026-12-28", "15:00")], task.history


def test_a_day_that_cannot_be_set_ends_in_a_question_and_not_in_a_wrong_entry(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), *[click(4)] * 8)
    t.set_text = lambda obs, e, text: t._go(e.label)  # the form ignores it
    task = a.submit("put swim in my calendar tomorrow at 4:15 pm")
    end = time.monotonic() + 5
    while a.state != "paused" and time.monotonic() < end:
        time.sleep(0.01)
    assert a.state == "paused" and not t.saved and "I could not set the day and time" in task.history[-1]


def test_the_answer_to_another_question_is_not_a_time(make, monkeypatch):
    ask = {"left": "book", "ask": "How many people is it for?"}
    t, a = planning(make, monkeypatch, fill(2, "2026-12-28"), ask, fill(3, "19:00"), click(4), SAVED)
    task = a.submit("put bowling in my calendar tomorrow at 7 pm")
    end = time.monotonic() + 5
    while a.state != "paused" and time.monotonic() < end:
        time.sleep(0.01)
    a.submit("six")
    assert task.finished.wait(5) and t.saved == [("2026-12-28", "19:00")], task.history


def test_a_form_that_stays_after_saving_is_not_filled_in_again(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Gym"), fill(2, "2026-12-28"), fill(3, "15:00"), click(4), SAVED, click(4))

    def press(obs, e):
        FakeTarget.press(t, obs, e)
        t.booked = [*getattr(t, "booked", []), (t.values.get(t.DAY), t.values.get(t.TIME))]
        t.values = {t.DAY: "2026-12-27"}
    t.press = press
    task = a.submit("put gym in tomorrow at 3 pm")
    assert task.finished.wait(5) and t.booked == [("2026-12-28", "15:00")] and task.outcome == "done", task.history


def test_the_button_that_had_to_wait_is_pressed_after_the_correction(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4), SAVED)
    task = a.submit("put swim in tomorrow at 4:15 pm")
    assert task.finished.wait(5) and t.saved == [("2026-12-28", "16:15")] and task.outcome == "done", task.history


def test_done_is_refused_while_the_held_button_was_not_pressed(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4), SAVED, fill(2, "2026-12-28"), SAVED,
                    click(4), SAVED)
    monkeypatch.setattr("voice_cua.whens.repair", lambda *args: None)  # the right text is not known
    task = a.submit("put swim in tomorrow at 4:15 pm")
    assert task.finished.wait(5) and task.outcome == "done", task.history
    assert t.saved == [("2026-12-28", "16:15")] and any("had to wait" in h for h in task.history)


def test_the_corrected_form_is_not_saved_when_the_user_said_not_to(make, monkeypatch):
    for request, model in (("put swim in tomorrow at 4:15 pm but don't save it", {}),
                           ("put swim in tomorrow at 4:15 pm, but let me check it first", {"uncalled": lambda s: "Save" in s})):
        t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4),
                        *[{"left": "nothing", "done": "The form is filled in and left open."}] * 5)
        for name, value in model.items():
            setattr(a.model, name, value)
        task = a.submit(request)
        assert task.finished.wait(5) and t.saved == [], task.history


def test_an_interrupted_save_is_not_demanded_again(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4), SAVED, click(4), SAVED)
    press = t.press

    def interrupted(obs, e):
        press(obs, e)
        if e.label == "Save" and len(t.saved) == 1:
            a.submit("thanks")
    t.press = interrupted
    task = a.submit("put swim in tomorrow at 4:15 pm")
    assert task.finished.wait(5) and len(t.saved) == 1, task.history


def test_enter_on_a_wrong_form_corrects_it_first(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"),
                    {"left": "save", "steps": [{"do": "key", "text": "return"}]}, click(4), SAVED)
    task = a.submit("put swim in tomorrow at 4:15 pm")
    assert task.finished.wait(5) and t.saved == [("2026-12-28", "16:15")] and task.outcome == "done", task.history


def test_the_form_is_looked_at_again_when_a_correction_changed_another_choice(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4), fill(1, "Swim lesson"), click(4), SAVED)
    set_text, press, titles = t.set_text, t.press, []

    def and_the_title(obs, e, text):
        set_text(obs, e, text)
        if e.label == t.DAY:
            t.values["What"] = "New entry"

    def noted(obs, e):
        titles.append(t.values["What"])
        press(obs, e)
    t.set_text, t.press = and_the_title, noted
    task = a.submit("put swim in tomorrow at 4:15 pm")
    assert task.finished.wait(5) and titles == ["Swim lesson"], task.history


def test_saving_is_not_demanded_when_the_user_wants_to_see_it_first(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4),
                    *[{"left": "nothing", "done": "The form is filled in and left open."}] * 5)
    a.model.uncalled = lambda s: "Save" in s
    task = a.submit("put swim in tomorrow at 4:15 pm and show it to me before saving")
    assert task.finished.wait(5) and t.saved == [] and task.outcome == "done", task.history
    assert "not saved" in task.result or "did not press" in task.result


OPEN = {"left": "nothing", "done": "The form is filled in and left open."}


def resetting(t, label, value):
    """Another day changes this field too."""
    set_text = t.set_text

    def both(obs, e, text):
        set_text(obs, e, text)
        if e.label == t.DAY:
            t.values[label] = value
    t.set_text = both


def test_a_held_save_is_not_demanded_when_the_user_does_not_want_it(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4), fill(1, "Swim"), OPEN, OPEN, OPEN)
    resetting(t, "What", "New entry")
    task = a.submit("put swim in tomorrow at 4:15 pm, don't save it")
    assert task.finished.wait(5) and t.saved == [] and task.outcome == "done", task.history
    assert not any("had to wait" in h for h in task.history)


@pytest.mark.parametrize("notice", ["This time is already booked. You will be added to the waiting list."])
def test_what_the_page_says_about_the_new_day_is_read_first(make, monkeypatch, notice):
    none = {"left": "nothing", "done": "There are no courts left tomorrow at 4:15 pm."}
    t, a = planning(make, monkeypatch, fill(1, "Tennis"), fill(3, "16:15"), click(4), none, none, none, none)
    observe = t.observe

    def told():
        obs = observe()
        if t.values.get(t.DAY) == "2026-12-28" and not t.saved:
            obs.elements.append(Element(50, "text", notice))
        return obs
    t.observe = told
    task = a.submit("put tennis in tomorrow at 4:15 pm")
    assert task.finished.wait(5) and t.saved == [], task.history
    assert not any("had to wait" in h for h in task.history)


def test_a_held_save_is_not_forgotten_after_another_button(make, monkeypatch):
    t, a = planning(make, monkeypatch, fill(1, "Swim"), fill(3, "16:15"), click(4),
                    {"left": "x", "steps": [{"do": "key", "text": "escape"}]}, SAVED, click(4), SAVED)
    resetting(t, "What", "Swim lesson")
    task = a.submit("put swim in tomorrow at 4:15 pm")
    assert task.finished.wait(5) and t.saved == [("2026-12-28", "16:15")] and task.outcome == "done", task.history


def listing(button="Save entry", opener=None, says=None, clears=True, refuses=0):
    """A form with a title and a time, and a button to keep it that the program does not know beforehand."""
    t = FakeTarget()
    t.form, t.saved, t.error, t.refuses = {"Title": "", "From": "09:00"}, [], "", refuses

    def observe():
        rows = [("button", opener, "")] * bool(opener) + [("textfield", k, v) for k, v in t.form.items()]
        rows += [("button", button, "")] + [("text", x, "") for x in [t.error, says if t.saved else ""] if x]
        return Observation(t.tick, "App", "List", (0, 0, 800, 600), [
            Element(i + 1, r, n, v, (0, i * 30, 80, 20), pressable=r == "button", editable=r == "textfield")
            for i, (r, n, v) in enumerate(rows)])

    def press(obs, e):
        t._go(e.label)
        if e.label == button and t.refuses:
            t.refuses, t.error = t.refuses - 1, getattr(t, "why", "Please enter a time")
        elif e.label == button:
            t.saved.append(dict(t.form))
            t.error = ""
            if clears:
                t.form.update({"Title": "", "From": "09:00"})

    def set_text(obs, e, text):
        t._go(f"{e.label}={text}")
        t.form[e.label] = text

    t.observe, t.press, t.set_text = observe, press, set_text
    return t


def put(id_, text):
    return {"steps": [{"do": "fill", "id": id_, "text": text}]}


ADDED = {"done": "The swim was added to your list."}


SWIM = "add swim to the list"
SPELLED = [(SWIM, "Save entry"), (SWIM, "Add session"), (SWIM, "Add to list"), ("add a cleaner for the flat", "Add cleaner"),
           ("get me an engineer for the boiler", "Book engineer"), ("remind me to swim", "Set reminder")]


def asked(a, request, answer="yes"):
    """Like run_with_yes, with the questions that were asked."""
    lines = []
    a.log = lines.append
    task = a.submit(request)
    end = time.monotonic() + 8
    while not task.finished.wait(0.01):
        assert time.monotonic() < end, "did not finish"
        if a.state == "confirming" and a._answer is None:
            a.submit(answer)
    return task, [x for x in lines if x.startswith("confirm")]


@pytest.mark.parametrize("request_,button", SPELLED)
def test_the_user_is_asked_about_what_was_only_filled_in(make, request_, button):
    t = listing(button)
    task, questions = asked(make(t, put(1, "Swim"), ADDED, ADDED), request_)
    assert t.saved == [{"Title": "Swim", "From": "09:00"}] and task.outcome == "done", (task.result, task.history)
    assert len(questions) == 1 and f'Press "{button}"?' in questions[0], questions


def test_nothing_is_saved_after_a_no(make):
    t = listing()
    task, questions = asked(make(t, put(1, "Swim"), ADDED, ADDED), SWIM, "no")
    assert not t.saved and task.outcome == "declined" and 'did not press "Save entry"' in task.result and len(questions) == 1


@pytest.mark.parametrize("says", ["Please enter a valid time", "Give the entry a time.", "Time is required"])
def test_a_refused_form_that_is_filled_in_again_is_not_added(make, says):
    t = listing(refuses=1)
    t.why = says
    task, questions = asked(make(t, put(1, "Swim"), click(3), put(2, "10:00"), ADDED, ADDED), SWIM)
    assert t.saved == [{"Title": "Swim", "From": "10:00"}] and len(questions) == 1, (task.result, task.history)


@pytest.mark.parametrize("button", ["Save entry", "Save and add another", "Add new entry", "OK", "Sign up", "Go"])
@pytest.mark.parametrize("clears", [True, False])
@pytest.mark.parametrize("more", [[], [put(1, "Swim")], [put(2, "11:00")]])
def test_a_form_that_was_sent_is_not_sent_again(make, button, clears, more):
    t = listing(button, clears=clears, says="1 on the list")
    task, _ = asked(make(t, put(1, "Swim"), click(3), *more, ADDED, ADDED), SWIM)
    assert len(t.saved) == 1, (task.result, task.history)


@pytest.mark.parametrize("request_,button,report", [
    # it may be all that was wanted
    ("fill in the form with swim", "Save entry", "Swim was added to the list."),
    ("add swim to the list, I'll finish it myself", "Save entry", "Swim was added."),
    ("add swim to the title field", "Save entry", "Swim was added."),
    ("just put swim in, I want to check it first", "Save entry", "Swim was added."),
    ("draft an email to tom about swim", "Send", "The email to tom was written."),
    # a question, a change, or a detail of something else
    ("show me what was booked by swim", "Book visit", "A visit was booked by Swim."),
    ("get me the visits for swim", "Book visit", "Swim has a visit booked at 10:00."),
    ("add a late check-in note to my hotel booking", "Reserve", "I added the note to your booking."),
    ("add a note for the doctor to my appointment", "Book appointment", "I added the note."),
    ("add Tom to the event", "Create event", "I added Tom to the event."),
    ("put my alarm at 7:30 instead of 7", "Add alarm", "Your alarm is set for 7:30."),
    ("add a note to Sam's shift saying bring keys", "Add shift", "I added the note."),
    ("add Tom to the weekly team meeting", "Create meeting", "Tom was added."),
    ("add the label urgent to task 4", "Add task", "The label was added."),
    ("add a meeting link", "Create meeting", "The link was added."),
    ("add 15 and 27", "Save", "15 and 27 added is 42."),
    ("add an event called Yoga", "Add task", "I added the event Yoga."),
    # the report leaves it open
    (SWIM, "Save entry", "The form is filled in, but the entry was not saved."),
    (SWIM, "Save entry", "Swim will be added once you press Save entry."),
    (SWIM, "Save entry", "Swim was added to the title field."),
    (SWIM, "Save entry", "The list already had swim, which was added yesterday."),
    # another button, which may do anything
    *[(SWIM, b, "Swim was added to the list.") for b in (
        "Place order", "Send", "Submit", "Post comment", "Log out", "Add list", "Create category", "Add reminder",
        "Add photo", "Apply coupon", "Publish", "Add guest", "Create team", "Set time", "Add contact")]])
def test_no_question_in_doubt(make, request_, button, report):
    t = listing(button)
    task, questions = asked(make(t, put(1, "Swim"), {"done": report}), request_)
    assert not t.saved and not questions, (task.result, task.history)
    assert task.outcome == "done" or "may not be saved" in task.result, (task.result, task.history)


@pytest.mark.parametrize("request_,report", [
    ("fill in the form with swim", "Swim was added to the list."),
    ("add swim to the list, I'll finish it myself", "Swim was added."),
    ("add swim to the title field", "Swim was added."),
    ("draft an email to tom about swim", "The email to tom was written."),
    ("type swim but don't save it", "I set the title to swim."),
    ("change the title in the form to swim", "I changed the title to swim."),
    ("show me what was booked by swim", "A visit was booked by Swim."),
    ("add 15 and 27", "15 and 27 added is 42."),
    (SWIM, "The form is filled in, but the entry was not saved."),
    (SWIM, "Swim will be added once you press Save entry.")])
@pytest.mark.parametrize("button", ["Save entry", "Write it down"])
def test_no_doubt_is_voiced_if_filling_in_was_enough_or_the_report_is_honest(make, request_, report, button):
    task, questions = asked(make(listing(button), put(1, "Swim"), {"done": report}), request_)
    assert not questions and task.outcome == "done" and "may not be" not in task.result, task.result


@pytest.mark.parametrize("extra", [
    ("text", "All changes saved"), ("text", "Synced"), ("text", "Swim"), ("text", "Task created"), ("text", "Autosaved"),
    ("button", "Swim, 10:00 to 11:00"), ("button", "Add"), ("button", "Create"), ("button", "Save changes"),
    ("button", "Next"), ("button", "OK"), ("button", "Publish")])
def test_no_question_when_it_may_be_there_or_another_button_keeps_it(make, extra):
    t = listing()
    real = t.observe

    def observe():
        o = real()
        if t.did or extra[1] in ("Synced", "Autosaved"):  # it shows up once something is typed
            o.elements.append(Element(9, extra[0], extra[1], "", (0, 300, 80, 20), pressable=extra[0] == "button"))
        return o

    t.observe = observe
    _, questions = asked(make(t, put(1, "Swim"), ADDED, ADDED, ADDED), SWIM)
    assert not questions and not t.saved


def screen(rows, press=None):
    """A page of (role, label, value) that keeps what is filled in and does what `press` does."""
    t = FakeTarget()
    t.rows = [list(r) for r in rows]

    def observe():
        return Observation(t.tick, "App", "List", (0, 0, 800, 600), [
            Element(i + 1, r, n, v, (0, i * 30, 80, 20), pressable=r == "button", editable=r in ("textfield", "dropdown"))
            for i, (r, n, v) in enumerate(t.rows)])

    def set_text(obs, e, text):
        t._go(f"{e.label}={text}")
        next(r for r in t.rows if r[1] == e.label)[2] = text

    def pressed(obs, e):
        t._go(e.label)
        if press:
            press(t, e)

    t.observe, t.set_text, t.press = observe, set_text, pressed
    return t


STOCK = [("text", "Cutters", ""), ("text", "Tools", ""), ("text", "Added by Kim", ""), ("textfield", "Item", ""),
         ("dropdown", "Type", "Select a type"), ("button", "Create", ""), ("button", "Close", "")]


@pytest.mark.parametrize("button", ["Create", "Add", "Save", "Save item", "Log"])
def test_words_that_were_on_screen_before_do_not_mean_that_it_was_added(make, button):
    t = screen([r if r[1] != "Create" else ("button", button, "") for r in STOCK])
    a = make(t, put(4, "Rollers"), put(5, "Tools"), *[{"done": "The rollers have been added to the stock list."}] * 4)
    task, questions = asked(a, "add the item rollers to the stock list, they are tools", "no")
    assert len(questions) == 1 and task.outcome == "declined", (questions, task.result)


READING = [("heading", "Boiler", ""), ("textfield", "Pressure", "4"), ("button", "Save", ""), ("button", "Cancel", "")]
CHANGED = {"done": "I updated the pressure to 7."}


@pytest.mark.parametrize("button", ["Save", "Keep changes", "Update", "Apply", "Save reading", "Update pressure", "Done"])
def test_the_user_is_asked_about_a_change_that_was_not_saved(make, button):
    t = screen([r if r[1] != "Save" else ("button", button, "") for r in READING])
    task, questions = asked(make(t, put(2, "7"), *[CHANGED] * 4), "change the pressure reading to 7", "no")
    assert len(questions) == 1 and button in questions[0], (questions, task.result, task.history)
    assert task.outcome == "declined" and button not in t.did


@pytest.mark.parametrize("button,old", [("Write it down", ""), ("Write it down", "4"), ("Create", ""), ("Save", "-")])
def test_a_change_typed_into_a_form_for_something_new_is_not_reported_as_made(make, button, old):
    t = screen([r if r[1] != "Save" else ("button", button, "") for r in READING])
    t.rows[1][2] = old
    task, questions = asked(make(t, put(2, "7"), *[CHANGED] * 4), "the pressure was worse than I wrote, make it a 7")
    assert task.outcome != "done" and (button == "Save" or not questions and t.did == ["Pressure=7"]), (task.result, t.did)


@pytest.mark.parametrize("extra", [
    [("text", "Changes are kept as you type", "")], [("text", "Changes take effect straight away", "")],
    [("text", "Synced", "")]])
def test_a_page_that_keeps_changes_by_itself_is_believed(make, extra):
    t = screen([("textfield", "Pressure", "4"), ("button", "Write it down", ""), *extra])
    task, questions = asked(make(t, put(1, "7"), CHANGED), "change the pressure to 7")
    assert task.outcome == "done" and not questions, task.result


LAMP = "change the lamp price to 30"
CHEAP = {"done": "I changed the lamp price to 30."}


@pytest.mark.parametrize("rows", [
    [("textfield", "Price", "25"), ("button", "Save", "")] * 3,
    [("textfield", "Price", "30"), ("button", "Save", ""), ("textfield", "Price", "25"), ("button", "Save", "")]])
def test_the_button_of_another_line_is_never_offered(make, rows):
    t = screen(rows)
    lines = [n for n, r in enumerate(t.rows) if r[0] == "textfield" and r[2] == "25"]
    line = lines[min(1, len(lines) - 1)]
    t.set_text = lambda obs, e, text: (t._go("price"), t.rows[line].__setitem__(2, text))
    task, questions = asked(make(t, put(line + 1, "30"), *[CHEAP] * 5), LAMP)
    assert not questions and "Save" not in t.did and "may not be saved" in task.result, (task.result, t.did)


@pytest.mark.parametrize("button", ["Add", "Create", "Add appointment"])
def test_an_edit_does_not_make_a_second_entry(make, button):
    t = screen([("text", "Dentist", ""), ("textfield", "Time", "4 pm"), ("button", button, "")])
    _, questions = asked(make(t, put(2, "5 pm"), *[{"done": "The dentist is saved at 5 pm."}] * 4), "put the dentist at 5 pm")
    assert button not in " ".join([*questions, *t.did]), (questions, t.did)


def test_a_form_with_a_time_in_it_beforehand_is_still_new(make):
    t = screen([("textfield", "Title", ""), ("textfield", "Time", "9 am"), ("button", "Create", "")])
    a = make(t, put(1, "Dentist"), put(2, "5 pm"), *[{"done": "The dentist was added at 5 pm."}] * 4)
    _, questions = asked(a, "add dentist at 5 pm", "no")
    assert len(questions) == 1 and "Create" in questions[0]


@pytest.mark.parametrize("own", ["+", "Put it in", ""])
def test_the_button_that_makes_a_new_list_is_not_offered(make, own):
    t = screen([("textfield", "Item", ""), ("button", own, ""), ("textfield", "New list name", ""), ("button", "Create", "")])
    a = make(t, put(1, "Milk"), *[{"done": "Milk was added to the shopping list."}] * 4)
    _, questions = asked(a, "add milk to the shopping list")
    assert not questions and "Create" not in t.did


@pytest.mark.parametrize("request_,field,old,new,others", [
    ("set the auto-lock to 5 minutes", "Auto-lock", "1 minute", "5 minutes", ["Sign out", "Factory reset"]),
    ("set the auto-lock to 5 minutes", "Auto-lock", "1 minute", "5 minutes", ["Check for updates"]),
    ("switch the theme to dark", "Theme", "Light", "Dark", ["Export data", "Upgrade"]),
    ("assign the ticket to Omar", "Assignee", "Nobody", "Omar", ["Post comment"]),
    ("set the due date to Friday", "Due", "", "Friday", ["Add subtask", "Delete task"]),
    ("change the title to swim", "Title", "Gym", "Swim", ["New note", "Pin"]),
    ("set the quantity to 3", "Quantity", "1", "3", ["Add to bag", "Buy now"]),
    ("set the quantity to 3", "Quantity", "1", "3", ["Checkout"]),
    ("change the currency to euro", "Currency", "Pound", "Euro", ["Log in", "Apply coupon", "Write a review"]),
    ("change the project name to Atlas", "Name", "Zeus", "Atlas", ["Save a copy", "Save as PDF", "Submit feedback"]),
    ("set the slide timing to 5 seconds", "Timing", "3 seconds", "5 seconds", ["Apply to all slides", "Record audio"]),
    ("change my nickname to Bo", "Nickname", "Al", "Bo", ["Set theme", "Update app", "Update payment method", "Insert row"]),
    ("change my nickname to Bo", "Nickname", "Al", "Bo", ["Change password", "Assign to me", "Replace image", "Publish"]),
    ("set the target weight to 70", "Target", "75", "70", ["Log weight", "Record", "Save for later"]),
    ("add a caption to this photo: beach day", "Caption", "", "Beach day", ["Previous", "Next", "Share", "Delete"]),
    ("add a note to the paint task saying blue", "Note", "", "Blue", ["Add task"])])
def test_buttons_that_keep_nothing_are_no_reason_to_doubt(make, request_, field, old, new, others):
    t = screen([("dropdown", field, old), *[("button", b, "") for b in others]])
    task, questions = asked(make(t, put(1, new), {"done": f"I changed the {field.lower()} to {new}."}), request_)
    assert task.outcome == "done" and not questions and "may not be" not in task.result, task.result


@pytest.mark.parametrize("request_,button", [
    ("create a folder called Receipts", "Create"), ("create a folder called Receipts", "Create folder"),
    ("make a new folder called Receipts", "Create"), ("start a new folder called Receipts", "Create folder"),
    ("don't forget to add the folder Receipts", "Create"), ("add a folder called Receipts, not a file", "Create folder")])
def test_more_ways_to_ask_for_something_new(make, request_, button):
    t = screen([("textfield", "Name", ""), ("button", button, "")])
    _, questions = asked(make(t, put(1, "Receipts"), *[{"done": "The folder Receipts was created."}] * 4), request_, "no")
    assert len(questions) == 1 and button in questions[0], questions


@pytest.mark.parametrize("request_", [
    LAMP, "don't forget to change the lamp price to 30", LAMP + ", not 25", LAMP + " without changing the name",
    "find the lamp and change its price to 30", "show me the lamp and set its price to 30", "I want the lamp price at 30",
    "extend the lamp price to 30"])
@pytest.mark.parametrize("extra", [None, "Not saved yet", "Preview: Lamp 30", "Prices are sent to the till automatically every night"])
def test_more_ways_to_ask_for_a_change(make, request_, extra):
    t = screen([("textfield", "Price", "25"), ("button", "Save lamp", ""), ("button", "Cancel", "")])
    real = t.set_text

    def set_text(obs, e, text):
        real(obs, e, text)
        t.rows += [["text", extra, ""]] * bool(extra)

    t.set_text = set_text
    _, questions = asked(make(t, put(1, "30"), *[CHEAP] * 4), request_, "no")
    assert len(questions) == 1 and "Save lamp" in questions[0], questions


REMARKS = [("text", '"Warn below" is kept as you type. Counts are changed with Adjust.', ""),
           ("text", "Changes to the nudge take effect straight away.", "")]


def test_a_remark_about_another_part_of_the_page_says_nothing(make):
    t = screen([REMARKS[0], *STOCK])
    a = make(t, put(5, "Rollers"), put(6, "Tools"), *[{"done": "The rollers have been added to the stock list."}] * 4)
    _, questions = asked(a, "add rollers to the stock list, they are tools", "no")
    assert len(questions) == 1 and "Create" in questions[0], questions
    t = screen([("dropdown", "How bad", "-"), ("button", "Write it down", ""), ("text", "Sunday, 4 out of 10", ""), REMARKS[1]])
    task, questions = asked(make(t, put(1, "7"), {"done": "I updated Sunday to 7 out of 10."}), "Sunday was worse, make it a 7")
    assert not questions and "may not be saved" in task.result, task.result


@pytest.mark.parametrize("button", ["Update user", "Update listing", "Submit form", "Save and close", "Save draft",
                                    "Publish changes", "Change nickname", "Replace"])
def test_unusual_buttons_that_may_keep_a_change_are_a_reason_to_doubt(make, button):
    t = screen([("textfield", "Nickname", "Al"), ("button", button, "")])
    a = make(t, put(1, "Bo"), *[{"done": "I changed your nickname to Bo."}] * 4)
    task, _ = asked(a, "change my nickname to Bo", "no")
    assert "may not be saved" in task.result and t.did == ["Nickname=Bo"], task.result


@pytest.mark.parametrize("says", ["Entry saved. No payment required.", "Your entry has been saved. Nothing else is required.",
                                  "Saved. Please add a photo if you have not done so", "Cabinet saved"])
def test_a_success_with_a_remark_is_no_refusal(make, says):
    t = listing("Save entry", clears=False, says=says)
    _, questions = asked(make(t, put(1, "Swim"), click(3), *[ADDED] * 4), SWIM)
    assert len(t.saved) == 1 and not any("may not be saved" in q for q in questions), (questions, t.did)


@pytest.mark.parametrize("says", ["Entry not saved. Time is required", "Could not be saved: time is required",
                                  "It cannot be saved. Please enter a time"])
def test_a_refusal_that_speaks_of_saving_is_still_one(make, says):
    t = listing(refuses=1)
    t.why = says
    _, questions = asked(make(t, put(1, "Swim"), click(3), put(2, "10:00"), *[ADDED] * 4), SWIM)
    assert t.saved == [{"Title": "Swim", "From": "10:00"}] and len(questions) == 1, (questions, t.did)


@pytest.mark.parametrize("thing", ["peanut butter", "a cabinet", "the internet bill", "unit 5", "a donut"])
def test_words_that_end_like_nt_deny_nothing(make, thing):
    t = screen([("textfield", "Item", ""), ("button", "Add", "")])
    _, questions = asked(make(t, put(1, thing), *[{"done": f"I added {thing} to your list."}] * 4), f"add {thing} to my list", "no")
    assert len(questions) == 1


@pytest.mark.parametrize("first,second", [("Milk", "milk"), ("milk", "oat milk"), ("oat milk", "milk")])
def test_the_same_thing_typed_again_is_not_a_second_one(make, first, second):
    t = screen([("textfield", "Item", ""), ("button", "Add", "")], lambda t, e: t.rows[0].__setitem__(2, ""))
    a = make(t, put(1, first), click(2), put(1, second), *[{"done": "Milk was added to the list."}] * 4)
    asked(a, "add oat milk to the shopping list" if "oat" in first + second else "add milk to the shopping list")
    assert t.did.count("Add") == 1, t.did


def test_a_thing_that_was_added_before_the_last_one_is_not_added_again(make):
    t = screen([("textfield", "Item", ""), ("button", "Add", "")], lambda t, e: t.rows[0].__setitem__(2, ""))
    both = {"done": "Milk and eggs were added to the list."}
    a = make(t, put(1, "Milk"), click(2), put(1, "Eggs"), click(2), put(1, "Milk"), *[both] * 4)
    asked(a, "add milk and eggs to the shopping list")
    assert t.did.count("Add") == 2, t.did


def test_the_question_says_what_may_not_be_saved(make):
    _, questions = asked(make(listing(), put(1, "Swim"), *[ADDED] * 3), SWIM, "no")
    assert '"Swim"' in questions[0] and 'Press "Save entry"?' in questions[0]


def test_a_list_that_keeps_its_choice_by_itself_is_believed(make):
    t = screen([("dropdown", "Quantity", "1 (options: 1, 2, 3)"), ("button", "Update cart", ""), ("text", "Subtotal (1 item)", "")])

    def set_text(obs, e, text):
        t._go("choice")
        t.rows[0][2], t.rows[2][1] = "3 (options: 1, 2, 3)", "Subtotal (3 items)"

    t.set_text = set_text
    task, _ = asked(make(t, put(1, "3"), {"done": "I changed the quantity to 3."}), "change the quantity of the lamp to 3")
    assert task.outcome == "done", task.result


@pytest.mark.parametrize("button", ["Add item", "Add product"])
def test_a_button_with_a_general_name_is_a_reason_to_doubt(make, button):
    t = screen([("textfield", "Name", ""), ("button", button, "")])
    a = make(t, put(1, "Garlic"), {"done": "Garlic was added to the shopping list."})
    task, questions = asked(a, "add garlic to the shopping list")
    assert "may not be saved" in task.result and not questions


@pytest.mark.parametrize("button", ["Add", "Save", "Save entry", "Add to list"])
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_the_second_thing_is_not_forgotten(make, answer, button):
    t = screen([("textfield", "Item", ""), ("button", button, "")], lambda t, e: t.rows[0].__setitem__(2, ""))
    both = {"done": "Milk and eggs were added to the list."}
    a = make(t, put(1, "Milk"), click(2), put(1, "Eggs"), *[both] * 4)
    task, questions = asked(a, "add milk and eggs to the shopping list", answer)
    assert sum("may not be saved" in q for q in questions) == 1 and t.did.count(button) == 1 + (answer == "yes"), (questions, t.did)


def test_a_change_that_shows_up_elsewhere_is_believed(make):
    t = screen([("textfield", "Pressure", "4"), ("button", "Write it down", ""), ("text", "4 bar", "")])
    real = t.set_text

    def set_text(obs, e, text):
        real(obs, e, text)
        t.rows[2][1] = f"{text} bar"

    t.set_text = set_text
    task, questions = asked(make(t, put(1, "7"), CHANGED), "change the pressure to 7")
    assert task.outcome == "done" and not questions, task.result


def test_the_buttons_of_a_list_are_no_reason_to_doubt(make):
    t = screen([("textfield", "Limit", "4"), ("button", "Adjust clay", ""), ("button", "Adjust glaze", "")])
    task, _ = asked(make(t, put(1, "7"), {"done": "I changed the limit to 7."}), "change the limit to 7")
    assert task.outcome == "done", task.result


def test_the_button_of_another_form_is_not_offered_for_a_change(make):
    t = screen([("textfield", "Pressure", "4"), ("button", "Note it", ""), ("textfield", "Name", ""), ("button", "Save", "")])
    task, questions = asked(make(t, put(1, "7"), *[CHANGED] * 4), "change the pressure to 7")
    assert "Save" not in " ".join(questions), (questions, t.did)


@pytest.mark.parametrize("key", ["return", "cmd+s"])
def test_no_question_after_a_key_that_may_have_saved(make, key):
    t = listing()
    _, questions = asked(make(t, put(1, "Swim"), {"steps": [{"do": "key", "text": key}]}, *[ADDED] * 5), SWIM)
    assert not questions and not t.saved


def test_a_failed_press_may_have_worked(make):
    t = listing()
    real = t.press

    def press(obs, e):
        real(obs, e)
        raise ActionError("the page did not answer")

    t.press = press
    task, _ = asked(make(t, put(1, "Swim"), click(3), *[ADDED] * 5), SWIM)
    assert len(t.saved) == 1, task.history


def test_the_day_is_corrected_before_the_button_is_pressed(make):
    t = listing("Log swim")
    t.form = {"Title": "", "Date (like 2026-05-31)": ""}
    a = make(t, put(1, "Swim"), put(2, "2026-12-28"), *[ADDED] * 4)
    _, _ = asked(a, "log a swim for January 8th 2027 at 9 am")
    assert all(s["Date (like 2026-05-31)"] == "2027-01-08" for s in t.saved), (t.saved, t.did)


def test_a_warning_beside_a_saved_entry_is_no_refusal(make):
    t = listing(clears=False)
    real = t.press

    def press(obs, e):
        real(obs, e)
        t.error = "Could not load the weather"

    t.press = press
    _, questions = asked(make(t, put(1, "Swim"), click(3), ADDED, ADDED, ADDED), SWIM)
    assert len(t.saved) == 1 and not questions


def test_a_button_that_opened_the_form_is_not_offered(make):
    t = listing("Add session")
    t.press = lambda obs, e: (t._go(e.label), t.form.setdefault("Title 2", ""))
    task, questions = asked(make(t, click(3), put(3, "Swim"), ADDED), SWIM)
    assert t.did.count("Add session") == 1 and not any("may not be saved" in q for q in questions) and task.outcome == "done", (t.did, task.history)


def test_a_page_that_saves_while_the_model_thinks_is_not_asked_about(make):
    t = listing()

    def late(cancel):
        t.saved.append(dict(t.form))
        t.form["Title"] = ""
        return ADDED

    _, questions = asked(make(t, put(1, "Swim"), late, ADDED), SWIM)
    assert not questions and len(t.saved) == 1


def test_a_form_that_was_kept_before_the_yes_is_not_sent_again(make):
    t = listing()
    a = make(t, put(1, "Swim"), ADDED, ADDED)
    task = a.submit(SWIM)
    until(lambda: a.state == "confirming")
    t.saved.append(dict(t.form))
    t.form["Title"] = ""
    a.submit("yes")
    task.finished.wait(5)
    assert len(t.saved) == 1, (task.result, task.history)



def desk(rows, press=None):
    """A form with choices. A row is (role, label, value, extras); a radio or toggle that is clicked is chosen."""
    t = FakeTarget()
    t.rows = [[r, n, v, {"form": 1, **(x[0] if x else {})}] for r, n, v, *x in rows]

    def observe():
        return Observation(t.tick, "App", "Desk", (0, 0, 800, 600), [
            Element(i + 1, r, n, v, (0, i * 30, 80, 20), pressable=r not in ("text", "textfield", "dropdown"),
                    editable=r in ("textfield", "dropdown"), **x) for i, (r, n, v, x) in enumerate(t.rows)])

    def set_text(obs, e, text):
        t._go(f"{e.label}={text}")
        row = next(r for r in t.rows if r[1] == e.label)
        row[2] = text + (" (options:" + row[2].partition(" (options:")[2] if " (options:" in row[2] else "")

    def pressed(obs, e):
        t._go(e.label)
        row = next(r for r in t.rows if r[1] == e.label)
        for r in t.rows:
            if e.role == "radio" and r[0] == "radio" and r[3].get("group") == e.group:
                r[2] = "checked" if r is row else "not checked"
            if e.chosen is not None and r[3].get("chosen") is not None and r[3].get("group") == row[3].get("group"):
                r[3]["chosen"] = r is row
        if e.role == "checkbox":
            row[2] = "not checked" if row[2] == "checked" else "checked"
        if press:
            press(t, e)

    t.observe, t.set_text, t.press = observe, set_text, pressed
    return t


ORDER = [("textfield", "Customer", ""), ("radio", "Collects", "checked", {"group": "Handover"}),
         ("radio", "We deliver", "not checked", {"group": "Handover"}), ("checkbox", "Gift wrap", "not checked"),
         ("button", "Place order", ""), ("button", "Cancel", "")]
PLACED = {"done": "The order was placed."}


def noting(a, **said):
    """Let the model say what the request says about each field, by label."""
    a.model.asked = []

    def note_down(system, user, schema, cancel=None):
        a.model.asked.append(user)
        lines = [line.partition(". ") for line in user.split("\n")[2:]]
        return {n: next((v for k, v in said.items() if text.startswith(k.replace("_", " "))), "not said")
                for n, _, text in lines}

    a.model.note_down = note_down
    a.model.prefers = lambda *x, **k: -2.0 if "Proposed" in x[1] else 1.0
    return a


def takes(t, e):
    """What the form says when it is sent."""
    if e.label == "Place order":
        t.sent = {r[3].get("group") or r[1]: r[1] if r[0] == "radio" else r[2] for r in t.rows
                  if r[0] != "button" and r[2] not in ("", "not checked")}
        t.rows = [["text", "Thank you, the order was added", "", {}]]


@pytest.mark.parametrize("presses", [True, False])
def test_a_wrong_choice_is_put_right_before_the_form_goes(make, presses):
    t = desk(ORDER, takes)
    a = noting(make(t, put(1, "Dunn"), *[click(5)] * presses, *[PLACED] * 4), Handover="We deliver", Customer="Dunn")
    task, _ = asked(a, "take an order for Dunn, we deliver it")
    assert t.sent == {"Customer": "Dunn", "Handover": "We deliver"} and task.outcome == "done", (t.did, task.result)
    assert len(a.model.asked) <= 2


def test_nothing_is_touched_when_the_form_is_right(make):
    t = desk(ORDER, takes)
    a = noting(make(t, put(1, "Dunn"), click(5), *[PLACED] * 3), Handover="Collects", Customer="Dunn")
    asked(a, "take an order for Dunn, she collects it")
    assert t.did == ["Customer=Dunn", "Place order"]


def test_a_guess_is_not_put_into_the_form(make):
    t = desk(ORDER, takes)
    a = noting(make(t, put(1, "Dunn"), click(5), *[PLACED] * 3), Handover="We deliver", Gift="yes")
    asked(a, "take an order for Dunn")
    assert t.did == ["Customer=Dunn", "Place order"]


def test_a_detail_that_does_not_stick_is_asked_about_once(make):
    t = desk(ORDER, takes)
    real = t.press

    def press(obs, e):
        if e.label == "We deliver":
            t._go(e.label)  # nothing happens
        else:
            real(obs, e)

    t.press = press
    a = noting(make(t, put(1, "Dunn"), click(5), click(5), *[PLACED] * 4), Handover="We deliver")
    task, questions = asked(a, "take an order for Dunn, we deliver it", "no")
    assert any("Collects" in q and "We deliver" in q for q in questions) and "Place order" not in t.did, (questions, t.did)
    assert task.outcome == "declined"


def test_the_right_record_is_opened_first(make):
    rows = [("button", "Biscuit", "", {"chosen": True, "form": 0}), ("button", "Olive", "", {"chosen": False, "form": 0}),
            ("textfield", "Medicine", ""), ("textfield", "Dose", ""), ("button", "Add to record", "")]

    def press(t, e):
        if e.label == "Olive":
            t.rows[2][2] = t.rows[3][2] = ""  # another record brings up an empty form
        if e.label == "Add to record":
            t.kept = [r[1] for r in t.rows if r[3].get("chosen")] + [t.rows[2][2]]
            t.rows[2][2] = ""

    t = desk(rows, press)
    a = noting(make(t, put(3, "fish oil"), click(5), put(3, "fish oil"), click(5), *[PLACED] * 3), Selected="Olive")
    task, _ = asked(a, "add fish oil to the medicines of Olive")
    assert t.kept == ["Olive", "fish oil"], (t.did, task.history)


def test_a_button_the_user_said_not_to_press_is_not_pressed(make):
    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", ""), ("button", "Add line", "")])
    a = make(t, put(1, "croissants"), click(3), *[{"done": "The line is filled in."}] * 4)
    task, questions = asked(a, "fill in a line for croissants but don't add it yet")
    assert t.did == ["Product=croissants"] and not questions, (t.did, questions)


def test_a_double_click_does_not_switch_back(make):
    t = desk([("checkbox", "Lamp", "not checked", {"form": 0})])
    asked(make(t, {"steps": [{"do": "double_click", "id": 1}]}, {"done": "The lamp is on."}), "turn on the lamp")
    assert t.did == ["Lamp"] and t.rows[0][2] == "checked"


def test_what_the_page_complains_about_is_passed_on(make):
    def press(t, e):
        t.rows = [r for r in t.rows if r[0] != "text"] + [["text", "When must it be ready?", "", {}]]

    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", ""), ("button", "Add line", "")], press)
    a = make(t, put(1, "rye"), click(3), *[{"done": "The rye loaves were added to the sheet."}] * 4)
    task, _ = asked(a, "add rye loaves to the sheet")
    assert task.outcome == "failed" and "When must it be ready?" in task.result, task.result


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_a_form_is_not_left_halfway(make, answer):
    def press(t, e):
        if e.label == "Next":
            t.rows = [["dropdown", "Hold for", "3 days (options: 3 days, 5 days)", {"form": 1}],
                      ["button", "Check in", "", {"form": 1}], ["button", "Back", "", {"form": 1}]]
        else:
            t.rows = [["text", "Parcel added", "", {}]]

    t = desk([("textfield", "Flat", ""), ("textfield", "Name", ""), ("button", "Next", "")], press)
    a = make(t, put(1, "6"), click(3), *[{"done": "The parcel is checked in."}] * 4)
    task, questions = asked(a, "check in a parcel for flat 6", answer)
    assert len(questions) == 1 and 'Press "Check in"' in questions[0], questions
    assert t.did.count("Check in") == (answer == "yes") and task.outcome == ("done" if answer == "yes" else "failed")


def test_filling_in_the_same_again_is_no_dead_end(make):
    t = desk(ORDER, takes)
    a = noting(make(t, put(1, "Dunn"), *[put(1, "Dunn")] * 2, *[PLACED] * 4), Handover="We deliver")
    task, _ = asked(a, "take an order for Dunn, we deliver it")
    assert t.did.count("Customer=Dunn") == 1 and task.outcome == "done", (t.did, task.result, task.history)
    assert t.sent == {"Customer": "Dunn", "Handover": "We deliver"}


def test_the_form_of_the_other_record_is_filled_in_the_same_way(make):
    rows = [("button", "Biscuit", "", {"chosen": True, "form": 0}), ("button", "Olive", "", {"chosen": False, "form": 0}),
            ("textfield", "Medicine", ""), ("textfield", "Dose", ""), ("button", "Add to record", "")]

    def press(t, e):
        if e.label == "Olive":
            t.rows[2][2] = t.rows[3][2] = ""
        if e.label == "Add to record":
            t.kept = [r[1] for r in t.rows if r[3].get("chosen")] + [t.rows[2][2], t.rows[3][2]]
            t.rows = [["text", "fish oil was added", "", {}]]

    t = desk(rows, press)
    a = noting(make(t, put(3, "fish oil"), put(4, "a spoon"), click(5), *[PLACED] * 3), Selected="Olive")
    task, _ = asked(a, "add a spoon of fish oil to the medicines of Olive")
    assert t.kept == ["Olive", "fish oil", "a spoon"], (t.did, task.history)


def twice(t, e):
    if e.label == "Add line":
        t.lines = [*getattr(t, "lines", []), (t.rows[0][2].partition(" (")[0], t.rows[1][2])]
        t.rows[0][2], t.rows[1][2] = "", ""
        t.rows.append(["text", f"{t.lines[-1][0]} added", "", {}])


def test_the_second_entry_is_not_overwritten_with_the_first(make):
    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", ""), ("button", "Add line", "")], twice)
    a = noting(make(t, put(1, "rolls"), put(2, "2"), click(3), put(1, "buns"), put(2, "12"), click(3),
                    *[{"done": "Both lines were added."}] * 4), Product="rolls", Quantity="2")
    asked(a, "add 2 rolls and 12 buns to the order")
    assert t.lines == [("rolls", "2"), ("buns", "12")], t.did


@pytest.mark.parametrize("words, button", [("go to the next photo", "Next"), ("show the next month", "Next month"),
                                           ("open the next chapter", "Next chapter")])
def test_paging_is_no_unfinished_form(make, words, button):
    def press(t, e):
        t.rows = [["text", "Number 2", "", {}], ["button", "Subscribe", "", {"form": 0}], *t.rows[1:]]

    t = desk([("text", "Number 1", ""), ("button", button, "", {"form": 0})], press)
    task, questions = asked(make(t, click(2), *[{"done": "The next one is shown."}] * 3), words)
    assert task.outcome == "done" and not questions, (task.result, questions)


def wizard(button="Check in"):
    def press(t, e):
        if e.label == "Next":
            t.rows = [["dropdown", "Hold for", "3 days (options: 3 days, 5 days)", {"form": 1}],
                      ["button", button, "", {"form": 1}]]
        else:
            t.sent = (t.rows[0][2].partition(" (")[0], e.label)
            t.rows = [["text", "Parcel added", "", {}]]

    return desk([("textfield", "Flat", ""), ("textfield", "Name", ""), ("button", "Next", "")], press)


def test_the_last_page_is_put_right_too(make):
    t = wizard()
    a = noting(make(t, put(1, "6"), click(3), *[{"done": "The parcel is checked in."}] * 4), Hold_for="5 days")
    asked(a, "check in a parcel for flat 6 and hold it for 5 days")
    assert t.sent == ("5 days", "Check in"), t.did


def test_a_button_that_changed_during_the_question_is_not_pressed(make):
    t = wizard("Pay $40")
    a = make(t, put(1, "6"), click(3), *[{"done": "The parcel is checked in."}] * 4)
    lines = []
    a.log = lines.append
    task = a.submit("check in a parcel for flat 6")
    until(lambda: a.state == "confirming")
    t.rows[1][1] = "Pay $4000"
    a.submit("yes")
    until(lambda: a.state == "confirming" or task.finished.is_set())
    assert "Pay $4000" not in t.did, t.did


def test_a_yes_does_not_skip_the_other_details(make):
    t = desk(ORDER, takes)
    real = t.press

    def press(obs, e):
        t._go(e.label) if e.label == "We deliver" else real(obs, e)

    t.press = press
    a = noting(make(t, put(1, "Dunn"), click(5), click(5), *[PLACED] * 4), Handover="We deliver", Gift="yes")
    _, questions = asked(a, "take an order for Dunn, we deliver it, with gift wrap")
    assert t.sent["Gift wrap"] == "checked" and len(questions) == 1, (t.sent, questions)


def test_a_question_elsewhere_after_success_is_no_complaint(make):
    def press(t, e):
        t.rows += [["text", "Thanks, we have your message", "", {}], ["text", "How did we do today?", "", {}]]

    t = desk([("textfield", "Name", ""), ("textfield", "Message", ""), ("button", "Leave message", "")], press)
    a = make(t, put(2, "The bread was great"), click(3), *[{"done": "I left the message."}] * 3)
    task, _ = asked(a, "leave a message for the shop saying the bread was great")
    assert task.outcome == "done", task.result


def test_the_same_value_again_and_again_ends_soon(make):
    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", ""), ("button", "Add line", "")])
    a = make(t, *[put(1, "rye")] * 40)
    task = a.submit("add rye loaves")
    until(lambda: a.state != "running" or task.finished.is_set())
    assert len(a.model.prompts) < 12


def test_the_same_form_is_not_sent_twice(make):
    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", ""), ("button", "Add line", "")], twice)
    a = noting(make(t, *[put(1, "rolls"), put(2, "9"), click(3)] * 2, *[{"done": "The rolls were added."}] * 4),
               Product="rolls", Quantity="9")
    task, _ = asked(a, "add nine rolls to the order")
    assert t.lines == [("rolls", "9")] and task.outcome == "done", (t.did, task.result, task.history)


def test_a_number_from_the_page_is_kept(make):
    t = desk([("text", "Your room: 214", ""), ("textfield", "Room number", ""), ("textfield", "Problem", ""),
              ("button", "Send report", "")], lambda t, e: setattr(t, "sent", t.rows[1][2]))
    a = noting(make(t, put(2, "214"), put(3, "shower is cold"), click(4), *[{"done": "The report was sent."}] * 3))
    asked(a, "report that the shower in my room is cold")
    assert t.sent == "214"


def test_opening_a_picker_is_no_refusal(make):
    t = desk([("button", "Date", "")], lambda t, e: t.rows.append(["text", "Select a date", "", {}]))
    task, _ = asked(make(t, click(1), *[{"done": "It is open."}] * 3), "open the date picker")
    assert task.outcome == "done", task.result


@pytest.mark.parametrize("words", ["fill in flat 6 and continue to the payment page", "put 6 as the flat and go to the next page"])
def test_a_request_that_ends_at_a_page_is_done_there(make, words):
    a = make(wizard("Place order"), put(1, "6"), click(3), *[{"done": "The next page is open."}] * 3)
    task, questions = asked(a, words)
    assert task.outcome == "done" and not questions, (task.result, questions)


def test_a_lookup_is_no_wizard(make):
    def press(t, e):
        t.rows += [["text", "Result: 20 pounds", "", {}], ["button", "Order a new card", "", {"form": 1}]]

    t = desk([("textfield", "Card number", ""), ("button", "Check balance", "")], press)
    a = make(t, put(1, "4417"), click(2), *[{"done": "The balance is 20 pounds."}] * 3)
    task, questions = asked(a, "check the balance of gift card 4417")
    assert task.outcome == "done" and not any("not finished" in q for q in questions), (task.result, questions)


def test_a_switch_that_was_set_is_not_switched_back(make):
    t = desk([("checkbox", "Hallway light", "checked", {"form": 0})])
    asked(noting(make(t, click(1), *[{"done": "The hallway light is now set."}] * 3), Hallway="yes"), "set the hallway light")
    assert t.did == ["Hallway light"]


def grooming(last="Confirm booking"):
    """Two pages; the last button brings back the first one, empty."""
    first = [("textfield", "Dog", ""), ("textfield", "Owner", ""), ("radio", "Small", "not checked", {"group": "Size"}),
             ("radio", "Large", "not checked", {"group": "Size"}), ("button", "Next: treatment", "")]

    def press(t, e):
        if e.label.startswith("Next"):
            t.page = [r[2] for r in t.rows]
            t.rows = [["dropdown", "Treatment", "Please choose (options: Please choose, Full groom)", {"form": 1}],
                      ["button", last, "", {"form": 1}]]
        elif e.label == last:
            t.booked = [*getattr(t, "booked", []), (*t.page[:3], t.rows[0][2].partition(" (")[0])]
            t.rows = [[r, n, v, {"form": 1, **(x[0] if x else {})}] for r, n, v, *x in first] + [
                ["text", f"{t.page[0]}, owner {t.page[1]}", "", {}]]

    return desk(first, press)


BOOKING = [put(1, "Pickle"), put(2, "Joanne Webb"), click(3), click(5), put(1, "Full groom"), click(2)]
PICKLE = [("Pickle", "Joanne Webb", "checked", "Full groom")]
BOOKED = {"done": "The booking for Pickle has been made."}
FOR_PICKLE = "book in a small dog called Pickle, the owner is Joanne Webb, for a full groom"


@pytest.mark.parametrize("again", [click(3), put(1, "Pickle"), put(2, "Joanne Webb")])
@pytest.mark.parametrize("last", ["Confirm booking", "Put in the book"])
def test_a_form_that_was_sent_is_not_begun_again(make, again, last):
    t = grooming(last)
    task, _ = asked(make(t, *BOOKING, *[again] * 3, *[BOOKED] * 3), FOR_PICKLE)
    assert t.booked == PICKLE and t.did[-1] == last, (t.did, task.history)
    if last.startswith("Confirm"):
        assert task.outcome == "done" and "left out" not in task.result, task.result
    else:  # nobody can tell what that button does
        assert "could not confirm" in task.result, task.result


def test_the_last_turn_is_for_the_report(make):
    t = grooming()
    task, _ = asked(make(t, *BOOKING, click(3), *[BOOKED] * 3, max_turns=7), FOR_PICKLE)
    assert task.outcome == "done" and t.booked == PICKLE, (task.result, task.history)


def test_running_out_of_turns_after_the_booking_says_so(make):
    t = grooming()
    task, _ = asked(make(t, *BOOKING, max_turns=6), FOR_PICKLE)
    assert task.outcome == "failed" and 'pressed "Confirm booking" and the page went on' in task.result, task.result
    assert t.booked == PICKLE


def test_running_out_of_turns_before_the_booking_is_giving_up(make):
    task, _ = asked(make(grooming(), *BOOKING[:4], max_turns=4), FOR_PICKLE)
    assert task.outcome == "failed" and task.result.startswith("Gave up"), task.result


def test_a_second_entry_may_share_details_with_the_first(make):
    t = grooming()
    second = [put(2, "Joanne Webb"), put(1, "Otto"), *BOOKING[1:]]
    task, _ = asked(make(t, *BOOKING, *second, *[{"done": "Pickle and Otto are booked in."}] * 4),
                    "book in Pickle and Otto, small dogs, the owner is Joanne Webb, for a full groom")
    assert t.booked == [*PICKLE, ("Otto", "Joanne Webb", "checked", "Full groom")], (t.did, task.history)


def test_two_equal_entries_that_were_asked_for_are_made(make):
    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", ""), ("button", "Add line", "")], twice)
    a = make(t, *[put(1, "rolls"), put(2, "9"), click(3)] * 2, *[{"done": "The rolls were added."}] * 4)
    asked(a, "add nine rolls to the order, and then the same again")
    assert t.lines == [("rolls", "9")] * 2, t.did


def test_a_second_entry_with_many_shared_details_first(make):
    def press(t, e):
        t.sent = [*getattr(t, "sent", []), tuple(r[2] for r in t.rows[:4])]
        for r in t.rows[:4]:
            r[2] = ""
        t.rows.append(["text", f"{t.sent[-1][3]}: {t.sent[-1][0]}", "", {}])

    t = desk([("textfield", n, "") for n in ("Owner", "Phone", "Street", "Dog")] + [("button", "Add dog", "")], press)
    one = [put(1, "Joanne Webb"), put(2, "0113 555"), put(3, "5 Elm Street"), put(4, "Pickle"), click(5)]
    a = make(t, *one, *one[:3], put(4, "Otto"), click(5), *[{"done": "Pickle and Otto were added."}] * 4)
    asked(a, "add the dogs Pickle and Otto for Joanne Webb, 0113 555, 5 Elm Street")
    assert [x[3] for x in t.sent] == ["Pickle", "Otto"], t.did


@pytest.mark.parametrize("page", ["list", "reference"])
def test_the_same_is_not_sent_again_through_another_page(make, page):
    form = [["textfield", "Product", "", {"form": 1}], ["textfield", "Quantity", "", {"form": 1}],
            ["button", "Add line", "", {"form": 1}]]

    def press(t, e):
        if e.label == "Add line":
            t.sent = [*getattr(t, "sent", []), (t.rows[0][2], t.rows[1][2])]
            t.rows = [["button", "New line", "", {}], ["text", "rolls x 9" if page == "list" else "PX12", "", {}]]
        else:
            t.rows = [[*r[:2], "", r[3]] for r in form]

    t = desk([("button", "New line", "")], press)
    a = make(t, *[click(1), put(1, "rolls"), put(2, "9"), click(3)] * 2, *[{"done": "The rolls were added."}] * 5)
    asked(a, "add nine rolls to the order")
    assert t.sent == [("rolls", "9")], t.did


def test_a_form_with_a_default_is_not_sent_again(make):
    def press(t, e):
        t.sent = [*getattr(t, "sent", []), (t.rows[0][2], t.rows[1][2])]
        t.rows[0][2], t.rows[1][2] = "", "1"
        t.rows.append(["text", "rolls added", "", {}])

    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", "1"), ("button", "Add line", "")], press)
    a = make(t, put(1, "rolls"), put(2, "9"), click(3), put(1, "rolls"), click(3), click(3),
             *[{"done": "The rolls were added."}] * 5)
    asked(a, "add nine rolls to the order")
    assert t.sent == [("rolls", "9")], t.did


def test_a_lookup_does_not_keep_the_number_from_the_next_form(make):
    def press(t, e):
        if e.label == "Look up":
            t.rows[0][2] = ""
            t.rows.append(["text", "Card 4417: Dunn, active", "", {}])
        else:
            t.sent = (t.rows[2][2], t.rows[3][2])

    t = desk([("textfield", "Card number", ""), ("button", "Look up", ""), ("textfield", "Card number", "", {"form": 2}),
              ("textfield", "Months", "", {"form": 2}), ("button", "Renew card", "", {"form": 2})], press)
    t.set_text = lambda obs, e, text: (t._go(text), t.rows[e.el - 1].__setitem__(2, text))
    a = make(t, put(1, "4417"), click(2), put(3, "4417"), put(4, "12"), click(5), *[{"done": "The card was renewed."}] * 4)
    asked(a, "look up card 4417 and renew it for 12 months")
    assert t.sent == ("4417", "12"), t.did


@pytest.mark.parametrize("then", ["please enter it once more", "I deleted that line, put it in for me after all"])
def test_new_words_after_sending_are_not_ignored(make, then):
    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", ""), ("button", "Add line", "")], twice)
    hold = {"done": "The rolls were added."}
    a = make(t, put(1, "rolls"), put(2, "9"), click(3), slow, put(1, "rolls"), put(2, "9"), *[hold] * 5)
    task = a.submit("add nine rolls to the order")
    until(lambda: getattr(t, "lines", None) and len(a.model.prompts) == 4)
    a.submit(then)
    until(lambda: t.did.count("Product=rolls") == 2)
    a.submit("stop")
    until(task.finished.is_set)


@pytest.mark.parametrize("undo", ["Undo", "Remove line"])
def test_an_entry_that_was_undone_was_not_made(make, undo):
    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", ""), ("button", "Add line", ""),
              ("button", undo, "")], lambda t, e: twice(t, e) if e.label == "Add line" else t.rows.pop())
    a = make(t, put(1, "rolls"), put(2, "9"), click(3), click(4), max_turns=4)
    task, _ = asked(a, "add nine rolls to the order")
    assert task.result.startswith("Gave up"), task.result


def test_the_next_page_may_ask_for_the_same(make):
    """Delivery and billing address, with a button that does not say that it leads on."""
    def press(t, e):
        t.sent = [*getattr(t, "sent", []), (e.label, t.rows[0][2], t.rows[1][2])]
        t.rows = [["textfield", "Street", "", {"form": 1}], ["textfield", "Town", "", {"form": 1}],
                  ["button", "Save billing address", "", {"form": 1}], ["text", "Delivery to 5 Elm Street", "", {}]]

    t = desk([("textfield", "Street", ""), ("textfield", "Town", ""), ("button", "Use this address", "")], press)
    page = [put(1, "5 Elm Street"), put(2, "Leeds"), click(3)]
    a = make(t, *page, *page, *[{"done": "Both addresses are set."}] * 4)
    asked(a, "set my delivery and billing address to 5 Elm Street, Leeds")
    assert t.sent == [(b, "5 Elm Street", "Leeds") for b in ("Use this address", "Save billing address")], t.did


def contacts(last="Save contact", keeps=False, says="{} was added", fields=("Name", "Town"), review=True):
    """Name and town, perhaps a page that only shows them, and back to the empty form."""
    def press(t, e):
        if e.label == "Next":
            t.now = [r[2] for r in t.rows[:2]]
            t.rows = [["text", f"{t.now[0]}, {t.now[1]}", "", {"form": 1}], ["button", last, "", {"form": 1}]]
        elif e.label == last:
            t.now = t.now if review else [r[2] for r in t.rows[:2]]
            t.sent = [*getattr(t, "sent", []), tuple(t.now)]
            t.rows = [["textfield", fields[0], "", {"form": 1}],
                      ["textfield", fields[1], t.now[1] if keeps else "", {"form": 1}],
                      ["button", "Next" if review else last, "", {"form": 1}], ["text", says.format(t.now[0]), "", {}]]

    t = desk([("textfield", n, "") for n in fields] + [("button", "Next" if review else last, "")], press)
    t.set_text = lambda obs, e, text: (t._go(f"{e.label}={text}"), t.rows[e.el - 1].__setitem__(2, text))
    return t


JOANNE = [put(1, "Joanne Webb"), put(2, "Leeds"), click(3)]
ADDED_HER = [{"done": "Joanne Webb was added."}] * 5


@pytest.mark.parametrize("last", ["Save contact", "Add contact", "Finish"])
def test_a_form_with_a_page_to_check_is_not_sent_twice(make, last):
    t = contacts(last)
    task, _ = asked(make(t, *[*JOANNE, click(2)] * 2, *ADDED_HER), "add the contact Joanne Webb from Leeds")
    assert t.sent == [("Joanne Webb", "Leeds")], (t.did, task.history)


@pytest.mark.parametrize("again", [[put(1, "Joanne Webb"), click(3)], JOANNE,
                                   [put(1, "Joanne"), *JOANNE]])
@pytest.mark.parametrize("keeps", [True, False])
def test_the_same_contact_is_not_sent_twice(make, again, keeps):
    t = contacts("Add contact", keeps, review=False)
    task, _ = asked(make(t, *JOANNE, *again, *ADDED_HER), "add the contact Joanne Webb from Leeds")
    assert t.sent == [("Joanne Webb", "Leeds")], (t.did, task.history)


def test_two_fields_of_one_name(make):
    t = contacts("Add guests", fields=("Name", "Name"), review=False)
    guests = [put(1, "Anna Dunn"), put(2, "Ben Dunn"), click(3)]
    asked(make(t, *guests * 2, *[{"done": "The guests were added."}] * 5), "add the guests Anna Dunn and Ben Dunn")
    assert t.sent == [("Anna Dunn", "Ben Dunn")], t.did


def test_a_default_that_is_typed_again_makes_no_other_entry(make):
    def press(t, e):
        t.sent = [*getattr(t, "sent", []), (t.rows[0][2], t.rows[1][2])]
        t.rows[0][2], t.rows[1][2] = "", "1"
        t.rows.append(["text", "rolls added", "", {}])

    t = desk([("textfield", "Product", ""), ("textfield", "Quantity", "1"), ("button", "Add line", "")], press)
    task, _ = asked(make(t, *[put(1, "rolls"), put(2, "1"), click(3)] * 2, *[{"done": "The rolls were added."}] * 5),
                    "add one bag of rolls to the order")
    assert t.sent == [("rolls", "1")] and task.outcome == "done", (t.did, task.result)


@pytest.mark.parametrize("says", ["Could not add {}, the server is busy", "No room is free for {}"])
def test_a_failure_that_names_the_entry_is_no_success(make, says):
    t = contacts("Add contact", says=says, review=False)
    task, _ = asked(make(t, *JOANNE, max_turns=3), "add the contact Joanne Webb from Leeds")
    assert task.result.startswith("Gave up"), task.result


def test_looking_at_the_list_makes_no_other_entry(make):
    form = [["textfield", "Name", "", {"form": 1}], ["textfield", "Town", "", {"form": 1}],
            ["button", "Add contact", "", {"form": 1}], ["button", "Manage contacts", "", {}]]

    def press(t, e):
        if e.label == "Add contact":
            t.sent = [*getattr(t, "sent", []), (t.rows[0][2], t.rows[1][2])]
        t.rows = [["button", "New contact", "", {}], ["text", "Joanne Webb", "", {}]] if e.label.startswith("Manage") else [
            [*r[:2], "", r[3]] for r in form]

    t = desk([tuple(r) for r in form], press)
    asked(make(t, *JOANNE, click(4), click(1), *JOANNE, *ADDED_HER), "add the contact Joanne Webb from Leeds")
    assert t.sent == [("Joanne Webb", "Leeds")], t.did


@pytest.mark.parametrize("how", ["Continue", "Next contact", "return"])
def test_whatever_sent_it_it_is_not_sent_twice(make, how):
    t = contacts("Add contact" if how == "return" else how, review=False)
    sends = {"left": "x", "steps": [{"do": "key", "text": "Return"}]} if how == "return" else click(3)

    def key(combo):
        t._go(combo)
        t.press(None, t.observe().elements[2])

    t.key = key
    a = make(t, *JOANNE[:2], sends, *JOANNE, click(3), *ADDED_HER)
    asked(a, "add the contact Joanne Webb from Leeds")
    assert t.sent == [("Joanne Webb", "Leeds")], t.did


def test_a_default_that_was_right_makes_no_other_entry(make):
    t = contacts("Add contact", keeps=True, review=False)
    t.rows[1][2] = "Leeds"
    asked(make(t, *[put(1, "Joanne Webb"), click(3)] * 3, *ADDED_HER), "add the contact Joanne Webb from Leeds")
    assert t.sent == [("Joanne Webb", "Leeds")], t.did


@pytest.mark.parametrize("says", ["{}: phone must have 7 digits", "Please enter a valid phone for {}", "York is full, {}"])
def test_a_refusal_that_empties_the_form_lets_it_be_filled_in_again(make, says):
    t = contacts("Add contact", says=says, review=False)
    asked(make(t, *JOANNE, *JOANNE[:2], *ADDED_HER), "add the contact Joanne Webb from Leeds")
    assert t.did.count("Name=Joanne Webb") == 2 and t.did.count("Town=Leeds") == 2, t.did


def test_what_was_taken_at_the_second_try_is_not_sent_twice(make):
    """The first try is refused for one detail only, so the other one is older."""
    def press(t, e):
        if t.rows[1][2] == "York":
            t.rows = [*t.rows[:3], ["text", "York is full", "", {}]]
        else:
            t.sent = [*getattr(t, "sent", []), (t.rows[0][2], t.rows[1][2])]
            t.rows = [[*r[:2], "", r[3]] for r in t.rows[:3]] + [["text", "Joanne Webb was added", "", {}]]

    t = desk([("textfield", "Name", ""), ("textfield", "Town", ""), ("button", "Add", "")], press)
    asked(make(t, put(1, "Joanne Webb"), put(2, "York"), click(3), put(2, "Leeds"), click(3), *JOANNE, *ADDED_HER),
          "add Joanne Webb to the course in York, or in Leeds if that is full")
    assert t.sent == [("Joanne Webb", "Leeds")], t.did
