"""Agent behaviour with a scripted model and a fake screen: interruption, steering, confirmation, honesty."""

import json
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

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


@pytest.fixture
def make():
    agents = []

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
