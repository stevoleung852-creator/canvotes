#!/usr/bin/env python3
"""Nunavut 2025 general election -> data-build/prov/nu-2025.json

Run from the project root:  python3 -I tools/prov/nu.py

Source: Elections Nunavut results pages (HTML; no CSV/XLSX is published).
  all constituencies: https://www.elections.nu.ca/en/elections/results_all/2498
  Aggu new election : linked from the Aggu block of that page

Nunavut has consensus government (no parties): every candidate is
"Non-partisan".

Aggu: the 27 Oct 2025 vote ended in a tie (105-105), so under s. 149(2) of the
Nunavut Elections Act a new election was held on 15 Dec 2025.  The seat in the
output carries the candidates and votes of that new election (the one that
actually returned the member) and a "note" explaining this.

Standard library only.  Downloads are treated as untrusted data.
"""
import html
import json
import os
import re
import time
import urllib.parse
import urllib.request

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW_DIR = os.path.join(ROOT, "data-raw", "prov", "nu")
OUT = os.path.join(ROOT, "data-build", "prov", "nu-2025.json")
GEO = os.path.join(ROOT, "data-raw", "geo", "prov", "nu", "nu-districts.geojson")

SITE = "https://www.elections.nu.ca"
ALL_URL = SITE + "/en/elections/results_all/2498"
ALL_FILE = os.path.join(RAW_DIR, "results_all_2498.html")
N_SEATS = 22

# results spelling -> boundary-file spelling.  Empty: the boundary file written
# by tools/prov/fetch_geo_territories.py title-cases the shapefile's upper-case
# names, which gives exactly Elections Nunavut's spelling.
RENAME = {}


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


