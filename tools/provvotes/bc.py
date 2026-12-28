#!/usr/bin/env python3
"""Recorded divisions of the Legislative Assembly of British Columbia -> votes-bc.json and votes-bc-prev.json.

Source: the Assembly's Votes and Proceedings, HTML files listed and served by its own public service
(api.lims.leg.bc.ca, which feeds the pages on leg.bc.ca), and its open GraphQL service for members.

The 44th Parliament was elected on 24 Oct 2026. While it has fewer than FEW recorded divisions, the last session of the
43rd Parliament (12 Feb to 28 May 2026) is written to votes-bc-prev.json, with the members of that time.

A division in Section A or C of a committee is taken by about ten members, not the House, so those are left out.
"""
import datetime, json, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as c

API = "https://api.lims.leg.bc.ca/pdms"
SITE = "https://www.leg.bc.ca/parliamentary-business/overview"
RAW = c.raw("bc")
FEW = 15
SMALL = 20         # a committee room's division: fewer names than this
PARTY = {"British Columbia New Democratic Party": ("NDP", "BC NDP"), "Conservative Party of British Columbia": ("CON", "Conservative Party of BC"),
         "British Columbia Green Party": ("GRN", "BC Green Party"), "Independent": ("IND", "Independent")}
CON, IND, ONE = ("CON", "Conservative Party of BC"), ("IND", "Independent"), ("OTH", "OneBC")
# Who had left the party they were elected for by the last division of the 43rd Parliament, 28 May 2026. From the table of
# seat changes at https://en.wikipedia.org/wiki/43rd_Parliament_of_British_Columbia ; checked below against the Assembly's
# own list, which gives each member's party when the Parliament was dissolved.
ELECTED_43, LAST_43 = "2024-10-19", "2026-05-28"
CHANGES_43 = {
    "Dallas Brodie": [(ELECTED_43, *CON), ("2025-03-07", *IND), ("2025-06-09", *ONE), ("2025-12-13", *IND), ("2025-12-21", *ONE)],
    "Tara Armstrong": [(ELECTED_43, *CON), ("2025-03-07", *IND), ("2025-06-09", *ONE), ("2025-12-16", *IND)],
    "Jordan Kealy": [(ELECTED_43, *CON), ("2025-03-07", *IND)],
    "Elenore Sturko": [(ELECTED_43, *CON), ("2025-09-22", *IND)],
    "Amelia Boultbee": [(ELECTED_43, *CON), ("2025-10-20", *IND)],
    "Hon Chan": [(ELECTED_43, *CON), ("2026-03-26", *IND)],
}
# Left their party after that last division, so the Assembly's list shows them differently.
LATER_43 = {"Bruce Banman", "Donegal Wilson", "Áʼa꞉líya Warbus", "Á'a:líya Warbus", "Brennan Day", "Peter Milobar", "Rosalyn Bird", "Teresa Wat", "Ian Paton"}
# Short headings for motions, whose own wording is a paragraph (kept in `subject` and `text`).
MOTIONS = {"43-2 M 203": "Motion for an independent officer to oversee merit hiring in the B.C. public service",
           "43-2 M 205": "Motion for a mandatory economics and public finance course for new MLAs",
           "43-2 13": "Motion supporting the B.C. Human Rights Code and its Tribunal",
           "43-2 15": "Motion to send Bill M 237 (car insurance) to the committee reviewing the insurance law"}
ORD = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 5: "5th", 6: "6th"}
MEMBERS = {"query": "{allParliaments(last:2,orderBy:NUMBER_ASC){nodes{number startDate endDate memberParliamentsByParliamentId{nodes{active memberId "
                    "memberByMemberId{firstName lastName} partyByPartyId{name} constituencyByConstituencyId{name}}} "
                    "sessionsByParliamentId{nodes{id number startDate endDate}}}}}"}


def parliaments():
    body = c.get("https://lims.leg.bc.ca/graphql", RAW / "parliaments.json", fresh=True, data=json.dumps(MEMBERS).encode(),
                 headers={"Content-Type": "application/json"})
    return {p["number"]: p for p in json.loads(body)["data"]["allParliaments"]["nodes"]}


def files(par, ses):
    tag = f"{ordinal(par)}{ORD[ses]}"
    d = json.loads(c.get(f"{API}/votes-and-proceedings/{tag}", RAW / f"list-{par}-{ses}.json", fresh=True))
    for f in sorted(d["allParliamentaryFileAttributes"]["nodes"], key=lambda f: f["fileName"]):
        if f["published"]:
            yield f["fileName"], c.text(c.get(f"{API}/file{f['filePath']}/{f['fileName']}", RAW / f"{par}-{ses}" / f["fileName"]))


