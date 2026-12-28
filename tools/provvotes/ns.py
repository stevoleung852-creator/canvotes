#!/usr/bin/env python3
"""Recorded votes of the Nova Scotia House of Assembly -> votes-ns.json.

Source: the House's Debates (Hansard), one web page per sitting day. A recorded vote is a table headed YEAS and NAYS with
full names, followed by the Clerk's count ("For, 39. Against, 11."). The question is what the Speaker put just before.
The bills and their stages are from the House's own bill pages, whose reading dates have to match the votes.
The site asks for ten seconds between requests, so a first run takes about an hour.
"""
import collections, datetime, html, json, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as c

SITE = "https://nslegislature.ca/legislative-business"
RAW = c.raw("ns")
ASSEMBLY, SESSION = 65, 1
HERE = f"assembly-{ASSEMBLY}-session-{SESSION}"
PC, IND, LIB = ("PC", "Progressive Conservative Association of Nova Scotia"), ("IND", "Independent"), ("LIB", "Nova Scotia Liberal Party")
# https://en.wikipedia.org/wiki/65th_General_Assembly_of_Nova_Scotia
CHANGES = {"Lunenburg West": [("2024-11-26", *PC), ("2025-10-27", *IND), ("2026-05-11", *LIB)]}
BYELECTIONS = {"Chéticamp-Margarees-Pleasant Bay": "2026-06-23"}
# Names as Hansard misprints them.
ALIAS = {"Suzie Hansen": "Suzy Hansen", "Diane Timmins": "Dianne Timmins", "Tim Halman": "Timothy Halman", "Danny MacGillivary": "Danny MacGillivray",
         "Ryan Robichaud": "Ryan Robicheau", "Twila Gross": "Twila Grosse", "Tom Taggar": "Tom Taggart", "Colton LeBlancoHon": "Colton LeBlanc"}
# Votes Hansard prints with fewer names than the Clerk counted, so nobody can say how the others voted. Left out.
# (On 26 February 2025: the amendment keeping the Law Amendments Committee, 39 names for 40, and Resolution No. 5 itself, 38 for 40.)
SHORT = {"2025-02-26 2": (12, 39), "2025-02-26 3": (38, 12)}
MOTIONS = json.loads((pathlib.Path(__file__).resolve().parent / "ns_motions.json").read_text(encoding="utf-8"))
NUMBER = {"zero": 0, "nil": 0, "none": 0}
STAGE = {"second": ("secondReading", "second reading", "Second Reading Passed"), "third": ("thirdReading", "third reading", "Third Reading Passed")}


def days():
    out = {}
    for n in range(20):
        page = c.text(c.get(f"{SITE}/hansard-debates/{HERE}?page={n}", RAW / "list" / f"{n}.html", fresh=True))
        found = set(re.findall(rf"{HERE}/(house_\w+)\"", page)) - set(out)
        if not found:
            return out
        for f in found:
            y, m, d = re.match(r"house_(\d\d)([a-z]{3})(\d\d)", f).groups()
            out[f] = c.iso(f"{datetime.datetime.strptime(m, '%b').strftime('%B')} {int(d)}, 20{y}")
    c.fail("the list of debates didn't end")


COUNT = re.compile(r"\bFor, ?(\w+)[.,;]?\s*Against, ?(\w+)")
ROLL = re.compile(r"\[The\s+Clerks?\s+call(?:s|ed)\s+the\s+roll\.?\s*\]|Clerks?\s+will\s+(?:now\s+)?conduct\s+(?:a|the)\s+recorded\s+vote", re.I)


