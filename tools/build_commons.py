#!/usr/bin/env python3
"""Build CanVotes/Resources/Data/commons.json from data-raw/commons/ (see fetch_commons.py). Run with python3 -I.

One file holds everything the Votes section shows: sitting MPs, party standings, every recorded vote
(division) this session with how each MP voted, and the bills those votes were about.
"""
import collections, datetime, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "commons"
OUT = ROOT / "CanVotes" / "Resources" / "Data"

CAUCUS = {"Liberal": "LIB", "Conservative": "CON", "Bloc Québécois": "BQ", "NDP": "NDP",
          "Green Party": "GRN", "Independent": "IND"}


def party(caucus):
    """(party key, name to show when the key is OTH)."""
    key = CAUCUS.get(caucus, "OTH")
    return key, ("" if key != "OTH" else caucus)


PROVINCES = {"NL": "Newfoundland and Labrador", "PE": "Prince Edward Island", "NS": "Nova Scotia",
             "NB": "New Brunswick", "QC": "Quebec", "ON": "Ontario", "MB": "Manitoba", "SK": "Saskatchewan",
             "AB": "Alberta", "BC": "British Columbia", "YT": "Yukon", "NT": "Northwest Territories", "NU": "Nunavut"}


def name_key(name):
    import unicodedata
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z]", " ", plain).split())


def records(xml, tag):
    out = []
    for block in re.findall(rf"<{tag}>(.*?)</{tag}>", xml, re.S):
        row = {}
        for k, v in re.findall(r"<(\w+)>(.*?)</\1>", block, re.S):
            row[k] = (v.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
                       .replace("&quot;", '"').replace("&apos;", "'").strip())
        out.append(row)
    return out


def read(path):
    return path.read_text(encoding="utf-8-sig")


def kind_of(subject, doc_type, has_bill):
    s = subject.lower()
    if any(w in s for w in ("time allocation", "closure", "adjourn", "orders of the day")) or doc_type == "Government Business":
        return "procedure"
    if "senate amendments" in s:
        return "senateAmendments"
    if "reasoned amendment" in s or "hoist amendment" in s or "recommittal" in s:
        return "readingAmendment"
    if doc_type == "Report Stage" or "report stage amendment" in s or "report stage motion" in s:
        return "amendment"
    if s.startswith("concurrence at report stage"):
        return "reportStage"
    if s.startswith("2nd reading"):
        return "secondReading"
    if s.startswith("3rd reading"):
        return "thirdReading"
    if s.startswith("opposition motion"):
        return "opposition"
    if doc_type == "Address in Reply":
        return "throne"
    if doc_type in ("Supply", "Ways and means"):
        return "money"
    if "report of the standing" in s or "report of the special" in s:
        return "committee"
    if has_bill and doc_type == "Legislative Process":
        return "bill"
    return "motion"


STAGE = {"secondReading": "second reading", "thirdReading": "third reading", "reportStage": "report stage",
         "senateAmendments": "Senate amendments"}


def title_of(subject, kind, bill):
    """A shorter heading than the official subject, which repeats the bill's long title."""
    if bill:
        name = f"{bill['short'] or bill['title']} ({bill['id']})"
        tail = re.findall(r"\((reasoned amendment|hoist amendment|recommittal to a committee|report stage amendment|report stage motion|amendment|subamendment)\)", subject)
        motion = re.search(r"\(Motion (?:No\. )?(\d+)\)", subject)
        s = subject.lower()
        if kind in STAGE:
            what = STAGE[kind]
        elif "time allocation" in s:
            what = "time limit on debate"
        elif s.startswith("government business"):
            what = "how the bill is dealt with" + (f" ({tail[-1]})" if tail else "")
        elif tail:
            what = tail[-1] + (f", motion {motion.group(1)}" if motion else "")
        else:
            what = ""
        return f"{name} — {what}" if what else name
    m = re.match(r"Opposition Motion \((.*)\)$", subject)
    if m:
        inner = m.group(1).replace(") (", ", ")
        return f"Opposition motion: {inner}"
    return subject


