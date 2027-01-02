"""The control loop: observe, decide with the local model, check, act. Interruptible at every point."""

from __future__ import annotations

import base64
import json
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import claims, details, people, records, safety, seats, speech, whens
from .actions import (
    EXAMPLES,
    NEEDED,
    clipped,
    closing_schema,
    contexts,
    describe,
    pick_elements,
    render,
    schema,
    system_prompt,
    trim,
    unsupported_numbers,
)
from .actions import beside as row_text
from .types import ActionError, Element, Event, Observation, Stopped, Target

_QUESTION = re.compile(r"\?|^\W*(what|when|where|which|who|whose|why|how|is|are|was|were|does|do|did|has|have|can|tell|"
                       r"read|check|find|show|look)\b", re.I)
# How sure the model must be that a step is not called for before the task ends there. Every step that was needed in
# 100 recorded ones scored below this.
UNCALLED = 0.0
_PARTS = re.compile(r"\b(and|then)\b|,", re.I)  # more to have missed
SECOND_IDEA = -0.7  # after one such step the next idea has to be clearly called for
MAX_DROPS = 5  # scrolling gives a new screen, but must not go on for ever
UNCLEAR = "it changed something, but it is not clear what"  # never a reason to press more buttons
_GO_ON = "Go back to where it is listed and look for the button there"
_HELD = " -> not yet, "
_BASKET = re.compile(r"\b(basket|cart|trolley)\b", re.I)  # which mostly keeps a change at once
_AGREED = 0.8  # how clearly the model has to agree, so that the code may set a number; measured on 25 requests
_CLAIMED = "said it was finished, but"
_LEFT_OUT = " -> left out, the request does not call for it"
_SWITCHES = ("checkbox", "switch", "radio")
REPEATABLE = ("scroll", "wait", "key")

_OPENS = re.compile(r"\W*(log ?in|log ?on|sign ?in|search|find|go|look up)\b", re.I)


@dataclass
class Task:
    request: str
    added: list[str] = field(default_factory=list)
    history: list[str] = field(default_factory=list)
    counts: dict[tuple, int] = field(default_factory=dict)
    useless: dict[tuple, tuple] = field(default_factory=dict)  # (role, label, position) -> screen it did nothing on
    last_useless: bool = False
    left_out: list = field(default_factory=list)  # steps proposed on this screen that are not called for
    skipped: str = ""  # the last step left out, in words
    drops: int = 0  # steps left out since the last one that was called for
    record: claims.Record = field(default_factory=claims.Record)  # what was sent, saved, deleted, bought
    reminded: set = field(default_factory=set)  # named switches the model was asked about once
    unclear: dict[str, str] = field(default_factory=dict)  # kind -> the button that may have done it
    refused: list[str] = field(default_factory=list)  # steps that the screen said were not accepted
    guessed: set[str] = field(default_factory=set)  # kinds in `unclear` for which the button had no known word
    question: set[str] = field(default_factory=set)  # buttons of a question that the last press brought up
    unsaved: list[str] = field(default_factory=list)  # fields changed on this page and not kept yet, as far as is known
    filled: dict[str, str] = field(default_factory=dict)  # what was filled in, and nothing was pressed since
    known: set[str] = field(default_factory=set)  # what was on screen before that
    last: dict[str, str] = field(default_factory=dict)  # what was filled in when something was pressed
    kept: set[tuple[str, str]] = field(default_factory=set)  # everything that was filled in at such a moment
    last_by: str = ""  # the button that was pressed then
    again_by: str = ""  # that button, once the same form is filled in with something else that was asked for
    entry: dict[str, str] = field(default_factory=dict)  # what was filled in and chosen for it, over all its pages
    shapes: set[frozenset] = field(default_factory=set)  # and the fields and buttons that those pages had
    typed: set[tuple[str, str]] = field(default_factory=set)  # everything filled in for it, also what was replaced
    pairs: set[tuple[str, str]] = field(default_factory=set)  # the same, of all entries that were sent
    sent_as: set[frozenset] = field(default_factory=set)  # and the pages of those
    sent_by: list[str] = field(default_factory=list)  # and the buttons that sent them
    numbers: dict[str, str] = field(default_factory=dict)  # what the code set to the number that the user said
    reached: set[tuple[str, int]] = field(default_factory=set)  # the numbers that were seen after a + or - of a list
    was: dict[str, str] = field(default_factory=dict)  # what the fields said before they were filled in
    put_in: tuple = ()  # a button that changed a value on the page to the one entered, and the page after that
    closed: dict[str, str] = field(default_factory=dict)  # the entry that was sent, if the page shows that it took it
    closed_by: str = ""  # and the button that sent it
    ways: set[str] = field(default_factory=set)  # buttons pressed with nothing filled in, such as "Edit" of a row
    presses: int = 0  # how often something was pressed that may have taken what was filled in
    first: dict[tuple[str, str], int] = field(default_factory=dict)  # when each detail was first there at such a time
    latest: dict[tuple[str, str], int] = field(default_factory=dict)  # and when it last was
    over: bool = False  # it began to fill in the same form again after that
    offered: bool = False  # the user was asked whether to press the button that keeps it
    had: set[str] = field(default_factory=set)  # the fields among them that held something before
    sent: bool = False  # something was pressed that may have kept what was filled in, or the user was asked about it
    noted: dict[str, dict] = field(default_factory=dict)  # form -> what the request says about each of its fields
    righted: set[tuple[str, str]] = field(default_factory=set)  # details that were put right once
    entered: bool = False  # something was filled in or chosen, so a button may be the last one of a form
    left: str = ""  # the last button of a form, left for the user because they wanted to press it themselves
    put: dict[str, str] = field(default_factory=dict)  # all that was filled in so far, also in earlier steps of a form
    chosen: set[str] = field(default_factory=set)  # choices made since the last press of another button
    stepped: bool = False  # a press led from one part of a form to the next
    opened: str = ""  # the button that saves a record that was opened and not changed yet
    recounted: set[str] = field(default_factory=set)  # numbers between - and + that somebody has set
    starts: dict[str, int] = field(default_factory=dict)  # what they were before the first press
    steppers: set[str] = field(default_factory=set)  # the - and + buttons that were pressed
    seen: set[str] = field(default_factory=set)  # every text with a number that a page showed
    setting: bool = False  # whether the code itself is pressing + now
    misdirected: dict = field(default_factory=dict)  # how often a step was held back as being about another record
    waited: bool = False  # it waited once for a page that was still at it
    begun: int = 0  # how long the history was when the form was begun
    sent_back: tuple[str, str] = ("", "")  # the same if only the end of the task depends on it
    refusal: tuple[str, str] = ("", "")  # the button that the page did not accept, and what it said about it
    settled: dict[tuple, bool] = field(default_factory=dict)  # a detail in doubt -> whether it stays as it is
    midway: set[str] | None = None  # after "Next": the buttons that were on the page before it
    turned_down: set[str] = field(default_factory=set)  # buttons for which the screen said that something is missing
    approved: str = ""  # the button that the user just agreed to
    miscounts: int = 0  # steps held back because the number of people was not the one asked for
    blanks: int = 0  # times that saving an empty calendar entry was held back
    now: datetime = field(default_factory=datetime.now)  # what "tomorrow" is counted from
    mistimed: int = 0  # steps held back because of another day or time than the one asked for
    held: str = ""  # the button that saves, held back because of a wrong day or time and not pressed since
    own_time: bool = False  # the day and time on screen are the user's own affair now
    asked_time: bool = False  # the user was asked for the time that was missing
    time_reply: int = 0  # which of the things said, counted with the request, answers that
    unseated: int = 0  # steps held back because the seating asked for was not chosen
    own_count: bool = False  # the number of people on screen is the user's own affair now
    entry_over: bool = False  # the calendar entry was saved and something else was asked for since
    took_over: bool = False  # the user had control for a while and may have done some of it
    final: Observation | None = None  # the screen after an agreed step that left nothing more to fill in or press
    again: list = field(default_factory=list)  # what was left out before "done" was refused on this screen
    unbooked: bool = False  # it claimed a booking that nothing on screen confirms
    changes: int = 0  # steps that did more than open another page
    counted: bool = False  # the model was told once that there may be more to do
    since: int = 0  # steps with an effect since the user last said what to do
    unsure: bool = False  # the app did not say whether the last step worked
    may_ask: bool = True
    last_kind: str = ""
    effects: int = 0  # steps that visibly changed something
    dead_kinds: dict[str, int] = field(default_factory=dict)  # waits and keys that did nothing on this screen
    agreed: list[str] = field(default_factory=list)  # risky steps the user said yes to, that then worked
    rejected: int = 0  # times "done" was not believed
    result: str = ""
    outcome: str = ""  # done, declined, stopped, failed
    turns: int = 0
    started: float = field(default_factory=time.monotonic)
    first_action_s: float | None = None
    model_s: float = 0.0
    finished: threading.Event = field(default_factory=threading.Event)

    def fresh_words(self) -> None:
        """The user said something else, so what was found out about the form no longer holds."""
        self.righted.clear()
        self.settled.clear()
        self.refusal, self.sent_back, self.midway = ("", ""), ("", ""), None
        self.closed, self.over = {}, False
        self.chosen.clear()
        self.opened = ""

    @property
    def words(self) -> str:
        return " ".join([self.request, *self.added])

    @property
    def meaning(self) -> str:
        """The words of the request, with the verb that "I need a table for six" leaves out."""
        needs = "buy" in self.owed and any(map(claims.needs_booking, [self.request, *self.added]))
        return self.words + " (book it)" * needs

    @property
    def owed(self) -> dict[str, int]:
        return claims.owed([self.request, *self.added], entry=not self.entry_over)

    @property
    def missing(self) -> set[str]:
        """Kinds of step the user asked for that have not visibly happened."""
        return self.record.missing(self.owed)


_SIGNS_IN = re.compile(r"e-?mail|pass(word|code)|user ?name|\bpin\b|\bcode\b", re.I)
_UNFOLDS = re.compile(r"\b(more|advanced|options|filters?)\b", re.I)


