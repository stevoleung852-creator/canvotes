#!/usr/bin/env python3
"""Political donations and party election spending, as totals only.

Federal (Elections Canada)
  * contributions "as submitted": https://www.elections.ca/fin/oda/od_cntrbtn_de_e.zip (and the "as reviewed" file, used
    only to cross-check)
  * party annual returns, quarterly returns and general election expenses returns, from the political financing search
    at https://www.elections.ca/WPAPPS/WPF/EN/Home/Index
Provinces
  * Ontario: party returns from https://finances.elections.on.ca
  * British Columbia: annual report contributions from https://contributions.electionsbc.gov.bc.ca/pcs/
  * Quebec: provincial contributions file from https://donnees.electionsquebec.qc.ca
  * Alberta: party contribution reports from https://efpublic.elections.ab.ca

PRIVACY: the source files list the people who gave. Names, cities and postal codes are read only to add up totals and
are never written to the output; main() refuses to write a file with any field outside the short list in check_shape().

    python3 -I tools/build_donations.py            download what is missing or more than 20 hours old, then build
    python3 -I tools/build_donations.py --cached   build from the files already in data-raw/donations/

Writes CanVotes/Resources/Data/donations.json. If any check fails nothing is written and the exit code is 1.
"""
import collections
import csv
import datetime
import email.utils
import html
import http.cookiejar
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "CanVotes" / "Resources" / "Data" / "donations.json"
RAW = ROOT / "data-raw" / "donations"
UA = {"User-Agent": "CanVotes-data/1.0"}
CACHED = "--cached" in sys.argv
TODAY = datetime.date.today()
FIRST, LAST = 2007, TODAY.year - 1          # calendar years; since 2007 only individuals can give to any of these
PROV_FIRST = 2018
EC = "https://www.elections.ca"
Table = collections.defaultdict

problems = []


def check(ok, message):
    print(("ok    " if ok else "FAIL  ") + message)
    if not ok:
        problems.append(message)


def money(text):
    text = re.sub(r"[^0-9.\-]", "", str(text or ""))
    return float(text) if text not in ("", "-", ".") else 0.0


# ---- Downloads ----------------------------------------------------------------------------------------------------

last_request = Table(float)


def wait(host, gap):
    pause = last_request[host] + gap - time.time()
    if pause > 0:
        time.sleep(pause)
    last_request[host] = time.time()


def request(url, data=None, headers=None, opener=None, gap=1.0):
    wait(urllib.parse.urlsplit(url).netloc, gap)
    req = urllib.request.Request(url, data, {**UA, **(headers or {})})
    with (opener.open(req, timeout=300) if opener else urllib.request.urlopen(req, timeout=300)) as r:
        return r.read(), r.geturl(), r.headers


def cached(name, fetch, hours=20.0):
    """The file data-raw/donations/<name>, fetched when it is missing or older than `hours`."""
    path = RAW / name
    if path.exists() and (CACHED or time.time() - path.stat().st_mtime < hours * 3600):
        return path
    if CACHED:
        raise SystemExit(f"FAIL  {path} is missing; run without --cached")
    path.parent.mkdir(parents=True, exist_ok=True)
    body = fetch()
    part = path.with_name(path.name + ".part")
    part.write_bytes(body)
    part.replace(path)
    return path


def big_file(url, name):
    """Large file: downloaded again only when the server's copy is newer. Returns (path, last-modified date)."""
    path, stamp = RAW / name, RAW / (name + ".modified")
    if not CACHED:
        req = urllib.request.Request(url, headers=UA, method="HEAD")
        with urllib.request.urlopen(req, timeout=60) as r:
            modified = r.headers.get("Last-Modified", "")
            size = int(r.headers.get("Content-Length") or 0)
        have = path.exists() and path.stat().st_size == size
        if not (have and (not stamp.exists() or stamp.read_text() == modified)):
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(name + ".part")
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600) as r, open(part, "wb") as f:
                while block := r.read(1 << 20):
                    f.write(block)
            part.replace(path)
        stamp.write_text(modified)
    day = email.utils.parsedate_to_datetime(stamp.read_text()).date().isoformat()
    return path, day


# ---- Elections Canada: search of party returns -----------------------------------------------------------------------

PERIODS = ("PP_C24", "PP_C2", "PP_C23", "PP_C76")   # the search splits returns by the law in force at the time


