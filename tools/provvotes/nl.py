#!/usr/bin/env python3
"""Recorded divisions of the Newfoundland and Labrador House of Assembly -> votes-nl.json.

Source: the House's Hansard, one web page per sitting day. Under the heading "Division" a table officer reads out the full
names of those rising for and then against, and the Clerk gives the count ("the ayes: 20; the nays: 17."). The bills and
their stages are from the House's Progress of Bills, whose reading dates have to match the votes. What was being voted on
is said in the debate, often hours earlier, so each vote has a line in nl_motions.json; the script checks its wording
against the page of the day named there.
"""
import datetime, html, json, pathlib, re, sys, urllib.parse
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as c

SITE = "https://www.assembly.nl.ca/HouseBusiness"
SESSION = 1
HERE, BILLS = f"{SITE}/Hansard/ga51session{SESSION}/", f"{SITE}/Bills/ga51session{SESSION}/"
RAW = c.raw("nl")
# Left the PC caucus on the floor of the House on 14 September 2026, just before that day's vote: Hansard of that day.
CHANGES = {"Lake Melville": [("2025-10-14", "PC", "Progressive Conservative Party"), ("2026-09-14", "IND", "Independent")]}
# Names as Hansard misprints or shortens them.
ALIAS = {"Betina Ford": "Bettina Ford", "Joe Power": "Joseph Power", "Joesph Power": "Joseph Power", "Eddy Joyce": "Eddie Joyce", "Bernie Davis": "Bernard Davis"}
MOTIONS = json.loads((pathlib.Path(__file__).resolve().parent / "nl_motions.json").read_text(encoding="utf-8"))
COUNT = re.compile(r"\b[Tt]he ayes: (\d+); the nays: (\d+)\.")
LABEL = re.compile(r"^(?:TABLE OFFICER|CLERK)(?: \([^)]*\))?: ", re.I)


def paras(b):
    t = c.text(b)
    t = re.sub(r"</?(?:span|strong|em|b|i|u|a)\b[^>]*>", "", t[t.find("<body"):])     # these can fall inside a word
    return [x for x in (c.plain(p) for p in re.split(r"</p>", t)) if x]


def progress():
    page = c.text(c.get(BILLS, RAW / "bills.html", fresh=True)).replace("Novemeber", "November")
    out, cells = {}, re.findall(r"<td[^>]*>(.*?)</td>", page, re.S)
    for i, first in enumerate(cells):      # most rows have no <tr> of their own, so a row starts at its number
        if m := re.fullmatch(r"(\d+)\.", c.plain(first)):
            row = [c.plain(x) for x in cells[i:i + 9]]
            if m.group(1) in out or len(row) != 9 or any(re.fullmatch(r"\d+\.", x) for x in row[1:]):
                c.fail(f"Progress of Bills, Bill {m.group(1)}: {row}")
            url = re.search(r'href="([^"]*)"', cells[i + 1])
            day = lambda x: c.iso(re.findall(r"[A-Z][a-z]+ \d+, \d{4}", x)[-1]) if re.search(r"\d, \d{4}", x) else ""
            out[m.group(1)] = {"title": re.sub(r"^(.*) \(Amdt\.\)$", r"An Act to Amend the \1", row[1]), "url": urllib.parse.urljoin(BILLS, url.group(1)) if url else BILLS,
                               "secondReading": day(row[3]), "thirdReading": day(row[6]), "assent": day(row[7])}
    if len(out) < 40:
        c.fail(f"only {len(out)} bills")
    return out


