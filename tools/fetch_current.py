#!/usr/bin/env python3
"""Who sits in each provincial and territorial legislature today -> CanVotes/Resources/Data/current.json.

    python3 -I tools/fetch_current.py            # download, then build
    python3 -I tools/fetch_current.py --cached   # rebuild from data-raw/current/

Each list is the legislature's own page, except Manitoba, Ontario, Prince Edward Island, Yukon and the Northwest
Territories, whose sites refuse automated requests, AI tools or GitHub's servers; those five use the member tables on
Wikipedia (CC BY-SA 4.0). The House of Commons and the Senate have their own files (commons.json, senate.json).

Every member is matched to a riding from the newest election, and compared with who won it, which gives the
app its "changed since the election" list. A legislature that fails its checks keeps its previous entry and the
script exits 1.
"""
import collections, datetime, html, json, pathlib, re, sys, time, unicodedata, urllib.error, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "current"
DATA = ROOT / "CanVotes" / "Resources" / "Data"
OUT = DATA / "current.json"
UA = "CanVotes-data/1.0"
WIKI = "https://en.wikipedia.org/w/index.php?action=raw&title="
BC_QUERY = {"query": "{allParliaments(last:1,orderBy:NUMBER_ASC){nodes{number memberParliamentsByParliamentId(condition:{active:true}){nodes{"
                     "memberByMemberId{firstName lastName} partyByPartyId{name} constituencyByConstituencyId{name}}}}}}"}

# code: (file, address the script reads, page a reader can open, who publishes it)
SOURCES = {
    "bc": ("bc.json", "https://lims.leg.bc.ca/graphql", "https://www.leg.bc.ca/members", "Legislative Assembly of British Columbia"),
    "ab": ("ab.csv", "https://www.assembly.ab.ca/txt/mla_home/contacts.csv", "https://www.assembly.ab.ca/members/members-of-the-legislative-assembly", "Legislative Assembly of Alberta"),
    "sk": ("sk.html", "https://www.legassembly.sk.ca/mlas/", "https://www.legassembly.sk.ca/mlas/", "Legislative Assembly of Saskatchewan"),
    "mb": ("mb.txt", WIKI + "43rd_Manitoba_Legislature", "https://en.wikipedia.org/wiki/43rd_Manitoba_Legislature", "Wikipedia"),
    "on": ("on.txt", WIKI + "44th_Parliament_of_Ontario", "https://en.wikipedia.org/wiki/44th_Parliament_of_Ontario", "Wikipedia"),
    "qc": ("qc.html", "https://www.assnat.qc.ca/en/deputes/index.html", "https://www.assnat.qc.ca/en/deputes/index.html", "National Assembly of Quebec"),
    "nb": ("nb.html", "https://www.legnb.ca/en/members/current", "https://www.legnb.ca/en/members/current", "Legislative Assembly of New Brunswick"),
    "ns": ("ns.html", "https://nslegislature.ca/members/profiles", "https://nslegislature.ca/members/profiles", "Nova Scotia House of Assembly"),
    "pe": ("pe.txt", WIKI + "67th_General_Assembly_of_Prince_Edward_Island", "https://en.wikipedia.org/wiki/67th_General_Assembly_of_Prince_Edward_Island", "Wikipedia"),
    "nl": ("nl.js", "https://www.assembly.nl.ca/js/members-index.js", "https://www.assembly.nl.ca/Members/members.aspx", "Newfoundland and Labrador House of Assembly"),
    "yt": ("yt.txt", WIKI + "Yukon_Legislative_Assembly", "https://en.wikipedia.org/wiki/Yukon_Legislative_Assembly", "Wikipedia"),
    "nt": ("nt.txt", WIKI + "20th_Northwest_Territories_Legislative_Assembly", "https://en.wikipedia.org/wiki/20th_Northwest_Territories_Legislative_Assembly", "Wikipedia"),
    "nu": ("nu.html", "https://www.assembly.nu.ca/members/mla", "https://www.assembly.nu.ca/members/mla", "Legislative Assembly of Nunavut"),
}
# (text in the source's party label, lower case) -> party key, tried in order.
PARTIES = [("united conservative", "UCP"), ("ucp", "UCP"), ("uc", "UCP"), ("progressive conservative", "PC"), ("saskatchewan party", "SKP"),
           ("government caucus", "SKP"), ("opposition caucus", "NDP"), ("independent", "IND"), ("ind", "IND"),
           ("new democratic", "NDP"), ("ndp", "NDP"),
           ("new democrat", "NDP"), ("liberal", "LIB"), ("green", "GRN"), ("coalition avenir", "CAQ"), ("parti québécois", "PQ"),
           ("québec solidaire", "QS"), ("yukon", "YP"), ("parti conservateur", "CON"), ("conservative", "CON"), ("pc", "PC")]
