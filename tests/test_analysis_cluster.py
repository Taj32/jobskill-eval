import random

import pytest

from jobskill.analysis.cluster import (build_docs, cluster_name, cluster_postings, dot, kmeans, label_clusters, silhouette,
                                       tfidf, title_tokens)

THEMES = {
    "ml": (["pytorch", "deep learning", "llms", "python"], "Machine Learning Engineer"),
    "data": (["sql", "tableau", "excel", "power bi"], "Data Analyst"),
    "backend": (["java", "kubernetes", "rest apis", "docker"], "Backend Software Engineer"),
}


def synthetic(per=14, seed=2, noise=0.15):
    rnd = random.Random(seed)
    titles, skills, truth = {}, {}, {}
    for theme, (pool, title) in THEMES.items():
        for i in range(per):
            pid = f"{theme}{i}"
            titles[pid] = f"{title} {i % 3 + 1}" if i % 2 else title
            sk = rnd.sample(pool, 3)
            if rnd.random() < noise:
                sk.append(rnd.choice([s for t, (p, _) in THEMES.items() for s in p if t != theme]))
            skills[pid] = sk
            truth[pid] = theme
    return titles, skills, truth


def test_title_tokens_drop_levels_and_filler():
    assert title_tokens("Senior Machine Learning Engineer (Remote) - New Grad") == ["machine", "learning", "engineer"]
    assert title_tokens("Data Scientist II, Early Career") == ["data", "scientist"]          # roman levels are filler too
    assert title_tokens("") == [] and title_tokens(None) == []


def test_tfidf_vectors_are_unit_length_and_rare_terms_weigh_more():
    docs = {"a": ["s:python", "s:rare"], "b": ["s:python"], "c": ["s:python"]}
    v = tfidf(docs)
    assert dot(v["a"], v["a"]) == pytest.approx(1.0)
    assert v["a"]["s:rare"] > v["a"]["s:python"]
    assert dot(v["b"], v["c"]) == pytest.approx(1.0)


def test_kmeans_separates_disjoint_groups_and_silhouette_is_high():
    docs = {f"x{i}": ["s:a", "s:b"] for i in range(5)} | {f"y{i}": ["s:c", "s:d"] for i in range(5)}
    ids = sorted(docs)
    vecs_by = tfidf(docs)
    vecs = [vecs_by[i] for i in ids]
    assign, _ = kmeans(vecs, 2, random.Random(1))
    assert len({assign[i] for i, p in enumerate(ids) if p.startswith("x")}) == 1
    assert {assign[i] for i, p in enumerate(ids) if p.startswith("x")} != {assign[i] for i, p in enumerate(ids) if p.startswith("y")}
    sim = [[dot(a, b) for b in vecs] for a in vecs]
    assert silhouette(sim, assign) > 0.9 and silhouette(sim, [0] * len(ids)) == 0.0


def test_recovers_three_planted_sub_roles_and_labels_them_by_lift():
    titles, skills, truth = synthetic()
    res = cluster_postings(build_docs(titles, skills), seed=7)
    assert res.k == 3 and not res.weak and res.silhouettes[3] == max(res.silhouettes.values())
    # every planted group lands (almost) entirely in one cluster
    for theme in THEMES:
        found = [res.assign[p] for p in truth if truth[p] == theme]
        top = max(set(found), key=found.count)
        assert found.count(top) >= 12, theme
    assert sum(res.sizes.values()) == 42 and list(res.sizes) == ["C1", "C2", "C3"]
    label_clusters(res, {p: set(s) for p, s in skills.items()}, titles)
    ml_cluster = res.assign["ml0"]
    assert {s for s, _, _ in res.labels[ml_cluster]} & {"pytorch", "deep learning", "llms"}
    assert all(lift > 1.5 for _, lift, _ in res.labels[ml_cluster][:3])
    assert "machine" in res.title_words[ml_cluster]
    name = cluster_name(res, ml_cluster)
    assert name.startswith(ml_cluster + ": ") and any(sk in name for sk in ("pytorch", "deep learning", "llms"))


def test_clustering_is_deterministic_and_handles_tiny_or_featureless_input():
    titles, skills, _ = synthetic()
    docs = build_docs(titles, skills)
    a, b = cluster_postings(docs, seed=7), cluster_postings(docs, seed=7)
    assert a.assign == b.assign and a.silhouettes == b.silhouettes
    tiny = cluster_postings({f"p{i}": ["s:python"] for i in range(5)})
    assert tiny.k == 1 and tiny.weak and tiny.sizes == {"C1": 5}
    same = cluster_postings({f"p{i}": ["s:python", "t:engineer"] for i in range(20)})      # identical documents
    assert same.weak and sum(same.sizes.values()) == 20
