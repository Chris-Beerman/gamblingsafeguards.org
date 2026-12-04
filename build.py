#!/usr/bin/env python3
"""Build gamblingsafeguards.org into docs/ (served by GitHub Pages).

    python3 build.py                 # writes docs/
    python3 build.py --preview DIR   # same site with relative links, for opening from disk

No dependencies beyond the standard library. Records live in data/ (one CSV,
the rest JSON; data/states/ holds one first-read record per state, rendered
through src/templates/state.html). Pages are src/pages/*.html: a JSON block between <!--meta and
meta-->, then the page body, which may place generated components with
{{component_name}}. src/templates/base.html supplies the chrome.
"""
import csv
import datetime as dt
import html
import io
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
DATA = ROOT / "data"
try:  # the editor's date (US Central), so a late-evening build is not stamped with tomorrow's UTC date
    from zoneinfo import ZoneInfo
    TODAY = dt.datetime.now(ZoneInfo("America/Chicago")).date()
except Exception:  # no time zone data on this machine
    TODAY = dt.date.today()

SITE_CFG = json.loads((DATA / "site.json").read_text())
SITE = SITE_CFG["url"]


def E(s) -> str:
    """Escape for HTML, with typographic apostrophes (no URL in the data contains one)."""
    return html.escape(re.sub(r"(?<=\w)'(?=\w)|(?<=s)'(?=\s|$|[,.;:)])", "\u2019", str(s)), quote=True)



CRITERIA = [
    ("A", "A_statewide", "Statewide", "A binding state program covers the product statewide."),
    ("B", "B_binding_terms", "Binding terms", "The exclusion is binding, with published terms and length."),
    ("C", "C_follows_person", "Follows the person", "One exclusion follows the person across operators or brands."),
    ("D", "D_hard_to_reverse", "Hard to reverse", "Reinstatement takes a review, not a timer or a support request."),
    ("E", "E_marketing", "Marketing stops", "A rule or published policy stops marketing to excluded people."),
]
# Kinds of gambling that are not legal in Illinois. They are scored, and counted in
# the index, but left out of the "2 of 8" headline.
NOT_LEGAL = {"Offshore sportsbooks and casinos", "Crypto casinos"}
DOOR_STATE = {
    "Casinos": "Shut by the state list",
    "Sportsbooks": "Shut by the state list",
    "Illinois Lottery": "Shut only by a separate Lottery list",
    "Daily fantasy and pick'em": "Law passed, list not yet applied",
    "Sweepstakes casinos": "Operator tools only",
    "Prediction markets": "Platform by platform",
    "Brokerage event contracts": "Support request, one broker",
    "Video gaming terminals": "No binding exclusion",
    "Crypto casinos": "Operator tools only",
    "Offshore sportsbooks and casinos": "Nothing documented",
}


# ---------- small helpers ----------

def long_date(value) -> str:
    """'2026-11-01' -> 'November 1, 2026'; '2026-02' -> 'February 2026'."""
    if isinstance(value, dt.date):
        d = value
        return d.strftime("%B ") + str(d.day) + d.strftime(", %Y")
    parts = str(value).split("-")
    if len(parts) == 2:
        return dt.date(int(parts[0]), int(parts[1]), 1).strftime("%B %Y")
    d = dt.date.fromisoformat(value)
    return d.strftime("%B ") + str(d.day) + d.strftime(", %Y")


def short_date(value) -> str:
    parts = str(value).split("-")
    if len(parts) == 2:
        return dt.date(int(parts[0]), int(parts[1]), 1).strftime("%b %Y")
    d = dt.date.fromisoformat(value)
    return d.strftime("%b ") + str(d.day) + d.strftime(", %Y")


def sort_key(value) -> str:
    return value if len(value) == 10 else value + "-00"


def fmt_score(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else str(x)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def read_page(path: Path):
    text = path.read_text()
    m = re.match(r"<!--meta\n(.*?)\nmeta-->\n?(.*)\Z", text, re.S)
    if not m:
        raise SystemExit(f"{path}: missing meta block")
    return json.loads(m.group(1)), m.group(2)


def fill(template: str, fields: dict, where: str) -> str:
    out = template
    for _ in range(3):  # components may themselves place components
        for k, v in fields.items():
            out = out.replace("{{" + k + "}}", v)
    leftover = sorted(set(re.findall(r"{{[\w-]+}}", out)))
    if leftover:
        raise SystemExit(f"{where}: unfilled placeholders: " + ", ".join(leftover))
    return out


def ld_script(obj) -> str:
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False) + "</script>"


SOURCE_LABELS = json.loads((DATA / "source-labels.json").read_text())


def source_label(url: str) -> str:
    if url in SOURCE_LABELS:
        return SOURCE_LABELS[url]
    return re.sub(r"^www\.", "", re.sub(r"^https?://", "", url).split("/")[0])


def sources_ul(sources, cls="sources") -> str:
    """sources: list of {'label','url'} dicts or bare URLs."""
    items = []
    for s in sources:
        url, label = (s, source_label(s)) if isinstance(s, str) else (s["url"], s["label"])
        kind = "" if isinstance(s, str) or not s.get("type") else f' <span class="src-type">{E(s["type"])}</span>'
        items.append(f'<li><a href="{E(url)}" rel="noopener">{E(label)}</a>{kind}</li>')
    return f'<ul class="{cls}">' + "".join(items) + "</ul>" if items else ""


def mark(state: str, label: str, text: str = "") -> str:
    """A small square that says how far a protection goes. Never colour alone:
    the value or a word always sits beside it."""
    shown = f'<span class="mark-text">{E(text)}</span>' if text else ""
    return (f'<span class="mark mark-{state}" aria-hidden="true"></span>{shown}'
            f'<span class="visually-hidden">{E(label)}</span>')


# ---------- Illinois ----------

def load_illinois():
    rows = list(csv.DictReader((DATA / "illinois-2026.csv").open(newline="")))
    for r in rows:
        r["score"] = float(r["gap_score_0_5"])
        r["uncertain"] = set(filter(None, r["uncertain_criteria"].split(";")))
        r["source_list"] = r["sources"].split()
        r["legal"] = r["product"] not in NOT_LEGAL
        r["slug"] = slug(r["product"])
        total = sum(float(r[c[1]]) for c in CRITERIA)
        if abs(total - r["score"]) > 1e-9:
            raise SystemExit(f'{r["product"]}: criteria sum {total} != gap score {r["score"]}')
    rows.sort(key=lambda r: (not r["legal"], r["score"]))
    return rows


