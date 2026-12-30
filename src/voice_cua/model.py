"""Local MLX vision-language model on one dedicated thread, with cancellation and grammar-constrained JSON."""

from __future__ import annotations

import json
import queue
import re
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any

from .types import Stopped

DEFAULT_MODEL = "mlx-community/Qwen3.5-4B-MLX-4bit"
DEFAULT_SPEECH = "mlx-community/nemotron-labs-unified-asr-0.6b-8bit"
MAX_PIXELS = 1024 * 1024  # about 1,000 image tokens
CANCEL_EVERY = 256  # prompt tokens between cancellation checks


@dataclass
class Stats:
    prompt_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    first_token_s: float = 0.0
    total_s: float = 0.0


class LocalModel:
    """All MLX work happens on one thread. Calls block until done and raise Stopped if cancelled."""

    def __init__(self, repo: str = DEFAULT_MODEL, prefix_cache: bool = True):
        self.repo = repo
        self.prefix_cache = prefix_cache
        self.last = Stats()
        self._jobs: queue.Queue = queue.Queue()
        self._prefixes: dict[str, tuple[list[int], list[Any]]] = {}
        self._thread = threading.Thread(target=self._work, name="mlx", daemon=True)
        self._thread.start()
        self._submit(self._load)

    # public API -------------------------------------------------------------

    def decide(self, system: str, user: str, schema: dict, image=None, max_tokens: int = 400,
               cancel: threading.Event | None = None) -> dict:
        """One JSON object matching `schema`."""
        text = self._submit(self._generate, system, user, image, schema, max_tokens, cancel)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ValueError(f"model output was cut off or invalid: {text[-120:]!r}") from e

    def ground(self, image, target: str, cancel: threading.Event | None = None) -> tuple[float, float] | None:
        """Where `target` is in the image, as fractions of its width and height."""
        prompt = (
            f"Output the center point of the position corresponding to the instruction: {target}. "
            "The output should just be the coordinates of a point, in the format [x,y]."
        )
        text = self._submit(self._generate, None, prompt, image, None, 32, cancel)
        m = re.search(r"\[?\s*(\d+)\s*,\s*(\d+)", text)
        if not m:
            return None
        x, y = int(m[1]) / 1000, int(m[2]) / 1000  # Qwen points are normalised to 0-1000 per axis
        return (x, y) if x <= 1 and y <= 1 else None

    def prefers(self, system: str, user: str, a: str, b: str, cancel: threading.Event | None = None) -> float:
        """How much likelier the one-word reply `a` is than `b`, as a log ratio. Costs one step and no output."""
        return self._submit(self._prefers, system, user, a, b, cancel)

    def note_down(self, system: str, user: str, schema: dict, cancel: threading.Event | None = None) -> dict:
        """What a request says about each field of a form (see `details`)."""
        return self.decide(system, user, schema, max_tokens=700, cancel=cancel)

    def warm_up(self, system: str, schema: dict) -> None:
        """Compile kernels and build the grammar and prompt caches, so the first command is not slow."""
        from PIL import Image

        self.decide(system, "Request: wait", schema, max_tokens=60)
        self.prefers(system, "Request: wait", "no", "yes")
        self.ground(Image.new("RGB", (1280, 800), "white"), "the center")

    def load_speech(self, repo: str = DEFAULT_SPEECH) -> None:
        def load():
            from mlx_audio.stt import load as load_stt

            self._speech = load_stt(repo)

        self._submit(load)
        self.transcribe(b"\0\0" * 16000)  # compile now, not on the first command

    def transcribe(self, pcm: bytes) -> str:
        """Speech to text for one utterance of 16 kHz mono Int16 audio, on the same thread as the main model."""

        def run():
            import mlx.core as mx
            import numpy as np

            quiet = np.zeros(4800, np.float32)  # without a lead-in the first word can be lost
            audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
            return self._speech.generate(mx.array(np.concatenate([quiet, audio, quiet]))).text.strip()

        return self._submit(run)

    def close(self) -> None:
        self._jobs.put(None)
        self._thread.join(timeout=10)

    # worker thread ----------------------------------------------------------

    def _submit(self, fn, *args):
        f: Future = Future()
        self._jobs.put((f, fn, args))
        return f.result()

    def _work(self) -> None:
        while (job := self._jobs.get()) is not None:
            f, fn, args = job
            try:
                f.set_result(fn(*args))
            except BaseException as e:  # noqa: BLE001 - handed to the caller
                f.set_exception(e)

    def _load(self) -> None:
        import mlx.core as mx
        from mlx_vlm import load

        mx.set_cache_limit(1 << 30)
        self.model, self.processor = load(self.repo)
        self.tokenizer = getattr(self.processor, "tokenizer", self.processor)
        self._grammar_tokenizer = None

    def _prompt(self, system: str | None, user: str, images: int) -> str:
        from mlx_vlm.prompt_utils import apply_chat_template

        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]
        return apply_chat_template(
            self.processor, self.model.config, messages, num_images=images, enable_thinking=False
        )

    def _grammar(self, schema: dict):
        import llguidance as llg
        import llguidance.hf
        from mlx_vlm.structured import LLGuidanceLogitsProcessor

        if self._grammar_tokenizer is None:
            self._grammar_tokenizer = llguidance.hf.from_tokenizer(self.tokenizer)
        # Compact separators: whitespace tokens would only cost time.
        grammar = llg.LLMatcher.grammar_from_json_schema(
            schema, overrides={"whitespace_flexible": False, "item_separator": ",", "key_separator": ":"}
        )
        return LLGuidanceLogitsProcessor(grammar, self._grammar_tokenizer)

    def _generate(self, system, user, image, schema, max_tokens, cancel) -> str:
        import mlx.core as mx
        from mlx_vlm._generation_stream import generation_stream

        with mx.stream(generation_stream):
            return self._generate_inner(system, user, image, schema, max_tokens, cancel)

    def _generate_inner(self, system, user, image, schema, max_tokens, cancel) -> str:
        import mlx.core as mx
        from mlx_vlm.generate.ar import generate_step
        from mlx_vlm.utils import prepare_inputs

        def check(*_):
            if cancel is not None and cancel.is_set():
                raise Stopped("model cancelled")

        t0 = time.perf_counter()
        check()
        prompt = self._prompt(system, user, 1 if image is not None else 0)
        kwargs: dict[str, Any] = {}
        cached = 0
        if image is not None:
            inputs = prepare_inputs(self.processor, images=[image], prompts=prompt, max_pixels=MAX_PIXELS)
            ids = inputs["input_ids"]
            pixels = inputs["pixel_values"]
            kwargs = {k: v for k, v in inputs.items() if k not in ("input_ids", "pixel_values", "attention_mask")}
            tokens = ids.shape[1]
        else:
            pixels = None
            full = self.tokenizer.encode(prompt, add_special_tokens=False)
            tokens = len(full)
            if system and self.prefix_cache:
                prefix, cache = self._prefix(system, prompt)
                if full[: len(prefix)] == prefix and len(prefix) < tokens:
                    cached = len(prefix)
                    kwargs = {  # positions cover the whole prompt; the model slices them by cache offset
                        "prompt_cache": _clone(cache, tokens + max_tokens),
                        "position_ids": mx.broadcast_to(mx.arange(tokens)[None, None], (3, 1, tokens)),
                        "rope_deltas": mx.zeros((1, 1), mx.int32),
                    }
            ids = mx.array([full[cached:]])
        steps = generate_step(
            ids, self.model, pixels, None, max_tokens=max_tokens, temperature=0.0,
            logits_processors=[self._grammar(schema)] if schema else None,
            prompt_cache_checkpoint=check,
            prompt_cache_checkpoint_lengths=list(range(CANCEL_EVERY, ids.shape[1], CANCEL_EVERY)) or None,
            **kwargs,
        )
        eos = set(_eos_ids(self.tokenizer, self.model.config))
        out: list[int] = []
        first = 0.0
        try:
            for token, _ in steps:
                first = first or time.perf_counter() - t0
                check()
                token = int(token)
                if token in eos:
                    break
                out.append(token)
        finally:
            steps.close()
        self.last = Stats(tokens, len(out), cached, first, time.perf_counter() - t0)
        return self.tokenizer.decode(out)

    def _prefers(self, system, user, a, b, cancel) -> float:
        import mlx.core as mx
        from mlx_vlm._generation_stream import generation_stream

        if cancel is not None and cancel.is_set():
            raise Stopped("model cancelled")
        with mx.stream(generation_stream):
            prompt = self._prompt(system, user, 0)
            prefix, cache = self._prefix(system, prompt)
            ids = self.tokenizer.encode(prompt, add_special_tokens=False)
            k, n = len(prefix), len(ids)
            out = self.model.language_model(
                mx.array([ids[k:]]), cache=_clone(cache, n + 1), rope_deltas=mx.zeros((1, 1), mx.int32),
                position_ids=mx.broadcast_to(mx.arange(k, n)[None, None], (3, 1, n - k)))
            last = out.logits[0, -1].astype(mx.float32)

            def weight(word: str):
                forms = [self.tokenizer.encode(w, add_special_tokens=False)[0] for w in (word, word.capitalize())]
                return mx.logsumexp(last[mx.array(forms)])

            return float(weight(a) - weight(b))

    def _prefix(self, system: str, prompt: str) -> tuple[list[int], list[Any]]:
        """The evaluated cache for the fixed system prompt, built once."""
        if system in self._prefixes:
            return self._prefixes[system]
        import mlx.core as mx
        from mlx_vlm.models import cache as C

        end = prompt.index(system.strip()[-40:]) + 40
        end = prompt.index("<|im_end|>\n", end) + len("<|im_end|>\n")
        ids = self.tokenizer.encode(prompt[:end], add_special_tokens=False)
        lm = self.model.language_model
        cache = C.make_prompt_cache(lm)
        n = len(ids)
        lm(mx.array([ids]), cache=cache, position_ids=mx.broadcast_to(mx.arange(n)[None, None], (3, 1, n)),
           rope_deltas=mx.zeros((1, 1), mx.int32))
        mx.eval([c.state for c in cache])
        self._prefixes = {**dict(list(self._prefixes.items())[-1:]), system: (ids, cache)}  # two are in use at a time
        return self._prefixes[system]


def _clone(cache: list[Any], capacity: int) -> list[Any]:
    from mlx_vlm.apc import _clone_prompt_cache_for_apc

    return _clone_prompt_cache_for_apc(cache, min_capacity_tokens=capacity)


def _eos_ids(tokenizer, config) -> list[int]:
    ids = getattr(config, "eos_token_id", None)
    ids = list(ids) if isinstance(ids, (list, tuple)) else [ids]
    ids += [tokenizer.eos_token_id, tokenizer.convert_tokens_to_ids("<|im_end|>")]
    return [i for i in ids if isinstance(i, int)]
