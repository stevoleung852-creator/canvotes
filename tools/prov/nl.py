#!/usr/bin/env python3
"""Newfoundland and Labrador - provincial general election, 14 Oct 2025.

Run from the project root:
    python3 -I tools/prov/nl.py

Source: the two official releases of Elections Newfoundland and Labrador
(Office of the Chief Electoral Officer), published as HTML on gov.nl.ca:
  1. "Official Results of the 2025 Provincial General Election" (20 Oct 2025,
     after the Official Addition of the Votes) - one table, all 40 districts.
  2. "Results of Topsail-Paradise Judicial Recount" (21 Nov 2025) - replaces
     the three Topsail - Paradise figures.
The winner in release 1 is the row printed in bold.

Output: data-build/prov/nl-2025.json
"""
import html
import json
import os
import re
import sys
import time
import urllib.request
from collections import Counter

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "nl")
OUT = os.path.join(ROOT, "data-build", "prov", "nl-2025.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "nl",
                   "newfoundland-and-labrador-electoral-districts.geojson")

RESULTS_URL = "https://www.gov.nl.ca/releases/2025/elections/1020n02/"
RECOUNT_URL = "https://www.gov.nl.ca/releases/2025/elections/1121n06/"
RESULTS_FILE = os.path.join(RAW_DIR, "2025-official-results-1020n02.html")
RECOUNT_FILE = os.path.join(RAW_DIR, "2025-topsail-paradise-recount-1121n06.html")
HUMAN_URL = "https://www.elections.gov.nl.ca/2025-general-election-official-results/"

EXPECTED_SEATS = 40

# Affiliation as printed -> partyName. Candidates with no party are printed either
# as "Non-Affiliated" or with an empty cell; both are independents.
PARTIES = {
    "Progressive Conservative Party": "Progressive Conservative Party",
    "Liberal Party": "Liberal Party",
    "New Democratic Party": "New Democratic Party",
    "Non-Affiliated": "Independent",
    "": "Independent",
}

# Results name -> boundary name. None needed. The release separates the parts of
# a district name with a spaced en dash and uses curly apostrophes; norm_district()
# turns those into " - " and "'" (how Elections NL lists districts elsewhere), and
# the boundary file (written by fetch_boundaries_atlantic.py) was renamed to match.
RENAME = {}

SURNAME_CASE = {}
NOT_MAC = {"MACK", "MACE", "MACEY", "MACHADO", "MACHIN", "MACIAS", "MACKEY", "MACKIE", "MACKLIN"}


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    if b"<table" not in data:
        sys.exit("no results table in " + url)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    time.sleep(2)


def text(cell):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", cell)).replace("\xa0", " ")).strip()


def norm_district(name):
    name = name.replace("’", "'").replace("‘", "'")
    name = re.sub(r"\s*[–—]\s*", " - ", name)
    return re.sub(r"\s+", " ", name).strip()


def case_part(p):
    if p in SURNAME_CASE:
        return SURNAME_CASE[p]
    if p.startswith("MC") and len(p) > 2:
        return "Mc" + p[2:].capitalize()
    if p.startswith("MAC") and len(p) >= 6 and p not in NOT_MAC:
        return "Mac" + p[3:].capitalize()
    if p.startswith("O'") and len(p) > 2:
        return "O'" + p[2:].capitalize()
    return p.capitalize()


def person(cell):
    """'BURT, Owen J.' -> 'Owen J. Burt'"""
    raw = text(cell).replace("’", "'")
    if "," not in raw:
        sys.exit("candidate not in 'SURNAME, Given' form: %r" % raw)
    sur, given = [x.strip() for x in raw.split(",", 1)]
    sur = SURNAME_CASE.get(sur) or " ".join(
        "-".join(case_part(p) for p in w.split("-")) for w in sur.split())
    return (given + " " + sur).strip()


def entry_tables(page):
    k = page.find('<div class="entry-content">')
    if k < 0:
        sys.exit("release body not found")
    return re.findall(r"<table.*?</table>", page[k:], re.S)


def parse_results(page):
    tables = entry_tables(page)
    if len(tables) != 1:
        sys.exit("expected one results table, found %d" % len(tables))
    seats, cur = [], None
    for row in re.findall(r"<tr.*?</tr>", tables[0], re.S)[1:]:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(cells) == 5:
            cur = {"num": int(text(cells[0])), "name": norm_district(text(cells[1])), "candidates": []}
            seats.append(cur)
            cells = cells[2:]
        if len(cells) != 3 or cur is None:
            sys.exit("unexpected table row: %r" % text(row))
        party = text(cells[1])
        if party not in PARTIES:
            sys.exit("unknown affiliation %r" % party)
        cur["candidates"].append({
            "name": person(cells[0]), "partyName": PARTIES[party],
            "votes": int(text(cells[2]).replace(",", "")),
            "elected": "<strong" in cells[2],
        })
    return seats


