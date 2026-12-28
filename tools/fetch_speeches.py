#!/usr/bin/env python3
"""What each party said about each policy: speeches from Hansard, the official record of the House of Commons.

One rule for every policy and party, so nobody picks and chooses: go through the policy's recorded votes from the
newest, open the debate that led to the vote (for a bill, the first day of debate at the stage voted on), and take each
party's first three speeches of at least 400 words. A party that didn't speak there is looked for in the next vote's debate.

    python3 -I tools/fetch_speeches.py          # -> data-build/speeches.json (whole speeches, for build_speeches.py)

Downloads are kept in data-raw/hansard, one file per sitting day. The first run reads about 250 of them, a second apart.
"""
import datetime
import gzip
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "hansard"
OUT = ROOT / "data-build" / "speeches.json"
DATA = ROOT / "CanVotes" / "Resources" / "Data"
UA = {"User-Agent": "CanVotes-data/1.0"}
CURRENT = "45-1"
LAST = {"42-1": 438, "43-1": 45, "43-2": 126, "44-1": 393}      # sittings in each finished session (upper bounds)
PARTIES = {"Lib": "LIB", "CPC": "CON", "NDP": "NDP", "BQ": "BQ", "GP": "GRN", "PPC": "PPC", "Ind": "IND"}
WANT = ["LIB", "CON", "NDP", "BQ", "GRN"]
MIN_WORDS = 400       # shorter ones are questions and comments on somebody else's speech
EACH = 3
DEBATES = ("government orders", "orders of the day", "private members' business", "private members’ business")


