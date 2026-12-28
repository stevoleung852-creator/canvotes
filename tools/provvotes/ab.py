#!/usr/bin/env python3
"""Recorded divisions of the Legislative Assembly of Alberta -> votes-ab.json.

Source: the Assembly's Votes and Proceedings, one PDF per sitting day (docs.assembly.ab.ca, listed on assembly.ab.ca). A
division is printed as "For the motion: 45", the names in three columns, "Against the motion: 37", more names; two members
with one surname carry their riding. Newest first until there are 150, going back into the first session.

Which party each member sat for comes from the roster printed in Hansard on the days in ROSTERS, checked against CHANGES
below. Each bill's page gives its stages, and says "passed on division" where a reading was divided on, which has to agree.
"""
import collections, datetime, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as c

SITE = "https://www.assembly.ab.ca"
LIST = SITE + "/assembly-business/assembly-records/votes-and-proceedings"
DOCS = "https://docs.assembly.ab.ca/LADDAR_files/docs"
RAW = c.raw("ab")
LEG, SESSIONS = 31, (2, 1)
UCP, IND, PTP, AP = ("UCP", "United Conservative Party"), ("IND", "Independent"), ("OTH", "Progressive Tory Party"), ("OTH", "Alberta Party")
NDP = ("NDP", "Alberta NDP")
ELECTED = "2023-05-29"
CHANGES = {"Airdrie-Cochrane": [(ELECTED, *UCP), ("2025-04-16", *IND), ("2025-12-09", *AP), ("2026-02-24", *PTP)],
           "Lesser Slave Lake": [(ELECTED, *UCP), ("2025-03-07", *IND), ("2026-05-11", *UCP)],
           "Lacombe-Ponoka": [(ELECTED, *IND), ("2024-10-09", *UCP)]}
# By-elections and party changes: https://en.wikipedia.org/wiki/31st_Alberta_Legislature
BYELECTIONS = {"Lethbridge-West": "2024-12-18", "Edmonton-Strathcona": "2025-06-23", "Edmonton-Ellerslie": "2025-06-23",
               "Olds-Didsbury-Three Hills": "2025-06-23", "Calgary-Shaw": "2026-09-14"}
# Members who have left: name, riding, party. Their last day is taken from who sits in Hansard's roster.
FORMER = [("Rebecca Schulz", "Calgary-Shaw", UCP), ("Matt Jones", "Calgary-South East", UCP), ("Shane Getson", "Lac Ste. Anne-Parkland", UCP),
          ("Nathan Cooper", "Olds-Didsbury-Three Hills", UCP), ("Rod Loyola", "Edmonton-Ellerslie", NDP)]
ROSTERS = ["20250310_1330", "20250415_1330", "20250417_1330", "20250514_1330", "20251027_1330", "20251208_1330", "20251209_1330", "20260224_1330", "20260507_1000", "20260511_1330", "20260514_1000", "20261027_1330", "20261202_1330"]
LABEL = {"UC": "UCP", "UCP": "UCP", "NDP": "NDP", "Ind": "IND", "PTP": "OTH", "AP": "OTH"}
# Short headings for motions, whose own wording is a paragraph or more (the first part is kept in `subject`).
MOTIONS = {}
MOTIONS_FILE = pathlib.Path(__file__).resolve().parent / "ab_motions.json"


def days():
    """(session, date, file name, address) of each day's Votes and Proceedings, newest first."""
    out = []
    for s in SESSIONS:
        page = c.text(c.get(f"{LIST}?legl={LEG}&session={s}", RAW / f"list-{LEG}-{s}.html", fresh=True))
        for name in re.findall(rf"vp\\legislature_{LEG}\\session_{s}\\(\d{{8}}_\d{{4}}_\d\d_vp\.pdf)", page):
            out.append((s, f"{name[:4]}-{name[4:6]}-{name[6:8]}", name, f"{DOCS}/houserecords/vp/legislature_{LEG}/session_{s}/{name}"))
    return sorted(set(out), key=lambda d: d[2], reverse=True)


