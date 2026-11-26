"""Provider-agnostic LLM client interface + the Groq implementation.

Everything provider-specific lives here, so the model/provider is a config switch (llm.yaml).
Verified 2026-11-24: chat.completions.create(model, messages, response_format={"type":"json_schema",
"json_schema":{"name","strict","schema"}}, temperature, max_completion_tokens, reasoning_effort).
Strict mode can fail intermittently with HTTP 400 json_validate_failed -> we retry once non-strict.
"""
from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


class LlmError(Exception):
    """A call failed and retrying will not help."""


class BudgetExhausted(LlmError):
    """Daily token budget (ours or the provider's) is used up: stop the run, resume tomorrow."""


@dataclass
class LlmResult:
    text: str
    prompt_tokens: int
    completion_tokens: int
    model: str
    latency_s: float
    strict_used: bool
    cached_tokens: int = 0


class LlmClient(Protocol):
    model: str

    def complete_json(self, system: str, user: str, schema: dict, schema_name: str,
                      examples: list[tuple[str, str]] | None = None) -> LlmResult: ...


def build_messages(system: str, user: str, examples: list[tuple[str, str]] | None) -> list[dict]:
    """system, then (user, assistant) example pairs as prior turns, then the real user message."""
    msgs = [{"role": "system", "content": system}]
    for u, a in examples or []:
        msgs += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
    return msgs + [{"role": "user", "content": user}]


