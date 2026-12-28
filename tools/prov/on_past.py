#!/usr/bin/env python3
"""Ontario's earlier general elections (2007, 2011, 2014, 2018, 2022) for CanVotes.

Run from the project root:  python3 -I tools/prov/on_past.py

Results:    Elections Ontario results application, the JSON API behind its public "Data Explorer"
            (candidate level), as in on.py.
Boundaries: Represent API (Open North), set ontario-electoral-districts-representation-act-2005
            (107 ridings: 2007, 2011, 2014). 2018 and 2022 used the 124 ridings on.py downloads.

Downloads go to data-raw/prov/on/ and data-raw/geo/prov/on/ (skipped if already there).
Output: data-build/prov/on-<year>.json. Nothing is written for an election that fails a check.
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
API_URL = "https://results.elections.on.ca/api/election-explorer/candidates"
REPRESENT = "https://represent.opennorth.ca"
OLD_MAP = "ontario-electoral-districts-representation-act-2005"

PC, NDP, LIB, GRN = ("Progressive Conservative Party of Ontario", "New Democratic Party of Ontario",
                     "Ontario Liberal Party", "Green Party of Ontario")

# year: (election id in the API, polling day, ridings, valid votes, {party: (seats, votes)} as published).
# Published figures, 2007-2018: Elections Ontario, "Provincial General Election Summary of Candidates Elected and
# Valid Ballots Cast - 2007 to 2018" (official results "yellow book", now only on the Internet Archive).
# 2022: Elections Ontario, "Election Returns with Statistics from the Records", 2025, pages 34-39.
ELECTIONS = {
    2007: (319, "10 Oct 2007", 107, 4423898,
           {LIB: (71, 1869273), PC: (26, 1398806), NDP: (10, 741465), GRN: (0, 354897),
            "Family Coalition Party of Ontario": (0, 35702), "Unregistered": (0, 8326)}),
    2011: (324, "6 Oct 2011", 107, 4316382,
           {LIB: (53, 1625102), PC: (37, 1530076), NDP: (17, 981508), GRN: (0, 126021),
            "Ontario Libertarian Party": (0, 19447), "Family Coalition Party of Ontario": (0, 9524),
            "Freedom Party of Ontario": (0, 9253), "Unregistered": (0, 9021),
            "The Peoples Political Party": (0, 386), "Pauper Party of Ontario": (0, 140)}),
    2014: (328, "12 Jun 2014", 107, 4820547,
           {LIB: (58, 1863974), PC: (28, 1508811), NDP: (21, 1144822), GRN: (0, 232536),
            "Ontario Libertarian Party": (0, 37696), "Freedom Party of Ontario": (0, 11835), "Unregistered": (0, 3816)}),
    2018: (504, "7 Jun 2018", 124, 5744860,
           {PC: (76, 2326523), NDP: (40, 1929966), LIB: (7, 1124346), GRN: (1, 264519),
            "Ontario Libertarian Party": (0, 42822), "Unregistered": (0, 8226),
            "Ontario Social Reform Party": (0, 237), "Canadian Economic Party": (0, 151)}),
    2022: (513, "2 Jun 2022", 124, 4701959,
           {PC: (83, 1919905), NDP: (31, 1116383), LIB: (8, 1124065), GRN: (1, 280006), "Unregistered": (1, 25332),
            "New Blue Party of Ontario": (0, 127462), "Ontario Party": (0, 83618)}),
}

# Where the Data Explorer disagrees with the statement of votes Elections Ontario published after the election
# ("Valid Votes Cast for Each Candidate"), the statement is followed. In the first two ridings the explorer has
# the votes of two candidates with the same surname the wrong way round; no winner changes.
# (year, riding number, name in the explorer): what to change
CORRECTIONS = {
    # Willowdale 2011: the statement gives the NDP 5,556 and Freedom 297.
    (2011, 101, "Alexander Brown"): {"votes": 5556},
    (2011, 101, "Amy Brown"): {"votes": 297},
    # Windsor-Tecumseh 2014: the statement and the poll-by-poll return give the PC 5,493 and the Green 2,118.
    (2014, 102, "Brandon Wright"): {"votes": 5493},
    (2014, 102, "Adam Wright"): {"votes": 2118},
    # 2011: the party summary counts these four (386 votes) under the People's Political Party.
    (2011, 55, "Marty Poos"): {"partyName": "The Peoples Political Party"},
    (2011, 68, "Thomas Zaugg"): {"partyName": "The Peoples Political Party"},
    (2011, 94, "Phil Sarazen"): {"partyName": "The Peoples Political Party"},
    (2011, 95, "Kevin Clarke"): {"partyName": "The Peoples Political Party"},
    (2018, 59, "Enam Ahmed"): {"partyName": "Ontario Social Reform Party"},
    # Misspelled in the explorer; both were elected.
    (2007, 14, "Pay Hoy"): {"name": "Pat Hoy"},
    (2011, 1, "Joel Dickson"): {"name": "Joe Dickson"},
}
# One spelling per party across the years.
PARTY_FIX = {"The Green Party of Ontario": GRN, "Family Coalition Party": "Family Coalition Party of Ontario",
             "Northern Ontario Heritage": "Northern Ontario Heritage Party"}
# The explorer's spelling -> the one in the Representation Act, 2005 (the municipality is Chatham-Kent).
RIDING_FIX = {"Chatham—Kent—Essex": "Chatham-Kent—Essex"}

# Capitals the explorer loses inside a surname (2022 is ALL CAPS; earlier years are title case), as printed in
# the Wikipedia articles on each election's results and candidates.
NAME_FIX = {n.title().replace("Mck", "McK"): n for n in """
Allan DeRoo|Brian MacLean|Caroline Di Cocco|Catherine MacDonald-Robertson|Cheri DiNovo|Chuck MacMillan
Danielle Du Sablon|David Del Grande|Denis Van Decker|Domenic DiLuca|Doug MacLeod|Elizabeth Van Houtte|Eric DePoe
Ethel LaValley|Frank DeLuca|Jack MacLaren|JoAnne Formanek Gustafson|Kade MacWilliams|Lisa MacLeod|Lou De Vuono
Mark DeMontis|Matthew Del Papa|Michael DiPasquale|Nathalie Des Rosiers|Priyan De Silva|Robert LeBrun
Robert Van Ryswyck|Ron LeClair|Sandy William MacGregor|Steven Del Duca|Tracey Allison MacKinnon|Tracy MacCharles
""".replace("\n", "|").split("|") if n}
NAME_FIX.update({"Lou Devuono": "Lou De Vuono", "Shelby Ch'Ng": "Shelby Ch'ng"})


def fetch(url, path, body=None):
    if os.path.exists(path):
        return
    print("download", url)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if body is not None:
        body = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=300) as r:
        raw = r.read()
    with open(path + ".part", "wb") as f:
        f.write(raw)
    os.replace(path + ".part", path)
    time.sleep(1.0)


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _cap(m):
    w = m.group(0)[0] + m.group(0)[1:].lower()
    return "Mc" + w[2].upper() + w[3:] if len(w) > 2 and w.startswith("Mc") else w


def person(raw):
    s = clean(raw)
    if s == s.upper():
        s = re.sub(r"[^\W\d_]+", _cap, s)
    return NAME_FIX.get(s, NAME_FIX.get(s.title().replace("Mck", "McK"), s))


def build(year):
    eid, date, n_ridings, valid, published = ELECTIONS[year]
    with open(os.path.join(RAW_DIR, "candidates-%d.json" % year), encoding="utf-8") as f:
        d = json.load(f)
    if d.get("totalRecords") != len(d["results"]):
        sys.exit("%d: results truncated" % year)
    ridings, used = {}, set()
    for r in d["results"]:
        m = re.match(r"^(\d+)\s*-\s*(.+)$", r["electoralDistrictName"])
        if r["year"] != year or r["contestType"] != "GE" or not m:
            sys.exit("%d: unexpected row %r" % (year, r))
        num, raw_name = int(m.group(1)), clean(r["candidateName"])
        fix = CORRECTIONS.get((year, num, raw_name), {})
        if fix:
            used.add((year, num, raw_name))
        party = clean(r["partyName"])
        ridings.setdefault((num, RIDING_FIX.get(clean(m.group(2)), clean(m.group(2)))), []).append({
            "name": fix.get("name") or person(raw_name),
            "partyName": fix.get("partyName") or PARTY_FIX.get(party, party),
            "votes": fix.get("votes", int(r["validBallotCount"])), "elected": bool(r["isCandidateWinner"])})
    if used != {k for k in CORRECTIONS if k[0] == year}:
        sys.exit("%d: a correction no longer applies: %r" % (year, {k for k in CORRECTIONS if k[0] == year} - used))

    out, seats, votes = [], {}, {}
    for (num, name), cands in sorted(ridings.items()):
        cands.sort(key=lambda c: -c["votes"])
        if [c["elected"] for c in cands] != [True] + [False] * (len(cands) - 1) or cands[0]["votes"] == cands[1]["votes"]:
            sys.exit("%d %s: no single winner" % (year, name))
        out.append({"name": name, "candidates": cands})
        for c in cands:
            p = "Unregistered" if c["partyName"] in ("Independent", "No Affiliation") else c["partyName"]
            seats[p] = seats.get(p, 0) + c["elected"]
            votes[p] = votes.get(p, 0) + c["votes"]
    if len(out) != n_ridings or sorted(n for n, _ in ridings) != list(range(1, n_ridings + 1)):
        sys.exit("%d: expected %d ridings, got %d" % (year, n_ridings, len(out)))
    if sum(votes.values()) != valid:
        sys.exit("%d: %d valid votes, published %d" % (year, sum(votes.values()), valid))
    for p, want in published.items():
        if (seats.get(p), votes.get(p)) != want:
            sys.exit("%d %s: %r, published %r" % (year, p, (seats.get(p), votes.get(p)), want))
    if sum(s for s, _ in published.values()) != n_ridings:
        sys.exit("%d: published seats don't add up" % year)
    with open(os.path.join(GEO_DIR, "on-%d.geojson" % (2005 if year < 2018 else 2015)), encoding="utf-8") as f:
        shapes = {ft["properties"]["name"] for ft in json.load(f)["features"]}
    if shapes != {s["name"] for s in out}:
        sys.exit("%d: ridings not matched to the map: %r" % (year, shapes ^ {s["name"] for s in out}))

    with open(os.path.join(OUT_DIR, "on-%d.json" % year), "w", encoding="utf-8") as f:
        json.dump({"jurisdiction": "on", "year": year, "date": date, "title": "%d Ontario Election" % year,
                   "source": "Elections Ontario",
                   "sourceURL": "https://results.elections.on.ca/en/data-explorer?fromYear=%d&toYear=%d"
                                "&electionType=GE&levelOfDetail=candidate" % (year, year),
                   "final": True, "seats": out}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("%d OK: %d ridings, %d candidates, %d valid votes; %s" % (
        year, len(out), sum(len(s["candidates"]) for s in out), valid,
        ", ".join("%s %d" % (p, seats[p]) for p in sorted(seats, key=lambda p: -seats[p]) if seats[p])))


def fetch_old_map():
    raw = os.path.join(GEO_DIR, "represent-2005.json")
    fetch("%s/boundaries/%s/shape?limit=500" % (REPRESENT, OLD_MAP), raw)
    with open(raw, encoding="utf-8") as f:
        d = json.load(f)
    if len(d["objects"]) != 107:
        sys.exit("2005 map: expected 107 ridings, got %d" % len(d["objects"]))
    with open(os.path.join(GEO_DIR, "on-2005.geojson"), "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": o["name"]}, "geometry": o["shape"]} for o in d["objects"]]},
            f, ensure_ascii=False)


def main():
    for year, (eid, *_) in ELECTIONS.items():
        fetch(API_URL, os.path.join(RAW_DIR, "candidates-%d.json" % year),
              {"electionId": eid, "pageIndex": 0, "pageSize": 5000})
    fetch_old_map()
    if not os.path.exists(os.path.join(GEO_DIR, "on-2015.geojson")):
        sys.exit("run tools/prov/on.py first (it downloads the 2015 map)")
    os.makedirs(OUT_DIR, exist_ok=True)
    for year in ELECTIONS:
        build(year)


if __name__ == "__main__":
    main()
