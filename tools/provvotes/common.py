"""Shared helpers for the provincial recorded-vote scripts (tools/provvotes/<code>.py).

Each script reads one legislature's published record and writes CanVotes/Resources/Data/votes-<code>.json in the
shape of commons.json and senate.json (see CommonsData in CanVotes/Commons.swift). finish() runs every check and
only then replaces the file: a failed check stops the script with exit code 1 and the previous file stays.

    python3 -I tools/provvotes/qc.py            # download what is new, then build
    python3 -I tools/provvotes/qc.py --cached   # rebuild from data-raw/provvotes/qc/ only
"""
import collections, datetime, html, json, os, pathlib, re, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request, zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
DATA = ROOT / "CanVotes" / "Resources" / "Data"
UA = "CanVotes-data/1.0"
CACHED = "--cached" in sys.argv
CAP = 150          # newest votes kept per province
KINDS = {"secondReading", "readingAmendment", "amendment", "reportStage", "thirdReading", "bill",
         "money", "throne", "opposition", "procedure", "committee", "motion"}
PARTIES = {"LIB", "CON", "NDP", "BQ", "GRN", "PPC", "IND", "OTH", "PC", "UCP", "SKP", "CAQ", "PQ", "QS", "YP", "ADQ", "NON"}
PROVINCES = {"bc": "British Columbia", "ab": "Alberta", "sk": "Saskatchewan", "mb": "Manitoba", "on": "Ontario", "qc": "Quebec",
             "nb": "New Brunswick", "ns": "Nova Scotia", "pe": "Prince Edward Island", "nl": "Newfoundland and Labrador", "yt": "Yukon"}
MONTHS = {m: i for i, m in enumerate(("january february march april may june july august september october november december").split(), 1)}
_last = [0.0]


def fail(*why):
    sys.exit("STOPPED, nothing written: " + " ".join(str(w) for w in why))


def raw(code):
    d = ROOT / "data-raw" / "provvotes" / code
    d.mkdir(parents=True, exist_ok=True)
    return d


# Sites whose robots.txt asks for longer between requests, in seconds.
DELAY = {"nslegislature.ca": 10, "www.legnb.ca": 10}


def fetch(url, data=None, headers=None, opener=None):
    """One polite request (at most one a second, or as slow as the site asks). If the server is down, two more tries."""
    wait = DELAY.get(urllib.parse.urlsplit(url).hostname, 1.0) - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA} | (headers or {}))
    for attempt in range(3):
        try:
            with (opener.open if opener else urllib.request.urlopen)(req, timeout=90) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404) or attempt == 2:
                e.add_note(f"Error fetching {url}")
                raise
        except OSError:
            if attempt == 2:
                raise
        finally:
            _last[0] = time.time()
        time.sleep((15, 60)[attempt])


def get(url, path, fresh=False, **kw):
    """The file at `path`, downloaded once. fresh=True (lists that grow) downloads it again on every run."""
    if path.exists() and (CACHED or not fresh):
        return path.read_bytes()
    if CACHED:
        fail(f"{path.name} isn't in the cache")
    body = fetch(url, **kw)
    if path.suffix == ".pdf" and b"%%EOF" not in body[-4096:]:
        body = fetch(url, **kw)     # cut short on the way?
        if b"%%EOF" not in body[-4096:]:
            body = mend_pdf(url, body)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return body