def illinois_facts(rows):
    legal = [r for r in rows if r["legal"]]
    covered = [r for r in legal if r["illinois_sep_applies"] == "Yes"]
    raw = sum(r["score"] for r in rows)
    return {
        "n_products": len(rows), "n_legal": len(legal), "n_covered": len(covered),
        "raw": raw, "raw_max": 5 * len(rows), "index": round(raw / (5 * len(rows)) * 100),
        "last_verified": max(r["last_verified"] for r in rows),
    }


def doors(rows, label_id: str, swing: bool = False) -> str:
    items = []
    for r in rows:
        score = r["score"]
        other = " door-other-list" if score == 0 and r["illinois_sep_applies"] != "Yes" else ""
        items.append(
            f'<li class="door{other}" style="--open:{score}">'
            f'<span class="doorway" aria-hidden="true"><span class="leaf"></span></span>'
            f'<span class="door-name">{E(r["product"])}</span>'
            f'<span class="door-state">{E(DOOR_STATE[r["product"]])}</span>'
            f'<span class="door-score">Gap {fmt_score(score)} of 5</span></li>')
    cls = "door-row" + (" few" if len(rows) < 5 else "") + (" swing" if swing else "")
    return f'<ol class="{cls}" aria-labelledby="{label_id}">' + "".join(items) + "</ol>"


def crit_cell(r, code, key) -> str:
    v = float(r[key])
    if code in r["uncertain"]:
        return mark("unknown", "Not met: nothing documented", "1 (u)")
    if v == 0:
        return mark("yes", "Met", "0")
    if v == 0.5:
        return mark("part", "Partly met", "0.5")
    return mark("no", "Not met", "1")


def il_matrix(rows) -> str:
    head = "".join(f'<th scope="col"><abbr title="{E(c[3])}">{c[0]}</abbr><span class="th-sub">{E(c[2])}</span></th>'
                   for c in CRITERIA)
    body = []
    for group, title in ((True, None), (False, "Not legal in Illinois, but reachable from it")):
        subset = [r for r in rows if r["legal"] == group]
        if title:
            body.append(f'<tr class="group"><th colspan="{len(CRITERIA) + 2}" scope="colgroup">{E(title)}</th></tr>')
        for r in subset:
            cells = "".join(f"<td>{crit_cell(r, c[0], c[1])}</td>" for c in CRITERIA)
            body.append(f'<tr><th scope="row"><a href="#{r["slug"]}">{E(r["product"])}</a></th>{cells}'
                        f'<td class="num total">{fmt_score(r["score"])}</td></tr>')
    f = illinois_facts(rows)
    foot = (f'<tr><th scope="row">All ten</th><td colspan="{len(CRITERIA)}"></td>'
            f'<td class="num total">{fmt_score(f["raw"])} of {f["raw_max"]}</td></tr>')
    return ('<div class="table-wrap"><table class="matrix"><caption class="visually-hidden">Illinois gap scores by '
            'product and criterion</caption><thead><tr><th scope="col">Kind of gambling</th>' + head +
            '<th scope="col" class="num">Gap<span class="th-sub">0 to 5</span></th></tr></thead><tbody>' +
            "".join(body) + "</tbody><tfoot>" + foot + "</tfoot></table></div>")


def criteria_key() -> str:
    rows = "".join(f"<div><dt>{c[0]}. {E(c[2])}</dt><dd>{E(c[3])}</dd></div>" for c in CRITERIA)
    legend = ('<p class="legend">' + "".join(
        f'<span><span class="mark mark-{state}"></span>{text}</span>' for state, text in (
            ("yes", "0, met"), ("part", "0.5, partly met"), ("no", "1, not met"),
            ("unknown", "1 (u), nothing documented, so not credited"))) + "</p>")
    return f'<dl class="criteria">{rows}</dl>{legend}'


def il_records(rows) -> str:
    out = []
    fields = [("examples", "Examples"), ("minimum_age", "Minimum age"), ("regulator", "Regulator"),
              ("illinois_sep_applies", "State self-exclusion list applies"), ("separate_exclusion", "Separate exclusion"),
              ("cross_platform", "Follows the person"), ("duration", "How long it lasts"),
              ("reversal", "Getting back in"), ("marketing_stops", "Marketing to excluded people")]
    for r in rows:
        dl = "".join(f"<div><dt>{E(label)}</dt><dd>{E(r[key])}</dd></div>" for key, label in fields)
        out.append(
            f'<section class="record" id="{r["slug"]}"><header><h3>{E(r["product"])}</h3>'
            f'<p class="record-score">Gap {fmt_score(r["score"])} of 5</p></header>'
            f'<p class="record-gap">{E(r["key_gap"])}.</p><dl class="fields">{dl}</dl>'
            f'<details class="record-sources"><summary>Sources ({len(r["source_list"])}), last verified '
            f'{long_date(r["last_verified"])}</summary>{sources_ul(r["source_list"])}</details></section>')
    return "".join(out)


def il_ages(rows) -> str:
    body = "".join(f'<tr><th scope="row">{E(r["product"])}</th><td>{E(r["minimum_age"])}</td>'
                   f'<td>{E(r["age_source"])}</td></tr>' for r in rows)
    return ('<div class="table-wrap"><table class="plain"><thead><tr><th scope="col">Kind of gambling</th>'
            '<th scope="col">Minimum age</th><th scope="col">Where the age comes from</th></tr></thead><tbody>' +
            body + "</tbody></table></div>")


# ---------- change log ----------

def load_changes():
    d = json.loads((DATA / "changes.json").read_text())
    d["entries"].sort(key=lambda e: sort_key(e["date"]), reverse=True)
    return d


