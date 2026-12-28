#!/usr/bin/env python3
"""Turn raw Elections Canada downloads (data-raw/) into compact JSON the iOS app bundles.

Run:  tools/build_geo.sh && python3 -I tools/build_data.py
Writes: CanVotes/Resources/Data/*.json

Federal results come from Elections Canada's Official Voting Results, table 12 ("List of candidates by electoral
district and individual results"), one CSV per general election in data-raw/fed/<year>.csv.

Provincial and territorial results come from each elections agency: tools/prov/<code>.py downloads them and
writes data-build/prov/<code>-<year>.json in one common shape; this script maps the parties and adds the shapes
(data-build/geo/<code>.geojson, from tools/build_geo_prov.sh).
"""
import csv
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw"
GEO = ROOT / "data-build" / "geo"
OUT = ROOT / "CanVotes" / "Resources" / "Data"


# ---------------------------------------------------------------- parties
# Keys must match the Party enum in CanVotes/Models.swift.
# English party names exactly as Elections Canada prints them after each candidate's name. Longest match wins.
FED_PARTIES = {
    "Liberal": "LIB",
    "Conservative": "CON",
    "NDP-New Democratic Party": "NDP", "N.D.P.": "NDP",
    "Bloc Québécois": "BQ",
    "Green Party": "GRN",
    "People's Party - PPC": "PPC", "People's Party": "PPC",
    "Independent": "IND", "No Affiliation": "IND",
    # Everything below is grouped as "Other" in totals; the candidate keeps the party's own name.
    "Marxist-Leninist": "OTH", "ML": "OTH", "Christian Heritage Party": "OTH", "CHP Canada": "OTH",
    "Libertarian": "OTH", "Communist": "OTH", "Parti Rhinocéros Party": "OTH", "Rhinoceros": "OTH",
    "neorhino.ca": "OTH", "Free Party Canada": "OTH", "PC Party": "OTH", "CAP": "OTH", "Canadian Action": "OTH",
    "Marijuana Party": "OTH", "Radical Marijuana": "OTH", "Animal Protection Party": "OTH", "VCP": "OTH",
    "Maverick Party": "OTH", "Pour l'Indépendance du Québec": "OTH", "Centrist": "OTH",
    "Canadian Future Party": "OTH", "Forces et Démocratie - Allier les forces de nos régions": "OTH",
    "United Party of Canada (UP)": "OTH", "United Party": "OTH", "UPC": "OTH",
    "Animal Alliance/Environment Voters": "OTH", "AACEV Party of Canada": "OTH", "AAEV Party of Canada": "OTH",
    "FPNP": "OTH", "Pirate Party": "OTH", "Pirate": "OTH", "WBP": "OTH", "CFF - Canada's Fourth Front": "OTH",
    "National Citizens Alliance": "OTH", "Democratic Advancement": "OTH", "Nationalist": "OTH",
    "NL First Party": "OTH", "PPP": "OTH", "Stop Climate Change": "OTH", "Parti Patriote": "OTH",
    "Work Less Party": "OTH", "ATN": "OTH", "PACT": "OTH", "Seniors Party": "OTH", "The Bridge": "OTH",
    "Canada Party": "OTH",
}
# Fuller names for the short labels Elections Canada uses.
PARTY_FULL = {
    "Liberal": "Liberal Party of Canada", "Conservative": "Conservative Party of Canada",
    "NDP-New Democratic Party": "New Democratic Party", "N.D.P.": "New Democratic Party",
    "Green Party": "Green Party of Canada", "People's Party - PPC": "People's Party of Canada",
    "People's Party": "People's Party of Canada", "No Affiliation": "No affiliation",
    "Marxist-Leninist": "Marxist-Leninist Party", "ML": "Marxist-Leninist Party",
    "CHP Canada": "Christian Heritage Party", "Libertarian": "Libertarian Party", "Communist": "Communist Party",
    "Parti Rhinocéros Party": "Rhinoceros Party", "Rhinoceros": "Rhinoceros Party",
    "PC Party": "Progressive Canadian Party", "CAP": "Canadian Action Party", "Canadian Action": "Canadian Action Party",
    "VCP": "Veterans Coalition Party", "Centrist": "Centrist Party", "FPNP": "First Peoples National Party",
    "WBP": "Western Block Party", "UPC": "United Party of Canada", "PPP": "People's Political Power Party",
    "ATN": "Alliance of the North", "PACT": "Party for Accountability, Competency and Transparency",
    "AACEV Party of Canada": "Animal Alliance Environment Voters Party",
    "AAEV Party of Canada": "Animal Alliance Environment Voters Party",
    "Animal Alliance/Environment Voters": "Animal Alliance Environment Voters Party",
}
_BY_LENGTH = sorted(FED_PARTIES, key=len, reverse=True)

