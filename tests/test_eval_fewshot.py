import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from jobskill.config import ROOT
from jobskill.eval.fewshot import (EmbeddingRetriever, OllamaEmbedder, TfidfRetriever, build_examples, example_answer,
                                   find_quote)
from jobskill.extract.evidence import check_evidence, normalize_for_match
from jobskill.extract.normalize import Dictionary
from jobskill.extract.schema import validate_payload
from jobskill.llm.client import LlmError

D = Dictionary.load(ROOT / "tests" / "fixtures" / "skills_seed.yaml")
DOCS = {
    "ml": "machine learning engineer pytorch tensorflow model training gpu deep learning",
    "web": "frontend engineer react typescript css html web ui components",
    "data": "data engineer sql airflow spark etl pipelines warehouse snowflake",
}


# ---------------- TF-IDF retrieval ----------------
def test_tfidf_nearest_ranks_by_topic_excludes_and_is_deterministic():
    r = TfidfRetriever(DOCS)
    top = r.nearest("we build etl pipelines with spark and sql", 2)
    assert top[0][0] == "data" and top[0][1] > top[1][1] > -1e-9
    assert [i for i, _ in r.nearest("pytorch deep learning model", 3, exclude={"ml"})][0] != "ml"
    assert r.nearest("react frontend", 1) == TfidfRetriever(DOCS).nearest("react frontend", 1)
    assert [i for i, _ in r.nearest("completely unrelated zzz qqq", 3)] == sorted(DOCS)  # all zero: stable id order


# ---------------- quotes and example answers ----------------
TEXT = ("About us\nWe build things.\nRequirements\n- Proficiency in Python and SQL.\n- Experience with k8s clusters in "
        "production environments across multiple regions and several very long descriptions that keep going on and on "
        "for more than one hundred and twenty characters in total.\nNice to have\n- Hands-on experience with Kafka\n")


def test_find_quote_prefers_typed_surface_then_aliases_and_returns_a_verbatim_line():
    s, q = find_quote(TEXT, ["Python"])
    assert s == "Python" and q == "- Proficiency in Python and SQL."
    s2, q2 = find_quote(TEXT, ["k8s"])
    assert s2 == "k8s" and len(q2) <= 120 and "k8s" in q2 and q2 in TEXT                # long line: a window around it
    assert find_quote(TEXT, ["hands on"])[0] == "Hands-on"                              # hyphen == space
    assert find_quote(TEXT, ["rust", "golang"]) is None and find_quote(TEXT, [""]) is None


def test_example_answer_is_schema_valid_every_quote_passes_the_guard_and_missing_skills_are_dropped():
    gold = {"python": "required", "sql": "required", "kubernetes": "required", "kafka": "preferred",
            "new:zorbfish": "unspecified", "rust": "required"}                 # rust and zorbfish are not in the text
    out = example_answer("Data Engineer (NYC)", TEXT, gold, {"kubernetes": "k8s"}, D)
    res, problems = validate_payload(json.loads(out))
    assert problems == [] and res.title_normalized == "data engineer"
    tn = normalize_for_match(TEXT)
    for item in res.skills:
        assert check_evidence(item.evidence_quote, item.surface, tn) == (True, None), item
    assert {s.canonical_guess for s in res.skills} == {"python", "sql", "kubernetes", "kafka"}
    assert {s.requirement for s in res.skills if s.canonical_guess == "kafka"} == {"preferred"}


def test_build_examples_uses_the_pool_only_excludes_the_target_and_truncates_examples():
    pool = {pid: {"title": f"title {pid}", "text": DOCS[pid] + " Python " * 3, "gold": {"python": "required"},
                  "surfaces": {}} for pid in DOCS}
    r = TfidfRetriever({pid: p["text"] for pid, p in pool.items()})
    ex = build_examples("ml", pool["ml"]["text"], r, pool, 2, 40, D)             # leave-one-out on a dev posting
    assert len(ex) == 2 and all("title ml" not in u for u, _ in ex)
    assert all(len(u) < 200 for u, _ in ex)                                     # example text cut to 40 chars
    for _u, a in ex:
        assert validate_payload(json.loads(a))[1] == []
    assert len(build_examples("new", "pytorch gpu", r, pool, 3, 4000, D)) == 3


# ---------------- Ollama embeddings against a real local server ----------------
class _H(BaseHTTPRequestHandler):
    script: list = []
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).seen.append((self.path, body))
        status, payload = type(self).script.pop(0) if type(self).script else (200, None)
        if payload is None:  # echo: a one-hot vector by keyword
            vecs = []
            for t in body["input"]:
                vecs.append([1.0 if "pytorch" in t else 0.0, 1.0 if "react" in t else 0.0, 0.1])
            payload = {"embeddings": vecs}
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


def serve(script=()):
    h = type("H", (_H,), {"script": list(script), "seen": []})
    srv = HTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, h


def test_embedding_retriever_via_ollama_request_shape_and_ranking():
    srv, h = serve()
    try:
        emb = OllamaEmbedder("nomic-embed-text", f"http://127.0.0.1:{srv.server_address[1]}")
        r = EmbeddingRetriever({"ml": "pytorch model", "web": "react ui"}, emb)
        top = r.nearest("we use pytorch", 2)
    finally:
        srv.shutdown()
    assert top[0][0] == "ml" and top[0][1] > top[1][1]
    path, body = h.seen[0]
    assert path == "/api/embed" and body["model"] == "nomic-embed-text"
    assert body["input"] == ["pytorch model", "react ui"]            # docs embedded in sorted-id order (ml, web)


def test_embedder_errors_are_actionable():
    s1, _ = serve([(404, {"error": "model not found"})])
    s2, _ = serve([(200, {"embeddings": []})])
    try:
        with pytest.raises(LlmError) as e1:
            OllamaEmbedder("nomic-embed-text", f"http://127.0.0.1:{s1.server_address[1]}").embed(["x"])
        assert "ollama pull nomic-embed-text" in str(e1.value)
        with pytest.raises(LlmError):
            OllamaEmbedder("m", f"http://127.0.0.1:{s2.server_address[1]}").embed(["x"])
    finally:
        s1.shutdown()
        s2.shutdown()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    with pytest.raises(LlmError) as e3:
        OllamaEmbedder(host=f"http://127.0.0.1:{port}", timeout_s=2).embed(["x"])
    assert "ollama serve" in str(e3.value)
