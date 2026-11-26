"""Sub-role clustering (spec s9): each posting is represented by its title words and canonical skills (TF-IDF,
L2-normalized), clustered with spherical k-means; k in 3..6 is chosen by mean silhouette (cosine distance).

Deliberately dependency-free and deterministic (seeded). The "embedding" is sparse TF-IDF, not a neural model:
fast, reproducible, and good enough to separate sub-roles that differ in skills and title words.
"""
from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, field

STOP = {"and", "the", "for", "with", "of", "in", "to", "a", "an", "at", "on", "new", "grad", "graduate", "early", "career",
        "entry", "level", "senior", "junior", "sr", "jr", "remote", "hybrid", "usa", "intern", "internship", "university",
        "full", "time", "program", "team", "lead", "staff", "principal", "associate", "ii", "iii", "iv"}
_WORD = re.compile(r"[a-z][a-z+#.]+")


def title_tokens(title: str) -> list[str]:
    return [w.strip(".") for w in _WORD.findall((title or "").lower()) if w.strip(".") not in STOP and len(w.strip(".")) > 1]


def build_docs(titles: dict[str, str], skills: dict[str, list[str]]) -> dict[str, list[str]]:
    docs = {}
    for pid in titles:
        docs[pid] = sorted({"t:" + w for w in title_tokens(titles[pid])} | {"s:" + s for s in skills.get(pid, [])})
    return docs


def tfidf(docs: dict[str, list[str]]) -> dict[str, dict[str, float]]:
    n = len(docs)
    df: dict[str, int] = {}
    for terms in docs.values():
        for t in set(terms):
            df[t] = df.get(t, 0) + 1
    out = {}
    for pid, terms in docs.items():
        vec = {t: math.log((1 + n) / (1 + df[t])) + 1 for t in set(terms)}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        out[pid] = {t: v / norm for t, v in vec.items()}
    return out


def dot(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(t, 0.0) for t, v in a.items())


def _centroid(members: list[dict[str, float]]) -> dict[str, float]:
    acc: dict[str, float] = {}
    for v in members:
        for t, x in v.items():
            acc[t] = acc.get(t, 0.0) + x
    norm = math.sqrt(sum(x * x for x in acc.values())) or 1.0
    return {t: x / norm for t, x in acc.items()}


def kmeans(vecs: list[dict[str, float]], k: int, rnd: random.Random, max_iter: int = 40) -> tuple[list[int], float]:
    """Spherical k-means with k-means++ seeding. Returns (assignment, total cosine similarity to centroids)."""
    n = len(vecs)
    centroids = [vecs[rnd.randrange(n)]]
    while len(centroids) < k:
        d = [max(0.0, 1 - max(dot(v, c) for c in centroids)) ** 2 for v in vecs]
        total = sum(d)
        if total <= 0:
            centroids.append(vecs[rnd.randrange(n)])
            continue
        r, acc = rnd.random() * total, 0.0
        for i, x in enumerate(d):
            acc += x
            if acc >= r:
                centroids.append(vecs[i])
                break
        else:
            centroids.append(vecs[-1])
    assign = [-1] * n
    for _ in range(max_iter):
        new = [max(range(k), key=lambda c, v=v: dot(v, centroids[c])) for v in vecs]
        if new == assign:
            break
        assign = new
        for c in range(k):
            members = [vecs[i] for i in range(n) if assign[i] == c]
            if members:
                centroids[c] = _centroid(members)
            else:  # re-seed an empty cluster at the worst-fitting point
                worst = min(range(n), key=lambda i: dot(vecs[i], centroids[assign[i]]))
                centroids[c] = vecs[worst]
    return assign, sum(dot(vecs[i], centroids[assign[i]]) for i in range(n))


