#!/usr/bin/env python3
"""Nova Scotia - 42nd provincial general election, 26 Nov 2024.

Run from the project root:
    python3 -I tools/prov/ns.py

Source: Elections Nova Scotia's official poll-by-poll workbook
(42PGE_PollbyPoll_AllEDs_TurnOut_FINAL.xlsx), one sheet per electoral
district. Each sheet has a header row with "First SURNAME\\nParty" per
candidate, a "Total" row and an "Elected:" row.

Output: data-build/prov/ns-2024.json
"""
import json
import os
import re
import sys
import time
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "ns")
OUT = os.path.join(ROOT, "data-build", "prov", "ns-2024.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "ns",
                   "nova-scotia-electoral-districts-2019.geojson")

XLSX_URL = ("https://electionsnovascotia.ca/files/GeneralElection_42nd/"
            "42PGE_PollbyPoll_AllEDs_TurnOut_FINAL.xlsx")
XLSX_FILE = os.path.join(RAW_DIR, "42PGE_PollbyPoll_AllEDs_TurnOut_FINAL.xlsx")
# Elections Nova Scotia's site is a single-page app; this is its 42nd-election page.
HUMAN_URL = "https://electionsnovascotia.ca/generalElection_42nd"

EXPECTED_SEATS = 55

# Party labels in the workbook -> registered party name.
PARTIES = {
    "PC Party": "Progressive Conservative Association of Nova Scotia",
    "Liberal": "Nova Scotia Liberal Party",
    "NSNDP": "Nova Scotia New Democratic Party",
    "NDP": "Nova Scotia New Democratic Party",
    "Green Party": "Green Party of Nova Scotia",
    "Independent": "Independent",
}

# Results name -> name used in the boundary file. None needed: Elections Nova
# Scotia writes multi-part names with a plain hyphen ("Cape Breton Centre-Whitney
# Pier"); the boundary file (written by fetch_boundaries_atlantic.py) was renamed
# to that spelling (Represent serves them with an em dash).
RENAME = {}

# Surnames whose capitalisation cannot be derived by rule. The workbook prints
# surnames in capitals; winners get their casing from the "Elected:" line.
SURNAME_CASE = {
    "LEBLANC": "LeBlanc",
    "DEWOLFE": "DeWolfe",
    "DEYOUNG": "DeYoung",
    "D'ENTREMONT": "d'Entremont",
    "VANEXAN": "Vanexan",
}
NOT_MAC = {"MACK", "MACE", "MACEY", "MACHADO", "MACHIN", "MACIAS", "MACKEY", "MACKIE", "MACKLIN"}

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    if not data.startswith(b"PK"):
        sys.exit("download is not an xlsx: " + url)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    time.sleep(1)


def col_index(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_xlsx(path):
    """Return [(sheet name, [ {col index: text} per row ])] using only zipfile + ElementTree."""
    z = zipfile.ZipFile(path)
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(M + "si"):
            shared.append("".join(t.text or "" for t in si.iter(M + "t")))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    sheets = []
    for sh in ET.fromstring(z.read("xl/workbook.xml")).find(M + "sheets"):
        target = rels[sh.get(R + "id")]
        target = target.lstrip("/") if target.startswith("/") else "xl/" + target
        rows = []
        for r in ET.fromstring(z.read(target)).iter(M + "row"):
            row = {}
            for c in r.findall(M + "c"):
                v, t = c.find(M + "v"), c.get("t")
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(M + "t"))
                elif v is None:
                    continue
                elif t == "s":
                    val = shared[int(v.text)]
                else:
                    val = v.text
                row[col_index(c.get("r"))] = val
            rows.append(row)
        sheets.append((sh.get("name"), rows))
    return sheets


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