def lists(where, region, full, count):
    """(yeas, nays) as printed, from the page between the roll call and the Clerk's count: a table of two columns (which
    goes on after a page break in a second table, or as a name to a paragraph), or now and then paragraphs of two names,
    then of one name once the shorter column has ended. The count says which column that was."""
    region = re.sub(r"\[\s*(?:<a [^>]*>)?Page \d+(?:</a>)?\s*\]", "", region)
    known = lambda y: not y or c.key(re.sub(r"^Hon\. ?", "", y)) in full
    last = region.lower().rfind("</table>")
    rows = [[c.plain(x) for x in re.split(r"(?i)<td[^>]*>|<th\b[^>]*>", r)[1:]] for r in re.split(r"(?i)<tr[^>]*>", region[:max(last, 0)])]
    rows = [r for r in rows if any(r)]
    if last >= 0 and rows.pop(0) != ["YEAS", "NAYS"]:
        c.fail(f"{where}: no headings")
    for x in re.findall(r"<p>(.*?)</p>", region[max(last, 0):], re.S):
        x = c.plain(x)
        if not x or re.match(r"\[|THE (?:CLERK|SPEAKER)|YEAS NAYS$|\S{0,2}Please ", x):
            continue
        words = x.split(" ")
        good = [q for q in ((" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words) + 1)) if all(map(known, q))]
        if len(good) != 1 or (not good[0][1] and rows and rows[-1][1] and last >= 0):
            c.fail(f"{where}: can't place {x!r}")
        rows.append(list(good[0]))
    if last < 0 and count[0] < count[1]:
        rows = [r if r[1] else ["", r[0]] for r in rows]
    if any(len(r) != 2 for r in rows):
        c.fail(f"{where}: {[r for r in rows if len(r) != 2]}")
    return [r[0] for r in rows if r[0]], [r[1] for r in rows if r[1]]


def bill(num, listed):
    if num not in listed:
        c.fail(f"no Bill {num} in the list")
    title, kind = listed[num]
    url = f"{SITE}/bills-statutes/bills/{HERE}/bill-{num}"
    page = c.text(c.get(url, RAW / "bills" / f"{num}.html", fresh=False))
    dates = {}
    for stage, cell in re.findall(r"<tr class=\"(?:odd|even)\"><td>([^<]+)</td><td>(.*?)</td>", re.sub(r"\s+", " ", page)):
        got = re.findall(r"[A-Z][a-z]+ \d{1,2}, \d{4}", c.plain(cell))
        if got:
            dates[stage] = c.iso(got[-1])
    b = c.bill(num, title, url, assent=dates.get("Royal Assent"), passed=dates.get("Third Reading Passed"), government=kind.startswith("Government"), kind=kind,
               status=next((s for s in ("Royal Assent", "Third Reading Passed", "Second Reading Passed", "First Reading") if s in dates), ""))
    return b, dates


def main():
    people, info, elected, seats = c.current("ns", byelections=BYELECTIONS, changes=CHANGES)
    names = c.Names(people, ALIAS)
    page = re.sub(r"\s+", " ", c.text(c.get(f"{SITE}/bills-statutes/bills/{HERE}", RAW / "bills.html", fresh=True)))
    listed = {n: (re.sub(r"^(.+), (An Act \w+)$", r"\2 \1", html.unescape(t).rstrip("*").strip()), k.strip()) for t, k, n in
              re.findall(rf"{HERE}/bill-\d+\">([^<]*)</a><br>\s*([^<]*?)\s*</td>\s*<td[^>]*>\s*<a [^>]*>(\d+)</a>", page)}
    if len(listed) < 200:
        c.fail(f"only {len(listed)} bills in the list")
    full = {c.key(p["name"]) for p in people} | {c.key(a) for a in ALIAS}
    votes, bills, used, checked, todo = [], {}, set(), 0, []
    for name, day in sorted(days().items(), key=lambda x: (x[1], x[0])):
        t = c.text(c.get(f"{SITE}/hansard-debates/{HERE}/{name}", RAW / "hansard" / f"{name}.html"))
        long = datetime.date.fromisoformat(day)
        if not re.search(rf"{long:%B} {long.day}, {long.year}".replace(" ", r"\s+"), t, re.I):
            c.fail(f"{name} isn't dated {day}")
        flat = re.sub(r"<[^>]+>", lambda x: " " * len(x.group()), t)
        counts, start = list(COUNT.finditer(flat)), 0
        if len(re.findall(r"\bYEAS\b", flat)) > len(counts) or len(re.findall(r"Clerks?\s+will\s+(?:now\s+)?conduct\s+(?:a|the)\s+recorded\s+vote", flat)) != len(counts):
            print(f"  look at {name}: {len(counts)} counts, {len(re.findall(r'YEAS', flat))} lists, "
                  f"{len(re.findall(r'Clerks?\s+will\s+(?:now\s+)?conduct\s+(?:a|the)\s+recorded\s+vote', flat))} roll calls")
        for k, n in enumerate(counts, 1):
            slot = f"{day} {k}"
            calls = list(ROLL.finditer(flat, start, n.start())) or c.fail(f"{slot}: no roll call before the count")
            printed = [int(NUMBER.get(x.lower(), x)) for x in n.groups()]
            sides = [[names.find(x, day=day) for x in side] for side in lists(slot, "<p>" + t[calls[-1].end():n.start()], full, printed)]
            begin, end = calls[-1].start(), n.end()
            after = c.plain(t[end:end + 2500])
            result = re.search(r"The (?:motion|amendment)[^.]{0,40} is (carried|defeated|lost)", after[:600]) or c.fail(f"{slot}: no result: {after[:500]!r}")
            paras = [re.sub(r" ?[«»] ?", " ", c.plain(x)) for x in t[start:begin].split("</p>")]
            paras = [x for x in paras if x and not re.match(r"\[", x)]
            start = end
            row = {"date": day, "yeas": printed[0], "nays": printed[1], "yes": sides[0], "no": sides[1], "passed": result.group(1) == "carried",
                   "link": f"{SITE}/hansard-debates/{HERE}/{name}", "type": ""}
            put = [x for x in paras[-14:] if re.search(r"\b[Tt]he (?:motion|question|amendment) is\b|\bmotion (?:is|on the floor)|that the question be now put", x)]
            q = " ".join(put[-2:])
            r = [x for x in re.finditer(r"(?:for|that) (second|third) reading (?:of|on) Bill Nos?\. (\d+)|Bill No\. (\d+)(?:, [^.]{3,120},?)? be (?:now )?read (?:for )?a (second|third) time", q)]
            if slot in SHORT:
                if (len(sides[0]), len(sides[1])) != SHORT[slot]:
                    c.fail(f"{slot} was left out for its missing names, and now has {len(sides[0])}-{len(sides[1])} for {printed}")
                print(f"  {slot} left out: {len(sides[0])}-{len(sides[1])} names for {printed[0]}-{printed[1]} votes")
                continue
            if slot in MOTIONS:
                kind, title, subject, num = MOTIONS[slot]
                used.add(slot)
                row |= {"kind": kind, "title": title, "subject": subject}
                if num:
                    row["bill"] = num
                    row["title"] = title.replace("{bill}", f"{listed[num][0]} (Bill {num})")
            elif r and put and r[-1].group(0) in put[-1]:
                stage, num = (r[-1].group(1), r[-1].group(2)) if r[-1].group(1) else (r[-1].group(4), r[-1].group(3))
                kind, word, passed = STAGE[stage]
                row |= {"kind": kind, "bill": num, "title": f"{listed.get(num, ('?',))[0]} (Bill {num}) — {word}",
                        "subject": f"That Bill No. {num}, {listed.get(num, ('?',))[0]}, be now read a {stage} time."}
            else:
                todo.append(f"{slot} {printed} {result.group(1)}: " + " // ".join(paras[-9:])[-700:])
                continue
            if row.get("bill"):
                num = row["bill"]
                if num not in bills:
                    bills[num] = bill(num, listed)
                if row["kind"] in ("secondReading", "thirdReading"):
                    want = bills[num][1].get("Second Reading Passed" if row["kind"] == "secondReading" else "Third Reading Passed")
                    if row["passed"] != (want == day):
                        c.fail(f"{slot}: Bill {num} {row['kind']} {result.group(1)}, its page has {bills[num][1]}")
                    checked += 1
                    if not row["passed"]:
                        bills[num][0]["defeated"] = True
                        bills[num][0]["status"] = f"Defeated at {'second' if row['kind'] == 'secondReading' else 'third'} reading"
            votes.append(row)
    if todo:
        c.fail(f"{len(todo)} votes need a line in ns_motions.json:\n\n" + "\n\n".join(todo))
    if set(MOTIONS) - used:
        c.fail("lines without a vote:", sorted(set(MOTIONS) - used))
    print(f"  {checked} readings agree with the dates on the bills' own pages")
    c.finish("ns", people, votes, source="Nova Scotia House of Assembly, Debates (Hansard)", source_url=f"{SITE}/hansard-debates/{HERE}",
             fetched=datetime.date.fromtimestamp((RAW / "list" / "0.html").stat().st_mtime).isoformat(), parliament=ASSEMBLY, session=SESSION, seats=seats,
             start=elected, bills={k: b for k, (b, _) in bills.items()},
             note="Two votes on 26 February 2025, one of them the final vote on changing the House's rules, are left out because the debates print fewer names than the official count.")


if __name__ == "__main__":
    main()
