#!/usr/bin/env python3
"""Quebec's earlier general elections (2007, 2008, 2012, 2014, 2018, 2022) for CanVotes.

Run from the project root:  python3 -I tools/prov/qc_past.py

Results:    Elections Quebec open data (donnees.electionsquebec.qc.ca), one JSON archive per general
            election: the same feed qc.py reads for 2026.
Boundaries: 2001 map (2007, 2008) and 2011 map (2012, 2014): Elections Quebec's "Historical atlas of
            Quebec electoral divisions" shapefiles. 2017 map (2018, 2022): the GeoJSON with water areas
            removed that its own results map draws (as for 2026).

Downloads go to data-raw/prov/qc/ and data-raw/geo/prov/qc/ (skipped if already there).
Output: data-build/prov/qc-<year>.json. Nothing is written for an election that fails a check.
Standard library only. Downloaded files are treated as data, never executed.
"""
import json
import os
import re
import struct
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "qc")
GEO_DIR = os.path.join(ROOT, "data-raw", "geo", "prov", "qc")
OUT_DIR = os.path.join(ROOT, "data-build", "prov")
UA = "CanVotes-data/1.0"
BASE = "https://donnees.electionsquebec.qc.ca/"
SEATS = 125

# year: (polling day as ISO, as shown, boundary map, seats and votes per party as published).
# The published figures were read from the results table of each election's English Wikipedia article
# (2007's cites Elections Quebec's official report), a second source beside the feed's own party summary.
ELECTIONS = {
    2007: ("2007-03-26", "26 Mar 2007", 2001, 3970618,
           {"Quebec Liberal Party": (48, 1313664), "Action démocratique du Québec": (41, 1224412),
            "Parti québécois": (36, 1125546), "Green Party of Québec": (0, 152885), "Québec solidaire": (0, 144418)}),
    2008: ("2008-12-08", "8 Dec 2008", 2001, 3246333,
           {"Quebec Liberal Party": (66, 1366046), "Parti québécois": (51, 1141751),
            "Action démocratique du Québec": (7, 531358), "Québec solidaire": (1, 122618),
            "Green Party of Québec": (0, 70393)}),
    2012: ("2012-09-04", "4 Sep 2012", 2011, 4362688,
           {"Parti québécois": (54, 1393703), "Quebec Liberal Party": (50, 1360968),
            "Coalition avenir Québec": (19, 1180235), "Québec solidaire": (2, 263111), "Option nationale": (0, 82539),
            "Green Party of Québec": (0, 43394), "Parti conservateur du Québec": (0, 7654)}),
    2014: ("2014-04-07", "7 Apr 2014", 2011, 4232262,
           {"Quebec Liberal Party": (70, 1757071), "Parti québécois": (30, 1074120),
            "Coalition avenir Québec": (22, 975607), "Québec solidaire": (3, 323124), "Option nationale": (0, 30697),
            "Green Party of Québec": (0, 23163), "Parti conservateur du Québec": (0, 16429)}),
    2018: ("2018-10-01", "1 Oct 2018", 2017, 4033538,
           {"Coalition avenir Québec": (74, 1509455), "Quebec Liberal Party": (31, 1001037),
            "Parti québécois": (10, 687995), "Québec solidaire": (10, 649503), "Green Party of Québec": (0, 67870),
            "Parti conservateur du Québec": (0, 59055), "Nouveau Parti démocratique du Québec": (0, 22863)}),
    2022: ("2022-10-03", "3 Oct 2022", 2017, 4112821,
           {"Coalition avenir Québec": (90, 1685573), "Quebec Liberal Party": (21, 591077),
            "Québec solidaire": (11, 634535), "Parti québécois": (3, 600708), "Parti conservateur du Québec": (0, 530786),
            "Green Party of Québec": (0, 31054)}),
}