class Agent:
    """One task at a time. `submit` and `handle` may be called from any thread."""

    def __init__(self, target: Target, model, log: Callable[[str], None] = print, max_turns: int = 30,
                 confirm_timeout: float = 60, trace: Path | None = None,
                 ears: speech.Ears | None = None):
        self.target, self.model, self.log = target, model, log
        self.max_turns, self.confirm_timeout, self.trace = max_turns, confirm_timeout, trace
        self.ears = ears or speech.Ears(None, log)
        self.system = system_prompt(target.actions)
        self.task: Task | None = None
        self._cv = threading.Condition(threading.RLock())
        self._state = "idle"  # idle, running, paused, confirming
        self._pause_why = ""
        self._answer: bool | None = None
        self._asked_at = self._deadline = 0.0  # when the open question was shown, and when silence becomes a no
        self._began: float | None = None  # when the utterance now being heard started
        self._cancel = threading.Event()  # stops the model and marks the current turn as void
        self._closed = False
        self._thread = threading.Thread(target=self._loop, name="agent", daemon=True)
        self._thread.start()

    # input from the user ----------------------------------------------------

    @property
    def state(self) -> str:
        return self._state

    def submit(self, text: str, began: float | None = None) -> Task | None:
        """A finished utterance or typed line. `began` is when the user started saying it."""
        text = text.strip()
        if not text:
            return self._resume_if("listening")
        with self._cv:
            word = speech.control(text)
            if self._state == "confirming" or (self._state == "paused" and self._pause_why == "confirm"):
                answer = speech.yes_no(text)
                if word != "stop":
                    if answer is None and word in ("wait", "resume"):
                        self._state = "confirming"  # not an answer; keep waiting for one
                        self._cv.notify_all()
                        return self.task
                    if answer and began is not None and began < self._asked_at:
                        self.log("that was said before the question, so it is not an answer. Yes or no?")
                        self._state = "confirming"
                        self._cv.notify_all()
                        return self.task
                    self._answer = bool(answer)
                    if answer is not None:
                        self._state = "confirming"
                        self._cv.notify_all()
                        return self.task
                    # Anything else declines the step and is treated as a new instruction below.
            if word == "stop":
                self._finish_locked("stopped", "Stopped.")
                return None
            if word == "wait":
                self._interrupt("wait")
                return self.task
            if self.task is None:
                if word == "resume" or speech.only_an_answer(text):
                    self.log("nothing is waiting for an answer")
                    self.target.hud("idle", "")
                    return None
                self.task = Task(text)
            elif word != "resume":
                did = claims.by_user(text, "plan" in self.task.owed)
                if "plan" in did or self.task.record.taken.get("plan") or "plan" in self.task.owed and (
                        self.task.took_over or self._pause_why == "takeover"):  # anything more is not it
                    self.task.entry_over = self.task.entry_over or not claims.plans.is_thanks(text)
                self.task.added.append(text)
                self.task.held = ""  # the user may have done it, or want something else now
                self.task.filled.clear()
                self.task.fresh_words()
                if did:
                    self.task.record.count(did)
                else:
                    self.task.record.forget(claims.owed([text], needs=False))  # "send it again" needs a new one
                self.task.since = 0
                self.task.counts.clear()
                self.task.unclear.clear()
                self.task.question = set()
                self._cancel.set()  # queued steps were planned for the old request
                self.target.halt("steer")
            elif self._state == "paused" and self._pause_why == "question":  # "go ahead" is the answer
                self.task.entry_over = self.task.entry_over or bool(self.task.record.taken.get("plan"))
                self.task.added.append(text)
                self.task.held = ""  # the user may have done it, or want something else now
                self.task.filled.clear()
                self.task.fresh_words()
                self.task.since = 0
            if self._pause_why == "takeover":  # the user may have done it
                self.task.record.maybe |= self.task.missing
                self.task.own_count = self.task.took_over = True
            self.task.left_out.clear()
            self.task.again.clear()
            self.task.drops = 0
            self._state = "running"
            self._cv.notify_all()
            return self.task

    def handle(self, ev: Event) -> None:
        """Events from the target or the microphone."""
        if ev.kind == "ptt":
            if ev.data.get("down"):
                self._began = time.monotonic()
                self._interrupt("listening")
                self.target.hud("listening", "Listening…")
        elif ev.kind == "partial":
            text = ev.data.get("text", "")
            self._began = self._began or time.monotonic()
            self._deadline = time.monotonic() + self.confirm_timeout  # an answer may be on its way
            self.target.hud("listening", text)
            if speech.partial_is_stop(text):
                self._interrupt("listening")
        elif ev.kind == "final":
            quick = ev.data.get("text", "")
            began, self._began = self._began, None
            if began is None and "ms" in ev.data:
                began = time.monotonic() - ev.data["ms"] / 1000
            if quick.strip() and self._state == "running":
                self._interrupt("listening")  # hands-free: hold still while working out what was said
            text = self.ears.best(quick, base64.b64decode(ev.data.get("pcm", "")))
            if text:
                self.log(f"you: {text}")
            self.submit(text, began)
            if not text and self._state == "idle":
                self.target.hud("idle", "")
        elif ev.kind == "takeover":
            self._interrupt("takeover")
            if self._state == "paused":
                self.log("paused: you have control. Say or type 'continue', or give a new instruction.")
                self.target.hud("idle", "You have control. Say “continue” to resume.")
        elif ev.kind == "stop":
            with self._cv:
                if ev.data.get("why") == "helper_exited":
                    self.log("The helper app has quit, so I can no longer hear or act. Restart voice-cua.")
                    self._finish_locked("failed", "The helper app has quit.")
                else:
                    self._finish_locked("stopped", "Stopped.")
        elif ev.kind == "error":
            self.log(f"helper error: {ev.data}")

    def close(self) -> None:
        with self._cv:
            self._closed = True
            self._finish_locked("stopped", "Closed.")
            self._cv.notify_all()
        self._thread.join(timeout=10)

    # state changes ----------------------------------------------------------

    def _interrupt(self, why: str) -> None:
        with self._cv:
            if self.task is None:
                return
            confirming = self._state == "confirming" or self._pause_why == "confirm"
            self._cancel.set()
            self.target.halt(why)
            if confirming:
                self._answer = self._answer and None  # a yes that was not used yet no longer counts
                # Nothing moves while a question is open, so only listening changes anything.
                self._state, self._pause_why = "paused" if why == "listening" else "confirming", "confirm"
            elif not (self._state == "paused" and why == "listening"):  # keep the reason that needs an answer
                self._state, self._pause_why = "paused", why
            self._cv.notify_all()

    def _resume_if(self, why: str) -> Task | None:
        """An empty utterance undoes the pause that listening caused, and nothing else."""
        with self._cv:
            if self._state == "paused" and self._pause_why == why:
                self._state = "running"
            elif self._state == "paused" and self._pause_why == "confirm":
                self._state = "confirming"
            self._cv.notify_all()
            return self.task

    def _finish_locked(self, outcome: str, text: str) -> None:
        self._cancel.set()
        self.target.halt(outcome)
        task, self.task = self.task, None
        self._state, self._pause_why = "idle", ""
        if task:
            task.outcome, task.result = outcome, text
            self.log(f"{outcome}: {text}")
            self.target.hud("done" if outcome == "done" else "error" if outcome == "failed" else "idle", text)
            task.finished.set()
        self._cv.notify_all()

    # worker -----------------------------------------------------------------

    def _loop(self) -> None:
        while True:
            with self._cv:
                self._cv.wait_for(lambda: self._closed or (self.task and self._state == "running"))
                if self._closed:
                    return
                task = self.task
                self._cancel.clear()
                self._pause_why = ""
                try:
                    self.target.arm()
                except Exception as e:  # noqa: BLE001
                    self._finish_locked("failed", f"Cannot take control: {e}")
                    continue
            try:
                while self.task is task and self._state == "running" and not self._cancel.is_set():
                    self._turn(task)
            except Stopped:
                # The reason arrives as an event. If none does, pause rather than fight for control.
                with self._cv:
                    if not self._cv.wait_for(lambda: self._cancel.is_set() or self._closed, timeout=0.5):
                        self._interrupt("takeover")
            except Exception as e:  # noqa: BLE001
                with self._cv:
                    if self.task is task and not self._cancel.is_set():
                        self._finish_locked("failed", f"{type(e).__name__}: {e}")

    def _check(self) -> None:
        if self._cancel.is_set():
            raise Stopped("interrupted")

    def _settle(self, limit: float = 1.5) -> Observation:
        """The screen once two looks in a row agree, or the latest look when time runs out."""
        end = time.monotonic() + limit
        obs = self.target.observe()
        while time.monotonic() < end:
            time.sleep(0.08)
            self._check()
            new = self.target.observe()
            if new.signature() == obs.signature():
                return new
            obs = new
        return obs

    def _turn(self, task: Task) -> None:
        # When it had begun to do the same again, only the report is missing.
        last = task.turns == self.max_turns and task.over and self._all_sent(task)
        if task.turns >= self.max_turns and not last:
            with self._cv:
                self._check()
                self._finish_locked("failed", self._gave_up(task))
            return
        task.turns += 1
        obs = self._settle()
        self._check()
        task.seen |= {e.label[:200] for e in obs.elements if not e.interactive and re.search(r"\d", e.label)}
        if task.starts:
            task.reached |= {(c.name, c.now) for c in records.counts(obs) if c.name in task.starts}
        shown = pick_elements(obs)
        now = obs.signature()
        ids = [i for i, e in enumerate(shown, 1) if e.interactive and e.enabled and not e.secure
               and task.useless.get(_key(e)) != now]
        off = task.left_out + [k for k in task.again if task.again.count(k) > 1]
        editable = [i for i in ids if shown[i - 1].editable and ("fill", _key(shown[i - 1])) not in off]
        ids = [i for i in ids if ("press", _key(shown[i - 1])) not in off]
        if task.miscounts:  # telling the model once is not always enough, so what would be held back is not offered
            texts = _booking(task, obs)
            ids = [i for i in ids if not people.objection(texts, {"do": "click"}, shown[i - 1], obs)]
        if task.unseated:
            texts, used = _seating(task)
            ids = [i for i in ids if not seats.objection(texts, {"do": "click"}, shown[i - 1], obs, used)]
        if task.mistimed:
            wish, used = _when(task), _pressed(task)
            ids = [i for i in ids if not whens.misses(wish, shown[i - 1], obs, used)]
        # Greedy decoding repeats itself, so what just did nothing is taken off the menu until something changes.
        limits = {"wait": 1, "key": 2, "open_url": 2, "open_app": 2, "menu": 3, "type": 2}
        allowed = tuple(a for a in self.target.actions if task.dead_kinds.get(a, 0) < limits.get(a, 99))
        if obs.more_above is False and obs.more_below is False:
            allowed = tuple(a for a in allowed if a != "scroll")
        focus = obs.focused
        readable = any(e.interactive for e in shown)
        # Typing needs somewhere to go: a field, or something unlisted such as a terminal or a drawing.
        if not (focus and (focus.editable or not focus.pressable)) and (editable or obs.complete and readable):
            allowed = tuple(a for a in allowed if a != "type")
        if task.effects == 0 or task.last_useless:  # there is nothing to wait for
            allowed = tuple(a for a in allowed if a != "wait")
        # Pointing at a screenshot is for things the list cannot name, or when the list has not helped.
        drawn = not obs.complete or any(e.role in ("picture", "image") for e in obs.elements)
        look = task.dead_kinds.get("look", 0) < 2 and (drawn or not readable or bool(task.dead_kinds))
        if obs.more_below and sum(task.dead_kinds.values()) >= 2:
            # Nothing visible helped, and there is more to see: look further instead of guessing.
            ids, editable, allowed, look = [], [], ("scroll",), False
        prompt = self._prompt(task, obs, shown)
        # With nothing readable, or a web page that is not readable yet, let the model see the screen.
        blind = not any(e.interactive for e in shown) or (not obs.complete and len(shown) < 40)
        image = None
        if blind:
            try:
                image = self.target.shot().image
            except ActionError:  # for example an app with no window; the list still says what is running
                look = False
        if not any(e.interactive for e in shown) and look and not obs.secure_input:
            # Only pointing at something in the picture makes sense here, not typing at nothing.
            allowed = tuple(a for a in allowed if a in ("scroll", "open_app", "open_url", "menu"))
        self.target.hud("thinking", task.words[-90:])
        t0 = time.monotonic()
        try:
            # One step that is not called for may just be a wrong idea; several in a row mean nothing is left to do.
            tries = 3 if _PARTS.search(task.words) else 2
            closing = len(task.left_out) >= tries or task.drops >= MAX_DROPS
            rules = closing_schema() if closing or last else schema(ids, editable, allowed, look, task.may_ask)
            out = self.model.decide(self.system, prompt, rules, image=image, cancel=self._cancel)
        except ValueError:  # the reply ran past the length limit
            task.rejected += 1
            if task.rejected > 3:
                raise
            task.history.append("gave a reply that was too long")
            return
        took = time.monotonic() - t0
        task.model_s += took
        self._check()
        self._write_trace(task, prompt, out, took)
        if "done" in out:
            if not task.waited and (text := claims.busy(obs)) and self._outwaits(task, text):
                return
            problem = self._doubt(task, obs, prompt, out)
            if problem:
                task.rejected += 1
                if task.rejected > 3 or problem == UNCLEAR:  # better an honest failure than a false "done"
                    with self._cv:
                        self._check()
                        self._finish_locked("failed", self._unsure_of(task))
                    return
                task.history.append(f"{_CLAIMED} {problem}")
                if problem.endswith(_GO_ON):
                    task.since = 0  # the way there may lead through steps that look uncalled for
                task.again += task.left_out  # what was left out twice is not offered a third time
                task.left_out.clear()  # it may take another step after all
                task.drops = 0
                return
            if self._restocked(task, obs):
                return
            if (task.filled or task.unsaved) and not self._sent_before(task) and self._wrong_in_form(task, obs):
                return
            if self._not_through(task, obs, out["done"]):
                return
            if self._only_filled_in(task, obs, out["done"]):
                if button := self._unpressed(task, obs, out["done"]):
                    return self._offer(task, obs, button, out["done"])
                if self._may_be_lost(task, out["done"]):
                    return
            if self._left_unsent(task, out["done"]):
                return
            if task.left and not claims.says_ready(out["done"]) and self._kept_back(task, task.left) and not (
                    task.took_over or task.left in _pressed(task)) and any(o.label == task.left for o in obs.elements):
                out["done"] = f'I filled in the form and left "{task.left[:60]}" for you to press.'
            with self._cv:
                self._check()  # a new instruction may have arrived while the model was finishing
                self._finish_locked("done", out["done"] + self._footnote(task, obs, closing))
        elif "ask" in out and out["ask"].strip() == EXAMPLES[2] and task.rejected < 3:
            task.rejected += 1
            task.may_ask = False  # until a step has been tried
            task.history.append("asked the example question, which nobody can answer")
        elif "ask" in out:
            self._ask(task, out["ask"])
        elif "look" in out:
            self._look(task, obs, out)
        else:
            self._steps(task, obs, shown, trim(out["steps"]))

    def _doubt(self, task: Task, obs: Observation, prompt: str, out: dict) -> str | None:
        """Why a claim to be finished is not believable. Small models say "done" too easily."""
        if out["done"].strip() == EXAMPLES[0]:
            return "that was the example text, not a report. Say what happened here"
        if skipped := self._skipped(task, obs):
            return skipped
        if (held := self._still_held(task, obs, out["done"])) and not claims.says_no(task.words, out["done"]):
            return held
        bad = None if claims.says_no(task.words, out["done"]) else whens.wrong(_when(task), obs)
        if bad and bad not in task.reminded:
            task.reminded.add(bad)
            return f"{bad}, and then finish the form"
        want = task.owed
        if task.record.maybe:
            task.record.count(claims.shown(task.record.maybe, obs))
        stuck = self._stuck(task, obs)
        missing = task.record.missing(want)
        if missing == {"buy"} and not (task.final or task.record.maybe) and claims.none_left(
                [task.request, *task.added], out["done"]):
            missing = set()
        if missing and not claims.says_no(task.words, out["done"]):
            verbs = " or ".join(claims.verb(k) for k in sorted(missing))
            if missing <= stuck:
                return UNCLEAR
            verbs = " or ".join(claims.verb(k) for k in sorted(missing - stuck))
            if stuck:
                done = " or ".join(f'"{task.unclear[k]}"' for k in sorted(stuck))
                return f"it was not {verbs} yet. Do that now, and do not press {done} again"
            if task.record.maybe & missing:
                return f"it is not clear whether it was {verbs}. Look for that on screen, and do not press it again"
            if task.record.opened & missing:
                return f"it was not {verbs} yet. Finish what is on screen"
            if not task.changes:
                return f"only pages were opened, and it was not {verbs} yet. {_GO_ON}"
            return f"it was not {verbs} yet. Press the button that does it"
        if not task.changes and not _QUESTION.search(task.words) and claims.claims_a_change(task.words, out["done"]):
            return f"only pages were opened, so nothing was changed yet. {_GO_ON}"
        if (keep := self._unkept(task, obs)) and keep not in task.reminded:
            task.reminded.add(keep)
            return f'"{task.unsaved[-1]}" was changed, but "{keep}" was not pressed, so press it to keep the change'
        labels = {e.label for e in obs.elements if e.role in ("button", "menuitem")}
        open_ = task.question and task.question <= labels and not _QUESTION.search(task.words)
        if open_ and not claims.says_no(task.words, out["done"]):
            return "a question on screen is still open. Answer it first"
        if (short := task.record.short(want)) and not task.counted:
            task.counted = True
            k, (n, m) = next(iter(short.items()))
            return f"only {n} of {m} was {claims.verb(k)}. If the rest is still to do, do it now"
        barred = set().union(*(claims.barred(t) for t in [task.request, *task.added])) - set(task.record.taken)
        if verb := claims.boasts(out["done"], barred):
            return f"nothing was {verb}, as the user wanted. Say what was done instead"
        task.unbooked = self._made_up(task, obs, out["done"])
        if task.unbooked:
            if task.refused:  # a press that may have worked must not be repeated
                return UNCLEAR
            return ("nothing on screen says that it was booked. If the form is not finished, finish it. Do not start "
                    "a new booking. If nothing was booked, say what was done instead")
        if not task.effects and not task.rejected and not _QUESTION.search(task.words):
            return "no step has been taken yet. Do what was asked, unless the screen shows that it is already so"
        seen = "\n".join(line for line in prompt.split("\n") if _CLAIMED not in line)  # a claim is not evidence
        if numbers := unsupported_numbers(out["done"], seen):  # never report an invented figure
            return f"{', '.join(numbers)} is not on screen. Find the real answer, scrolling if needed"
        asked = _QUESTION.search(task.words)  # an answer can be on screen whatever the last step did
        if asked or _repeated(task) or task.over and self._all_sent(task):
            return None
        if task.last_useless and (task.last_kind not in ("key", "link") or not task.effects):
            return "the last action changed nothing. Try another way, such as scrolling to find the right control"
        return None

    def _same_place(self, place: tuple, obs: Observation) -> bool:
        """Whether this is still the form it was. A choice may offer more or less after a new date."""
        app, url, window, controls = place
        kept = {c for c in controls if c in _controls(obs)}
        return (app, url, window) == (obs.app, obs.url, obs.window) and len(kept) * 10 >= len(controls) * 8

    def _amiss(self, task: Task, obs: Observation, at: Element | None) -> list[tuple[details.Row, str]]:
        """What a form does not say as the user asked for it, with what it should say."""
        note = getattr(self.model, "note_down", None)
        rows = details.form(obs, at)
        if note is None or not rows or len(rows) > details.MAX_ROWS or task.took_over or safety.only_asks(
                "" if task.added else task.request):
            return []
        request = " ".join([task.request, *(f"Then: {a}" for a in task.added)])
        ask, rules = details.blank_form(rows, request)
        if ask not in task.noted:
            t0 = time.monotonic()
            try:
                task.noted[ask] = note(details.SYSTEM, ask, rules, cancel=self._cancel)
            except ValueError:  # the reply ran past the length limit
                task.noted[ask] = {}
            task.model_s += time.monotonic() - t0
            self._check()
            self._write_trace(task, ask, task.noted[ask], time.monotonic() - t0)
        said, found = task.noted[ask], []
        for r, want in details.amiss(rows, said, request):
            if r.kind == "switch" and _used(task, r.at[0]):
                continue  # it was set on purpose
            if details.in_minutes(r, request) == want and r.label not in task.filled:
                continue  # it was there before, and it is not what the user is talking about
            if details.in_doubt(r, want, request, bool(task.kept), rows, said):
                if task.kept:
                    continue  # the request is about more than one, and this may be the other one
                if (key := (r.label, r.value, want)) not in task.settled:
                    task.settled[key] = self._keeps(r, want, request)
                    self._check()
                if task.settled[key]:
                    continue
            found.append((r, want))
        found += [(r, "") for r in details.unsaid(rows, said, request, task.seen)
            if task.filled.get(r.label) == r.value and r.label not in task.had]
        return found + [(r, "") for r in rows if r.kind == "text" and r.label in task.filled
                        and r.label not in task.had and task.filled[r.label] == r.value
                        and details.made_up(r.value)]

    def _outwaits(self, task: Task, text: str, limit: float = 4.0) -> bool:
        """Wait for a page that is still at it, such as "Contacting your bank...". Whether it went on."""
        task.waited, end = True, time.monotonic() + limit
        while time.monotonic() < end:
            time.sleep(0.1)
            self._check()
            if claims.busy(self.target.observe()) != text:
                self._settle()
                task.history.append(f'the page said "{text[:60]}" and has gone on since. Read what it says now')
                return True
        return False

    def _left_unsent(self, task: Task, report: str) -> bool:
        """End with the plain truth if the form is still open as it was filled in, or as the page sent it back."""
        taken = claims.says_taken(report, " ".join([task.words, *task.put.values()]))
        if not (task.filled or task.sent_back[0] or task.chosen or task.opened or taken and task.put):
            return False
        if self._sent_before(task) or self._leaves_it(task, report) or claims.leaves_open([task.request, *task.added]):
            return False
        obs = self._settle()  # the page may have taken it while the model was thinking
        label, said = task.sent_back if not task.filled else ("", "")
        step = claims.halfway(obs, task.filled, task.chosen, task.put, task.known, task.stepped,
                              taken and not task.sent, taken)
        if step is None and taken and not claims.reports_kept(task.final or obs, obs):
            step = claims.put_aside(obs, task.put, _pressed(task), task.known)
        if step is not None and not (self._forbidden(task, step) or clipped(step.label) in _pressed(task, task.begun)
                                     or set(task.filled) <= task.had and task.filled):
            text = f'I filled in the form, but did not press "{step.label[:60]}", so it is not finished.'
        elif task.opened and not task.filled and claims.says_done_to_it(report) and any(
                o.label == task.opened for o in obs.elements) and not _is_so(obs, task.words, report):
            text = f'I opened it, but changed nothing and did not press "{task.opened[:60]}", so it is not finished.'
        elif task.filled:
            e = claims.unsent(obs, task.filled, task.known)
            if e is None or self._forbidden(task, e) or (
                    set(task.filled) <= task.had and not claims.keeps_edit(e.label)):
                return False  # a setting may count as soon as it is changed
            text = f'I filled in the form, but did not press "{e.label[:60]}", so it is not finished.'
            if e.label in _pressed(task, task.begun):
                if claims.accepted(obs, task.known):
                    return False
                text = (f'I pressed "{e.label[:60]}", but the form is still open, so it may not be finished. '
                        "Please check it.")
        elif label and claims.still_in(obs, task.last, label) and any(o.label == said for o in obs.elements):
            text = f'I pressed "{label[:60]}", but the form is still open. It says: "{said[:120]}"'
        else:
            return False
        with self._cv:
            self._check()
            self._finish_locked("failed", text)
        return True

    def _wrong_in_form(self, task: Task, obs: Observation) -> bool:
        """Correct a form that was filled in and is still open, before the task is reported as finished."""
        touched = {*task.filled, *task.unsaved}
        at = next((o for o in obs.elements if o.interactive and o.label in touched), None)
        if at and self._recount(task, obs, at.form) is not obs:
            return True
        amiss = [x for x in self._amiss(task, obs, at) if (x[0].label, x[1]) not in task.righted] if at else []
        for r, want in amiss:
            if (obs := self._correct(task, obs, r, want)) is None:
                break
            if lost := self._lost(task, obs):
                self._refill(task, obs, lost)
                break  # the rest is looked at again
        return bool(amiss)

    def _recount(self, task: Task, obs: Observation, form: int) -> Observation | None:
        """Press + until the numbers that nobody has touched are the ones that the user said. None if the screen has to
        be looked at again."""
        if task.took_over or task.added or {*task.sent_by} - task.steppers or safety.only_asks(task.words):
            return obs  # what was added may have changed the number, and a second form may have its own
        for c, want in records.miscounted(obs, task.request, form, _described(task), task.starts):
            if c.name in task.recounted:
                continue
            task.recounted.add(c.name)
            at, things = details.Row(c.name or "Quantity", str(c.now)), _described(task)
            if not c.name and len(things) > 1 and len(said := records.counted(task.request, things)) == 1:
                at.label = f"Quantity of {said[0]}"
            if self._leans(at, str(want), task.request) < _AGREED:
                continue  # the words alone are no proof: "we have two children, book the course for Mia"
            self._check()
            if c.name in task.starts:  # the model pressed + as well, and some pages show that late
                self._cancel.wait(2)
                self._check()
                obs = self._settle()
                if (c := records.same_count(obs, c)) is None:
                    return None
                if c.now >= want:
                    continue
            self.log(f"  put right: {c.name or 'the number'} was {c.now}, and {want} was said")
            if (obs := self._step_to(task, obs, c, want)) is None:
                return None
        return obs

    def _step_to(self, task: Task, obs: Observation, c: records.Count, want: int) -> Observation | None:
        """Press + or - until a number is right. None if that did not work."""
        up = c.now < want
        while c.now != want:
            was = c.now
            if (obs := self._press_once(task, obs, c.up if up else c.down)) is None:
                return None
            now = records.same_count(obs, c)
            until = time.monotonic() + 2
            while now is not None and now.now == was and time.monotonic() < until:  # some pages ask a server
                self._cancel.wait(0.2)
                self._check()
                obs = self._settle()
                now = records.same_count(obs, c)
                if now is not None and now.now != was and task.last_useless:  # it only came late
                    task.last_useless, task.effects, task.since = False, task.effects + 1, task.since + 1
                    task.history[-1] = task.history[-1].replace("nothing visible changed", f"ok, it says {now.now} now")
            if now is None:
                return None
            by = now.now - was
            if by == 0 or (by > 0) != up or (want - was) % by or abs(by) > abs(want - was):
                if by:  # it goes in steps, so leave it as it was
                    self._press_once(task, obs, now.down if by > 0 else now.up)
                task.history.append(f'{c.name or "the number"} should be {want}, as the user asked. Check it first')
                return None
            c = now
        return obs

    def _restocked(self, task: Task, obs: Observation) -> bool:
        """Set the numbers of a list to how many there are now, as the user said, before the task is reported as
        finished."""
        if task.took_over or task.added or safety.only_asks(task.words):
            return False
        done = False
        again = [(c, int(task.numbers[c.name])) for c in records.counts(obs)  # the model changed it once more
                 if abs(int(task.numbers.get(c.name, c.now)) - c.now) == 1]
        for c, want in again or records.stated(obs, task.request):
            if not again and (c.name, want) in task.reached:  # this is the same thing in another list
                continue
            if (key := c.name + " again" * bool(again)) in task.recounted:
                continue
            task.recounted.add(key)
            row = details.Row(f"How many {c.name} there are", str(c.now))
            if not again and self._leans(row, str(want), task.request) < _AGREED:
                continue
            if c.name in task.starts:  # the model pressed as well, and some pages show that late
                self._cancel.wait(2)
            self._check()
            obs = self._settle()
            if (c := records.same_count(obs, c)) is None or c.now == want:
                continue
            self.log(f"  put right: {c.name} was {c.now}, and {want} was said")
            done = True
            if (after := self._step_to(task, obs, c, want)) is None:
                now = records.same_count(obs := self._settle(), c)
                says = f"It said {now.now} when I last looked" if now else "It may have changed"
                with self._cv:
                    self._check()
                    self._finish_locked("failed", f"I tried to change the number of {c.name} from {c.now} to {want}, "
                                                  f"but that did not work. {says}. Please check it." + "".join(
                        f" I did change the number of {k} to {n}." for k, n in task.numbers.items()))
                return True
            obs = after
            task.history.append(f"{c.name}: changed to {want}, as the user said")
            task.numbers[c.name] = str(want)
        return done

    def _press_once(self, task: Task, obs: Observation, at: Element) -> Observation | None:
        """Press a button of a number that the user said. There is nothing to ask, and it is no going in circles."""
        task.approved, before, task.setting = at.label, dict(task.counts), True
        try:
            return self._act(task, obs, {"do": "click"}, at)
        finally:
            task.approved, task.counts, task.setting = "", before, False

    def _wrong_record(self, task: Task, obs: Observation, step: dict, e: Element | None, what: str) -> bool:
        """Whether a step was held back because it is about another record than the user named, or a wrong field."""
        if task.took_over or e is None:
            return False
        said = _said(task)
        if records.only_an_article(step, e, said):
            problem, often = "it says that already. Go on with what is left", 2
        else:
            problem, often = records.other_record(step, e, obs, said), 1
        if not problem:
            problem = records.adds_instead(step, e, obs, said) or records.no_name(step, e, obs)
        if not problem and (right := records.instead_of_limit(step, e, obs, said)):
            self._not_the_limit(task, obs, e, right[0], what, records.only_a_limit(step, e, obs, said))
            return True
        if not problem and (other := records.other_row(step, e, obs, said)):
            self._other_row(task, obs, step, e, *other, what)
            return True
        if not problem or task.misdirected.get(key := _key(e), 0) >= often:
            return False
        task.misdirected[key] = task.misdirected.get(key, 0) + 1
        task.history.append(what + _HELD + problem)
        self.log(f"  held back: {what}, {problem}")
        return True

    def _other_row(self, task: Task, obs: Observation, step: dict, e: Element, right: Element, name: str, other: str,
                   done: bool, what: str) -> None:
        """Make a choice for the thing that the user said it about."""
        key = "row", right.label
        task.misdirected[key] = task.misdirected.get(key, 0) + 1
        if task.misdirected[key] > 4:
            return self._ask(task, f'I keep trying to set "{step["text"][:40]}" for the {name[:40]} as well. '
                                   "What should I do?")
        problem = f'the user said "{step["text"][:40]}" about the {other[:40]}, and not about the {name[:40]}'
        is_so = right.value.partition(" (options: ")[0].strip().lower() == step["text"].strip().lower()
        task.history.append(what + _HELD + problem + (". It is set there. Go on with what is left" if is_so else ""))
        self.log(f"  held back: {what}, {problem}")
        if not is_so:
            self._steps(task, obs, [right], [{"do": "fill", "text": step["text"], "id": 1}])
        if done:  # nothing else was said about it, so it is not offered again until something else was done
            task.left_out.append(("fill", _key(e)))
            task.drops += 1

    def _not_the_limit(self, task: Task, obs: Observation, e: Element, right: Element, what: str, problem: str
                       ) -> None:
        """Open the count of a thing in place of changing its limit. Told to, a small model tries the limit again."""
        key = "limit", right.label
        task.misdirected[key] = task.misdirected.get(key, 0) + 1
        if task.misdirected[key] > 4:  # better no change than one to the limit
            with self._cv:
                self._check()
                self._finish_locked("failed", "I stopped, because I kept ending up at a limit in place of how many "
                                              "there are. I left the limit as it was. Please check the count.")
            return
        opened = any(f'"{right.label}" -> ok' in h or f'"{right.label}" -> now' in h for h in task.history)
        task.history.append(what + _HELD + problem + (". It was opened already" if opened else ""))
        self.log(f"  held back: {what}, {problem}")
        if not opened:
            at = sorted((obs.elements.index(e), obs.elements.index(right)))
            beside = any(o.editable and o.value.strip() and o is not e and (
                at[0] < n < at[1] or abs(o.frame[1] - right.frame[1]) < 12)
                for n, o in enumerate(obs.elements))  # a number that the user left there
            if not task.effects and not task.filled and not beside and safety.only_opens(right.label):
                task.approved = right.label  # the user named this thing, and nothing was changed that it could save
            try:
                self._steps(task, obs, [right], [{"do": "click", "id": 1}])
            finally:
                task.approved = ""

    def _keeps(self, r: details.Row, want: str, request: str) -> bool:
        """Whether what the form says fits the request better after all."""
        return self._leans(r, want, request) <= 0

    def _leans(self, r: details.Row, want: str, request: str) -> float:
        """How much better another answer fits the request than what the form says. Asked both ways: "A" has it
        easier."""
        now, other = (self.model.prefers(details.SYSTEM, details.either(r, want, request, swapped), "B", "A",
                                         cancel=self._cancel) for swapped in (False, True))
        return now - other

    def _put_right(self, task: Task, obs: Observation, button: Element) -> tuple[Observation, Element] | None:
        """Correct the form before a button takes it. None if the screen has to be looked at again first."""
        if (after := self._recount(task, obs, button.form)) is not obs:
            if after is None or (again := _rematch(button, after)) is None:
                return None
            obs, button = after, again
        amiss = self._amiss(task, obs, button)
        if not amiss:
            return obs, button
        amiss.sort(key=lambda x: x[0].at[0].form == button.form)  # which record it is about comes before the form
        for r, want in amiss:
            if (r.label, want) in task.righted and not want:
                continue  # it seems to be needed
            if (r.label, want) in task.righted:
                question = (f'{r.label[:60]} is "{r.value[:40]}", but I understood "{want[:40]}". '
                            f'Press "{button.label[:40]}" anyway')
                if self._confirm(task, question, button.frame):
                    was, obs = obs, self._return_to(obs)
                    if not _still(was, obs, button, None)[1]:
                        task.history.append(f'"{button.label[:60]}"{_HELD}the screen changed. Look at it again')
                        return None
                    task.approved, button = button.label, _rematch(button, obs)
                    continue  # there may be more to put right
                with self._cv:
                    if self.task is task:
                        self._finish_locked("declined", f'OK, I did not press "{button.label[:60]}".')
                raise Stopped("declined")
            obs = self._correct(task, obs, r, want)
            if obs is None:
                return None
            again = _rematch(button, obs)
            if again is None:
                task.history.append(f'"{button.label[:60]}"{_HELD}the screen changed. Check the form and finish it')
                return None
            button = again
            if lost := self._lost(task, obs):
                if (obs := self._refill(task, obs, lost)) is None or (again := _rematch(button, obs)) is None:
                    return None
                task.righted &= {(r.label, want)}  # the other details start over with the empty form
                return self._put_right(task, obs, again)
        return obs, button

    def _all_sent(self, task: Task) -> bool:
        """Whether the last form was taken, with every step done that the user asked for, and nothing else begun."""
        return bool(task.closed) and not (
            self._differs(task) or task.missing or task.unclear or task.unsaved or task.took_over
            or task.midway is not None or task.refusal[0] or task.record.short(task.owed))

    def _gave_up(self, task: Task) -> str:
        if self._all_sent(task):
            return (f'I pressed "{task.closed_by[:60]}" and the page went on, but I could not tell whether '
                    "everything is done. Please check before trying again.")
        return f"Gave up after {task.turns} turns."

    def _starts_over(self, task: Task, obs: Observation, step: dict, e: Element | None) -> bool:
        """Whether this fills in a form again that was sent and came back empty, as small models do when nothing is
        left to do."""
        if e is None or not task.closed or self._differs(task) or task.took_over or _MORE.search(task.words):
            return False
        if _shape(obs, e) not in task.sent_as or any(
                o.form == e.form and o.editable and not _BLANK.match(o.value) and " (options: " not in o.value
                and (o.label, o.value.lower()) not in task.pairs and not _COUNTER.fullmatch(o.value)
                for o in obs.elements):
            return False  # another form, or one that is about something else
        if step["do"] == "fill":
            text = step["text"].strip().lower()
            same = (_BLANK.match(e.value) or e.value.lower() == text) and (e.label, text) in task.pairs
        elif step["do"] == "click" and e.role in _SWITCHES:
            same = e.value != "checked" and (e.label, "yes") in task.pairs
        else:
            same = step["do"] == "click" and task.over and details.is_final(e) and not task.filled  # it is empty
        return bool(same) and self._all_said(task)

    def _all_said(self, task: Task) -> bool:
        """Whether the request asks for nothing beyond the entry that was sent. Asked both ways: "A" has it easier."""
        key = ("all said", task.words, tuple(task.closed.items()))
        if key not in task.settled:
            t0 = time.monotonic()
            a, b = (self.model.prefers(details.CHECKS, details.anything_else(task.words, task.closed, swapped),
                                       "A", "B", cancel=self._cancel) for swapped in (False, True))
            task.settled[key] = a - b > details.SURE
            task.model_s += time.monotonic() - t0
            self._check()
        return task.settled[key]

    def _differs(self, task: Task) -> bool:
        """Whether what is filled in now is another entry than those that were sent."""
        return any((k, v.lower()) not in task.pairs and (
            v != "yes" or re.search(rf"\b{re.escape(k)}\b", task.words, re.I)) for k, v in task.entry.items())

    def _another(self, task: Task) -> bool:
        """Whether an earlier page of this form was filled in for something else that the user named, such as a second
        dog, since the last time that this page was sent."""
        since = min((task.latest.get((k, v.lower()), 0) for k, v in task.filled.items()), default=0)
        return any(n > since and k not in task.filled
                   and any(k2 == k and v2 != v and m <= since for (k2, v2), m in task.first.items())
                   and re.search(rf"\b{re.escape(v)}\b", task.words, re.I) for (k, v), n in task.first.items())

    def _sent_before(self, task: Task) -> bool:
        """Whether the form was taken, came back empty and was filled in with the very same again."""
        return bool(task.filled) and all((k, v.lower()) in task.kept for k, v in task.filled.items()) and not (
            _MORE.search(task.words) or self._another(task))

    def _lost(self, task: Task, obs: Observation) -> dict[str, str]:
        """What was filled in and is gone, as another record brings up a form of its own."""
        return {k: v for k, v in task.filled.items() if not any(o.label == k and o.value == v for o in obs.elements)}

    def _refill(self, task: Task, obs: Observation, lost: dict[str, str]) -> Observation | None:
        """Fill the same in again. None if that did not work."""
        for label, value in lost.items():
            task.filled.pop(label, None)
            at = [o for o in obs.elements if o.label == label and o.editable and o.enabled]
            text = value.partition(" (options: ")[0].strip()
            if len(at) == 1:
                obs = self._act(task, obs, {"do": "fill", "text": text}, at[0])
            if len(at) != 1 or not any(o.label == label and o.value.partition(" (options: ")[0].strip() == text
                                       for o in obs.elements):
                task.history.append(f'the screen changed and "{label[:60]}" is empty. Check the form and finish it')
                return None
        return obs

    def _correct(self, task: Task, obs: Observation, r: details.Row, want: str) -> Observation | None:
        """Set one detail as the user asked for it. None if that did not work."""
        task.righted.add((r.label, want))
        at, step = details.step(r, want)
        now = _rematch(at, obs) or at
        self.log(f'  put right: {r.label} was "{r.value}"')
        after = self._act(task, obs, step, now)
        if not details.shows(after, r, want):
            should = f'should be "{want[:60]}", as the user asked' if want else "was not said by the user"
            task.history.append(f'"{r.label[:60]}" {should}. Set it before going on')
            return None
        return after

    def _still_held(self, task: Task, obs: Observation, report: str) -> str | None:
        """Whether the button that had to wait for a correction was never pressed after it."""
        if claims.hands_off(task.words) or any(claims.barred(t) for t in [task.request, *task.added]) or (
                claims.not_possible(report)):
            return None
        if not task.held or task.took_over or task.own_time or task.record.taken or not any(
                o.label == task.held and o.interactive for o in obs.elements):
            return None
        return f'"{task.held}" had to wait and was not pressed since, so nothing is saved yet. Press it now'

    def _only_filled_in(self, task: Task, obs: Observation, report: str) -> bool:
        """Whether nothing was pressed that may have kept what was filled in, although the user wanted it kept."""
        kept = any(task.record.taken.values()) and not (task.turned_down or task.again_by)
        return not (not task.filled or task.sent or task.took_over or kept or safety.only_asks(task.words)
                    or claims.says_no(task.words, report) or claims.hands_off(task.words)
                    or any(claims.barred(t) for t in [task.request, *task.added])
                    or not claims.says_kept(task.words, report) and any(
                        details.is_final(e) and self._forbidden(task, e) for e in obs.elements))

    def _unpressed(self, task: Task, obs: Observation, report: str) -> Element | None:
        """The button that would keep what was filled in. One that was used before may only have opened the form."""
        e = None
        if claims.says_kept(task.words, report):
            e = claims.keeping(obs, task.filled, task.words, task.known, edits=set(task.filled) <= task.had)
        if e is None and task.had & set(task.filled) and claims.says_changed(task.words, report):
            e = claims.keeping(obs, task.filled, task.words, task.known, change=True)
        if e is None and not claims.not_possible(report) and not claims.remarked(obs, task.filled) and (
                not claims.only_fills(task.words)):
            e = details.ends(obs, task.filled)
        return None if e is None or e.label in self._used(task) or self._forbidden(task, e) else e

    def _forbidden(self, task: Task, e: Element) -> bool:
        texts = [task.request, *task.added]
        return claims.forbids(texts, e.label) or self._kept_back(task, e.label)

    def _kept_back(self, task: Task, label: str) -> bool:
        return task.entered and claims.kept_back([task.request, *task.added], label)

    def _not_through(self, task: Task, obs: Observation, report: str) -> bool:
        """Whether a form was refused, or left halfway, although it is reported as finished."""
        button, said = task.refusal
        if self._leaves_it(task, report) or claims.reports_kept(task.final or obs, obs):
            return False
        if button and said and any(e.label == said for e in obs.elements):
            with self._cv:
                self._check()
                self._finish_locked("failed", f'I pressed "{button[:60]}", but the page did not take it. It says: '
                                              f'"{said[:120]}"')
            return True
        if task.midway is None or task.filled:
            return False
        ends = [e for e in obs.elements if details.is_final(e) and e.enabled and e.label not in task.midway]
        asks = {e.form for e in obs.elements if e.enabled and (e.editable or e.role in _SWITCHES)}
        ends = [e for e in ends if e.form in asks - {0} or _FINISHES.match(e.label)]
        if not ends:
            task.midway = None  # nothing left to finish
            return False
        if len(ends) == 1:
            if (ready := self._put_right(task, obs, ends[0])) is None:
                return True
            obs, ends = ready[0], [ready[1]]
        task.midway = None
        if len(ends) != 1 or task.approved != ends[0].label and not self._confirm(
                task, f'it is not finished yet. Press "{ends[0].label}"', ends[0].frame):
            with self._cv:
                if self.task is task:
                    self._finish_locked("failed", "I did not get to the end of the form, so it may not be saved.")
            return True
        fresh, step, what = self._return_to(obs), {"do": "click"}, describe({"do": "click"}, ends[0], "")
        e = _rematch(ends[0], fresh)
        if e is None or not _still(obs, fresh, ends[0], None)[1]:
            task.approved = ""
            task.history.append(f"{what} -> skipped, the screen changed while waiting for the answer")
        elif not (self._miscounts(task, fresh, step, e, what) or self._mistimed(task, fresh, step, e, what)):
            task.approved = e.label
            try:
                self._act(task, fresh, step, e)
            finally:
                task.approved = ""
        return True

    def _leaves_it(self, task: Task, report: str) -> bool:
        """Whether nothing has to be kept: a question, a form to leave as it is, or a condition that was not met."""
        return (task.took_over or safety.only_asks(task.words) or claims.says_no(task.words, report)
                or claims.hands_off(task.words) or any(claims.barred(t) for t in [task.request, *task.added])
                or claims.not_possible(report) or claims.none_left([task.request, *task.added], report))

    def _used(self, task: Task) -> set[str]:
        return _pressed(task) - task.turned_down - {task.again_by}

    def _may_be_lost(self, task: Task, report: str) -> bool:
        """End with the plain truth if something was filled in and it is not clear what would keep it."""
        if not claims.says_either(task.words, report):
            return False
        obs = self._settle()  # the page may have saved it while the model was thinking
        label = claims.left_open(obs, task.filled, task.words, task.known, self._used(task), task.had)
        if label is None:
            return False
        with self._cv:
            self._check()
            self._finish_locked("failed", f'I filled in "{label[:60]}" but pressed no button that saves it, so it may '
                                          "not be saved. Please check it.")
        return True

    def _offer(self, task: Task, obs: Observation, e: Element, report: str) -> None:
        """Ask whether to press the button that would keep what was filled in. Only the user can tell whether it is the
        right one, so the model is not told to press it."""
        obs = self._settle()  # the page may have saved it while the model was thinking
        if (e := self._unpressed(task, obs, report)) is None:
            task.sent = True
            return
        task.offered = True
        not_kept = f'I filled in the form but did not press "{e.label}", so it may not be saved.'
        if whens.wrong(_when(task), obs):  # the model was told, and it is still another day or time
            with self._cv:
                self._check()
                self._finish_locked("failed", not_kept)
            return
        what = next(reversed(task.filled.values())).partition(" (options: ")[0].strip()[:40]
        if not self._confirm(task, f'what I filled in ("{what}") may not be saved yet. Press "{e.label}"', e.frame):
            with self._cv:
                if self.task is task:
                    self._finish_locked("declined", not_kept)
            raise Stopped("declined")
        fresh, step, what = self._return_to(obs), {"do": "click"}, describe({"do": "click"}, e, "")
        now = self._unpressed(task, fresh, report)
        task.sent = True  # once is enough
        if now is None or now.label != e.label or not _still(obs, fresh, e, None)[1]:
            task.history.append(f"{what} -> skipped, the screen changed while waiting for the answer")
        elif not (self._miscounts(task, fresh, step, now, what) or self._mistimed(task, fresh, step, now, what)):
            task.approved = now.label
            try:
                self._act(task, fresh, step, now)
            finally:
                task.approved = ""

    def _made_up(self, task: Task, obs: Observation, report: str) -> bool:
        """Whether the report claims a booking that was never made. The request may ask for one in words that `owed`
        does not know. A last step that the user agreed to may be the booking, whatever the screen calls it."""
        if "plan" in task.owed:
            return False  # that is checked by what was saved
        final = task.final and not claims.leads_on(task.final, obs, {"buy"}, "", task.words)  # or it loaded slowly
        return (claims.says_booked(task.words, report) and not task.record.taken.get("buy") and not task.took_over
                and not final and not claims.shown({"buy"}, obs) and not people.confirmed(obs))

    def _skipped(self, task: Task, obs: Observation, before: set[str] | None = None) -> str | None:
        """A switch on screen that the user named and nobody touched. Mentioned once each: it may be right already."""
        for e in obs.elements:
            if (e.role in _SWITCHES and e.enabled and _named(task, e) and not _used(task, e)
                    and e.label not in task.reminded
                    and (before is None or claims.comes_before(e.label, before, task.words))):
                task.reminded.add(e.label)
                state = e.value or "unknown"
                return f"{e.role} {e.label} was not used and is {state}. Change it now if it is not as asked"
        return None

    def _unkept(self, task: Task, obs: Observation) -> str | None:
        """The button that would keep a change made on this page, unless the user did not want that."""
        if not task.unsaved or claims.hands_off(task.words):
            return None
        if any(claims.barred(t) for t in [task.request, *task.added]):
            return None
        return claims.keeper(obs)

    def _stuck(self, task: Task, obs: Observation) -> set[str]:
        """What a final step may have done, without the screen saying so. More presses could only do harm."""
        if done := claims.shown(task.missing & set(task.unclear), obs):
            task.record.count(done)
        return task.missing & set(task.unclear)

    def _sends_more(self, task: Task, obs: Observation, step: dict, e: Element | None) -> bool:
        """Whether this would send something while nobody knows if the last press already did. Then the user has to
        look first: a second message cannot be taken back."""
        if "send" not in task.unclear or "send" not in self._stuck(task, obs):
            return False
        label = (e.label if e is not None else "") or step.get("text", "")
        if step["do"] == "key":
            return "send" not in task.guessed
        return claims.sends(label) and not (
            "send" in task.guessed and claims.finishes_send(label, task.unclear["send"], task.words))

    def _footnote(self, task: Task, obs: Observation, closing: bool) -> str:
        notes = [f"I left out: {task.skipped}"] if closing and task.skipped else []
        shown = {c.name: str(c.now) for c in records.counts(obs)}
        for k, n in task.numbers.items():
            but = f", but it says {shown[k]} now" if shown.get(k, n) != n else ""
            notes.append(f"I changed the number of {k} to {n}{but}")
        if keep := self._unkept(task, obs):
            notes.append(f'I did not press "{keep}", so the change may not be saved')
        for k, (n, m) in task.record.short(task.owed).items():
            notes.append(f"I only saw {n} of {m} being {claims.verb(k)}")
        return f" ({'. '.join(notes)}.)" if notes else ""

    def _unsure_of(self, task: Task) -> str:
        if verbs := " or ".join(claims.verb(k) for k in sorted(task.missing)):
            if pressed := next((task.unclear[k] for k in sorted(task.missing) if k in task.unclear), None):
                return (f'I pressed "{pressed}" and the screen changed, but I could not confirm that it was '
                        f"{verbs}. Please check before trying again.")
            if task.record.maybe & task.missing:
                return f"I tried, but could not confirm that it was {verbs}. Please check before trying again."
            return f"I could not confirm that it was {verbs}. Please check it."
        if task.unbooked:
            return "I could not confirm that anything was booked. Please check it."
        return "I could not confirm that this is finished. Please check it."

    def _prompt(self, task: Task, obs: Observation, shown: list[Element]) -> str:
        return "\n".join([*self._so_far(task, obs), "Elements now on screen:", render(obs, shown)])

    def _so_far(self, task: Task, obs: Observation) -> list[str]:
        lines = [f"Request: {task.request}"]
        lines += [f"The user then added: {a}" for a in task.added]
        if when := whens.hint(_when(task), task.now, task.words):
            lines.append(when)
        where = f"App: {obs.app} | Window: {obs.window}" + (f" | URL: {obs.url[:120]}" if obs.url else "")
        apps = self.target.apps()
        lines += [where] + ([f"Running apps: {', '.join(apps[:25])}"] if apps else [])
        happened = [h for h in task.history if _LEFT_OUT not in h]  # or the report would claim those too
        history = happened[-10:]
        first = len(happened) - len(history) + 1
        return lines + ["Done so far:"] + ([f"{first + i}. {h}" for i, h in enumerate(history)] or ["nothing yet"])

    def _leaves_out(self, task: Task, obs: Observation, step: dict, e: Element | None, what: str) -> bool:
        """Whether the request is already met and this step goes beyond it. Small models rarely notice that they are
        done, but they can tell whether one given step was asked for."""
        if not task.since or step["do"] in ("wait", "scroll"):
            return False
        if safety.only_asks("" if task.added else task.request):  # finding an answer takes looking around
            return False
        if not task.changes and task.missing and e is not None and e.role in ("link", "tab") and not any(
                o.role in ("button", "menuitem") and o.enabled and claims.serves(task.missing, {"do": "click"}, o)
                for o in obs.elements):
            return False  # nothing was done yet and nothing here does it, so it is still looking for the place
        if e is not None and task.unsaved and e.label in task.reminded and claims.keeps(e.label):
            return False
        if claims.serves(task.missing - set(task.unclear), step, e):
            return False
        # A control that the user named and that was not used yet, such as "Email notifications", is called for.
        if (e is not None and e.role != "link" and len(e.label) > 2 and e.label.lower() in task.words.lower()
                and not _used(task, e)):
            return False
        if e is not None and not task.sent and details.leads_on(step, e, obs, task.words) and not _used(task, e):
            return False
        risk = _risk(task, step, e, obs, None)
        if risk and not task.agreed and safety.asked_for(risk, task.meaning):  # the user decides about this one
            return False
        ask = "\n".join([*self._so_far(task, obs), "", NEEDED.format(what)])
        t0 = time.monotonic()
        score = self.model.prefers(self.system, ask, "no", "yes", cancel=self._cancel)
        task.model_s += time.monotonic() - t0
        self._check()
        if self.trace:
            self._write_trace(task, ask, {"uncalled": round(score, 2)}, time.monotonic() - t0)
        if score <= (SECOND_IDEA if task.left_out else UNCALLED):
            task.left_out.clear()
            task.drops = 0
            return False
        # What was filled in is still open, and this belongs to it.
        forms = {o.form for o in obs.elements if o.label in task.filled}
        still_open = (not task.sent or task.midway is not None) and not self._sent_before(task)
        if e is not None and still_open and (not forms or e.form in forms) and any(
                details.sets(r, want, step, e) for r, want in self._amiss(task, obs, e)):
            task.left_out.clear()
            task.drops = 0
            return False
        if e is not None and e.label == task.held:
            task.held = ""  # so do not insist on it either
        task.history.append(what + _LEFT_OUT)
        self.log(f"  not asked for, so left out: {what}")
        task.left_out.append(("fill" if step["do"] == "fill" else "press", _key(e)) if e is not None else what)
        task.skipped, task.drops = what, task.drops + 1
        return True

    def _miscounts(self, task: Task, obs: Observation, step: dict, e: Element | None, what: str) -> bool:
        """Whether a step was held back because it books for a number of people that was not asked for."""
        texts = _booking(task, obs)
        if not (problem := people.objection(texts, step, e, obs)):
            return self._unseated(task, obs, step, e, what)
        task.miscounts += 1
        if task.miscounts > 6:  # better no booking than one for the wrong number
            with self._cv:
                self._check()
                self._finish_locked("failed", "I stopped, because I could not set the number of people to "
                                              f"{people.asked(texts)}.")
        else:
            task.history.append(what + _HELD + problem)
            self.log(f"  held back: {what}, {problem}")
        return True

    def _unseated(self, task: Task, obs: Observation, step: dict, e: Element | None, what: str) -> bool:
        """Whether a step was held back because it goes past the choice of where to sit."""
        texts, used = _seating(task)
        if not (problem := seats.objection(texts, step, e, obs, used)):
            return False
        task.unseated += 1
        if task.unseated > 4:
            with self._cv:
                self._check()
                self._finish_locked("failed", "I stopped, because I could not choose the seating you asked for "
                                              f"({' or '.join(sorted(seats.asked(texts)))}).")
        else:
            task.history.append(what + _HELD + problem)
            self.log(f"  held back: {what}, {problem}")
        return True

    def _mistimed(self, task: Task, obs: Observation, step: dict, e: Element | None, what: str) -> bool:
        """Whether a step was held back because of the day or time. Asks the user when no time was given."""
        wish = _when(task)
        if not task.asked_time and whens.needs_time(wish, step, e, obs):
            task.asked_time, task.time_reply = True, len(task.added) + 1
            self._ask(task, "What time should it start?")
        if not (problem := whens.objection(wish, step, e, obs, _pressed(task))):
            return False
        task.mistimed += 1
        if task.mistimed > 12 or sum(problem in h for h in task.history) > 1:  # it does not help
            task.own_time = True
            self._ask(task, f"I could not set the day and time as I understood them: {problem}. What should I do?")
        task.history.append(what + _HELD + problem)
        self.log(f"  held back: {what}, {problem}")
        if e is not None and whens.moves_on(step, e, obs) and not whens.misses(wish, e, obs, _pressed(task)):
            task.held = e.label
        if not (fix := whens.repair(wish, step, e, obs, _pressed(task))):
            return True
        # What belongs there is known, so there is nothing to think about, and then the held step can go on.
        if e is None:
            at, text = fix
            self._act(task, obs, {"do": "click"} if text is None else {"do": "fill", "text": text}, at)
            return True
        place, only = (obs.app, obs.url, obs.window, _controls(obs)), [o for o in obs.elements if o.label == e.label]
        for _ in range(8):
            at, text = fix
            was, obs = obs, self._act(task, obs, {"do": "click"} if text is None else {"do": "fill", "text": text}, at)
            again = _rematch(e, obs)
            if (again is None or task.last_kind in ("failed", "refused") or task.last_useless and text is not None
                    or task.unsure or len(only) != 1 or not self._same_place(place, obs)
                    or whens.reset(wish, was, obs, at)
                    or [o.label for o in obs.elements].count(e.label) != 1):  # look at it again first
                return True
            if not whens.objection(wish, step, again, obs, _pressed(task)):
                if claims.hands_off(task.words) or any(claims.barred(t) for t in [task.request, *task.added]):
                    task.held = ""  # "but don't save it": never press it without being told to
                    return True
                if whens.backwards(wish, obs):
                    return True
                self._steps(task, obs, [again], [{**step, "id": 1}])
                return True
            if not (fix := whens.repair(wish, step, again, obs, _pressed(task))):
                return True
        return True

    def _steps(self, task: Task, obs: Observation, shown: list[Element], steps: list[dict]) -> None:
        near = contexts(obs, shown)
        before, idle = _controls(obs), 0
        planned = [(s, shown[s["id"] - 1], near.get(s["id"] - 1, "")) if "id" in s else (s, None, "") for s in steps]
        for i, (step, e, beside) in enumerate(planned):
            if i and step["do"] == "type" and steps[i - 1]["do"] == "type":
                return  # two texts in a row were meant for two fields; look again first
            if i and e is not None:  # the screen may have moved since the plan was made
                e = _rematch(e, obs)
                if e is None or beside and row_text(obs, e) != beside:
                    task.history.append(f"{describe(step, planned[i][1], beside)} -> skipped, no longer on screen")
                    return
            if not (task.own_time or task.took_over):
                step = whens.this_year(task.words, task.now, step, e)
            step = whens.corrected(_when(task), step, e, obs)
            if step["do"] == "fill" and e is not None and e.value and task.filled.get(e.label) == e.value and (
                    e.value.partition(" (options: ")[0].strip().lower() == step["text"].strip().lower()):
                idle += 1  # filled in again, as small models do when nothing is left to fill in
                if idle < len(planned):
                    continue
                task.last_useless = False
                if self._sent_before(task) or not self._wrong_in_form(task, obs):
                    what = describe(step, e, beside)
                    task.history.append(f"{what} -> it says that already. Go on with what is left")
                    task.useless[_key(e)] = obs.signature()
                    self._count(task, step, what, obs)
                return
            if self._wrong_record(task, obs, step, e, describe(step, e, beside)):
                return
            if self._miscounts(task, obs, step, e, describe(step, e, beside)) or self._mistimed(
                    task, obs, step, e, describe(step, e, beside)):
                return
            if self._starts_over(task, obs, step, e):
                what = describe(step, e, beside)
                task.history.append(f"{what}{_LEFT_OUT}")
                self.log(f"  sent already, so left out: {what}")
                task.left_out.append(("fill" if step["do"] == "fill" else "press", _key(e)))
                task.skipped, task.drops, task.over = "", task.drops + 1, True
                return
            texts, used = _seating(task)
            called_for = people.helps(_booking(task, obs), e, obs) or seats.helps(
                texts, e, obs, used) or whens.helps(_when(task), step, e, obs)
            if not called_for and self._leaves_out(task, obs, step, e, describe(step, e, beside)):
                return
            wanted = {k for k in task.missing if claims.serves({k}, step, e)}
            if wanted and (skipped := self._skipped(task, obs, wanted)):
                task.history.append(describe(step, e, beside) + _HELD + skipped)
                return
            if "plan" in wanted and task.blanks < 2 and (empty := claims.saves_blank(step, e, obs)):
                task.blanks += 1
                task.history.append(f'{describe(step, e, beside)}{_HELD}"{empty}" is still empty. Fill in the form '
                                    "with what the user asked for first")
                return
            if step["do"] == "double_click" and e is not None and (e.role in _SWITCHES or e.chosen is not None):
                step = {**step, "do": "click"}  # or it would be switched back
            if step["do"] == "click" and details.is_final(e):
                if self._forbidden(task, e):
                    if self._kept_back(task, e.label):
                        task.left = e.label
                    said = "refused: the user said not to do that yet. If the rest is done, say what is ready"
                    task.history.append(f"{describe(step, e, beside)} -> {said}")
                    task.last_useless, task.last_kind = False, "refused"
                    self._count(task, step, describe(step, e, beside), obs)
                    return
                if task.put_in == (e.label, obs.signature()) or self._sent_before(task) and (
                        e.label in task.sent_by or _shape(obs, e) in task.sent_as):
                    said = "refused: the same was sent already and it worked. Do not send it twice"
                    task.history.append(f"{describe(step, e, beside)} -> {said}")
                    task.last_useless, task.last_kind = False, "refused"
                    self._count(task, step, describe(step, e, beside), obs)
                    return
                ready = self._put_right(task, obs, e)
                if ready is None:
                    return
                obs, e = ready
            try:
                obs = self._act(task, obs, step, e, near=beside)
            finally:
                task.approved = ""
            if task.last_useless and step["do"] != "key":
                return  # the plan assumed an effect that did not happen
            if task.unsure or " -> skipped" in task.history[-1]:
                return  # look before doing anything that builds on it
            if _controls(obs) != before:
                return  # different controls: plan again with what is there now

    def _look(self, task: Task, obs: Observation, out: dict) -> None:
        if out["look"].strip() == EXAMPLES[1]:
            task.dead_kinds["look"] = 2
            task.history.append("tried to look for the example target -> not part of this request")
            return
        if self._leaves_out(task, obs, {"do": "look", "text": out["look"]}, None, f'{out["do"]} "{out["look"]}"'):
            return
        try:
            shot = self.target.shot()
        except ActionError as err:
            task.dead_kinds["look"] = task.dead_kinds.get("look", 0) + 1
            task.history.append(f"look for \"{out['look']}\" -> failed: {err}")
            return
        seen = self.target.observe()
        self._check()
        point = self.model.ground(shot.image, out["look"], cancel=self._cancel)
        self._check()
        step = {"do": out["do"], "text": out["look"]}
        if point is None:
            task.dead_kinds["look"] = task.dead_kinds.get("look", 0) + 1
            task.history.append(f"look for \"{out['look']}\" -> not found in the screenshot")
            return
        x, y, w, h = shot.frame
        x, y = x + point[0] * w, y + point[1] * h
        now = self.target.observe()  # finding the point took a while; judge what is under it now
        was, e = seen.at(x, y), now.at(x, y)
        if _place(seen, was) != _place(now, e):
            task.dead_kinds["look"] = task.dead_kinds.get("look", 0) + 1
            task.history.append(f"look for \"{out['look']}\" -> skipped, the screen changed meanwhile")
            return
        what = f'{out["do"]} "{out["look"]}"'
        if self._miscounts(task, now, {"do": out["do"]}, e, what) or self._mistimed(
                task, now, {"do": out["do"]}, e, what):
            return
        self._act(task, now, step, e, point=(x, y), before=shot.image)

    def _act(self, task: Task, obs: Observation, step: dict, e: Element | None,
             point: tuple[float, float] | None = None, near: str = "", before=None) -> Observation:
        """Check and run one step. Returns the settled screen afterwards."""
        what = describe(step, e if point is None else None, near)
        task.unsure, task.may_ask = False, True
        reason = safety.refuse(step, e, obs) or safety.meddles(step, e, "" if task.added else task.request)
        if reason:
            task.history.append(f"{what} -> refused: {reason}")
            task.last_useless, task.last_kind = True, "refused"
            task.dead_kinds[step["do"]] = task.dead_kinds.get(step["do"], 0) + 1
            return self._count(task, step, what, obs)
        risk = _risk(task, step, e, obs, point)
        if risk and (own := re.search(r'Return, which may trigger "(.+)"$', risk)) and self._kept_back(task, own[1]):
            task.left = own[1]
            task.history.append(f"{what} -> refused: the user said not to do that yet. If the rest is done, "
                                "say what is ready")
            task.last_useless, task.last_kind = False, "refused"
            return self._count(task, step, what, obs)
        # A form that is still there with its text was probably refused: the question says so, and it may go again.
        if risk and risk not in task.refused and self._sends_more(task, obs, step, e):
            with self._cv:
                self._check()
                self._finish_locked("failed", self._unsure_of(task))
            raise Stopped("unclear")
        if risk and not (e is not None and e.label == task.approved):
            again = safety.repeats(risk, task.agreed, task.request)
            if e is not None and e.label in task.question:  # "Retract for everyone", after "Retract" asked back
                again = False
            question = f"{risk} beside {near}" if near else risk
            question += f" again, after {task.agreed[-1]}" if again else ""
            if not again and risk in task.refused:
                question += " once more (nothing said that it was accepted the first time)"
            question += " (you did not mention this)" if safety.unasked(risk, task.meaning) else ""
            if not self._confirm(task, question, e.frame if e else None):
                with self._cv:
                    if self.task is task:
                        self._finish_locked("declined", f"OK, I did not {risk}" + (" again." if again else "."))
                raise Stopped("declined")
            fresh = self._return_to(obs)
            e, same = _still(obs, fresh, e, point)
            if not same or safety.refuse(step, e, fresh) or _risk(task, step, e, fresh, point) != risk:
                task.history.append(f"{what} -> skipped, the screen changed while waiting for the answer")
                return self._count(task, step, what, fresh)
            obs = fresh
        self._check()
        if step["do"] == "menu" or step["do"] == "key" and re.search(
                r"\b(return|enter)$|\b(cmd|command|ctrl|control|meta)\+s$", step.get("text", ""), re.I) or (
                e is not None and (e.label == task.held or step["do"] != "fill" and _SAVES.match(e.label))):
            task.held = ""  # this may save it, also when it is interrupted
        self.target.hud("acting", what, e.frame if e else None)
        self.log(f"  {what}")
        try:
            unsure = self._run(step, obs, e, point) is True
        except Stopped:
            self._cut_short(task, what, risk, step, e)
            raise
        except ActionError as err:
            task.history.append(f"{what} -> failed: {err}")
            task.last_useless, task.last_kind = True, "failed"
            task.sent = task.sent or bool(task.filled) and step["do"] not in ("fill", "type", "scroll")
            task.dead_kinds[step["do"]] = task.dead_kinds.get(step["do"], 0) + 1
            return self._count(task, step, what, self._settle())
        if task.first_action_s is None:
            task.first_action_s = time.monotonic() - task.started
        try:
            after = self._settle()
        except Stopped:
            self._cut_short(task, what, risk, step, e)
            raise
        # A form that refuses to be sent often only moves the focus to the empty field.
        same = after.signature() == obs.signature() or bool(risk) and claims.focus_only(obs, after)
        if same and unsure:
            same, task.unsure = False, True
            effect = "sent, but the app has not answered yet. Look at the screen and do not repeat it"
        elif same and before is not None and self._picture_changed(before):
            same = False
            effect = "ok, the picture changed"
        else:
            effect = _effect(obs, after)
        task.last_useless = same and step["do"] != "wait"
        # A link that changes nothing most likely leads to the page that is already open.
        task.last_kind = "link" if step["do"] == "click" and e is not None and e.role == "link" else step["do"]
        task.effects += not same
        task.since += not same
        if not same:
            known = sum(task.record.taken.values())
            task.record.note(step, e, risk, obs, after, unsure=task.unsure, plan="plan" in task.owed)
            told = sum(task.record.taken.values()) > known
            if (not told and e is not None and (e.editable or e.role in _SWITCHES) and _named(task, e)
                    and claims.comes_before(e.label, {"save"}, task.words)):
                task.record.forget({"save"})  # changed after saving, so it has to be saved again
        if not same:
            task.own_time = task.own_time or whens.taken(_when(task), step, e, obs, after)
            task.left_out.clear()
        task.again.clear()  # also after a press that a form ignored: it may need the field that was left out
        name = ((e.label if e is not None else "") or step.get("text", ""))[:60]
        if not same:
            task.changes += not claims.only_moved(step, e, obs, after)
            at = obs.focused if step["do"] == "type" else e
            if at is not None and (step["do"] in ("fill", "type") or step["do"] == "click" and at.role in _SWITCHES):
                if not told and not re.search(r"search|find|filter|sort", f"{at.role} {at.label}", re.I):
                    task.unsaved.append(at.label or at.role)
            elif step["do"] not in ("scroll", "wait"):  # "Add" has taken what was typed, or it is another page
                task.unsaved.clear()
            asks = risk and not told and (task.missing or not task.owed)
            task.question = claims.question(obs, after) if asks else set()
            # The way on may only show up later, on a slow page. A guess is also dropped when another step finds it.
            for k in [*task.unclear]:
                if (step["do"] == "wait" or k in task.guessed) and not risk and claims.leads_on(
                        obs, after, {k}, task.unclear[k] if k == "send" else "", task.words):
                    del task.unclear[k]
        self._keep_track(task, step, e, obs, after, what)
        if risk and not same and claims.bounced(obs, after):
            task.refused.append(risk)
            effect += ". It was not accepted, so read what the screen says"
        elif risk and not same:
            if told or not claims.still_filled(obs, after, name):
                task.agreed.append(risk)
                effect += ". The user agreed to this step and it worked, so do not start it over"
            else:  # accepted or not, nobody can tell
                task.refused.append(risk)
                effect += ". Nothing says that it was accepted, so read the screen"
            goes_on = (safety.consents(name) or re.search(r"\b(availability|location|near me)\b", name, re.I)
                              or claims.leads_on(obs, after, {"buy"}, name, task.words)
                              or not claims.serves({"buy"}, step, e) and claims.goes_on(after))
            task.final = None if goes_on or _sets_a_number(task, e, obs) else after
            kinds = {k for k in task.missing if claims.serves({k}, step, e)}
            if _sets_a_number(task, e, obs):
                kinds = set()  # no order is placed with "More copies"
            elif not kinds and not safety.consents(name):
                kinds = {claims.first(task.missing, task.words)}
                task.guessed |= kinds
            else:
                task.guessed -= kinds
            for k in kinds & task.missing if not told else ():
                if claims.leads_on(obs, after, {k}, name, task.words):
                    task.unclear.pop(k, None)
                else:
                    task.unclear[k] = name
        if same:
            kind = "look" if point is not None else step["do"]
            task.dead_kinds[kind] = task.dead_kinds.get(kind, 0) + 1
        else:
            task.dead_kinds.clear()
        if task.last_useless and e is not None and point is None:
            task.useless[_key(e)] = after.signature()
        task.history.append(f"{what} -> {effect}")
        texts = _booking(task, obs)
        if not same and not claims.bounced(obs, after):
            task.own_count = (task.own_count or people.done_with(texts, e, obs, risk)
                              or bool(risk) and people.made(obs, after))
        if people.helps(texts, e, obs) and people.moved(obs, after) or whens.leafs(
                _when(task), step, e, obs) and after.signature() != obs.signature():
            return after  # setting a counter from 2 to 8 takes six presses of one button
        return self._count(task, step, what, after)

    def _keep_track(self, task: Task, step: dict, e: Element | None, before: Observation, after: Observation,
                    what: str = "") -> None:
        """Remember what was filled in, until something is pressed that might have kept it."""
        news = claims.reports_kept(before, after)
        if e is not None:
            for c in records.counts(before):
                if any((e.el, e.label) == (b.el, b.label) for b in (c.up, c.down)):
                    task.starts.setdefault(c.name, c.now)
                    task.steppers.add(e.label)
        if task.setting or not news and _sets_a_number(task, e, before):
            return  # a choice in the form, and no sign that it was sent
        task.sent = task.sent or news
        if after.signature() != before.signature() and (step["do"] in ("fill", "type") or e is not None and (
                e.role in _SWITCHES or e.chosen is not None)):
            task.refusal = "", ""  # what was missing may be there now
            task.entered = task.entered or not (e and re.search(r"\b(search|find|look up|filter)", e.label, re.I))
        elif details.is_final(e):
            task.refusal = "", ""
            if _OPENS.match(e.label):
                task.entered = False  # what was filled in only led to the next page
            known = {o.label for o in before.elements if o.role == "button"}
            begun = task.filled or any(o.form == e.form and o.role in _SWITCHES and _used(task, o)
                                       for o in before.elements if e.form)
            begun = begun and not _TO_A_PAGE.search(task.words)
            task.midway = known if begun and _ON.match(e.label) and not news else None
        if step["do"] in ("scroll", "wait") or step["do"] == "key" and step.get("text", "").lower() in (
                "tab", "shift+tab"):
            return
        if after.signature() != before.signature():
            task.opened = ""
        if step["do"] in ("fill", "type") and not news and "\n" not in step.get("text", ""):
            at = before.focused if step["do"] == "type" else e
            if at is not None and at.editable and not re.search(
                    r"search|find|filter|sort", f"{at.role} {at.label}", re.I):
                now = same.value if (same := _rematch(at, after)) else ""  # other lines may have a field of that name
                task.was.setdefault(at.label, at.value.strip())
                task.entry[at.label] = now.partition(" (options: ")[0].strip()
                task.typed.add((at.label, task.entry[at.label].lower()))
                task.shapes.add(_shape(before, at))
                if not task.filled:
                    task.known, task.had = {o.label for o in before.elements if not o.editable}, set()
                    task.begun = len(task.history)
                task.filled.pop(at.label, None)
                task.put.pop(at.label, None)
                if now.strip() and now != at.value:
                    task.filled[at.label] = task.put[at.label] = now
                    old = task.last.get(at.label, "")
                    if task.sent and not task.offered and old and not at.value.strip() and _both(
                            old, now, task.words) and (at.label, now.lower()) not in task.kept:
                        task.sent, task.again_by = False, task.last_by
                    if at.value.strip() and not _BLANK.match(at.value):
                        task.had.add(at.label)
            return
        if not news and step["do"] == "click" and e is not None and (
                e.role in _SWITCHES or e.chosen is not None or _PICKS.fullmatch(e.label)):
            if after.signature() != before.signature():
                task.entry[e.label] = "yes"
                if e.role in _SWITCHES or e.chosen is not None:
                    task.chosen.add(e.label)
                if not task.filled and len(task.chosen) == 1:
                    task.known, task.begun = {o.label for o in before.elements if not o.editable}, len(task.history)
                task.typed.add((e.label, "yes"))
                task.shapes.add(_shape(before, e))
            return  # a choice in the form, such as a day
        if e is not None and not news and (claims.refused(before, after, task.filled) or e.label in task.turned_down
                                           and after.signature() == before.signature()):
            task.turned_down.add(e.label)
            begun = task.filled or any(o.form == e.form and o.role in _SWITCHES and _used(task, o)
                                       for o in before.elements if e.form)
            if begun and _rematch(e, after) is not None:
                task.refusal = e.label, claims.complaint(before, after, task.filled) or task.refusal[1]
            task.sent = False
            return
        if after.signature() != before.signature():
            gone = {o.label for o in before.elements if o.editable or o.role in _SWITCHES} - {
                o.label for o in after.elements}
            led_on = gone & {*task.filled, *task.chosen} and not _OPENS.match(e.label if e is not None else "")
            left = news or e is None or e.role == "link" or claims.final(e.label) or bool(
                task.filled) and all(_SIGNS_IN.search(k) for k in task.filled)
            more = task.filled and not left and not _UNFOLDS.search(e.label) and {
                o.label for o in after.elements if o.editable or o.role in _SWITCHES} - {
                o.label for o in before.elements}  # the next part opened below this one
            task.stepped = not left and (task.stepped or bool(led_on or more))
            task.opened = "" if left else claims.opened(e, before, after)
            if left or e.submits or "\n" in step.get("text", "") or claims.answered(before, after, e, task.put):
                task.put.clear()  # it may have been sent, also with the Enter key
            task.chosen.clear()
        task.sent = task.sent or bool(task.filled) or step["do"] in ("fill", "type")
        task.sent_back = ("", "")
        if task.filled:
            if details.is_final(e) and not news and claims.still_in(after, task.filled, e.label):
                if said := claims.objection(before, after):
                    task.sent_back = e.label, said
            now = {(k, v.lower()) for k, v in task.filled.items()}
            task.kept |= now
            task.presses += 1
            task.first = {**dict.fromkeys(now, task.presses), **task.first}
            task.latest |= dict.fromkeys(now, task.presses)
            task.sent_as |= {_shape(before, o) for o in before.elements
                             if o.editable and o.value and task.filled.get(o.label) == o.value}
            task.sent_by.append(e.label if e is not None else "")
            task.last, task.last_by, task.again_by = dict(task.filled), e.label if e is not None else "", ""
            task.righted.clear()  # the next form starts over
        if task.entry and details.is_final(e) and after.signature() != before.signature():
            edits = any(records.changes(x) for x in _pressed(task))  # otherwise it may be one more of something
            task.put_in = (e.label, after.signature()) if edits and _replaced(
                before, after, task.entry, task.was) else ()
            if news or not _ON.match(e.label):  # there is more of it after "Next"; the last page may only show it
                task.closed = task.entry if _taken(before, after, task.entry, news) else {}
                task.pairs |= task.typed
                task.sent_as |= task.shapes | {_shape(before, e)}
                task.closed_by = e.label
                task.entry, task.shapes, task.typed, task.over = {}, set(), set(), False
                task.was.clear()
        elif e is not None and not task.entry and after.signature() != before.signature():
            if what not in task.ways:
                task.closed = {}  # that may have undone it
            task.ways.add(what)
        task.filled.clear()

    def _cut_short(self, task: Task, what: str, risk: str | None, step: dict, e: Element | None) -> None:
        """The user interrupted during or just after a step. It may have happened, so it must not be forgotten."""
        task.history.append(f"{what} -> interrupted, but it may have happened. Check the screen before repeating it")
        task.effects += 1
        task.last_useless = False
        task.own_time = task.own_time or whens.moves_on(step, e, None)  # what is on screen now may be the next form
        task.record.maybe |= {k for k in task.missing if claims.serves({k}, step, e)}
        if whens.moves_on(step, e, None) and "plan" in task.owed:
            task.unsaved.clear()  # it may be saved, so do not insist on saving
        task.sent = task.sent or bool(task.filled)
        if risk:
            task.agreed.append(risk)

    def _return_to(self, obs: Observation) -> Observation:
        """Typing "yes" in a terminal brings the terminal to the front. Go back to the app that was asked about."""
        fresh = self._settle()
        if (fresh.app, fresh.bundle) != (obs.app, obs.bundle):
            try:
                self.target.open_app(obs.app)
            except ActionError:
                return fresh
            fresh = self._settle()
        return fresh

    def _picture_changed(self, before) -> bool:
        try:
            return _pixels_differ(before, self.target.shot().image)
        except ActionError:
            return False

    def _count(self, task: Task, step: dict, what: str, obs: Observation) -> Observation:
        """Stop the model from going round in circles."""
        same_screen, anywhere = (what, obs.signature()), (what,)
        for key in (same_screen, anywhere):
            task.counts[key] = task.counts.get(key, 0) + 1
        limits = (4, 12) if step["do"] in REPEATABLE else (2, 4)
        if task.counts[same_screen] > limits[0] or task.counts[anywhere] > limits[1]:
            self._ask(task, f"I keep trying to {what} and it is not getting further. What should I do?")
        return obs

    def _run(self, step: dict, obs: Observation, e: Element | None, point) -> bool | None:
        """True when the app did not say whether the step worked."""
        t, do, text = self.target, step["do"], step.get("text", "")
        if do in ("click", "double_click", "right_click"):
            button, count = ("right", 1) if do == "right_click" else ("left", 2 if do == "double_click" else 1)
            if point is not None:
                t.click(*point, button=button, count=count)
            elif do == "click" and e.pressable:
                return t.press(obs, e)
            else:
                t.click(*e.center, button=button, count=count)
        elif do == "fill":
            t.set_text(obs, e, text)
        elif do == "type":
            t.type(text)
        elif do == "key":
            t.key(safety.normalize_combo(text))
        elif do == "scroll":
            t.scroll(text)
        elif do == "open_app":
            t.open_app(text)
        elif do == "open_url":
            t.open_url(text)
        elif do == "menu":
            return t.menu([p.strip() for p in text.split(">") if p.strip()])
        elif do == "wait":
            if self._cancel.wait(1.0):
                raise Stopped("interrupted")
        return None

    def _confirm(self, task: Task, risk: str, highlight) -> bool:
        with self._cv:
            self._check()
            self._answer, self._state = None, "confirming"
            self.target.halt("confirm")  # nothing may move while we wait
            self.log(f"confirm: {risk}? Say or type yes or no.")
            self.target.hud("confirm", f"{risk}? Say “yes” or “no”.", highlight)
            self._asked_at = time.monotonic()
            self._deadline = self._asked_at + self.confirm_timeout
            while self.task is task and self._answer is None and not self._closed:
                if self._state == "paused":  # the user is speaking; time runs again afterwards
                    self._cv.wait()
                    self._deadline = time.monotonic() + self.confirm_timeout
                elif not self._cv.wait(timeout=max(0, self._deadline - time.monotonic())) \
                        and time.monotonic() >= self._deadline and self._answer is None:
                    self._answer = False
                    self.log("no answer, so I will not do it")
            if self.task is not task or self._closed:
                raise Stopped("task ended")
            answer = bool(self._answer)
            if task.added and self._state == "running" and self._cancel.is_set() and not answer:
                raise Stopped("redirected")
            self._state, self._pause_why = "running", ""
            self._cancel.clear()
            self.target.arm()
            return answer

    def _ask(self, task: Task, question: str) -> None:
        with self._cv:
            self._check()
            # Whatever the answer to any other question is, it may be about another day or time.
            task.own_time = task.own_time or len(task.added) + 1 != task.time_reply
            task.history.append(f"asked the user: {question}")
            self.log(f"question: {question}")
            self._interrupt("question")
            self.target.hud("confirm", question)
        raise Stopped("waiting for the user")

    def _write_trace(self, task: Task, prompt: str, out: dict, took: float) -> None:
        if self.trace:
            with self.trace.open("a") as f:
                f.write(json.dumps({"turn": task.turns, "s": round(took, 2), "prompt": prompt, "out": out}) + "\n")