def get(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                time.sleep(1)
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                time.sleep(1)
                return None
            if e.code in (401, 403) or attempt == 3:
                raise
        except OSError:
            if attempt == 3:
                raise
        time.sleep(15 * (attempt + 1))


def cached(path, url):
    if path.exists():
        return gzip.decompress(path.read_bytes()) or None
    raw = get(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(raw or b""))
    return raw


_parsed = {}


def hansard(session, n):
    """(date, root) of a sitting's Hansard, or None."""
    k = (session, n)
    if k not in _parsed:
        raw = cached(RAW / session / f"{n}.xml.gz",
                     f"https://www.ourcommons.ca/Content/House/{session.replace('-', '')}/Debates/{n:03d}/HAN{n:03d}-E.XML") if n > 0 else None
        val = None
        if raw:
            root = ET.fromstring(raw)
            info = {e.get("Name"): (e.text or "").strip() for e in root.iter("ExtractedItem")}
            try:
                val = (datetime.date(int(info["MetaDateNumYear"]), int(info["MetaDateNumMonth"]), int(info["MetaDateNumDay"])), root)
            except KeyError:
                print(f"no date in {session} sitting {n}: {sorted(info)}")
        if len(_parsed) > 40:
            _parsed.pop(next(iter(_parsed)))
        _parsed[k] = val
    return _parsed[k]


_dates = {}


def date_of(session, n):
    d = _dates.setdefault(session, {})
    if n not in d:
        h = hansard(session, n)
        d[n] = h[0] if h else None
    return d[n]


def sitting_on(session, day):
    """The sitting held on a date, or the last one before it, by halving the session."""
    lo, hi = 1, LAST.get(session, 400)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        d = date_of(session, mid)
        if d and d <= day:
            lo = mid
        else:
            hi = mid - 1
    return lo


def text_of(e):
    return re.sub(r"\s+", " ", "".join(e.itertext())).strip()


def norm(s):
    s = re.sub(r"[\u2010-\u2015\u2212\u2018\u2019\u201c\u201d]", " ", s)   # special hyphens, dashes and quotes
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def speaker(intervention):
    """("Laurel Collins", "NDP", "Victoria") from "Ms. Laurel Collins (Victoria, NDP)"."""
    a = intervention.find("PersonSpeaking/Affiliation")
    if a is None:
        return None
    t = text_of(a)
    m = re.match(r"(.*?)\s*\((.*),\s*([A-Za-z]+)\.?\)\s*:?$", t)
    if not m or m.group(3) not in PARTIES:
        return None
    name = re.sub(r"^((Right Hon|Hon|Mr|Mrs|Ms|Miss|Mx|Dr)\.?\s+)+", "", m.group(1)).strip()
    return name, PARTIES[m.group(3)], m.group(2).strip()


def debates_in(root):
    """Each debate on a bill or motion that day: (title, its opening words, its speeches)."""
    for order in root.iter("OrderOfBusiness"):
        t = order.find("OrderOfBusinessTitle")
        if t is None or text_of(t).lower().replace("’", "'") not in DEBATES:
            continue
        for subject in order.iter("SubjectOfBusiness"):
            title = subject.find("SubjectOfBusinessTitle")
            speeches = list(subject.iter("Intervention"))
            yield (text_of(title) if title is not None else ""), text_of(subject)[:6000], speeches


def matches(vote, bill, title, opening):
    if bill:
        return re.search(rf"\b{re.escape(bill)}\b", opening[:2500]) is not None
    o = norm(opening)
    # "Opposition Motion (Sale of gas-powered vehicles)" is headed "Opposition Motion—Sale of Gas-Powered Vehicles",
    # also where the debate resumes after question period.
    name = re.search(r"Opposition Motion \((.*)", vote["subject"])
    if name and len(norm(name.group(1))) > 8 and "opposition motion " + norm(name.group(1))[:40] in o[:600]:
        return True
    words = norm(vote.get("text") or "")
    # The motion's own words: at least half of its first runs of five words (the two records differ by a word here and there).
    w = words.split()[:40]
    runs = [" ".join(w[k:k + 5]) for k in range(len(w) - 4)]
    return len(runs) >= 8 and sum(r in o for r in runs) >= len(runs) / 2


def bill_sittings(session, bill, stage):
    """Days a bill was debated at the stage voted on, first day first."""
    raw = cached(RAW / session / f"{bill}.json.gz", f"https://www.parl.ca/legisinfo/en/bill/{session}/{bill.lower()}/json")
    if not raw:
        return []
    b = json.loads(raw)
    b = b[0] if isinstance(b, list) else b
    out = {}
    for s in b.get("BillStages", {}).get("HouseBillStages", []):
        for x in s.get("Sittings") or []:
            if "debate" in (x.get("NameEn") or "").lower() and str(x.get("Number") or "").isdigit():
                out.setdefault(s.get("BillStageNameEn") or x["NameEn"], []).append(int(x["Number"]))
    key = {"second": "second", "third": "third", "report": "report"}.get(stage)
    first = [n for k, v in out.items() if key and key in k.lower() for n in sorted(v)]
    rest = [n for k, v in out.items() for n in sorted(v) if n not in first]
    return first + rest


def stage_of(subject):
    s = subject.lower()
    return "third" if "3rd" in s or "third" in s else "second" if "2nd" in s or "second" in s else "report" if "report" in s else ""


def candidates(session, vote, bill):
    """Sitting days worth opening for a vote, best first."""
    if bill:
        days = bill_sittings(session, bill, stage_of(vote["subject"]))
        if days:
            return days[:6]
    n = sitting_on(session, datetime.date.fromisoformat(vote["date"]))
    return [n - k for k in range(0, 9) if n - k > 0]


def main():
    policies = json.loads((ROOT / "tools" / "data" / "policies.json").read_text())["policies"]
    built = json.loads((DATA / "policies.json").read_text())["sessions"]
    commons = json.loads((DATA / "commons.json").read_text())
    votes = {(s, v["n"]): v for s, d in built.items() for v in d["votes"]}
    votes.update({(CURRENT, v["n"]): v for v in commons["votes"]})
    out, none = {}, []
    for p in policies:
        found = {}
        order = sorted(p["votes"], key=lambda v: votes[(v["s"], v["n"])]["date"], reverse=True)
        for pv in order:
            if len(found) == len(WANT):
                break
            v = votes[(pv["s"], pv["n"])]
            opened = 0
            for n in candidates(pv["s"], v, v.get("bill")):
                h = hansard(pv["s"], n)
                if not h or h[0] > datetime.date.fromisoformat(v["date"]):
                    continue
                hit, here = False, {}
                for title, opening, speeches in debates_in(h[1]):
                    if not matches(v, v.get("bill"), title, opening):
                        continue
                    hit = True
                    for i in speeches:
                        who = speaker(i)
                        if not who or who[1] in found or who[1] not in WANT or len(here.get(who[1], [])) == EACH \
                                or any(x["name"] == who[0] for x in here.get(who[1], [])):
                            continue
                        paras = [text_of(x) for x in i.iter("ParaText")]
                        if sum(len(x.split()) for x in paras) < MIN_WORDS:
                            continue
                        here.setdefault(who[1], []).append({"name": who[0], "party": who[1], "of": who[2], "date": h[0].isoformat(),
                                         "debate": title, "bill": v.get("bill"), "vote": [pv["s"], pv["n"]],
                                         "url": f"https://www.ourcommons.ca/DocumentViewer/en/{pv['s']}/house/sitting-{n}/hansard#Int-{i.get('id')}",
                                         "paras": paras})
                found.update(here)
                opened += hit
                if opened == 2 or all(x in found for x in WANT[:4]):
                    break
        out[p["id"]] = [x for party in WANT for x in found.get(party, [])]
        if not found:
            none.append(p["id"])
        print(f"{p['id']:>3} {p['name'][:52]:<52} {' '.join(found)}", flush=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(f"{sum(map(len, out.values()))} speeches on {len(out) - len(none)} of {len(out)} policies; nothing for {none or '-'}")


if __name__ == "__main__":
    sys.exit(main())
