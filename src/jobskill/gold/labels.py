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
        labels: dict[tuple[str, int], dict[str, dict]] = {}
        done: dict[tuple[str, int], str] = {}
        for e in self.events():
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

    def state(self, posting_id: str, pass_no: int) -> dict[str, dict]:
        """Labels of ONE pass only: the other pass is never exposed (pass 1 stays hidden while re-labeling)."""
        return self.replay()[0].get((posting_id, pass_no), {})
