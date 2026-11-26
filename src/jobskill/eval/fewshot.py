"""E3 few-shot support: retrieve the k most similar DEV postings and turn their gold labels into worked examples.

Retrieval uses the dev split only (spec s11). Examples are shown as earlier chat turns: the user message is the
same format as the real task, the assistant message is the full JSON answer built from the gold labels, with a
verbatim quote located in the posting for each skill (skills whose words cannot be found are left out).
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter

from jobskill.extract.e2 import build_user_message
from jobskill.extract.normalize import Dictionary
from jobskill.process.yoe import extract_yoe
from jobskill.gold.labels import NEW_PREFIX
from jobskill.llm.client import LlmError
from jobskill.process.pipeline import normalize_title

_TOKEN = re.compile(r"[a-z0-9+#.]{2,}")
_NOTE_V1 = ("\n\nWorked examples follow as earlier conversation turns; a human labeled them. Apply the same labeling "
            "conventions to the final posting.")
FEWSHOT_NOTES = {
    "e3_v1": _NOTE_V1,
    # e3_v2 was tried on dev and was WORSE on every metric (F1 0.531 -> 0.485); kept only so its rows stay reproducible
    "e3_v2": _NOTE_V1 + (" Decide each skill's requirement level from the FINAL posting's own headings and cue words, "
                         "not from the levels used in the examples, and list every skill the final posting names even "
                         "if an example lists fewer."),
}


def fewshot_note(label: str) -> str:
    """The prompt wording is tied to the version label, so a label can never run with different text."""
    if label not in FEWSHOT_NOTES:
        raise KeyError(f"unknown e3.prompt_label {label!r}; known labels: {', '.join(sorted(FEWSHOT_NOTES))}")
    return FEWSHOT_NOTES[label]


def _tokens(text: str) -> list[str]:
    return [t.strip(".") for t in _TOKEN.findall(text.lower()) if t.strip(".")]


class TfidfRetriever:
    """Pure-python TF-IDF cosine retrieval (no model, no dependency)."""

    def __init__(self, docs: dict[str, str]) -> None:
        self.ids = sorted(docs)
        counts = {i: Counter(_tokens(docs[i])) for i in self.ids}
        df: Counter = Counter(t for c in counts.values() for t in c)
        n = len(self.ids)
        self.idf = {t: math.log((1 + n) / (1 + d)) + 1 for t, d in df.items()}
        self.vecs = {i: self._norm({t: (1 + math.log(f)) * self.idf[t] for t, f in c.items()}) for i, c in counts.items()}

    @staticmethod
    def _norm(v: dict[str, float]) -> dict[str, float]:
        n = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / n for t, x in v.items()}

    def nearest(self, text: str, k: int, exclude: set[str] | frozenset = frozenset()) -> list[tuple[str, float]]:
        q = self._norm({t: (1 + math.log(f)) * self.idf[t] for t, f in Counter(_tokens(text)).items() if t in self.idf})
        scored = [(i, sum(w * self.vecs[i].get(t, 0.0) for t, w in q.items())) for i in self.ids if i not in exclude]
        return sorted(scored, key=lambda x: (-x[1], x[0]))[:k]


class OllamaEmbedder:
    """Embeddings from a local Ollama model through POST /api/embed (stdlib only).

    Shape follows the Ollama API docs as I know them ({"model", "input": [...]} -> {"embeddings": [[...]]});
    it has not been run against your Ollama yet, so a clear error is raised if the response differs.
    """

    def __init__(self, model: str = "nomic-embed-text", host: str = "http://localhost:11434",
                 timeout_s: float = 300) -> None:
        self.model, self.host, self.timeout_s = model, host.rstrip("/"), timeout_s

    def embed(self, texts: list[str]) -> list[list[float]]:
        import urllib.error
        import urllib.request

        req = urllib.request.Request(f"{self.host}/api/embed", data=json.dumps(
            {"model": self.model, "input": texts}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise LlmError(f"Ollama has no embedding model {self.model!r}: run `ollama pull {self.model}`") from exc
            raise LlmError(f"Ollama embed HTTP {exc.code}") from exc
        except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
            raise LlmError(f"cannot reach Ollama at {self.host}: start it with `ollama serve` ({exc})") from exc
        vecs = data.get("embeddings") or ([data["embedding"]] if "embedding" in data else None)
        if not vecs or len(vecs) != len(texts):
            raise LlmError("unexpected response from Ollama /api/embed (no 'embeddings' list of the right length)")
        return vecs


class EmbeddingRetriever:
    def __init__(self, docs: dict[str, str], embedder: OllamaEmbedder, max_chars: int = 6000) -> None:
        self.ids = sorted(docs)
        self.embedder, self.max_chars = embedder, max_chars
        self.vecs = dict(zip(self.ids, self._normed(embedder.embed([docs[i][:max_chars] for i in self.ids])), strict=True))

    @staticmethod
    def _normed(vs: list[list[float]]) -> list[list[float]]:
        out = []
        for v in vs:
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out

    def nearest(self, text: str, k: int, exclude: set[str] | frozenset = frozenset()) -> list[tuple[str, float]]:
        q = self._normed(self.embedder.embed([text[: self.max_chars]]))[0]
        scored = [(i, sum(a * b for a, b in zip(q, self.vecs[i], strict=True))) for i in self.ids if i not in exclude]
        return sorted(scored, key=lambda x: (-x[1], x[0]))[:k]


# ---------------- examples from gold labels ----------------
def _pattern(key: str) -> re.Pattern:
    body = r"[\s\-]+".join(re.escape(t) for t in key.split())
    return re.compile(rf"(?<![A-Za-z0-9_+#]){body}(?![A-Za-z0-9_+#]|\.[A-Za-z0-9])", re.I)


def _quote_around(text: str, start: int, end: int) -> str:
    ls = text.rfind("\n", 0, start) + 1
    le = text.find("\n", end)
    le = len(text) if le < 0 else le
    line = text[ls:le].strip()
    if 0 < len(line) <= 120:
        return line
    a, b = max(start - 50, 0), min(end + 50, len(text))
    return text[a:b].strip()[:120]


def find_quote(text: str, candidates: list[str]) -> tuple[str, str] | None:
    """(surface as written in the posting, verbatim quote) for the first candidate phrase found, else None."""
    for cand in candidates:
        key = " ".join(cand.lower().replace("-", " ").split())
        if not key:
            continue
        m = _pattern(key).search(text)
        if m:
            return m.group(0), _quote_around(text, m.start(), m.end())
    return None


def _aliases(dictionary: Dictionary, canon: str) -> list[str]:
    keys = [k for k, c in dictionary.alias_map.items() if c == canon]
    return sorted(keys, key=lambda k: (-len(k), k))


def example_answer(title: str, text: str, gold: dict[str, str], surfaces: dict[str, str],
                   dictionary: Dictionary) -> str:
    skills = []
    for skill, req in sorted(gold.items()):
        is_new = skill.startswith(NEW_PREFIX)
        label = skill[len(NEW_PREFIX):] if is_new else skill
        found = find_quote(text, [surfaces.get(skill, ""), label] + ([] if is_new else _aliases(dictionary, skill)))
        if not found:
            continue  # never put a skill in an example whose words are not in the shown text
        surface, quote = found
        skills.append({"surface": surface, "canonical_guess": label,
                       "category": "tool" if is_new else dictionary.category(skill),
                       "requirement": req, "evidence_quote": quote})
    return json.dumps({
        "title_normalized": normalize_title(title), "seniority": "unknown", "min_yoe": extract_yoe(text).min_yoe,
        "max_yoe": None, "degree_req": "unspecified", "sponsorship_note": None, "skills": skills}, ensure_ascii=False)


def build_examples(target_id: str, target_text: str, retriever, pool: dict[str, dict], k: int,
                   example_chars: int, dictionary: Dictionary, exclude_self: bool = True) -> list[tuple[str, str]]:
    """k (user, assistant) pairs from the nearest pool postings. pool[pid] = {title, text, gold, surfaces}."""
    hits = retriever.nearest(target_text, k, exclude={target_id} if exclude_self else frozenset())
    out = []
    for pid, _score in hits:
        ex = pool[pid]
        shown = ex["text"][:example_chars]
        out.append((build_user_message(ex["title"], shown),
                    example_answer(ex["title"], shown, ex["gold"], ex["surfaces"], dictionary)))
    return out