# What an abbreviation the source uses stands for.
SPELLED = {"PTP": "Progressive Tory Party", "IND LIB": "Independent Liberal"}
# Names Wikipedia spells differently from the legislature's own list, as it spelled them on 29 Dec 2026.
OFFICIAL = {"nt": {"R. J. Simpson": "R.J. Simpson", "Jane Armstrong": "Jane Weyallon Armstrong", "Jay MacDonald": "Jay Macdonald"}}
# Ridings added since the election by a change to the law, so they aren't in its results.
ADDED = {"ns": {"Chéticamp-Margarees-Pleasant Bay": "New riding, first filled at a by-election on 23 Jun 2026"}}


def plain(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", s).strip()


def key(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s.replace("'", "")).split())


def party_of(label):
    low = label.lower()
    return next((p for text, p in PARTIES if (low == text if len(text) < 4 else text in low)), "OTH")


def tidy(name):
    """"KINEW, Hon. Wab" / "Houston, Hon. Tim" / "Hon. Scott Moe" -> "Wab Kinew"."""
    if "," in name:
        last, first = [p.strip() for p in name.split(",", 1)]
        if last.isupper():
            last = re.sub(r"[^\W\d_]+", lambda m: m.group(0).capitalize(), last)
            last = re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), last)
        name = f"{first} {last}"
    name = re.sub(r"^(K\.?C\.?),? ", "", name)     # "McKee, K.C., Robert"
    name = re.sub(r"\b(The |Right )?(Hon\.|Honourable|Hon)\s+|\bDr\.\s+|^KC |,? ?(K\.?C\.?|ECA|MLA|MHA)$", "", name)
    return re.sub(r"\s+", " ", name).strip()


def fetch(code):
    file, url, _, _ = SOURCES[code]
    data = json.dumps(BC_QUERY).encode() if code == "bc" else None
    headers = {"User-Agent": UA} | ({"Content-Type": "application/json"} if data else {})
    for wait in (15, 60, None):     # a server that is down or drops the connection gets two more tries; a refusal doesn't
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=60) as r:
                (RAW / file).write_bytes(r.read())
            return
        except OSError as e:
            if wait is None or (isinstance(e, urllib.error.HTTPError) and e.code < 500):
                raise
        time.sleep(wait)


def wiki_name(cell):
    m = re.search(r"\{\{ ?[Ss]ort ?name\|([^|}]*)\|([^|}]*)", cell)
    if m:
        return f"{m.group(1).strip()} {m.group(2).strip()}"
    cell = re.sub(r"\{\{[^{}]*\}\}|<ref.*?</ref>|<ref[^>]*/>", "", cell)
    m = re.search(r"\[\[(?:[^\]|]*\|)?([^\]|]*)\]\]", cell)
    return re.sub(r"'{2,}|<[^>]+>|†", "", m.group(1) if m else cell).strip()


def wiki_text(cell):
    cell = re.sub(r"\{\{small\|([^{}]*)\}\}", r"\1", cell)
    cell = re.sub(r'^\s*(?:[\w-]+ ?= ?"[^"]*"\s*)+\|(?!\|)', "", cell)
    cell = re.sub(r"\{\{[^{}]*\}\}|<ref.*?</ref>|<ref[^>]*/>", "", cell)
    return re.sub(r"'{2,}|<[^>]+>", "", re.sub(r"\[\[(?:[^\]|]*\|)?([^\]|]*)\]\]", r"\1", cell)).strip()