def divisions(name, lines, want):
    """[(words before, kind of question, yes names, no names)] in one day's text."""
    out, start, i = [], 0, 0
    while i < len(lines):
        m = re.match(r"For the (motion|amendment|subamendment|main motion|\w[\w ]*): ?(\d+)$", lines[i].strip())
        if not m:
            if re.match(r"\s*(For|Against) the [\w ]+:", lines[i]):
                c.fail(f"{name}: can't read {lines[i]!r}")
            i += 1
            continue
        before = lines[start:i]
        sides, counts = [], []
        for word in ("For", "Against"):
            h = re.match(rf"{word} the [\w ]+: ?(\d+)$", lines[i].strip()) or c.fail(f"{name}: expected 'Against', found {lines[i]!r}")
            counts.append(int(h.group(1)))
            i += 1
            got = []
            while len(got) < counts[-1]:
                if i >= len(lines):
                    c.fail(f"{name}: a list ends early, {len(got)} of {counts[-1]}")
                got += [c.tidy(x) for x in re.split(r"\s{3,}", lines[i].strip()) if x.strip()]
                i += 1
            sides.append(got)
        rest = [c.tidy(x) for x in re.split(r"\s{3,}", lines[i].strip())] if i < len(lines) else []
        if len(sides[1]) != counts[1] or len(sides[0]) != counts[0] or (rest and all(want(x) for x in rest)):
            c.fail(f"{name}: names after the end of a list: {rest}")
        out.append((before, m.group(1), *sides))
        start = i
    return out


def bills(session):
    """{number: Bill} of a session, without their stages; and each one's page."""
    page = c.text(c.get(f"{SITE}/assembly-business/bills/bills-by-legislature?legl={LEG}&session={session}", RAW / f"bills-{LEG}-{session}.html", fresh=True))
    out = {}
    for part in re.split(r'<div class="header">', page)[1:]:
        group = c.plain(part[:part.index("</div>")])
        for i, num, title in re.findall(r'billinfoid=(\d+)[^"]*">Bill&nbsp;(\w+)</a></div><div>(.*?)</div>', part):
            out[num] = (i, c.plain(title).rstrip("*").replace(" ($)", "").strip(), group)
    return out


def bill(session, num, info):
    i, title, group = info
    url = f"{SITE}/assembly-business/bills/bill?billinfoid={i}"
    page = c.text(c.get(url, RAW / "bills" / f"{LEG}-{session}-{num}.html", fresh=True))
    stages, name = collections.defaultdict(list), None
    for kind, x in re.findall(r'<div class="(b_readingtitle|b_date|b_status)">(.*?)</div>', page, re.S):
        if kind == "b_readingtitle":
            name = c.plain(x)
        elif kind == "b_date":
            day = c.plain(x.split('rwd-hide">')[-1])
        elif re.search(r"\d{4}", day):
            stages[name].append((c.iso(day), c.plain(x)))
    done = lambda s: next((d for d, w in reversed(stages.get(s, [])) if re.match(r"passed|agreed", w)), None)
    lost = next((s for s, rows in stages.items() for d, w in rows if re.match(r"defeated|not proceeded", w)), None)
    assent = next((d for s, rows in stages.items() if "Royal Assent" in s for d, w in rows), None)
    status = "Royal Assent" if assent else f"Defeated at {lost.lower()}" if lost else f"Passed {[s for s in stages if done(s)][-1].lower()}" if any(map(done, stages)) else "Introduced"
    return c.bill(num, title, url, assent=assent, passed=done("Third Reading"), defeated=bool(lost), government=group.startswith("Government"),
                  status=status, kind=group.rstrip("s")), stages


