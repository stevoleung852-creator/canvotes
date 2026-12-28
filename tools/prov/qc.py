#!/usr/bin/env python3
"""Quebec provincial results + boundaries for CanVotes.

Run from the project root:  python3 -I tools/prov/qc.py

Results:    Elections Quebec open data (donnees.electionsquebec.qc.ca), the
            JSON behind the public results page of the 5 Oct 2026 general
            election.
Boundaries: Elections Quebec GeoJSON of the 2026 electoral map (127 ridings,
            water areas removed), the file its own results map draws.

Downloads go to data-raw/prov/qc/ and data-raw/geo/prov/qc/ (skipped if the
file is already there). Output: data-build/prov/qc-2026.json, and
data-raw/geo/prov/qc/qc-2026.geojson (the raw map plus properties.name).
Standard library only. Downloaded files are treated as data, never executed.
"""
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "qc")
GEO_DIR = os.path.join(ROOT, "data-raw", "geo", "prov", "qc")
OUT_DIR = os.path.join(ROOT, "data-build", "prov")

UA = "CanVotes-data/1.0"
DELAY = 1.0

YEAR = 2026
DATE = "5 Oct 2026"
TITLE = "2026 Quebec Election"
RESULTS_URL = ("https://donnees.electionsquebec.qc.ca/production/provincial/"
               "resultats/archives/gen2026-10-05/resultats.json")
SOURCE_URL = ("https://www.electionsquebec.qc.ca/resultats-et-statistiques/"
              "resultats-generales/2026-10-05/")
GEO_URL = "https://donnees.electionsquebec.qc.ca/autres/geojson/circ_2026_sanseau.json"
EXPECTED_SEATS = 127

RAW_RESULTS = os.path.join(RAW_DIR, "resultats-2026-10-05.json")
GEO_RAW = os.path.join(GEO_DIR, "circ_2026_sanseau.json")   # untouched download
GEO_FILE = os.path.join(GEO_DIR, "qc-2026.geojson")         # + properties.name
OUT_FILE = os.path.join(OUT_DIR, "qc-%d.json" % YEAR)

# Boundary-file name -> name used in the output. Applied to the BOUNDARY side:
# the results feed (what the public results page shows) writes every riding
# with plain hyphens, the map file uses en dashes for this one riding only.
GEO_RENAME = {
    "Rivière-du-Loup–Témiscouata–Les Basques":
        "Rivière-du-Loup-Témiscouata-Les Basques",
}
# Results name -> output name (none needed).
RENAME = {}

# Elections Quebec gives a bilingual "French/English" name for some parties;
# the English half is used where it exists, otherwise the French name.
PARTY_FIX = {"Independent candidates": "Independent"}


def http(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r:
        out = r.read()
    time.sleep(DELAY)
    return out


def fetch(url, path):
    if os.path.exists(path):
        return
    print("download", url)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    raw = http(url)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(raw)
    os.replace(tmp, path)


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def party_name(raw):
    name = clean(raw)
    if "/" in name:
        name = clean(name.split("/")[-1])
    return PARTY_FIX.get(name, name)


def build():
    with open(RAW_RESULTS, encoding="utf-8-sig") as f:
        d = json.load(f)
    stats = d["statistiques"]
    parties = {p["numeroPartiPolitique"]: party_name(p["nomPartiPolitique"])
               for p in stats["partisPolitiques"]}
    final = bool(stats["isResultatsFinaux"])

    out_seats = []
    for c in sorted(d["circonscriptions"], key=lambda c: c["nomCirconscription"]):
        name = clean(c["nomCirconscription"])
        name = RENAME.get(name, name)
        final = final and bool(c["isResultatsFinaux"])
        cands = []
        for k in c["candidats"]:
            cands.append({"name": clean("%s %s" % (k["prenom"], k["nom"])),
                          "partyName": parties[k["numeroPartiPolitique"]],
                          "votes": int(k["nbVoteTotal"]),
                          "elected": False})
        cands.sort(key=lambda x: -x["votes"])
        if not cands:
            sys.exit("%s: no candidates" % name)
        if len(cands) > 1 and cands[0]["votes"] == cands[1]["votes"]:
            sys.exit("%s: tie for first place, cannot pick a winner" % name)
        if cands[0]["votes"] == 0:
            sys.exit("%s: no result" % name)
        # The feed has no "elected" flag: the winner is the top vote-getter.
        cands[0]["elected"] = True
        out_seats.append({"name": name, "candidates": cands})
    if len(out_seats) != EXPECTED_SEATS or stats["nbCirconscription"] != EXPECTED_SEATS:
        sys.exit("expected %d seats, got %d" % (EXPECTED_SEATS, len(out_seats)))

    # cross-check with the agency's own party summary
    seats, votes = tally(out_seats)
    for p in stats["partisPolitiques"]:
        n = party_name(p["nomPartiPolitique"])
        if seats.get(n, 0) != p["nbCirconscriptionsEnAvance"] or votes.get(n, 0) != p["nbVoteTotal"]:
            sys.exit("party summary mismatch for %s" % n)
    if sum(votes.values()) != stats["nbVoteValide"]:
        sys.exit("valid vote total mismatch")

    out = {"jurisdiction": "qc", "year": YEAR, "date": DATE, "title": TITLE,
           "source": "Élections Québec", "sourceURL": SOURCE_URL,
           "final": final, "seats": out_seats}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("wrote", OUT_FILE, "(feed updated %s, final=%s)" % (stats["iso8601DateMAJ"], final))
    return out


def build_geo():
    with open(GEO_RAW, encoding="utf-8-sig") as f:
        g = json.load(f)
    for ft in g["features"]:
        nom = clean(ft["properties"]["nom"])
        ft["properties"]["name"] = GEO_RENAME.get(nom, nom)
    with open(GEO_FILE, "w", encoding="utf-8") as f:
        json.dump(g, f, ensure_ascii=False)
    print("wrote", GEO_FILE)


def tally(seat_list):
    seats, votes = {}, {}
    for s in seat_list:
        for c in s["candidates"]:
            votes[c["partyName"]] = votes.get(c["partyName"], 0) + c["votes"]
            if c["elected"]:
                seats[c["partyName"]] = seats.get(c["partyName"], 0) + 1
    return seats, votes


def check(out):
    with open(GEO_FILE, encoding="utf-8") as f:
        g = json.load(f)
    gnames = [ft["properties"]["name"] for ft in g["features"]]
    rnames = [s["name"] for s in out["seats"]]
    print("boundary features: %d, result seats: %d" % (len(gnames), len(rnames)))
    only_r = sorted(set(rnames) - set(gnames))
    only_g = sorted(set(gnames) - set(rnames))
    ok = (len(gnames) == len(set(gnames)) == len(rnames) == EXPECTED_SEATS
          and not only_r and not only_g)
    if only_r:
        print("in results only:", only_r)
    if only_g:
        print("in boundaries only:", only_g)
    print("name check:", "OK" if ok else "FAILED")
    seats, votes = tally(out["seats"])
    for p in sorted(votes, key=lambda p: (-seats.get(p, 0), -votes[p])):
        print("%3d  %9d  %s" % (seats.get(p, 0), votes[p], p))
    print("total valid votes:", sum(votes.values()))
    return ok


def main():
    fetch(RESULTS_URL, RAW_RESULTS)
    fetch(GEO_URL, GEO_RAW)
    out = build()
    build_geo()
    if not check(out):
        sys.exit(1)


if __name__ == "__main__":
    main()
