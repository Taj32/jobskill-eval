from jobskill.gold.labels import LabelStore
from jobskill.gold.lint import lint_labels

SAMPLE = [{"posting_id": "d1", "split": "dev"}, {"posting_id": "t1", "split": "test"}]


def _labels(tmp_path):
    s = LabelStore(tmp_path / "l.jsonl")
    s.add("d1", 1, "new:none", "unspecified")                                   # the real mistake found in dev
    s.add("d1", 1, "new:data labeling", "preferred")                            # fine
    s.add("d1", 1, "python", "required")                                        # known skills are never flagged
    s.mark_done("d1", 1)
    s.add("t1", 1, "new:N/A", "required")
    s.add("t1", 1, "new:" + "we are looking for someone who can " * 3, "preferred")
    s.add("t1", 1, "new:???", "preferred")
    s.add("t1", 1, "new:x", "preferred")
    s.add("t1", 1, "new:r", "preferred")                                        # 'r' and 'c' are real languages
    s.mark_done("t1", 1)
    s.add("t1", 2, "new:none", "required")                                      # not done: ignored
    return s.replay()


def test_lint_flags_placeholders_sentences_noise_and_single_characters_but_not_real_skills(tmp_path):
    labels, done = _labels(tmp_path)
    got = {(f["posting_id"], f["key"][:12]): f["reason"] for f in lint_labels(labels, done, SAMPLE)}
    assert ("d1", "new:none") in got and "placeholder" in got[("d1", "new:none")]
    assert "placeholder" in got[("t1", "new:N/A")]
    assert any("sentence" in r for r in got.values())
    assert "no letters" in got[("t1", "new:???")] and "single character" in got[("t1", "new:x")]
    flagged = {k for k, _ in got}
    assert ("d1", "python") not in flagged and ("d1", "new:data lab") not in flagged and ("t1", "new:r") not in flagged
    assert all(f["pass"] == 1 for f in lint_labels(labels, done, SAMPLE))        # unfinished pass 2 is ignored
    assert {f["split"] for f in lint_labels(labels, done, SAMPLE)} == {"dev", "test"}


def test_lint_is_quiet_when_everything_is_fine(tmp_path):
    s = LabelStore(tmp_path / "ok.jsonl")
    s.add("d1", 1, "python", "required")
    s.add("d1", 1, "new:data labeling", "preferred")
    s.mark_done("d1", 1)
    labels, done = s.replay()
    assert lint_labels(labels, done, SAMPLE) == []


def test_fix_removes_placeholders_through_the_log_keeps_postings_done_and_is_idempotent(tmp_path):
    from jobskill.gold.labels import revision_summary
    from jobskill.gold.lint import fix_findings
    labels, done = _labels(tmp_path)
    store = LabelStore(tmp_path / "l.jsonl", "gold-lint-fix")
    removed = fix_findings(store, lint_labels(labels, done, SAMPLE))
    assert {(p, k) for p, _, k in removed} == {("d1", "new:none"), ("t1", "new:N/A"), ("t1", "new:???"), ("t1", "new:x")}
    labels2, done2 = store.replay()
    assert "new:none" not in labels2[("d1", 1)] and "python" in labels2[("d1", 1)] and "new:data labeling" in labels2[("d1", 1)]
    assert ("d1", 1) in done2 and ("t1", 1) in done2                              # still done
    assert ("t1", 2) not in done2 and "new:none" in labels2[("t1", 2)]            # unfinished pass 2 untouched
    left = lint_labels(labels2, done2, SAMPLE)
    assert [f["kind"] for f in left] == ["sentence"]                              # sentences need an explicit flag
    ev = store.events()
    assert {e["annotator"] for e in ev if e["action"] in ("remove",)} == {"gold-lint-fix"}
    assert revision_summary(ev, 1)["skills_removed"] == 4
    assert fix_findings(store, lint_labels(labels2, done2, SAMPLE)) == []          # idempotent
    again = fix_findings(store, lint_labels(labels2, done2, SAMPLE), kinds=("placeholder", "noise", "sentence"))
    assert len(again) == 1 and lint_labels(*store.replay(), SAMPLE) == []
