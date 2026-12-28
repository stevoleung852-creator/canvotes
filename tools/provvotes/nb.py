#!/usr/bin/env python3
"""Recorded divisions of the Legislative Assembly of New Brunswick -> votes-nb.json.

Source: the Journals of the Assembly, one PDF per sitting day. A division is printed as "YEAS - 23", the names three to a
line ("Hon. Mr. LePage", "Ms. M. Wilson"), then "NAYS - 16" and more names; when nobody votes no, there is no NAYS list.
The bills and their stages are from the Assembly's Status of Bills pages, whose reading dates have to match the votes.
Motions need a short heading, kept in nb_motions.json; their wording is taken from the Journals.
The site asks for ten seconds between requests, so a first run takes about twenty-five minutes.
"""
import datetime, html, json, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as c

SITE = "https://www.legnb.ca"
JOURNALS, BILLS = f"{SITE}/en/house-business/journals", f"{SITE}/en/legislation/bills"
RAW = c.raw("nb")
LEG = 61
SESSIONS = (3, 2, 1)      # newest first
# Elected on 6 October 2025 in place of Mike Dawson: return of the by-election, Journal of 21 October 2025.
BYELECTIONS = {"Miramichi West": "2025-10-06"}
LEFT = [("Mike Dawson", "Miramichi West", "PC", "", "2025-10-05")]
MOTIONS = json.loads((pathlib.Path(__file__).resolve().parent / "nb_motions.json").read_text(encoding="utf-8"))
MEMBER = r"(?:Hon\. )?(?:Mr|Ms|Mrs|Mme|Dr)\. (?:[A-Z]\. )?[A-ZÀ-Ý][\w’'-]+"
HEADER = re.compile(r"Journal of Assembly\s+\d+$|\d+\s+\d+-\d+ Charles III, \d{4}(?:-\d{4})?(?:\s+[A-Z][a-z]+ \d+)?$")
SIDE = re.compile(r"(YEAS|NAYS) - (\d+)$")
WON = {"resolved in the affirmative": True, "adopted": True, "carried": True, "resolved in the negative": False, "defeated": False}
OUTCOME = "|".join(WON)
CHANGE = re.compile(rf"({MEMBER}), seconded by [^:]{{3,60}}?, moved (?:in amendment|a sub-?\s?amendment): (SUB-AMENDMENT|AMENDMENT) (.+?) "
                    r"(?=(?:Madam|Mr\.|Ms\.) (?:Deputy )?Speaker\b|At \d+(?:\.\d+)? [ap]\.m\. the House recessed)")
RESUMED = re.compile(rf"[Dd]ebate (?:resumed )?on the (sub-amendment|amendment) to (?:the motion that )?(Motion|Bill) (\d+)\b.{{0,120}}?moved by ({MEMBER}),")


def days():
    """[(session, date, address, path)] of every Journal, oldest first."""
    out = []
    for s in SESSIONS:
        page = c.text(c.get(f"{JOURNALS}/{LEG}/{s}", RAW / f"list-{LEG}-{s}.html", fresh=s == SESSIONS[0]))
        nums = []
        for u, label in re.findall(r'<a [^>]*href="([^"]*journal[^"]*\.pdf)"[^>]*>(.*?)</a>', page, re.S):
            u, m = u.replace("\\", "/"), re.match(r"Daily sitting - (\d+) : (.+)", c.plain(label)) or c.fail(f"session {s}: {c.plain(label)!r}")
            nums.append(int(m.group(1)))
            out.append((s, c.iso(m.group(2)), SITE + u, RAW / f"{LEG}-{s}" / u.rsplit("/", 1)[1]))
        if len(set(nums)) != len(nums):
            c.fail(f"session {s}: a daily sitting is listed twice")
        if missing := sorted(set(range(1, max(nums) + 1)) - set(nums)):
            print(f"  session {s}: no Journal on the site yet for daily sitting {missing}")
            MISSING.extend(missing)
    return sorted(out, key=lambda x: (x[1], x[2]))


def bills(session):
    """{number: (title, address, {stage: (Passed/Defeated/..., date)})}"""
    page = c.text(c.get(f"{BILLS}/{LEG}/{session}", RAW / f"bills-{LEG}-{session}.html", fresh=session == SESSIONS[0]))
    out = {}
    for item in re.findall(r'<li class="bill-item">(.*?)</li>', page, re.S):
        num, url, title = re.search(rf'<a href="(/en/legislation/bills/{LEG}/{session}/(\d+)/[^"]*)">(.*?)</a>', item, re.S).group(2, 1, 3)
        steps = {}
        for step in re.findall(r'<div class="step[^"]*">(.*?)</div>', item, re.S):
            m = re.match(r"(1 st Reading|2 nd Reading|3 rd Reading|Committee|Royal Assent)(?: (\w+): (\d+)/(\d+)/(\d{4}))?", c.plain(step)) or c.fail(f"Bill {num}: {c.plain(step)!r}")
            if m.group(2):
                steps[m.group(1)] = (m.group(2), datetime.date(int(m.group(5)), int(m.group(3)), int(m.group(4))).isoformat())
        out[num] = (c.plain(title), SITE + url, steps)
    if len(out) < 15:
        c.fail(f"session {session}: only {len(out)} bills")
    return out


