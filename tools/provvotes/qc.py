#!/usr/bin/env python3
"""Recorded divisions of the National Assembly of Quebec -> votes-qc.json.

Source: the Assembly's Register of Recorded Divisions (assnat.qc.ca). Its table is filled by a request to
/Gabarits/RegistreDesVotes.aspx/Rechercher, which wants the page's own session cookie; each division then has a page
with the official number, date, totals, and every member's id, surname and party that day. Votes by show of hands
aren't in it. The register gives no result, so passed means more Yeas than Nays (two-thirds for the appointments that
need it, see APPOINTMENT). Each bill's page supplies its stages, and its own count of a vote where it prints one.
"""
import datetime, http.cookiejar, json, pathlib, re, sys, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as c

SITE = "https://www.assnat.qc.ca"
REGISTER = SITE + "/en/travaux-parlementaires/registre-des-votes/index.html"
RAW = c.raw("qc")
PARTY = {"PLQ": ("LIB", "Quebec Liberal Party"), "CAQ": ("CAQ", "Coalition Avenir Québec"), "PQ": ("PQ", "Parti Québécois"),
         "QS": ("QS", "Québec solidaire"), "PCQ": ("CON", "Conservative Party of Quebec"), "IND": ("IND", "Independent")}
# Appointments by the Assembly generally need two-thirds of its members' votes; a vote between half and two-thirds would
# need a person to read the record, so the script stops there.
APPOINTMENT = re.compile(r"^Appointment\b")


def register():
    """Newest legislature's divisions: [{DateVote, Numero, Titre, VoteURL}], and (legislature, session, first day)."""
    jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    page = c.text(c.get(REGISTER, RAW / "register.html", fresh=True, opener=jar))
    sessions = re.findall(r'<option[^>]*value="(\d+)" title="[^"]*?(\d+)\w\w Legislature, (\d)\w\w Session \((\w+ \d+, \d{4})', page)
    sessions = list(dict.fromkeys(sessions))
    newest = max(int(s[1]) for s in sessions)
    out = []
    for sid, leg, ses, first in sessions:
        if int(leg) != newest:
            continue
        ask = {"motsCles": "", "sessionLegislature": sid, "colonneTri": "thDefaut", "directionTri": "1", "numPage": "0",
               "quantiteParPage": "500", "codeLangue": "en", "rafraichirEtatPagination": "true"}
        body = c.get(SITE + "/Gabarits/RegistreDesVotes.aspx/Rechercher", RAW / f"list-{leg}-{ses}.json", fresh=True, opener=jar,
                     data=json.dumps(ask).encode(), headers={"Content-Type": "application/json; charset=utf-8", "X-Requested-With": "XMLHttpRequest"})
        d = json.loads(c.text(body))["d"]
        if len(d["Donnees"]) != d["NombreTotalDonnees"]:
            c.fail(f"session {leg}-{ses}: {len(d['Donnees'])} divisions of {d['NombreTotalDonnees']}")
        out += d["Donnees"]
    return out, newest, max(int(s[2]) for s in sessions if int(s[1]) == newest)


def members(people):
    """Give each member the Assembly's own id, surname and page."""
    page = c.text(c.get(SITE + "/en/deputes/index.html", RAW / "members.html", fresh=True))
    rows = re.findall(r'<td>\s*<a href="(/en/deputes/[^"]+-(\d+)/index\.html)">(.*?)</a>\s*</td>\s*<td>(.*?)</td>', page, re.S)
    by_riding = {c.key(c.plain(r[3])): r for r in rows}
    for p in people:
        r = by_riding.get(c.key(p["riding"])) or c.fail("no member page for", p["riding"])
        last, first = [x.strip() for x in c.plain(r[2]).split(",", 1)]
        if c.key(f"{first} {last}") != c.key(p["name"]):
            c.fail(f"{p['riding']}: current.json has {p['name']}, the Assembly has {first} {last}")
        p |= {"id": int(r[1]), "last": last, "link": SITE + r[0]}
    return {p["id"]: p for p in people}