def party_returns(kind, period, status):
    """One bulk download from the search. kind: 11 annual, 3 quarterly, 4 general election. status: 1 as submitted,
    2 with Elections Canada's amendments."""
    def fetch():
        jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

        def step(url, fields=None):
            body = urllib.parse.urlencode(fields).encode() if fields is not None else None
            raw, _, _ = request(urllib.parse.urljoin(EC, url), body, opener=jar)
            return raw

        def action(page):
            return html.unescape(re.search(r'<form action="([^"]+)"', page)[1])

        def options(page, name):
            box = re.search(r'<select[^>]*name="%s".*?</select>' % name, page, re.S)
            return re.findall(r'<option[^>]*value="([^"]*)"', box[0]) if box else []

        text = lambda raw: raw.decode("utf-8", "replace")
        page = text(step("/wpapps/WPF/EN/Home/Index?returntype=1"))
        page = text(step(action(page), [("SelectedEntityCode", "6"), ("EntitySelected", "Next"), ("HomeAct", "-1"), ("PPAct", "-1")]))
        page = text(step(action(page), [("SelectedEntityCode", "6"), ("PPSelectedReportType", kind), ("ReportTypeSelected", "Next"), ("PPAct", "-1")]))
        page = text(step(action(page), [("SelectedEntityCode", "6"), ("PPSelectedReportType", kind), ("PPAct", period),
                                        ("Search", "Search Selected Financial Returns")]))
        base = [("ReturnStatus", status), ("ReportOption", "1")]
        base += [("SelectedPartyIds", x) for x in options(page, "SelectedPartyIds")] + [("SelectAllParties", "false")]
        base += [("SelectedEvents", x) for x in options(page, "SelectedEvents")] + [("SelectAllEvents", "false")]
        page = text(step(action(page), base + [("FindParties", "Find Parties")]))
        clients = options(page, "SelectedClientIds")
        page = text(step(action(page), base + [("SelectedClientIds", x) for x in clients] + [("SearchSelected", "Search Selected")]))
        current = re.search(r'<option selected="selected" value="(\d+)"', page)[1]
        raw = step(action(page), [("SelectedClientId", current), ("DownloadFormat", "3"), ("Button", "Download")])
        json.loads(raw.decode("cp1252"), strict=False)["SUMMARY_DATA"]   # raises if this is not the expected file
        return raw
    path = cached(f"ec/{kind}_{period}_{status}.json", fetch)
    return json.loads(path.read_bytes().decode("cp1252"), strict=False)["SUMMARY_DATA"]


# ---- Elections Canada: contributions file ----------------------------------------------------------------------------

SMALL = re.compile(r"contributions? of \$|anonym", re.I)
KINDS = ("party", "association", "candidate", "leadership")


def kind_of(entity, form, part):
    """Which total a row belongs to. Quarterly and weekly reports repeat rows in the annual or final return, part 2b of
    a party's return is money passed on to leadership contestants (counted in the contestants' returns), and part 2e is
    also counted elsewhere."""
    if part == "2e":
        return None
    if entity == "Registered parties" and form.startswith("20239") and part == "2a":
        return "party"
    if entity == "Registered associations" and form.startswith("20081"):
        return "association"
    if entity == "Candidates" and form.startswith("20120"):
        return "candidate"
    if entity == "Leadership contestants" and form.startswith("20192"):
        return "leadership"
    return None


def contributions(path, people=True):
    """The totals for a contributions file, kept in data-raw as sums (no names) so a second run takes seconds."""
    size, rules = path.stat().st_size, 2          # raise `rules` when add_up() or kind_of() changes
    keep = path.with_name(path.name + ".totals.json")
    if keep.exists():
        saved = json.loads(keep.read_text("utf-8"))
        if saved["key"] == [size, rules]:
            return [collections.Counter({tuple(k): v for k, v in part}) for part in saved["parts"]]
    parts = add_up(path, people)
    keep.write_text(json.dumps({"key": [size, rules], "parts": [[[list(k), v] for k, v in part.items()] for part in parts]}), "utf-8")
    return [collections.Counter(part) for part in parts]


def add_up(path, people):
    """Reads the file once. Names and postal codes are used here to count people and are then dropped."""
    total, small, province = Table(float), Table(float), Table(float)
    person = Table(float)
    with zipfile.ZipFile(path) as z, z.open(z.namelist()[0]) as raw:
        rows = csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
        header = next(rows)
        if len(header) != 27 or "Province" not in header[20]:
            raise SystemExit(f"FAIL  unexpected columns in {path.name}: {header}")
        for r in rows:
            kind = kind_of(r[0], r[10], r[12])
            year = r[9][:4]
            if kind is None or not year.isdigit():
                continue
            party = r[2] if kind == "party" else r[6]
            amount = money(r[23]) + money(r[24])
            total[kind, party, int(year)] += amount
            if kind != "party":
                continue
            if SMALL.match(r[15].strip()):
                small[party, int(year)] += amount
            else:
                where = r[20].strip().upper()
                province[party, int(year), where] += amount
                if people:
                    person[party, int(year), where, " ".join(r[15].lower().split()), r[21].replace(" ", "").upper()] += amount
    givers = collections.Counter(key[:3] for key in person)
    return total, small, province, givers