def _pixels_differ(a, b) -> bool:
    """Whether two screenshots differ in more than noise. Catches changes that no element reports."""
    from PIL import ImageChops

    small = [i.convert("L").resize((320, 200)) for i in (a, b)]
    return sum(ImageChops.difference(*small).histogram()[24:]) > 12


def _key(e: Element) -> tuple:
    return e.role, e.label, round(e.frame[0]), round(e.frame[1])


def _booking(task: Task, obs: Observation) -> list[str]:
    """What the user said, for as long as the booking is still to be made and the number of people is clear."""
    texts = [task.request, *task.added]
    task.own_count = task.own_count or people.settled(obs, task.history)
    return [] if task.own_count or people.unsure(texts, obs, task.history) else texts


def _when(task: Task) -> whens.Wish:
    """The day and time the user asked for, for as long as nothing was saved and the user has not taken over."""
    over = task.own_time or task.took_over or any(task.record.taken.values())
    if over or safety.only_asks("" if task.added else task.request):
        return whens.Wish()
    return whens.asked([task.request, *task.added], task.now, task.time_reply)


def _seating(task: Task) -> tuple[list[str], set[str]]:
    """What the user said, as long as the seating is still to be chosen, and the controls used so far."""
    over = task.took_over or task.record.taken.get("buy")
    texts = [task.request, *task.added]
    if seats.settled(task.history):  # only a place named in the last answer still counts
        texts = ["a table", *task.added[-1:]]
    return [] if over else texts, _pressed(task)