def silhouette(sim: list[list[float]], assign: list[int]) -> float:
    """Mean silhouette with cosine distance (1 - similarity)."""
    n = len(assign)
    clusters = sorted(set(assign))
    if len(clusters) < 2:
        return 0.0
    members = {c: [i for i in range(n) if assign[i] == c] for c in clusters}
    total = 0.0
    for i in range(n):
        own = members[assign[i]]
        if len(own) == 1:
            continue  # a singleton contributes 0
        a = sum(1 - sim[i][j] for j in own if j != i) / (len(own) - 1)
        b = min(sum(1 - sim[i][j] for j in members[c]) / len(members[c]) for c in clusters if c != assign[i])
        total += (b - a) / max(a, b) if max(a, b) > 0 else 0.0
    return total / n


@dataclass
class ClusterResult:
    k: int
    assign: dict[str, str]                       # posting -> cluster name ("C1" = largest)
    silhouettes: dict[int, float]
    sizes: dict[str, int]
    labels: dict[str, list[tuple[str, float, float]]] = field(default_factory=dict)   # cluster -> [(skill, lift, share)]
    title_words: dict[str, list[str]] = field(default_factory=dict)
    weak: bool = False


def cluster_postings(docs: dict[str, list[str]], k_range: tuple[int, int] = (3, 6), seed: int = 7,
                     n_init: int = 8) -> ClusterResult:
    ids = sorted(docs)
    n = len(ids)
    if n < 8:  # too few postings to say anything about sub-roles
        return ClusterResult(1, dict.fromkeys(ids, "C1"), {}, {"C1": n}, weak=True)
    vecs_by = tfidf(docs)
    vecs = [vecs_by[i] for i in ids]
    sim = [[0.0] * n for _ in range(n)]
    for i in range(n):
        sim[i][i] = 1.0
        for j in range(i + 1, n):
            sim[i][j] = sim[j][i] = dot(vecs[i], vecs[j])
    best_k, best_assign, scores = None, None, {}
    for k in range(k_range[0], min(k_range[1], n - 1) + 1):
        rnd = random.Random(seed * 1000 + k)
        runs = [kmeans(vecs, k, rnd) for _ in range(n_init)]
        assign, _ = max(runs, key=lambda r: r[1])
        scores[k] = silhouette(sim, assign)
        if best_k is None or scores[k] > scores[best_k] + 1e-12:
            best_k, best_assign = k, assign
    order = sorted(set(best_assign), key=lambda c: -sum(1 for a in best_assign if a == c))
    name = {c: f"C{i + 1}" for i, c in enumerate(order)}
    assign = {ids[i]: name[best_assign[i]] for i in range(n)}
    sizes = {}
    for c in assign.values():
        sizes[c] = sizes.get(c, 0) + 1
    return ClusterResult(best_k, assign, scores, dict(sorted(sizes.items())), weak=scores[best_k] < 0.15)


def label_clusters(result: ClusterResult, skills_by_post: dict[str, set[str]], titles: dict[str, str], top: int = 6,
                   min_count: int = 3, min_share: float = 0.3) -> None:
    """Fill `labels` (skills over-represented in a cluster, by lift vs the whole track) and `title_words`."""
    n = len(result.assign)
    overall: dict[str, int] = {}
    for pid in result.assign:
        for s in skills_by_post.get(pid, ()):
            overall[s] = overall.get(s, 0) + 1
    for c, size in result.sizes.items():
        members = [p for p, cc in result.assign.items() if cc == c]
        count: dict[str, int] = {}
        words: dict[str, int] = {}
        for pid in members:
            for s in skills_by_post.get(pid, ()):
                count[s] = count.get(s, 0) + 1
            for w in set(title_tokens(titles.get(pid, ""))):
                words[w] = words.get(w, 0) + 1
        scored = [(s, (v / size) / (overall[s] / n), v / size) for s, v in count.items()
                  if v >= min_count and v / size >= min_share]
        result.labels[c] = sorted(scored, key=lambda x: (-x[1], -x[2], x[0]))[:top]
        result.title_words[c] = [w for w, _ in sorted(words.items(), key=lambda x: (-x[1], x[0]))[:4]]


def cluster_name(result: ClusterResult, c: str) -> str:
    skills = [s for s, _, _ in result.labels.get(c, [])[:3]]
    return f"{c}: " + (", ".join(skills) if skills else ", ".join(result.title_words.get(c, [])[:3]) or "mixed")
