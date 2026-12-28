#!/usr/bin/env python3
"""Prince Edward Island - provincial general election, 3 Apr 2023.

Run from the project root:
    python3 -I tools/prov/pe.py

Source: Elections PEI's one-page PDF "Official Provincial General Election
Results" (2023_PGE_Recap.pdf): a party summary followed by one row per
district with a name + votes pair under each of six party columns. Elections
PEI's HTML pages are behind a bot-manager challenge that refuses scripted
requests, but this static file downloads normally.

The PDF is read with the standard library only (zlib + a small content-stream
text reader). The winner is the candidate printed in bold; the script also
insists that this is the candidate with the most votes, and that the seat and
vote totals equal the summary printed at the top of the same PDF.

Output: data-build/prov/pe-2023.json
"""
import json
import os
import re
import sys
import time
import urllib.request
import zlib
from collections import Counter

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "pe")
OUT = os.path.join(ROOT, "data-build", "prov", "pe-2023.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "pe",
                   "prince-edward-island-electoral-districts-2017.geojson")

PDF_URL = "https://www.electionspei.ca/sites/www.electionspei.ca/files/2023_PGE_Recap.pdf"
PDF_FILE = os.path.join(RAW_DIR, "2023_PGE_Recap.pdf")

EXPECTED_SEATS = 27

# Column heading in the district table -> party name as printed in the PDF's summary.
PARTIES = {
    "Green": "Green Party of PEI",
    "Indy": "Independent",
    "Island": "Island Party",
    "Liberal": "Liberal Party of PEI",
    "NDP": "New Democratic Party of PEI",
    "PC": "Progressive Conservative Party of PEI",
}

# Results name (after tidying spaces around hyphens) -> official name. The PDF
# has one typo. Elections PEI writes district names with a plain hyphen and no
# spaces ("Alberton-Bloomfield"); the boundary file (written by
# fetch_boundaries_atlantic.py) was renamed to that spelling (Represent serves
# "Alberton - Bloomfield").
RENAME = {
    "alberton-Bloomfield": "Alberton-Bloomfield",
}


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    if not data.startswith(b"%PDF"):
        sys.exit("download is not a PDF (bot challenge page?): " + url)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    time.sleep(1)


# ---------------------------------------------------------------- minimal PDF text reader
def content_streams(pdf):
    for m in re.finditer(rb"\d+ 0 obj\s*(<<.*?>>)\s*stream\r?\n", pdf, re.S):
        hdr = m.group(1)
        lm = re.search(rb"/Length (\d+)", hdr)
        if not lm:
            continue
        s = pdf[m.end():m.end() + int(lm.group(1))]
        if b"FlateDecode" in hdr:
            try:
                s = zlib.decompress(s)
            except zlib.error:
                continue
        if b"BT" in s:
            yield s


TOKEN = re.compile(rb"\((?:\\.|[^\\()])*\)|\[|\]|<[0-9A-Fa-f\s]*>|/[^\s/\[\]()<>]+"
                   rb"|[-+]?\d*\.?\d+|[A-Za-z'\"*]+", re.S)
NUM = re.compile(rb"[-+]?\d*\.?\d+")


def unescape(tok):
    def rep(m):
        c = m.group(1)
        if c[:1] in b"01234567":
            return bytes([int(c, 8) & 255])
        return {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}.get(c, c)
    return re.sub(rb"\\([0-7]{1,3}|.)", rep, tok[1:-1], flags=re.S)


def text_runs(stream):
    """Yield (x, y, font, text) for every text-showing operator; x/y are the
    text matrix origin, which is all we need to place table cells."""
    stack, arr = [], None
    lm = [1, 0, 0, 1, 0, 0]
    lead = 0.0
    font = None
    for m in TOKEN.finditer(stream):
        t = m.group(0)
        if t == b"[":
            arr = []
            continue
        if t == b"]":
            stack.append(arr)
            arr = None
            continue
        if t[:1] == b"(":
            (arr if arr is not None else stack).append(unescape(t))
            continue
        if NUM.fullmatch(t):
            (arr if arr is not None else stack).append(float(t))
            continue
        if t[:1] in b"/<":
            if arr is None:
                stack.append(t)
            continue
        try:
            if t == b"BT":
                lm = [1, 0, 0, 1, 0, 0]
            elif t == b"Tm":
                lm = list(stack[-6:])
            elif t in (b"Td", b"TD"):
                tx, ty = stack[-2], stack[-1]
                if t == b"TD":
                    lead = -ty
                lm = lm[:4] + [lm[0] * tx + lm[2] * ty + lm[4], lm[1] * tx + lm[3] * ty + lm[5]]
            elif t == b"Tf":
                font = stack[-2].decode("latin-1")
            elif t == b"TL":
                lead = stack[-1]
            elif t == b"T*":
                lm = lm[:4] + [lm[2] * -lead + lm[4], lm[3] * -lead + lm[5]]
            elif t == b"Tj" and isinstance(stack[-1], bytes):
                yield lm[4], lm[5], font, stack[-1].decode("latin-1")
            elif t == b"TJ" and isinstance(stack[-1], list):
                out = b""
                for a in stack[-1]:
                    if isinstance(a, bytes):
                        out += a
                    elif a < -180:
                        out += b" "
                yield lm[4], lm[5], font, out.decode("latin-1")
        except (IndexError, TypeError):
            pass
        stack = []