_SAVES = re.compile(r"\W*(save|book|reserve|confirm|schedule|submit|complete|finish|done|create|send|update|request)\b|"
                    r"\W*(add|ok|okay|set)\W*$|\W*add (it |this )?to\b", re.I)


# A day, a time or a length to choose with a button.
_BLANK = re.compile(r"\W*$|\W*(select|choose|pick|please|none)\b", re.I)  # a list in which nothing is chosen
_ON = re.compile(r"\W*(next|continue|proceed|go on)\b", re.I)  # to the next page of the same form
_TO_A_PAGE = re.compile(r"\b(continue|proceed|(next|\w+) (page|step|screen|section))\b", re.I)  # the request ends there
_FINISHES = re.compile(r"\W*(finish|submit|confirm|place|send|check in|save|book|add|complete|done|register|enrol|"
                       r"apply|pay|order)\b", re.I)
_MORE = re.compile(r"\b(twice|again|two|three|both|each|another|copies|times|(once|one) more|the same|repeat)\b",
                   re.I)
_COUNTER = re.compile(r"\W*[01]\W*")  # where a number starts
_FAILED = re.compile(r"\b(no|not|none|cannot|sorry|error|failed|unable|already|un\w*able|wrong|again|must|needs?|"
                     r"required|in(valid|complete|correct)|please|missing|full|taken|too|only|limit\w*|declined|rejected|"
                     r"refused|closed|exceed\w*|at (least|most)|sold out|enter|check|choose)\b|n't\b|\?", re.I)
