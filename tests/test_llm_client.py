import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from jobskill.llm.client import BudgetExhausted, GroqClient, LlmError, OllamaClient, TokenPacer

SCHEMA = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}


class ApiError(Exception):
    def __init__(self, status, message="", headers=None):
        super().__init__(message)
        self.status_code = status
        self.response = type("R", (), {"headers": headers or {}})()


class FakeSdk:
    """Scripted stand-in for the groq SDK: each call pops one item (an exception or a response)."""

    def __init__(self, script):
        self.script, self.calls = list(script), []
        self.chat = type("C", (), {"completions": self})()

    def create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def resp(text='{"ok": true}', p=100, c=50, finish="stop", cached=None):
    msg = type("M", (), {"content": text})()
    choice = type("Ch", (), {"message": msg, "finish_reason": finish})()
    usage = {"prompt_tokens": p, "completion_tokens": c}
    if cached is not None:
        usage["prompt_tokens_details"] = type("D", (), {"cached_tokens": cached})()
    return type("Resp", (), {"choices": [choice], "usage": type("U", (), usage)()})()


class Clock:
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def clock(self):
        return self.now

    def sleep(self, s):
        self.sleeps.append(s)
        self.now += s


def make(script, **kw):
    t = Clock()
    sdk = FakeSdk(script)
    client = GroqClient(None, "openai/gpt-oss-20b", sdk=sdk, clock=t.clock, sleep=t.sleep, tpm_limit=None, **kw)
    return client, sdk, t


def test_success_sends_documented_parameters_and_records_usage():
    client, sdk, _ = make([resp(p=120, c=80)], reasoning_effort="low", max_completion_tokens=1234)
    r = client.complete_json("sys", "user", SCHEMA, "job_extraction")
    assert (r.text, r.prompt_tokens, r.completion_tokens, r.strict_used) == ('{"ok": true}', 120, 80, True)
    k = sdk.calls[0]
    assert k["model"] == "openai/gpt-oss-20b" and k["max_completion_tokens"] == 1234
    assert k["reasoning_effort"] == "low" and k["temperature"] == 0.0
    assert k["response_format"] == {"type": "json_schema",
                                    "json_schema": {"name": "job_extraction", "strict": True, "schema": SCHEMA}}
    assert k["messages"][0]["role"] == "system" and k["messages"][1]["content"] == "user"
    assert client.used_today == 200 and client.tokens_this_run == 200


def test_strict_json_validate_failed_falls_back_to_best_effort_once():
    client, sdk, _ = make([ApiError(400, "json_validate_failed: bad"), resp()])
    r = client.complete_json("s", "u", SCHEMA, "n")
    assert r.strict_used is False and sdk.calls[1]["response_format"]["json_schema"]["strict"] is False
    client2, _, _ = make([ApiError(400, "json_validate_failed"), ApiError(400, "json_validate_failed")])
    with pytest.raises(LlmError):
        client2.complete_json("s", "u", SCHEMA, "n")


def test_429_honours_retry_after_then_succeeds():
    client, _, t = make([ApiError(429, "rate limited", {"Retry-After": "3"}), resp()])
    client.complete_json("s", "u", SCHEMA, "n")
    assert t.sleeps == [3.0]


def test_daily_provider_limit_stops_the_run():
    with pytest.raises(BudgetExhausted):
        make([ApiError(429, "Rate limit reached ... tokens per day (TPD): Limit 200000")])[0].complete_json("s", "u", SCHEMA, "n")
    with pytest.raises(BudgetExhausted):  # a huge Retry-After also means "not today"
        make([ApiError(429, "slow down", {"retry-after": "5000"})])[0].complete_json("s", "u", SCHEMA, "n")