FEDERAL = {   # party name in the source: (code in the app, short name)
    "Conservative Party of Canada": ("CON", "Conservative"), "Liberal Party of Canada": ("LIB", "Liberal"),
    "New Democratic Party": ("NDP", "New Democratic"), "Bloc Québécois": ("BQ", "Bloc Québécois"),
    "Green Party of Canada": ("GRN", "Green"), "People's Party of Canada": ("PPC", "People's Party"),
}
NAMED_FEDERAL = 100_000        # a party is listed by name if it reached this amount in any year
ELECTIONS = {40: "2008-10-14", 41: "2011-05-02", 42: "2015-10-19", 43: "2019-10-21", 44: "2021-09-20", 45: "2025-04-28"}
PROVINCES = ("BC", "AB", "SK", "MB", "ON", "QC", "NB", "NS", "PE", "NL", "YT", "NT", "NU")
FEW = 10                       # a cell built from fewer people than this is not published


def federal():
    path, updated = big_file(EC + "/fin/oda/od_cntrbtn_de_e.zip", "od_cntrbtn_de_e.zip")
    total, small, province, givers = contributions(path)
    print(f"      Elections Canada contributions file dated {updated}")

    published = {}
    for period in PERIODS:
        for r in party_returns("11", period, "1"):
            if str(r["Fiscal_period"]).isdigit():
                published[r["Political_party"], int(r["Fiscal_period"])] = (
                    money(r["Total_amount_of_contributions"]), int(money(r["Total_number_of_contributors"])))
    check(len(published) > 300, f"{len(published)} party annual returns read (over 300 expected)")

    # Check 1: the contributions file adds up to the total each party declared, to the cent.
    matched, unmatched, spread = 0, [], 0.0
    for party in FEDERAL:
        for year in range(FIRST, LAST + 1):
            mine = total.get(("party", party, year))
            theirs = published.get((party, year))
            if mine is None and theirs is None:
                continue
            if mine is None or theirs is None or abs(mine - theirs[0]) > 0.01:
                unmatched.append((party, year, mine, theirs))
            else:
                matched += 1
    check(not unmatched and matched >= 100, f"{matched} party-years add up to the published total to the cent {unmatched or ''}")

    # Check 2: averages for people who gave $200 or less must fall between $20 and $200.
    odd = []
    for party in FEDERAL:
        for year in range(FIRST, LAST + 1):
            if (party, year) in published:
                people = published[party, year][1] - sum(n for (p, y, _), n in givers.items() if (p, y) == (party, year))
                mean = small[party, year] / people if people > 0 else 0
                if small[party, year] and not 20 <= mean <= 200:
                    odd.append((party, year, round(mean, 2)))
    check(not odd, f"average for people giving $200 or less is $20 to $200 in every party-year {odd or ''}")

    # Check 3: associations, candidates and leadership, against the file of returns Elections Canada has reviewed. It has
    # not finished reviewing later returns, so only years that file covers can be compared. In 2009 the two files give very
    # different leadership totals, so leadership starts with the 2012 contest.
    other, _ = big_file(EC + "/fin/oda/od_cntrbtn_audt_e.zip", "od_cntrbtn_audt_e.zip")
    reviewed = contributions(other, people=False)[0]
    either = lambda table, kind, year: sum(v for (k, p, y), v in table.items() if k == kind and y == year and p in FEDERAL)
    for kind, years, margin in (("association", range(2007, 2018), 0.05), ("candidate", (2008, 2011, 2015), 0.05),
                                ("leadership", (2012, 2013, 2017, 2020, 2022, 2025), 0.12)):
        ratios = {y: round(either(reviewed, kind, y) / either(total, kind, y), 3) for y in years}
        check(all(abs(r - 1) < margin for r in ratios.values()), f"{kind}: reviewed / submitted within {margin:.0%} {ratios}")

    named = {p for (p, y), (amount, _) in published.items() if amount >= NAMED_FEDERAL} | set(FEDERAL)
    label = lambda p: p if p in named else "Other parties and independents"
    code = lambda p: FEDERAL[p][0] if p in FEDERAL else "OTH"

    gifts = []
    for kind in KINDS:
        cells, few = Table(float), {}
        for (k, party, year), amount in total.items():
            if k == kind and FIRST <= year <= LAST:
                cells[label(party), year] += amount
        for (party, year), amount in sorted(cells.items(), key=lambda x: (x[0][1], -x[1])):
            if amount < 1 or (kind == "leadership" and year < 2012):
                continue
            row = {"to": kind, "party": code(party), "name": party, "year": year, "amount": round(amount)}
            if kind == "party" and party in FEDERAL and (party, year) in published:
                row["people"] = published[party, year][1]
                row["small"] = round(small[party, year])
            gifts.append(row)

    where, hidden = [], 0
    for party in FEDERAL:
        for year in range(FIRST, LAST + 1):
            for place in PROVINCES:
                amount, people = province.get((party, year, place), 0), givers.get((party, year, place), 0)
                if amount and people >= FEW:
                    where.append({"party": code(party), "year": year, "place": place.lower(), "amount": round(amount)})
                elif amount:
                    hidden += 1
    listed = sum(v for (p, y, w), v in province.items() if p in FEDERAL)
    placed = sum(v for (p, y, w), v in province.items() if p in FEDERAL and w in PROVINCES)
    check(placed / listed > 0.99, f"{placed / listed:.2%} of listed gifts have a province; {hidden} cells with fewer than {FEW} people left out")

    # Quarterly returns for the current year and the one before.
    quarters = []
    months = {"Mar": 1, "Jun": 2, "Sep": 3, "Dec": 4}
    for r in party_returns("3", "PP_C76", "1"):
        month, _, year = str(r["End_period"]).partition(" ")
        if month in months and year.isdigit() and int(year) >= LAST and r["Political_party"] in FEDERAL:
            quarters.append({"party": code(r["Political_party"]), "name": r["Political_party"], "year": int(year), "quarter": months[month],
                             "amount": round(money(r["Total_amount_of_contributions"])), "people": int(money(r["Total_number_of_contributors"]))})
    quarters.sort(key=lambda q: (-q["year"], -q["quarter"], -q["amount"]))
    for party in ("Conservative Party of Canada", "Liberal Party of Canada"):
        q = [x["amount"] for x in quarters if x["name"] == party and x["year"] == LAST]
        full = published[party, LAST][0]
        check(len(q) == 4 and 0.9 < sum(q) / full < 1.05, f"{party}: four {LAST} quarters add to ${sum(q):,} against ${full:,.0f} in the annual return")

    # Election expenses against the limit, with Elections Canada's amendments. 2004 and 2006 are left out: the limits in
    # those returns disagree with each other.
    spending = []
    for period in PERIODS[1:]:
        for r in party_returns("4", period, "2"):
            number = int(re.match(r"\d+", r["General_election"])[0])
            spent, limit = money(r["Total_election_expenses_subject_to_the_limit"]), money(r["Election_expenses_limit"])
            if number in ELECTIONS and r["Political_party"] in FEDERAL and limit:
                spending.append({"election": number, "date": ELECTIONS[number], "party": code(r["Political_party"]),
                                 "name": r["Political_party"], "spent": round(spent), "limit": round(limit)})
    spending.sort(key=lambda s: (-s["election"], -s["spent"]))
    check(len(spending) == 33, f"{len(spending)} party spending returns for {len(ELECTIONS)} elections (33 expected)")
    # Half of a party's election expenses are reimbursed. This page lists what was paid for the 2025 election.
    page = cached("ec/reimbursements_45.html", lambda: request(EC + "/content.aspx?section=fin&dir=oth/pol/reimb/ge45&document=index&lang=e")[0], 24 * 30)
    paid = re.sub(r"[^0-9.]+", " ", page.read_text("utf-8", "replace").replace(",", ""))
    for s in spending:
        if s["election"] == 45 and s["party"] in ("CON", "LIB", "NDP", "BQ"):
            half = [x for x in paid.split() if x.count(".") == 1 and abs(money(x) * 2 - s["spent"]) <= 1.5]
            check(bool(half), f"2025 {s['name']}: ${s['spent']:,} is twice the published reimbursement {half[:1]}")
    return {"updated": updated, "first": FIRST, "last": LAST, "gifts": gifts, "places": where, "quarters": quarters, "spending": spending}


