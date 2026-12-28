#!/usr/bin/env python3
"""Earlier general elections since 2005 in British Columbia, Alberta, Saskatchewan and Manitoba.

Run from the project root (needs the boundary files: run fetch_boundaries_west.py first):
    python3 -I tools/prov/west_history.py            # all four provinces
    python3 -I tools/prov/west_history.py ab mb      # some of them

Every figure is the elections agency's own, by riding and candidate; the latest election of each province has its
own script (bc.py, ab.py, sk.py, mb.py). Downloads are kept in data-raw/prov/<code>/; output goes to
data-build/prov/<code>-<year>.json in the same shape as the other provinces.

  BC  Elections BC open data, dataset "Provincial voting results" (catalogue.data.gov.bc.ca): votes by voting area
      for 2005-2020, by voting place for 2024. Rows with VOTE_CATEGORY "Valid" are summed by riding.
  AB  Elections Alberta official results, one "Download as Excel" workbook per electoral division.
  SK  2007: Statement of Votes, a scanned PDF, typed out in tools/data/sk-2007-statement-of-votes.csv and checked
      against the party totals the same report prints. 2011, 2016 and 2020: Elections Saskatchewan's poll-by-poll files.
  MB  Elections Manitoba, "Summary of Votes Received" workbooks.

Before a file is written its ridings, candidates' votes, seats and party totals are compared with the totals the
agency published (PUBLISHED below). Any difference stops the script and leaves the earlier output in place.
"""
import collections
import csv
import html
import io
import json
import os
import re
import struct
import sys
import time
import urllib.request
import zipfile

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(ROOT, "data-raw", "prov")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov")
OUT = os.path.join(ROOT, "data-build", "prov")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ab  # noqa: E402  (its .xlsx reader and name-casing rules)