# Province or territory from the first two digits of a riding number.
REGIONS = {"10": "NL", "11": "PE", "12": "NS", "13": "NB", "24": "QC", "35": "ON", "46": "MB", "47": "SK",
           "48": "AB", "59": "BC", "60": "YT", "61": "NT", "62": "NU"}
PROVINCE_CODES = {"Newfoundland and Labrador": "NL", "Prince Edward Island": "PE", "Nova Scotia": "NS",
                  "New Brunswick": "NB", "Quebec": "QC", "Ontario": "ON", "Manitoba": "MB", "Saskatchewan": "SK",
                  "Alberta": "AB", "British Columbia": "BC", "Yukon": "YT", "Northwest Territories": "NT",
                  "Nunavut": "NU"}


# ---------------------------------------------------------------- helpers
def pct(n, d):
    return round(100.0 * n / d, 2) if d else 0.0


def norm(name):
    """Riding names compared without accents, dashes, case or the old "Western Arctic"-style punctuation."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def tidy_riding(raw):
    """"Abbotsford--South Langley/Abbotsford--Langley-Sud" -> "Abbotsford—South Langley"."""
    return raw.split("/")[0].strip().replace("--", "—")


def split_candidate(raw):
    """"Fabian Manning ** Conservative/Conservateur" -> ("Fabian Manning", "Conservative", incumbent)."""
    for label in _BY_LENGTH:
        # The English label is followed by "/" and the French one (which may itself contain "/").
        i = raw.find(" " + label + "/")
        if i > 0:
            name = raw[:i].strip()
            incumbent = name.endswith("**")
            return name.rstrip("* ").strip(), label, incumbent
    raise ValueError(f"Unknown party in {raw!r}: add it to FED_PARTIES")


# ---------------------------------------------------------------- federal (Elections Canada)
# (election id, year, polling day, boundary set, file encoding)
FED_EVENTS = [
    ("fed-2006", 2006, "23 Jan 2006", "fed2003", "latin-1"),
    ("fed-2008", 2008, "14 Oct 2008", "fed2003", "latin-1"),
    ("fed-2011", 2011, "2 May 2011", "fed2003", "latin-1"),
    ("fed-2015", 2015, "19 Oct 2015", "fed2013", "utf-8-sig"),
    ("fed-2019", 2019, "21 Oct 2019", "fed2013", "utf-8-sig"),
    ("fed-2021", 2021, "20 Sep 2021", "fed2013", "utf-8-sig"),
    ("fed-2025", 2025, "28 Apr 2025", "fed2023", "utf-8-sig"),
]


def read_table12(year, encoding):
    """Rows of (riding number or None, riding name, province code, candidate text, votes, is winner)."""
    with open(RAW / "fed" / f"{year}.csv", newline="", encoding=encoding) as f:
        rows = list(csv.reader(f))
    head = rows[0]
    col = {"num": next((i for i, h in enumerate(head) if h.startswith("Electoral District Number")), None),
           "name": next(i for i, h in enumerate(head) if h.startswith("Electoral District")),
           "cand": head.index("Candidate/Candidat"),
           "votes": next(i for i, h in enumerate(head) if h.startswith("Votes Obtained")),
           "maj": next(i for i, h in enumerate(head) if h.startswith("Majority/"))}
    for r in rows[1:]:
        if len(r) <= col["maj"]:
            continue
        yield (int(r[col["num"]]) if col["num"] is not None else None,
               tidy_riding(r[col["name"]]),
               PROVINCE_CODES[r[0].split("/")[0].strip()],
               r[col["cand"]], int(r[col["votes"]].replace(",", "").strip() or 0), bool(r[col["maj"]].strip()))


def geo_index(geo):
    """A boundary set's ridings: {number: name} and {normalised name: number}."""
    d = json.loads((GEO / f"{geo}.geojson").read_text())
    by_num = {f["properties"]["num"]: f["properties"]["name"].replace("--", "—") for f in d["features"]}
    return by_num, {norm(n): k for k, n in by_num.items()}