# ---- Provinces -------------------------------------------------------------------------------------------------------

def rollup(cells, floor):
    """cells: {(code, name, year): amount}. Parties that never reached `floor` in a year become one line."""
    big = {name for (_, name, _), amount in cells.items() if amount >= floor}
    out = Table(float)
    for (party, name, year), amount in cells.items():
        out[(party, name, year) if name in big else ("OTH", "Other parties", year)] += amount
    return [{"party": party, "name": name, "year": year, "amount": round(amount)}
            for (party, name, year), amount in sorted(out.items(), key=lambda x: (x[0][2], -x[1])) if amount >= 1]


def ontario():
    base = "https://finances.elections.on.ca/api/"
    head = {"Accept": "application/json", "Accept-Language": "en"}

    def search():
        found, page = [], 0
        while True:
            body = {"entityTypeIds": [4], "fromYear": PROV_FIRST, "toYear": LAST, "pageSize": 100, "pageIndex": page,
                    "sortByPropertyName": "eventName", "sortByAscending": False}
            answer = json.loads(request(base + "statements/search", json.dumps(body).encode(), {**head, "Content-Type": "application/json"})[0])
            found += answer["results"]
            page += 1
            if page >= answer["totalPages"]:
                if len(found) != answer["totalRecords"]:
                    raise SystemExit(f"FAIL  Ontario search returned {len(found)} of {answer['totalRecords']} returns")
                return json.dumps(found).encode()
    returns = json.loads(cached("on/search.json", search).read_text("utf-8"))
    codes = {"PCP": "PC", "NDP": "NDP", "LIB": "LIB", "GPO": "GRN"}
    names = {"PCP": "Progressive Conservative Party", "NDP": "New Democratic Party", "LIB": "Liberal Party", "GPO": "Green Party"}
    cells, skipped, used = Table(float), [], 0
    by_return = {}
    for r in returns:
        if r["entityTypeName"] != "Party" or not PROV_FIRST <= r["eventYear"] <= LAST:
            continue
        if r["filingStatusName"] not in ("Final", "As Submitted", "Filed", "Certification") or not r.get("isStatementDetailAvailable"):
            if r.get("partyAbbreviation") in codes:
                skipped.append((r["partyAbbreviation"], r["eventName"], r["filingStatusName"]))
            continue
        ref = r["referenceNumber"]
        # A final return does not change; the others may.
        hours = 24 * 90 if r["filingStatusName"] == "Final" else 20
        d = json.loads(cached(f"on/{ref}.json", lambda: request(f"{base}statements/{ref}", None, head)[0], hours).read_text("utf-8"))
        amount = sum(f["value"] for group in ("regular", "other") for f in d["income"][group] if f["fieldName"].strip() == "Contributions")
        short = r.get("partyAbbreviation") or ""
        cells[codes.get(short, "OTH"), names.get(short, r["entityName"].strip()), r["eventYear"]] += amount
        by_return[short, r["eventYear"], r["returnTypeCode"], r["eventName"].strip()] = amount
        used += 1
    check(used > 250, f"Ontario: {used} party returns read")
    check(not skipped, f"Ontario: every return of the four largest parties is available {skipped or ''}")

    # Check: Ontario also lists contributions from people who gave more than $200. They cannot exceed the return.
    path = cached("on/contributions.zip", lambda: request(base + "bulk-data/download?downloadToken=CS-en-AllYears")[0], 24 * 30)
    listed = Table(float)
    with zipfile.ZipFile(path) as z:
        for r in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), encoding="utf-8-sig", newline="")):
            if r["Recipient Type"] == "Party" and int(r["Year"]) in range(PROV_FIRST, LAST + 1):
                listed[r["Party Abbreviation"], int(r["Year"]), r["Statement Type"], r["Event"].strip()] += money(r["Amount"])
    worst = [(k, round(v), round(by_return.get(k, 0))) for k, v in listed.items() if k[0] in codes and v > by_return.get(k, 0) * 1.02 + 100]
    return cells, worst, listed, by_return