def change_item(e, kinds, full=True) -> str:
    when = f'<time datetime="{E(e["date"])}">{short_date(e["date"])}</time>'
    tags = f'<span class="tag">{E(e["scope"])}</span><span class="tag tag-kind">{E(kinds[e["kind"]])}</span>'
    if not full:
        return (f'<li><div class="chg-when">{when}</div><div class="chg-body"><p class="chg-title">'
                f'<a href="/changes/#{e["id"]}">{E(e["title"])}</a></p><p class="chg-tags">{tags}</p></div></li>')
    return (f'<li id="{e["id"]}"><div class="chg-when">{when}</div><div class="chg-body">'
            f'<h3 class="chg-title">{E(e["title"])}</h3><p class="chg-tags">{tags}'
            f'<span class="tag tag-status">{E(e["status"])}</span></p><p>{E(e["summary"])}</p>'
            f'<p class="chg-effect"><b>What it means for protection.</b> {E(e["effect"])}</p>'
            f'{sources_ul(e["sources"], "sources inline")}'
            f'<p class="chg-verified">Checked {long_date(e["verified"])}</p></div></li>')


def changes_list(changes, limit=None, scope=None, full=True) -> str:
    entries = [e for e in changes["entries"] if scope is None or e["scope"] == scope]
    if limit:
        entries = entries[:limit]
    cls = "changes" if full else "changes compact"
    return f'<ol class="{cls}">' + "".join(change_item(e, changes["kinds"], full) for e in entries) + "</ol>"


def changes_feed(changes) -> str:
    def rfc(d):
        d = d if len(d) == 10 else d + "-01"
        return d + "T12:00:00Z"
    entries = []
    for e in changes["entries"]:
        body = (f'<p>{E(e["summary"])}</p><p><b>What it means for protection.</b> {E(e["effect"])}</p>' +
                sources_ul(e["sources"]))
        entries.append(
            f'<entry><title>{E(e["title"])}</title><id>{SITE}/changes/#{e["id"]}</id>'
            f'<link href="{SITE}/changes/#{e["id"]}"/><updated>{rfc(e["date"])}</updated>'
            f'<category term="{E(e["scope"])}"/><content type="html">{E(body)}</content></entry>')
    updated = rfc(max(sort_key(e["date"]) for e in changes["entries"]).replace("-00", "-01"))
    return ('<?xml version="1.0" encoding="utf-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom">'
            f'<title>{E(SITE_CFG["name"])}: change log</title><id>{SITE}/changes/</id>'
            f'<link href="{SITE}/changes/"/><link rel="self" href="{SITE}/changes/feed.xml"/>'
            f'<updated>{updated}</updated><author><name>{E(SITE_CFG["editor"]["name"])}</name></author>' +
            "".join(entries) + "</feed>\n")


# ---------- states ----------

STATE_DIR = DATA / "states"
NUM_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}

# How a kind of gambling stands against self-exclusion on a first-read page.
ST_EXCL = {
    "state": ("yes", "State list", "a state-run list reaches it"),
    "separate": ("yes", "Its own state-run list", "a separate state-run list, with its own enrollment"),
    "partial": ("part", "Partly", "a state-run program that stops short of a full exclusion"),
    "venue": ("part", "Venue by venue", "each venue or tribal nation keeps its own"),
    "shared": ("part", "Shared list, not state-run", "one enrollment reaches several operators, run outside state government"),
    "operator": ("part", "Operator by operator", "each operator keeps its own, under state rules"),
    "none": ("no", "None found", "no exclusion found in the pages read"),
    "unread": ("blank", "Not yet read", "left for the full audit"),
}
PROGRAM_FIELDS = [("run_by", "Run by", False), ("reaches", "What it reaches", True), ("enroll", "How to enroll", True),
                  ("terms", "How long it lasts", True), ("removal", "Getting off the list", True),
                  ("also", "Also on the record", False)]
RECORD_KEYS = ("code", "state", "slug", "status", "last_verified", "headline", "lede", "reach", "programs",
               "coverage", "unread", "sources")


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def load_state_records() -> dict:
    """data/states/<slug>.json, keyed by state code: first reads of each state's self-exclusion lists."""
    out = {}
    for f in sorted(STATE_DIR.glob("*.json")):
        where = f"data/states/{f.name}"
        r = json.loads(f.read_text())
        missing = [k for k in RECORD_KEYS if k not in r]
        if missing:
            raise SystemExit(f"{where}: missing " + ", ".join(missing))
        if r["slug"] != f.stem:
            raise SystemExit(f"{where}: slug '{r['slug']}' does not match the file name")
        if r["status"] != "first-read":
            raise SystemExit(f"{where}: status must be 'first-read'")
        dt.date.fromisoformat(r["last_verified"])
        if not 30 <= len(r["lede"]) <= 250:
            raise SystemExit(f"{where}: lede is {len(r['lede'])} characters; keep it between 30 and 250")
        for row in r["coverage"]:
            if row["exclusion"] not in ST_EXCL:
                raise SystemExit(f"{where}: unknown exclusion '{row['exclusion']}' for {row['product']}")
        for prog in r["programs"]:
            if not prog.get("name") or not prog.get("run_by"):
                raise SystemExit(f"{where}: every list needs a name and 'run_by'")
        if not r["sources"]:
            raise SystemExit(f"{where}: a record needs at least one source")
        urls = [s["url"] for s in r["sources"]]
        if len(urls) != len(set(urls)):
            raise SystemExit(f"{where}: a source is listed twice")
        if r["code"] in out:
            raise SystemExit(f"{where}: second record for {r['code']}")
        out[r["code"]] = r
    return out


def merge_states(states, records):
    """Give each state with a first-read record its status, link and summary on the hub."""
    known = {s["code"] for s in states["states"]}
    stray = sorted(set(records) - known)
    if stray:
        raise SystemExit("data/states/: no tile for " + ", ".join(stray))
    for s in states["states"]:
        r = records.get(s["code"])
        if not r:
            continue
        if s["status"] != "queued":
            raise SystemExit(f'{s["name"]} is already {s["status"]} in data/states.json; it cannot also be a first read')
        if s["name"] != r["state"]:
            raise SystemExit(f'data/states/{r["slug"]}.json: state name does not match data/states.json')
        s.update(status="first-read", slug=r["slug"], year=int(r["last_verified"][:4]),
                 last_verified=r["last_verified"], headline=cap(r["headline"]), lists=len(r["programs"]),
                 reach=r["reach"])
    return states