def build_federal(eid, year, date, geo, encoding, numbers_by_name):
    """`numbers_by_name` maps normalised names to riding numbers for this boundary set, collected from every
    election that prints numbers (2006's file has names only)."""
    seats = {}
    for num, name, region, cand, votes, won in read_table12(year, encoding):
        if num is None:
            num = numbers_by_name.get(norm(name))
        s = seats.setdefault(name, {"name": name, "region": region, "num": num, "candidates": [], "tcp": []})
        person, label, incumbent = split_candidate(cand)
        s["candidates"].append({"name": person, "party": FED_PARTIES[label], "partyName": PARTY_FULL.get(label, label),
                                "votes": votes, "swing": None, "elected": won})
    out = []
    for s in seats.values():
        total = sum(c["votes"] for c in s["candidates"])
        s["formal"] = total
        for c in s["candidates"]:
            c["pct"] = pct(c["votes"], total)
        s["candidates"].sort(key=lambda c: -c["votes"])
        win = next((c for c in s["candidates"] if c["elected"]), None)
        s["winner"] = {"name": win["name"], "party": win["party"], "partyName": win["partyName"]} if win else None
        # First past the post: the margin is the winner's lead over the runner-up, in points.
        if win and len(s["candidates"]) > 1:
            s["margin"] = round(s["candidates"][0]["pct"] - s["candidates"][1]["pct"], 2)
        out.append(s)
    return election_doc(eid, "federal", f"{year} Federal Election", year, date, geo, out)


def add_swings(docs):
    """Change in each party's vote share since the previous election, where the riding kept its boundaries
    (same boundary set and riding number). Only the main parties: "Other" and independents aren't one group.
    None where either election had no vote in the riding (one candidate, elected unopposed)."""
    prev = None
    for doc in docs:
        if prev and prev["boundarySet"] == doc["boundarySet"]:
            before = {s["num"]: s for s in prev["seats"]}
            for s in doc["seats"]:
                old = before.get(s["num"])
                if not old or not old["formal"] or not s["formal"]:
                    continue
                shares = defaultdict(float)
                for c in old["candidates"]:
                    shares[c["party"]] += c["pct"]
                for c in s["candidates"]:
                    if c["party"] not in ("IND", "OTH", "NON") and c["party"] in shares:
                        c["swing"] = round(c["pct"] - shares[c["party"]], 2)
        prev = doc


def name_seats(docs):
    """Give every seat its shape (mapName) and a key that stays the same through renames.

    Within a boundary set a riding keeps its number when Parliament renames it, so the newest name for a number
    is the key for all its results, and the shape is named after it. A riding that carries the same name into the
    next boundary set keeps one history."""
    newest = {}   # (boundary set, number) -> name at the latest election on those boundaries
    for doc in docs:
        for s in doc["seats"]:
            if s["num"] is not None:
                newest[(doc["boundarySet"], s["num"])] = s["name"]
    shape_names = defaultdict(dict)   # boundary set -> {number: shape name}
    for (geo, num), name in newest.items():
        shape_names[geo][num] = name
    for doc in docs:
        for s in doc["seats"]:
            n = newest.get((doc["boundarySet"], s["num"]), s["name"])
            s["mapName"] = n
            s["key"] = n
    return shape_names


# ---------------------------------------------------------------- provinces and territories
PROV_LABELS = {"bc": "British Columbia", "ab": "Alberta", "sk": "Saskatchewan", "mb": "Manitoba", "on": "Ontario",
               "qc": "Quebec", "nb": "New Brunswick", "ns": "Nova Scotia", "pe": "Prince Edward Island",
               "nl": "Newfoundland and Labrador", "yt": "Yukon", "nt": "Northwest Territories", "nu": "Nunavut"}