def bills(numbers, leg):
    out, counts = {}, {}
    for code in sorted(numbers):
        num, ses = code.split("|")
        url = f"{SITE}/en/travaux-parlementaires/projets-loi/projet-loi-{num}-{leg}-{ses}.html"
        page = c.text(c.get(url, RAW / "bills" / f"{leg}-{ses}-{num}.html", fresh=True))
        t = c.plain(page[page.index('id="ancreContenuPrincipal"') + 27:])
        title = c.plain(re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S).group(1))
        title = re.sub(rf"^Bill n?°?\s*{num},?\s*", "", title)
        kind = re.search(r"Type (Government bills|Private Members. bills|Private bills) This bill", t)
        stages = t[t.index("Stages in the consideration"):]
        assent = re.search(r"Date of assent: (\w+ \d+, \d{4})", stages)
        passed = re.search(r"\bPassage Sitting held on (?:(?!Assent|Passage).)*", stages)
        passed = passed and passed.group(0)
        days = [c.iso(d) for d in re.findall(r"Sitting held on (\w+ \d+, \d{4})", passed or "")]
        done = [n for n, words in (("Committee stage", r"Committee stage Sitting"), ("Adoption in principle", r"Adoption in principle Sitting"),
                                   ("Introduced", r"Introduction ")) if re.search(words, stages)]
        ok = bool(assent) or bool(re.search(r"\bPassage Sitting[^.]*?(Majority vote|Vote ?: Pour (\d+), Contre (\d+)|adopt)", stages))
        if ok and not days:
            c.fail(f"Bill {num}: passed, but no date")
        out[num] = c.bill(num, title, url, assent=assent and c.iso(assent.group(1)),
                          passed=days[-1] if ok else None, government=bool(kind and "Government" in kind.group(1)),
                          kind=(kind.group(1).removesuffix("s") if kind else ""), status="Assented to" if assent else "Passed" if ok else done[0] if done else "")
        counts[num] = [tuple(map(int, m)) for m in re.findall(r"Vote ?: Pour (\d+), Contre (\d+), Abstention (\d+)", stages)]
    return out, counts


def french(v, no):
    """The register's French title of a division, for the few whose English title names the wrong member or bill."""
    url = SITE + v["VoteURL"].replace("/en/", "/fr/", 1)
    return c.plain(re.search(r'id="titreMotion"[^>]*>(.*?)</h1>', c.text(c.get(url, RAW / "votes" / f"fr-{no}.html")), re.S).group(1))


def kind_of(s):
    t = s.lower()
    is_bill = bool(re.search(r"\bbill \d+", t))
    if t.startswith("hoist"):
        return "readingAmendment"
    if re.match(r"amendments? proposed", t):
        return "amendment" if is_bill else "motion"
    if re.search(r"exceptional legislative procedure|extraordinary sittings|closure|end the debate", t):
        return "procedure"
    if re.match(r"passage in principle", t):
        return "secondReading"
    if re.match(r"passage|introduction, passage", t):
        return "thirdReading"
    if t.startswith("introduction"):
        return "bill"
    if re.match(r"reports?\b", t):
        return "reportStage" if is_bill or "committee of the whole" in t else "committee"
    if "opening speech" in t or "general policy" in t:
        return "throne"
    if "budget speech" in t or "budgetary policy" in t or "interim supply" in t or "estimates" in t:
        return "money"
    if t.startswith("business standing in the name of member"):
        return "opposition"
    return "motion"


STAGE = {"secondReading": "passage in principle", "thirdReading": "final passage", "bill": "introduction", "reportStage": "committee report",
         "readingAmendment": "attempt to postpone it", "amendment": "amendment"}