# ---------------------------------------------------------------- parse
def parse(pdf):
    runs = None
    for s in content_streams(pdf):
        r = [(x, y, f, t.strip()) for x, y, f, t in text_runs(s)]
        if any(t.startswith("District No") for _, _, _, t in r):
            runs = [q for q in r if q[3]]
            break
    if runs is None:
        sys.exit("district table not found in PDF")

    # Party summary at the top: "<party>  seats  votes  pct" on one line.
    by_y = {}
    for x, y, f, t in runs:
        by_y.setdefault(round(y, 1), []).append((x, f, t))
    summary = {}
    for y, cells in by_y.items():
        cells.sort()
        texts = [c[2] for c in cells]
        if texts[0] in PARTIES.values() and len(texts) == 4:
            summary[texts[0]] = (int(texts[1]), int(texts[2].replace(",", "")))

    # Column positions come from the header row of the district table.
    head_y = next(round(y, 1) for x, y, f, t in runs if t.startswith("District No"))
    cols = sorted((x, t) for x, f, t in by_y[head_y] if t in PARTIES)
    if [t for _, t in cols] != list(PARTIES):
        sys.exit("unexpected party columns: %r" % cols)

    def column(x):
        label = None
        for cx, t in cols:
            if x >= cx - 1:
                label = t
        return label

    seats = []
    for y in sorted((y for y in by_y if y < head_y), reverse=True):
        cells = sorted(by_y[y])
        m = re.match(r"(\d+)\s*-\s*(.+)$", cells[0][2])
        if not m or cells[0][0] > cols[0][0] - 1:
            continue
        name = re.sub(r"\s*-\s*", "-", re.sub(r"\s+", " ", m.group(2))).strip()
        name = RENAME.get(name, name)
        cands, pending = [], None
        for x, font, t in cells[1:]:
            if t == "*":            # no candidate for this party
                continue
            if pending is None:
                pending = (column(x), font, t)
                continue
            if not t.isdigit():
                sys.exit("%s: expected a vote count after %r, got %r" % (name, pending[2], t))
            col, pfont, person = pending
            if column(x) != col:
                sys.exit("%s: votes for %r fall under another column" % (name, person))
            # one cell has the votes typed after the name as well ("Neil Emery 49")
            person = re.sub(r"\s+%s$" % t, "", person)
            person = re.sub(r"^Dr\.?\s+", "", person)   # drop the courtesy title
            cands.append({"name": re.sub(r"\s+", " ", person), "partyName": PARTIES[col],
                          "votes": int(t), "elected": False, "_bold": pfont})
            pending = None
        if pending is not None:
            sys.exit("%s: name without votes: %r" % (name, pending[2]))
        seats.append({"num": int(m.group(1)), "name": name, "candidates": cands})

    # Bold = elected. Rather than guess which font resource is the bold one, require that
    # exactly one candidate per district is set in a different font from the rest and that
    # this candidate has the most votes; then that all 27 winners share that one font.
    for s in seats:
        fonts = Counter(c["_bold"] for c in s["candidates"])
        top = max(s["candidates"], key=lambda c: c["votes"])
        odd = [c for c in s["candidates"] if fonts[c["_bold"]] == 1]
        if len(s["candidates"]) > 2 and odd != [top]:
            sys.exit("%s: bold (elected) candidate is not the top of the poll" % s["name"])
        top["elected"] = True
    bold = Counter(c["_bold"] for s in seats for c in s["candidates"] if c["elected"])
    if len(bold) != 1:
        sys.exit("elected candidates are not all in the same (bold) font: %r" % bold)
    for s in seats:
        if [c["elected"] for c in s["candidates"]] != [c["_bold"] in bold for c in s["candidates"]]:
            sys.exit("%s: bold marking and vote order disagree" % s["name"])
        for c in s["candidates"]:
            del c["_bold"]
        s["candidates"].sort(key=lambda c: -c["votes"])
    seats.sort(key=lambda s: s["num"])
    return seats, summary


def check(seats, summary):
    ok = True
    if len(seats) != EXPECTED_SEATS or [s["num"] for s in seats] != list(range(1, EXPECTED_SEATS + 1)):
        print("ERROR: %d seats, expected %d" % (len(seats), EXPECTED_SEATS))
        ok = False
    won, votes = Counter(), Counter()
    for s in seats:
        if sum(c["elected"] for c in s["candidates"]) != 1:
            print("ERROR: %s does not have exactly one elected" % s["name"])
            ok = False
        for c in s["candidates"]:
            votes[c["partyName"]] += c["votes"]
            won[c["partyName"]] += c["elected"]
    for p in PARTIES.values():
        if summary.get(p) != (won[p], votes[p]):
            print("ERROR: %s: PDF summary says %r, district rows give %r"
                  % (p, summary.get(p), (won[p], votes[p])))
            ok = False
    if ok:
        print("seat and vote totals equal the summary printed in the PDF")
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
    return ok, won, votes


def main():
    download(PDF_URL, PDF_FILE)
    with open(PDF_FILE, "rb") as f:
        seats, summary = parse(f.read())
    ok, won, votes = check(seats, summary)
    doc = {
        "jurisdiction": "pe", "year": 2023, "date": "3 Apr 2023",
        "title": "2023 Prince Edward Island Election",
        "source": "Elections PEI",
        "sourceURL": PDF_URL,
        "final": True,
        "seats": [{"name": s["name"], "candidates": s["candidates"]} for s in seats],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print("wrote", OUT, "-", len(seats), "seats,", sum(len(s["candidates"]) for s in seats), "candidates")
    for p in sorted(votes, key=lambda p: (-won[p], -votes[p])):
        print("  %-40s seats %2d  votes %7d" % (p, won[p], votes[p]))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