def bill_info(b):
    def day(k):
        v = b.get(k)
        return v[:10] if v else None
    senate_first = bool(b.get("IsSenateBill"))
    house, senate, law = day("PassedHouseThirdReadingDateTime"), day("PassedSenateThirdReadingDateTime"), day("ReceivedRoyalAssentDateTime")
    first, second = (senate, house) if senate_first else (house, senate)
    reached = 4 if law else 3 if (first and second) else 2 if first else 1
    status = b.get("StatusNameEn") or ""
    out = {
        "id": b["NumberCode"], "title": b.get("LongTitleEn") or "", "short": b.get("ShortTitleEn") or "",
        "government": "Government" in (b.get("BillDocumentTypeNameEn") or ""),
        "type": (b.get("BillDocumentTypeNameEn") or "").replace("\u2019", "'"),
        "status": status, "senateFirst": senate_first, "reached": reached,
        "defeated": "defeated" in status.lower() or "not proceeded" in status.lower(),
        "passedHouse": house, "passedSenate": senate, "assent": law,
        "url": f"https://www.parl.ca/legisinfo/en/bill/{b['ParliamentNumber']}-{b['SessionNumber']}/{b['NumberCode'].lower()}",
    }
    return out


def main():
    members = records(read(RAW / "members.xml"), "MemberOfParliament")
    people, index = [], {}
    for m in sorted(members, key=lambda m: (m["PersonOfficialLastName"], m["PersonOfficialFirstName"])):
        key, other = party(m["CaucusShortName"])
        index[int(m["PersonId"])] = len(people)
        people.append({"id": int(m["PersonId"]), "name": f"{m['PersonOfficialFirstName']} {m['PersonOfficialLastName']}",
                       "last": m["PersonOfficialLastName"], "honorific": m.get("PersonShortHonorific", ""),
                       "party": key, "partyName": other or m["CaucusShortName"], "riding": m["ConstituencyName"],
                       "province": m["ConstituencyProvinceTerritoryName"], "since": m["FromDateTime"][:10]})

    all_bills = json.loads(read(RAW / "bills.json"))
    bills = {b["NumberCode"]: bill_info(b) for b in all_bills}

    votes, lists, missing, used_bills = [], {}, [], set()
    for v in records(read(RAW / "votes.xml"), "Vote"):
        n = int(v["DecisionDivisionNumber"])
        subject = re.sub(r"\s+", " ", v["DecisionDivisionSubject"])
        code = v.get("BillNumberCode", "")
        bill = bills.get(code)
        kind = kind_of(subject, v["DecisionDivisionDocumentTypeName"], bool(bill))
        meta_path = RAW / "meta" / f"{n}.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        sp = meta.get("sponsor") or {}
        sp_key, sp_other = party(sp.get("party", "")) if sp.get("party") else ("", "")
        row = {"n": n, "date": v["DecisionEventDateTime"][:10], "time": v["DecisionEventDateTime"][11:16],
               "title": title_of(subject, kind, bill), "subject": subject, "kind": kind,
               "type": v["DecisionDivisionDocumentTypeName"], "result": v["DecisionResultName"],
               "passed": v["DecisionResultName"] == "Agreed To",
               "yeas": int(v["DecisionDivisionNumberOfYeas"]), "nays": int(v["DecisionDivisionNumberOfNays"]),
               "paired": int(v["DecisionDivisionNumberOfPaired"]),
               "mover": sp.get("name", ""), "moverId": sp.get("id", 0), "moverParty": sp_key,
               "moverPartyName": sp_other or sp.get("party", "")}
        if meta.get("text"):
            row["text"] = meta["text"]
        if meta.get("journals"):
            row["journals"] = meta["journals"]
        if bill:
            row["bill"] = code
            used_bills.add(code)
        votes.append(row)

        path = RAW / "votes" / f"{n}.xml"
        if not path.exists():
            missing.append(n)
            continue
        yes, no, pair, former = [], [], [], []
        tally = collections.OrderedDict()
        side = {}   # person id -> (party label, "a"/"n")
        for p in records(read(path), "VoteParticipant"):
            pid = int(p["PersonId"])
            key, other = party(p["CaucusShortName"])
            t = tally.setdefault((key, other), {"party": key, "name": other, "a": 0, "n": 0, "p": 0})
            value = p["VoteValueName"]
            if value == "Paired":
                t["p"] += 1
                if pid in index:
                    pair.append(index[pid])
                continue
            s = "a" if value == "Yea" else "n"
            t[s] += 1
            side[pid] = ((key, other), s, p)
            if pid in index:
                (yes if s == "a" else no).append(index[pid])
        # Against their party: on the smaller side, where that side is at most a quarter of the party's votes
        # (when a party splits more evenly than that it was a free vote in practice, so nobody is singled out).
        rebels = []
        for pid, (label, s, p) in side.items():
            t = tally[label]
            mine, theirs = t[s], t["n" if s == "a" else "a"]
            if label[0] != "IND" and theirs > mine and mine * 4 <= mine + theirs:
                if pid in index:
                    rebels.append(index[pid])
                else:
                    former.append([f"{p['PersonOfficialFirstName']} {p['PersonOfficialLastName']}", label[0],
                                   label[1] or p["CaucusShortName"], p["ConstituencyName"], s])
        entry = {"a": sorted(yes), "n": sorted(no),
                 "p": sorted(tally.values(), key=lambda t: -(t["a"] + t["n"] + t["p"]))}
        if pair:
            entry["pr"] = sorted(pair)
        if rebels:
            entry["r"] = sorted(rebels)
        if former:
            entry["x"] = former
        if (row["yeas"], row["nays"]) != (sum(t["a"] for t in tally.values()), sum(t["n"] for t in tally.values())):
            print(f"  vote {n}: member list gives {sum(t['a'] for t in tally.values())}-{sum(t['n'] for t in tally.values())}, "
                  f"official count {row['yeas']}-{row['nays']}", file=sys.stderr)
        lists[str(n)] = entry

    standings = collections.Counter((p["party"], p["partyName"]) for p in people)
    elections = json.loads((OUT / "elections.json").read_text())
    newest = json.loads((OUT / f"{[e for e in elections if e['jurisdiction'] == 'federal'][-1]['id']}.json").read_text())
    riding_names = {s["name"] for s in newest["seats"]}
    seats = len(newest["seats"])
    # Some ridings were renamed after the election. Find those by their MP: the riding in the same province
    # whose winner has the same name. `seat` is then the name the election results use.
    by_winner = {(PROVINCES.get(s["region"], s["region"]), name_key(s["winner"]["name"])): s["name"] for s in newest["seats"]}
    unmatched = []
    for p in people:
        if p["riding"] in riding_names:
            continue
        old = by_winner.get((p["province"], name_key(p["name"])))
        if old and old not in {q["riding"] for q in people}:
            p["seat"] = old
        else:
            unmatched.append(f"{p['riding']} ({p['name']})")

    first = records(read(RAW / "votes.xml"), "Vote")[0]
    doc = {
        "source": "House of Commons Open Data and LEGISinfo (Parliament of Canada)",
        "sourceURL": "https://www.ourcommons.ca/Members/en/votes",
        "fetched": datetime.date.fromtimestamp((RAW / "votes.xml").stat().st_mtime).isoformat(),
        "parliament": int(first["ParliamentNumber"]), "session": int(first["SessionNumber"]),
        "seats": seats,
        "standings": [{"party": k, "name": n, "seats": c} for (k, n), c in standings.most_common()],
        "people": people, "votes": sorted(votes, key=lambda v: -v["n"]), "lists": lists,
        "bills": {k: bills[k] for k in sorted(used_bills)},
    }
    (OUT / "commons.json").write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    size = (OUT / "commons.json").stat().st_size / 1e6
    print(f"commons.json {size:.2f} MB | {len(people)} MPs of {seats} seats | "
          + ", ".join(f"{k if k != 'OTH' else n} {c}" for (k, n), c in standings.most_common())
          + f" | {len(votes)} votes ({len(lists)} with member lists) | {len(used_bills)} bills")
    print("kinds:", dict(collections.Counter(v["kind"] for v in votes).most_common()))
    if missing:
        print(f"  no member list yet for {len(missing)} votes (run fetch_commons.py)")
    if unmatched:
        print("  ridings not in the newest election:", unmatched)


if __name__ == "__main__":
    main()
