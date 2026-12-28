#!/usr/bin/env python3
"""Build CanVotes/Resources/Data/senate.json from data-raw/senate/ (see fetch_senate.py). Run with python3 -I.

Same shape as commons.json, so the app shows both chambers with the same screens. A senator's "party" is the
group they sit with: most senators don't belong to a party caucus.
"""
import collections, datetime, html, json, pathlib, re, sys, unicodedata

import importlib.util
ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "senate"
OUT = ROOT / "CanVotes" / "Resources" / "Data"
spec = importlib.util.spec_from_file_location("build_commons", ROOT / "tools" / "build_commons.py")
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)

GROUPS = {"ISG": ("ISG", "Independent Senators Group"), "CSG": ("CSG", "Canadian Senators Group"),
          "PSG": ("PSG", "Progressive Senate Group"), "Senate Centrist Coalition": ("SCC", "Senate Centrist Coalition"),
          "GRO": ("GRO", "Government Representative's Office"), "C": ("CON", "Conservative"),
          "Non-affiliated": ("NAF", "Non-affiliated")}


def plain(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def key(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z]+", " ", s).split())


def flip(name):
    """"Carignan, Claude, P.C." -> ("Claude Carignan", "Carignan")"""
    parts = [p.strip() for p in name.split(",")]
    first = re.sub(r"\s*\([^)]*\)", "", parts[1]).strip()
    return f"{first} {parts[0]}", parts[0]


def kind_of(title):
    t = title.lower()
    if "adjournment of" in t or "sessional orders" in t or "programming of" in t or "extend sitting" in t:
        return "procedure"
    if "amendment (" in t:
        return "amendment"
    if "third reading" in t:
        return "thirdReading"
    if "second reading" in t:
        return "secondReading"
    if "committee report" in t:
        return "reportStage"
    return "motion"


def main():
    rows = re.findall(r"<tr>\s*(<td.*?)</tr>", (RAW / "senators.html").read_text(encoding="utf-8"), re.S)
    ids = {}
    details = {}
    for path in (RAW / "votes").glob("*.html"):
        page = path.read_text(encoding="utf-8")
        details[path.stem] = page
        for sid, name in re.findall(r'votes/senator/(\d+)/[^"]*">(.*?)</a>', page, re.S):
            ids[key(plain(name))] = int(sid)
    people, by_id = [], {}
    for i, r in enumerate(rows):
        name, group, prov, since, retires, advice = [plain(c) for c in re.findall(r"<td.*?</td>", r, re.S)]
        slug = re.search(r'href="(/en/senators/[^"]+)"', r).group(1)
        g, gname = GROUPS[group]
        full, last = flip(name)
        sid = ids.get(key(name), 900000 + i)
        pm = advice.split(" (")[0]
        by_id[sid] = len(people)
        people.append({"id": sid, "name": full, "last": last, "honorific": "", "party": g, "partyName": gname,
                       "riding": prov, "province": prov, "since": since, "until": retires,
                       "advice": " ".join(reversed([p.strip() for p in pm.split(",")])),
                       "link": "https://sencanada.ca" + slug})

    standings, total, vacant = [], 0, 0
    for r in re.findall(r"<tr>\s*(<td.*?)</tr>", (RAW / "standings.html").read_text(encoding="utf-8"), re.S):
        label, n, _ = [plain(c) for c in re.findall(r"<td.*?</td>", r, re.S)]
        if label == "TOTAL":
            total = int(n)
        elif label.startswith("Vacant"):
            vacant = int(n)
        else:
            standings.append((label, int(n)))
    counts = collections.Counter(p["party"] for p in people)
    if len(people) + vacant != total or sorted(counts.values()) != sorted(n for _, n in standings):
        sys.exit(f"senators listed ({len(people)}: {dict(counts)}) don't match the Senate's standings ({standings}, vacant {vacant})")

    bills = {b["NumberCode"]: bc.bill_info(b) for b in json.loads(bc.read(bc.RAW / "bills.json"))}
    index = (RAW / "votes.html").read_text(encoding="utf-8")
    votes, lists, used = [], {}, set()
    session = re.search(r"/votes/details/\d+/(\d+)-(\d+)", index)
    for tr in re.findall(r"<tr>(.*?)</tr>", index, re.S):
        m = re.search(r"/votes/details/(\d+)/", tr)
        if not m:
            continue
        vid = m.group(1)
        order = re.search(r'data-order="(\d{4}-\d\d-\d\d) \S+ (\d+)"', tr)
        date, n = order.group(1), int(order.group(2))
        page = details[vid]
        title = plain(re.search(r'sc-vote-details-box-title">(.*?)</div>', page, re.S).group(1))
        cells = [plain(c) for c in re.findall(r'summary-table-col-cell(?:-tall)?">(.*?)</div>', page, re.S)]
        summary = dict(zip(cells[0::2], cells[1::2]))
        yeas, nays, abst = int(summary["Yea"]), int(summary["Nay"]), int(summary["Abstention"])
        result = cells[-1]
        a, nn, ab, former = [], [], [], []
        tally, side = collections.OrderedDict(), []
        body = page[page.index('id="sc-vote-details-table"'):]
        for row in re.findall(r"<tr>\s*(<td.*?)</tr>", body, re.S):
            td = re.findall(r"<td.*?</td>", row, re.S)
            sid = int(re.search(r"votes/senator/(\d+)/", td[0]).group(1))
            g, gname = GROUPS[plain(td[1])]
            cast = next((c for c, cell in zip("anb", td[3:6]) if 'data-order="aaa"' in cell), None)
            if not cast:
                continue
            t = tally.setdefault(g, {"party": g, "name": gname if g != "CON" else "", "a": 0, "n": 0, "p": 0, "ab": 0})
            t[{"a": "a", "n": "n", "b": "ab"}[cast]] += 1
            side.append((sid, g, cast, plain(td[0]), plain(td[2])))
            if sid in by_id:
                {"a": a, "n": nn, "b": ab}[cast].append(by_id[sid])
        got = tuple(sum(t[k] for t in tally.values()) for k in ("a", "n", "ab"))
        if got != (yeas, nays, abst):
            sys.exit(f"vote {vid}: the list adds to {got}, the Senate's total is {(yeas, nays, abst)}")
        # Senators who voted the other way from most of their group (same rule as the House: at most a quarter of it).
        rebels = []
        for sid, g, cast, name, prov in side:
            if cast == "b" or g == "NAF":
                continue
            t = tally[g]
            mine, theirs = t[cast], t["n" if cast == "a" else "a"]
            if theirs > mine and mine * 4 <= mine + theirs:
                if sid in by_id:
                    rebels.append(by_id[sid])
                else:
                    former.append([flip(name)[0], g, next(v[1] for v in GROUPS.values() if v[0] == g), prov, cast])
        kind = kind_of(title)
        code = re.search(r"– ([CS]-\d+)\b", title)
        # The Senate's list has given a bill the wrong number (Budget 2025 Implementation Act, No. 2 as "C-6"):
        # where the name is exactly another bill's short title, that bill's number is used.
        if code:
            name = title.split(" – ")[0].strip()
            real = [k for k, b in bills.items() if b["short"] == name]
            if len(real) == 1 and real[0] != code.group(1):
                print(f"  {title!r}: the bill is {real[0]}, not {code.group(1)}")
                title = title.replace(f"– {code.group(1)} ", f"– {real[0]} ", 1)
                code = re.search(r"– ([CS]-\d+)\b", title)
        row = {"n": n, "date": date, "time": "", "title": title, "subject": title, "kind": kind, "type": "Senate",
               "result": "Agreed To" if result == "Adopted" else "Negatived", "passed": result == "Adopted",
               "yeas": yeas, "nays": nays, "paired": 0, "abstained": abst, "mover": "", "moverId": 0, "moverParty": "", "moverPartyName": "",
               "link": f"https://sencanada.ca/en/in-the-chamber/votes/details/{vid}/{session.group(1)}-{session.group(2)}"}
        j = re.search(r'href="(/en/content/sen/chamber/[^"]*/journals/[^"]+)"', page)
        if j:
            row["journals"] = "https://sencanada.ca" + j.group(1)
        if code and code.group(1) in bills:
            row["bill"] = code.group(1)
            used.add(code.group(1))
        votes.append(row)
        entry = {"a": sorted(a), "n": sorted(nn), "p": sorted(tally.values(), key=lambda t: -(t["a"] + t["n"] + t["ab"]))}
        if ab:
            entry["ab"] = sorted(ab)
        if rebels:
            entry["r"] = sorted(rebels)
        if former:
            entry["x"] = former
        lists[str(n)] = entry
    if len({v["n"] for v in votes}) != len(votes):
        sys.exit("two votes share a number")

    names = {v[0]: v[1] for v in GROUPS.values()}
    doc = {"chamber": "senate", "source": "Senate of Canada (sencanada.ca) and LEGISinfo",
           "sourceURL": "https://sencanada.ca/en/in-the-chamber/votes/",
           "fetched": datetime.date.fromtimestamp((RAW / "votes.html").stat().st_mtime).isoformat(),
           "parliament": int(session.group(1)), "session": int(session.group(2)), "seats": total,
           "standings": [{"party": k, "name": names[k], "seats": c} for k, c in counts.most_common()],
           "people": people, "votes": sorted(votes, key=lambda v: -v["n"]), "lists": lists,
           "bills": {k: bills[k] for k in sorted(used)}}
    (OUT / "senate.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    print(f"senate.json {(OUT / 'senate.json').stat().st_size // 1024} KB | {len(people)} senators of {total} | {dict(counts)} | "
          f"{len(votes)} votes, all adding up to the Senate's totals | {len(used)} bills | kinds {dict(collections.Counter(v['kind'] for v in votes))}")


if __name__ == "__main__":
    main()