def british_columbia():
    base = "https://contributions.electionsbc.gov.bc.ca/pcs/"

    def report(year):
        def fetch():
            jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            hidden = lambda page: {html.unescape(m[1]): html.unescape(m[2]) for m in
                                   re.finditer(r'<input type="hidden" name="([^"]+)"[^>]*value="([^"]*)"', page)}
            query = urllib.parse.urlencode({
                "FilerSK": 0, "EDSK": 0, "FilerTypeSK": 1, "Contributor": "", "PartySK": 0, "elctrldstrct_sk": 0, "ED": "(ALL)",
                "FilerType": "Political Party", "Filer": 0, "FilerName": "(ALL)", "Party": "(ALL)",
                "event_name": f"{year} Annual Financial Report", "class_sk": 0, "class_name": "(ALL)", "DateTo": "", "DateFrom": "",
                "Contr_TYpe": 0, "Contr_TYpe_Desc": "(ALL)"})
            url = base + "SA1SearchResults.aspx?" + query
            page = request(url, opener=jar)[0].decode("utf-8", "replace")
            fields = {**hidden(page), "ctl00$ContentPlaceHolder1$cmdDownLoadResults": "Download Search Results"}
            page = request(url, urllib.parse.urlencode(fields).encode(), opener=jar)[0].decode("utf-8", "replace")
            fields = {**hidden(page), "ctl00$ContentPlaceHolder1$cmdFull": "Download"}
            raw = request(base + "SA1BigDownload.aspx?" + query, urllib.parse.urlencode(fields).encode(), opener=jar)[0]
            if b"CONTRIBUTOR_NAME" not in raw[:3000]:
                raise SystemExit(f"FAIL  Elections BC did not return the {year} contributions file")
            return raw
        return cached(f"bc/{year}.csv", fetch, 24 * 30)

    names = {"BC NDP": ("NDP", "BC NDP"), "BC GREEN PARTY": ("GRN", "BC Green Party"), "CONSERVATIVE PARTY": ("CON", "Conservative Party"),
             "BC UNITED (FORMERLY BC LIBERAL PARTY)": ("LIB", "BC United (formerly BC Liberal)"), "ONEBC": ("OTH", "OneBC"),
             "CENTREBC": ("OTH", "CentreBC")}
    cells = Table(float)
    for year in range(PROV_FIRST, LAST + 1):
        rows = list(csv.reader(io.StringIO(report(year).read_bytes().decode("utf-8-sig", "replace"))))
        start = next(i for i, r in enumerate(rows) if r and r[0] == "CONTRIBUTOR_NAME")
        amount, filer = rows[start].index("AMOUNT"), rows[start].index("FILER_NAME")
        for r in rows[start + 1:]:
            if len(r) == len(rows[start]):
                code, name = names.get(r[filer], ("OTH", r[filer].title()))
                cells[code, name, year] += money(r[amount])
    # Check against the totals in Elections BC's news releases (later amendments move them slightly).
    published = {   # year: page, {party: total}
        2020: {"NDP": 6302084.45, "LIB": 3582358.82, "GRN": 1477676.92}, 2021: {"NDP": 3595882.86, "LIB": 1416232.87, "GRN": 1096224.39},
        2022: {"NDP": 4012823.63, "LIB": 2530098.56, "GRN": 1076267.80, "CON": 84960.98},
        2023: {"NDP": 4542419.90, "LIB": 2970874.39, "CON": 443499.04}, 2024: {"NDP": 8183864.06, "CON": 6585313.24},
        2025: {"NDP": 3986941.28, "CON": 2346337.59}}
    for year, parties in published.items():
        page = cached(f"bc/news_{year}.html", lambda: request(f"https://elections.bc.ca/news/{year}-annual-financial-reports-available/")[0], 24 * 90)
        text = page.read_text("utf-8", "replace")
        for code, amount in parties.items():
            mine = sum(v for (c, _, y), v in cells.items() if (c, y) == (code, year))
            check(f"{amount:,.2f}" in text and abs(mine / amount - 1) < 0.02,
                  f"BC {year} {code}: ${mine:,.0f} against ${amount:,.0f} in the Elections BC release (within 2%)")
    return cells