def tile_grid(states) -> str:
    tiles = []
    for s in states["states"]:
        style = f'grid-column:{s["col"] + 1};grid-row:{s["row"] + 1}'
        label = f'{s["name"]}: {states["statuses"][s["status"]]}'
        inner = f'<span class="tile-code">{s["code"]}</span>'
        if s["status"] == "scored":
            inner += f'<span class="tile-num">{s["index"]}</span>'
        if s.get("slug"):
            tiles.append(f'<a class="tile tile-{s["status"]}" style="{style}" href="/states/{s["slug"]}/" '
                         f'title="{E(label)}" aria-label="{E(label)}">{inner}</a>')
        else:
            tiles.append(f'<span class="tile tile-queued" style="{style}" title="{E(label)}" role="img" '
                         f'aria-label="{E(label)}">{inner}</span>')
    present = {s["status"] for s in states["states"]}
    keys = [("scored", "Scored, with its gap index"), ("documented", "Documented and checked, not yet scored"),
            ("first-read", "First read, not yet checked by the editor"), ("queued", "Not yet audited")]
    key = '<p class="legend">' + "".join(
        f'<span><span class="key key-{k}"></span>{text}</span>' for k, text in keys if k in present) + "</p>"
    return '<div class="tiles" role="group" aria-label="Audit status by state">' + "".join(tiles) + "</div>" + key


def states_published(states) -> str:
    rows = []
    for s in states["states"]:
        if s["status"] not in ("scored", "documented"):
            continue
        figure = (f'<span class="pub-num">{s["index"]}</span><span class="pub-unit">gap index, 0 to 100</span>'
                  if s["status"] == "scored" else '<span class="pub-unit">Scores due with the 2027 report</span>')
        rows.append(
            f'<li><a href="/states/{s["slug"]}/"><span class="pub-main"><span class="pub-name">{E(s["name"])}</span>'
            f'<span class="pub-line">{E(s["headline"])}</span><span class="pub-meta">'
            f'{E(states["statuses"][s["status"]])}. Last verified {long_date(s["last_verified"])}.</span></span>'
            f'<span class="pub-fig">{figure}</span></a></li>')
    return '<ul class="published">' + "".join(rows) + "</ul>"


def first_reads_table(states) -> str:
    rows = sorted((s for s in states["states"] if s["status"] == "first-read"), key=lambda s: s["name"])
    if not rows:
        return ""
    body = "".join(
        f'<tr><th scope="row"><a href="/states/{s["slug"]}/">{E(s["name"])}</a></th>'
        f'<td class="num">{s["lists"] if s["lists"] else "None found"}</td><td>{E(s["reach"] or "Not applicable")}</td>'
        f'<td>{E(s["headline"])}</td></tr>' for s in rows)
    return ('<div class="table-wrap"><table class="plain first-reads"><caption class="visually-hidden">First reads: '
            'state-run self-exclusion lists by state</caption><thead><tr><th scope="col">State</th>'
            '<th scope="col" class="num">State-run lists</th><th scope="col">What they reach</th>'
            '<th scope="col">What the first read found</th></tr></thead><tbody>' + body + "</tbody></table></div>")


def states_counts(states) -> dict:
    c = {"scored": 0, "documented": 0, "first-read": 0, "queued": 0}
    for s in states["states"]:
        c[s["status"]] += 1
    return c


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def states_tally(sc) -> str:
    parts = [f'{sc["scored"]} state scored', f'{sc["documented"]} documented and checked']
    if sc["first-read"]:
        parts.append(plural(sc["first-read"], "first read", "first reads"))
    if sc["queued"]:
        parts.append(f'{sc["queued"]} not yet audited')
    return ", ".join(parts) + "."


def first_reads_summary(records) -> str:
    """'As of <date>: 49 jurisdictions, 61 state-run lists, and 12 jurisdictions where none was found.'"""
    if not records:
        return ""
    n_lists = sum(len(r["programs"]) for r in records.values())
    n_none = sum(1 for r in records.values() if not r["programs"])
    when = long_date(max(r["last_verified"] for r in records.values()))
    none = (f', and {plural(n_none, "jurisdiction", "jurisdictions")} where no state-run list was found'
            if n_none else "")
    return (f'As of {when}: {plural(len(records), "jurisdiction", "jurisdictions")}, '
            f'{plural(n_lists, "state-run list", "state-run lists")}{none}.')


def states_strip(sc, rubric_version) -> str:
    cells = [("Scored", plural(sc["scored"], "state", "states")),
             ("Documented and checked", plural(sc["documented"], "state", "states"))]
    if sc["first-read"]:
        cells.append(("First reads", plural(sc["first-read"], "jurisdiction", "jurisdictions")))
    if sc["queued"]:
        cells.append(("Not yet audited", plural(sc["queued"], "jurisdiction", "jurisdictions")))
    out = "".join(f"<div><dt>{E(k)}</dt><dd>{E(v)}</dd></div>" for k, v in cells)
    return (f'<dl class="strip">{out}<div><dt>Rubric</dt><dd><a href="/methodology/">Version {E(rubric_version)}</a>'
            f'</dd></div></dl>')