def text(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def parse_block(block):
    """Parse one constituency block. Returns (name, candidates, info)."""
    m = re.search(r"<h2>(.*?)</h2>", block, re.S)
    name = text(m.group(1))
    info = {"elected": None, "acclaimed": False, "polls": None, "alert": "", "links": []}

    m = re.search(r'<div class="elected_candidate">(.*?)</div>\s*</div>', block, re.S)
    if m:
        h3 = re.search(r"<h3>(.*?)</h3>", m.group(1), re.S)
        p = re.search(r"<p>(.*?)</p>", m.group(1), re.S)
        kind = text(h3.group(1)) if h3 else ""
        if kind not in ("Elected", "Acclaimed") or not p:
            raise SystemExit("%s: unexpected winner box %r" % (name, kind))
        info["elected"] = text(p.group(1))
        info["acclaimed"] = kind == "Acclaimed"

    for a in re.findall(r'<div class="box-callout[^"]*"[^>]*>(.*?)</div>', block, re.S):
        info["alert"] += text(a) + " "
        info["links"] += re.findall(r'href="([^"]+)"', a)

    m = re.search(r"(\d+)\s+out of\s+(\d+)", block)
    if m:
        info["polls"] = (int(m.group(1)), int(m.group(2)))

    cands = []
    table = re.search(r'<table id="ballots".*?</table>', block, re.S)
    if table:
        for row in re.findall(r'<tr class="candidate[^"]*">(.*?)</tr>', table.group(0), re.S):
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            total = re.search(r'<td class="eltotal">(.*?)</td>', row, re.S)
            if not cells or not total:
                raise SystemExit("%s: candidate row not understood" % name)
            cands.append({"name": text(cells[0]),
                          "votes": int(text(total.group(1)).replace(",", "") or 0)})
        # table footer: the "Total Votes" row must equal candidates + rejected
        rej = re.search(r'<tr class="rejected[^"]*">.*?<td class="eltotal">(.*?)</td>',
                        table.group(0), re.S)
        tot = re.search(r'<tr class="total[^"]*">(.*?)</tr>', table.group(0), re.S)
        if rej and tot:
            grand = int(text(re.findall(r'<td class="eltotal">(.*?)</td>',
                                        tot.group(1), re.S)[-1]).replace(",", ""))
            if sum(c["votes"] for c in cands) + int(text(rej.group(1)) or 0) != grand:
                raise SystemExit("%s: candidate votes + rejected != total votes" % name)
    return name, cands, info


def finish(name, cands, info):
    """Turn parsed data into the output seat, or None if no member was returned."""
    if info["acclaimed"]:
        if cands:
            raise SystemExit("%s: acclaimed but has a vote table" % name)
        return {"name": name, "candidates": [
            {"name": info["elected"], "partyName": "Non-partisan",
             "votes": 0, "elected": True, "acclaimed": True}]}
    if not info["elected"]:
        return None
    if info["polls"] and info["polls"][0] != info["polls"][1]:
        raise SystemExit("%s: only %d of %d polls reporting" % ((name,) + info["polls"]))
    out = []
    for c in cands:
        out.append({"name": c["name"], "partyName": "Non-partisan", "votes": c["votes"],
                    "elected": c["name"] == info["elected"]})
    out.sort(key=lambda c: -c["votes"])
    if [c["elected"] for c in out].count(True) != 1 or not out[0]["elected"]:
        raise SystemExit("%s: declared winner %r is not the unique top candidate"
                         % (name, info["elected"]))
    if len(out) > 1 and out[0]["votes"] == out[1]["votes"]:
        raise SystemExit("%s: tie" % name)
    return {"name": name, "candidates": out}


def main():
    fetch(ALL_URL, ALL_FILE)
    with open(ALL_FILE, encoding="utf-8", errors="replace") as f:
        page = f.read()
    parts = re.split(r'<div id="page-(\d+)" class="page-constituencies">', page)
    seats, notes = [], []
    for i in range(1, len(parts), 2):
        cid, block = parts[i], parts[i + 1]
        name, cands, info = parse_block(block)
        seat = finish(name, cands, info)
        if seat is None:
            # No member returned on election day (tie): follow the link to the
            # new election published in the block's notice.
            if "New Election" not in info["alert"]:
                raise SystemExit("%s: no winner and no new-election notice" % name)
            links = [l for l in info["links"] if re.fullmatch(r"/en/elections/results/\d+/data/\d+", l)]
            if not links:
                raise SystemExit("%s: new-election results link not found" % name)
            url = urllib.parse.urljoin(SITE, links[0])
            path = os.path.join(RAW_DIR, "new_election_%s_%s.html"
                                % tuple(re.findall(r"\d+", links[0])[-2:]))
            fetch(url, path)
            with open(path, encoding="utf-8", errors="replace") as f:
                sub = f.read()
            sub = sub[sub.index('id="block-nuelection-content"'):]
            name2, cands2, info2 = parse_block(sub)
            if name2 != name:
                raise SystemExit("new-election page is for %r, expected %r" % (name2, name))
            seat = finish(name2, cands2, info2)
            if seat is None:
                raise SystemExit("%s: new election has no winner either" % name)
            tied = ", ".join("%s %d" % (c["name"], c["votes"]) for c in cands)
            seat["note"] = ("General election vote on 27 Oct 2025 was a tie (%s); "
                            "result shown is the new election held 15 Dec 2025." % tied)
            seat["sourceURL"] = url
            notes.append("%s: tie on election day (%s) -> new election page %s" % (name, tied, url))
        seat["name"] = RENAME.get(seat["name"], seat["name"])
        seats.append(seat)

    if len(seats) != N_SEATS or len({s["name"] for s in seats}) != N_SEATS:
        raise SystemExit("expected %d constituencies, parsed %d" % (N_SEATS, len(seats)))
    for s in seats:
        if sum(1 for c in s["candidates"] if c["elected"]) != 1:
            raise SystemExit("%s: not exactly one elected" % s["name"])
    seats.sort(key=lambda s: s["name"])

    out = {
        "jurisdiction": "nu", "year": 2025, "date": "27 Oct 2025",
        "title": "2025 Nunavut Election",
        "source": "Elections Nunavut", "sourceURL": ALL_URL, "final": True,
        "seats": seats,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")

    total = sum(c["votes"] for s in seats for c in s["candidates"])
    ncand = sum(len(s["candidates"]) for s in seats)
    accl = [s["name"] for s in seats if s["candidates"][0].get("acclaimed")]
    print("nu: %d seats, %d candidates, %d votes, acclaimed: %s"
          % (len(seats), ncand, total, ", ".join(accl) or "none"))
    for n in notes:
        print("note:", n)
    check_boundaries([s["name"] for s in seats])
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