def wiki_rows(text, start, order):
    """Rows of the member table after `start` as {name, party, riding, note}, keeping only the newest person listed for
    each riding (these tables list a member who left above whoever replaced them)."""
    at = text.index(start)
    table = text[at if start.startswith("!") else text.index("{|", at):]
    table = table[:table.index("\n|}")]
    rows, spans = {}, {}
    for chunk in re.split(r"\n\|-[^\n]*|(?=\n\{\{Canadian party colour\|\w+\|[^|}]*\|row\}\})", table)[1:]:
        shaded = "|background}}" in chunk     # Ontario's first cell is only a colour
        chunk = re.sub(r"\{\{Canadian party colour\|\w+\|[^|}]*\|(row|background)\}\}(\s*\|)?", "", chunk)
        cells = []
        for line in chunk.strip().split("\n"):
            if line.startswith("!") or not line.strip():
                continue
            cells += re.split(r"\|\||(?<=\n)\|", re.sub(r"^\|+", "", line.strip()))
        out = []
        for c in cells:
            m = re.match(r'\s*rowspan ?= ?"?(\d+)"?[^|]*\|(?!\|)', c)
            out.append((int(m.group(1)) if m else 1, c[m.end():] if m else c))
        while out and not out[0][1].strip() and (shaded or len(out) > len(order)):
            out.pop(0)
            shaded = False
        row, i = {}, 0
        for col in order:
            if spans.get(col, (0,))[0] > 0:
                n, v = spans[col]
                spans[col] = (n - 1, v)
                row[col] = v
                continue
            if i >= len(out):
                break
            n, v = out[i]
            i += 1
            if n > 1:
                spans[col] = (n - 1, v)
            row[col] = v
        if all(col in row for col in order):
            row["note"] = " ".join(v for _, v in out[i:]) + " " + row["name"]
            rows[key(wiki_text(row["riding"]))] = row     # a later row for the same riding replaces the earlier one
    return list(rows.values())


def parse(code):
    file = SOURCES[code][0]
    text = (RAW / file).read_text(encoding="utf-8-sig", errors="replace")
    out = []   # (name, party label, riding)
    if code == "bc":
        for n in json.loads(text)["data"]["allParliaments"]["nodes"][0]["memberParliamentsByParliamentId"]["nodes"]:
            m = n["memberByMemberId"]
            out.append((f"{m['firstName']} {m['lastName']}", n["partyByPartyId"]["name"], n["constituencyByConstituencyId"]["name"]))
    elif code == "ab":
        import csv, io
        body = text[text.index('"Constituency Number"'):]
        for r in csv.DictReader(io.StringIO(body)):
            if r.get("MLA Last Name"):
                out.append((f"{r['MLA First Name']} {r['MLA Last Name']}", r["Caucus"], r["Constituency Name"]))
    elif code == "sk":
        for m in re.finditer(r'class="mla-name">(.*?)</td>\s*<td class="mla-party">(.*?)</td>\s*<td>(.*?)</td>', text, re.S):
            out.append(tuple(plain(x) for x in m.groups()))
    elif code == "qc":
        for m in re.finditer(r'<td>\s*<a href="/en/deputes/[^"]+">(.*?)</a>\s*</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>', text, re.S):
            n, r, p = (plain(x) for x in m.groups())
            out.append((n, p, r))
    elif code == "nb":
        for m in re.finditer(r"<h3>([^<]*,[^<]*)</h3>.*?member-card-party-dot[^>]*></div>(.*?)</li>.*?<span>(.*?)</span>", text, re.S):
            out.append(tuple(plain(x) for x in m.groups()))
    elif code == "ns":
        for m in re.finditer(r'<a href="/members/profiles/[^"]+">([^<]+)</a>.*?class="party-name">(.*?)</div>.*?field-constituency">\s*<div[^>]*>(.*?)</div>', text, re.S):
            out.append(tuple(plain(x) for x in m.groups()))
    elif code == "nl":
        for m in re.finditer(r"name: '(.*?)',\s*\n\s*district: '(.*?)',\s*\n\s*party: '(.*?)'", text):
            n, r, p = (plain(x.replace("\\'", "'")) for x in m.groups())
            out.append((n, p, r))
    elif code == "nu":
        seen = set()
        for m in re.finditer(r'views-field-field-member-name"><strong class="field-content">(.*?)</strong>.*?Constituency: </strong><div class="field-content">(.*?)</div>', text, re.S):
            n, r = plain(m.group(1)), plain(m.group(2))
            if key(r) not in seen:
                seen.add(key(r))
                out.append((n, "", r))
    else:
        start, order = {"mb": ("== Members of the 43rd Legislative Assembly ==", ("name", "party", "riding")),
                        "on": ("! class=unsortable|\n! Electoral district !! Member", ("riding", "name", "party")),
                        "pe": ("==Members of the General Assembly==", ("name", "party", "riding")),
                        "yt": ("==Current members==", ("name", "party", "riding")),
                        "nt": ("== Membership ==", ("name", "riding"))}[code]     # no parties
        for r in wiki_rows(text, start, order):
            if re.search(r"Resignation:|\([Uu]ntil |Death:|Died", r["note"]):
                continue     # left, and nobody listed after them: vacant
            out.append((wiki_name(r["name"]), wiki_text(r.get("party", "")), wiki_text(r["riding"])))
    return out