def ordinal(n):
    return f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def bills(par, ses, sid):
    out = {}
    base = f"{SITE}/{ordinal(par)}-parliament/{ORD[ses]}-session/bills"
    for b in json.loads(c.get(f"{API}/bills/progress-of-bills/{sid}", RAW / f"bills-{par}-{ses}.json", fresh=True)):
        code = ("" if b["billTypeId"] == 1 else "M " if b["billTypeId"] == 2 else "Pr ") + str(b["billNumber"])
        docs = b["files"]["nodes"]
        third = b["thirdReading"] or next((f["readingDate"] for f in docs if f["readingTypeId"] == 3), None)
        status = ("Royal assent" if b["royalAssent"] else "Passed third reading" if third else "Reported from committee" if b["reportReading"]
                  else "Passed second reading" if b["secondReading"] else "Introduced")
        last = max(docs, key=lambda f: f["readingTypeId"])
        out[code] = c.bill(code, c.tidy(b["title"]), f"{base}/{last['path'].split('/')[3]}/{last['fileName']}", assent=b["royalAssent"], passed=third,
                           government=b["billTypeId"] == 1, status=status,
                           kind={1: "Government bill", 2: "Member's bill"}.get(b["billTypeId"], "Private bill"))
    return out


def names_in(cell_html):
    out = []
    for cell in re.findall(r"<td[^>]*>(.*?)</td>", cell_html, re.S):
        out += [x for x in (c.plain(x) for x in re.split(r"<br\s*/?>", cell)) if x]
    return out


def describe(before, after, tag, known):
    """(kind, title, subject, bill code, mover's name, full text of the motion) from the paragraphs before a division."""
    joined = " ".join(before[-3:])
    act = lambda code: f"{known[code]['title']} (Bill {code})" if code in known else f"Bill {code}"
    last = next(p for p in reversed(before) if not re.match(r"(The House divided|(The )?[Mm]otion (was )?(agreed|negatived)|The (sub)?amendment( to Motion [\w ]+)? (was )?(agreed|negatived))", p))
    near = " ".join(before[-2:])
    code = lambda s: (m := re.search(r"Bill \(No\. ?((?:M |Pr )?\d+)\)", s)) and m.group(1)

    m = re.search(r"On the motion of (?:the Hon\. )?(.+?),? that (?:a bill|Bill \(No\. (M \d+)\)) intituled (.+?),? be introduced and read a first time", near)
    if m:
        return "bill", f"{m.group(3).strip()}{f' (Bill {m.group(2)})' if m.group(2) else ''} — introduction", near, m.group(2), m.group(1), None
    m = re.search(r"(?:The )?amendment to the motion for second reading of Bill", near)
    if m:
        b = code(near[m.start():])
        return "readingAmendment", f"{act(b)} — amendment at second reading", near[m.start():], b, None, None
    m = re.search(r"proposed amendment (?:moved )?.*?by (?:the Hon\. )?(.+?)(?: \([^)]*\))? to (clause \S+(?:, as amended,)?) of Bill", near)
    if m:
        b = code(near[m.start():])
        return "amendment", f"{act(b)} — amendment to {m.group(2)}", near[near.index("The proposed amendment") if "The proposed amendment" in near else 0:], b, m.group(1), None
    m = re.search(r"concurred in as amended at report stage", near)
    if m:
        return "reportStage", f"{act(code(near))} — report stage", near, code(near), None, None
    m = re.search(r"((?:sub)?amendment to )?Motion (M \d+)(, as amended)?", near) if "consideration of" in near else None
    if m:
        what = MOTIONS.get(f"{tag} {m.group(2)}") or c.fail(f"no heading for Motion {m.group(2)}")
        part = {"subamendment to ": " — change to the amendment", "amendment to ": " — amendment"}.get(m.group(1) or "", "")
        return "motion", what + part + (", as amended" if m.group(3) else ""), "Motion " + m.group(2) + ", as amended" if m.group(3) else "The " + m.group(1) + "Motion " + m.group(2) if m.group(1) else near[near.index("Motion M"):], None, None, None
    m = re.search(r"The amendment to Motion (\d+)", before[-1])
    if m:
        who = next(re.match(r"(.+?) moved the following amendment", p) for p in reversed(before) if "moved the following amendment" in p)
        what = MOTIONS.get(f"{tag} {m.group(1)}") or c.fail(f"no heading for Motion {m.group(1)}")
        return "motion", what + " — amendment", before[-1].replace(" negatived on the following division:", ""), None, who.group(1), before[before.index(who.string) + 1]
    if re.search(r"motion that the House adjourn", near):
        return "procedure", "Motion that the House adjourn", near, None, None, None
    if re.search(r"motion that the Bill be placed on the Orders of the Day", near):
        b = code(after) or c.fail("no bill in", after[:80])
        return "procedure", f"{act(b)} — when the committee stage starts", near, b, None, None
    for word, kind in (("second", "secondReading"), ("third", "thirdReading")):
        m = re.search(rf"(?:On the motion for|in consideration of) {word} reading of Bill", joined)
        done = re.match(rf"Bill \(No\. ?((?:M |Pr )?\d+)\) read a {word} time", after)
        if m or done:
            b = code(joined[m.start():]) if m else done.group(1)
            if m and done and done.group(1) != b:
                c.fail(f"{word} reading of {b} followed by {after[:80]!r}")
            return kind, f"{act(b)} — {word} reading", f"Motion for {word} reading of Bill (No. {b}) intituled {known[b]['title']}", b, None, None
    # A motion set out in its own paragraph after "X moved —", possibly with the debate resumed after an amendment.
    for i in range(len(before) - 1, -1, -1):
        m = re.match(r"(\d+ )?(?:By leave, )?(?:the |The )?(?:Hon\. )?(.+?)(?: \([^)]*\))? moved —$", before[i])
        if m:
            body = " ".join(p for p in before[i + 1:] if re.match(r"(That|And that)\b", p))
            num = (m.group(1) or "").strip()
            if num:
                title, kind = MOTIONS.get(f"{tag} {num}") or c.fail(f"no heading for Motion {num}"), "motion"
            elif re.search(r"question on the motion|without further amendment or debate", body):
                b = code(body)
                title, kind = (f"{act(b)} — time limit on debate" if b else "Time limit on debate"), "procedure"
            elif "deferred" in body:
                b = code(body)
                title, kind = (f"{act(b)} — when a committee vote is held" if b else "Motion to put off votes to the next sitting day"), "procedure"
            else:
                c.fail(f"no rule for the motion {body[:200]!r}")
            return kind, title, body, b if not num and "b" in locals() else None, m.group(2), None
        if re.search(r"resumed the adjourned debate on the motion “That the Speaker do now leave the Chair” for the House to go into Committee of Supply", before[i]):
            return "money", "Budget debate: motion to go into Committee of Supply", "Motion “That the Speaker do now leave the Chair” for the House to go into Committee of Supply", None, None, None
    c.fail(f"no rule for {joined!r}")


