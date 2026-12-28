#!/usr/bin/env python3
"""Saskatchewan: 30th provincial general election (28 Oct 2024).

Run from the project root:
    python3 -I tools/prov/sk.py

Source: Elections Saskatchewan, "CSV file of poll results" published with the
Statement of Votes (final count) on
  https://www.elections.sk.ca/reports-data/election-results/
File: https://cdn.elections.sk.ca/upload/2024-GE-POLL-BY-POLL-RESULTS-v1.0.csv
Raw download: data-raw/prov/sk/2024-GE-POLL-BY-POLL-RESULTS-v1.0.csv
Output:       data-build/prov/sk-2024.json

The CSV is poll-by-poll (Windows-1252 encoded); votes are summed per
constituency.  Constituency names are in CAPITALS in the CSV, so the
normal-case name is taken from the boundary file (matched case-insensitively).
"""
import csv
import json
import os
import re
import sys
import time
import urllib.request

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "sk")
OUT = os.path.join(ROOT, "data-build", "prov", "sk-2024.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "sk",
                   "saskatchewan-electoral-districts-representation-act-2022.geojson")

FILE = "2024-GE-POLL-BY-POLL-RESULTS-v1.0.csv"
URL = "https://cdn.elections.sk.ca/upload/" + FILE
HUMAN_URL = "https://www.elections.sk.ca/reports-data/election-results/"
EXPECTED_SEATS = 61

PARTIES = {
    "BPSK": "Buffalo Party of Saskatchewan",
    "IND": "Independent",
    "NDP": "Saskatchewan NDP",
    "PC": "Progressive Conservative Party of Saskatchewan",
    "SGP": "Saskatchewan Green Party",
    "SP": "Saskatchewan Party",
    "SPP": "Saskatchewan Progress Party",
    "SUP": "Saskatchewan United Party",
}

# Results name (normalised) -> boundary-file name where they differ by more
# than letter case / punctuation.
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


def norm(s):
    return re.sub(r"[^A-Z0-9]+", " ", s.upper().replace("&", " AND ")).strip()


def num(s):
    s = (s or "").replace(",", "").strip()
    return int(s) if s else 0


def flip(name):
    """'Last, First M' -> 'First M Last'."""
    name = re.sub(r"\s+", " ", name).strip()
    if "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
        return (first + " " + last).strip()
    return name


def main():
    raw = os.path.join(RAW_DIR, FILE)
    download(URL, raw)
    with open(raw, encoding="cp1252", newline="") as f:
        rows = list(csv.DictReader(f))

    votes, names, order = {}, {}, []
    for r in rows:
        con = r["Constituency"].strip()
        if not con:
            continue
        if con not in votes:
            votes[con] = {p: 0 for p in PARTIES}
            names[con] = {}
            order.append(con)
        for p in PARTIES:
            votes[con][p] += num(r[p])
            cand = (r[p + " Candidate"] or "").strip()
            if cand:
                if names[con].setdefault(p, cand) != cand:
                    sys.exit("two different %s candidates in %s" % (p, con))

    if not os.path.exists(GEO):
        sys.exit("boundary file missing (needed for normal-case names): " + GEO)
    with open(GEO, encoding="utf-8") as f:
        geo_names = [ft["properties"]["name"] for ft in json.load(f)["features"]]
    by_norm = {norm(n): n for n in geo_names}

    seats, unmatched = [], []
    for con in order:
        cands = []
        for p in PARTIES:
            if p in names[con]:
                cands.append({"name": flip(names[con][p]), "partyName": PARTIES[p],
                              "votes": votes[con][p], "elected": False})
            elif votes[con][p]:
                sys.exit("votes without candidate: %s %s" % (con, p))
        cands.sort(key=lambda c: -c["votes"])
        if len(cands) > 1 and cands[0]["votes"] == cands[1]["votes"]:
            sys.exit("tie in " + con)
        cands[0]["elected"] = True
        name = RENAME.get(norm(con)) or by_norm.get(norm(con))
        if not name:
            unmatched.append(con)
            name = con
        seats.append({"name": name, "candidates": cands})
    seats.sort(key=lambda s: s["name"])

    res = {s["name"] for s in seats}
    if unmatched or res != set(geo_names) or len(seats) != EXPECTED_SEATS:
        print("NAME MISMATCH results-only:", sorted(unmatched))
        print("NAME MISMATCH boundary-only:", sorted(set(geo_names) - res))
        sys.exit(1)
    print("boundary names: all %d match" % len(res))

    doc = {
        "jurisdiction": "sk",
        "year": 2024,
        "date": "28 Oct 2024",
        "title": "2024 Saskatchewan Election",
        "source": "Elections Saskatchewan",
        "sourceURL": HUMAN_URL,
        "final": True,
        "seats": seats,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print("wrote", OUT, "seats:", len(seats))


if __name__ == "__main__":
    main()