def mend_pdf(url, body):
    """Some PDFs are stored on their site without their last few lines: the list saying where each part of the file starts.
    Every page is there, so write that list again. Fails unless the file has all the pages it says it has, each complete."""
    parts = {}
    for m in re.finditer(rb"(?:^|[\r\n])(\d+) 0 obj\b", body):
        if (end := body.find(b"endobj", m.end())) >= 0:
            parts[int(m.group(1))] = body[m.end():end]
    for p in [p for p in parts.values() if re.search(rb"/Type\s*/ObjStm\b", p[:300])]:     # small parts packed together
        n, first = (int(re.search(rb"/" + k + rb"\s+(\d+)", p).group(1)) for k in (b"N", b"First"))
        inside = zlib.decompressobj().decompress(p[re.search(rb"stream\r?\n", p).end():])
        nums = [int(x) for x in inside[:first].split()[:2 * n]]
        for i in range(n):
            until = first + nums[2 * i + 3] if i < n - 1 else len(inside)
            parts.setdefault(nums[2 * i], b"\n" + inside[first + nums[2 * i + 1]:until] + b"\n")
    head = {n: p[:p.index(b"stream")] if b"stream" in p else p for n, p in parts.items()}
    root = [n for n, p in head.items() if re.search(rb"/Type\s*/Catalog\b", p)]
    pages = [n for n, p in head.items() if re.search(rb"/Type\s*/Page\b", p)]
    count = [int(re.search(rb"/Count\s+(\d+)", p).group(1)) for p in head.values() if re.search(rb"/Type\s*/Pages\b", p)]
    needs = [int(x) for n in pages for x in re.findall(rb"(\d+) 0 R", re.search(rb"/Contents\s*(\[[^\]]*\]|\d+ 0 R)", head[n]).group(1))]
    if len(root) != 1 or not count or max(count) != len(pages) or any(n not in parts for n in needs):
        fail(f"{url} is incomplete and can't be read")
    out, at, size = b"%PDF-1.7\n", {}, max(parts) + 1
    for n, p in parts.items():
        at[n] = len(out)
        out += b"%d 0 obj" % n + p + b"endobj\n"
    out += (b"xref\n0 %d\n" % size + b"".join(b"%010d 00000 n \n" % at[n] if n in at else b"0000000000 65535 f \n" for n in range(size))
            + b"trailer\n<</Size %d/Root %d 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (size, root[0], len(out)))
    print(f"  {url.rsplit('/', 1)[1]} is stored without its last lines; its {len(pages)} pages are complete and were read")
    return out


def text(b):
    return b.decode("utf-8-sig", "replace")


def plain(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.S)))
    return re.sub(r"\s+", " ", s.replace(" ", " ").replace(" ", " ")).strip()


def key(s):
    """Plain lower-case words, for comparing names: no accents, apostrophes or dashes."""
    s = unicodedata.normalize("NFKD", re.sub("[’'‘ʼ꞉]", "", s))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def iso(s):
    """"December 11, 2026" or "11 Dec 2026" -> "2026-12-11"."""
    m = re.search(r"([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})", s)
    if m and (mon := next((i for n, i in MONTHS.items() if n.startswith(m.group(1).lower())), None)):
        return datetime.date(int(m.group(3)), mon, int(m.group(2))).isoformat()
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})", s)
    mon = m and next((i for n, i in MONTHS.items() if n.startswith(m.group(2).lower())), None)
    if not mon:
        raise ValueError(f"no date in {s!r}")
    return datetime.date(int(m.group(3)), mon, int(m.group(1))).isoformat()


def pdf_text(path):
    """The text of a PDF with its layout kept, read with macOS's PDFKit (pdftext.swift) or, on other machines or with
    PDF_READER=pdfium, with pdfium (pdftext.py). Both give the same vote files. Kept as .txt."""
    out = path.with_suffix(".txt")
    if sys.platform != "darwin" or os.environ.get("PDF_READER") == "pdfium":
        import pdftext
        src = pathlib.Path(pdftext.__file__)
        if not out.exists() or out.stat().st_mtime < max(path.stat().st_mtime, src.stat().st_mtime):
            out.write_text(pdftext.pdftext(path), encoding="utf-8")
        return out.read_text(encoding="utf-8")
    exe = ROOT / "data-raw" / "provvotes" / "pdftext"
    src = pathlib.Path(__file__).resolve().parent / "pdftext.swift"
    if not out.exists() or out.stat().st_mtime < max(path.stat().st_mtime, src.stat().st_mtime):
        if not exe.exists() or exe.stat().st_mtime < src.stat().st_mtime:
            subprocess.run(["swiftc", "-O", str(src), "-o", str(exe)], check=True)
        r = subprocess.run([str(exe), str(path)], capture_output=True)
        if r.returncode:
            fail(f"{path.name}: {r.stderr.decode().strip()}")
        out.write_bytes(r.stdout)
    return out.read_text(encoding="utf-8")


# ---- who sits, and for which party on a given day

class Person(dict):
    __hash__ = object.__hash__
    __eq__ = object.__eq__

    def on(self, day):
        """(party key, party name) on that day."""
        now = (self["party"], self["partyName"])
        for since, p, name in self["spells"]:
            if since <= day:
                now = (p, name)
        return now


def election(code, index=-1):
    """(elections.json entry, results, ISO date) of the province's newest election, or an earlier one."""
    info = [e for e in json.loads((DATA / "elections.json").read_text()) if e["jurisdiction"] == code][index]
    return info, json.loads((DATA / f"{info['id']}.json").read_text()), iso(info["date"])