# ---------------------------------------------------------------- what the agencies published
# election -> (polling day, ridings, {party as the agency codes it: (votes, seats)}, where that table is).
# "*" is the agency's total of valid votes.
PUBLISHED = {
    "bc-2005": ("17 May 2005", 79, {"BC Liberal Party": (807118, 46), "BC NDP": (731783, 33), "BC Green Party": (161849, 0),
                                    "BC Marijuana Party": (11449, 0), "*": (1762343, 79)},
                "https://elections.bc.ca/docs/rpt/2005-Errata.pdf"),
    "bc-2009": ("12 May 2009", 85, {"BC Liberal Party": (751661, 49), "BC NDP": (691564, 35), "BC Green Party": (134616, 0),
                                    "Conservative": (34451, 0), "Independent": (17253, 1), "*": (1640542, 85)},
                "https://elections.bc.ca/docs/rpt/2009GE/2009-GE-SOV.pdf"),
    "bc-2013": ("14 May 2013", 85, {"BC Liberal Party": (795274, 49), "BC NDP": (715855, 34), "BC Green Party": (146685, 1),
                                    "Conservative": (85637, 0), "Independent": (42559, 1), "Libertarian": (2050, 0),
                                    "BC First": (1275, 0), "*": (1802149, 85)},
                "https://elections.bc.ca/docs/rpt/2013GE/2013-GE-SOV.pdf"),
    "bc-2017": ("9 May 2017", 87, {"BC Liberal Party": (797194, 43), "BC NDP": (795527, 41), "BC Green Party": (332331, 3),
                                   "Conservative": (10421, 0), "Christian Heritage Party of B.C.": (3398, 0),
                                   "Libertarian": (7743, 0), "Independent": (20971, 0), "*": (1974712, 87)},
                "https://elections.bc.ca/docs/rpt/2017-General-Election-Report.pdf"),
    "bc-2020": ("24 Oct 2020", 87, {"BC NDP": (898384, 57), "BC Liberal Party": (636148, 28), "BC Green Party": (284151, 2),
                                    "Conservative": (35902, 0), "*": (1883632, 87)},
                "https://elections.bc.ca/docs/rpt/2020-provincial-general-election-report.pdf"),
    "bc-2024": ("19 Oct 2024", 93, {"BC NDP": (944579, 47), "Conservative Party": (911153, 44), "BC Green Party": (173377, 2),
                                    "Christian Heritage Party of B.C.": (365, 0), "Communist Party of BC": (639, 0),
                                    "Freedom Party of BC": (1267, 0), "Independent": (47117, 0), "Libertarian": (1380, 0),
                                    "": (25464, 0), "*": (2105341, 93)},
                "https://elections.bc.ca/docs/rpt/statement-of-votes-2024-provincial-election.pdf"),
    # The 2008 page's own row of seats says 71 for the PCs (82 in all), but its 83 division files, whose votes add up
    # to the totals below exactly, have the PCs first in 72.
    "ab-2008": ("3 Mar 2008", 83, {"PC": (501063, 72), "LIB": (251158, 9), "NDP": (80578, 2), "WRP": (64407, 0),
                                   "AG": (43222, 0), "IND": (7635, 0), "SC": (2043, 0), "SPA": (119, 0), "CP-A": (96, 0),
                                   "AP": (42, 0)},
                "https://officialresults.elections.ab.ca/orResultsPGE.cfm?EventId=12"),
    "ab-2012": ("23 Apr 2012", 87, {"PC": (567312, 61), "WAP": (442325, 17), "LIB": (127626, 5), "NDP": (127074, 4)},
                "https://officialresults.elections.ab.ca/orResultsPGE.cfm?EventId=21"),
    "ab-2015": ("5 May 2015", 87, {"NDP": (604518, 54), "WRP": (360511, 21), "PC": (413610, 10), "LIB": (62153, 1),
                                   "AP": (33221, 1)},
                "https://officialresults.elections.ab.ca/orResultsPGE.cfm?EventId=31"),
    "ab-2019": ("16 Apr 2019", 87, {"UCP": (1040563, 63), "NDP": (619921, 24), "AP": (172203, 0), "LIB": (18544, 0),
                                    "AIP": (13531, 0), "FCP": (9945, 0), "IND": (7740, 0), "GPA": (7682, 0),
                                    "AAP": (5618, 0), "CP-A": (302, 0), "PC": (297, 0), "REF": (79, 0), "PAPA": (60, 0),
                                    "WRP": (57, 0)},
                "https://officialresults.elections.ab.ca/orResultsPGE.cfm?EventId=60"),
    "sk-2007": ("7 Nov 2007", 58, {"SP": (230671, 38), "NDP": (168704, 20), "L": (42585, 0), "GP": (9128, 0),
                                   "PC": (832, 0), "WIP": (572, 0), "SKMP": (517, 0), "*": (453009, 58)},
                "https://cdn.elections.sk.ca/upload/26th-GE-Statement-of-Votes-Volume-1.pdf"),
    # Chapter 10 of the 2016 Statement of Votes prints the 2011 totals too.
    "sk-2011": ("7 Nov 2011", 58, {"SP": (258598, 49), "NDP": (128673, 9), "GP": (11561, 0), "LIB": (2237, 0),
                                   "PC": (1315, 0), "WIP": (58, 0), "IND": (44, 0), "*": (402486, 58)},
                "https://cdn.elections.sk.ca/reports/2016%20Statement%20of%20Votes%20Volume%201.pdf"),
    "sk-2016": ("4 Apr 2016", 61, {"SP": (270776, 51), "NDP": (131137, 10), "LIB": (15568, 0), "GP": (7967, 0),
                                   "PC": (5571, 0), "IND": (1693, 0), "WIP": (318, 0), "*": (433030, 61)},
                "https://cdn.elections.sk.ca/reports/2016%20Statement%20of%20Votes%20Volume%201.pdf"),
    "sk-2020": ("26 Oct 2020", 61, {"SP": (269996, 48), "NDP": (140576, 13), "BP": (11298, 0), "SGP": (10031, 0),
                                    "PC": (8404, 0), "IND": (1076, 0), "LIB": (355, 0), "*": (441736, 61)},
                "https://cdn.elections.sk.ca/upload/2020-Statement-of-Votes-Volume-1-web-viewing.pdf"),
    "mb-2007": ("22 May 2007", 57, {"NDP": (200834, 36), "PC": (158511, 19), "Lib.": (51857, 2), "GPM": (5586, 0),
                                    "Ind.": (1235, 0), "CPC-M": (367, 0)},
                "https://www.electionsmanitoba.ca/downloads/Summary_of_Results_GE2007.xls"),
    "mb-2011": ("4 Oct 2011", 57, {"NDP": (199069, 37), "PC Manitoba": (188535, 19), "Liberal": (32418, 1),
                                   "The Manitoba Greens": (10886, 0), "Ind.": (215, 0), "CPC-M": (179, 0)},
                "https://www.electionsmanitoba.ca/downloads/Summary_of_Results_GE2011.xls"),
    # PDF_Summary_GE2016.pdf. (Summary_of_Results_GE2016.xls differs in Dawson Trail and Tuxedo, where it has columns
    # out of place. The PDF adds up to 232,115 for the PCs, as below; some copies elsewhere say 232,215.)
    "mb-2016": ("19 Apr 2016", 57, {"PC": (232115, 40), "NDP": (112748, 14), "Lib.": (62973, 3), "GPM": (22188, 0),
                                    "MP": (4887, 0), "Ind.": (2032, 0), "CPC-M": (305, 0)},
                "https://www.electionsmanitoba.ca/downloads/PDF_Summary_GE2016.pdf"),
    "mb-2019": ("10 Sep 2019", 57, {"PC": (222569, 36), "NDP": (150016, 18), "Lib.": (69497, 3), "GPM": (30295, 0),
                                    "MBFWD": (1339, 0), "Ind.": (854, 0), "MF": (647, 0), "CPC-M": (214, 0)},
                "https://www.electionsmanitoba.ca/downloads/Summary_of_Results_GE2019.xls"),
}

