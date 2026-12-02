#!/usr/bin/env python3
"""Render the 1200x630 sharing image into src/static/img/social-card.png.

    python3 tools/social_cards.py

Needs Playwright with Chromium (pip install playwright; playwright install chromium).
The doors are drawn from data/illinois-2026.csv, so re-run this after the
Illinois scores change and commit the PNG.
"""
import asyncio
import csv
import math
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "src" / "static" / "fonts"
OUT = ROOT / "src" / "static" / "img" / "social-card.png"
NOT_LEGAL = {"Offshore sportsbooks and casinos", "Crypto casinos"}


def door(score: float, other_list: bool) -> str:
    """One doorway, 96 x 160, with the leaf swung open by the gap score."""
    w, h = 96, 160
    angle = math.radians(score * 15.5)
    x = w * math.cos(angle) / (1 + math.sin(angle) * w / 430)   # where the free edge lands
    inset = h * (1 - 1 / (1 + math.sin(angle) * w / 430)) / 2      # how much shorter it looks
    fill, knob = ("#E6E4F6", "#3B36A3") if other_list else ("#3B36A3", "#F2A900")
    stroke = ' stroke="#3B36A3" stroke-width="5" stroke-linejoin="miter"' if other_list else ""
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg">'
            f'<rect width="{w}" height="{h}" fill="#F2A900"/>'
            f'<path d="M0 0 L{x:.1f} {inset:.1f} L{x:.1f} {h - inset:.1f} L0 {h} Z" fill="{fill}"{stroke}/>'
            f'<circle cx="{x * .86:.1f}" cy="{h * .53:.1f}" r="{max(1.6, 4.2 * math.cos(angle)):.1f}" fill="{knob}"/>'
            f'<rect x="1.5" y="1.5" width="{w - 3}" height="{h - 3}" fill="none" stroke="#1B1A33" stroke-width="3"/>'
            f'<rect x="0" y="{h - 5}" width="{w}" height="5" fill="#1B1A33"/></svg>')


def card_html() -> str:
    rows = [r for r in csv.DictReader((ROOT / "data" / "illinois-2026.csv").open(newline=""))
            if r["product"] not in NOT_LEGAL]
    rows.sort(key=lambda r: float(r["gap_score_0_5"]))
    covered = sum(1 for r in rows if r["illinois_sep_applies"] == "Yes")
    words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
    doors = "".join(
        f'<div class="d">{door(float(r["gap_score_0_5"]), float(r["gap_score_0_5"]) == 0 and r["illinois_sep_applies"] != "Yes")}</div>'
        for r in rows)
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face {{ font-family: Besley; src: url({(FONTS / 'besley-latin-wght-normal.woff2').as_uri()}) format('woff2-variations'); font-weight: 400 900; }}
@font-face {{ font-family: Atkinson; src: url({(FONTS / 'atkinson-hyperlegible-next-latin-wght-normal.woff2').as_uri()}) format('woff2-variations'); font-weight: 200 800; }}
html, body {{ margin: 0; }}
body {{ width: 1200px; height: 630px; background: #fff; color: #1B1A33; font-family: Atkinson, sans-serif; position: relative; overflow: hidden; }}
.top {{ position: absolute; inset: 0 0 auto 0; height: 14px; background: #1B1A33; }}
.name {{ position: absolute; left: 72px; top: 54px; font-family: Besley, serif; font-weight: 680; font-size: 31px; letter-spacing: -0.012em; }}
.name span {{ color: #3B36A3; }}
h1 {{ position: absolute; left: 72px; top: 118px; margin: 0; font-family: Besley, serif; font-weight: 660; font-size: 62px; line-height: 1.06; letter-spacing: -0.02em; max-width: 1000px; }}
.doors {{ position: absolute; left: 72px; right: 72px; bottom: 96px; display: flex; justify-content: space-between; }}
.d svg {{ display: block; }}
.foot {{ position: absolute; left: 72px; right: 72px; bottom: 40px; display: flex; justify-content: space-between; font-size: 24px; color: #4A4963; }}
.foot b {{ color: #3B36A3; font-weight: 680; }}
</style></head><body>
<div class="top"></div>
<div class="name">Gambling Safeguards <span>Observatory</span></div>
<h1>The Illinois self&#8209;exclusion list shuts {words[covered]} doors out of {words[len(rows)]}.</h1>
<div class="doors">{doors}</div>
<div class="foot"><span>What protects gamblers, and where it stops</span><b>gamblingsafeguards.org</b></div>
</body></html>"""


async def main() -> None:
    tmp = OUT.with_name("_card.html")
    tmp.write_text(card_html())
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1200, "height": 630})
        await page.goto(tmp.as_uri())
        await page.wait_for_timeout(400)
        await page.screenshot(path=str(OUT))
        await browser.close()
    tmp.unlink()
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    asyncio.run(main())