def quebec():
    path = cached("qc_contributions.csv", lambda: request(
        "https://donnees.electionsquebec.qc.ca/production/provincial/financement/contribution/contributions-pro-en.csv", gap=10)[0])
    text = path.read_bytes().decode("cp1252")
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=";") if len(r) == 9]
    if rows[0][2] != "Total amount" or rows[0][8] != "Fiscal year":
        raise SystemExit(f"FAIL  unexpected columns in the Quebec file: {rows[0]}")
    made = re.search(r"\d{4}-\d{2}-\d{2}", text[:200])[0]
    names = {"Parti québécois": ("PQ", "Parti Québécois"), "Coalition avenir Québec": ("CAQ", "Coalition Avenir Québec"),
             "Parti libéral du Québec/Quebec Liberal Party": ("LIB", "Quebec Liberal Party"), "Québec solidaire": ("QS", "Québec solidaire"),
             "Parti conservateur du Québec": ("CON", "Conservative Party of Quebec")}
    cells, count = Table(float), collections.Counter()
    for r in rows[1:]:
        year = int(r[8])
        if r[0] == "Parti" and year <= LAST:       # contributions to parties; leadership campaigns are separate
            name = re.split(r"\s*[-–—]\s+Équipe|\s+–\s+L", r[4])[0].strip()
            cells[(*names.get(r[4], ("OTH", name)), year)] += money(r[2].replace(",", "."))
            count[year] += int(r[5])
    # Élections Québec's review of 2024 gives 27,549 contributions worth $1,714,855 to provincial parties.
    mine = sum(v for (_, _, y), v in cells.items() if y == 2024)
    check(abs(mine / 1714855 - 1) < 0.01 and abs(count[2024] / 27549 - 1) < 0.01,
          f"Quebec 2024: {count[2024]:,} contributions, ${mine:,.0f}, against 27,549 and $1,714,855 published (within 1%)")
    first = min(y for (_, _, y) in cells)
    check(first <= 2020, f"Quebec file covers {first} to {LAST}, produced {made}")
    return cells, first


