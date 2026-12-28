#!/usr/bin/env python3
"""Recorded divisions of the Legislative Assembly of Saskatchewan -> votes-sk.json.

Source: the Assembly's Minutes, one web page per sitting day, listed in its archive. A division is printed as "YEAS — 29",
the members' full names one to a line, "NAYS — 22", more names. A bill's stages are from the Assembly's Progress of Bills
charts (PDF), whose third reading dates have to match the votes. A few motions need a short heading, kept in sk_motions.json.
"""
import collections, datetime, html, json, pathlib, re, sys, urllib.error
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as c

SITE, DOCS = "https://www.legassembly.sk.ca", "https://docs.legassembly.sk.ca/legdocs/Assembly/Minutes"
LIST, BILLS = SITE + "/legislative-business/archive/", SITE + "/legislative-business/bills/"
RAW = c.raw("sk")
LEG = 30
# Left the NDP caucus on 5 May 2026: https://en.wikipedia.org/wiki/Betty_Nippi-Albright, https://www.ctvnews.ca/saskatoon/article/betty-nippi-albright-to-leave-ndp-caucus-sit-as-independent/
# Removed from the Saskatchewan Party caucus on 7 December 2026: https://en.wikipedia.org/wiki/Racquel_Hilbert
CHANGES = {"Saskatoon Centre": [("2024-10-28", "NDP", "Saskatchewan NDP"), ("2026-05-05", "IND", "Independent")],
           "Humboldt-Watrous": [("2024-10-28", "SKP", "Saskatchewan Party"), ("2026-12-07", "IND", "Independent")]}
MOTIONS = json.loads((pathlib.Path(__file__).resolve().parent / "sk_motions.json").read_text(encoding="utf-8"))
DIVISION = re.compile(r"(yeas|nays)(?: / (?:pour|contre))?\s*[—–-]\s*(\d+|nil)$", re.I)
RESULT = re.compile(r"(agreed to|agreed|negatived|passed under its title) on the following recorded division")


