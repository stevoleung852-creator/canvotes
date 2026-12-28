#!/usr/bin/env python3
"""Yukon 2025 general election -> data-build/prov/yt-2025.json

Run from the project root:  python3 -I tools/prov/yt.py

*** SOURCE CAVEAT ***
The official per-district results are published by Elections Yukon at
  https://electionsyukon.ca/en/2025-general-election-official-results
but electionsyukon.ca sits behind a Cloudflare browser challenge that answers
every non-browser request (including robots.txt) with HTTP 403, so it cannot
be downloaded by a script.  As a last resort this script reads the
"Results by district" tables of the English Wikipedia article
"2025 Yukon general election" through the MediaWiki API (wikitext).  That
article cites the Elections Yukon official results page.  The output keeps
"source": "Elections Yukon" / the official page as the human-readable origin
and records the actual retrieval route in "retrievedFrom".

If an official file is ever obtained by hand, drop it in data-raw/prov/yt/
and replace parse_wikitext() - the rest of the script does not care.

Standard library only.  Downloads are treated as untrusted data.
"""
import json
import os
import re
import time
import urllib.request

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "yt")
OUT = os.path.join(ROOT, "data-build", "prov", "yt-2025.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "yt", "yt-districts.geojson")

OFFICIAL_URL = "https://electionsyukon.ca/en/2025-general-election-official-results"
WIKI_PAGE = "2025_Yukon_general_election"
WIKI_URL = "https://en.wikipedia.org/wiki/" + WIKI_PAGE
API_URL = ("https://en.wikipedia.org/w/api.php?action=parse&page=" + WIKI_PAGE +
           "&prop=wikitext%7Crevid&format=json&formatversion=2")
RAW_FILE = os.path.join(RAW_DIR, "wikipedia_2025_Yukon_general_election.json")
N_SEATS = 21

# Column keys of {{Canadian politics/candlist header}} -> partyName
PARTY = {
    "Yukon": "Yukon Party",
    "NDP": "Yukon New Democratic Party",
    "Liberal": "Yukon Liberal Party",
    "Independent": "Independent",
}
# Wikipedia spelling -> Elections Yukon / Electoral District Boundaries Act
# spelling (also the spelling in properties.name of the boundary file written
# by tools/prov/fetch_geo_territories.py).  Only an en dash needs fixing.
RENAME = {
    "Watson Lake-Ross River–Faro": "Watson Lake-Ross River-Faro",
}


def fetch(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    with open(path, "wb") as f:
        f.write(data)
    time.sleep(1.0)


def strip_markup(s):
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = s.replace("'''", "").replace("''", "")
    s = re.sub(r"<small>.*?</small>", "", s, flags=re.S)
    return s


def cell_value(cell):
    """Drop a leading 'attr="..." |' part from a table cell."""
    probe = re.sub(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>|\{\{.*?\}\}|\[\[.*?\]\]", "", cell, flags=re.S)
    if "|" in probe:
        # attributes come first and never contain links/templates/refs
        m = re.match(r"\s*(?:[a-z-]+\s*=\s*(?:\"[^\"]*\"|\S+)\s*)+\|", cell)
        if m:
            return cell[m.end():], cell[:m.end()]
    return cell, ""


def parse_wikitext(wt):
    a = wt.index("=== Results by district")
    b = wt.index("=== Victory margins")
    section = wt[a:b]
    seats = []
    for table in section.split("{{Canadian politics/candlist header")[1:]:
        head, body = table.split("}}", 1)
        cols = [c for c in head.split("|")[1:] if "=" not in c]
        cols = [c.strip() for c in cols]
        for c in cols:
            if c not in PARTY:
                raise SystemExit("unknown party column %r" % c)
        body = body.split("\n|}")[0]
        for row in re.split(r"\n\|-[^\n]*", body):
            cells = [c for c in re.split(r"\n\|", "\n" + row.strip()) if c is not None][1:]
            if not cells or "whitesmoke" not in cells[0]:
                continue           # continuation rows (extra incumbents) etc.
            district = strip_markup(cell_value(cells[0])[0]).strip()
            need = 1 + 2 * len(cols)
            if len(cells) < need:
                raise SystemExit("%s: row has %d cells, expected at least %d"
                                 % (district, len(cells), need))
            cands = []
            for i, col in enumerate(cols):
                colour_cell = cells[1 + 2 * i]
                value, _ = cell_value(cells[2 + 2 * i])
                parts = [p.strip() for p in re.split(r"<br\s*/?>", strip_markup(value))]
                parts = [p for p in parts if p]
                if not parts:
                    continue
                if len(parts) != 3 or not re.fullmatch(r"[\d,]+", parts[1]) \
                        or not re.fullmatch(r"[\d.]+%", parts[2]):
                    raise SystemExit("%s / %s: cell not understood: %r" % (district, col, parts))
                name = parts[0].strip("†‡ ").strip()
                cands.append({"name": name, "partyName": PARTY[col],
                              "votes": int(parts[1].replace(",", "")),
                              "_pct": float(parts[2].rstrip("%")),
                              "_flag": "background" in colour_cell})
            seats.append({"name": district, "candidates": cands})
    return seats


def validate(seats):
    warnings = []
    if len(seats) != N_SEATS or len({s["name"] for s in seats}) != N_SEATS:
        raise SystemExit("expected %d districts, parsed %d" % (N_SEATS, len(seats)))
    for s in seats:
        cands = s["candidates"]
        total = sum(c["votes"] for c in cands)
        cands.sort(key=lambda c: -c["votes"])
        if len(cands) < 2 or cands[0]["votes"] == cands[1]["votes"]:
            raise SystemExit("%s: no unique leader" % s["name"])
        flagged = [c["name"] for c in cands if c["_flag"]]
        if flagged != [cands[0]["name"]]:
            raise SystemExit("%s: article marks %r as winner, votes say %r"
                             % (s["name"], flagged, cands[0]["name"]))
        for c in cands:
            # The printed percentages should agree with the printed votes.  A
            # few cells of the article still carry election-night percentages
            # next to the official vote counts (the vote counts are the ones
            # that add up to the article's official party totals and match
            # the per-district articles), so small drifts only warn.
            drift = abs(100.0 * c["votes"] / total - c["_pct"])
            if drift > 0.5:
                raise SystemExit("%s: %s %d votes is not %.2f%% of %d"
                                 % (s["name"], c["name"], c["votes"], c["_pct"], total))
            if drift > 0.006:
                warnings.append("%s: %s has %d of %d votes = %.2f%%, article prints %.2f%%"
                                % (s["name"], c["name"], c["votes"], total,
                                   100.0 * c["votes"] / total, c["_pct"]))
            c["elected"] = c is cands[0]
            del c["_pct"], c["_flag"]
    return warnings


def summary_totals(wt):
    """Party vote/seat totals from the article's own summary box (cross-check)."""
    m = re.search(r"\{\{Election results\|.*?\n\}\}", wt, re.S)
    box = m.group(0) if m else ""
    out = {}
    for n in re.findall(r"\|party(\d+)=", box):
        party = re.search(r"\|party%s=\{\{Canadian party colour\|YT\|([^|}]+)" % n, box)
        votes = re.search(r"\|votes%s=([\d,]+)" % n, box)
        seats_won = re.search(r"\|st3t%s='*(\d+)" % n, box)
        if party and votes and party.group(1) in PARTY:
            out[PARTY[party.group(1)]] = (int(votes.group(1).replace(",", "")),
                                          int(seats_won.group(1)) if seats_won else 0)
    return out


def main():
    fetch(API_URL, RAW_FILE)
    with open(RAW_FILE, encoding="utf-8") as f:
        raw = json.load(f)["parse"]
    wt = raw["wikitext"]
    seats = parse_wikitext(wt)
    warnings = validate(seats)
    for s in seats:
        s["name"] = RENAME.get(s["name"], s["name"])
    seats.sort(key=lambda s: s["name"])

    tally = {}
    for s in seats:
        for c in s["candidates"]:
            v, n = tally.get(c["partyName"], (0, 0))
            tally[c["partyName"]] = (v + c["votes"], n + (1 if c["elected"] else 0))
    box = summary_totals(wt)
    if not box:
        raise SystemExit("summary box not found - cannot cross-check totals")
    for party, pair in sorted(tally.items()):
        if box.get(party) != pair:
            raise SystemExit("%s: districts sum to %r, article summary says %r"
                             % (party, pair, box.get(party)))

    out = {
        "jurisdiction": "yt", "year": 2025, "date": "3 Nov 2025",
        "title": "2025 Yukon Election",
        "source": "Elections Yukon, via Wikipedia", "sourceURL": OFFICIAL_URL, "final": True,
        "retrievedFrom": "%s (revision %s) - electionsyukon.ca blocks automated downloads"
                         % (WIKI_URL, raw.get("revid")),
        "seats": seats,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")

    print("yt: %d seats, %d candidates (via Wikipedia revision %s)"
          % (len(seats), sum(len(s["candidates"]) for s in seats), raw.get("revid")))
    for party, (v, n) in sorted(tally.items(), key=lambda kv: -kv[1][0]):
        print("  %-28s %2d seats %6d votes (matches article summary)" % (party, n, v))
    for w in warnings:
        print("  warning (percent only, votes kept):", w)
    check_boundaries([s["name"] for s in seats])
    print("wrote", os.path.relpath(OUT, ROOT))


def check_boundaries(names):
    if not os.path.exists(GEO):
        print("boundary check skipped (run tools/prov/fetch_geo_territories.py first)")
        return
    with open(GEO, encoding="utf-8") as f:
        geo = {ft["properties"]["name"] for ft in json.load(f)["features"]}
    a, b = sorted(set(names) - geo), sorted(geo - set(names))
    if a or b:
        raise SystemExit("boundary name mismatch: results only %r, boundaries only %r" % (a, b))
    print("boundary check ok: %d names match %s" % (len(geo), os.path.relpath(GEO, ROOT)))


if __name__ == "__main__":
    main()