def divisions(par, ses, sid, people):
    known, names, tag = bills(par, ses, sid), c.Names(people), f"{par}-{ses}"
    out, small = [], 0
    for file, t in files(par, ses):
        d = c.iso(c.plain(re.search(r'class="date1">(.*?)</h2>', t, re.S).group(1)))
        if d != f"20{file[1:3]}-{file[3:5]}-{file[5:7]}":
            c.fail(f"{file} is dated {d}")
        parts = re.split(r'(<table[^>]*class="division".*?</table>)', t, flags=re.S)
        if len(parts) // 2 != len(re.findall(r"class=\"division\"", t)):
            c.fail(f"{file}: a division table wasn't read")
        paras = [[c.plain(p) for p in re.findall(r"<(?:p|h\d)\b.*?</(?:p|h\d)>", x, re.S)] for x in parts]
        for i in range(1, len(parts), 2):
            sides, totals = {"Yeas": [], "Nays": []}, {"Yeas": 0, "Nays": 0}
            side = None
            for tr in re.findall(r"<tr>(.*?)</tr>", parts[i], re.S):
                m = re.match(r"\s*<td[^>]*class=\"head\"[^>]*>(.*?)</td>", tr, re.S)
                if m:
                    h = re.match(r"(Yeas|Nays)\s*—\s*(\d+)$", c.plain(m.group(1))) or c.fail(f"{file}: heading {c.plain(m.group(1))!r}")
                    side, totals[h.group(1)] = h.group(1), int(h.group(2))
                else:
                    sides[side] += names_in(tr)
            if sum(totals.values()) < SMALL:
                small += 1
                continue
            before = [p for x in paras[:i:2] for p in x]
            after = " ".join(paras[i + 1][:1])
            result = before[-1]
            passed = bool(re.search(r"\b(agreed to|passed)\b", result))
            if passed == bool(re.search(r"\b(negatived|defeated)\b", result)):
                c.fail(f"{file}: can't tell the result from {result!r}")
            kind, title, subject, code, mover, body = describe(before[-14:], after, tag, known)
            subject = re.sub(r",? the House divided\.?|\s*The House divided[.:]?|\s*Motion (agreed to|negatived)( nemine contradicente)? on the following (deferred )?division:|"
                             r"\s*The (sub)?amendment was (agreed to|negatived) on the following division:|,? (was negatived,?|passed|agreed to) on the following (deferred )?division:", "", subject)
            subject = c.tidy(re.sub(r"^(Pursuant to Standing Order 25, |M \d+ |Bill \([^)]*\) read a \w+ time( and passed)?\. |The debate (resumed on the main motion|continued)\. |Section A of Committee of the Whole reported .*?amendment\. )+", "", subject)).rstrip(",")
            row = {"date": d, "title": title, "subject": subject, "kind": kind, "type": "", "yeas": totals["Yeas"], "nays": totals["Nays"], "passed": passed,
                   "yes": [names.find(x) for x in sides["Yeas"]], "no": [names.find(x) for x in sides["Nays"]],
                   "link": f"{SITE}/{ordinal(par)}-parliament/{ORD[ses]}-session/votes-and-proceedings/{file}"}
            if totals["Yeas"] == totals["Nays"]:
                m = re.search(r"votes being equal.*?he cast h\w+ vote in (favour|opposition)", after) or c.fail(f"{file}: tie, but {after!r}")
                row["casting"] = m.group(1) == "favour"
                if row["casting"] != passed:
                    c.fail(f"{file}: casting vote and result disagree")
                row["text"] = after
            if body:
                row["text"] = body
            if mover:
                row["mover"] = names.find(mover)
            if code:
                row["bill"] = code
                if code not in known:
                    c.fail(f"{file}: no Bill {code}")
                if kind in ("secondReading", "thirdReading") and not passed:
                    known[code] |= {"defeated": True, "status": f"Defeated at {'second' if kind == 'secondReading' else 'third'} reading"}
            out.append(row)
    print(f"  {tag}: {len(out)} divisions of the House; {small} taken in committee rooms (under {SMALL} members) left out")
    return out, known