_PICKS = re.compile(r"\W*((mon|tues?|wed(nes)?|thu(rs)?|fri|sat(ur)?|sun)(day)?\b|\d{1,2}\b|"
                    r"(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|"
                    r"oct(ober)?|nov(ember)?|dec(ember)?)\b|[ap]m\b|½|h(ours?|rs?)?\b|min(ute)?s?\b|"
                    r"[\s,.:–-])+", re.I)


def _both(one: str, other: str, words: str) -> bool:
    """Whether a request names two different things in different places, like "add milk and eggs"."""
    one, other = sorted((v.partition(" (options: ")[0].strip().lower() for v in (one, other)), key=len, reverse=True)
    left, n = re.subn(rf"(?<!\w){re.escape(one)}(?!\w)", " ; ", words.lower())
    return bool(one and other and one != other and n and re.search(rf"(?<!\w){re.escape(other)}(?!\w)", left))


def _shape(obs: Observation, e: Element) -> frozenset:
    """What tells the form of an element from others: the names of its fields and buttons."""
    return frozenset((o.role, _name(o)) for o in obs.elements if o.form == e.form and (
        o.editable or o.role == "button" and (o.form or details.is_final(o)) and o.chosen is None))


def _taken(before: Observation, after: Observation, entry: dict[str, str], news: bool) -> bool:
    """Whether the page took an entry: its fields are empty or gone, and it says so or shows what was entered."""
    still = {(o.label, o.value) for o in after.elements if o.editable and not _COUNTER.fullmatch(o.value)}
    if any(v and (k, v) in still for k, v in entry.items()):
        return False
    had = {o.label for o in before.elements}
    texts = [o.label.lower() for o in after.elements if not o.editable and o.label not in had]
    if any(_FAILED.search(x) for x in texts):
        return False
    return news or any(len(v) > 1 and v != "yes" and v.lower() in x for v in entry.values() for x in texts)