def alberta():
    base = "https://efpublic.elections.ab.ca/"
    listing = cached("ab/parties.html", lambda: request(base + "efParties.cfm?MID=FP")[0], 24 * 7).read_text("utf-8", "replace")
    parties = {}
    for m in re.finditer(r"efParty\.cfm\?MID=FP_(\d+)&PID=\d+[^>]*>\s*([^<]+)", listing):
        parties[m[1]] = html.unescape(m[2]).strip()
    check(len(parties) >= 15, f"Alberta: {len(parties)} parties listed")
    names = {"United Conservative Party of Alberta": ("UCP", "United Conservative Party"),
             "Alberta New Democratic Party": ("NDP", "Alberta NDP")}
    cells, used, missing = Table(float), 0, []
    for pid, party in parties.items():
        page = cached(f"ab/party_{pid}.html", lambda: request(f"{base}efParty.cfm?MID=FP_{pid}&PID={pid}")[0], 24 * 7).read_text("utf-8", "replace")
        page = page[page.find("Registration Information"):]
        label, best = "", {}
        for m in re.finditer(r"\b(\d{4} (?:Annual|PGE Campaign|Campaign|By-Election)\b[^<\n]*)|fnShowOFSParty(Annual|Campaign)XLS\((\d+),\s*(\d+),\s*(\d)\)", page):
            if m[1]:
                label = m[1].strip()
            elif label and PROV_FIRST <= int(label[:4]) <= LAST:
                key = (label, m[2], m[3], m[4])
                best[key] = max(best.get(key, 0), int(m[5]))      # 2 is the final version, 0 is as submitted
        for (label, kind, event, account), state in best.items():
            name = f"ab/{pid}_{kind}_{event}_{account}_{state}.xlsx"
            url = f"{base}efOFSParty{kind}XLS.cfm?DOCSTATE={state}&EVENTID={event}&PARTYID={pid}&ACCOUNTID={account}"
            path = cached(name, lambda: request(url)[0], 24 * 90 if state == 2 else 20)
            amount = grand_total(path)
            if amount is None:
                missing.append((party, label))
                continue
            cells[(*names.get(party, ("OTH", party)), int(label[:4]))] += amount
            used += 1
    check(used >= 60, f"Alberta: {used} contribution reports read; no total in {missing}")
    check(not [m for m in missing if m[0] in names], "Alberta: every report of the two largest parties has a total")
    # The party's approved 2024 financial statement gives $5,180,285.48 in receipted contributions.
    statement = 5180285.48
    path = next((RAW / "ab").glob("7_Annual_106_7104_2.xlsx"), None)
    check(path is not None and abs(grand_total(path) - statement) < 0.01, "Alberta NDP 2024 annual report matches its approved financial statement to the cent")
    return cells


def grand_total(path):
    """The figure on the "Grand Total" row of an Elections Alberta contribution report (an .xlsx file)."""
    if path.read_bytes()[:2] != b"PK":
        return None
    with zipfile.ZipFile(path) as z:
        shared = re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S) if "xl/sharedStrings.xml" in z.namelist() else []
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    index = [i for i, s in enumerate(shared) if re.sub(r"<[^>]+>", "", s).strip().startswith("Grand Total")]
    for row in reversed(re.findall(r"<row [^>]*>(.*?)</row>", sheet, re.S)[-40:]):
        if any(re.search(r't="s"[^>]*>\s*<v>%d</v>' % i, row) for i in index):
            numbers = re.findall(r'<c r="E\d+"(?![^>]*t="s")[^>]*>\s*(?:<f>.*?</f>)?\s*<v>([^<]+)</v>', row, re.S)
            return float(numbers[-1]) if numbers else None
    return None


