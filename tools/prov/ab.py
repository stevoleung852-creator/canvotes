#!/usr/bin/env python3
"""Alberta: 2023 provincial general election (29 May 2023).

Run from the project root:
    python3 -I tools/prov/ab.py

Source: Elections Alberta official results, one "Download as Excel" workbook
per electoral division (87 files):
  https://officialresults.elections.ab.ca/orResultsED.cfm?MODE=exED&ED=NN&EventId=101
Human page: https://officialresults.elections.ab.ca/orResultsPGE.cfm?EventId=101
Raw downloads: data-raw/prov/ab/ORED01.xlsx ... ORED87.xlsx
Output:        data-build/prov/ab-2023.json

Elections Alberta publishes every name in CAPITALS.  Division names are taken
from the boundary file (matched case-insensitively); candidate names are
converted to normal case by smart_case() plus the NAME_FIX table.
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
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "ab")
OUT = os.path.join(ROOT, "data-build", "prov", "ab-2023.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "ab",
                   "alberta-electoral-districts-2017.geojson")

EVENT_ID = 101
N_ED = 87
URL = "https://officialresults.elections.ab.ca/orResultsED.cfm?MODE=exED&ED=%02d&EventId=%d"
HUMAN_URL = "https://officialresults.elections.ab.ca/orResultsPGE.cfm?EventId=101"

# Abbreviation legend from the official results page, in normal case.
PARTIES = {
    "AP": "Alberta Party",
    "APA": "Advantage Party of Alberta",
    "BPA": "The Buffalo Party of Alberta",
    "CP-A": "Communist Party - Alberta",
    "GPA": "Green Party of Alberta",
    "IND": "Independent",
    "LIB": "Alberta Liberal Party",
    "NDP": "Alberta NDP",
    "PAPA": "Pro-Life Alberta Political Association",
    "REF": "Reform Party",
    "SM": "Solidarity Movement of Alberta",
    "TIP": "The Independence Party of Alberta",
    "UCP": "United Conservative Party",
    "WIPA": "Wildrose Independence Party of Alberta",
    "WLC": "Wildrose Loyalty Coalition",
}

# Results name (upper-cased, normalised) -> boundary-file name, for the cases
# where the two differ by more than letter case.  Filled in main() check.
RENAME = {}

# Candidate names where automatic casing is wrong (key = name as published).
# Mixed-case spellings cross-checked against the Wikipedia article
# "2023 Alberta general election" (Elections Alberta has no mixed-case list).
NAME_FIX = {
    "GLENN VAN DIJKEN": "Glenn van Dijken",
    "CHANTELLE DE JONGE": "Chantelle de Jonge",
    "ADRIANA LAGRANGE": "Adriana LaGrange",
    "KEENAN DEMONTIGNY": "Keenan DeMontigny",
    "SHARON MACLISE": "Sharon MacLise",
    "ASHLEY MACDONALD": "Ashley MacDonald",
    "GRANNY MARGARET MACKAY": "Granny Margaret MacKay",
}

def cap_word(w):
    if not w:
        return w
    if w.startswith("(") or w.startswith('"'):
        return w[0] + cap_word(w[1:])
    if "-" in w:
        return "-".join(cap_word(p) for p in w.split("-"))
    if "'" in w:
        a, b = w.split("'", 1)
        return a.capitalize() + "'" + (cap_word(b) if len(a) <= 1 or a.upper() in ("O", "D") else b.lower())
    if re.fullmatch(r"[A-Z]\.", w):
        return w
    if re.fullmatch(r"(?:[A-Z]\.){2,}", w):
        return w
    lw = w.lower()
    if lw.startswith("mc") and len(w) > 3:
        return "Mc" + w[2:].capitalize()
    return w.capitalize()


def smart_case(name):
    if name in NAME_FIX:
        return NAME_FIX[name]
    return " ".join(cap_word(w) for w in name.split())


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


def col_index(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):
        n = n * 26 + ord(ch) - 64
    return n


def read_xlsx(path):
    """Return rows as {col_index: value} dicts for the first sheet."""
    with zipfile.ZipFile(path) as z:
        ss = z.read("xl/sharedStrings.xml").decode("utf-8")
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    strings = [html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)))
               for si in re.findall(r"<si>(.*?)</si>", ss, re.S)]
    rows = []
    for row in re.findall(r"<row[^>]*>(.*?)</row>", sheet, re.S):
        d = {}
        for attrs, val in re.findall(r"<c([^>]*)>(?:<v>(.*?)</v>)?</c>", row, re.S):
            ref = re.search(r'r="([A-Z]+\d+)"', attrs).group(1)
            if val == "":
                continue
            if 't="s"' in attrs:
                val = strings[int(val)]
            d[col_index(ref)] = val
        rows.append(d)
    return rows


def norm(s):
    return re.sub(r"[^A-Z0-9]+", " ", s.upper().replace("&", " AND ")).strip()


def parse_ed(path):
    rows = read_xlsx(path)
    title = rows[0][1]
    m = re.match(r"Official Poll Results - (\d+) -\s+(.*)$", title)
    if not m:
        sys.exit("unexpected title %r in %s" % (title, path))
    ed_name = m.group(2).strip()
    header = rows[1]
    cand_cols = {c: v for c, v in header.items() if "\n" in v}
    total = [r for r in rows if "Total (All Voting Locations)" in r.values()]
    if len(total) != 1:
        sys.exit("no single total row in " + path)
    total = total[0]
    cands = []
    for c in sorted(cand_cols):
        nm, abbr = [p.strip() for p in cand_cols[c].rsplit("\n", 1)]
        if abbr not in PARTIES:
            sys.exit("unknown party %r in %s" % (abbr, path))
        cands.append({
            "name": smart_case(re.sub(r"\s+", " ", nm)),
            "partyName": PARTIES[abbr],
            "votes": int(float(total[c])),
            "elected": False,
        })
    valid_col = [c for c, v in header.items() if v == "Valid Ballots Cast"][0]
    if sum(c["votes"] for c in cands) != int(float(total[valid_col])):
        sys.exit("candidate votes do not sum to valid ballots in " + path)
    return ed_name, cands


def main():
    geo_names = None
    if os.path.exists(GEO):
        with open(GEO, encoding="utf-8") as f:
            geo_names = [ft["properties"]["name"] for ft in json.load(f)["features"]]
    else:
        sys.exit("boundary file missing (needed for normal-case division names): " + GEO)
    by_norm = {norm(n): n for n in geo_names}

    seats, unmatched = [], []
    for ed in range(1, N_ED + 1):
        raw = os.path.join(RAW_DIR, "ORED%02d.xlsx" % ed)
        download(URL % (ed, EVENT_ID), raw)
        ed_name, cands = parse_ed(raw)
        key = norm(ed_name)
        name = RENAME.get(key) or by_norm.get(key)
        if not name:
            unmatched.append(ed_name)
            name = ed_name
        cands.sort(key=lambda c: -c["votes"])
        if len(cands) > 1 and cands[0]["votes"] == cands[1]["votes"]:
            sys.exit("tie in " + ed_name)
        cands[0]["elected"] = True
        seats.append({"name": name, "candidates": cands})
    seats.sort(key=lambda s: s["name"])

    res = {s["name"] for s in seats}
    if unmatched or res != set(geo_names) or len(seats) != N_ED:
        print("NAME MISMATCH results-only:", sorted(unmatched))
        print("NAME MISMATCH boundary-only:", sorted(set(geo_names) - res))
        sys.exit(1)
    print("boundary names: all %d match" % len(res))

    doc = {
        "jurisdiction": "ab",
        "year": 2023,
        "date": "29 May 2023",
        "title": "2023 Alberta Election",
        "source": "Elections Alberta",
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