def _replaced(before: Observation, after: Observation, entry: dict[str, str], was: dict[str, str]) -> bool:
    """Whether the page now shows a value that was entered in the place of the one that the field had before, such as 7
    for 15 in a list, with the form still open. Then a value was corrected and nothing was added, so the same press
    again can do no good. A total that began at 0 may have been added to."""
    old, new = (Counter(o.label for o in x.elements if not o.interactive and o.label) for x in (before, after))
    came, went = new - old, old - new
    fields = {(o.label, o.value.partition(" (options: ")[0].strip()) for o in after.elements if o.editable}
    return came.total() == went.total() == 1 and any(
        v in came and (k, v) in fields and was.get(k) in went and not _COUNTER.fullmatch(was[k])
        for k, v in entry.items())


def _is_so(obs: Observation, words: str, report: str) -> bool:
    """Whether a field already says what was asked for, or only the form itself was wanted."""
    values = [e.value.partition(" (options: ")[0].strip() for e in obs.elements if e.editable]
    return bool(re.search(r"\bedit(ing)?( mode)?\b", words, re.I)) or any(
        v and all(re.search(rf"(?<![\w.]){re.escape(v)}(?!\w|\.\d)", s, re.I) for s in (words, report))
        for v in values)


def _sets_a_number(task: Task, e: Element | None, obs: Observation) -> bool:
    """Whether a press on - or + only filled in a form, which another button sends."""
    return e is not None and e.label in task.steppers and e.form > 0 and not _BASKET.search(task.words) and any(
        o.form == e.form and details.is_final(o) for o in obs.elements)