def parse_recount(page):
    """Return (district name, {candidate name: votes}) from the recount release,
    whose single data row stacks the three candidates in one cell."""
    tables = entry_tables(page)
    rows = re.findall(r"<tr.*?</tr>", tables[0], re.S)
    if len(tables) != 1 or len(rows) != 2:
        sys.exit("recount release has an unexpected layout")
    cells = re.findall(r"<td[^>]*>(.*?)</td>", rows[1], re.S)
    split = lambda c: [x for x in re.split(r"</p>|<p>|<br\s*/?>", c) if text(x)]
    names = [person(x) for x in split(cells[2])]
    votes = [int(text(x).replace(",", "")) for x in split(cells[4])]
    if len(names) != len(votes) or not names:
        sys.exit("recount release: candidates and results do not line up")
    return norm_district(text(cells[1]).replace("-", " - ")), dict(zip(names, votes))


def apply_recount(seats, district, votes):
    key = lambda s: re.sub(r"[^a-z]", "", s.lower())
    seat = [s for s in seats if key(s["name"]) == key(district)]
    if len(seat) != 1:
        sys.exit("recount district %r not found" % district)
    cands = seat[0]["candidates"]
    # Match on first given name + surname: the two releases differ in middle
    # initials ("Paul Dinn" / "Paul C. Dinn"). The first release's spelling is kept.
    short = lambda n: (n.split()[0].lower(), n.split()[-1].lower())
    votes = {short(n): v for n, v in votes.items()}
    if sorted(short(c["name"]) for c in cands) != sorted(votes):
        sys.exit("recount candidates differ from official results: %r" % sorted(votes))
    for c in cands:
        new = votes[short(c["name"])]
        if c["votes"] != new:
            print("recount: %s, %s %d -> %d" % (seat[0]["name"], c["name"], c["votes"], new))
        c["votes"] = new
    top = max(c["votes"] for c in cands)
    if [c["votes"] for c in cands].count(top) != 1:
        sys.exit("recount ended in a tie - needs manual handling")
    for c in cands:
        c["elected"] = c["votes"] == top


def check(seats):
    ok = True
    if len(seats) != EXPECTED_SEATS:
        print("ERROR: %d seats, expected %d" % (len(seats), EXPECTED_SEATS))
        ok = False
    for s in seats:
        el = [c for c in s["candidates"] if c["elected"]]
        if len(el) != 1:
            print("ERROR: %s has %d elected" % (s["name"], len(el)))
            ok = False
        elif el[0]["votes"] != max(c["votes"] for c in s["candidates"]):
            print("ERROR: %s elected candidate does not have the most votes" % s["name"])
            ok = False
    if os.path.exists(GEO):
        with open(GEO, encoding="utf-8") as f:
            geo = {ft["properties"]["name"] for ft in json.load(f)["features"]}
        res = {s["name"] for s in seats}
        if geo != res:
            print("ERROR: names without boundary:", sorted(res - geo))
            print("ERROR: boundaries without result:", sorted(geo - res))
            ok = False
        else:
            print("all %d seat names match boundary names" % len(res))
    else:
        print("warning: boundary file missing, name check skipped:", GEO)
    return ok


def main():
    download(RESULTS_URL, RESULTS_FILE)
    download(RECOUNT_URL, RECOUNT_FILE)
    with open(RESULTS_FILE, encoding="utf-8") as f:
        seats = parse_results(f.read())
    with open(RECOUNT_FILE, encoding="utf-8") as f:
        apply_recount(seats, *parse_recount(f.read()))
    out_seats = []
    for s in seats:
        cands = sorted(s["candidates"], key=lambda c: -c["votes"])
        out_seats.append({"name": RENAME.get(s["name"], s["name"]), "candidates": cands})
    doc = {
        "jurisdiction": "nl", "year": 2025, "date": "14 Oct 2025",
        "title": "2025 Newfoundland and Labrador Election",
        "source": "Elections Newfoundland and Labrador",
        "sourceURL": HUMAN_URL,
        "final": True,
        "seats": out_seats,
    }
    ok = check(out_seats)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    won, votes = Counter(), Counter()
    for s in out_seats:
        for c in s["candidates"]:
            votes[c["partyName"]] += c["votes"]
            won[c["partyName"]] += c["elected"]
    print("wrote", OUT, "-", len(out_seats), "seats,",
          sum(len(s["candidates"]) for s in out_seats), "candidates")
    for p in sorted(votes, key=lambda p: (-won[p], -votes[p])):
        print("  %-32s seats %2d  votes %7d" % (p, won[p], votes[p]))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