def main():
    pars = parliaments()
    people, info, day, seats = c.current("bc", lasts=("Chandra Herbert", "Van Popta"))
    now = max(pars)
    listed = {c.key(m["constituencyByConstituencyId"]["name"]): m for m in pars[now]["memberParliamentsByParliamentId"]["nodes"] if m["active"]}
    for p in people:
        m = listed.get(c.key(p["riding"])) or {"memberByMemberId": {"firstName": "", "lastName": ""}}
        who = m["memberByMemberId"]
        if c.key(f"{who['firstName']} {who['lastName']}") != c.key(p["name"]):
            c.fail(f"{p['riding']}: {p['name']} in current.json, {who} at the Assembly")
        p |= {"id": m["memberId"], "last": who["lastName"]}
    fetched = datetime.date.fromtimestamp((RAW / "parliaments.json").stat().st_mtime).isoformat()
    source = "Legislative Assembly of British Columbia, Votes and Proceedings"
    votes, known = [], {}
    sessions = pars[now]["sessionsByParliamentId"]["nodes"]
    for s in sorted(sessions, key=lambda s: s["number"]):
        v, k = divisions(now, s["number"], s["id"], people)
        votes += v
        known |= k
    ses = max([s["number"] for s in sessions], default=1)
    if not sessions and [*files(now, 1)]:
        c.fail("the Assembly lists sittings of a session its member service doesn't know")
    c.finish("bc", people, votes, source=source, source_url=f"{SITE}/{ordinal(now)}-parliament/{ORD[ses]}-session/votes-and-proceedings",
             fetched=fetched, parliament=now, session=ses, seats=seats, start=day, bills=known)
    if len(votes) >= FEW:
        return

    old = pars[43]
    then = []
    for m in old["memberParliamentsByParliamentId"]["nodes"]:
        who = m["memberByMemberId"]
        if who["firstName"] == "Vacant":
            continue
        name = c.tidy(f"{who['firstName']} {who['lastName']}").replace("Amshen - Joan", "Joan")
        k, pn = PARTY[m["partyByPartyId"]["name"]]
        spells = CHANGES_43.get(name, ())
        if spells:
            if k != "IND" and name != "Amelia Boultbee":
                c.fail(f"{name} is {k} at the Assembly")
            k, pn = spells[-1][1:]
        elif c.key(name) in {c.key(x) for x in LATER_43}:
            k, pn = CON
        elif k == "IND":
            c.fail(f"{name} left a party on a date this script doesn't have")
        then.append(c.person("bc", name, m["constituencyByConstituencyId"]["name"], k, pn, last=who["lastName"], since=ELECTED_43, pid=m["memberId"], spells=spells))
    s = max(old["sessionsByParliamentId"]["nodes"], key=lambda s: s["number"])
    votes, known = divisions(43, s["number"], s["id"], then)
    if max(v["date"] for v in votes) != LAST_43:
        c.fail("the last division of the 43rd Parliament isn't on", LAST_43)
    c.finish("bc", then, votes, file="votes-bc-prev.json", source=source, source_url=f"{SITE}/43rd-parliament/{ORD[s['number']]}-session/votes-and-proceedings",
             fetched=fetched, parliament=43, session=s["number"], seats=93, start=s["startDate"], end=s["endDate"], bills=known,
             note="Votes held in committee rooms aren't included.")


if __name__ == "__main__":
    main()