def test_server_errors_retry_with_backoff_then_give_up():
    client, _, t = make([ApiError(500, "x"), ApiError(503, "y"), resp()])
    client.complete_json("s", "u", SCHEMA, "n")
    assert t.sleeps == [2.0, 4.0]
    client2, _, _ = make([ApiError(500, "x")] * 3, max_retries=2)
    with pytest.raises(LlmError):
        client2.complete_json("s", "u", SCHEMA, "n")
    client3, sdk3, _ = make([ApiError(401, "bad key"), resp()])
    with pytest.raises(LlmError):  # 4xx other than 400/429 is not retried
        client3.complete_json("s", "u", SCHEMA, "n")
    assert len(sdk3.calls) == 1


def test_empty_content_is_an_error_naming_the_finish_reason():
    client, _, _ = make([resp(text="", finish="length")])
    with pytest.raises(LlmError) as exc:
        client.complete_json("s", "u", SCHEMA, "n")
    assert "finish_reason=length" in str(exc.value)


def test_own_daily_budget_blocks_before_calling_the_provider():
    client, sdk, _ = make([resp()], daily_token_budget=1000, used_today=990)
    with pytest.raises(BudgetExhausted):
        client.complete_json("s", "u", SCHEMA, "n")
    assert sdk.calls == []


def test_missing_api_key_without_sdk_is_a_clear_error():
    with pytest.raises(LlmError) as exc:
        GroqClient(None, "m")
    assert "GROQ_API_KEY" in str(exc.value)


def test_token_pacer_waits_for_the_window_to_clear():
    t = Clock()
    pacer = TokenPacer(1000, clock=t.clock, sleep=t.sleep)
    pacer.wait_for(300)            # empty window: no wait
    pacer.record(900)
    pacer.wait_for(50)             # 950 <= 1000: no wait
    assert t.sleeps == []
    pacer.wait_for(300)            # 900 + 300 > 1000: sleep until the old record leaves the minute
    assert sum(t.sleeps) >= 59.9
    t2 = Clock()
    TokenPacer(None, clock=t2.clock, sleep=t2.sleep).wait_for(10**9)
    assert t2.sleeps == []


def test_cached_prompt_tokens_do_not_count_toward_the_budget_but_are_reported():
    client, _, _ = make([resp(p=1000, c=400, cached=900)], daily_token_budget=100000)
    r = client.complete_json("s", "u", SCHEMA, "n")
    assert (r.prompt_tokens, r.completion_tokens, r.cached_tokens) == (1000, 400, 900)
    assert client.used_today == 500 and client.tokens_this_run == 500  # (1000 - 900) + 400
    client2, _, _ = make([resp(p=100, c=10)])  # field absent: treated as 0 cached
    assert client2.complete_json("s", "u", SCHEMA, "n").cached_tokens == 0 and client2.used_today == 110


# ---------------- Ollama: a real local HTTP server, stdlib only ----------------
class _Handler(BaseHTTPRequestHandler):
    script: list = []
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append((self.path, body))
        status, payload = type(self).script.pop(0)
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def serve(script):
    handler = type("H", (_Handler,), {"script": list(script), "seen": []})
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, handler


def ollama(server, **kw):
    return OllamaClient(model="gpt-oss:20b", host=f"http://127.0.0.1:{server.server_address[1]}", **kw)


def ok_body(text='{"ok": true}', prompt=500, out=200, done_reason="stop"):
    return {"message": {"role": "assistant", "content": text}, "prompt_eval_count": prompt,
            "eval_count": out, "done": True, "done_reason": done_reason}


def test_ollama_request_shape_and_result():
    server, h = serve([(200, ok_body(prompt=1234, out=567))])
    try:
        client = ollama(server, num_ctx=16384, num_predict=2048)
        r = client.complete_json("sys", "user", SCHEMA, "job_extraction")
    finally:
        server.shutdown()
    path, body = h.seen[0]
    assert path == "/api/chat" and body["stream"] is False and body["model"] == "gpt-oss:20b"
    assert body["format"] == SCHEMA                       # JSON-schema constrained decoding
    assert body["options"] == {"temperature": 0.0, "num_ctx": 16384, "num_predict": 2048, "seed": 42}
    assert body["think"] == "low"                         # gpt-oss needs a level string
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["messages"][0]["content"].startswith("sys") and "JSON Schema" in body["messages"][0]["content"]
    assert json.dumps(SCHEMA, separators=(",", ":")) in body["messages"][0]["content"]  # schema also in prompt
    assert (r.text, r.prompt_tokens, r.completion_tokens, r.strict_used) == ('{"ok": true}', 1234, 567, True)
    assert client.model == "ollama:gpt-oss:20b" and r.model == "ollama:gpt-oss:20b"  # distinct cache key


