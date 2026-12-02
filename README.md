# gamblingsafeguards.org

The Gambling Safeguards Observatory: an independent record of how well gambling companies and regulators protect the people most at risk, kept by Chris Beerman, LCSW, CADC, PCGC. A static site served by GitHub Pages from the `docs/` folder of this repository.

## How it is put together

```
data/             the records. illinois-2026.csv (the Illinois scorecard), platforms.json (the platform audit),
                  changes.json (the change log), minnesota-2026.json, compare.json, states.json (audit status and
                  tile-map positions), tracks.json (the home page's lines of work), site.json (names, nav, contact),
                  source-labels.json (readable names for the URLs in the Illinois CSV), watch.json (written by the
                  source watch; fingerprints only)
src/pages/        one file per page: a JSON block between <!--meta and meta-->, then the page body (HTML), which
                  places generated components with {{component_name}}
src/templates/    base.html, the shared header, footer and <head>
src/static/       style.css, fonts, images, favicon
tools/            watch.py (weekly check of every cited source), social_cards.py (the 1200x630 sharing image)
build.py          renders data/ and src/ into docs/ (no dependencies beyond Python 3)
docs/             the built site, committed; GitHub Pages serves it
.github/          workflows/watch.yml: the weekly source watch
```

Pages: `/` (home), `/states/` (scorecard hub), `/states/illinois/`, `/states/minnesota/`, `/platforms/`,
`/sportsbooks-vs-prediction-markets/`, `/changes/` (plus `/changes/feed.xml`), `/methodology/`, `/report/2027/`,
`/data/` (downloads and data dictionary), `/about/`, and `404.html`, `sitemap.xml`, `robots.txt`, `CNAME`.

Every figure on a page is computed from `data/` at build time: the index, the two-of-eight count, the platform
counts, the door angles. Where a sentence states a count in words ("Half do not say..."), `build.py` stops with an
error if the data no longer supports it.

## Building

```
python3 build.py                      # writes docs/
python3 -m http.server -d docs 8000   # look at it locally
python3 build.py --preview preview    # same site with relative links, to open from a folder
```

## Keeping the record

**Change a score or a term (Illinois).** Edit the row in `data/illinois-2026.csv`, set `last_verified`, and add any
new source URL (with a label in `data/source-labels.json`). The five criterion columns must add up to
`gap_score_0_5` or the build stops. If the change reflects a real change in the world, add an entry to
`data/changes.json` too.

**Add a change-log entry.** Append to `entries` in `data/changes.json`: `id`, `date` (`YYYY-MM-DD`, or `YYYY-MM`
when only the month is known), `scope` (a state, a platform or `National`), `kind` (one of the keys under `kinds`),
`title`, `summary`, `effect`, `status`, `verified`, and `sources` (each with `label`, `url`, and `type` of
`primary` or `reporting`). Entries with `scope` `Illinois` also appear on the Illinois page.

**Add or update a platform.** Edit `data/platforms.json`. Leave a field `null` when the audit has not recorded it
(the page says "Not recorded"); write "Not published." when the platform's pages were checked and are silent. The
`flags` drive the at-a-glance table.

**Add a state.** Set its `status` in `data/states.json` (`documented` or `scored`) with a `slug`, `headline` and
`last_verified` (and `index` when scored), add its data file, and add `src/pages/states-<slug>.html`. Illinois is the
model for a scored state, Minnesota for a documented one. A scored state's CSV uses the same columns as
`illinois-2026.csv`; `build.py` currently loads Illinois by name and will need a small generalisation when the
second scored state arrives.

**Rubric.** The criteria live at the top of `build.py` (`CRITERIA`) and are described on `/methodology/`. Changing
them means a new `rubric_version` in `data/site.json` and a note on the methodology page.

Then `python3 build.py`, commit and push `main`. Pages redeploys in about a minute.

## Source watch

`tools/watch.py` fetches every URL cited in `data/`, stores the HTTP status and a fingerprint of the page's visible
text in `data/watch.json` (never the text itself), and writes `watch-report.md` when a page's text changed, a page
returned 404 or 410, or a page failed twice running. The workflow runs it every Monday, commits the fingerprints and
opens (or comments on) an issue labelled `source-watch`. A flag is a prompt to re-read the source, not a finding.
Sites that refuse automated requests are recorded as `blocked` and need a manual look at recheck time.

```
python3 tools/watch.py --list         # every cited source and the records that cite it
python3 tools/watch.py --only kalshi  # check a subset
```

## Sharing image

`python3 tools/social_cards.py` redraws `src/static/img/social-card.png` from the Illinois scores (needs Playwright
with Chromium). Re-run it when the Illinois scores change, then build.

## Hosting

GitHub Pages, source `main` branch `/docs`, custom domain `gamblingsafeguards.org` (the `CNAME` file is written by
`build.py`).

1. Repository Settings, Pages: source "Deploy from a branch", branch `main`, folder `/docs`; custom domain
   `gamblingsafeguards.org`; tick "Enforce HTTPS" once the certificate has been issued.
2. DNS at Squarespace for `gamblingsafeguards.org`: A records for `@` to 185.199.108.153, 185.199.109.153,
   185.199.110.153 and 185.199.111.153; CNAME for `www` to `chris-beerman.github.io`.
3. `gamblingsafeguards.com`: forward (301) to `https://gamblingsafeguards.org` in Squarespace's domain settings.
4. Repository Settings, Actions, General: workflow permissions "Read and write", so the source watch can commit
   `data/watch.json` and open issues.

## Things still to do

- Editor's review of everything drafted for launch: the methodology's draft indicators, the About page's "why"
  paragraph, the change-log wording, and the three records rechecked on December 2, 2026 (Kalshi, Robinhood,
  SelfExclude.io).
- Recheck the Illinois records (last verified November 1, 2026) and the Minnesota records (October 8, 2026) against
  their sources before launch. Open questions: the number of in-person enrollment sites (the Illinois CSV says
  about 41; Capitol News Illinois reported 32 on September 4, 2026), and the Minnesota source addresses, which were
  carried over without their original link targets.
- Platform records still missing a help-centre address: Coinbase, Novig, Crypto.com, DraftKings Predictions and
  FanDuel Predicts cite a general page or launch coverage, not the policy itself.
- Search Console: add the property, submit `sitemap.xml`.
- Decide whether the practice site's Illinois Gambling Protection Gap page should carry a cross-domain canonical to
  `/states/illinois/` or stay as the reader-facing version (the two are written differently on purpose).
- Generalise `build.py` for a second scored state.

## Licences

Code (build script, tools, templates, stylesheet): MIT. Records, text and tables: CC BY 4.0. Besley and Atkinson
Hyperlegible Next are used under the SIL Open Font License (`src/static/fonts/LICENSE-*.txt`). See `LICENSE`.