ORDER = ["federal"] + list(PROV_LABELS)

# Party names as each agency's results give them -> Party enum key. Anything not listed is "Other" (and is
# printed by the sanity report so a party that won seats can't slip through unnoticed).
PROV_PARTIES = {
    "bc": {"Conservative Party": "CON", "BC NDP": "NDP", "BC Green Party": "GRN",
           "BC Liberal Party": "LIB", "BC Conservative Party": "CON"},
    "ab": {"United Conservative Party": "UCP", "Alberta NDP": "NDP", "Green Party of Alberta": "GRN",
           "Alberta Liberal Party": "LIB", "Progressive Conservative Association of Alberta": "PC",
           "Wildrose Party": "WRP", "Wildrose Alliance Party": "WRP", "Alberta Party": "ABP",
           "Evergreen Party of Alberta": "GRN"},   # the Green Party of Alberta's name in 2012
    "sk": {"Saskatchewan Party": "SKP", "Saskatchewan NDP": "NDP", "Saskatchewan Green Party": "GRN",
           "Progressive Conservative Party of Saskatchewan": "PC", "Saskatchewan Liberal Party": "LIB"},
    "mb": {"New Democratic Party of Manitoba": "NDP", "Progressive Conservative Party of Manitoba": "PC",
           "Manitoba Liberal Party": "LIB", "Green Party of Manitoba": "GRN"},
    "yt": {"Yukon Party": "YP", "Yukon New Democratic Party": "NDP", "Yukon Liberal Party": "LIB",
           "Yukon Green Party": "GRN"},
    "nt": {"Non-partisan": "NON"},
    "nu": {"Non-partisan": "NON"},
    "nb": {"Liberal Party of New Brunswick": "LIB", "Progressive Conservative Party of New Brunswick": "PC",
           "Parti Vert N.B. Green Party": "GRN", "New Brunswick New Democratic Party": "NDP",
           "People's Alliance of New Brunswick": "PANB"},
    "ns": {"Progressive Conservative Association of Nova Scotia": "PC", "Nova Scotia New Democratic Party": "NDP",
           "Nova Scotia Liberal Party": "LIB", "Green Party of Nova Scotia": "GRN"},
    "pe": {"Progressive Conservative Party of PEI": "PC", "Liberal Party of PEI": "LIB",
           "Green Party of PEI": "GRN", "New Democratic Party of PEI": "NDP"},
    "nl": {"Progressive Conservative Party": "PC", "Liberal Party": "LIB", "New Democratic Party": "NDP"},
    "on": {"Progressive Conservative Party of Ontario": "PC", "New Democratic Party of Ontario": "NDP",
           "Ontario Liberal Party": "LIB", "Green Party of Ontario": "GRN"},
    "qc": {"Parti québécois": "PQ", "Quebec Liberal Party": "LIB", "Parti conservateur du Québec": "CON",
           "Québec solidaire": "QS", "Coalition avenir Québec": "CAQ", "Green Party of Québec": "GRN",
           "Action démocratique du Québec": "ADQ", "Nouveau Parti démocratique du Québec": "NDP",
           "No designation": "IND"},
}