class TokenPacer:
    """Keep tokens-per-minute under a limit by sleeping before a call (sliding 60 s window)."""

    def __init__(self, tpm_limit: int | None, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.limit, self._clock, self._sleep = tpm_limit, clock, sleep
        self._events: deque[tuple[float, int]] = deque()

    def _prune(self) -> None:
        now = self._clock()
        while self._events and now - self._events[0][0] >= 60:
            self._events.popleft()

    def wait_for(self, tokens: int) -> None:
        if not self.limit:
            return
        while True:
            self._prune()
            used = sum(t for _, t in self._events)
            if used + tokens <= self.limit or not self._events:
                return
            self._sleep(max(60 - (self._clock() - self._events[0][0]), 0.05))

    def record(self, tokens: int) -> None:
        self._events.append((self._clock(), tokens))


def estimate_tokens(chars: int) -> int:
    return int(chars / 3.5) + 1


class GroqClient:
    def __init__(
        self, api_key: str | None, model: str, reasoning_effort: str | None = "low",
        temperature: float = 0.0, max_completion_tokens: int = 3000, max_retries: int = 4,
        tpm_limit: int | None = 7000, daily_token_budget: int | None = None, used_today: int = 0,
        sdk: object | None = None, clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if sdk is None:
            if not api_key:
                raise LlmError("GROQ_API_KEY is not set (put it in .env)")
            from groq import Groq  # imported lazily so tests and E0 never need the SDK
            sdk = Groq(api_key=api_key)
        self._sdk, self.model = sdk, model
        self.reasoning_effort, self.temperature = reasoning_effort, temperature
        self.max_completion_tokens, self.max_retries = max_completion_tokens, max_retries
        self.daily_budget, self.used_today = daily_token_budget, used_today
        self._pacer = TokenPacer(tpm_limit, clock, sleep)
        self._sleep = sleep
        self.tokens_this_run = 0

    # ---- helpers ----
    @staticmethod
    def _status(exc: Exception) -> int | None:
        return getattr(exc, "status_code", None)

    @staticmethod
    def _retry_after(exc: Exception) -> float | None:
        headers = getattr(getattr(exc, "response", None), "headers", None) or {}
        try:
            raw = {k.lower(): v for k, v in dict(headers).items()}.get("retry-after")
            return float(raw) if raw is not None else None
        except (TypeError, ValueError):
            return None

    def _call(self, system: str, user: str, schema: dict, name: str, strict: bool, examples=None):
        kwargs = dict(
            model=self.model,
            messages=build_messages(system, user, examples),
            response_format={"type": "json_schema",
                             "json_schema": {"name": name, "strict": strict, "schema": schema}},
            temperature=self.temperature,
            max_completion_tokens=self.max_completion_tokens,
        )
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        return self._sdk.chat.completions.create(**kwargs)

    # ---- API ----
    def complete_json(self, system: str, user: str, schema: dict, schema_name: str,
                      examples: list[tuple[str, str]] | None = None) -> LlmResult:
        extra = sum(len(u) + len(a) for u, a in examples or [])
        estimate = estimate_tokens(len(system) + len(user) + extra) + self.max_completion_tokens // 3
        if self.daily_budget is not None and self.used_today + estimate > self.daily_budget:
            raise BudgetExhausted(f"daily token budget {self.daily_budget} reached "
                                  f"({self.used_today} used)")
        self._pacer.wait_for(estimate)
        strict, last = True, "unknown"
        for attempt in range(self.max_retries + 1):
            started = time.monotonic()
            try:
                resp = self._call(system, user, schema, schema_name, strict, examples)
            except Exception as exc:  # classify by status code; the SDK's types are not imported
                status, msg = self._status(exc), str(exc)
                last = f"{type(exc).__name__}: {msg[:200]}"
                if status == 429:
                    wait = self._retry_after(exc)
                    if "per day" in msg.lower() or "tpd" in msg.lower() or (wait or 0) > 300:
                        raise BudgetExhausted(f"provider daily limit: {msg[:200]}") from exc
                    self._sleep(wait if wait is not None else 2.0 * (2**attempt))
                    continue
                if status == 400 and "json_validate_failed" in msg:
                    if strict:
                        strict = False  # best-effort mode, then our own validation
                        continue
                    raise LlmError(f"json_validate_failed even in best-effort mode: {msg[:200]}") from exc
                transient = (status is not None and status >= 500) or type(exc).__name__ in (
                    "APIConnectionError", "APITimeoutError")
                if transient and attempt < self.max_retries:
                    self._sleep(2.0 * (2**attempt))
                    continue
                raise LlmError(last) from exc
            choice = resp.choices[0]
            text = getattr(choice.message, "content", None)
            usage = getattr(resp, "usage", None)
            p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
            c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
            # Groq's prompt cache is automatic; cached prompt tokens do not count toward rate limits.
            # Field name follows the OpenAI-compatible usage shape: prompt_tokens_details.cached_tokens
            # (not verified against a live response; absent -> treated as 0, which only over-counts).
            details = getattr(usage, "prompt_tokens_details", None)
            cached = min(int(getattr(details, "cached_tokens", 0) or 0), p_tok)
            counted = p_tok - cached + c_tok
            self._pacer.record(counted or estimate)
            self.used_today += counted
            self.tokens_this_run += counted
            if not text or not text.strip():
                raise LlmError(f"empty content (finish_reason={getattr(choice, 'finish_reason', '?')}); "
                               "raise max_completion_tokens or lower reasoning_effort")
            return LlmResult(text=text, prompt_tokens=p_tok, completion_tokens=c_tok,
                             model=self.model, latency_s=time.monotonic() - started, strict_used=strict,
                             cached_tokens=cached)
        raise LlmError(f"gave up after {self.max_retries + 1} attempts: {last}")


class OllamaClient:
    """Local model through Ollama's native /api/chat (stdlib only, no extra dependency).

    Verified 2026-11-24 from the Ollama API docs: `format` takes "json" or a JSON-schema object,
    `options` takes temperature / num_ctx / num_predict, `stream` defaults to true (we send false).
    num_ctx is set on EVERY request: Ollama's default context can be as low as 4K tokens and would
    silently cut off our ~3K-token prompts. Small models can return valid JSON with wrong content, so
    the same validator and evidence guard run on the output as for Groq.
    """

    def __init__(self, model: str = "gpt-oss:20b", host: str = "http://localhost:11434",
                 num_ctx: int = 12288, num_predict: int = 6144, temperature: float = 0.0,
                 timeout_s: float = 900, keep_alive: str = "30m", format_mode: str = "schema",
                 think: str | bool | None = "low", seed: int | None = 42) -> None:
        if format_mode not in ("schema", "json", "none"):
            raise LlmError("ollama.format_mode must be schema, json or none")
        self._model = model
        self.think, self.seed = think, seed
        self.model = f"ollama:{model}"  # distinct cache key from the hosted model of the same name
        self.host = host.rstrip("/")
        self.num_ctx, self.num_predict, self.temperature = num_ctx, num_predict, temperature
        self.timeout_s, self.keep_alive, self.format_mode = timeout_s, keep_alive, format_mode

    def complete_json(self, system: str, user: str, schema: dict, schema_name: str,
                      examples: list[tuple[str, str]] | None = None) -> LlmResult:
        import json
        import urllib.error
        import urllib.request

        # Ollama's docs advise putting the schema in the prompt as well; gpt-oss is known to be shaky
        # with constrained decoding, so the model should always be told the shape in words too.
        system = (system + "\n\nReturn ONLY a JSON object that matches this JSON Schema:\n"
                  + json.dumps(schema, separators=(",", ":")))
        options = {"temperature": self.temperature, "num_ctx": self.num_ctx, "num_predict": self.num_predict}
        if self.seed is not None:
            options["seed"] = self.seed  # reproducible output (documented Ollama option)
        body = {
            "model": self._model, "stream": False, "keep_alive": self.keep_alive,
            "messages": build_messages(system, user, examples),
            "options": options,
        }
        if self.format_mode == "schema":
            body["format"] = schema
        elif self.format_mode == "json":
            body["format"] = "json"
        if self.think is not None:  # gpt-oss needs a level string (low/medium/high); qwen3 takes true/false
            body["think"] = self.think
        req = urllib.request.Request(f"{self.host}/api/chat", data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        started = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise LlmError(f"Ollama has no model {self._model!r}: run `ollama pull {self._model}`") from exc
            raise LlmError(f"Ollama HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:200]}") from exc
        except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
            raise LlmError(f"cannot reach Ollama at {self.host}: start it with `ollama serve` ({exc})") from exc
        text = (data.get("message") or {}).get("content") or ""
        p_tok, c_tok = int(data.get("prompt_eval_count") or 0), int(data.get("eval_count") or 0)
        if p_tok >= self.num_ctx - 16:
            raise LlmError(f"prompt ({p_tok} tokens) filled the context window ({self.num_ctx}) and was "
                           "probably truncated: raise ollama.num_ctx in config/llm.yaml")
        if data.get("done_reason") == "length":
            raise LlmError(f"output hit num_predict={self.num_predict}: raise it in config/llm.yaml")
        if not text.strip():
            raise LlmError("empty content from Ollama")
        return LlmResult(text=text, prompt_tokens=p_tok, completion_tokens=c_tok, model=self.model,
                         latency_s=time.monotonic() - started, strict_used=self.format_mode == "schema")
