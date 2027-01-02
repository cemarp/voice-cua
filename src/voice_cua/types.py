"""Shared data types and the target interface."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

Frame = tuple[float, float, float, float]  # x, y, w, h in the target's points


class Stopped(Exception):
    """The user stopped, took over, or redirected the agent."""


class ActionError(Exception):
    """An action could not be carried out. The message is shown to the model."""


@dataclass
class Element:
    el: int  # the target's own id, valid for one snapshot
    role: str
    label: str = ""
    value: str = ""
    frame: Frame = (0, 0, 0, 0)
    enabled: bool = True
    focused: bool = False
    pressable: bool = False
    editable: bool = False
    secure: bool = False
    hint: str = ""  # the example in an empty field; only for the rules, the model does not see it
    chosen: bool | None = None  # whether a button is the pressed one of several, if the app says so
    group: str = ""  # the name of the group it is in; only for the rules
    form: int = 0  # which form of the page it is in, 0 if not known; only for the rules
    submits: bool = False  # whether a button is the one that a real form is sent with; only for the rules

    @property
    def interactive(self) -> bool:
        return self.pressable or self.editable

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.frame
        return x + w / 2, y + h / 2

    def contains(self, x: float, y: float) -> bool:
        fx, fy, w, h = self.frame
        return fx <= x <= fx + w and fy <= y <= fy + h


@dataclass
class Observation:
    snapshot: int
    app: str
    window: str
    frame: Frame
    elements: list[Element]
    bundle: str = ""
    complete: bool = True
    secure_input: bool = False
    url: str = ""
    more_above: bool | None = None  # None when the target cannot tell
    more_below: bool | None = None

    def signature(self) -> tuple:
        return (
            self.app,
            self.window,
            self.url,
            self.more_above,
            self.more_below,
            tuple((e.role, e.label, e.value, e.focused, e.chosen, round(e.frame[0]), round(e.frame[1]))
                  for e in self.elements),
        )

    @property
    def focused(self) -> Element | None:
        return next((e for e in self.elements if e.focused), None)

    def at(self, x: float, y: float) -> Element | None:
        """Smallest interactive element under a point."""
        hits = [e for e in self.elements if e.interactive and e.contains(x, y)]
        return min(hits, key=lambda e: e.frame[2] * e.frame[3], default=None)


@dataclass
class Shot:
    image: Any  # PIL image
    frame: Frame


@dataclass
class Event:
    kind: str  # ptt, partial, final, takeover, stop, error
    data: dict = field(default_factory=dict)


class Target(Protocol):
    """Something the agent can see and control. Acting raises Stopped after halt()."""

    actions: tuple[str, ...]  # what it supports, from actions.ALL_ACTIONS

    def start(self, on_event: Callable[[Event], None]) -> None: ...
    def close(self) -> None: ...
    def arm(self) -> None: ...
    def halt(self, why: str) -> None: ...
    def observe(self) -> Observation: ...
    def shot(self, max_side: int = 1280) -> Shot: ...
    def press(self, obs: Observation, e: Element) -> bool | None: ...  # True: unsure whether it worked
    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None: ...
    def set_text(self, obs: Observation, e: Element, text: str) -> None: ...
    def type(self, text: str) -> None: ...
    def key(self, combo: str) -> None: ...
    def scroll(self, direction: str, x: float | None = None, y: float | None = None) -> None: ...
    def open_app(self, name: str) -> str: ...
    def open_url(self, url: str) -> None: ...
    def menu(self, path: list[str]) -> bool | None: ...
    def apps(self) -> list[str]: ...
    def hud(self, state: str, text: str, highlight: Frame | None = None) -> None: ...