def lines(b):
    """The paragraphs of a page saved from Word."""
    t = b.decode("cp1252", "replace")
    t = re.sub(r"\s+", " ", re.sub(r"<!--.*?-->|<(script|style)\b.*?</\1>", " ", t[t.find("<body"):], flags=re.S))
    t = re.sub(r"</(p|h\d|li|tr|div)>|<br[^>]*>", "\n", t, flags=re.I)
    return [x for x in (c.tidy(l) for l in html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xad", "").split("\n")) if x]


def days(elected):
    """{date: (address of the minutes page, address of the PDF)} since the election."""
    out = {}
    for n in range(1, 100):
        page = c.text(c.get(f"{LIST}?page={n}", RAW / "archive" / f"{n:02}.html", fresh=True))
        for day, body in re.findall(r'id="(\d{8})" class="panel-collapse(.*?)(?=<div[^>]*id="\d{8}"|id="\d{8}"|$)', page, re.S):
            day = f"{day[:4]}-{day[4:6]}-{day[6:]}"
            for url in re.findall(rf'"({DOCS}/{LEG}L\dS/[^"]*\.html?)"', body):
                out[url] = day
        ids = re.findall(r'id="(\d{8})"', page)
        if not ids or min(ids) < elected.replace("-", ""):
            return out
    c.fail("the archive didn't end")


def charts(page):
    """{number: {'first', 'third', 'assent'}} from the Progress of Bills charts of this Legislature."""
    out = {}
    urls = {"current": re.search(r'href="(/media/[^"]*/progress-of-bills[^"]*\.pdf)"', page).group(1)}
    urls |= {f"{LEG}-{n}": u for u, n in re.findall(rf'href="(/media/[^"]*\.pdf)"[^>]*>\s*(\d)\w\w Session {LEG}th Legislature', page)}
    for name, u in urls.items():
        path = RAW / f"bills-{name}.pdf"
        c.get(SITE + u, path, fresh=True)
        cols = None
        for l in c.pdf_text(path).replace("\f", "\n").split("\n"):
            if re.search(r"No\.\s+EN\s+\*\s+Title", l):
                # First reading, Royal Recommendation, committee, second reading, committee, amendments, third reading, assent.
                cols = [m.start() for m in re.finditer(r"Reading|Rec\.|Comm\.|Date|Assent", l)]
                if len(cols) != 8:
                    c.fail(f"{path.name}: can't read the headings {l!r}")
                continue
            m = re.match(r"\s{4,16}(\d{1,3})\s", l)
            if m and cols:
                num = m.group(1)
                if num in out:
                    c.fail(f"{path.name}: Bill {num} twice")
                out[num] = {}
            elif re.search(r"\bBills\b", l) and not re.search(r"\d{4}", l):
                num = None
            if not cols or not out or num is None:
                continue
            near = -1
            for d in re.finditer(r"([A-Z][a-z]{2} \d\d),(?: (\d{4}))?|(?<![\d,] )\b(20\d\d)(?=\s*$|\s{3,})", l):
                near = min(range(near + 1, 8), key=lambda k: abs(cols[k] - d.start()), default=7)   # each date is in a later column than the last
                what = {0: "first", 3: "second", 6: "third", 7: "assent"}.get(near)
                if what and d.group(1):
                    out[num][what] = d.group(1) + ", " + (d.group(2) or "")
                elif what and d.group(3) and out[num].get(what, "").endswith(", "):
                    out[num][what] += d.group(3)
    full = lambda s: datetime.datetime.strptime(s, "%b %d, %Y").date().isoformat()
    return {n: {k: full(v) for k, v in row.items()} for n, row in out.items()}


def main():
    people, info, elected, seats = c.current("sk", changes=CHANGES)
    names = c.Names(people, {"Barrett Kropf": "Barret Kropf"})   # as printed in the minutes of 5 May 2025
    page = c.text(c.get(BILLS, RAW / "bills.html", fresh=True))
    progress = charts(page)
    votes, bills, used = [], {}, set()
    for url, day in sorted(days(elected).items(), key=lambda x: (x[1], x[0])):
        path = RAW / "minutes" / url.rsplit("/", 1)[1]
        try:
            L = None if c.CACHED and path.with_suffix(".pdf").exists() else lines(c.get(url, path))
        except urllib.error.HTTPError:
            L = None
        if L is None:
            # The page of a day or two is missing from the site: look in its PDF, which has to have no divisions.
            pdf = re.sub(r"-HTML\.html?$", ".pdf", url)
            c.get(pdf, path.with_suffix(".pdf"))
            if re.search(r"(?i)\byeas\b|recorded division", c.pdf_text(path.with_suffix(".pdf"))):
                c.fail(f"{day} has divisions but no web page: {pdf}")
            continue
        head = " ".join(L[:60])
        if c.iso(re.search(r"([A-Z][a-z]+ \d{1,2}, \d{4})", head).group(1)) != day:
            c.fail(f"{path.name} isn't dated {day}: {head[:200]!r}")
        body, i, k = [], 0, 0
        while i < len(L):
            m = DIVISION.match(L[i])
            if not m:
                if re.match(r"(?i)(yeas|nays)\b", L[i]):
                    c.fail(f"{path.name}: can't read {L[i]!r}")
                body.append(L[i])
                i += 1
                continue
            sides, printed = [], []
            for word in ("yeas", "nays"):
                m = DIVISION.match(L[i])
                if not m or m.group(1).lower() != word:
                    c.fail(f"{path.name}: expected {word}, found {L[i]!r}")
                printed.append(0 if m.group(2).lower() == "nil" else int(m.group(2)))
                sides.append([names.find(x, day=day) for x in L[i + 1:i + 1 + printed[-1]]])
                i += 1 + printed[-1]
            if i < len(L) and any(c.key(L[i]) == c.key(p["name"]) for p in people):
                c.fail(f"{path.name}: more names than {printed}: {L[i]!r}")
            k += 1
            near = " ".join(body[-7:])
            res = [x.group(1) for x in RESULT.finditer(near)] or c.fail(f"{path.name}: no result in {near[-300:]!r}")
            passed = res[-1] != "negatived"
            row = {"date": day, "yeas": printed[0], "nays": printed[1], "yes": sides[0], "no": sides[1], "passed": passed, "link": url, "type": ""}
            b = list(re.finditer(r"That Bill No\. (\d+) — (.{4,200}?)(?: be)?(?: now)? (?:introduced and )?read (the first|a second and third|a second|the third) time", near))
            # The last thing moved has to be the bill, not a motion that came after it.
            if b and "Bill No. " in [x for x in body[-7:] if re.search(r"\bThat |the said bill was then read", x)][-1].replace("the said bill", "Bill No. "):
                num, name, stage = b[-1].groups()
                name = re.sub(r" / .*", "", name)
                if "the said bill was then read a second and third time" in body[-1]:
                    stage = "a second and third"
                kind, word = {"a second": ("secondReading", "second reading"), "the third": ("thirdReading", "third reading"),
                              "a second and third": ("thirdReading", "second and third reading")}[stage]
                row |= {"title": f"{name} (Bill {num}) — {word}", "kind": kind, "bill": num,
                        "subject": f"That Bill No. {num}, {name}, be now read {stage} time" + ("." if stage == "a second" else " and passed under its title.")}
                p = progress.get(num) or c.fail(f"no Bill {num} in the charts")
                if passed and (p.get("second") if kind == "secondReading" else p.get("third")) != day:
                    c.fail(f"{day} Bill {num} {word}: the chart has {p}")
                if num not in bills:
                    bills[num] = c.bill(num, name, BILLS, status="Royal Assent" if p.get("assent") else "Passed" if p.get("third") else "", assent=p.get("assent"),
                                        passed=p.get("third"), government=int(num) < 600, kind="Government Bill" if int(num) < 600 else "Private Member's Bill")
                bills[num]["defeated"] = kind == "thirdReading" and not passed
                if bills[num]["defeated"]:
                    bills[num]["status"] = "Defeated at third reading"
            else:
                slot = f"{day} {k}"
                kind, title = MOTIONS.get(slot) or c.fail(f"add a heading to sk_motions.json for {slot}: {near[-900:]!r}")
                used.add(slot)
                amend = bool(re.search(r"question being put on the amendment", body[-1]))
                if amend != ("amendment" in title):
                    c.fail(f"{slot}: {title!r} but {body[-1]!r}")
                starts = [j for j, x in enumerate(body) if re.search(r"(?i)\bmoved by (?!.*adjourned)|proposed motion", x) and not (j < len(body) - 1 and x.endswith("."))]
                changes = [j for j in starts if re.search(r"proposed amendment", body[j]) or body[j].startswith("A debate arising, it was moved by")]
                at = changes[-1] if amend else [j for j in starts if j not in changes][-1]
                words = []
                for x in body[at + 1:]:
                    if re.match(r"(The|A) debate |The question being|and the proposed amendment|Leave of the", x):
                        break
                    words.append(x)
                who = re.search(r"(?i)moved by (?:the Hon\. )?(.+?)(?:, seconded by .*)?:$|motion of (?:the Hon\. )?(.+?)(?:, seconded by .*)?:$", body[at]) or c.fail(f"{slot}: who moved {body[at]!r}")
                subject = c.tidy(" ".join(words)) or c.fail(f"{slot}: no wording")
                if "humble address" in subject.lower():
                    subject = subject[subject.index("We, His Majesty"):] if not amend else subject
                if "the motion as amended" in body[-1]:
                    # The wording voted on: every amendment so far has replaced all the words after "the Assembly".
                    was = c.tidy(" ".join(x for x in body[changes[-1] + 1:] if not re.match(r"(The|A) debate |The question being", x)))
                    m = re.match(r"That all (?:the )?words (?:after|following) “that the Assembly”,? be (?:removed and )?replaced with: (.*)", re.sub(r"“the Assembly”", "“that the Assembly”", was), re.I) or c.fail(f"{slot}: {was!r}")
                    subject, row["title"] = "That the Assembly " + m.group(1), None
                    title += " — as amended"
                subject = re.sub(r",$", ".", subject)
                row |= {"title": title, "kind": kind, "subject": subject if len(subject) <= 400 else subject[:subject.rindex(" ", 0, 400)] + "…",
                        "mover": names.find(who.group(1) or who.group(2), day=day)}
            votes.append(row)
    if set(MOTIONS) - used:
        c.fail("headings without a vote:", sorted(set(MOTIONS) - used))
    print(f"  passed readings agree with the Progress of Bills charts ({len(progress)} bills)")
    c.finish("sk", people, votes, source="Legislative Assembly of Saskatchewan, Minutes", source_url=LIST,
             fetched=datetime.date.fromtimestamp((RAW / "archive" / "01.html").stat().st_mtime).isoformat(), parliament=LEG,
             session=max(int(re.search(r"L(\d)S/", v["link"]).group(1)) for v in votes), seats=seats, start=elected, bills=bills)


if __name__ == "__main__":
    main()