# Party names as registered at the time carry the leader's ("... - L'équipe François Legault"). The leader is
# dropped so a party keeps one name from election to election. Otherwise, as in qc.py, the English half of a
# bilingual name is used where there is one.
PARTY_FIX = {
    "Action démocratique du Québec/Équipe Mario Dumont": "Action démocratique du Québec",
    "Coalition avenir Québec - L'équipe François Legault": "Coalition avenir Québec",
    "Option nationale - Pour l'indépendance du Québec": "Option nationale",
    "Équipe Adrien Pouliot - Parti conservateur du Québec": "Parti conservateur du Québec",
    "Parti conservateur du Québec / Conservative Party of Québec": "Parti conservateur du Québec",
    "Parti conservateur du Québec - Équipe Éric Duhaime": "Parti conservateur du Québec",
    "Bloc Montréal - Équipe Balarama Holness": "Bloc Montréal",
    "Candidats indépendants/Independent candidates": "Independent",
    "Indépendant": "Independent",
    "Sans désignation": "No designation",   # ran without the word "independent" on the ballot
}
# The 2012 feed writes some riding names with dashes; every other year's uses plain hyphens.
DASHES = str.maketrans("—–", "--")


def fetch(url, path):
    if os.path.exists(path):
        return
    print("download", url)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=300) as r:
        raw = r.read()
    with open(path + ".part", "wb") as f:
        f.write(raw)
    os.replace(path + ".part", path)
    time.sleep(1.0)


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def party_name(raw):
    name = clean(raw)
    if name in PARTY_FIX:
        return PARTY_FIX[name]
    if "équipe" in name.lower() and not name.startswith("Équipe autonomiste"):
        sys.exit("party name with a leader's team, add it to PARTY_FIX: %r" % name)
    return clean(name.split("/")[-1])


def tally(seat_list):
    seats, votes = {}, {}
    for s in seat_list:
        for c in s["candidates"]:
            votes[c["partyName"]] = votes.get(c["partyName"], 0) + c["votes"]
            seats[c["partyName"]] = seats.get(c["partyName"], 0) + c["elected"]
    return seats, votes


def build(year):
    iso, date, geo, valid, published = ELECTIONS[year]
    with open(os.path.join(RAW_DIR, "resultats-%s.json" % iso), encoding="utf-8-sig") as f:
        d = json.load(f)
    stats = d["statistiques"]
    # 2014 on identifies a party by number, earlier files by its abbreviation.
    ident = "numeroPartiPolitique" if year >= 2014 else "abreviationPartiPolitique"
    parties = {p[ident]: party_name(p["nomPartiPolitique"]) for p in stats["partisPolitiques"]}

    out, numbers = [], {}
    for c in d["circonscriptions"]:
        name = clean(c["nomCirconscription"]).translate(DASHES)
        cands = [{"name": clean("%s %s" % (k["prenom"], k["nom"])), "partyName": parties[k[ident]],
                  "votes": int(k["nbVoteTotal"]), "elected": False} for k in c["candidats"]]
        cands.sort(key=lambda x: -x["votes"])
        if len(cands) < 2 or cands[0]["votes"] == cands[1]["votes"]:
            sys.exit("%d %s: no single winner" % (year, name))
        if sum(k["votes"] for k in cands) != c["nbVoteValide"]:
            sys.exit("%d %s: candidates don't add up to the valid votes" % (year, name))
        cands[0]["elected"] = True   # the feed has no "elected" flag: first past the post
        out.append({"name": name, "candidates": cands})
        numbers[int(c["numeroCirconscription"])] = name
    out.sort(key=lambda s: s["name"])
    if len(out) != SEATS or len({s["name"] for s in out}) != SEATS:
        sys.exit("%d: expected %d ridings, got %d" % (year, SEATS, len(out)))

    seats, votes = tally(out)
    feed = {}   # several rows can share a name (independents), so add them up
    for p in stats["partisPolitiques"]:
        n = party_name(p["nomPartiPolitique"])
        s, v = feed.get(n, (0, 0))
        feed[n] = (s + p["nbCirconscriptionsEnAvance"], v + p["nbVoteTotal"])
    if {n: (seats[n], votes[n]) for n in votes} != feed:
        sys.exit("%d: does not match the feed's own party summary" % year)
    if sum(votes.values()) != valid or stats["nbVoteValide"] != valid:
        sys.exit("%d: valid votes are not %d" % (year, valid))
    for n, want in published.items():
        if (seats.get(n), votes.get(n)) != want:
            sys.exit("%d %s: %r, published %r" % (year, n, (seats.get(n), votes.get(n)), want))
    if sum(s for s, _ in published.values()) != SEATS:
        sys.exit("%d: published seats don't add up" % year)

    # Every riding number must be on the map used at that election.
    shapes = map_numbers(geo)
    if set(shapes) != set(numbers):
        sys.exit("%d: riding numbers differ from the %d map" % (year, geo))
    renamed = sorted((shapes[n].translate(DASHES), numbers[n]) for n in numbers if shapes[n].translate(DASHES) != numbers[n])

    path = os.path.join(OUT_DIR, "qc-%d.json" % year)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"jurisdiction": "qc", "year": year, "date": date, "title": "%d Quebec Election" % year,
                   "source": "Élections Québec",
                   "sourceURL": "https://www.electionsquebec.qc.ca/resultats-et-statistiques/resultats-generales/%s/" % iso,
                   "final": True, "seats": out}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("%d OK: %d ridings, %d candidates, %d valid votes; %s%s" % (
        year, len(out), sum(len(s["candidates"]) for s in out), valid,
        ", ".join("%s %d" % (n, seats[n]) for n in sorted(seats, key=lambda n: -seats[n]) if seats[n]),
        "; named differently on the map file: %r" % renamed if renamed else ""))


