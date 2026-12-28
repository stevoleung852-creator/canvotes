#!/usr/bin/env python3
"""Manitoba: 43rd provincial general election (3 Oct 2023).

Run from the project root:
    python3 -I tools/prov/mb.py

Source: Elections Manitoba, Statement of Votes "Summary of Votes Received"
workbook linked from https://www.electionsmanitoba.ca/en/Results/Elections/2023
File: https://www.electionsmanitoba.ca/downloads/43GE%20Summary%20of%20Votes%20Received.xlsx
Raw download: data-raw/prov/mb/43GE-Summary-of-Votes-Received.xlsx
Output:       data-build/prov/mb-2023.json

Candidates are published as "SURNAME, Given"; they are converted to
"Given Surname" with smart casing of the surname (see NAME_FIX for overrides).
"""
import html
import json
import os
import re
import sys
import time
import urllib.request
import zipfile

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "mb")
OUT = os.path.join(ROOT, "data-build", "prov", "mb-2023.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "mb",
                   "manitoba-electoral-districts-2018.geojson")

FILE = "43GE-Summary-of-Votes-Received.xlsx"
URL = "https://www.electionsmanitoba.ca/downloads/43GE%20Summary%20of%20Votes%20Received.xlsx"
HUMAN_URL = "https://www.electionsmanitoba.ca/en/Results/Elections/2023"
EXPECTED_SEATS = 57

# Registered party names as listed by Elections Manitoba.
PARTIES = {
    "PC": "Progressive Conservative Party of Manitoba",  # "The Progressive ..." officially
    "NDP": "New Democratic Party of Manitoba",
    "MLP": "Manitoba Liberal Party",
    "GPM": "Green Party of Manitoba",
    "KP": "Keystone Party",
    "CPC-M": "Communist Party of Canada - Manitoba",
    "Ind.": "Independent",
}

# Results-file division name -> boundary-file name where they differ.
RENAME = {}

# "SURNAME, Given" as published -> display name, where smart casing is wrong.
# Spellings checked against firstName/lastName in Elections Manitoba's own
# results feed (https://results43ge.electionsmanitoba.ca/api/results.json).
NAME_FIX = {
    "DEBATTISTA, Donovan": "Donovan DeBattista",
    "MACINTYRE, Ian": "Ian MacIntyre",
}


def cap_word(w):
    if not w:
        return w
    if "-" in w:
        return "-".join(cap_word(p) for p in w.split("-"))
    if "'" in w or "’" in w:
        q = "'" if "'" in w else "’"
        a, b = w.split(q, 1)
        return a.capitalize() + q + (cap_word(b) if len(a) <= 1 else b.lower())
    if w.lower().startswith("mc") and len(w) > 3:
        return "Mc" + w[2:].capitalize()
    return w.capitalize()


def display_name(pub):
    pub = re.sub(r"\s+", " ", pub).strip()
    if pub in NAME_FIX:
        return NAME_FIX[pub]
    if "," not in pub:
        return pub
    last, first = [p.strip() for p in pub.split(",", 1)]
    if last.upper() == last:
        last = " ".join(cap_word(w) for w in last.split())
    return (first + " " + last).strip()


def download(url, path):
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    if data[:2] != b"PK":
        sys.exit("not an xlsx: " + url)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    time.sleep(1.0)


def read_xlsx(path):
    """Rows of the first sheet as {column letter: value} dicts."""
    with zipfile.ZipFile(path) as z:
        ss = z.read("xl/sharedStrings.xml").decode("utf-8")
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    strings = [html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)))
               for si in re.findall(r"<si>(.*?)</si>", ss, re.S)]
    rows = []
    for row in re.findall(r"<row[^>]*>(.*?)</row>", sheet, re.S):
        d = {}
        for attrs, val in re.findall(
                r"<c([^>]*?)(?:/>|>(?:<f>.*?</f>|<f[^>]*/>)?(?:<v>(.*?)</v>)?</c>)", row, re.S):
            if not val:
                continue
            col = re.search(r'r="([A-Z]+)\d+"', attrs).group(1)
            if 't="s"' in attrs:
                val = strings[int(val)]
            d[col] = val
        rows.append(d)
    return rows


def main():
    raw = os.path.join(RAW_DIR, FILE)
    download(URL, raw)
    rows = read_xlsx(raw)
    if not rows or not rows[0].get("A", "").startswith("Electoral Division"):
        sys.exit("unexpected header row")

    seats, cur = [], None
    for r in rows[1:]:
        if r.get("A"):
            cur = {"name": r["A"].strip(), "candidates": []}
            seats.append(cur)
        cand = (r.get("B") or "").strip()
        if not cand or cand in ("Declined", "Rejected"):
            continue
        party = (r.get("C") or "").strip()
        if not party:
            continue  # footnotes / totals
        if party not in PARTIES:
            sys.exit("unknown party %r for %s" % (party, cand))
        cur["candidates"].append({
            "name": display_name(cand),
            "partyName": PARTIES[party],
            "votes": int(float(r.get("D", "0"))),
            "elected": False,
        })

    for s in seats:
        s["name"] = RENAME.get(s["name"], s["name"])
        c = s["candidates"]
        c.sort(key=lambda x: -x["votes"])
        if len(c) > 1 and c[0]["votes"] == c[1]["votes"]:
            sys.exit("tie in " + s["name"])
        c[0]["elected"] = True
    seats.sort(key=lambda s: s["name"])

    if len(seats) != EXPECTED_SEATS:
        sys.exit("expected %d seats, got %d" % (EXPECTED_SEATS, len(seats)))

    if os.path.exists(GEO):
        with open(GEO, encoding="utf-8") as f:
            geo = {ft["properties"]["name"] for ft in json.load(f)["features"]}
        res = {s["name"] for s in seats}
        if geo != res:
            print("NAME MISMATCH results-only:", sorted(res - geo))
            print("NAME MISMATCH boundary-only:", sorted(geo - res))
            sys.exit(1)
        print("boundary names: all %d match" % len(geo))
    else:
        print("WARNING: boundary file missing, name check skipped:", GEO)

    doc = {
        "jurisdiction": "mb",
        "year": 2023,
        "date": "3 Oct 2023",
        "title": "2023 Manitoba Election",
        "source": "Elections Manitoba",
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