def _said(task: Task) -> str:
    return " ".join([task.request, *task.added])


def _described(task: Task) -> list[str]:
    """What was filled in, until the form is closed."""
    return list(dict.fromkeys(v.partition(" (options: ")[0] for v in [
        *task.filled.values(), *task.entry.values()] if v and v != "yes"))




def _pressed(task: Task, since: int = 0) -> set[str]:
    """The labels of the controls used so far."""
    return {m[1] for h in task.history[since:] if " -> " in h and _LEFT_OUT not in h and _HELD not in h
            and not re.search(r"-> (failed|refused|skipped)", h) and (m := re.search(r'"([^"]+)"', h.split(" -> ")[0]))}


def _named(task: Task, e: Element) -> bool:
    return len(e.label) > 2 and bool(re.search(rf"\b{re.escape(e.label)}(?!\w)", task.words, re.I))


def _used(task: Task, e: Element) -> bool:
    return any(" -> " in h and f'"{e.label}"' in h.split(" -> ")[0] and _LEFT_OUT not in h and _HELD not in h
               for h in task.history)


def _repeated(task: Task) -> bool:
    """Whether the last step changed nothing because it had already worked before."""
    steps = [h.split(" -> ", 1) for h in task.history if " -> " in h and _LEFT_OUT not in h and _HELD not in h
             and _CLAIMED not in h]
    if not steps or not task.record.taken or safety.several(task.words) or not steps[-1][0].startswith("click"):
        return False
    return any(s[0] == steps[-1][0] and s[1].startswith(("ok", "now ")) for s in steps[:-1])