def person(code, name, riding, party, party_name, last=None, since="", pid=None, sitting=True, spells=()):
    """spells: [(ISO date, party, party name)], oldest first, for anyone whose party changed."""
    last = last or name.split()[-1]
    return Person(id=pid or zlib.crc32(f"{code}|{key(name)}".encode()) & 0x7FFFFFFF, name=name, last=last, honorific="",
                  party=party, partyName=party_name, riding=riding, province=PROVINCES[code], since=since,
                  sitting=sitting, spells=sorted(spells))


def current(code, lasts=(), byelections=(), changes=(), names=()):
    """Today's members from current.json.

    lasts: surnames of more than one word, or not the last word of the name.
    byelections: {riding: ISO date} for those elected after the general election.
    changes: {riding: [(ISO date, party, party name), ...]} for those whose party changed, starting with the election.
    names: {party key: party name}, for parties current.json doesn't name.
    """
    info, results, day = election(code)
    cur = json.loads((DATA / "current.json").read_text())[code]
    if cur["election"] != info["id"]:
        fail("current.json is for", cur["election"])
    long = dict(names)
    for s in results["seats"]:
        for c in s.get("candidates", []) or [s["winner"]]:
            long.setdefault(c["party"], c.get("partyName") or "")
    byelections, changes = dict(byelections), dict(changes)
    known = {m["riding"] for m in cur["members"]}
    for r in [*byelections, *changes]:
        if r not in known:
            fail("no sitting member for", r)
    by_kind = {c["riding"]: c["kind"] for c in cur["since"]}
    for r, k in by_kind.items():
        if k in ("member", "added") and r not in byelections:
            fail(f"{r} changed hands since the election and has no by-election date")
        if k == "party" and r not in changes:
            fail(f"the member for {r} changed party and has no dates")
    people = []
    for m in cur["members"]:
        name = m["name"]
        last = next((l for l in lasts if key(name).endswith(" " + key(l))), None)
        pn = m.get("partyName") or ("Independent" if m["party"] == "IND" else long.get(m["party"], ""))
        spells = changes.get(m["riding"], ())
        if spells and spells[-1][1:] != (m["party"], pn):
            fail(f"{name}: the last party change listed is to {spells[-1][1:]}, current.json has {(m['party'], pn)}")
        people.append(person(code, name, m["riding"], m["party"], pn, last=last, since=byelections.get(m["riding"], day), spells=spells))
    return people, info, day, cur["seats"]


class Names:
    """Finds the member a printed name stands for: "Smith", "G. Anderson", "Tremblay (Sainte-Rose)", "Mr. Smith"."""

    def __init__(self, people, alias=()):
        self.people, self.alias = people, {key(k): v for k, v in dict(alias).items()}

    def find(self, printed, riding=None, day=None):
        s = re.sub(r"^(Hon\.|Honourable|Mr\.?|Mrs\.?|Ms\.?|Mx\.?|Miss|Dr\.?|M\.|Mme)\s+", "", printed.strip())
        s = re.sub(r"^(Hon\.?|Honourable|Dr\.?)\s+", "", s)
        m = re.match(r"(.*?)\s*\(([^)]*)\)$", s)
        if m:
            s, riding = m.group(1), m.group(2)
        if key(printed) in self.alias or key(s) in self.alias:
            target = self.alias.get(key(printed), self.alias.get(key(s)))
            hits = [p for p in self.people if key(p["name"]) == key(target)]
        else:
            k = key(s)
            hits = [p for p in self.people if k in (key(p["last"]), key(p["name"]))]
            if not hits:   # "G. Anderson", "Smith, Mark"
                a = re.match(r"([A-Z])[A-Za-z]{0,2}\.\s*(.+)$", s)
                b = re.match(r"([^,]+),\s*(\S+)", s)
                first, last = (a.group(1), a.group(2)) if a else (b.group(2), b.group(1)) if b else (None, None)
                if last:
                    hits = [p for p in self.people if key(p["last"]) == key(last) and key(p["name"]).startswith(key(first))]
        if day:
            hits = [p for p in hits if p.get("from", "") <= day <= p.get("to", "9999")]
        if riding and len(hits) > 1:
            hits = [p for p in hits if key(p["riding"]) == key(riding)]
        if len(hits) != 1:
            fail(f"{printed!r}{' on ' + day if day else ''} matches {[p['name'] for p in hits] or 'nobody'}")
        return hits[0]