# ---------------------------------------------------------------- party names
# What the agency prints -> the party name the app shows. BC's labels are already names; these are the exceptions.
PARTY_NAMES = {
    "bc": {"": "No affiliation", "Conservative": "BC Conservative Party", "MDM": "Moderates",
           "4BC": "4BC"},
    "ab": {**ab.PARTIES, "PC": "Progressive Conservative Association of Alberta", "AG": "Green Party of Alberta",
           "SC": "Alberta Social Credit Party", "SPA": "Separation Party of Alberta", "WRP": "Wildrose Party",
           "WAP": "Wildrose Party", "EPA": "Evergreen Party of Alberta", "AFP": "Alberta First",
           "AAP": "Alberta Advantage Party", "AIP": "Alberta Independence Party", "FCP": "Freedom Conservative Party",
           "CP-A": "Communist Party - Alberta"},
    "sk": {"SP": "Saskatchewan Party", "NDP": "Saskatchewan NDP", "L": "Saskatchewan Liberal Party",
           "LIB": "Saskatchewan Liberal Party", "GP": "Saskatchewan Green Party", "SGP": "Saskatchewan Green Party",
           "PC": "Progressive Conservative Party of Saskatchewan", "WIP": "Western Independence Party of Saskatchewan",
           "SKMP": "Saskatchewan Marijuana Party", "BP": "Buffalo Party of Saskatchewan", "IND": "Independent"},
    "mb": {"NDP": "New Democratic Party of Manitoba", "PC": "Progressive Conservative Party of Manitoba",
           "PC Manitoba": "Progressive Conservative Party of Manitoba", "Lib.": "Manitoba Liberal Party",
           "Liberal": "Manitoba Liberal Party", "GPM": "Green Party of Manitoba",
           "The Manitoba Greens": "Green Party of Manitoba", "CPC-M": "Communist Party of Canada - Manitoba",
           "MP": "Manitoba Party", "MF": "Manitoba First", "MBFWD": "Manitoba Forward", "Ind.": "Independent"},
}
PARTY_NAMES_YEAR = {("ab-2008", "WRP"): "Wildrose Alliance Party"}

# Riding names that differ from the boundary file (or, for Manitoba 2007, the agency's later spelling) by more than
# letter case and punctuation.
RIDING_FIX = {"La Verendrye": "La Vérendrye", "Lac Du Bonnet": "Lac du Bonnet", "Portage La Prairie": "Portage la Prairie"}

# Candidates' names that come out wrong, as {name after the casing rules: right spelling}. Alberta prints every name in
# capitals, so these spellings are from that election's Wikipedia article; the others are slips in the agency's file.
NAME_FIX = {
    "Alana Delong": "Alana DeLong", "Alana S Delong": "Alana S DeLong", "Barb De Groot": "Barb de Groot",
    "Brian Macphee": "Brian MacPhee", "Chris Labossiere": "Chris LaBossiere", "Corey Macfadden": "Corey MacFadden",
    "Allen Maclennan": "Allen MacLennan", "Cw Alexander": "CW Alexander", "Dan Macaulay": "Dan MacAulay",
    "Don Macintyre": "Don MacIntyre", "Fanie Van Heerden": "Fanie van Heerden", "George Vanderburg": "George VanderBurg",
    "Graham Mackenzie": "Graham MacKenzie", "Hugh Macdonald": "Hugh MacDonald", "Lynn Macwilliam": "Lynn MacWilliam",
    "Mark Macgillivray": "Mark MacGillivray", "Meagen Lafave": "Meagen LaFave", "Mike Van Velzen": "Mike van Velzen",
    "Peter De Jonk": "Peter de Jonk", "Ricardo De Menezes": "Ricardo de Menezes", "Robin Mackintosh": "Robin MacKintosh",
    "Terry Devries": "Terry DeVries", "Tim Stock - Bateman": "Tim Stock-Bateman",
    "Marilyn Assheton - Smith": "Marilyn Assheton-Smith",
    "Brenda Mcknight": "Brenda McKnight", "Cathy. Sproule": "Cathy Sproule", "Chad WM. Crozier": "Chad Wm. Crozier",
    "Clay Debray": "Clay DeBray", "Debbie D. Mcgraw": "Debbie D. McGraw", "Don Jeworksi": "Don Jeworski",
    "Kathryn Mcdonald": "Kathryn McDonald", "Duck (don) Paterson": "Duck (Don) Paterson",
    "Kelly de GROOT": "Kelly de Groot", "Len J. IsLeifson": "Len J. Isleifson", "Margaret vonlau": "Margaret von Lau",
}