def bill(code, session, num, listed):
    title, url, steps = listed[num]
    page = c.plain(c.text(c.get(url, RAW / "bills" / f"{LEG}-{session}-{num}.html")))
    kind = re.search(r"Bill Type ((?:Government|Private)[\w’' ]*?Bill) Status", page) or c.fail(f"no type for Bill {num}: {page[:300]!r}")
    word = "Private Member's Public Bill" if kind.group(1) == "Private Member Public Bill" else kind.group(1)
    lost = next((s for s, (w, _) in steps.items() if w == "Defeated"), None)
    known = {"2 nd Reading": "second reading", "3 rd Reading": "third reading"}
    third, assent = steps.get("3 rd Reading", ("", ""))[1], steps.get("Royal Assent", ("", ""))[1]
    return c.bill(code, title, url, assent=assent or None, passed=third if not lost else None, defeated=bool(lost), kind=word, government=word == "Government Bill",
                  status=f"Defeated at {known[lost]}" if lost else "Royal Assent" if assent else "Passed" if third else "")


def members(line):
    """The names on a line of a list, or none if it is anything else."""
    who = re.findall(MEMBER, c.tidy(line))
    return who if " ".join(who) == c.tidy(line) else []


MISSING = []       # daily sittings whose Journal isn't on the site yet


