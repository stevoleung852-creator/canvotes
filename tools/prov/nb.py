#!/usr/bin/env python3
"""New Brunswick - 41st provincial general election, 21 Oct 2024.

Run from the project root:
    python3 -I tools/prov/nb.py

Source: Elections New Brunswick's official report "Forty-First Provincial
General Election, October 21, 2024" (PDF), table "Summary of Votes Received by
Candidates". Elections NB's own web sites (electionsnb.ca / gnb.ca) sit behind
a Cloudflare browser challenge that refuses scripted downloads, so the copy of
the same report tabled in the Legislative Assembly (legnb.ca) is downloaded.

The PDF is read with the standard library only (zlib + a small content-stream
text reader); the table's cells are separate text runs so no layout guessing
is needed.

Output: data-build/prov/nb-2024.json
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
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "nb")
OUT = os.path.join(ROOT, "data-build", "prov", "nb-2024.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "nb",
                   "new-brunswick-electoral-districts-2024.geojson")

PDF_URL = ("https://www.legnb.ca/content/house_business/61/1/tabled_documents/"
           "2025-06-10%20Elections%20NB%2041st%20General%20Election%202024.pdf")
PDF_FILE = os.path.join(RAW_DIR, "enb-41st-general-election-2024-report.pdf")

EXPECTED_SEATS = 49

# Abbreviations used in the report -> party name as registered with Elections NB.
PARTIES = {
    "PC": "Progressive Conservative Party of New Brunswick",
    "L": "Liberal Party of New Brunswick",
    "PVNBGP": "Parti Vert N.B. Green Party",
    "NBNDP": "New Brunswick New Democratic Party",
    "PANB": "People's Alliance of New Brunswick",
    "LPNB": "Libertarian Party of New Brunswick",
    "CNBP": "Consensus NB Party",
    "SJPNB": "Social Justice Party of New Brunswick",
    "IND": "Independent",
}

# Results name -> boundary name (Represent set new-brunswick-electoral-districts-2024).
# None needed: the report's district names equal the boundary names exactly.
RENAME = {}


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    if not data.startswith(b"%PDF"):
        sys.exit("download is not a PDF: " + url)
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
    """Yield (x, y, text) for every text-showing operator; x/y are the text
    matrix origin, which is all we need to group table cells into rows."""
    stack, arr = [], None
    lm = [1, 0, 0, 1, 0, 0]
    lead = 0.0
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
            elif t == b"TL":
                lead = stack[-1]
            elif t == b"T*":
                lm = lm[:4] + [lm[2] * -lead + lm[4], lm[3] * -lead + lm[5]]
            elif t == b"Tj" and isinstance(stack[-1], bytes):
                yield lm[4], lm[5], stack[-1].decode("latin-1")
            elif t == b"TJ" and isinstance(stack[-1], list):
                out = b""
                for a in stack[-1]:
                    if isinstance(a, bytes):
                        out += a
                    elif a < -180:
                        out += b" "
                yield lm[4], lm[5], out.decode("latin-1")
        except (IndexError, TypeError):
            pass
        stack = []


# ---------------------------------------------------------------- parse
def parse(pdf):
    rows = []  # (district number, district name, candidate, party abbr, votes, elected)
    for s in content_streams(pdf):
        runs = [(x, y, t.strip()) for x, y, t in text_runs(s)]
        runs = [r for r in runs if r[2]]
        texts = {r[2] for r in runs}
        if not {"Electoral District", "Name", "Party", "Votes received", "Elected"} <= texts:
            continue
        by_row = {}
        pending = None
        for x, y, t in runs:
            by_row.setdefault(round(y, 1), []).append(t)
        for y in sorted(by_row, reverse=True):
            # Cells are kept in the order the PDF draws them (number, district,
            # name, party, votes, E); x positions are not reliable for ordering.
            cells = by_row[y]
            # A long district name wraps onto a second line: the first line holds
            # only [number, start of name], the next line [rest of name, ...].
            if len(cells) == 2 and cells[0].isdigit():
                pending = cells
                continue
            if pending and not cells[0].isdigit():
                joiner = "" if pending[1].endswith("-") else " "
                cells = [pending[0], pending[1] + joiner + cells[0]] + cells[1:]
            pending = None
            if not cells[0].isdigit() or len(cells) < 5:
                continue
            elected = cells[-1] == "E"
            if elected:
                cells = cells[:-1]
            if len(cells) == 5:
                cells[3] = cells[3].split("/")[0].strip()  # "LPNB/PRINB" (English/French) -> "LPNB"
            if len(cells) != 5 or not re.fullmatch(r"[\d,]+", cells[4]) or cells[3] not in PARTIES:
                sys.exit("unexpected row in candidate table: %r" % (cells,))
            rows.append((int(cells[0]), cells[1], cells[2], cells[3],
                         int(cells[4].replace(",", "")), elected))
    return rows


def build(rows):
    nums = sorted({r[0] for r in rows})
    seats = []
    for n in nums:
        rs = [r for r in rows if r[0] == n]
        # The district name is repeated on every row; the report has at least one
        # copy-paste slip (a district 2 row labelled with district 1's name), so
        # take the name used by most rows and always the elected row's.
        names = Counter(r[1] for r in rs)
        name = next(r[1] for r in rs if r[5]) if any(r[5] for r in rs) else names.most_common(1)[0][0]
        if names.most_common(1)[0][0] != name:
            sys.exit("district %d: inconsistent names %r" % (n, names))
        for odd in set(names) - {name}:
            print("note: district %d row labelled %r in the report, treated as %r" % (n, odd, name))
        cands = [{"name": re.sub(r"\s+", " ", r[2]), "partyName": PARTIES[r[3]],
                  "votes": r[4], "elected": r[5]} for r in rs]
        cands.sort(key=lambda c: -c["votes"])
        seats.append({"name": RENAME.get(name, name), "candidates": cands})
    return seats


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
    download(PDF_URL, PDF_FILE)
    with open(PDF_FILE, "rb") as f:
        pdf = f.read()
    seats = build(parse(pdf))
    doc = {
        "jurisdiction": "nb", "year": 2024, "date": "21 Oct 2024",
        "title": "2024 New Brunswick Election",
        "source": "Elections New Brunswick",
        "sourceURL": PDF_URL,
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
        print("  %-50s seats %2d  votes %7d" % (p, won[p], votes[p]))
    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