def title_of(s, kind, mover, bill):
    if bill and kind in STAGE:
        return f"{bill['title']} (Bill {bill['id']}) — {STAGE[kind]}"
    who = mover["name"] if mover else ""
    if "stating a grievance" in s and who:
        return f"{'Budget' if 'Budget' in s else 'Opening'} speech debate: motion stating a grievance, by {who}"
    if "stating a grievance" in s:
        where = re.search(r"\(([^)]*)\)$", s)
        return f"{'Budget' if 'Budget' in s else 'Opening'} speech debate: motion stating a grievance" + (f", from the member for {where.group(1)}" if where else "")
    m = re.search(r"[Mm]otion moved by .*?(?:\)|, [^,]*?(?:Leader|Premier|Whip|Minister)[^,]*?,?)\s+((?:\w+ing|to|that)\b.*)$", s)
    if m:
        return f"{'Opposition motion' if kind == 'opposition' else 'Motion'} {m.group(1)}"
    m = re.match(r"Motion moved (that the Assembly approve the Government’s general policy)", s)
    if m:
        return "Motion " + m.group(1)
    m = re.match(r"Appointment\s*[–-]\s*(.*)", s)
    if m:
        return "Appointment: " + m.group(1)[0].lower() + m.group(1)[1:]
    return s