# The boundary map each earlier election used: (province, year) -> map name, as built by build_geo_prov.sh.
# An election not listed used the province's newest map, which is named by its code alone.
PROV_MAPS = {
    ("bc", 2005): "bc1999", ("bc", 2009): "bc2008", ("bc", 2013): "bc2008",
    ("bc", 2017): "bc2015", ("bc", 2020): "bc2015", ("bc", 2024): "bc",
    ("ab", 2008): "ab2003", ("ab", 2012): "ab2010", ("ab", 2015): "ab2010", ("ab", 2019): "ab",
    ("sk", 2007): "sk2002", ("sk", 2011): "sk2002", ("sk", 2016): "sk2012", ("sk", 2020): "sk2012",
    ("mb", 2007): "mb1998", ("mb", 2011): "mb2008", ("mb", 2016): "mb2008", ("mb", 2019): "mb",
    ("on", 2007): "on2005", ("on", 2011): "on2005", ("on", 2014): "on2005",
    ("on", 2018): "on", ("on", 2022): "on",
    ("qc", 2007): "qc2001", ("qc", 2008): "qc2001",
    ("qc", 2012): "qc2011", ("qc", 2014): "qc2011",
    ("qc", 2018): "qc2017", ("qc", 2022): "qc2017",
    ("nb", 2006): "nb2006", ("nb", 2010): "nb2006",
    ("nb", 2014): "nb2013", ("nb", 2018): "nb2013", ("nb", 2020): "nb2013",
    ("ns", 2006): "ns2003", ("ns", 2009): "ns2003", ("ns", 2013): "ns2012", ("ns", 2017): "ns2012", ("ns", 2021): "ns",
    ("pe", 2007): "pe2006", ("pe", 2011): "pe2006", ("pe", 2015): "pe2006", ("pe", 2019): "pe",
    ("nl", 2007): "nl2006", ("nl", 2011): "nl2006", ("nl", 2015): "nl", ("nl", 2019): "nl", ("nl", 2021): "nl",
    ("yt", 2006): "yt2002", ("yt", 2011): "yt2008", ("yt", 2016): "yt2008", ("yt", 2021): "yt2008",
    ("nt", 2007): "nt2006", ("nt", 2011): "nt2006", ("nt", 2015): "nt", ("nt", 2019): "nt",
    ("nu", 2008): "nu1999", ("nu", 2013): "nu2011", ("nu", 2017): "nu2011", ("nu", 2021): "nu2011",
}
# Maps above with no digital copy: those elections keep their results and get "boundarySet": "" (no map).
PROV_NO_MAP = {"mb1998", "yt2002", "nu1999"}
# Ridings renamed while their boundaries stayed the same: map -> {old name: new name}. Under "": names respelled from
# one map to the next, so they count as the same name when histories are linked.
PROV_RENAMED = {
    "": {"Kewatinook": "Keewatinook", "Deh Cho": "Dehcho"},
    "ab": {"Calgary-McCall": "Calgary-Bhullar-McCall"},
    "qc2017": {"Bourget": "Camille-Laurin"},
    "nb2013": {"Charlotte-Campobello": "Saint Croix", "Oromocto-Lincoln": "Oromocto-Lincoln-Fredericton"},
    "ns2003": {"Bedford": "Bedford-Birch Cove", "Halifax Citadel": "Halifax Citadel-Sable Island"},
    "pe2006": {"Winsloe-Springvale": "West Royalty-Springvale"},
    "nt": {"Deh Cho": "Dehcho"},
}


def prov_party(code, label, year=None):
    for table in (f"{code}-{year}", code):
        if label in PROV_PARTIES.get(table, {}):
            return PROV_PARTIES[table][label]
    low = label.lower()
    if low in ("independent", "no affiliation", "unaffiliated", "indépendant", "independant"):
        return "IND"
    return "OTH"


def riding_id(geo, name):
    """What identifies a riding on one map: its newest name, whatever dashes, accents and capitals are used."""
    return norm(re.sub("[–—]", "-", PROV_RENAMED.get(geo, {}).get(name, name)))


def build_province(path):
    raw = json.loads(path.read_text())
    code = raw["jurisdiction"]
    geo = PROV_MAPS.get((code, raw["year"]), code)
    seats = []
    for r in raw["seats"]:
        cands = [{"name": c["name"], "party": prov_party(code, c["partyName"], raw["year"]), "partyName": c["partyName"],
                  "votes": c["votes"], "swing": None, "elected": bool(c.get("elected")),
                  **({"acclaimed": True} if c.get("acclaimed") else {})} for c in r["candidates"]]
        total = sum(c["votes"] for c in cands)
        for c in cands:
            c["pct"] = pct(c["votes"], total)
        cands.sort(key=lambda c: (-c["votes"], not c["elected"]))
        win = next((c for c in cands if c["elected"]), None)
        s = {"name": r["name"], "region": PROV_LABELS[code], "num": riding_id(geo, r["name"]), "candidates": cands,
             "formal": total, "mapName": r["name"], "key": r["name"],
             **({"note": r["note"]} if r.get("note") else {}),
             "winner": {"name": win["name"], "party": win["party"], "partyName": win["partyName"]} if win else None}
        if win and len(cands) > 1 and total:
            s["margin"] = round(cands[0]["pct"] - cands[1]["pct"], 2)
        seats.append(s)
    doc = election_doc(f"{code}-{raw['year']}", code, raw["title"], raw["year"], raw["date"], geo, seats)
    doc["source"], doc["sourceURL"] = raw["source"], raw["sourceURL"]
    return doc


