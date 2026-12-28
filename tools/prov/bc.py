#!/usr/bin/env python3
"""British Columbia: 2026 provincial general election (24 Oct 2026).

Run from the project root:
    python3 -I tools/prov/bc.py

Source: Elections BC results site (HTML; Elections BC publishes no CSV for
this election yet - the Statement of Votes comes months later).
  https://results.elections.bc.ca/Results_11684_GE-2026-10-24_Candidate.html
Raw download: data-raw/prov/bc/Results_11684_GE-2026-10-24_Candidate.html
Output:       data-build/prov/bc-2026.json
"""
import html
import json
import os
import re
import sys
import time
import urllib.request

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "bc")
OUT = os.path.join(ROOT, "data-build", "prov", "bc-2026.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "bc",
                   "british-columbia-electoral-districts-2023-redistribution.geojson")

FILE = "Results_11684_GE-2026-10-24_Candidate.html"
URL = "https://results.elections.bc.ca/" + FILE
HUMAN_URL = "https://results.elections.bc.ca/"
EXPECTED_SEATS = 93

# Results-site name -> boundary-file name.  Empty: the results site and the
# 2023-redistribution boundary set use identical names.
RENAME = {}


def download(url, path):
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    time.sleep(1.0)


def text(cell):
    s = re.sub(r"<[^>]+>", "", cell)
    s = html.unescape(html.unescape(s))  # the page double-escapes accents
    return re.sub(r"\s+", " ", s).strip()


def parse(page):
    m = re.search(r'<table id="tblReport">(.*?)</table>', page, re.S)
    if not m:
        sys.exit("tblReport table not found - page layout changed")
    seats, order, status = {}, [], {}
    for row in re.finditer(r"<tr([^>]*)>(.*?)</tr>", m.group(1), re.S):
        ed = re.search(r'data-ed="([^"]*)"', row.group(1))
        if not ed:
            continue
        name = html.unescape(html.unescape(ed.group(1))).strip()
        cells = re.findall(r"<td([^>]*)>(.*?)</td>", row.group(2), re.S)
        if name not in seats:
            seats[name] = []
            order.append(name)
        if len(cells) == 1:
            status[name] = text(cells[0][1])
            continue
        if len(cells) != 5 or "data-canname" not in cells[1][0]:
            continue  # totals / rejected-ballot rows
        seats[name].append({
            "name": text(cells[1][1]),
            "partyName": text(cells[2][1]) or "Independent",
            "votes": int(text(cells[3][1]).replace(",", "") or 0),
            "elected": False,
        })
    return [(n, seats[n], status.get(n, "")) for n in order]


def main():
    raw = os.path.join(RAW_DIR, FILE)
    download(URL, raw)
    with open(raw, encoding="utf-8", errors="replace") as f:
        page = f.read()

    head = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
    final = bool(re.search(r"FINAL COUNT\s+Complete", head)) and "Final count is complete" in head

    out_seats = []
    for name, cands, status in parse(page):
        if not cands:
            sys.exit("no candidates for " + name)
        if "Complete" not in status:
            final = False
            print("WARNING: %s status is %r" % (name, status))
        cands.sort(key=lambda c: -c["votes"])
        if len(cands) > 1 and cands[0]["votes"] == cands[1]["votes"]:
            sys.exit("tie in " + name)
        cands[0]["elected"] = True
        out_seats.append({"name": RENAME.get(name, name), "candidates": cands})
    out_seats.sort(key=lambda s: s["name"])

    if len(out_seats) != EXPECTED_SEATS:
        sys.exit("expected %d seats, got %d" % (EXPECTED_SEATS, len(out_seats)))

    if os.path.exists(GEO):
        with open(GEO, encoding="utf-8") as f:
            geo = {ft["properties"]["name"] for ft in json.load(f)["features"]}
        res = {s["name"] for s in out_seats}
        if geo != res:
            print("NAME MISMATCH results-only:", sorted(res - geo))
            print("NAME MISMATCH boundary-only:", sorted(geo - res))
            sys.exit(1)
        print("boundary names: all %d match" % len(geo))
    else:
        print("WARNING: boundary file missing, name check skipped:", GEO)

    doc = {
        "jurisdiction": "bc",
        "year": 2026,
        "date": "24 Oct 2026",
        "title": "2026 British Columbia Election",
        "source": "Elections BC",
        "sourceURL": HUMAN_URL,
        "final": final,
        "seats": out_seats,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print("wrote", OUT, "seats:", len(out_seats), "final:", final)


if __name__ == "__main__":
    main()