def map_numbers(geo):
    """{riding number: name} on a map, from the atlas shapefile's attribute table (.dbf)."""
    with open(os.path.join(GEO_DIR, "CEP_%d" % geo, "CEP_%d.dbf" % geo), "rb") as f:
        b = f.read()
    rows, head, width = struct.unpack("<IHH", b[4:12])
    fields, p = [], 32
    while b[p] != 13:
        fields.append((b[p:p + 11].split(b"\0")[0].decode(), b[p + 16]))
        p += 32
    out = {}
    for i in range(rows):
        row, q, rec = b[head + i * width:head + (i + 1) * width], 1, {}
        for name, length in fields:
            rec[name] = row[q:q + length].decode("cp1252").strip()
            q += length
        out[int(rec["CoCEP%d" % geo])] = rec["NomCEP%d" % geo]
    return out


def main():
    for iso, *_ in ELECTIONS.values():
        fetch(BASE + "production/provincial/resultats/archives/gen%s/resultats.json" % iso,
              os.path.join(RAW_DIR, "resultats-%s.json" % iso))
    fetch(BASE + "autres/geojson/circ_2017_sanseau.json", os.path.join(GEO_DIR, "circ_2017_sanseau.json"))
    for geo in (2001, 2011, 2017):   # 2017's is only used for its riding numbers
        path = os.path.join(GEO_DIR, "atlas-%d.zip" % geo)
        fetch(BASE + "autres/atlas/%d.zip" % geo, path)
        folder = os.path.join(GEO_DIR, "CEP_%d" % geo)
        os.makedirs(folder, exist_ok=True)
        with zipfile.ZipFile(path) as z:   # only the electoral divisions; the zip also has municipalities
            for ext in ("shp", "shx", "dbf", "prj"):
                with open(os.path.join(folder, "CEP_%d.%s" % (geo, ext)), "wb") as f:
                    f.write(z.read("CEP_%d.%s" % (geo, ext)))
        with open(os.path.join(folder, "CEP_%d.cpg" % geo), "w") as f:
            f.write("1252")   # tells mapshaper how the names are encoded
    os.makedirs(OUT_DIR, exist_ok=True)
    for year in ELECTIONS:
        build(year)


if __name__ == "__main__":
    main()