def main():
    listed, leg, session = register()
    people, info, day, seats = c.current("qc", names={k: v for k, v in PARTY.values()})
    by_id = members(people)
    pages, wanted = [], set()
    for v in listed:
        l, s, no = re.search(r"/(\d+)-(\d+)-(\d+)/index", v["VoteURL"]).groups()
        page = c.text(c.get(SITE + v["VoteURL"], RAW / "votes" / f"{l}-{s}-{no}.html"))
        subject = c.plain(v["Titre"])
        head = c.plain(re.search(r'id="titreVote"[^>]*>(.*?)</h2>', page, re.S).group(1))
        m = re.match(r"Result of division No\. (\d+), (.*)$", head)
        if not m or m.group(1) != no or c.iso(m.group(2)) != v["DateVote"]:
            c.fail(f"division {no}: the page is headed {head!r}, the list says {v['DateVote']}")
        b = re.search(r"\bBill (\d+)", subject)
        if b:
            wanted.add(f"{b.group(1)}|{s}")
        pages.append((v, s, int(no), subject, b and b.group(1), page))
    if len(pages) != len({(p[1], p[2]) for p in pages}):
        c.fail("two divisions share a number")
    details, counts = bills(wanted, leg)
    # The register's English titles have carried a wrong bill number and a riding's previous member; the French ones are
    # the Assembly's working record, so where the two disagree the French is followed, and the change is printed.
    for i, (v, s, no, subject, code, page) in enumerate(pages):
        if code and c.key(details[code]["title"])[:40] not in c.key(subject):
            real = re.search(r"Projet de loi n\s?[º°o]\s?(\d+)", french(v, no), re.I).group(1)
            more, n = bills({f"{real}|{s}"}, leg)
            if c.key(more[real]["title"])[:40] not in c.key(subject):
                c.fail(f"division {no}: {subject!r} is neither Bill {code} nor Bill {real}")
            print(f"  division {no}: the English title says Bill {code}, the French title and the bill itself say Bill {real}")
            details |= more
            counts |= n
            pages[i] = (v, s, no, subject.replace(f"Bill {code}", f"Bill {real}"), real, page)

    votes, seen, odd = [], {}, []
    for v, s, no, subject, code, page in sorted(pages, key=lambda p: (p[0]["DateVote"], int(p[1]), p[2])):
        sides, totals = {}, {}
        for side, name in (("yes", "Pour"), ("no", "Contre"), ("ab", "Abstentions")):
            i = page.index(f'pnl{name}" class="votes"')
            block = page[i:page.find("<h3", i) if page.find("<h3", i) > 0 else page.index('id="voteNonDisponible"')]
            totals[side] = int(re.search(rf'id="nb{name}" value="(\d+)"', block).group(1))
            sides[side] = []
            for pid, inner in re.findall(r'<div id="(\d+)" class="depute">(.*?)</div>', block, re.S):
                last = c.plain(re.search(r'class="nom">(.*?)</span>', inner, re.S).group(1))
                label = c.plain(re.search(r'class="parti">(.*?)</span>', inner, re.S).group(1)).strip("() ")
                k, pn = PARTY.get(label) or c.fail(f"division {no}: unknown party {label!r}")
                p = by_id.get(int(pid))
                if not p:      # has left since: the page gives a surname only
                    p = by_id[int(pid)] = c.person("qc", last, "", k, pn, last=last, pid=int(pid), sitting=False)
                    people.append(p)
                    odd.append(f"{last} ({label}) has left")
                if c.key(p["last"]) != c.key(last):
                    c.fail(f"division {no}: member {pid} is {last!r} there and {p['name']!r} in the members list")
                seen.setdefault(id(p), (p, []))[1].append((v["DateVote"], k, pn))
                sides[side].append(p)
        mover = None
        m = re.search(r"\b(?:moved|proposed) by (M[\w.]*\.?\s+(?:(?!\(|,| as | that ).)+?)\s*(?:\(([^)]*)\)|,|$)", subject)
        if m:
            # The register's English titles have named a riding's previous member, so the riding has to agree too.
            last = c.key(re.sub(r"^M\w*\.?\s+", "", m.group(1)))
            hits = [p for p in people if c.key(p["last"]) == last and (not m.group(2) or c.key(p["riding"]) == c.key(m.group(2)))]
            if not hits:
                f = re.search(r"(?:de|par) (?:M\.|Mme|Mmes) (.+?) \(([^)]*)\)", french(v, no)) or c.fail(f"division {no}: who is {m.group(0)!r}?")
                hits = [p for p in people if c.key(p["last"]) == c.key(f.group(1)) and c.key(p["riding"]) == c.key(f.group(2))]
                if hits:
                    odd.append(f"division {no}: the English title says {m.group(1)}, the French title says {f.group(1)} ({f.group(2)})")
                    subject = subject.replace(m.group(1), f"M. {f.group(1)}" if "Mme" not in f.group(0) else f"Ms. {f.group(1)}")
            if len(hits) != 1:
                c.fail(f"division {no}: {m.group(0)!r} matches {[p['name'] for p in hits]}")
            mover = hits[0]
        kind = kind_of(subject)
        bill = details.get(code) if code else None
        ye, na = totals["yes"], totals["no"]
        if APPOINTMENT.match(subject) and na and ye / (ye + na) < 2 / 3 and ye > na:
            c.fail(f"division {no}: an appointment with less than two-thirds, check whether it passed")
        if kind in ("bill", "secondReading", "thirdReading") and bill and counts[code] and (ye, na, totals["ab"]) not in counts[code]:
            c.fail(f"division {no}: {ye}-{na}-{totals['ab']} in the register, {counts[code]} on the page of Bill {code}")
        row = {"date": v["DateVote"], "title": title_of(subject, kind, mover, bill), "subject": subject, "kind": kind, "type": re.split(r"\s[–-]\s|\smoved\s", subject)[0],
               "yeas": ye, "nays": na, "yes": sides["yes"], "no": sides["no"], "ab": sides["ab"], "abstained": totals["ab"],
               "link": SITE + v["VoteURL"], "no_": f"{leg}-{s}-{no}", "mover": mover}
        if bill:
            row["bill"] = code
        votes.append(row)
    for p, days in seen.values():      # the party printed next to the name that day
        spells = [d for i, d in enumerate(days) if i == 0 or d[1] != days[i - 1][1]]
        if len(spells) > 1 or spells[0][1] != p["party"]:
            p["spells"] = spells
            odd.append(f"{p['name']}: {spells}, now {p['party']}")
    for o in odd:
        print("  note:", o)
    c.finish("qc", people, votes, source="National Assembly of Quebec, Register of Recorded Divisions", source_url=REGISTER,
             fetched=datetime.date.fromtimestamp((RAW / "register.html").stat().st_mtime).isoformat(), parliament=leg, session=session,
             seats=seats, start=day, bills=details,
             note='The register doesn\'t print results, so "Passed" here means more Yes than No.')
    print(f"  checked against the count on the bill's own page: {sorted(k for k in counts if counts[k])}")


if __name__ == "__main__":
    main()
