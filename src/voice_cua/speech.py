"""Understanding short spoken control phrases, without the model."""

from __future__ import annotations

import re
from typing import Callable

_STOP = {"stop", "stop it", "stop that", "stop now", "cancel", "cancel that", "abort", "halt", "never mind",
         "nevermind", "quit it", "stop stop", "stop stop stop", "no stop", "stop please", "please stop"}
_WAIT = {"wait", "pause", "hold on", "hang on", "wait wait", "wait a second", "one second"}
_RESUME = {"continue", "go on", "resume", "keep going", "carry on", "go ahead", "proceed"}
_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "do it", "go ahead", "yes please", "yes do it",
        "yes go ahead", "yes send it", "send it", "confirmed", "please do", "y"}
_NO = {"no", "nope", "nah", "don't", "do not", "no thanks", "no don't", "no do not", "n"}
_POLITE = re.compile(r"\b(please|um+|uh+|now)\b")


_EMAIL = re.compile(r"\b([\w.+-]+) at ((?:[\w-]+\.)+(?:com|org|net|edu|gov|io|ai|co|dev|app|me|uk|de|fr|ca|au|in))\b",
                    re.I)


_ABOUT_MAIL = re.compile(r"\b(e-?mail|mail|send|write|cc|bcc|invite|forward|reply|message|address|type|"
                         r"enter|fill)\b", re.I)


def tidy(text: str) -> str:
    """Recognizers write "email dana at example.com"; the person said an address. "Look at example.com" is not one."""
    def join(m: re.Match) -> str:
        return f"{m[1]}@{m[2]}".lower() if _ABOUT_MAIL.search(text[: m.start()]) else m[0]

    return _EMAIL.sub(join, text.strip())


class Ears:
    """Picks the text for a finished utterance. Apple's recognizer is instant and gives the live text; the MLX model
    is more accurate and hears the same audio again."""

    def __init__(self, transcribe: Callable[[bytes], str] | None, log: Callable[[str], None] = print):
        self.transcribe, self.log = transcribe, log

    def best(self, quick: str, pcm: bytes) -> str:
        if not quick.strip() or not pcm or self.transcribe is None or control(quick) or yes_no(quick) is not None:
            return tidy(quick) if pcm else quick.strip()  # typed, nothing said, or a control word that must not wait
        try:
            return tidy(self.transcribe(pcm) or quick)
        except Exception as e:  # noqa: BLE001 - the quick text is still usable
            self.log(f"speech model failed, using the quick transcript: {e}")
            return tidy(quick)


def normalize(text: str) -> str:
    t = text.lower().replace("’", "'")
    t = re.sub(r"[^\w' ]+", " ", t)
    return " ".join(t.split())


def control(text: str) -> str | None:
    """'stop', 'wait', 'resume', or None when the text is an ordinary instruction."""
    t = normalize(text)
    short = " ".join(_POLITE.sub(" ", t).split())
    for words, name in ((_STOP, "stop"), (_WAIT, "wait"), (_RESUME, "resume")):
        if t in words or short in words:
            return name
    return None


def partial_is_stop(text: str) -> bool:
    """Halt on the first words. Halting is safe; the final text decides what happens next."""
    return bool(re.match(r"(no )?(stop|cancel|abort|halt|wait|hold on)\b", normalize(text)))


def only_an_answer(text: str) -> bool:
    """A yes or no that means nothing without a question. "Send it" can also be a request."""
    t = normalize(text)
    return t in _YES | _NO and "send" not in t


def yes_no(text: str) -> bool | None:
    """True only for a phrase that is nothing but a yes. Mixed or unclear answers are None."""
    t = normalize(text)
    if t in _YES:
        return True
    if t in _NO or control(text) == "stop" or t.startswith(("no ", "don't", "do not")):
        return False
    return None