def same_person(a, b):
    a, b = key(a).split(), key(b).split()
    return bool(a and b) and (a[-1] == b[-1] or a == b or len(set(a) & set(b)) >= 2)


def build(code, elections, old, today):
    info = [e for e in elections if e["jurisdiction"] == code][-1]
    election = json.loads((DATA / f"{info['id']}.json").read_text())
    ridings = {key(s["name"]): s for s in election["seats"]}
    no_parties = code in ("nt", "nu")
    members, problems = [], []
    for name, label, riding in parse(code):
        seat = ridings.get(key(riding))
        if not seat:
            close = [s for k, s in ridings.items() if k.replace(" ", "") == key(riding).replace(" ", "")]
            seat = close[0] if len(close) == 1 else None
        added = next((r for r in ADDED.get(code, {}) if key(r) == key(riding)), None)
        if not seat and not added:
            problems.append(f"no riding called {riding!r}")
            continue
        p = "NON" if no_parties else party_of(label)
        name = tidy(name)
        row = {"name": OFFICIAL.get(code, {}).get(name, name), "riding": added or seat["name"], "party": p}
        if p == "OTH" or label in SPELLED:
            row["partyName"] = SPELLED.get(label, label)
        members.append(row)
    total = info["seatCount"] + len(ADDED.get(code, {}))
    per = collections.Counter(m["riding"] for m in members)
    problems += [f"two members for {r}" for r, n in per.items() if n > 1]
    if len(members) > total or len(members) < total - 5:
        problems.append(f"{len(members)} members for {total} seats")
    if any(not 4 <= len(m["name"]) <= 50 for m in members):
        problems.append("a name looks wrong")
    if problems:
        raise ValueError("; ".join(problems[:6]))

    # Compared with election night: seats now empty, held by someone else, or whose member sits elsewhere.
    # Judged by name as well as by party, so a by-election held by the same party still shows.
    now = {m["riding"]: m for m in members}
    since = []
    for s in election["seats"]:
        w = s.get("winner")
        if not w:
            continue
        m = now.get(s["name"])
        was = {"name": w["name"], "party": w["party"], "partyName": w["partyName"]}
        if not m:
            since.append({"riding": s["name"], "was": was, "kind": "vacant"})
        elif not same_person(m["name"], w["name"]):
            since.append({"riding": s["name"], "was": was, "now": m, "kind": "member"})
        elif m["party"] != w["party"]:
            since.append({"riding": s["name"], "was": was, "now": m, "kind": "party"})
    since += [{"riding": r, "now": now.get(r), "kind": "added", "note": why} for r, why in ADDED.get(code, {}).items()]
    _, _, page, publisher = SOURCES[code]
    entry = {"members": sorted(members, key=lambda m: m["riding"]), "seats": total, "election": info["id"],
             "checked": today, "source": publisher, "sourceURL": page, "since": since}
    print(f"{code}: {len(members)} of {total} | " + ", ".join(f"{p} {n}" for p, n in collections.Counter(m['party'] for m in members).most_common())
          + (" | since the election: " + "; ".join(
              f"{c['riding']}: " + (f"{c['was']['name']} ({c['was']['party']}) -> " if "was" in c else "new riding -> ") + (f"{c['now']['name']} ({c['now']['party']})" if c.get("now") else "vacant")
              for c in since) if since else ""))
    return entry


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    cached = "--cached" in sys.argv
    only = [a for a in sys.argv[1:] if not a.startswith("-")]
    elections = json.loads((DATA / "elections.json").read_text())
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    bad = 0
    for code in only or SOURCES:
        try:
            if not cached:
                fetch(code)
                time.sleep(1)
            day = datetime.date.fromtimestamp((RAW / SOURCES[code][0]).stat().st_mtime).isoformat()
            data[code] = build(code, elections, data.get(code), day)
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f"{code}: KEPT THE OLD LIST ({e})", file=sys.stderr)
    OUT.write_text(json.dumps({k: data[k] for k in SOURCES if k in data}, ensure_ascii=False, separators=(",", ":")))
    print(f"current.json {OUT.stat().st_size // 1024} KB, {len(data)} legislatures")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