def _name(e: Element) -> str:
    """The label without its numbers, so that "Cart (1)" is still the button that said "Cart (0)"."""
    return re.sub(r"\d+", "#", e.label)


def _place(obs: Observation, e: Element | None) -> tuple:
    """Where a point is, ignoring numbers, so that a running clock in the title does not count as a change."""
    return obs.app, re.sub(r"\d+", "#", obs.window), e and (e.role, _name(e), round(e.frame[0]), round(e.frame[1]))


def _controls(obs: Observation) -> set[tuple[str, str]]:
    return {(e.role, _name(e)) for e in obs.elements if e.interactive and e.enabled}


def _risk(task: Task, step: dict, e: Element | None, obs: Observation, point) -> str | None:
    risk = safety.needs_confirmation(step, e, obs, task.words)
    if (risk is None and task.unsaved and e is not None and e.role == "button" and step["do"] == "click"
            and e.label in task.reminded and not claims.saves(e.label)):  # it was only pointed out by this program
        risk = f'click "{e.label[:60]}" to keep the change to "{task.unsaved[-1][:40]}"'
    if risk is None and point is not None:
        risk = safety.needs_confirmation({**step, "do": "look"}, e, obs, task.words)
    return risk


def _still(old: Observation, new: Observation, e: Element | None, point) -> tuple[Element | None, bool]:
    """The element in the new screen, and whether a yes given for the old screen still means the same thing."""
    if (new.app, new.bundle) != (old.app, old.bundle):
        return e, False
    if point is not None:
        return e, new.signature() == old.signature()
    if e is not None:
        found = _rematch(e, new)
        if found is None or found.label != e.label:  # exactly: "Pay $40" is not "Pay $4000"
            return e, False
        return found, row_text(new, found) == row_text(old, e)
    focus = [(o.focused.role, o.focused.label) if o.focused else None for o in (old, new)]
    return None, new.window == old.window and focus[0] == focus[1]


def _rematch(e: Element, obs: Observation) -> Element | None:
    """The same element in a newer look at the screen: same role and label, closest position."""
    name = _name(e)
    same = [n for n in obs.elements if n.role == e.role and _name(n) == name and n.enabled and n.interactive]
    if not e.label:  # position is all that identifies it
        same = [n for n in same if abs(n.frame[0] - e.frame[0]) < 4 and abs(n.frame[1] - e.frame[1]) < 4]
    return min(same, key=lambda n: abs(n.frame[0] - e.frame[0]) + abs(n.frame[1] - e.frame[1]), default=None)


def _effect(before: Observation, after: Observation) -> str:
    """What visibly changed, in a few words the model can use."""
    if after.signature() == before.signature():
        return "nothing visible changed"
    if after.app != before.app:
        return f"now in {after.app}"
    if after.url != before.url or after.window != before.window:
        return f'now at "{after.window[:60]}"'
    def parts(o: Observation) -> dict[tuple, Element]:
        return {(e.role, e.label, e.value): e for e in o.elements if e.label or e.value}

    old, now = parts(before), parts(after)
    names = {(e.role, e.label) for e in after.elements}
    new = [e for k, e in now.items() if k not in old]
    gone = [e for k, e in old.items() if k not in now and (e.role, e.label) not in names]
    said = []
    if new:
        said.append("now on screen: " + "; ".join((e.label or e.role)[:40] + (f" = {e.value[:40]}" if e.value else "")
                                                  for e in new[:3]))
    if gone and len(gone) < 12:  # more than that is a different page, not a removal
        said.append("no longer on screen: " + "; ".join((e.label or e.value)[:40] for e in gone[:3]))
    if said:
        return "ok, " + ", ".join(said)
    return "ok"