def main():
    import json
    MOTIONS.update(json.loads(MOTIONS_FILE.read_text()) if MOTIONS_FILE.exists() else {})
    people, info, elected, seats = c.current("ab", byelections=BYELECTIONS, changes=CHANGES,
                                             lasts=("Calahoo Stonehouse", "de Jonge", "van Dijken", "Al-Guneid", "Arcand-Paul", "Armstrong-Homeniuk"))
    people += [c.person("ab", n, r, *p, sitting=False) for n, r, p in FORMER]
    # When each held the seat, for ridings that changed hands.
    left = {"Rebecca Schulz": "2026-09-13", "Nathan Cooper": "2025-05-22", "Rod Loyola": "2025-03-25"}
    for p in people:
        p["from"] = p["since"] if p["sitting"] else ELECTED
        p["to"] = "9999" if p["sitting"] else left.get(p["name"], "9999")

    # The rosters Hansard prints: everyone's party on those days has to be what this script thinks it was.
    for r in ROSTERS:
        s = 2 if r >= "20251023" else 1
        path = RAW / "hansard" / f"{r}_01_han.pdf"
        c.get(f"{DOCS}/hansards/han/legislature_{LEG}/session_{s}/{r}_01_han.pdf", path)
        day = f"{r[:4]}-{r[4:6]}-{r[6:8]}"
        front = next(p for p in c.pdf_text(path).split("\f") if "Party standings" in p)
        flat = c.key(front)
        listed = collections.Counter(re.findall(r"\((UC|UCP|NDP|Ind|PTP|AP)\)", front))
        ours = collections.Counter()
        for p in people:
            if not p["from"] <= day <= p["to"] or (not p["sitting"] and not re.search(rf"\b{c.key(p['last'])} (hon )?(\w+ )*?{c.key(p['name'].split()[0])}", flat)):
                continue
            ours[p.on(day)[0]] += 1
        printed = collections.Counter()
        for k, n in listed.items():
            printed[LABEL[k]] += n
        if ours != printed:
            c.fail(f"{day}: Hansard's roster has {dict(printed)}, this script {dict(ours)}")

    names = c.Names(people)
    surnames = {c.key(p["last"]) for p in people}
    want = lambda x: c.key(re.sub(r"\(.*", "", x)) in surnames
    known = {s: bills(s) for s in SESSIONS}
    details, votes, unnamed = {}, [], []
    for s, day, file, url in days():
        if len(votes) >= c.CAP:
            break
        path = RAW / f"{LEG}-{s}" / file
        c.get(url, path)
        lines = [l for l in c.pdf_text(path).replace("\f", "\n").split("\n") if l.strip() and not re.match(r"^\s*\d+$", l)]
        head = c.tidy(" ".join(lines[:9]))
        if c.iso(re.search(r"day, (\w+ \d+, \d{4})", head).group(1)) != day:
            c.fail(f"{file} is dated {head[-60:]!r}")
        today, topic = [], {}
        for before, on, yes, no in divisions(file, lines, want):
            text = c.tidy(" ".join(before))
            # What was before the House: the newest heading of a bill or a motion, kept from one division to the next.
            fresh = False
            for m in re.finditer(r"[Oo]n the motion that the following Bills? be now (?:read a (Second|Third) time|(?:introduced and )?read a (First) time): Bill (\w+) |"
                                 r"(?:The following Bill was taken under consideration: Bill (\w+) |resolved itself into Committee of the Whole)|"
                                 r"(Notice having been given: Bill (\w+) )|(an humble address be presented to Her Honour)|"
                                 r"(?:^|(?<=\s))(\d{1,3})\. (?:Oral notice having been given(?: \w+ \d+, \d{4})?, )?[Mm]oved by (.{4,60}?)(?: on behalf of .{4,60}?)?(?: \(amended\))?:", text):
                fresh = True
                if m.group(7):
                    topic = {"throne": True}
                elif m.group(5):
                    topic = {"bill": m.group(6), "stage": "first"}
                elif m.group(8):
                    end = re.search(r" A debate followed| Pursuant to (?:Government Motion|Standing Order) [\d(]| The question being| Hon\. \S+ \S+ moved adj", text[m.end():])
                    topic = {"motion": m.group(8), "by": m.group(9), "words": text[m.end():m.end() + end.start()] if end else text[m.end():]}
                else:
                    topic = {"bill": m.group(3) or m.group(4), "stage": (m.group(1) or m.group(2) or "Committee").lower()}
            m = re.search(r"((?:Hon\. )?(?:Mr\.|Ms|Mrs\.|Dr\.|MLA|Min\.) \w+(?:, [\w. -]+,)? moved,? pursuant to Standing Order [\d()]+,? that ((?:(?! moved,? (?:pursuant|that|adj)).)*?))\. "
                          r"The question being put, the motion was (?:agreed to|defeated) on the voice vote.{1,120}$", text)
            this = dict(topic)
            if m:
                go, last_place = re.match(r"the Assembly proceed immediately to (.*)", m.group(2)), re.match(r"Motion other than a Government Motion (\d+) be moved to the bottom", m.group(2))
                this = {"words": m.group(1) + ".", "short": f"Motion to move straight to {go.group(1)}" if go else
                        f"Put off Motion {last_place.group(1)}" if last_place else c.fail(f"{file}: {m.group(1)!r}")}
            m = [x.start() for x in re.finditer(r"(?:Hon\. )?(?:Mr\.|Ms|Mrs\.|Dr\.|MLA|Min\.) (?:\w+ )?[\w-]+, (?:(?! moved ).){5,160} moved that the (?:Bill|motion) be amended|Debate continued on the amendment", text)]
            if m:
                this["amendment"] = re.sub(r" (?:Sessional Paper .*|A debate followed.*|The question being.*|Pursuant to Government Motion.*)$", "", text[m[-1]:])
            tail = re.search(r"((?:The question|Pursuant to (?:Government Motion|Standing Order)|(?:Hon\. )?\S+ \S+(?:, [\w ]+,)? (?:moved|requested))(?:(?!The question |Pursuant to |moved ).)*?), With |"
                             r"((?:The question|Pursuant to (?:Government Motion|Standing Order)|(?:Hon\. )?\S+ \S+(?:, [\w ]+,)? (?:moved|requested))(?:(?!The question |Pursuant to |moved ).)*)$", text)
            last = tail and (tail.group(1) or tail.group(2)) or c.fail(f"{file}: no question before a division: {text[-300:]!r}")
            voice = re.search(r"(agreed to|defeated) on the voice vote", last) or c.fail(f"{file}: {last!r}")
            if not fresh and "short" not in this and not re.search(r"\bBill \w+,|main motion|General Revenue Fund|adjournment of the Assembly", last):
                c.fail(f"{file}: a division with no heading of its own: {text[-300:]!r}")
            today.append((this, last, voice.group(1), on, yes, no, text))
        for topic, last, voice, on, yes, no, text in today:
            num, stage = topic.get("bill"), topic.get("stage")
            m = re.search(r"\bof Bill (\w+)|put (?:on|that) Bill (\w+)|reported on Bill (\w+)|approval of Bill (\w+)|to Bill (\w+)", last)
            if m:
                num = next(x for x in m.groups() if x)
            mover, code, amend = None, None, "amendment" in on or re.search(r"\bamendment (?:was|\w+ to Bill)", last)
            if amend and "amendment" not in topic:
                c.fail(f"{file}: what was the amendment? {text[-400:]!r}")
            if "short" in topic:
                kind, title, subject, num = "procedure", topic["short"], topic["words"], None
            elif "throne" in topic:
                kind, title, num = "throne", "Speech from the Throne" + (" — amendment" if amend else ""), None
                subject = topic["amendment"] if amend else "That an humble address be presented to the Lieutenant Governor in thanks for the speech at the opening of the session."
            elif re.search(r"adjournment of the Assembly", last):
                kind, title, subject = "procedure", "Motion to adjourn the Assembly", re.sub(r", which was .*", ".", last)
                num = None
            elif re.search(r"General Revenue Fund", last):
                kind, title, num = "money", "Government spending estimates (General Revenue Fund)", None
                subject = re.sub(r"The question being put on (.*?), the motion was .*", r"That \1 be agreed to.", last)
            elif num and not ("motion" in topic and not m):
                t = known[s].get(num) or c.fail(f"{file}: no Bill {num}")
                code = num if s == SESSIONS[0] else f"{num} (session {s})"
                if code not in details:
                    b, stages = bill(s, num, t)
                    b["id"] = code
                    details[code] = (b, stages)
                label = f"{t[1]} (Bill {num})"
                reading = re.search(r"for (Second|Third) Reading", last)
                stage = reading.group(1).lower() if reading else stage
                if "adjournment of the debate" in last:
                    kind, title = "procedure", f"{label} — motion to adjourn the debate"
                elif "progress be reported" in last or re.search(r"question was immediately put that Bill", last):
                    kind, title = "procedure" if "progress" in last else "reportStage", f"{label} — committee " + ("progress" if "progress" in last else "stage")
                elif amend:
                    kind = "readingAmendment" if stage in ("second", "third") else "amendment"
                    title = f"{label} — amendment" + (f" at {stage} reading" if stage in ("second", "third") else "")
                elif stage == "first":
                    kind, title = "bill", f"{label} — introduction (first reading)"
                elif stage in ("second", "third"):
                    kind, title = {"second": "secondReading", "third": "thirdReading"}[stage], f"{label} — {stage} reading"
                else:
                    kind, title = "reportStage", f"{label} — committee stage" + (" (clauses)" if "clauses" in last else "" if "approval" in last else " (title and preamble)" if "title" in last else "")
                act = f"Bill {num}, {t[1]},"
                subject = (topic["amendment"] if amend else f"That debate on {act} be adjourned." if "adjourn" in title else
                           f"That {act} be now read a {stage.capitalize()} time." if stage in ("first", "second", "third") else
                           f"That progress be reported on {act} in Committee of the Whole." if "progress" in title else
                           f"That {act} be reported from Committee of the Whole." if "reported" in last else
                           f"That the {'remaining ' if 'remaining' in last else ''}{'title and preamble' if 'title' in last else 'clauses'} of {act} be agreed to in Committee of the Whole."
                           if "clauses" in last or "title" in last else f"That {act} be approved in Committee of the Whole.")
            elif "motion" in topic:
                num = topic["motion"]
                words, by = topic["words"], topic["by"]
                mover = by
                limit = re.search(r"when further consideration of (Bill (\w+)|Government Motion (\d+)).*?(?:is|are) resumed, not more than (\w+) hours?", words)
                if limit and limit.group(2):
                    t = known[s][limit.group(2)]
                    kind, title = "procedure", f"{t[1]} (Bill {limit.group(2)}) — time limit on debate"
                    code = limit.group(2) if s == SESSIONS[0] else f"{limit.group(2)} (session {s})"
                    if code not in details:
                        details[code] = bill(s, limit.group(2), t)
                        details[code][0]["id"] = code
                elif limit:
                    kind, title = "procedure", f"Government Motion {limit.group(3)} — time limit on debate"
                else:
                    h = MOTIONS.get(f"{LEG}-{s} {num}")
                    kind, title = (h[0], h[1]) if h else ("motion", f"Motion {num}")
                    if not h:
                        unnamed.append((f"{LEG}-{s} {num}", by, words[:9000]))
                if "adjournment of the debate" in last:
                    kind, title = "procedure", title + " — motion to adjourn the debate"
                subject = f"Motion {num}. {words}"
                if amend:
                    title += " — amendment"
                    subject = topic["amendment"]
                elif "adjourn" in title:
                    subject = f"That debate on Government Motion {num} be adjourned."
            else:
                c.fail(f"{file}: what was this division on? {text[-400:]!r}")
            row = {"date": day, "title": title, "subject": subject, "kind": kind, "type": "Committee of the Whole" if stage and stage.startswith("comm") and code else "",
                   "yeas": len(yes), "nays": len(no), "yes": [names.find(x, day=day) for x in yes], "no": [names.find(x, day=day) for x in no],
                   "link": url, "voice": voice}
            if len(row["subject"]) > 400:
                row["subject"] = row["subject"][:row["subject"].rindex(" ", 0, 400)] + "…"
            if mover:
                mover = {"Ms Wright": "Peggy Wright", "Hon. Mr. Wright": "Justin Wright"}.get(mover, mover)  # moved by surname, the title tells them apart
                w = re.sub(r"^(Hon\. )?(Mr\.|Ms|Mrs\.|Dr\.|MLA|Min\.|Member) ", "", mover)
                full = [p for p in people if c.key(p["name"]) == c.key(w)]
                row["mover"] = full[0] if full else names.find(w, day=day)
            if code:
                row["bill"] = code
            if len(yes) == len(no):
                c.fail(f"{file}: a tie, read who broke it")
            votes.append(row)
        votes.sort(key=lambda v: v["date"], reverse=True)

    # The bill pages say which readings were divided on, and the result.
    checked = 0
    for v in votes:
        if v["kind"] in ("secondReading", "thirdReading"):
            stages = details[v["bill"]][1]["Second Reading" if v["kind"] == "secondReading" else "Third Reading"]
            says = [w for d, w in stages if d == v["date"] and "division" in w and "adjourn" not in w]
            if not says or says[0].startswith("passed") != (v["yeas"] > v["nays"]):
                c.fail(f"{v['date']} {v['title']}: {v['yeas']}-{v['nays']}, the bill's page has {stages}")
            checked += 1
        if (v["voice"] == "agreed to") != (v["yeas"] > v["nays"]):
            print(f"  note: {v['date']} {v['title']}: {v['voice']} on the voice vote, then {v['yeas']}-{v['nays']} by name")
    print(f"  {checked} readings agree with 'passed/defeated on division' on the bill's own page; {len(ROSTERS)} Hansard rosters agree on parties")
    for u in dict.fromkeys(unnamed):
        print("  motion without a heading:", u)
    if unnamed and "--draft" not in sys.argv:
        c.fail("add headings for these motions to", MOTIONS_FILE.name)
    c.finish("ab", people, votes, source="Legislative Assembly of Alberta, Votes and Proceedings", source_url=LIST,
             fetched=datetime.date.fromtimestamp((RAW / f"list-{LEG}-2.html").stat().st_mtime).isoformat(), parliament=LEG, session=SESSIONS[0], seats=seats,
             start=elected, bills={k: b for k, (b, _) in details.items()})


if __name__ == "__main__":
    main()