def link_ridings(docs):
    """One key per riding for its history, over all of a province's maps (`docs` oldest first).

    Going back from the newest map, a riding takes the key of the one with the same name on the next map (any
    name it had there). A name that skips a map and is used again later (Quebec's Prévost: last used in 2008,
    then given to a new riding in 2017) is a different riding, so the older one gets a key of its own."""
    maps = list(dict.fromkeys(d["boundarySet"] for d in docs))
    names, newest, last = defaultdict(lambda: defaultdict(set)), {}, {}
    for doc in docs:
        last[doc["boundarySet"]] = doc["year"]
        for s in doc["seats"]:
            names[doc["boundarySet"]][s["num"]].add(riding_id("", s["name"]))
            newest[(doc["boundarySet"], s["num"])] = s["name"]
    keys, after = {}, {}   # (map, riding) -> key; {name: key} on the map after this one
    for geo in reversed(maps):
        taken = set(keys.values())
        for num, called in names[geo].items():
            key = next((after[n] for n in sorted(called) if n in after), newest[(geo, num)])
            if key in taken and not called & set(after):
                key = f"{key} (to {last[geo]})"
            keys[(geo, num)] = key
        after = {n: keys[(geo, num)] for num, called in names[geo].items() for n in called}
    for doc in docs:
        for s in doc["seats"]:
            s["key"] = keys[(doc["boundarySet"], s["num"])]


def build_prov_geo(geo, shape_names):
    """The app's copy of a province's ridings: one MultiPolygon per riding, named as the results name it."""
    d = json.loads((GEO / f"{geo}.geojson").read_text())
    merged = {}
    for feat in d["features"]:
        g = feat["geometry"]
        if not g:
            continue
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        n = feat["properties"]["name"]
        merged.setdefault(shape_names.get(riding_id(geo, n), n), []).extend(polys)
    d["features"] = [{"type": "Feature", "properties": {"name": n},
                      "geometry": {"type": "MultiPolygon", "coordinates": polys}} for n, polys in merged.items()]
    return d


# ---------------------------------------------------------------- assembly
def election_doc(eid, jurisdiction, title, year, date, geo, seats):
    fp, won = defaultdict(int), defaultdict(int)
    for s in seats:
        for c in s["candidates"]:
            fp[c["party"]] += c["votes"]
        if s["winner"]:
            won[s["winner"]["party"]] += 1
    total = sum(fp.values())
    seats.sort(key=lambda s: s["name"])
    return {
        "id": eid, "jurisdiction": jurisdiction, "title": title, "year": year, "date": date,
        "boundarySet": geo, "seatCount": len(seats),
        "summary": [{"party": p, "votes": v, "pct": pct(v, total), "seats": won.get(p, 0)}
                    for p, v in sorted(fp.items(), key=lambda kv: -kv[1])],
        "seats": seats,
    }