# ---- Limits ----------------------------------------------------------------------------------------------------------

def limits():
    """The yearly limit for one person's gifts to a registered party, read from Elections Canada's page for each year."""
    found = []
    for year in range(TODAY.year - 3, TODAY.year + 1):
        url = f"{EC}/content.aspx?section=pol&dir=lim&document=lim{year}&lang=e"
        page = cached(f"ec/limits_{year}.html", lambda: request(url)[0], 24 * 30).read_text("utf-8", "replace")
        expected = 1700 + 25 * (year - 2023)              # rises by $25 each 1 January
        check(f"${expected:,}" in html.unescape(re.sub(r"<[^>]+>", " ", page)), f"{year} limit of ${expected:,} is on Elections Canada's page")
        found.append({"year": year, "amount": expected, "url": url})
    return found


# ---- Output ----------------------------------------------------------------------------------------------------------

FIELDS = {"to", "party", "name", "year", "amount", "people", "small", "place", "quarter", "election", "date", "spent", "limit", "url",
          "id", "agency", "covers", "note", "rows", "updated", "checked", "first", "last", "gifts", "places", "quarters", "spending",
          "federal", "provinces", "limits"}


def check_shape(node, names):
    """No field outside FIELDS, and no name that is not a party's."""
    if isinstance(node, dict):
        extra = set(node) - FIELDS
        check(not extra, f"unexpected fields {extra}") if extra else None
        if "name" in node:
            names.add(node["name"])
        for value in node.values():
            check_shape(value, names)
    elif isinstance(node, list):
        for value in node:
            check_shape(value, names)


def main():
    fed = federal()
    on, over, listed, by_return = ontario()
    check(not over, f"Ontario: listed gifts never exceed the return for the four largest parties {over[:6] or ''}")
    bc = british_columbia()
    qc, qc_first = quebec()
    ab = alberta()
    pack = lambda key, name, agency, url, covers, cells, floor: {
        "id": key, "name": name, "agency": agency, "url": url, "covers": covers, "rows": rollup(cells, floor)}
    provinces = [
        pack("on", "Ontario", "Elections Ontario", "https://finances.elections.on.ca/en/statements",
             "The “Contributions” line of each party’s annual, general election and by-election returns, added up by year. "
             "Fund-raising event income and public subsidies are separate lines and are not included.", on, 100_000),
        pack("qc", "Quebec", "Élections Québec",
             "https://www.electionsquebec.qc.ca/en/financing-expenses-and-contributions/research-on-contributors/",
             "Contributions to provincial parties. Gifts to leadership campaigns and independent candidates are not included.", qc, 50_000),
        pack("bc", "British Columbia", "Elections BC", "https://contributions.electionsbc.gov.bc.ca/pcs/",
             "Political contributions in each party’s annual financial report, with later amendments.", bc, 100_000),
        pack("ab", "Alberta", "Elections Alberta", "https://efpublic.elections.ab.ca/efParties.cfm?MID=FP",
             "Contributions in each party’s annual, general election and by-election reports, added up by year. "
             "Reports not yet approved are counted as submitted.", ab, 100_000),
    ]
    for p in provinces:
        years = sorted({r["year"] for r in p["rows"]})
        gaps = [y for y in range(years[0], LAST + 1) if y not in years]
        check(not gaps, f"{p['name']}: {years[0]} to {years[-1]}, {len(p['rows'])} rows, {LAST} total ${sum(r['amount'] for r in p['rows'] if r['year'] == LAST):,}")

    out = {"updated": fed.pop("updated"), "checked": TODAY.isoformat(), "limits": limits(), "federal": fed, "provinces": provinces}
    names = set()
    check_shape(out, names)
    print("      names in the output:", ", ".join(sorted(names)))
    check(len(names) < 70, f"{len(names)} party and province names, and no other names")
    if OUT.exists():
        old = json.loads(OUT.read_text("utf-8"))
        same = lambda d: json.dumps({k: v for k, v in d.items() if k != "checked"}, sort_keys=True)
        if same(old) == same(out):
            print("      no change since the last build")
            out["checked"] = old["checked"] if old["checked"] == out["checked"] else out["checked"]
    if problems:
        print(f"\n{len(problems)} checks failed; {OUT.name} was not written")
        return 1
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"\nWrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (urllib.error.URLError, TimeoutError, KeyError, TypeError, StopIteration, zipfile.BadZipFile, ValueError) as error:
        print(f"FAIL  {type(error).__name__}: {error}\n{OUT.name} was not written")
        sys.exit(1)