def main():
    people, info, elected, seats = c.current("nb", byelections=BYELECTIONS)
    named = {p["party"]: p["partyName"] for p in people}
    for name, riding, party, _, until in LEFT:
        p = c.person("nb", name, riding, party, named[party], since=elected, sitting=False)
        p["to"] = until
        people.append(p)
    next(p for p in people if p["riding"] == "Miramichi West" and p["sitting"])["from"] = BYELECTIONS["Miramichi West"]
    names = c.Names(people, {"Mr. Russel": "Kevin Russell"})   # as printed in the Journal of 20 November 2025
    find = lambda x, day: names.find(re.sub(r"^Hon\. ", "", x), day=day)
    listed = {s: bills(s) for s in SESSIONS}
    votes, used, voted, checked, said = [], set(), {}, 0, {s: "" for s in SESSIONS}
    for s, day, url, path in days():
        c.get(url, path)
        date = datetime.date.fromisoformat(day)
        lines = [c.tidy(l) for l in c.pdf_text(path).replace("\f", "\n").split("\n")]
        raw = [l for l in c.pdf_text(path).replace("\f", "\n").split("\n")]
        rows = [(r, l) for r, l in zip(raw, lines) if l and not HEADER.search(l)]
        if f"{date:%A, %B} {date.day}, {date.year}" not in " ".join(l for _, l in rows[:80 if path.name.startswith("01") else 6]):
            c.fail(f"{path.name} isn't dated {day}: {rows[:4]}")
        i, k, before = 0, 0, []
        while i < len(rows):
            m = SIDE.match(rows[i][1])
            if not m:
                if re.match(r"(YEAS|NAYS)\b", rows[i][1]):
                    c.fail(f"{path.name}: can't read {rows[i][1]!r}")
                before.append(rows[i][1])
                i += 1
                continue
            k += 1
            slot, sides, printed = f"{day} {k}", {}, {}
            if m.group(1) != "YEAS":
                c.fail(f"{slot}: NAYS without YEAS")
            while i < len(rows) and (m := SIDE.match(rows[i][1])) and m.group(1) not in sides:
                word, printed[m.group(1)] = m.group(1), int(m.group(2))
                sides[word], i = [], i + 1
                while i < len(rows) and (who := members(rows[i][0])):
                    sides[word] += [find(x, day) for x in who]
                    i += 1
            said[s] += " " + " ".join(before)
            before = []
            text = said[s]
            if not re.search(rf"\b(?:{OUTCOME}) on the following recorded division(?: after leave was granted to dispense with the ten-minute time allotted for the ringing of the bells)?:$", text):
                c.fail(f"{slot}: no question in {text[-400:]!r}")
            q = text[max(text.rfind(x) for x in ("And the debate being ended", "And the question being put", "put the question on", "the motion for third reading was")):]
            if len(q) > 330:
                c.fail(f"{slot}: can't read {q!r}")
            passed = WON[re.findall(OUTCOME, q)[-1]]
            row = {"date": day, "yeas": printed["YEAS"], "nays": printed.get("NAYS", 0), "yes": sides["YEAS"], "no": sides.get("NAYS", []), "passed": passed,
                   "link": url, "type": ""}
            num = stage = None
            if b := re.search(r"question being put that Bill (\d+) be now read a (second|third) time, it was", q):
                num, stage = b.groups()
            elif b := re.match(r"the motion for (third) reading was", q):
                stage = b.group(1)
                order = re.findall(r"The Order being read for (second|third) reading of Bill (\d+),", text)[-1]
                num = order[1] if order[0] == stage else c.fail(f"{slot}: {order}")
            if num:
                code = num if s == SESSIONS[0] else f"{num} (session {s})"
                title, _, steps = listed[s].get(num) or c.fail(f"{slot}: no Bill {num} in session {s}")
                if steps.get({"second": "2 nd Reading", "third": "3 rd Reading"}[stage]) != ("Passed" if passed else "Defeated", day):
                    c.fail(f"{slot}: Bill {num} {stage} reading, {'passed' if passed else 'defeated'}; its page has {steps}")
                checked += 1
                row |= {"kind": stage + "Reading", "bill": code, "title": f"{title} (Bill {num}) — {stage} reading", "subject": f"That Bill {num}, {title}, be now read a {stage} time."}
            else:
                kind, title = MOTIONS.get(slot) or c.fail(f"add a heading to nb_motions.json for {slot}: {text[-900:]!r}")
                used.add(slot)
                plain = re.search(r"Motion (\d+)( as amended)?,? was resolved", q)
                if plain:
                    n, amended = plain.groups()
                    if "amendment" in title or bool(amended) != title.endswith("— as amended"):
                        c.fail(f"{slot}: {title!r} but {q!r}")
                    given = re.findall(rf"({MEMBER}) gave [Nn]otice of Motion {n} that on [^:]*?(?:following resolution|following), seconded by [^:]*: (.*?)(?= (?:{MEMBER}(?:, [\w ]+,)? (?:gave|announced|rose|moved|laid)|Pursuant to|And then,|The Order |The House|On motion|Madam Speaker)|$)", text) \
                        or c.fail(f"{slot}: no notice of Motion {n}")
                    row["mover"] = find(given[-1][0], day) if not amended else ""
                    words = given[-1][1] if not amended else re.findall(rf"Motion {n} as amended as follows: (.*?) And the question being put, Motion {n} as amended", text)[-1]
                    words = re.sub(r"^.*?BE IT THEREFORE RESOLVED", "", words) if "BE IT THEREFORE RESOLVED" in words else words
                    subject = c.tidy(re.sub(r"[;,]? BE IT FURTHER RESOLVED that", "; that", words))
                else:
                    which = "sub-amendment" if re.search(r"sub- ?amendment", q) else "amendment" if "amendment" in q else c.fail(f"{slot}: can't read {q!r}")
                    if which not in title or (which == "amendment") == ("sub-amendment" in title):
                        c.fail(f"{slot}: {title!r} but {q!r}")
                    # The last such change moved, or the one whose debate was resumed.
                    marks = [(x.start(), x.group(2).lower(), x.group(1), x.group(3)) for x in CHANGE.finditer(text)]
                    again = [x for x in RESUMED.finditer(text) if x.group(1) == which]
                    mine = [x for x in marks if x[1] == which]
                    if again and (not mine or again[-1].start() > mine[-1][0]):
                        what, n, who = again[-1].group(2, 3, 4)
                        mine = [x for x in mine if re.search(rf"\b{what} {n}\b", x[3][:300]) and find(x[2], day) is find(who, day)]
                    if not mine:
                        c.fail(f"{slot}: can't find the {which} in {text[-1500:]!r}")
                    subject, row["mover"] = mine[-1][3], find(mine[-1][2], day)
                    about = re.search(r"\b(Motion|Bill) (\d+)\b", subject)
                    if about and about.group(1) == "Bill":
                        num = about.group(2)
                        row["bill"] = num if s == SESSIONS[0] else f"{num} (session {s})"
                        title = title.replace("{bill}", f"{listed[s][num][0]} (Bill {num})")
                    if ("bill" in row) != (kind == "readingAmendment"):
                        c.fail(f"{slot}: {kind} about {about and about.group()}")
                subject = re.sub(r"^(that|THAT) ", "That ", subject)
                row |= {"title": title, "kind": kind, "subject": subject if len(subject) <= 400 else subject[:subject.rindex(" ", 0, 400)] + "…"}
            if row.get("bill"):
                voted[row["bill"]] = (s, num)
            votes.append(row)
        said[s] += " " + " ".join(before)
    if set(MOTIONS) - used:
        c.fail("headings without a vote:", sorted(set(MOTIONS) - used))
    if (a := sum(len(re.findall(r"recorded division(?! vote)", x)) for x in said.values())) != len(votes):
        c.fail(f"the Journals mention {a} recorded divisions, {len(votes)} were read")
    print(f"  {checked} readings agree with the dates in the Status of Bills")
    c.finish("nb", people, votes, source="Legislative Assembly of New Brunswick, Journals", source_url=f"{JOURNALS}/{LEG}/{SESSIONS[0]}",
             fetched=datetime.date.fromtimestamp((RAW / f"list-{LEG}-{SESSIONS[0]}.html").stat().st_mtime).isoformat(), parliament=LEG, session=SESSIONS[0], seats=seats,
             start=elected, bills={code: bill(code, s, n, listed[s]) for code, (s, n) in voted.items()},
             note=f"The official Journals for {len(MISSING)} sitting{'s' * (len(MISSING) > 1)} aren't online yet, so any votes held then are missing." if MISSING else "")


if __name__ == "__main__":
    main()
