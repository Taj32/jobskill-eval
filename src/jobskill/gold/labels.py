"""Append-only gold label store (JSONL). Every action is one line; state is rebuilt by replaying events.

Why JSONL and not the main DuckDB file: the labeler must keep working while extraction or other CLI commands
hold the database (DuckDB allows one writing process), and an append-only log is auditable and git-friendly.
Skill keys are canonical names, or "new:<text>" for skills the dictionary does not know yet.
"""
from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path

NEW_PREFIX = "new:"
REQUIREMENTS = ("required", "preferred", "unspecified")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def replay_events(events: list[dict]) -> tuple[dict, dict]:
    labels: dict[tuple[str, int], dict[str, dict]] = {}
    done: dict[tuple[str, int], str] = {}
    for e in events:
        k = (e.get("posting_id"), e.get("pass"))
        act = e.get("action")
        if act == "add":
            labels.setdefault(k, {})[e["key"]] = {"requirement": e["requirement"], "surface": e.get("surface"),
                                                  "ts": e["ts"], "source": e.get("source", "manual")}
        elif act == "remove":
            labels.get(k, {}).pop(e.get("key"), None)
        elif act == "done":
            done[k] = e["ts"]
        elif act == "reopen":
            done.pop(k, None)
    return labels, done


class LabelStore:
    def __init__(self, path: Path, annotator: str = "self") -> None:
        self.path, self.annotator = Path(path), annotator
        self.corrupt_lines = 0

    # ---- writing ----
    def _append(self, event: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        event = {"ts": _now(), "annotator": self.annotator, **event}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def add(self, posting_id: str, pass_no: int, key: str, requirement: str, surface: str | None = None,
            source: str = "manual") -> None:
        if requirement not in REQUIREMENTS:
            raise ValueError(f"requirement must be one of {REQUIREMENTS}")
        self._append({"action": "add", "posting_id": posting_id, "pass": pass_no, "key": key,
                      "requirement": requirement, "surface": surface or key, "source": source})

    def remove(self, posting_id: str, pass_no: int, key: str) -> None:
        self._append({"action": "remove", "posting_id": posting_id, "pass": pass_no, "key": key})

    def mark_done(self, posting_id: str, pass_no: int) -> None:
        self._append({"action": "done", "posting_id": posting_id, "pass": pass_no})

    def reopen(self, posting_id: str, pass_no: int) -> None:
        self._append({"action": "reopen", "posting_id": posting_id, "pass": pass_no})

    # ---- reading ----
    def events(self) -> list[dict]:
        self.corrupt_lines = 0
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                self.corrupt_lines += 1  # a torn last line after a crash must not break the labeler
        return out

    def replay(self) -> tuple[dict, dict]:
        """Return (labels, done): labels[(posting_id, pass)][key] = {requirement, surface, ts, source};
        done[(posting_id, pass)] = timestamp of the latest `done` that is not followed by `reopen`."""
        return replay_events(self.events())

    def state(self, posting_id: str, pass_no: int) -> dict[str, dict]:
        """Labels of ONE pass only: the other pass is never exposed (pass 1 stays hidden while re-labeling)."""
        return self.replay()[0].get((posting_id, pass_no), {})


def snapshot_at_first_done(events: list[dict]) -> dict[tuple, dict[str, dict]]:
    """Labels of each (posting, pass) exactly as they stood at the FIRST `done`, before any later reopen/edit.

    This is the human-only version of pass 1 when edits followed an external cross-check; it is the fair side
    to compare with an independent pass 2.
    """
    cur: dict[tuple, dict[str, dict]] = {}
    snap: dict[tuple, dict[str, dict]] = {}
    for e in events:
        k = (e.get("posting_id"), e.get("pass"))
        act = e.get("action")
        if act == "add":
            cur.setdefault(k, {})[e["key"]] = {"requirement": e["requirement"], "surface": e.get("surface"),
                                               "ts": e["ts"], "source": e.get("source", "manual")}
        elif act == "remove":
            cur.get(k, {}).pop(e.get("key"), None)
        elif act == "done" and k not in snap:
            snap[k] = {key: dict(v) for key, v in cur.get(k, {}).items()}
    return snap


def revision_summary(events: list[dict], pass_no: int = 1) -> dict:
    """What changed after the first `done` (final labels vs the first-done snapshot)."""
    final, _ = replay_events(events)
    snap = snapshot_at_first_done(events)
    added = removed = changed = 0
    touched = set()
    for (pid, p), first in snap.items():
        if p != pass_no:
            continue
        now = final.get((pid, p), {})
        a = set(now) - set(first)
        r = set(first) - set(now)
        c = {k for k in set(now) & set(first) if now[k]["requirement"] != first[k]["requirement"]}
        added, removed, changed = added + len(a), removed + len(r), changed + len(c)
        if a or r or c:
            touched.add(pid)
    reopened = sum(1 for e in events if e.get("action") == "reopen" and e.get("pass") == pass_no)
    return {"postings_with_changes": len(touched), "skills_added": added, "skills_removed": removed,
            "requirement_changed": changed, "reopen_events": reopened}