# ---------------------------------------------------------------- helpers
def fail(*msg):
    print("CHECK FAILED:", *msg)
    sys.exit(1)


def download(url, path, magic=None):
    path = os.path.join(RAW, path)
    if os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    print("downloading", url)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    if magic and not data.startswith(magic):
        fail("unexpected file type from", url)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    time.sleep(1.0)
    return path


def norm(s):
    return ab.norm(s.replace("—", "-").replace("’", "'"))


def number(v):
    """"4,147\\n52.0%", "243.0" and 4147.0 -> whole votes."""
    if not isinstance(v, str):
        v = str(v or 0)
    x = float(v.split("\n")[0].replace(",", "").strip() or 0)
    if x != int(x):
        fail("not a whole number of votes:", v)
    return int(x)


def riding_names(boundary_set):
    """{normalised name: name} from a boundary file, for agencies that print riding names in capitals."""
    with open(os.path.join(GEO, boundary_set[:2], boundary_set + ".geojson"), encoding="utf-8") as f:
        return {norm(ft["properties"]["name"]): ft["properties"]["name"] for ft in json.load(f)["features"]}


# ---------------------------------------------------------------- .xls and .xlsx readers (standard library only)
def _ole_workbook(d):
    """The "Workbook" stream of an OLE2 compound file (.xls)."""
    ss = 1 << struct.unpack_from("<H", d, 30)[0]
    mini = 1 << struct.unpack_from("<H", d, 32)[0]
    first_dir = struct.unpack_from("<I", d, 48)[0]
    cutoff, minifat0, _, difat, n_difat = struct.unpack_from("<5I", d, 56)
    end = 0xFFFFFFFC

    def sector(n):
        return d[512 + n * ss:512 + (n + 1) * ss]

    table = list(struct.unpack_from("<109I", d, 76))
    while n_difat and difat < end:
        x = struct.unpack("<%dI" % (ss // 4), sector(difat))
        table += x[:-1]
        difat, n_difat = x[-1], n_difat - 1
    fat = []
    for s in table:
        if s < end:
            fat += struct.unpack("<%dI" % (ss // 4), sector(s))

    def chain(s):
        out = b""
        while s < end:
            out += sector(s)
            s = fat[s]
        return out

    entries, dirs = {}, chain(first_dir)
    for i in range(0, len(dirs), 128):
        e = dirs[i:i + 128]
        n = struct.unpack_from("<H", e, 64)[0]
        if n:
            entries[e[:n - 2].decode("utf-16le")] = (e[66],) + struct.unpack_from("<II", e, 116)
    _, start, size = entries.get("Workbook") or entries["Book"]
    if size >= cutoff:
        return chain(start)[:size]
    small = chain(next(v for v in entries.values() if v[0] == 5)[1])
    x = chain(minifat0)
    minifat = struct.unpack("<%dI" % (len(x) // 4), x)
    out = b""
    while start < end:
        out += small[start * mini:(start + 1) * mini]
        start = minifat[start]
    return out[:size]


def _rk(v):
    x = float(struct.unpack("<i", struct.pack("<I", v))[0] >> 2) if v & 2 else \
        struct.unpack("<d", b"\0\0\0\0" + struct.pack("<I", v & 0xFFFFFFFC))[0]
    return x / 100 if v & 1 else x


def read_xls(data):
    """[(sheet name, [row as {column number: value}])] from Excel 97-2003 (BIFF8) bytes."""
    b = _ole_workbook(data)
    recs, i = [], 0
    while i + 4 <= len(b):
        t, n = struct.unpack_from("<HH", b, i)
        if t == 0 and n == 0:
            break
        recs.append((i, t, b[i + 4:i + 4 + n]))
        i += 4 + n
    strings, sheets = [], []
    for k, (_, t, r) in enumerate(recs):
        if t == 0x85:
            pos, _, _, ln, wide = struct.unpack_from("<IBBBB", r)
            sheets.append((pos, r[8:8 + ln * (1 + (wide & 1))].decode("utf-16le" if wide & 1 else "latin-1")))
        elif t == 0xFC:   # shared strings, continued over the records that follow
            parts, j = [r], k + 1
            while recs[j][1] == 0x3C:
                parts.append(recs[j][2])
                j += 1
            p, q = 0, 8
            for _ in range(struct.unpack_from("<I", r, 4)[0]):
                if q >= len(parts[p]):
                    p, q = p + 1, 0
                ln, flags = struct.unpack_from("<HB", parts[p], q)
                q += 3
                rich = ext = 0
                if flags & 8:
                    rich = struct.unpack_from("<H", parts[p], q)[0]
                    q += 2
                if flags & 4:
                    ext = struct.unpack_from("<I", parts[p], q)[0]
                    q += 4
                s, wide = "", flags & 1
                while ln:
                    if q >= len(parts[p]):
                        p += 1
                        wide, q = parts[p][0] & 1, 1
                    m = min(ln, (len(parts[p]) - q) // (1 + wide))
                    s += parts[p][q:q + m * (1 + wide)].decode("utf-16le" if wide else "latin-1")
                    q += m * (1 + wide)
                    ln -= m
                skip = rich * 4 + ext
                while skip:
                    if q >= len(parts[p]):
                        p, q = p + 1, 0
                    m = min(skip, len(parts[p]) - q)
                    q += m
                    skip -= m
                strings.append(s)
    out = []
    for pos, name in sheets:
        rows, depth = {}, 0
        k = next(i for i, rec in enumerate(recs) if rec[0] == pos) + 1
        while True:
            _, t, r = recs[k]
            k += 1
            if t == 0x809:
                depth += 1
            elif t == 0x0A:
                if not depth:
                    break
                depth -= 1
            elif depth:
                pass
            elif t in (0xFD, 0x203, 0x27E, 0xBD, 0x06):
                row, col = struct.unpack_from("<HH", r)
                cells = rows.setdefault(row, {})
                if t == 0xFD:
                    cells[col] = strings[struct.unpack_from("<I", r, 6)[0]]
                elif t == 0x203:
                    cells[col] = struct.unpack_from("<d", r, 6)[0]
                elif t == 0x27E:
                    cells[col] = _rk(struct.unpack_from("<I", r, 6)[0])
                elif t == 0xBD:
                    for j in range((len(r) - 6) // 6):
                        cells[col + j] = _rk(struct.unpack_from("<I", r, 6 + j * 6)[0])
                elif r[12:14] != b"\xff\xff":
                    cells[col] = struct.unpack_from("<d", r, 6)[0]
        out.append((name, [rows[x] for x in sorted(rows)]))
    return out


def read_xlsx(data):
    """[(sheet name, [row as {column number: value}])] from .xlsx bytes; every value is text."""
    z = zipfile.ZipFile(io.BytesIO(data))
    strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        ss = z.read("xl/sharedStrings.xml").decode("utf-8")
        strings = [html.unescape("".join(re.findall(r"<t[^>]*>(.*?)</t>", si, re.S)))
                   for si in re.findall(r"<si>(.*?)</si>", ss, re.S)]
    rels = {}
    for tag in re.findall(r"<Relationship [^>]*>", z.read("xl/_rels/workbook.xml.rels").decode("utf-8")):
        rels[re.search(r'Id="([^"]+)"', tag).group(1)] = re.search(r'Target="([^"]+)"', tag).group(1)
    out = []
    for tag in re.findall(r"<sheet [^>]*>", z.read("xl/workbook.xml").decode("utf-8")):
        target = rels[re.search(r'r:id="([^"]+)"', tag).group(1)].lstrip("/")
        xml = z.read(target if target.startswith("xl/") else "xl/" + target).decode("utf-8")
        rows = []
        for row in re.findall(r"<row[^>]*>(.*?)</row>", xml, re.S):
            cells = {}
            for attrs, body in re.findall(r"<c ([^>]*?)(?:/>|>(.*?)</c>)", row, re.S):
                v = re.search(r"<v>(.*?)</v>", body, re.S)
                if v:
                    v = html.unescape(v.group(1))
                    cells[ab.col_index(re.search(r'r="([A-Z]+)\d+"', attrs).group(1)) - 1] = \
                        strings[int(v)] if 't="s"' in attrs else v
            rows.append(cells)
        out.append((html.unescape(re.search(r'name="([^"]+)"', tag).group(1)), rows))
    return out


def read_book(path):
    with open(path, "rb") as f:
        data = f.read()
    return read_xlsx(data) if data[:2] == b"PK" else read_xls(data)


# ---------------------------------------------------------------- one reader per province
# Each yields {riding: [(candidate, party as the agency codes it, votes, agency's winner flag or None)]}.
BC_BASE = ("https://catalogue.data.gov.bc.ca/dataset/44914a35-de9a-4830-ac48-870001ef8935/resource/"
           "%s/download/provincial_voting_results_by_%s.csv")
BC_FILES = {"va": ("fb40239e-b718-4a79-b18f-7a62139d9792", "cp1252"),             # voting areas, 2005-2020
            "voting_place": ("4e7be8e3-0805-4f39-87f3-47c4c29e262d", "utf-8")}    # voting places, 2024
# The file leaves his affiliation blank; the 2017 report lists him as an independent and counts him in their total.
BC_AFFILIATION = {(2017, "Nelson-Creston", "O'Leary, Jesse"): "Independent"}
_bc = {}


def bc_results(year):
    kind = "voting_place" if year >= 2024 else "va"
    if kind not in _bc:
        rid, enc = BC_FILES[kind]
        path = download(BC_BASE % (rid, kind), "bc/provincial_voting_results_by_%s.csv" % kind, b"\xef\xbb\xbf")
        with open(path, "rb") as f:
            text = f.read()[3:].decode(enc)   # both files start with a UTF-8 mark; the first one's text is Windows-1252
        votes, won = collections.defaultdict(collections.Counter), {}
        for r in csv.DictReader(io.StringIO(text, newline="")):
            if "General" in r["EVENT_NAME"] and r["VOTE_CATEGORY"] == "Valid":
                k = (int(r["EVENT_YEAR"]), r["ED_NAME"])
                c = (r["CANDIDATE"], r["AFFILIATION"].strip())
                votes[k][c] += int(r["VOTES_CONSIDERED"])
                won[k, c] = r["ELECTED"].strip().upper().startswith("Y")
        _bc[kind] = votes, won
    votes, won = _bc[kind]
    out = {}
    for (y, ed), cands in votes.items():
        if y == year:
            out[ed] = []
            for (nm, party), v in cands.items():
                last, first = nm.split(",", 1)
                out[ed].append((first.strip() + " " + last.strip(), BC_AFFILIATION.get((y, ed, nm), party), v,
                                won[(y, ed), (nm, party)]))
    return out


AB_EVENTS = {2008: (12, "ab2003"), 2012: (21, "ab2010"), 2015: (31, "ab2010"),
             2019: (60, "alberta-electoral-districts-2017")}
AB_RENAMED = {"alberta-electoral-districts-2017": {"CALGARY MCCALL": "Calgary-McCall"}}   # Calgary-Bhullar-McCall since


def ab_results(year):
    event, geo = AB_EVENTS[year]
    path = os.path.join(GEO, "ab", geo + ".geojson")
    with open(path, encoding="utf-8") as f:
        names = {norm(ft["properties"]["name"]): ft["properties"]["name"] for ft in json.load(f)["features"]}
    names.update(AB_RENAMED.get(geo, {}))
    out = {}
    for ed in range(1, PUBLISHED["ab-%d" % year][1] + 1):
        p = download(ab.URL % (ed, event), "ab/%d/ED%02d.xlsx" % (year, ed), b"PK")
        rows = ab.read_xlsx(p)
        title = re.match(r"Official Poll Results - (\d+) -\s+(.*)$", rows[0][1])
        if not title or int(title.group(1)) != ed:
            fail("unexpected title in", p)
        riding = names.get(norm(title.group(2)))
        if not riding:
            fail("no boundary for", title.group(2), year)
        # One total row, printed above and below the polls; 2019 adds part-totals, so take "All Polls" there.
        totals = [r for r in rows if re.match(r"Total\s*(Vote|Valid|\(All Polls\))", str(r.get(min(r, default=0), "")))]
        if not totals or any(t != totals[0] for t in totals):
            fail("total rows disagree in", p)
        out[riding] = []
        for col, head in sorted(rows[1].items()):
            m = re.match(r"(.+)\n([A-Z]+(?:-[A-Z])?)$", head.strip(), re.S)
            if m and m.group(2) in PARTY_NAMES["ab"]:
                nm = ab.smart_case(re.sub(r"\s+", " ", m.group(1)).strip())
                if number(totals[0][col]):   # six people who withdrew are still listed, with no votes in any poll
                    out[riding].append((nm, m.group(2), number(totals[0][col]), None))
    return out


SK_FILES = {2011: "https://cdn.elections.sk.ca/upload/statementofvotes-2011-pollresults.xlsx",
            2016: "https://cdn.elections.sk.ca/reports/2016%20GE%20Poll%20by%20Poll%20Results.csv",
            2020: "https://cdn.elections.sk.ca/upload/2020-GE-POLL-BY-POLL-RESULTS-v2.0.csv"}
SK_SHEETS = {"Sasktoon Nutana": "Saskatoon Nutana", "Saskatoon Silver Spring": "Saskatoon Silver Springs"}
# The 2016 file leaves these four names out; they are in the 2016 Statement of Votes, chapter 5.
SK_2016_WIP = {"Canora-Pelly": "David Sawkiw", "Kelvington-Wadena": "Walter Hrappsted",
               "Last Mountain-Touchwood": "Frank J. Serfas", "Martensville-Warman": "Pamela Spencer"}


def sk_results(year):
    names = riding_names("sk2002" if year < 2016 else "sk2012")
    out = collections.OrderedDict()
    if year == 2007:
        with open(os.path.join(ROOT, "tools", "data", "sk-2007-statement-of-votes.csv"), encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out.setdefault(names[norm(r["constituency"])], []).append(
                    (r["candidate"], r["party"], int(r["votes"]), None))
        return out
    path = download(SK_FILES[year], "sk/" + SK_FILES[year].split("/")[-1].replace("%20", "-"))
    if year == 2011:
        codes = set(PARTY_NAMES["sk"])
        for sheet, rows in read_book(path):
            head = next(i for i, r in enumerate(rows) if 0 not in r and r.get(4) in codes)
            cols = [c for c in sorted(rows[head]) if c >= 4 and rows[head][c] in codes]
            polls = []
            for r in rows[head + 1:]:
                if str(r.get(1, "")).strip().lower() == "totals" or str(r.get(2, "")).strip().lower() == "totals":
                    break
                polls.append(r)
            else:
                fail("no totals row in", sheet)
            riding = names[norm(SK_SHEETS.get(sheet.strip(), sheet))]
            out[riding] = []
            for c in cols:
                v = number(r.get(c, 0))
                if v != sum(number(p.get(c, 0)) for p in polls if re.fullmatch(r"[\d.,]+", str(p.get(c, "")))):
                    fail("polls don't add up in", sheet)
                out[riding].append((rows[head - 1][c], rows[head][c], v, None))
        return out
    with open(path, encoding="cp1252" if year == 2016 else "utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    suffix = "Candidate" if year == 2016 else " Candidate"
    parties = [h[:-len(suffix)] for h in rows[0] if h.endswith(suffix) and h != suffix]
    tally = collections.OrderedDict()
    for r in rows:
        t = tally.setdefault(names[norm(r["ConstituencyName" if year == 2016 else "Constituency"])], {})
        for p in parties:
            nm = r[p + suffix].strip()
            v = number(r[p])
            if nm or v:
                t.setdefault((p, nm), 0)
                t[p, nm] += v
    for riding, t in tally.items():
        out[riding] = [(nm or (SK_2016_WIP[riding] if p == "WIP" else fail("no name", riding, p)), p, v, None)
                       for (p, nm), v in t.items()]
    return out


MB_FILES = {2007: 39, 2011: 40, 2016: 41, 2019: 42}


def mb_results(year):
    n = MB_FILES[year]
    book = read_book(download("https://www.electionsmanitoba.ca/downloads/%dGE%%20Summary%%20of%%20Votes%%20Received.xls" % n,
                              "mb/%dGE-Summary-of-Votes-Received.xls" % n))
    rows = next((r for name, r in book if name.lower() == "summary of votes received"), book[0][1])
    out, riding = collections.OrderedDict(), None
    for r in rows[1:]:
        if isinstance(r.get(0), str) and r[0].strip():
            riding = re.split(r" / |\n", r[0].strip())[0].strip()   # "English / French" or on two lines
        if not isinstance(r.get(1), str) or not isinstance(r.get(2), str):
            continue
        nm = re.sub(r"\s+", " ", r[1]).strip()
        if "," in nm:
            last, first = [x.strip() for x in nm.split(",", 1)]
            nm = first + " " + (ab.smart_case(last) if last.isupper() or re.fullmatch(r"(Mc|Mac)?[A-Z' -]+", last) else last)
        out.setdefault(riding, []).append((nm, r[2].split(" / ")[0].strip(), number(r.get(3, 0)), None))
    return out


# ---------------------------------------------------------------- checks and output
SOURCES = {
    "bc": ("Elections BC", "https://catalogue.data.gov.bc.ca/dataset/44914a35-de9a-4830-ac48-870001ef8935"),
    "ab": ("Elections Alberta", None),   # the results page of that election, from PUBLISHED
    "sk": ("Elections Saskatchewan", "https://www.elections.sk.ca/reports-data/election-results/"),
    "mb": ("Elections Manitoba", "https://www.electionsmanitoba.ca/en/Results/Elections/%d"),
}
# Shown on the riding's page. Source: Wikipedia, "2015 Alberta general election", citing the Alberta Gazette, part I,
# volume 111, number 11. The agency's page still counts the riding as won by the PCs, and so does this file.
NOTES = {("ab-2015", "Calgary-Foothills"): "Jim Prentice gave up this seat on election night, which voided the riding's "
                                           "result. A by-election filled it afterwards."}
LABELS = {"bc": "British Columbia", "ab": "Alberta", "sk": "Saskatchewan", "mb": "Manitoba"}
READERS = {"bc": bc_results, "ab": ab_results, "sk": sk_results, "mb": mb_results}


def build(eid):
    code, year = eid[:2], int(eid[3:])
    day, n_ridings, published, where = PUBLISHED[eid]
    results = READERS[code](year)
    if len(results) != n_ridings:
        fail(eid, "has", len(results), "ridings, expected", n_ridings)
    votes, won, seats = collections.Counter(), collections.Counter(), []
    for riding, cands in results.items():
        cands = sorted(cands, key=lambda c: -c[2])
        if len(cands) < 2 or cands[0][2] == cands[1][2]:
            fail(eid, riding, "has no clear winner")
        if cands[0][3] is False or any(c[3] for c in cands[1:]):
            fail(eid, riding, "the agency's winner is not the candidate with most votes")
        won[cands[0][1]] += 1
        rows = []
        for i, (nm, party, v, _) in enumerate(cands):
            votes[party] += v
            nm = re.sub(r"\s+", " ", nm).strip()
            name = PARTY_NAMES_YEAR.get((eid, party)) or PARTY_NAMES[code].get(party) or (party if code == "bc" else None)
            if not name:
                fail(eid, "unknown party", party)
            rows.append({"name": NAME_FIX.get(nm, nm), "partyName": name, "votes": v, "elected": i == 0})
        riding = RIDING_FIX.get(riding, riding)
        seats.append({"name": riding, "candidates": rows, **({"note": NOTES[eid, riding]} if (eid, riding) in NOTES else {})})
    for party, (v, s) in published.items():
        got = (sum(votes.values()), sum(won.values())) if party == "*" else (votes[party], won[party])
        if got != (v, s):
            fail(eid, party or "no affiliation", "adds up to", got, "but the agency published", (v, s), where)
    if sum(won[p] for p in published if p != "*") != n_ridings:
        fail(eid, "a party won seats that the published table doesn't have")
    seats.sort(key=lambda s: s["name"])
    source, url = SOURCES[code]
    doc = {"jurisdiction": code, "year": year, "date": day, "title": "%d %s Election" % (year, LABELS[code]),
           "source": source, "sourceURL": (url or where) % year if "%d" in (url or "") else url or where,
           "final": True, "seats": seats}
    print("%s ok: %d ridings, %d candidates, %s votes; seats %s" % (
        eid, len(seats), sum(len(s["candidates"]) for s in seats), format(sum(votes.values()), ","), dict(won.most_common())))
    return doc


def main():
    codes = sys.argv[1:] or list(READERS)
    docs = {eid: build(eid) for eid in PUBLISHED if eid[:2] in codes}
    os.makedirs(OUT, exist_ok=True)
    for eid, doc in docs.items():
        path = os.path.join(OUT, eid + ".json")
        with open(path + ".part", "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(path + ".part", path)
    print("wrote", len(docs), "files to", OUT)


if __name__ == "__main__":
    main()
