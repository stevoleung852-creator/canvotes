#!/usr/bin/env python3
"""Northwest Territories 2023 general election -> data-build/prov/nt-2023.json

Run from the project root:  python3 -I tools/prov/nt.py

Source: Elections NWT, "Territorial General Election 2023 Official Results
Report" (PDF only - the agency publishes no CSV/XLSX/HTML table).  The PDF is
text based, so it is parsed here with the standard library alone: page content
streams are inflated with zlib, text-showing operators are read together with
their positions, and each district sheet is rebuilt from the candidate header
row and the TOTALS row.

NWT has consensus government (no parties): every candidate is "Non-partisan".
"""
import difflib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
import zlib

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "nt")
OUT = os.path.join(ROOT, "data-build", "prov", "nt-2023.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "nt", "nt-districts.geojson")

PAGE_URL = "https://www.electionsnwt.ca/en/territorial-general-election-2023-official-results"
PDF_URL = ("https://www.electionsnwt.ca/sites/electionsnwt/files/"
           "2023_nwt_general_election_results_report_final_web_ready_1.pdf")
PDF_FILE = os.path.join(RAW_DIR, "2023_nwt_general_election_results_report.pdf")

# Official district names as spelled by Elections NWT in the results report.
DISTRICTS = [
    "Dehcho", "Frame Lake", "Great Slave", "Hay River North", "Hay River South",
    "Inuvik Boot Lake", "Inuvik Twin Lakes", "Kam Lake", "Mackenzie Delta",
    "Monfwi", "Nahendeh", "Nunakput", "Range Lake", "Sahtu", "Thebacha",
    "Tu Nedhé-Wiilideh", "Yellowknife Centre", "Yellowknife North",
    "Yellowknife South",
]
# results-report spelling -> boundary-file spelling.  Empty: the boundary file
# written by tools/prov/fetch_geo_territories.py already carries the Elections
# NWT spelling in properties.name (the GNWT layer's "Tu Nedhé - Wiilideh" is
# renamed on the boundary side).
RENAME = {}
EXPECTED_ACCLAIMED = {"Kam Lake", "Monfwi", "Yellowknife South"}


def fetch(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    with open(path, "wb") as f:
        f.write(data)
    time.sleep(1.0)


def key(s):
    """Loose comparison key: letters only, accents and case removed."""
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if c.isalpha()).casefold()


# --------------------------------------------------------------------------
# Minimal PDF text extraction (enough for this report)
# --------------------------------------------------------------------------
def pdf_objects(data):
    objs = {}
    for m in re.finditer(rb"(\d+)\s+0\s+obj\b", data):
        end = data.find(b"endobj", m.end())
        objs[int(m.group(1))] = data[m.end():end]
    return objs


def obj_stream(body):
    m = re.search(rb"stream\r?\n", body)
    if not m:
        return b""
    raw = body[m.end():body.rfind(b"endstream")]
    try:
        return zlib.decompress(raw)
    except zlib.error:
        try:
            return zlib.decompressobj().decompress(raw)
        except zlib.error:
            return b""


def parse_cmap(text):
    cmap = {}

    def uni(h):
        b = bytes.fromhex(h.decode())
        return b.decode("utf-16-be", "replace")

    for block in re.findall(rb"beginbfchar(.*?)endbfchar", text, re.S):
        for a, b in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            cmap[int(a, 16)] = uni(b)
    for block in re.findall(rb"beginbfrange(.*?)endbfrange", text, re.S):
        for a, b, c in re.findall(
                rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            lo, hi, start = int(a, 16), int(b, 16), int(c, 16)
            for i in range(lo, hi + 1):
                cmap[i] = chr(start + i - lo)
    return cmap


def page_fonts(head, objs):
    """font resource name -> (is_two_byte, cmap or None)"""
    m = re.search(rb"/Resources\s+(\d+)\s+0\s+R", head)
    res = objs.get(int(m.group(1)), b"") if m else head
    fm = re.search(rb"/Font\s*<<(.*?)>>", res, re.S)
    if not fm:
        fr = re.search(rb"/Font\s+(\d+)\s+0\s+R", res)
        fdict = objs.get(int(fr.group(1)), b"") if fr else b""
    else:
        fdict = fm.group(1)
    fonts = {}
    for name, ref in re.findall(rb"/([A-Za-z0-9_.+-]+)\s+(\d+)\s+0\s+R", fdict):
        fobj = objs.get(int(ref), b"")
        two = b"/Type0" in fobj
        cmap = None
        tu = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", fobj)
        if tu:
            cmap = parse_cmap(obj_stream(objs.get(int(tu.group(1)), b"")))
        fonts[name.decode()] = (two, cmap)
    return fonts


TOKEN = re.compile(
    rb"\((?:\\.|[^\\()])*\)|\[|\]|<[0-9A-Fa-f\s]*>|/[^\s/\[\]()<>]+"
    rb"|[-+]?\d*\.?\d+|[A-Za-z'\"*]+", re.S)
NUM = re.compile(rb"[-+]?\d*\.?\d+\Z")


def unescape(b):
    out = bytearray()
    i = 0
    while i < len(b):
        c = b[i]
        if c == 0x5C and i + 1 < len(b):
            i += 1
            c = b[i]
            if c in b"nrtbf":
                out.append({110: 10, 114: 13, 116: 9, 98: 8, 102: 12}[c])
            elif 48 <= c <= 55:
                j = i
                while j < i + 3 and j < len(b) and 48 <= b[j] <= 55:
                    j += 1
                out.append(int(b[i:j], 8) & 255)
                i = j - 1
            elif c in b"\r\n":
                pass
            else:
                out.append(c)
        else:
            out.append(c)
        i += 1
    return bytes(out)


def decode(raw, font):
    two, cmap = font
    if two:
        codes = [int.from_bytes(raw[i:i + 2], "big") for i in range(0, len(raw) - 1, 2)]
        return "".join((cmap or {}).get(c, "") for c in codes)
    if cmap:
        return "".join(cmap.get(c) or bytes([c]).decode("cp1252", "replace") for c in raw)
    return raw.decode("cp1252", "replace")


def page_text(content, fonts):
    """Return [(y, x, text)] for every text-showing operator."""
    out = []
    stack = []
    tm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    pos = [0.0, 0.0]
    font = (False, None)
    last_name = None
    in_arr = False
    arr = ""
    for m in TOKEN.finditer(content):
        t = m.group()
        c = t[:1]
        if c == b"(":
            s = decode(unescape(t[1:-1]), font)
            if in_arr:
                arr += s
            else:
                stack.append(s)
        elif c == b"<":
            h = re.sub(rb"\s", b"", t[1:-1])
            if len(h) % 2:
                h += b"0"
            s = decode(bytes.fromhex(h.decode()), font)
            if in_arr:
                arr += s
            else:
                stack.append(s)
        elif t == b"[":
            in_arr, arr = True, ""
        elif t == b"]":
            in_arr = False
            stack.append(arr)
        elif NUM.match(t):
            if in_arr:
                if float(t) < -180:      # large kerning gap = a space
                    arr += " "
            else:
                stack.append(float(t))
        elif c == b"/":
            last_name = t[1:].decode("latin-1")
        elif t == b"Tf":
            font = fonts.get(last_name, (False, None))
            stack = []
        elif t == b"BT":
            tm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
            pos = [0.0, 0.0]
            stack = []
        elif t == b"Tm":
            nums = [v for v in stack if isinstance(v, float)]
            if len(nums) >= 6:
                tm = nums[-6:]
                pos = [tm[4], tm[5]]
            stack = []
        elif t in (b"Td", b"TD"):
            nums = [v for v in stack if isinstance(v, float)]
            if len(nums) >= 2:
                pos = [pos[0] + nums[-2] * tm[0], pos[1] + nums[-1] * tm[3]]
            stack = []
        elif t in (b"Tj", b"TJ", b"'", b'"'):
            if stack and isinstance(stack[-1], str):
                out.append((pos[1], pos[0], stack[-1]))
            stack = []
        else:
            stack = []
    return out


def pdf_pages(data):
    objs = pdf_objects(data)
    pages = []
    for num in sorted(objs):
        head = objs[num].split(b"stream")[0]
        flat = head.replace(b" ", b"")
        if b"/Type/Page" not in flat or b"/Type/Pages" in flat:
            continue
        m = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+\s+0\s+R)", head)
        if not m:
            continue
        content = b"\n".join(obj_stream(objs.get(int(r), b""))
                             for r in re.findall(rb"(\d+)\s+0\s+R", m.group(1)))
        pages.append(page_text(content, page_fonts(head, objs)))
    return pages


# --------------------------------------------------------------------------
# District sheets
# --------------------------------------------------------------------------
def clean(s):
    return " ".join(s.replace("’", "'").split())


def parse_sheet(items):
    """items: [(y, x, text)] of one spread.  Returns a seat dict or None."""
    items = [(y, x, clean(s)) for y, x, s in items if clean(s)]
    texts = [s for _, _, s in items]
    if not any(s.startswith("OFFICIAL VOTING") for s in texts):
        return None
    totals = [(y, x) for y, x, s in items if s == "TOTALS"]
    poll = [(y, x) for y, x, s in items if s == "POLL"]
    if len(totals) != 1 or len(poll) != 1:
        return None
    # The district title is an upper-case line; an accented letter may sit in
    # its own text run (or be unreadable), so join runs per line and match loosely.
    by_key = {key(d): d for d in DISTRICTS}
    lines = {}
    for y, x, s in items:
        if s.isupper():
            lines.setdefault(round(y), []).append((x, s))
    names = set()
    for parts in lines.values():
        k = key("".join(s for _, s in sorted(parts)))
        hit = difflib.get_close_matches(k, list(by_key), n=1, cutoff=0.9)
        if hit:
            names.add(by_key[hit[0]])
    if len(names) != 1:
        raise SystemExit("cannot identify district on sheet: %r" % sorted(names))
    district = names.pop()

    hy, hx = poll[0]
    xs_type = [x for y, x, s in items if s == "Type" and abs(y - hy) < 3]
    xs_rej = [x for y, x, s in items if s == "Rejected" and abs(y - hy) < 3]
    if len(xs_type) != 1 or len(xs_rej) != 1:
        raise SystemExit("%s: header row not understood" % district)
    lo, hi = xs_type[0] + 20, xs_rej[0] - 5

    # TOTALS row: candidates..., Rejected, Declined, Vote Total, Registered
    ty, _ = totals[0]
    row = sorted((x, s) for y, x, s in items if abs(y - ty) < 2 and s != "TOTALS")
    numcells = [(x, s) for x, s in row if re.fullmatch(r"[0-9,]+", s)]
    nums = [int(s.replace(",", "")) for _, s in numcells]

    # Candidate header: one column per candidate, "Surname," over "Given", each
    # centred in its column and sometimes wrapped over three lines.  Assign every
    # header cell to the nearest column (columns located from the TOTALS row).
    def centre(x, s):
        return x + 2.4 * len(s)          # ~9pt Arial, good enough to pick a column

    n = len(nums) - 4
    if n < 1:
        raise SystemExit("%s: TOTALS row not understood: %r" % (district, row))
    centres = [centre(x, s) for x, s in numcells[:n]]
    cols = [[] for _ in range(n)]
    for y, x, s in items:
        if hy - 16 < y < hy + 16 and lo < x < hi:
            c = centre(x, s)
            i = min(range(n), key=lambda j: abs(centres[j] - c))
            cols[i].append((-y, s))
    cand_names = []
    for parts in cols:
        text = ""
        for _, s in sorted(parts):
            text += s if (not text or text.endswith("-")) else " " + s
        if text.count(",") != 1:
            raise SystemExit("%s: candidate header not understood: %r" % (district, text))
        surname, given = [t.strip() for t in text.split(",")]
        cand_names.append("%s %s" % (given, surname))
    # Each name must also appear in the sheet's own "CANDIDATES:" list (the
    # report prints one name there surname-first, so accept either order).
    blob = key("".join(s for _, _, s in items))
    for nm in cand_names:
        given, surname = nm.split(" ", 1) if " " in nm else (nm, "")
        if key(nm) not in blob and key(surname + given) not in blob:
            raise SystemExit("%s: %r not found in the sheet's candidate list" % (district, nm))
    acclaimed = any(s.upper() == "ACCLAIMED" for s in texts)

    if acclaimed:
        if n != 1:
            raise SystemExit("%s: acclaimed but %d candidates" % (district, n))
        cands = [{"name": cand_names[0], "partyName": "Non-partisan",
                  "votes": 0, "elected": True, "acclaimed": True}]
        return {"name": district, "candidates": cands}

    votes = nums[:n]
    declined, vote_total = nums[n + 1], nums[n + 2]
    if sum(votes) + declined != vote_total:
        raise SystemExit("%s: candidate votes %r + declined %d != vote total %d"
                         % (district, votes, declined, vote_total))
    top = max(votes)
    if votes.count(top) != 1:
        raise SystemExit("%s: tie for first place" % district)
    cands = [{"name": nm, "partyName": "Non-partisan", "votes": v, "elected": v == top}
             for nm, v in zip(cand_names, votes)]
    cands.sort(key=lambda c: -c["votes"])

    # Cross-check against the "CANDIDATE DULY ELECTED" box when its text is readable.
    verified = False
    label = [(y, x) for y, x, s in items if s == "CANDIDATE DULY ELECTED"]
    if label:
        ly, lx = label[0]
        below = sorted(((ly - y), s) for y, x, s in items
                       if abs(x - lx) < 4 and 0 < ly - y < 30)
        if below:
            printed = below[0][1]
            if key(printed) != key(cands[0]["name"]):
                raise SystemExit("%s: report names %r elected, computed %r"
                                 % (district, printed, cands[0]["name"]))
            verified = True
    return {"name": district, "candidates": cands, "_verified": verified}


def main():
    fetch(PDF_URL, PDF_FILE)
    with open(PDF_FILE, "rb") as f:
        data = f.read()
    seats = {}
    for items in pdf_pages(data):
        seat = parse_sheet(items)
        if seat:
            if seat["name"] in seats:
                raise SystemExit("district parsed twice: " + seat["name"])
            seats[seat["name"]] = seat
    missing = [d for d in DISTRICTS if d not in seats]
    if missing:
        raise SystemExit("districts not found in report: %r" % missing)
    acclaimed = {s["name"] for s in seats.values() if s["candidates"][0].get("acclaimed")}
    if acclaimed != EXPECTED_ACCLAIMED:
        raise SystemExit("unexpected acclamations: %r" % sorted(acclaimed))
    verified = sum(1 for s in seats.values() if s.pop("_verified", False))

    out_seats = []
    for d in DISTRICTS:
        s = seats[d]
        s["name"] = RENAME.get(d, d)
        if sum(1 for c in s["candidates"] if c["elected"]) != 1:
            raise SystemExit("%s: not exactly one elected" % d)
        out_seats.append(s)

    out = {
        "jurisdiction": "nt", "year": 2023, "date": "14 Nov 2023",
        "title": "2023 Northwest Territories Election",
        "source": "Elections NWT", "sourceURL": PAGE_URL, "final": True,
        "seats": out_seats,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")

    total = sum(c["votes"] for s in out_seats for c in s["candidates"])
    ncand = sum(len(s["candidates"]) for s in out_seats)
    print("nt: %d seats, %d candidates, %d votes, %d acclaimed, winner cross-checked "
          "against report text in %d contested seats" % (len(out_seats), ncand, total,
                                                         len(acclaimed), verified))
    check_boundaries([s["name"] for s in out_seats])
    print("wrote", os.path.relpath(OUT, ROOT))


def check_boundaries(names):
    if not os.path.exists(GEO):
        print("boundary check skipped (run tools/prov/fetch_geo_territories.py first)")
        return
    with open(GEO, encoding="utf-8") as f:
        geo = {ft["properties"]["name"] for ft in json.load(f)["features"]}
    a, b = sorted(set(names) - geo), sorted(geo - set(names))
    if a or b:
        raise SystemExit("boundary name mismatch: results only %r, boundaries only %r" % (a, b))
    print("boundary check ok: %d names match %s" % (len(geo), os.path.relpath(GEO, ROOT)))


if __name__ == "__main__":
    main()