def normal_case(name):
    """'John David MACISAAC' -> 'John David MacIsaac' (only all-capital words are changed)."""
    words = []
    for w in name.split():
        if len(w) > 1 and w.upper() == w and re.search(r"[A-ZÀ-Þ]{2}", w):
            w = SURNAME_CASE.get(w) or "-".join(case_part(p) for p in w.split("-"))
        words.append(w)
    return " ".join(words)


def parse_sheet(name, rows):
    title = next(v for v in rows[0].values() if v.strip())
    m = re.match(r"\s*(\d+)\s*-\s*(.+?)\s*$", title)
    if not m:
        sys.exit("%s: cannot read district title %r" % (name, title))
    district = re.sub(r"\s+", " ", m.group(2))
    header = next(r for r in rows if str(r.get(0, "")).strip() == "Poll")
    total = [r for r in rows if str(r.get(1, "")).strip() == "Total"]
    elected = [v for r in rows for k, v in r.items()
               if str(r.get(1, "")).strip().startswith("Elected") and k == 2]
    if len(total) != 1 or len(elected) != 1:
        sys.exit("%s: expected one Total row and one Elected row" % name)
    em = re.match(r"\s*(.+?)\s*\(([^)]+)\)\s*$", elected[0])
    el_name, el_party = em.group(1), PARTIES[em.group(2).strip()]
    cands = []
    for col in sorted(header):
        label = header[col]
        if col < 4 or "Ballots" in label:
            continue
        person, party = [x.strip() for x in label.split("\n")]
        cands.append({"name": normal_case(re.sub(r"\s+", " ", person)),
                      "partyName": PARTIES[party],
                      "votes": int(total[0][col]), "elected": False})
    hits = [c for c in cands if c["name"].lower() == el_name.lower() and c["partyName"] == el_party]
    if len(hits) == 1:
        hits[0]["name"] = el_name  # the Elected line carries the agency's own mixed-case spelling
    else:
        # Given names differ between the header and the Elected line (e.g. a nickname):
        # match on party + surname and keep the header's name with the Elected line's surname casing.
        surname = el_name.split()[-1]
        hits = [c for c in cands if c["partyName"] == el_party
                and c["name"].split()[-1].lower() == surname.lower()]
        if len(hits) == 1:
            print("note: %s: elected line says %r, candidate header says %r - using %r"
                  % (district, el_name, hits[0]["name"], el_name))
            hits[0]["name"] = el_name
        else:
            # Surname spelled differently in the two places (a typo in the workbook):
            # accept only if that party has exactly one candidate and they topped the poll,
            # and keep the spelling from the candidate header (the ballot name).
            hits = [c for c in cands if c["partyName"] == el_party]
            if len(hits) != 1 or hits[0]["votes"] != max(c["votes"] for c in cands):
                sys.exit("%s: elected %r not matched to a candidate" % (name, elected[0]))
            print("note: %s: elected line says %r, candidate header says %r - using the header spelling"
                  % (district, el_name, hits[0]["name"]))
    hits[0]["elected"] = True
    cands.sort(key=lambda c: -c["votes"])
    return {"name": RENAME.get(district, district), "candidates": cands}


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
    download(XLSX_URL, XLSX_FILE)
    seats = [parse_sheet(n, rows) for n, rows in read_xlsx(XLSX_FILE)]
    doc = {
        "jurisdiction": "ns", "year": 2024, "date": "26 Nov 2024",
        "title": "2024 Nova Scotia Election",
        "source": "Elections Nova Scotia",
        "sourceURL": HUMAN_URL,
        "final": True,
        "seats": seats,
    }
    ok = check(seats)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    won, votes = Counter(), Counter()
    for s in seats:
        for c in s["candidates"]:
            votes[c["partyName"]] += c["votes"]
            won[c["partyName"]] += c["elected"]
    print("wrote", OUT, "-", len(seats), "seats,", sum(len(s["candidates"]) for s in seats), "candidates")
    for p in sorted(votes, key=lambda p: (-won[p], -votes[p])):
        print("  %-52s seats %2d  votes %7d" % (p, won[p], votes[p]))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