def state_fields(r) -> dict:
    """The pieces of one first-read state page, keyed by the placeholders in src/templates/state.html."""
    n, name = len(r["programs"]), r["state"]
    used = [k for k in ST_EXCL if any(row["exclusion"] == k for row in r["coverage"])]
    if r["coverage"]:
        body = "".join(
            f'<tr><th scope="row">{E(row["product"])}</th><td>{E(row["standing"])}</td>'
            f'<td class="nowrap">{mark(ST_EXCL[row["exclusion"]][0], "", ST_EXCL[row["exclusion"]][1])}</td>'
            f'<td>{E(row["detail"])}</td></tr>' for row in r["coverage"])
        coverage = ('<div class="table-wrap"><table class="plain"><thead><tr><th scope="col">Kind of gambling</th>'
                    f'<th scope="col">Standing in {E(name)}</th><th scope="col">Self-exclusion</th>'
                    '<th scope="col">What the first read found</th></tr></thead><tbody>' + body +
                    "</tbody></table></div>")
        legend = '<p class="legend wrap">' + "".join(
            f'<span><span class="mark mark-{ST_EXCL[k][0]}"></span>{E(ST_EXCL[k][1])}: {E(ST_EXCL[k][2])}</span>'
            for k in used) + "</p>"
    else:
        coverage = legend = ""
    if r.get("coverage_intro"):
        intro = E(r["coverage_intro"])
    elif n == 0:
        intro = (f"No state-run self-exclusion list was found for {E(name)} in this first read. The table records "
                 f"what was found for each kind of gambling the state licenses, runs or hosts.")
    else:
        intro = (f'{E(name)} has {NUM_WORDS.get(n, str(n))} state-run self-exclusion {"list" if n == 1 else "lists"} '
                 f'on this record. The table shows which kinds of gambling {"it reaches" if n == 1 else "they reach"}, '
                 f'as far as the pages read for this first pass say.')
    programs = ""
    if n:
        parts = [f'<h2>The state-run {"list" if n == 1 else "lists"}</h2>'
                 f'<p class="measure">Terms as the regulator publishes them. A field marked “not stated” means the '
                 f'pages read did not say, not that the answer is no.</p>']
        for prog in r["programs"]:
            dl = ""
            for key, label, always in PROGRAM_FIELDS:
                if prog.get(key):
                    dl += f"<div><dt>{E(label)}</dt><dd>{E(prog[key])}</dd></div>"
                elif always:
                    dl += f'<div class="blank"><dt>{E(label)}</dt><dd>Not stated on the pages read</dd></div>'
            parts.append(f'<section class="record" id="{slug(prog["name"])}"><header><h3>{E(prog["name"])}</h3>'
                         f'</header><dl class="fields">{dl}</dl></section>')
        programs = "".join(parts)
    if n == 0:
        outside = "no state-run list was found here that could reach them"
    elif n == 1:
        outside = "the list recorded here does not name them"
    else:
        outside = "none of the lists recorded here names them"
    unread = ""
    if r["unread"]:
        unread = ('<h2>Not yet read</h2><div class="measure"><p>Left for the full audit, and for anyone who can send '
                  'the documents:</p><ul>' + "".join(f"<li>{E(u)}</li>" for u in r["unread"]) + "</ul></div>")
    return {
        "st_name": E(name), "st_slug": r["slug"], "st_h1": f'{E(name)}: {E(r["headline"])}', "st_lede": E(r["lede"]),
        "st_lists": str(n) if n else "None found", "st_verified": long_date(r["last_verified"]),
        "st_coverage_intro": intro, "st_coverage": coverage, "st_legend": legend, "st_programs": programs,
        "st_outside": outside, "st_unread": unread, "st_sources": sources_ul(r["sources"]),
    }