# ---- the file

def tidy(s):
    return re.sub(r"\s+", " ", s).strip()


def against(a, n):
    """Is `a` the smaller side, and at most a quarter of the party's votes? (Same rule as build_commons.py.)"""
    return n > a and a * 4 <= a + n


def finish(code, people, votes, *, file=None, source, source_url, fetched, parliament, session, seats, start, end=None, bills=None, note=""):
    """Check everything and write the file. `note` is shown under the list in the app: what these votes leave out. Each vote: date, title, subject, kind, type, yeas, nays (as printed), yes, no
    (lists of people), and optionally passed (as printed), paired, abstained, pr, ab, mover (a person or a name), link,
    journals, text, bill, no_ (the legislature's own number), casting (True where the Speaker broke a tie)."""
    file = file or f"votes-{code}.json"
    bills = bills or {}
    end = end or datetime.date.today().isoformat()
    sitting = [p for p in people if p["sitting"]]
    sitting.sort(key=lambda p: (key(p["last"]), key(p["name"])))
    index = {id(p): i for i, p in enumerate(sitting)}
    if len({p["id"] for p in people}) != len(people):
        fail("two members share an id")
    if not len(sitting) <= seats or len(sitting) < seats - 5:
        fail(f"{len(sitting)} members for {seats} seats")
    for p in people:
        if p["party"] not in PARTIES or not p["partyName"] or any(s[1] not in PARTIES for s in p["spells"]):
            fail(f"{p['name']}: party {p['party']!r} {p['partyName']!r}")

    votes = sorted(votes, key=lambda v: v["date"])     # the caller gives each day's votes in the order they were held
    total = len(votes)
    seq, rows, lists, used = collections.Counter(), [], {}, set()
    for v in votes:
        day, where = v["date"], f"vote of {v['date']} ({v['title'][:70]})"
        seq[day] += 1
        n = int(day.replace("-", "")) * 100 + seq[day]
        if not start <= day <= end:
            fail(f"{where}: outside {start} to {end}")
        if v["kind"] not in KINDS or not v["title"] or not v["subject"]:
            fail(f"{where}: kind {v['kind']!r}, subject {v['subject']!r}")
        sides = {"a": v["yes"], "n": v["no"], "pr": v.get("pr") or [], "ab": v.get("ab") or []}
        everyone = [id(p) for s in sides.values() for p in s]
        if len(set(everyone)) != len(everyone):
            twice = [p["name"] for s in sides.values() for p in s if everyone.count(id(p)) > 1]
            fail(f"{where}: listed twice: {sorted(set(twice))}")
        if (len(v["yes"]), len(v["no"])) != (v["yeas"], v["nays"]):
            fail(f"{where}: the lists have {len(v['yes'])}-{len(v['no'])} names, the printed total is {v['yeas']}-{v['nays']}")
        if v.get("abstained") is not None and len(sides["ab"]) != v["abstained"]:
            fail(f"{where}: {len(sides['ab'])} abstentions listed, {v['abstained']} printed")
        ahead = v["yeas"] > v["nays"]
        passed = v.get("passed", ahead)
        if v["yeas"] == v["nays"]:
            if v.get("casting") is None:
                fail(f"{where}: a tie with no casting vote recorded")
            passed = v["casting"]
        elif passed != ahead and not v.get("special"):
            fail(f"{where}: printed as {'passed' if passed else 'not passed'} on {v['yeas']}-{v['nays']}")

        tally = {}
        for side, who in sides.items():
            for p in who:
                k, name = p.on(day)
                t = tally.setdefault((k, name), {"party": k, "name": name if k == "OTH" else "", "a": 0, "n": 0, "p": 0})
                f = "p" if side == "pr" else side
                t[f] = t.get(f, 0) + 1
        rebels, former = [], []
        for side in ("a", "n"):
            for p in sides[side]:
                k, name = p.on(day)
                t = tally[(k, name)]
                if k not in ("IND", "NON") and against(t[side], t["n" if side == "a" else "a"]):
                    if p["sitting"]:
                        rebels.append(index[id(p)])
                    else:
                        former.append([p["name"], k, name, p["riding"], side])
        merged = {}
        for t in tally.values():       # parties the app has a name for are one row each
            m = merged.setdefault((t["party"], t["name"]), {"party": t["party"], "name": t["name"], "a": 0, "n": 0, "p": 0})
            for f in ("a", "n", "p", "ab"):
                if f in t:
                    m[f] = m.get(f, 0) + t[f]
        ids = lambda who: sorted(index[id(p)] for p in who if p["sitting"])
        entry = {"a": ids(sides["a"]), "n": ids(sides["n"]),
                 "p": sorted(merged.values(), key=lambda t: -(t["a"] + t["n"] + t["p"] + t.get("ab", 0)))}
        for k, val in (("pr", ids(sides["pr"])), ("ab", ids(sides["ab"])), ("r", sorted(rebels)), ("x", former)):
            if val:
                entry[k] = val
        if any(sum(t.get(f, 0) for t in entry["p"]) != len(sides[s]) for f, s in (("a", "a"), ("n", "n"), ("p", "pr"), ("ab", "ab"))):
            fail(f"{where}: the party totals don't add up")
        lists[str(n)] = entry
        mover = v.get("mover") or ""
        row = {"n": n, "date": day, "time": v.get("time", ""), "title": tidy(v["title"]), "subject": tidy(v["subject"]), "kind": v["kind"],
               "type": v.get("type", ""), "result": "Agreed To" if passed else "Negatived",
               "passed": passed, "yeas": v["yeas"], "nays": v["nays"], "paired": v.get("paired", len(sides["pr"])),
               "mover": "", "moverId": 0, "moverParty": "", "moverPartyName": ""}
        if isinstance(mover, Person):
            k, name = mover.on(day)
            row |= {"mover": mover["name"], "moverId": mover["id"], "moverParty": k, "moverPartyName": name}
        elif mover:
            row["mover"] = mover
        for k in ("text", "journals", "bill", "abstained", "link", "no"):
            if v.get("no_" if k == "no" else k) not in (None, ""):
                row[k] = v["no_" if k == "no" else k]
        if row.get("bill"):
            if row["bill"] in bills:
                used.add(row["bill"])
            elif bills:
                fail(f"{where}: no details for bill {row['bill']}")
        rows.append(row)
    rows = sorted(rows, key=lambda r: -r["n"])[:CAP]
    keep = {str(r["n"]) for r in rows}
    used = {r["bill"] for r in rows if r.get("bill") in bills}
    standings = collections.Counter((p["party"], p["partyName"]) for p in sitting)
    grouped = {}
    for (k, name), c in standings.items():
        g = grouped.setdefault((k, name if k == "OTH" else ""), {"party": k, "name": name, "seats": 0})
        g["seats"] += c
    doc = {"chamber": code, "source": source, "sourceURL": source_url, "fetched": fetched, "parliament": parliament, "session": session,
           "seats": seats, "standings": sorted(grouped.values(), key=lambda g: -g["seats"]),
           "people": [{k: p[k] for k in ("id", "name", "last", "honorific", "party", "partyName", "riding", "province", "since")}
                      | ({"link": p["link"]} if p.get("link") else {}) for p in sitting],
           "votes": rows, "lists": {k: v for k, v in lists.items() if k in keep}, "bills": {k: bills[k] for k in sorted(used)}}
    if note:
        doc["note"] = note
    out = DATA / file
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out)
    print(f"{file} {out.stat().st_size // 1024} KB | {len(sitting)} of {seats} members | "
          + ", ".join(f"{g['party'] if g['party'] != 'OTH' else g['name']} {g['seats']}" for g in doc["standings"])
          + f" | {len(rows)} votes" + (f" (of {total})" if total > len(rows) else "")
          + (f", {rows[-1]['date']} to {rows[0]['date']}" if rows else "")
          + f" | every list adds up to the printed totals | {sum(r['passed'] for r in rows)} passed | {len(used)} bills"
          + f" | kinds {dict(collections.Counter(r['kind'] for r in rows).most_common())}")
    return doc


def bill(number, title, url, *, status="", defeated=False, assent=None, passed=None, government=False, kind=""):
    """A Bill for the app. Provinces have one house, so `reached` is 1 introduced, 2 passed by the legislature (third
    reading, dated by `passed`), 3 royal assent (dated by `assent`)."""
    b = {"id": number, "title": title, "short": "", "government": government, "type": kind, "status": status, "senateFirst": False,
         "oneHouse": True, "reached": 3 if assent else 2 if passed else 1, "defeated": defeated, "url": url}
    if passed:
        b["passedHouse"] = passed
    if assent:
        b["assent"] = assent
    return b
