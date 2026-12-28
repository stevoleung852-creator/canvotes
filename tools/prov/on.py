#!/usr/bin/env python3
"""Ontario provincial results + boundaries for CanVotes.

Run from the project root:  python3 -I tools/prov/on.py

Results:    Elections Ontario results application (results.elections.on.ca),
            the JSON API behind its public "Data Explorer" (candidate level).
Boundaries: Represent API (Open North), set
            ontario-electoral-districts-representation-act-2015 (124 ridings).

Downloads go to data-raw/prov/on/ and data-raw/geo/prov/on/ (skipped if the
file is already there). Output: data-build/prov/on-2025.json.
Standard library only. Downloaded files are treated as data, never executed.
"""
import json
import os
import re
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "on")
GEO_DIR = os.path.join(ROOT, "data-raw", "geo", "prov", "on")
OUT_DIR = os.path.join(ROOT, "data-build", "prov")

UA = "CanVotes-data/1.0"
DELAY = 1.0

YEAR = 2025
DATE = "27 Feb 2025"
TITLE = "2025 Ontario Election"
ELECTION_ID = 527  # "2025 Provincial General Election" in /api/election-explorer/ref-data
REF_URL = "https://results.elections.on.ca/api/election-explorer/ref-data"
API_URL = "https://results.elections.on.ca/api/election-explorer/candidates"
SOURCE_URL = "https://results.elections.on.ca/en/data-explorer?fromYear=2025&toYear=2025&electionType=GE&levelOfDetail=candidate"

REP_SET = "ontario-electoral-districts-representation-act-2015"
REP_URL = "https://represent.opennorth.ca/boundaries/%s/shape?limit=500" % REP_SET
EXPECTED_SEATS = 124

RAW_REF = os.path.join(RAW_DIR, "ref-data.json")
RAW_RESULTS = os.path.join(RAW_DIR, "candidates-2025.json")
GEO_FILE = os.path.join(GEO_DIR, "on-2015.geojson")
OUT_FILE = os.path.join(OUT_DIR, "on-%d.json" % YEAR)

# Results name -> boundary name. Applied to the RESULTS side only where the
# two differ; empty when Represent already uses Elections Ontario's spelling.
RENAME = {}


def http(url, body=None):
    headers = {"User-Agent": UA, "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=300) as r:
        out = r.read()
    time.sleep(DELAY)
    return out


def save(path, raw):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(raw)
    os.replace(tmp, path)


def fetch_results():
    if not os.path.exists(RAW_REF):
        print("download", REF_URL)
        save(RAW_REF, http(REF_URL))
    if not os.path.exists(RAW_RESULTS):
        print("download", API_URL)
        body = {"electionId": ELECTION_ID, "pageIndex": 0, "pageSize": 5000}
        save(RAW_RESULTS, http(API_URL, body))


def fetch_boundaries():
    if os.path.exists(GEO_FILE):
        return
    feats = []
    url = REP_URL
    while url:
        print("download", url)
        page = json.loads(http(url))
        for o in page["objects"]:
            feats.append({"type": "Feature",
                          "properties": {"name": o["name"]},
                          "geometry": o["shape"]})
        nxt = (page.get("meta") or {}).get("next")
        url = ("https://represent.opennorth.ca" + nxt) if nxt else None
    fc = {"type": "FeatureCollection", "features": feats}
    save(GEO_FILE, json.dumps(fc, ensure_ascii=False).encode("utf-8"))


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


# Elections Ontario publishes 2025 candidate names in ALL CAPS ("JANE DOE").
# Internal capitals that plain title-casing cannot recover (spelling as used
# in public candidate lists):
NAME_FIX = {
    "Douglas Mactavish": "Douglas MacTavish",
    "John Macrae": "John MacRae",
    "Stephen Macleod": "Stephen MacLeod",
    "Bruce Lepage": "Bruce LePage",
    "Stephanie Leblanc": "Stephanie LeBlanc",
}


def _cap(m):
    w = m.group(0)
    w = w[0] + w[1:].lower()
    if len(w) > 2 and w.startswith("Mc"):
        w = "Mc" + w[2].upper() + w[3:]
    return w


def namecase(s):
    """ALL-CAPS name -> normal case; names already in mixed case are kept."""
    s = clean(s)
    if s != s.upper():
        return s
    s = re.sub(r"[^\W\d_]+", _cap, s)
    return NAME_FIX.get(s, s)


def build():
    with open(RAW_REF, encoding="utf-8") as f:
        ref = json.load(f)
    el = [e for e in ref["elections"] if e["id"] == ELECTION_ID]
    if not el or "2025" not in el[0]["name"] or el[0]["contestType"] != "GE":
        sys.exit("election id %d is not the 2025 general election: %r" % (ELECTION_ID, el))
    latest_ge = [e for e in ref["elections"] if e["contestType"] == "GE"][0]
    if latest_ge["id"] != ELECTION_ID:
        print("WARNING: a newer general election is listed:", latest_ge["name"])

    with open(RAW_RESULTS, encoding="utf-8") as f:
        d = json.load(f)
    rows = d["results"]
    if d.get("totalRecords") != len(rows):
        sys.exit("results truncated: %r of %r" % (len(rows), d.get("totalRecords")))

    seats = {}
    order = []
    for r in rows:
        if r["year"] != YEAR or r["contestType"] != "GE":
            sys.exit("unexpected row: %r" % r)
        m = re.match(r"^(\d+)\s*-\s*(.+)$", r["electoralDistrictName"])
        if not m:
            sys.exit("unexpected district name: %r" % r["electoralDistrictName"])
        name = clean(m.group(2))
        name = RENAME.get(name, name)
        if name not in seats:
            seats[name] = []
            order.append((int(m.group(1)), name))
        seats[name].append({"name": namecase(r["candidateName"]),
                            "partyName": clean(r["partyName"]),
                            "votes": int(r["validBallotCount"]),
                            "elected": bool(r["isCandidateWinner"])})
    out_seats = []
    for _, name in sorted(order):
        cands = sorted(seats[name], key=lambda c: -c["votes"])
        n = sum(1 for c in cands if c["elected"])
        if n != 1:
            sys.exit("%s: %d elected candidates" % (name, n))
        if not cands[0]["elected"]:
            print("NOTE: %s winner is not the top vote-getter" % name)
        out_seats.append({"name": name, "candidates": cands})
    if len(out_seats) != EXPECTED_SEATS:
        sys.exit("expected %d seats, got %d" % (EXPECTED_SEATS, len(out_seats)))

    out = {"jurisdiction": "on", "year": YEAR, "date": DATE, "title": TITLE,
           "source": "Elections Ontario", "sourceURL": SOURCE_URL, "final": True,
           "seats": out_seats}
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("wrote", OUT_FILE)
    return out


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

    seats, votes = {}, {}
    for s in out["seats"]:
        for c in s["candidates"]:
            votes[c["partyName"]] = votes.get(c["partyName"], 0) + c["votes"]
            if c["elected"]:
                seats[c["partyName"]] = seats.get(c["partyName"], 0) + 1
    for p in sorted(votes, key=lambda p: (-seats.get(p, 0), -votes[p])):
        print("%3d  %9d  %s" % (seats.get(p, 0), votes[p], p))
    print("total valid votes:", sum(votes.values()))
    return ok


def main():
    fetch_results()
    fetch_boundaries()
    out = build()
    if not check(out):
        sys.exit(1)


if __name__ == "__main__":
    main()