def test_ollama_format_modes_think_and_seed_options():
    server, h = serve([(200, ok_body()), (200, ok_body()), (200, ok_body())])
    try:
        r = ollama(server, format_mode="json").complete_json("s", "u", SCHEMA, "n")
        ollama(server, format_mode="none", think=None, seed=None).complete_json("s", "u", SCHEMA, "n")
        ollama(server, think=False).complete_json("s", "u", SCHEMA, "n")
    finally:
        server.shutdown()
    assert h.seen[0][1]["format"] == "json" and r.strict_used is False
    none_body = h.seen[1][1]
    assert "format" not in none_body and "think" not in none_body and "seed" not in none_body["options"]
    assert h.seen[2][1]["think"] is False                  # qwen3-style boolean passes through
    with pytest.raises(LlmError):
        OllamaClient(format_mode="bogus")


def test_ollama_errors_are_actionable():
    s1, _ = serve([(404, {"error": "model not found"})])
    s2, _ = serve([(200, ok_body(prompt=16380))])
    s3, _ = serve([(200, ok_body(done_reason="length"))])
    s4, _ = serve([(200, ok_body(text="  "))])
    s5, _ = serve([(500, {"error": "boom"})])
    try:
        with pytest.raises(LlmError) as e1:
            ollama(s1).complete_json("s", "u", SCHEMA, "n")
        assert "ollama pull gpt-oss:20b" in str(e1.value)
        with pytest.raises(LlmError) as e2:  # prompt filled the window -> silently truncated otherwise
            ollama(s2, num_ctx=16384).complete_json("s", "u", SCHEMA, "n")
        assert "truncated" in str(e2.value) and "num_ctx" in str(e2.value)
        with pytest.raises(LlmError) as e3:
            ollama(s3).complete_json("s", "u", SCHEMA, "n")
        assert "num_predict" in str(e3.value)
        with pytest.raises(LlmError):
            ollama(s4).complete_json("s", "u", SCHEMA, "n")
        with pytest.raises(LlmError) as e5:
            ollama(s5).complete_json("s", "u", SCHEMA, "n")
        assert "500" in str(e5.value)
    finally:
        for sv in (s1, s2, s3, s4, s5):
            sv.shutdown()


def test_ollama_not_running_says_how_to_start_it():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()  # nothing listens on this port now
    with pytest.raises(LlmError) as exc:
        OllamaClient(host=f"http://127.0.0.1:{port}", timeout_s=2).complete_json("s", "u", SCHEMA, "n")
    assert "ollama serve" in str(exc.value)


def test_examples_become_prior_chat_turns_for_groq_and_ollama():
    from jobskill.llm.client import build_messages
    ex = [("u1", "a1"), ("u2", "a2")]
    assert [m["role"] for m in build_messages("sys", "final", ex)] == ["system", "user", "assistant", "user", "assistant", "user"]
    assert build_messages("sys", "final", None) == [{"role": "system", "content": "sys"}, {"role": "user", "content": "final"}]
    client, sdk, _ = make([resp()])
    client.complete_json("sys", "final", SCHEMA, "n", examples=ex)
    msgs = sdk.calls[0]["messages"]
    assert [m["content"] for m in msgs] == ["sys", "u1", "a1", "u2", "a2", "final"]
    server, h = serve([(200, ok_body())])
    try:
        ollama(server).complete_json("sys", "final", SCHEMA, "n", examples=ex)
    finally:
        server.shutdown()
    sent = h.seen[0][1]["messages"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user", "assistant", "user"]
    assert [m["content"] for m in sent][1:] == ["u1", "a1", "u2", "a2", "final"]
