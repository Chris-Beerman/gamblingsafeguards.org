#!/usr/bin/env python3
"""Source watch: fetch every source cited in data/ and flag the ones that changed or vanished.

    python3 tools/watch.py                # check everything, update data/watch.json, write watch-report.md
    python3 tools/watch.py --list         # print the URLs and which records cite them
    python3 tools/watch.py --only kalshi  # check only URLs containing "kalshi"

Standard library only. For each URL it stores the HTTP status and a fingerprint
of the page's visible text, never the text itself. A changed fingerprint is a
prompt for the editor to re-read the source; it is not a finding. Plenty of
sites refuse automated requests (403, 429) and those are recorded as "blocked",
not as dead links.

The weekly GitHub Actions run (.github/workflows/watch.yml) commits
data/watch.json and opens an issue when watch-report.md has anything in it.
"""
import csv
import datetime as dt
import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE = DATA / "watch.json"
REPORT = ROOT / "watch-report.md"
UA = "Mozilla/5.0 (compatible; GamblingSafeguardsObservatory-SourceWatch/1.0; +https://gamblingsafeguards.org/methodology/#dates)"
TODAY = dt.date.today().isoformat()


def cited() -> dict:
    """URL -> sorted list of the records that cite it."""
    uses = {}

    def add(url, where):
        uses.setdefault(url.strip(), set()).add(where)

    for row in csv.DictReader((DATA / "illinois-2026.csv").open(newline="")):
        for url in row["sources"].split():
            add(url, "Illinois: " + row["product"])
    platforms = json.loads((DATA / "platforms.json").read_text())
    for p in platforms["platforms"]:
        for s in p["sources"]:
            add(s["url"], "Platform: " + p["name"])
    for e in json.loads((DATA / "changes.json").read_text())["entries"]:
        for s in e["sources"]:
            add(s["url"], "Change log: " + e["id"])
    for s in json.loads((DATA / "minnesota-2026.json").read_text())["sources"]:
        add(s["url"], "Minnesota")
    for s in json.loads((DATA / "compare.json").read_text())["sources"]:
        add(s["url"], "Sportsbooks vs. prediction markets")
    for f in sorted((DATA / "states").glob("*.json")):
        record = json.loads(f.read_text())
        for s in record["sources"]:
            add(s["url"], "First read: " + record["state"])
    return {u: sorted(w) for u, w in sorted(uses.items())}


def fingerprint(body: bytes, content_type: str) -> str:
    if "html" in content_type or body.lstrip()[:1] == b"<":
        text = body.decode("utf-8", "replace")
        text = re.sub(r"(?is)<(script|style|noscript|svg|template)\b.*?</\1>", " ", text)
        text = re.sub(r"(?s)<!--.*?-->", " ", text)
        text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", text))
        body = re.sub(r"\s+", " ", text).strip().lower().encode()
    return hashlib.sha256(body).hexdigest()[:20]


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.8",
                                               "Accept-Language": "en-US,en;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read(6_000_000)
            return {"status": r.status, "final_url": r.geturl(),
                    "hash": fingerprint(body, r.headers.get("Content-Type", "")), "bytes": len(body)}
    except urllib.error.HTTPError as e:
        return {"status": e.code}
    except Exception as e:  # DNS failure, timeout, TLS error
        return {"status": 0, "error": type(e).__name__}


def classify(status: int) -> str:
    if status == 200:
        return "ok"
    if status in (401, 403, 405, 406, 429, 451, 503):
        return "blocked"
    if status in (404, 410):
        return "gone"
    return "error"


def main() -> None:
    uses = cited()
    if "--list" in sys.argv:
        for url, where in uses.items():
            print(url, "<-", "; ".join(where))
        print(len(uses), "sources")
        return
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    changed, gone, unreachable = [], [], []
    for url, where in uses.items():
        if only and only not in url:
            continue
        old = state.get(url, {})
        new = fetch(url)
        kind = classify(new["status"])
        entry = {**old, "cited_by": where, "last_checked": TODAY, "status": new["status"], "state": kind}
        entry.setdefault("first_checked", TODAY)
        if kind == "ok":
            entry["fails"] = 0
            if old.get("hash") and old["hash"] != new["hash"]:
                entry["last_changed"] = TODAY
                changed.append((url, where))
            entry["hash"], entry["bytes"] = new["hash"], new["bytes"]
            if new["final_url"].rstrip("/") != url.rstrip("/"):
                entry["final_url"] = new["final_url"]
        elif kind in ("gone", "error"):
            entry["fails"] = old.get("fails", 0) + 1
            # one bad week is noise; two in a row is worth a look
            if kind == "gone" or entry["fails"] >= 2:
                (gone if kind == "gone" else unreachable).append((url, where, new.get("error") or new["status"]))
        state[url] = entry
        print(f'{kind:8s} {new["status"]:>3} {url}')
    for url in [u for u in state if u not in uses]:   # no longer cited anywhere
        del state[url]
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")

    lines = []
    if changed:
        lines += ["## Pages whose text changed", "",
                  "Re-read each one. If the protection it describes changed, update the record, set a new "
                  "`last_verified` date and add an entry to `data/changes.json`. If nothing of substance "
                  "changed, just update `last_verified`.", ""]
        lines += [f"- {u}\n  - cited by: {'; '.join(w)}" for u, w in changed] + [""]
    if gone:
        lines += ["## Pages that are gone (404 or 410)", "",
                  "Find the new address or an archived copy, and note on the record that the source moved.", ""]
        lines += [f"- {u} ({s})\n  - cited by: {'; '.join(w)}" for u, w, s in gone] + [""]
    if unreachable:
        lines += ["## Pages that failed twice in a row", ""]
        lines += [f"- {u} ({s})\n  - cited by: {'; '.join(w)}" for u, w, s in unreachable] + [""]
    if lines:
        REPORT.write_text(f"Source watch, {TODAY}\n\n" + "\n".join(lines))
        print(f"\n{len(changed)} changed, {len(gone)} gone, {len(unreachable)} unreachable: see {REPORT.name}")
    else:
        REPORT.unlink(missing_ok=True)
        print("\nnothing to report")


if __name__ == "__main__":
    main()
