"""S1 sanity checks on REAL fetched data (read-only), and optional real-fixture export.

    python scripts/s1_sanity.py                  # print checks
    python scripts/s1_sanity.py --save-fixtures  # write 2 truncated real postings per ATS to
                                                 # tests/fixtures/real/ (from the response cache)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TRUNC = 400


def checks() -> int:
    db = DATA / "jobskill.duckdb"
    if not db.exists():
        print("no database yet; run init-db and fetch first")
        return 1
    con = duckdb.connect(str(db), read_only=True)
    snap = con.execute("SELECT MAX(snapshot_date) FROM postings_raw").fetchone()[0]
    print(f"snapshot: {snap}")
    if snap is None:
        print("no postings stored yet; run fetch first")
        return 1
    q = lambda sql, *a: con.execute(sql, list(a)).fetchall()  # noqa: E731
    print("\npostings by ATS:", q("SELECT source, COUNT(*) FROM postings_raw WHERE snapshot_date=? GROUP BY 1", snap))
    n, no_desc, esc, no_title, no_posted, no_loc = q(
        """SELECT COUNT(*), SUM(description_html IS NULL OR length(description_html)=0),
                  SUM(description_html LIKE '%&lt;p&gt;%' OR description_html LIKE '%&lt;li&gt;%'),
                  SUM(title IS NULL OR title=''), SUM(posted_at IS NULL), SUM(location IS NULL)
           FROM postings_raw WHERE snapshot_date=?""", snap)[0]
    pct = lambda x: f"{100 * (x or 0) / n:.1f}%"  # noqa: E731
    print(f"\ntotal {n}: no description {pct(no_desc)} | still entity-escaped {pct(esc)} "
          f"| no title {pct(no_title)} | no posted_at {pct(no_posted)} | no location {pct(no_loc)}")
    if esc:
        print("  !! escaped tags remain in some descriptions: unescape_stable may need more passes")
    med = q("SELECT median(length(description_html)) FROM postings_raw WHERE snapshot_date=?", snap)[0][0]
    print(f"median description length: {med:.0f} chars")
    print("\nlargest boards (raw counts are NOT comparable across companies; S2 filters will cut hard):")
    for name, cnt in q("""SELECT c.name, COUNT(*) FROM postings_raw p JOIN companies c USING (company_id)
                          WHERE p.snapshot_date=? GROUP BY 1 ORDER BY 2 DESC LIMIT 5""", snap):
        print(f"  {name}: {cnt}")
    print("\nfetch_log statuses:", q("SELECT status, COUNT(*) FROM fetch_log WHERE snapshot_date=? GROUP BY 1", snap))
    empty = q("""SELECT c.name FROM fetch_log f JOIN companies c USING (company_id)
                 WHERE f.snapshot_date=? AND f.status='ok' AND f.n_postings=0""", snap)
    print("boards that returned 0 postings:", [e[0] for e in empty] or "none")
    return 0


def _trim(obj, keys):
    for k in keys:
        if isinstance(obj.get(k), str):
            obj[k] = obj[k][:TRUNC]
    return obj


def save_fixtures() -> int:
    out = ROOT / "tests" / "fixtures" / "real"
    out.mkdir(parents=True, exist_ok=True)
    saved = 0
    for kind, host in (("greenhouse", "boards-api.greenhouse.io"), ("lever", "api.lever.co")):
        best = None  # smallest board with >=2 postings
        for f in DATA.glob(f"raw/*/{host}/*.json"):
            d = json.loads(f.read_text(encoding="utf-8"))
            if d.get("status") != 200 or "/robots.txt" in d["url"] or "/v1/boards/" in d["url"] and "/jobs" not in d["url"]:
                continue
            try:
                body = json.loads(d["text"])
            except ValueError:
                continue
            items = body.get("jobs") if isinstance(body, dict) else body
            if isinstance(items, list) and len(items) >= 2 and (best is None or len(d["text"]) < best[0]):
                best = (len(d["text"]), d["url"], items)
        if best is None:
            print(f"no cached {kind} response found")
            continue
        _, url, items = best
        parts = [s for s in urlsplit(url).path.split("/") if s]
        token = parts[2]  # /v1/boards/<token>/jobs  or  /v0/postings/<site>
        if kind == "greenhouse":
            sample = [_trim(dict(j), ["content"]) for j in items[:2]]
            payload = {"jobs": sample, "meta": {"total": len(sample)}}
        else:
            sample = []
            for p in items[:2]:
                p = _trim(dict(p), ["description", "descriptionPlain", "additional", "additionalPlain",
                                    "opening", "openingPlain", "descriptionBody", "descriptionBodyPlain"])
                p["lists"] = [dict(x, content=str(x.get("content", ""))[:TRUNC]) for x in p.get("lists", [])]
                sample.append(p)
            payload = sample
        path = out / f"{kind}_{token}.json"
        path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
        print(f"saved {path} (2 postings, text truncated to {TRUNC} chars)")
        saved += 1
    return 0 if saved else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--save-fixtures", action="store_true")
    sys.exit(save_fixtures() if ap.parse_args().save_fixtures else checks())