def build_geo(name, shape_names):
    """The app's copy of a boundary set: one MultiPolygon per riding, named as the results name it."""
    d = json.loads((GEO / f"{name}.geojson").read_text())
    merged = {}
    for feat in d["features"]:
        p = feat["properties"]
        n = shape_names.get(p["num"], p["name"].replace("--", "—"))
        g = feat["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        merged.setdefault(n, []).extend(polys)
    d["features"] = [{"type": "Feature", "properties": {"name": n},
                      "geometry": {"type": "MultiPolygon", "coordinates": polys}}
                     for n, polys in merged.items()]
    return d


INDEX_KEYS = ("id", "jurisdiction", "title", "year", "date", "boundarySet", "seatCount", "source", "sourceURL",
              "provisional", "updated", "counted")


def write(doc, index):
    for s in doc["seats"]:
        s.pop("num", None)
    (OUT / f"{doc['id']}.json").write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
    index.append({k: doc[k] for k in INDEX_KEYS if k in doc})


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # Start clean: only this script's own files (elections and map shapes), never another script's.
    for old in OUT.glob("*.json"):
        if re.fullmatch(r"(elections|geo-\w+|[a-z]+-\d{4})\.json", old.name):
            old.unlink()

    # Riding numbers by name for each boundary set, so 2006 (names only) can be matched to its shapes.
    numbers = defaultdict(dict)
    for eid, year, date, geo, enc in FED_EVENTS:
        numbers[geo].update(geo_index(geo)[1])
        for num, name, *_ in read_table12(year, enc):
            if num is not None:
                numbers[geo][norm(name)] = num
    docs = [build_federal(eid, year, date, geo, enc, numbers[geo]) for eid, year, date, geo, enc in FED_EVENTS]
    add_swings(docs)
    shape_names = name_seats(docs)

    index, out_names = [], {}
    for g in sorted({d["boundarySet"] for d in docs}):
        d = build_geo(g, shape_names[g])
        out_names[g] = {f["properties"]["name"] for f in d["features"]}
        (OUT / f"geo-{g}.json").write_text(json.dumps(d, separators=(",", ":"), ensure_ascii=False))

    # ---- sanity report (before write() drops the riding numbers)
    ok = True
    for doc in docs:
        missing = sorted({s["mapName"] for s in doc["seats"]} - out_names[doc["boundarySet"]])
        nowin = [s["name"] for s in doc["seats"] if not s["winner"]]
        top = ", ".join(f"{x['party']} {x['seats']}" for x in sorted(doc["summary"], key=lambda x: -x["seats"])[:6]
                        if x["seats"])
        print(f"{doc['id']:9} [{doc['boundarySet']:8}] {len(doc['seats']):3} ridings | {top}"
              f" | not on map: {missing or '-'}" + (f" | NO WINNER: {nowin}" if nowin else ""))
        ok &= not nowin and not missing
    # ---- provinces and territories
    for code in PROV_LABELS:
        pdocs = []
        for path in sorted((ROOT / "data-build" / "prov").glob(f"{code}-*.json")):
            doc = build_province(path)
            geo = doc["boundarySet"]
            if geo not in PROV_NO_MAP and not (GEO / f"{geo}.geojson").exists():
                print(f"{path.stem:9} SKIPPED: no boundaries yet (tools/build_geo_prov.sh {geo})")
                continue
            pdocs.append(doc)
        add_swings(pdocs)
        shape_names = name_seats(pdocs)
        link_ridings(pdocs)
        shapes = {}
        for geo in shape_names:
            if geo not in PROV_NO_MAP:
                g = build_prov_geo(geo, shape_names[geo])
                shapes[geo] = {f["properties"]["name"] for f in g["features"]}
                (OUT / f"geo-{geo}.json").write_text(json.dumps(g, separators=(",", ":"), ensure_ascii=False))
        for doc in pdocs:
            geo = doc["boundarySet"]
            missing = sorted({s["mapName"] for s in doc["seats"]} ^ shapes[geo]) if geo in shapes else []
            if geo in PROV_NO_MAP:
                doc["boundarySet"] = ""
            nowin = [s["name"] for s in doc["seats"] if not s["winner"]]
            top = ", ".join(f"{x['party']} {x['seats']}" for x in sorted(doc["summary"], key=lambda x: -x["seats"]) if x["seats"])
            other = sorted({c["partyName"] for s in doc["seats"] for c in s["candidates"] if c["party"] == "OTH"})
            print(f"{doc['id']:9} [{doc['boundarySet'] or 'NO MAP':8}] {len(doc['seats']):3} ridings, {len(shapes.get(geo, []))} shapes | {top}"
                  f" | not matched to the map: {missing or '-'}"
                  + (f" | NO WINNER: {nowin}" if nowin else "") + f"\n          other: {'; '.join(other) or '-'}")
            ok &= not nowin and not missing and len({s["num"] for s in doc["seats"]}) == len(doc["seats"])
        docs += pdocs
    docs.sort(key=lambda d: (ORDER.index(d["jurisdiction"]), d["year"]))
    for doc in docs:
        write(doc, index)
    (OUT / "elections.json").write_text(json.dumps(index, indent=1))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