def state_lists_csv(records) -> str:
    cols = ["state_code", "state", "list", "run_by", "reaches", "enroll", "terms", "removal", "also", "status",
            "last_verified"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in sorted(records.values(), key=lambda r: r["state"]):
        for prog in r["programs"]:
            w.writerow([r["code"], r["state"], prog["name"], prog["run_by"], prog.get("reaches", ""),
                        prog.get("enroll", ""), prog.get("terms", ""), prog.get("removal", ""), prog.get("also", ""),
                        r["status"], r["last_verified"]])
    return buf.getvalue()


def state_coverage_csv(records) -> str:
    cols = ["state_code", "state", "state_run_lists", "product", "standing", "exclusion", "detail", "status",
            "sources", "last_verified"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for r in sorted(records.values(), key=lambda r: r["state"]):
        srcs = " ".join(s["url"] for s in r["sources"])
        for row in r["coverage"] or [{"product": "", "standing": "", "exclusion": "", "detail": ""}]:
            w.writerow([r["code"], r["state"], len(r["programs"]), row["product"], row["standing"], row["exclusion"],
                        row["detail"], r["status"], srcs, r["last_verified"]])
    return buf.getvalue()


# ---------- Minnesota ----------

EXCL = {"yes": ("yes", "Covered"), "partial": ("part", "Venue by venue"), "operator": ("part", "Inside each app or site"),
        "none": ("no", "None")}
PUB = {"full": ("yes", "Full process published"), "partial": ("part", "Partly published"), "none": ("no", "Nothing published")}


def mn_coverage(mn) -> str:
    body = "".join(
        f'<tr><th scope="row">{E(r["product"])}</th><td>{E(r["status"])}</td>'
        f'<td class="nowrap">{mark(*EXCL[r["exclusion"]], EXCL[r["exclusion"]][1])}</td><td>{E(r["detail"])}</td></tr>'
        for r in mn["coverage"])
    return ('<div class="table-wrap"><table class="plain"><thead><tr><th scope="col">Kind of gambling</th>'
            '<th scope="col">Standing in Minnesota</th><th scope="col">Self-exclusion</th>'
            '<th scope="col">What the record shows</th></tr></thead><tbody>' + body + "</tbody></table></div>")


def mn_tribes(mn) -> str:
    body = "".join(
        f'<tr><th scope="row">{E(r["tribe"])}</th><td>{E(r["casinos"])}</td>'
        f'<td class="nowrap">{mark(*PUB[r["published"]], PUB[r["published"]][1])}</td><td>{E(r["detail"])}</td></tr>'
        for r in mn["tribes"])
    return ('<div class="table-wrap"><table class="plain"><thead><tr><th scope="col">Tribal nation</th>'
            '<th scope="col">Casinos</th><th scope="col">Published</th><th scope="col">What is published</th>'
            '</tr></thead><tbody>' + body + "</tbody></table></div>")


# ---------- platforms ----------

FLAG_COLS = [
    ("self_serve", "Exclude without asking support",
     {"yes": ("yes", "Yes"), "request": ("part", "By request"), "none": ("no", "No tool found")}),
    ("terms", "Terms published",
     {"yes": ("yes", "Yes"), "no": ("no", "No")}),
    ("locks", "Holds for the full term",
     {"yes": ("yes", "Yes"), "review": ("part", "Lifted on review"), "unpublished": ("unknown", "Not published"),
      "unrecorded": ("blank", "Not recorded")}),
    ("shared", "Reaches other platforms",
     {"live": ("yes", "Yes"), "partial": ("part", "Fantasy only"), "pending": ("part", "Announced"),
      "no": ("no", "No")}),
    ("deposit_limits", "Deposit limits",
     {"yes": ("yes", "Yes"), "unrecorded": ("blank", "Not recorded")}),
]


def platform_matrix(pf) -> str:
    head = "".join(f'<th scope="col">{E(c[1])}</th>' for c in FLAG_COLS)
    body = []
    for g in pf["groups"]:
        members = [p for p in pf["platforms"] if p["group"] == g["id"]]
        body.append(f'<tr class="group"><th colspan="{len(FLAG_COLS) + 1}" scope="colgroup">{E(g["name"])}</th></tr>')
        for p in members:
            cells = ""
            for key, _, legend in FLAG_COLS:
                v = p["flags"].get(key)
                if v is None:
                    cells += '<td class="na">Not applicable</td>'
                else:
                    state, text = legend[v]
                    cells += f'<td class="nowrap">{mark(state, text, text)}</td>'
            body.append(f'<tr><th scope="row"><a href="#{p["id"]}">{E(p["name"])}</a></th>{cells}</tr>')
    return ('<div class="table-wrap"><table class="matrix platform-matrix"><caption class="visually-hidden">What each '
            'platform publishes about self-exclusion</caption><thead><tr><th scope="col">Platform</th>' + head +
            "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>")


def platform_records(pf) -> str:
    fields = [("self_exclusion", "Self-exclusion"), ("terms", "Terms"), ("reversal", "Ending it early"),
              ("breaks", "Shorter breaks"), ("limits", "Limits"), ("positions", "Open positions"),
              ("cross_platform", "Reach beyond this platform"), ("marketing", "Marketing"), ("min_age", "Minimum age")]
    out = []
    for g in pf["groups"]:
        out.append(f'<h3 class="group-head">{E(g["name"])}</h3><p class="group-about">{E(g["about"])}</p>')
        for p in (p for p in pf["platforms"] if p["group"] == g["id"]):
            dl = "".join(
                f'<div><dt>{E(label)}</dt><dd>{E(p[key])}</dd></div>' if p.get(key)
                else f'<div class="blank"><dt>{E(label)}</dt><dd>Not recorded</dd></div>'
                for key, label in fields)
            src = (f'<details class="record-sources"><summary>Sources ({len(p["sources"])}), last verified '
                   f'{long_date(p["last_verified"])}</summary>{sources_ul(p["sources"])}</details>' if p["sources"]
                   else f'<p class="record-sources none">No published source located. Last checked '
                        f'{long_date(p["last_verified"])}.</p>')
            out.append(f'<section class="record" id="{p["id"]}"><header><h4>{E(p["name"])}</h4></header>'
                       f'<dl class="fields">{dl}</dl>{src}</section>')
    return "".join(out)


def platforms_csv(pf) -> str:
    cols = ["id", "name", "group", "min_age", "self_exclusion", "terms", "reversal", "breaks", "limits", "positions",
            "cross_platform", "marketing", "flag_self_serve", "flag_terms", "flag_locks", "flag_shared",
            "flag_deposit_limits", "sources", "last_verified"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for p in pf["platforms"]:
        row = {**p, **{"flag_" + k: v for k, v in p["flags"].items()},
               "sources": " ".join(s["url"] for s in p["sources"])}
        w.writerow(["" if row.get(c) is None else row[c] for c in cols])
    return buf.getvalue()


def changes_csv(changes) -> str:
    cols = ["id", "date", "scope", "kind", "title", "summary", "effect", "status", "sources", "verified"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    for e in changes["entries"]:
        w.writerow([" ".join(s["url"] for s in e["sources"]) if c == "sources" else e[c] for c in cols])
    return buf.getvalue()


# ---------- comparison, tracks ----------

def compare_table(rows) -> str:
    body = "".join(f'<tr><th scope="row">{E(r["protection"])}</th><td>{E(r["sportsbook"])}</td>'
                   f'<td>{E(r["prediction"])}</td></tr>' for r in rows)
    return ('<div class="table-wrap"><table class="plain compare"><thead><tr><th scope="col">Protection</th>'
            '<th scope="col">Illinois-licensed sportsbook</th><th scope="col">Prediction market or event contract</th>'
            '</tr></thead><tbody>' + body + "</tbody></table></div>")


def tracks_list(tracks, counts) -> str:
    out = []
    for t in tracks:
        label = t["status_label"].format(**counts)
        now = t["now"].format(**counts)
        state = {"published": "yes", "started": "part"}[t["status"]]
        out.append(
            f'<li><div class="trk-main"><h3><a href="{t["href"]}">{E(t["name"])}</a></h3>'
            f'<p class="trk-q">{E(t["question"])}</p></div>'
            f'<div class="trk-status"><p class="trk-label">{mark(state, "", label)}</p>'
            f'<p>{E(now)}</p><p class="trk-next">Next: {E(t["next"])}</p></div></li>')
    return '<ul class="tracks">' + "".join(out) + "</ul>"


# ---------- site chrome ----------

def nav_html(current: str) -> str:
    out = []
    for item in SITE_CFG["nav"]:
        here = current == item["href"] or (item["href"] != "/" and current.startswith(item["href"]))
        cur = ' aria-current="page"' if current == item["href"] else (' aria-current="true"' if here else "")
        out.append(f'<a href="{item["href"]}"{cur}>{E(item["label"])}</a>')
    return "\n      ".join(out)


def breadcrumb_ld(trail):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": name, "item": SITE + path} for i, (path, name) in enumerate(trail)]}


def editor_ref():
    return {"@type": "Person", "@id": SITE + "/about/#editor", "name": SITE_CFG["editor"]["name"], "url": SITE + "/about/"}


WEBSITE_LD = {"@context": "https://schema.org", "@type": "WebSite", "@id": SITE + "/#website",
              "name": SITE_CFG["name"], "url": SITE + "/", "description": SITE_CFG["descriptor"] + ".",
              "inLanguage": "en",
              "publisher": {"@type": "Organization", "@id": SITE + "/#publisher", "name": SITE_CFG["name"],
                            "url": SITE + "/", "founder": editor_ref()}}


def dataset_ld(name, description, path, files, modified, variables=None):
    d = {"@context": "https://schema.org", "@type": "Dataset", "name": name, "description": description,
         "url": SITE + path, "license": "https://creativecommons.org/licenses/by/4.0/", "isAccessibleForFree": True,
         "creator": editor_ref(), "publisher": {"@id": SITE + "/#publisher"}, "dateModified": modified,
         "distribution": [{"@type": "DataDownload", "encodingFormat": fmt, "contentUrl": SITE + url}
                          for fmt, url in files]}
    if variables:
        d["variableMeasured"] = variables
    return d


def relativize(page_html: str, depth: int) -> str:
    """Rewrite root-relative links so the built site opens from a folder."""
    prefix = "../" * depth or "./"

    def fix(m):
        attr, path = m.group(1), m.group(2)
        path, _, frag = path.partition("#")
        if path == "" or path.endswith("/"):
            path += "index.html"
        return f'{attr}="{prefix}{path}{"#" + frag if frag else ""}"'

    return re.sub(r'\b(href|src)="/(?!/)([^"]*)"', fix, page_html)


def main() -> None:
    preview = None
    if "--preview" in sys.argv:
        preview = Path(sys.argv[sys.argv.index("--preview") + 1]).resolve()
    out_dir = preview or ROOT / "docs"

    template = (SRC / "templates" / "base.html").read_text()
    rows = load_illinois()
    il = illinois_facts(rows)
    changes = load_changes()
    records = load_state_records()
    states = merge_states(json.loads((DATA / "states.json").read_text()), records)
    mn = json.loads((DATA / "minnesota-2026.json").read_text())
    pf = json.loads((DATA / "platforms.json").read_text())
    compare = json.loads((DATA / "compare.json").read_text())
    tracks = json.loads((DATA / "tracks.json").read_text())
    sc = states_counts(states)
    n_platforms = sum(1 for p in pf["platforms"] if p["group"] != "registry")
    counts = {"n_platforms": n_platforms, "n_compare": len(compare["rows"]), "n_scored": sc["scored"],
              "n_documented": sc["documented"], "n_first": sc["first-read"], "n_queued": sc["queued"],
              "n_products": il["n_products"],
              "n_changes": len(changes["entries"])}
    audited = [p for p in pf["platforms"] if p["group"] != "registry"]
    flag_count = lambda key, value: sum(1 for p in audited if p["flags"][key] == value)  # noqa: E731
    if not (flag_count("terms", "no") * 2 == len(audited) and flag_count("locks", "review") == 1
            and flag_count("self_serve", "none") == 1):
        raise SystemExit("platforms.html: the findings ('Half...', 'One lifts...', 'one documents no tool') "
                         "no longer match data/platforms.json; reword them")
    legal_rows = [r for r in rows if r["legal"]]
    other_rows = [r for r in rows if not r["legal"]]

    components = {
        # figures, as text
        "il_index": str(il["index"]), "il_raw": fmt_score(il["raw"]), "il_raw_max": str(il["raw_max"]),
        "il_covered": str(il["n_covered"]), "il_legal": str(il["n_legal"]), "il_products": str(il["n_products"]),
        "il_verified": long_date(il["last_verified"]), "mn_verified": long_date(mn["last_verified"]),
        "pf_verified": long_date(pf["as_of"]), "n_platforms": str(n_platforms), "n_compare": str(len(compare["rows"])),
        "n_scored": str(sc["scored"]), "n_documented": str(sc["documented"]), "n_queued": str(sc["queued"]),
        "n_first": str(sc["first-read"]), "n_first_lists": str(sum(len(r["programs"]) for r in records.values())),
        "n_first_none": str(sum(1 for r in records.values() if not r["programs"])),
        "first_read_date": long_date(max((r["last_verified"] for r in records.values()), default=TODAY.isoformat())),
        "first_reads_summary": first_reads_summary(records),
        "states_tally": states_tally(sc), "states_strip": states_strip(sc, SITE_CFG["rubric_version"]),
        "first_reads_table": first_reads_table(states),
        "n_changes": str(len(changes["entries"])), "rubric_version": SITE_CFG["rubric_version"],
        "latest_change": long_date(changes["entries"][0]["date"]),
        "pf_self_serve": str(flag_count("self_serve", "yes")), "pf_request": str(flag_count("self_serve", "request")),
        "pf_no_tool": str(flag_count("self_serve", "none")), "pf_terms_unpublished": str(flag_count("terms", "no")),
        "pf_shared_live": str(flag_count("shared", "live")), "pf_locks": str(flag_count("locks", "yes")),
        "pf_recheck": long_date(max(p["last_verified"] for p in pf["platforms"])),
        "mn_tribes_full": str(sum(1 for t in mn["tribes"] if t["published"] == "full")),
        "mn_tribes_none": str(sum(1 for t in mn["tribes"] if t["published"] == "none")),
        "mn_tribes_total": str(len(mn["tribes"])),
        "contact": f'<a href="mailto:{SITE_CFG["contact_email"]}?subject={SITE_CFG["contact_subject"].replace(" ", "%20")}">'
                   f'{SITE_CFG["contact_email"]}</a>',
        "repo_url": "https://github.com/" + SITE_CFG["repo"],
        # components
        "doors_home": doors(legal_rows, "doors-caption", swing=True),
        "doors_il": doors(legal_rows, "doors-il-caption"),
        "doors_il_other": doors(other_rows, "doors-other-caption"),
        "il_matrix": il_matrix(rows), "criteria_key": criteria_key(), "il_records": il_records(rows),
        "il_ages": il_ages(rows),
        "il_changes": changes_list(changes, scope="Illinois"),
        "changes_all": changes_list(changes), "changes_latest": changes_list(changes, limit=4, full=False),
        "tile_grid": tile_grid(states), "states_published": states_published(states),
        "mn_coverage": mn_coverage(mn), "mn_tribes": mn_tribes(mn), "mn_sources": sources_ul(mn["sources"]),
        "platform_matrix": platform_matrix(pf), "platform_records": platform_records(pf),
        "compare_table": compare_table(compare["rows"]), "compare_sources": sources_ul(compare["sources"]),
        "tracks": tracks_list(tracks, counts),
    }

    pages = {}
    for f in sorted((SRC / "pages").glob("*.html")):
        meta, body = read_page(f)
        pages[meta["path"]] = (meta, body, f.stem)

    state_tpl = (SRC / "templates" / "state.html").read_text()
    for r in sorted(records.values(), key=lambda r: r["state"]):
        body = state_tpl
        for k, v in state_fields(r).items():
            body = body.replace("{{" + k + "}}", v)
        path = f'/states/{r["slug"]}/'
        year = r["last_verified"][:4]
        meta = {"path": path, "lastmod": r["last_verified"],
                "title": f'{r["state"]} gambling self-exclusion lists, first read {year} | {SITE_CFG["name"]}',
                "og_title": f'{r["state"]}: {r["headline"]}',
                "description": f'{r["lede"]} First read {long_date(r["last_verified"])}; not yet checked by the '
                               f'editor, not scored.'}
        if path in pages:
            raise SystemExit(f"{path} has both a page in src/pages and a record in data/states")
        pages[path] = (meta, body, "state-" + r["slug"])

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    shutil.copytree(SRC / "static", out_dir / "static")
    (out_dir / ".nojekyll").write_text("")
    if not preview:
        (out_dir / "CNAME").write_text(SITE_CFG["canonical_domain"] + "\n")

    # Data downloads: the same records the pages are built from.
    dd = out_dir / "data"
    dd.mkdir()
    shutil.copy(DATA / "illinois-2026.csv", dd / "illinois-2026.csv")
    (dd / "platforms.csv").write_text(platforms_csv(pf))
    (dd / "changes.csv").write_text(changes_csv(changes))
    for name in ("platforms.json", "changes.json", "minnesota-2026.json", "compare.json"):
        shutil.copy(DATA / name, dd / name)
    # states.json goes out with the first reads merged in, so the download matches the hub.
    (dd / "states.json").write_text(json.dumps(states, indent=1, ensure_ascii=False) + "\n")
    (dd / "states").mkdir()
    for r in records.values():
        shutil.copy(STATE_DIR / (r["slug"] + ".json"), dd / "states" / (r["slug"] + ".json"))
    (dd / "state-lists.csv").write_text(state_lists_csv(records))
    (dd / "state-coverage.csv").write_text(state_coverage_csv(records))
    (dd / "state-first-reads.json").write_text(json.dumps(
        {"about": "First reads of state-run gambling self-exclusion lists. Compiled in a single pass from the sources "
                  "each record lists; not yet checked line by line by the editor; not scored.",
         "license": "CC BY 4.0", "records": sorted(records.values(), key=lambda r: r["state"])},
        indent=1, ensure_ascii=False) + "\n")

    datasets = {
        "/states/illinois/": dataset_ld(
            "Illinois Gambling Protection Gap Index, 2026",
            f'Ten kinds of gambling reachable from Illinois, each scored on five self-exclusion criteria. '
            f'Index {il["index"]} of 100. Verified {long_date(il["last_verified"])}.',
            "/states/illinois/", [("text/csv", "/data/illinois-2026.csv")], il["last_verified"],
            [c[2] + ": " + c[3] for c in CRITERIA]),
        "/platforms/": dataset_ld(
            "Platform safeguards audit: prediction markets, brokerages and betting-brand apps",
            f'Self-exclusion, reversal, limits and cross-platform reach as published by {n_platforms} platforms '
            f'and one shared registry.',
            "/platforms/", [("text/csv", "/data/platforms.csv"), ("application/json", "/data/platforms.json")],
            max(p["last_verified"] for p in pf["platforms"])),
        "/changes/": dataset_ld(
            "Gambling safeguards change log",
            "Dated, sourced changes to gambling consumer protections in law, regulation, court orders and platform policy.",
            "/changes/", [("text/csv", "/data/changes.csv"), ("application/json", "/data/changes.json")],
            max(e["verified"] for e in changes["entries"])),
    }
    crumbs = {"/states/illinois/": [("/", SITE_CFG["name"]), ("/states/", "State scorecards"), ("/states/illinois/", "Illinois")],
              "/states/minnesota/": [("/", SITE_CFG["name"]), ("/states/", "State scorecards"), ("/states/minnesota/", "Minnesota")]}
    for r in records.values():
        crumbs[f'/states/{r["slug"]}/'] = [("/", SITE_CFG["name"]), ("/states/", "State scorecards"),
                                           (f'/states/{r["slug"]}/', r["state"])]

    sitemap = []
    for path, (meta, body, stem) in pages.items():
        content = fill(body, components, stem)
        lds = [WEBSITE_LD] if path == "/" else []
        if path in datasets:
            lds.append(datasets[path])
        if path in crumbs:
            lds.append(breadcrumb_ld(crumbs[path]))
        if meta.get("schema"):
            lds.append(meta["schema"])
        ld_json = "\n".join(ld_script(x) for x in lds)
        if meta.get("noindex"):
            ld_json += '\n<meta name="robots" content="noindex">'
        if path == "/changes/":
            ld_json += (f'\n<link rel="alternate" type="application/atom+xml" title="{E(SITE_CFG["name"])}: change log" '
                        f'href="/changes/feed.xml">')
        canonical = SITE + path
        page_html = fill(template, {
            "title": E(meta["title"]), "og_title": E(meta.get("og_title", meta["title"])),
            "description": E(fill(meta["description"], components, stem)), "canonical": canonical,
            "og_type": meta.get("og_type", "article"), "og_image": SITE + "/static/img/social-card.png",
            "ld_json": ld_json, "body_class": meta.get("body_class", "page"), "nav": nav_html(path),
            "content": content, "updated": long_date(TODAY), "site_name": E(SITE_CFG["name"]),
            "repo_url": components["repo_url"], "contact": components["contact"],
        }, stem + " (template)")
        if path == "/404.html":
            dest, depth = out_dir / "404.html", 0
        elif path == "/":
            dest, depth = out_dir / "index.html", 0
        else:
            dest, depth = out_dir / path.strip("/") / "index.html", path.strip("/").count("/") + 1
        # keep telephone numbers on one line
        page_html = re.sub(r'(?<![\w"=/:-])(1-800-[A-Z0-9]+(?:-[A-Z0-9]+)*)', r'<span class="nowrap">\1</span>', page_html)
        if preview:
            page_html = relativize(page_html, depth)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page_html)
        if not meta.get("noindex"):
            sitemap.append((canonical, meta.get("lastmod") or TODAY.isoformat()))
        print(f"{path:38s} -> {dest.relative_to(out_dir.parent)}  ({len(page_html):,} bytes)")

    (out_dir / "changes").mkdir(exist_ok=True)
    (out_dir / "changes" / "feed.xml").write_text(changes_feed(changes))
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in sorted(sitemap))
        + "</urlset>\n")
    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n")
    print("sitemap:", len(sitemap), "urls;", "preview" if preview else "docs", "written to", out_dir)


if __name__ == "__main__":
    main()
