#!/usr/bin/env python3
"""Build CanVotes/Resources/Data/policies.json from tools/data/policies.json and data-raw/commons/. Run with python3 -I.

The policy list is written by hand: each policy names the House of Commons votes whose question was clearly for or
against it, and which side supports it. Nobody publishes this for Canada the way They Vote For You does for
Australia, so the grouping is the app's own; the votes themselves are the House's record.

Votes from the current session are only referred to (they are in commons.json). Older ones are included in full,
with each sitting MP's vote by person id.
"""
import collections, datetime, importlib.util, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "commons"
OUT = ROOT / "CanVotes" / "Resources" / "Data"
CURRENT = "45-1"
spec = importlib.util.spec_from_file_location("build_commons", ROOT / "tools" / "build_commons.py")
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)


def stance(share):
    if share in (0, 100):
        return "Always for" if share else "Always against"
    return ("Almost always for" if share >= 90 else "Mostly for" if share >= 60 else "Mixed" if share >= 40
            else "Mostly against" if share > 10 else "Almost always against")


def main():
    policies = json.loads((ROOT / "tools/data/policies.json").read_text())["policies"]
    commons = json.loads((OUT / "commons.json").read_text())
    sitting = {p["id"]: p for p in commons["people"]}
    sessions, cast = {}, {}   # cast[(session, n)] = [(pid, party key, caucus, "a"/"n")]
    by_session = collections.defaultdict(set)
    for p in policies:
        for v in p["votes"]:
            by_session[v["s"]].add(v["n"])
    dates, titles = {}, {}
    for s, wanted in sorted(by_session.items()):
        folder = RAW if s == CURRENT else RAW / s
        bills = {b["NumberCode"]: bc.bill_info(b) for b in json.loads(bc.read(folder / "bills.json"))}
        if s != CURRENT:   # a bill still open when Parliament ended can't go any further
            for b in bills.values():
                if not b["assent"] and not b["defeated"]:
                    b["defeated"] = True
                    b["status"] = "Not passed before Parliament ended"
        rows, lists, used = [], {}, set()
        for v in bc.records(bc.read(folder / "votes.xml"), "Vote"):
            n = int(v["DecisionDivisionNumber"])
            if n not in wanted:
                continue
            subject = re.sub(r"\s+", " ", v["DecisionDivisionSubject"])
            code = v.get("BillNumberCode", "")
            bill = bills.get(code)
            kind = bc.kind_of(subject, v["DecisionDivisionDocumentTypeName"], bool(bill))
            meta = json.loads((folder / "meta" / f"{n}.json").read_text())
            sp = meta.get("sponsor") or {}
            sp_key, sp_other = bc.party(sp.get("party", "")) if sp.get("party") else ("", "")
            tally = collections.OrderedDict()
            yes, no, pair, sides, people = [], [], [], [], {}
            for p in bc.records(bc.read(folder / "votes" / f"{n}.xml"), "VoteParticipant"):
                pid, (key, other) = int(p["PersonId"]), bc.party(p["CaucusShortName"])
                t = tally.setdefault((key, other), {"party": key, "name": other, "a": 0, "n": 0, "p": 0})
                if p["VoteValueName"] == "Paired":
                    t["p"] += 1
                    if pid in sitting:
                        pair.append(pid)
                    continue
                side = "a" if p["VoteValueName"] == "Yea" else "n"
                t[side] += 1
                sides.append((pid, key, other, side))
                people[pid] = p
                if pid in sitting:
                    (yes if side == "a" else no).append(pid)
            cast[(s, n)] = sides
            dates[(s, n)] = v["DecisionEventDateTime"][:10]
            y, x = sum(t["a"] for t in tally.values()), sum(t["n"] for t in tally.values())
            official = (int(v.get("DecisionDivisionNumberOfYeas") or y), int(v.get("DecisionDivisionNumberOfNays") or x))
            if official != (y, x):
                print(f"  vote {s}/{n}: member list gives {y}-{x}, official count {official[0]}-{official[1]}", file=sys.stderr)
            titles[(s, n)] = bc.title_of(subject, kind, bill)
            if s == CURRENT:
                continue
            row = {"n": n, "date": dates[(s, n)], "time": v["DecisionEventDateTime"][11:16], "title": titles[(s, n)],
                   "subject": subject, "kind": kind, "type": v["DecisionDivisionDocumentTypeName"],
                   "result": v["DecisionResultName"], "passed": v["DecisionResultName"] == "Agreed To",
                   "yeas": official[0], "nays": official[1], "paired": int(v.get("DecisionDivisionNumberOfPaired") or 0),
                   "mover": sp.get("name", ""), "moverId": sp.get("id", 0), "moverParty": sp_key,
                   "moverPartyName": sp_other or sp.get("party", "")}
            for k in ("text", "journals"):
                if meta.get(k):
                    row[k] = meta[k]
            if bill:
                row["bill"] = code
                used.add(code)
            rows.append(row)
            # Voted against most of their party (same rule as build_commons.py).
            rebels, former = [], []
            for pid, key, other, side in sides:
                t = tally[(key, other)]
                mine, theirs = t[side], t["n" if side == "a" else "a"]
                if key != "IND" and theirs > mine and mine * 4 <= mine + theirs:
                    p = people[pid]
                    if pid in sitting:
                        rebels.append(pid)
                    else:
                        former.append([f"{p['PersonOfficialFirstName']} {p['PersonOfficialLastName']}", key,
                                       other or p["CaucusShortName"], p["ConstituencyName"], side])
            entry = {"a": sorted(yes), "n": sorted(no), "p": sorted(tally.values(), key=lambda t: -(t["a"] + t["n"] + t["p"]))}
            for k, val in (("pr", sorted(pair)), ("r", sorted(rebels)), ("x", former)):
                if val:
                    entry[k] = val
            lists[str(n)] = entry
        found = {int(k) for k in lists} if s != CURRENT else {n for (q, n) in cast if q == s}
        if wanted - found:
            sys.exit(f"votes not found in {s}: {sorted(wanted - found)}")
        if s != CURRENT:
            sessions[s] = {"votes": sorted(rows, key=lambda r: -r["n"]), "lists": lists, "bills": {k: bills[k] for k in sorted(used)}}

    out = []
    for p in policies:
        party_votes, members = collections.defaultdict(lambda: [0, 0]), collections.defaultdict(lambda: [0, 0])
        now = collections.defaultdict(set)
        for v in p["votes"]:
            for pid, key, other, side in cast[(v["s"], v["n"])]:
                good = (side == "a") == v["yes"]
                t = party_votes[(key, other)]
                t[0] += good
                t[1] += 1
                if pid in sitting:
                    members[pid][0] += good
                    members[pid][1] += 1
        parties = []
        for (key, other), (good, total) in party_votes.items():
            if key == "IND":   # independents have nothing in common: they are listed by member only
                continue
            share = 100 * good / total
            parties.append({"party": key, "name": other, "for": good, "of": total, "share": round(share, 1), "stance": stance(share)})
        parties.sort(key=lambda r: -r["of"])
        refs = sorted(p["votes"], key=lambda v: dates[(v["s"], v["n"])], reverse=True)
        days = [dates[(v["s"], v["n"])] for v in refs]
        row = {"id": p["id"], "topic": p["topic"], "name": p["name"], "description": p["description"],
               "first": days[-1], "last": days[0], "years": sorted({int(d[:4]) for d in days}),
               "parties": parties, "members": [[pid, g, t] for pid, (g, t) in sorted(members.items())],
               "votes": [{"s": v["s"], "n": v["n"], "yes": v["yes"]} for v in refs]}
        if p.get("note"):
            row["note"] = p["note"]
        out.append(row)
    doc = {"source": "House of Commons Open Data and LEGISinfo (Parliament of Canada)",
           "sourceURL": "https://www.ourcommons.ca/Members/en/votes",
           "fetched": datetime.date.fromtimestamp((RAW / "votes.xml").stat().st_mtime).isoformat(),
           "current": CURRENT, "policies": out, "sessions": sessions}
    path = OUT / "policies.json"
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    print(f"policies.json {path.stat().st_size / 1e6:.2f} MB | {len(out)} policies | {len(cast)} votes, "
          + ", ".join(f"{s}: {len(n)}" for s, n in sorted(by_session.items())))
    if "-v" in sys.argv:
        for p in out:
            print(f"{p['id']:3} {p['name'][:58]:58} " + "  ".join(f"{r['party']} {r['for']}/{r['of']}" for r in p["parties"][:5]))


if __name__ == "__main__":
    main()