def main():
    people, info, elected, seats = c.current("nl", changes=CHANGES)
    names = c.Names(people, ALIAS)
    full = {c.key(p["name"]) for p in people} | {c.key(x) for x in ALIAS}
    listed = progress()
    page = c.text(c.get(HERE, RAW / "list.html", fresh=True))
    days = {}
    for u in dict.fromkeys(re.findall(r'(?i)href="([^"]*\d\d-\d\d-\d\d[^"]*\.html?)"', page)):
        y, m, d = re.search(r"(\d\d)-(\d\d)-(\d\d)", u).groups()
        days[u] = f"20{y}-{m}-{d}"
    text = {}
    for u, day in days.items():
        P = paras(c.get(urllib.parse.urljoin(HERE, urllib.parse.quote(u)), RAW / "hansard" / u.rsplit("/", 1)[-1]))
        date = datetime.date.fromisoformat(day)
        if f"{date:%B} {date.day}, {date.year}".lower() not in " ".join(P[:4]).lower():
            c.fail(f"{u} isn't dated {day}: {P[:3]}")
        text.setdefault(day, []).append((u, P))
    votes, used, voted, checked, todo = [], set(), {}, 0, []
    for day in sorted(text):
        k = 0
        for u, P in text[day]:
            heads = [i for i, p in enumerate(P) if re.fullmatch(r"Division\.?", p)]
            counts = [i for i, p in enumerate(P) if re.search(r"(?i)\b(?:ayes|yeas)\b\W{0,3}(?:are |were )?\d|\bnays\b\W{0,3}(?:are |were )?\d", p)]
            if len(heads) != len(counts) or any(not h < n for h, n in zip(heads, counts)) or any(not n < h for n, h in zip(counts, heads[1:])):
                c.fail(f"{day}: {len(heads)} divisions, {len(counts)} counts")
            for h, n in zip(heads, counts):
                k += 1
                slot, side, sides = f"{day} {k}", None, {"a": [], "n": []}
                printed = [int(x) for x in (COUNT.search(P[n]) or c.fail(f"{slot}: can't read {P[n]!r}")).groups()]
                for p in P[h + 1:n]:
                    who = [x.strip() for x in re.sub(r"[.;]$", "", LABEL.sub("", p)).split(",") if x.strip()]
                    if who and all(c.key(x) in full for x in who):
                        sides[side or c.fail(f"{slot}: names before the question")] += [names.find(x, day=day) for x in who]
                    elif re.search(r"those (?:in favour|against)\b.*\b(?:rise|stand)\b", p):
                        side = "a" if "in favour" in p else "n"
                    elif sum(c.key(x) in full for x in who) or LABEL.match(p) and "independent Member" not in p:
                        c.fail(f"{slot}: can't read {p!r}")
                after = " ".join(P[n + 1:n + 4])
                result = re.search(r"[Mm]otion (?:has been|is) (carried|defeated)|amendment has been (carried|defeated)", after) or c.fail(f"{slot}: no result in {after!r}")
                passed = "carried" in result.group()
                row = {"date": day, "yeas": printed[0], "nays": printed[1], "yes": sides["a"], "no": sides["n"], "passed": passed, "link": urllib.parse.urljoin(HERE, urllib.parse.quote(u)), "type": ""}
                near = " ".join(P[max(0, h - 40):h])
                if slot not in MOTIONS:
                    todo.append(f"{slot} {printed} {result.group(1) or result.group(2)}: {near[-900:]}")
                    continue
                m = MOTIONS[slot]
                used.add(slot)
                if ("amendment" in m["title"]) != ("amendment" in " ".join(P[h + 1:n])):
                    c.fail(f"{slot}: {m['title']!r}, but the question was {' '.join(P[h + 1:n])[:300]!r}")
                said = c.key(" ".join(x for _, Q in text[m.get("said", day)] for x in Q))
                if c.key(m["check"]) not in said:
                    c.fail(f"{slot}: {m['check']!r} isn't in Hansard of {m.get('said', day)}")
                title = m["title"]
                if b := m.get("bill"):
                    info_ = listed.get(b) or c.fail(f"{slot}: no Bill {b}")
                    row["bill"], title = b, title.replace("{bill}", f"{info_['title']} (Bill {b})")
                    voted[b] = info_
                    if m["kind"] in ("secondReading", "thirdReading"):
                        if passed != (info_[m["kind"]] == day):
                            c.fail(f"{slot}: Bill {b} {m['kind']} {result.group()}, Progress of Bills has {info_}")
                        checked += 1
                row |= {"kind": m["kind"], "title": title, "subject": m["subject"], "mover": names.find(m["mover"], day=day)}
                votes.append(row)
    if todo:
        c.fail(f"{len(todo)} votes need a line in nl_motions.json:\n\n" + "\n\n".join(todo))
    if set(MOTIONS) - used:
        c.fail("lines without a vote:", sorted(set(MOTIONS) - used))
    print(f"  {checked} readings agree with the Progress of Bills")
    c.finish("nl", people, votes, source="Newfoundland and Labrador House of Assembly, Hansard", source_url=HERE,
             fetched=datetime.date.fromtimestamp((RAW / "list.html").stat().st_mtime).isoformat(), parliament=51, session=SESSION, seats=seats, start=elected,
             bills={b: c.bill(b, x["title"], x["url"], assent=x["assent"] or None, passed=x["thirdReading"] or None, government=True, kind="Government Bill",
                              status="Royal Assent" if x["assent"] else "Passed" if x["thirdReading"] else "") for b, x in voted.items()})


if __name__ == "__main__":
    main()
