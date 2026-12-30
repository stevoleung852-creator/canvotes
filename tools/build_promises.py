#!/usr/bin/env python3
"""Promise tracker: tools/data/promises/*.json + official figures -> CanVotes/Resources/Data/promises.json

    python3 -I tools/build_promises.py            # use downloads already in data-raw/ (fetches what's missing)
    python3 -I tools/build_promises.py --fresh    # download every figure and source page again first

The promises are written by hand, one file per government, each from a page we opened. This script opens those pages
again and looks for the promise's words, fetches the official figure each promise is checked against, and puts both in
one file, so the Promise tracker needs nothing from the rest of the app. The app works out the verdicts.

A government file (tools/data/promises/<place>-<name>.json) holds, for each promise:
  wording, how   the words of the promise; how is "quote", "translation" (ours, from French) or "summary" (a news report's account)
  made, deadline, election   deadline only when the promise gave one (or the note says how it was read)
  measure        series + kind: "level" (latest value), "change" / "changePct" (since start), "cumulative" (adds up since
                 start), "every" (each period since start); target, unit, direction (atLeast / atMost), base (a fixed zero);
                 targetOf / baseOf take a figure from a series ({series, date, times}) so it is never typed by hand
  proof, also    text that must be on sourceUrl, and on any other page [[url, [text]]]
series.json holds rates and limits that no data table gives, each point with its page; tables.json says which official
table each other figure comes from and how it is worked out (table_series below); requests.json the Access to
Information requests. Selection rule: RULE below, the same for every party.

Any failed check stops it with a non-zero exit and leaves the old file alone.
"""
import calendar
import csv
import datetime
import io
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools" / "taxes"), str(ROOT / "tools" / "promises")]
import htmltables  # noqa: E402
import pages  # noqa: E402
import statcan  # noqa: E402

DATA = ROOT / "CanVotes" / "Resources" / "Data"
SRC = ROOT / "tools" / "data" / "promises"
TODAY = datetime.date.today()
PLACES = ["federal", "bc", "ab", "sk", "mb", "on", "qc", "nb", "ns", "pe", "nl", "yt", "nt", "nu"]
KINDS = {"cumulative", "level", "change", "changePct", "every"}
HOW = {"quote", "summary", "translation"}
PROVINCE = {"sk": "Saskatchewan", "mb": "Manitoba", "on": "Ontario", "qc": "Quebec", "nb": "New Brunswick", "ns": "Nova Scotia", "pe": "Prince Edward Island"}
LOADED = re.compile(r"\b(broken|failed|lied|flip-?flop|slashed|massive|finally|disappoint\w*)\b", re.I)
RULE = ("A promise is listed when it has a number in it, the party or government made it in an election campaign, a throne "
        "speech, a budget or an official announcement, and an official figure measures the same thing. The same test is used "
        "for every party. It covers federal, province and territory governments since about 2006; a place or government isn’t "
        "shown where no promise that fits was found. This isn’t everything a government promised: promises "
        "without a number are left out, and there may be others that fit.")
CHECKS = []


def fail(m):
    print("STOPPED:", m)
    sys.exit(1)


def expect(ok, m):
    CHECKS.append(m)
    if not ok:
        fail(m)


# ---- dates: every point carries the last day of the period it covers ----
def month_end(y, m):
    return f"{y}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"


def quarter_end(ref):
    y, m = int(ref[:4]), int(ref[5:7])
    return month_end(y, m + 2)


def fiscal(y):  # "2025-26" -> 2026-03-31
    return f"{int(y[:4]) + 1}-03-31"


# ---- Statistics Canada ----
def sc(pid, members, latest=600):
    s = [(d, v) for d, v, _ in statcan.series(pid, members, latest)]
    expect(len(s) > 3, f"StatCan {pid} {members[0]}: {len(s)} points")
    return s


def by_year(s, n):
    """Calendar-year totals, only for years with all n periods."""
    y = {}
    for d, v in s:
        y.setdefault(d[:4], []).append(v)
    return [[f"{k}-12-31", sum(v)] for k, v in sorted(y.items()) if len(v) == n]


def table_url(pid):
    p = str(pid)
    return f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={p}01"


def series_def(title, unit, freq, source, url, notes, points, since="2005-01-01"):
    return {"title": title, "unit": unit, "freq": freq, "source": source, "url": url, "notes": notes,
            "points": [[d, round(v, 3) if abs(v) < 1000 else round(v)] for d, v in points if d >= since]}


SC = "Statistics Canada, table "


def statcan_series():
    out = {}
    pop = dict(sc(17100009, ["Canada"]))
    expect(40e6 < pop[max(pop)] < 44e6, f"Canada's population {pop[max(pop)]:,.0f} on {max(pop)}")

    npr = sc(17100121, ["Canada", "Total, non-permanent residents"])
    share = [[d, v / pop[d] * 100] for d, v in npr if d in pop]
    expect(len(share) == len(npr) and all(3 < v < 9 for _, v in share), f"temporary residents {share[-1][1]:.2f}% of the population on {share[-1][0]}")
    out["tempResidentShare"] = series_def("Temporary residents as a share of the population", "%", "Q", SC + "17-10-0121 and 17-10-0009", table_url(17100121),
        "All non-permanent residents (workers, students, asylum claimants and their families) divided by the population on the same day. Worked out from the two tables; recent quarters get revised.", share)
    q = sc(17100121, ["Quebec", "Total, non-permanent residents"])
    expect(3e5 < q[-1][1] < 8e5, f"Quebec's temporary residents {q[-1][1]:,.0f} on {q[-1][0]}")
    out["tempResidentsQC"] = series_def("Temporary residents in Quebec", "people", "Q", SC + "17-10-0121", table_url(17100121),
        "All non-permanent residents: workers, students, asylum claimants and their families.", q)

    for key, geo, place in [("immigrantsCA", "Canada", "in Canada"), ("immigrantsQC", "Quebec", "in Quebec")]:
        s = sc(17100040, [geo, "Immigrants"])
        years = by_year(s, 4)
        if key == "immigrantsCA":
            y = dict((d[:4], v) for d, v in years)
            expect(400e3 < y["2021"] < 412e3 and 460e3 < y["2023"] < 480e3, f"immigrants to Canada: {y['2021']:,.0f} in 2021, {y['2023']:,.0f} in 2023")
            out[key] = series_def("New permanent residents", "people", "Q", SC + "17-10-0040", table_url(17100040), "People admitted as permanent residents each quarter.", [[quarter_end(d), v] for d, v in s])
            roll = [[quarter_end(s[i][0]), sum(v for _, v in s[i - 3:i + 1]) / pop[s[i][0]] * 100] for i in range(3, len(s)) if s[i][0] in pop and s[i][0] >= "2005"]
            expect(all(0.4 < v < 1.4 for _, v in roll), f"new permanent residents {roll[-1][1]:.2f}% of the population over the year to {roll[-1][0]}")
            out["permanentShare"] = series_def("New permanent residents over a year, as a share of the population", "%", "Q", SC + "17-10-0040 and 17-10-0009", table_url(17100040),
                "The last four quarters added up, divided by the population. Worked out from the two tables.", roll)
        else:
            expect(20e3 < years[-1][1] < 80e3, f"immigrants to Quebec {years[-1][1]:,.0f} in {years[-1][0][:4]}")
            out["immigrantsYearQC"] = series_def("New permanent residents in Quebec", "people", "Y", SC + "17-10-0040", table_url(17100040), "People admitted as permanent residents in each calendar year.", years)

    for code, geo in [("sk", "Saskatchewan"), ("ns", "Nova Scotia")]:
        s = sc(17100009, [geo])
        expect(0.9e6 < s[-1][1] < 1.4e6, f"{geo}'s population {s[-1][1]:,.0f} on {s[-1][0]}")
        out["population" + code.upper()] = series_def(f"Population of {geo}", "people", "Q", SC + "17-10-0009", table_url(17100009), "Estimate for the first day of each quarter; recent quarters get revised.", s)

    for code, geo, lo, hi in [("CA", "Canada", 20e6, 22.5e6), ("SK", "Saskatchewan", 550e3, 700e3)]:
        s = sc(14100287, [geo, "Employment", "Total - Gender", "15 years and over", "Estimate", "Seasonally adjusted"])
        expect(lo < s[-1][1] < hi, f"employment, {geo}: {s[-1][1]:,.0f} in {s[-1][0][:7]}")
        out["employment" + code] = series_def("People with a job" + ("" if code == "CA" else f" in {geo}"), "jobs", "M", SC + "14-10-0287 (Labour Force Survey)", table_url(14100287),
            "Everyone 15 and over with a job, full time or part time, seasonally adjusted. A survey estimate.", [[month_end(int(d[:4]), int(d[5:7])), v] for d, v in s])

    total = sc(36100014, ["Canada", "Receipts", "Goods and services", "All countries"])
    us = dict(sc(36100014, ["Canada", "Receipts", "Goods and services", "United States"]))
    non = [[f"{d[:4]}-12-31", (v - us[d]) / 1e9] for d, v in total if d in us]
    n24 = dict(non)["2024-12-31"]
    expect(290 < n24 < 303, f"exports to countries other than the U.S. ${n24:.1f}B in 2024 (Budget 2025's chart says $296.0B)")
    out["nonUSExports"] = series_def("Exports to countries other than the U.S.", "$B", "Y", SC + "36-10-0014", table_url(36100014), "Goods and services, in dollars of the day: exports to all countries less exports to the United States.", non)

    s = sc(12100175, ["Saskatchewan", "Domestic export", "Total of all merchandise", "All countries"])
    y = [[d, v / 1e9] for d, v in by_year(s, 12)]
    expect(20 < y[-1][1] < 80, f"Saskatchewan's exports ${y[-1][1]:.1f}B in {y[-1][0][:4]}")
    out["exportsSK"] = series_def("Goods exports from Saskatchewan", "$B", "Y", SC + "12-10-0175", table_url(12100175), "Goods produced in the province and sold to other countries, in dollars of the day.", y)

    cmhc = "Canada Mortgage and Housing Corporation, through Statistics Canada table 34-10-0135"
    for code, geo in [("CA", "Canada"), ("ON", "Ontario"), ("NB", "New Brunswick"), ("NS", "Nova Scotia"), ("PE", "Prince Edward Island")]:
        s = sc(34100135, [geo, "Housing starts", "Total units", "Unadjusted"])
        expect(TODAY - datetime.date.fromisoformat(quarter_end(s[-1][0])) < datetime.timedelta(days=200) and s[-1][1] > 50, f"homes started, {geo}: {s[-1][1]:,.0f} in the quarter to {quarter_end(s[-1][0])}")
        where = "" if code == "CA" else f" in {geo}"
        if code != "PE":
            out["homesStarted" + code] = series_def("Homes started" + where, "homes", "Q", cmhc, table_url(34100135), "New homes on which building began in each quarter, all types. The quarter a promise was made in counts in full.", [[quarter_end(d), v] for d, v in s])
        if code in ("CA", "PE"):
            y = by_year(s, 4)
            if code == "CA":
                expect(dict(y)["2024-12-31"] == 245367, "homes started in Canada in 2024 match the yearly table (245,367)")
            out["homesStartedYear" + code] = series_def("Homes started in a year" + where, "homes", "Y", cmhc, table_url(34100135), "New homes on which building began in each calendar year, all types.", y)

    s = sc(11100135, ["Canada", "All persons", "Market basket measure, 2018 base", "Percentage of persons in low income"])
    rate = dict(s)
    expect(13 < rate["2015-01-01"] < 16 and 6 < rate["2020-01-01"] < 7, f"poverty rate {rate['2015-01-01']}% in 2015, {rate['2020-01-01']}% in 2020, {s[-1][1]}% in {s[-1][0][:4]}")
    note = "Canada’s official poverty line, the Market Basket Measure (2018 base). From the Canadian Income Survey. Figures before 2018 leave out the territories."
    out["povertyRate"] = series_def("People below the poverty line", "%", "Y", SC + "11-10-0135", table_url(11100135), note, [[f"{d[:4]}-12-31", v] for d, v in s])
    s = sc(11100135, ["Canada", "Persons under 18 years", "Market basket measure, 2018 base", "Number of persons in low income"])
    expect(3e5 < s[-1][1] < 1.4e6, f"children below the poverty line: {s[-1][1]:,.0f} in {s[-1][0][:4]}")
    out["childrenPoverty"] = series_def("Children below the poverty line", "children", "Y", SC + "11-10-0135", table_url(11100135), note, [[f"{d[:4]}-12-31", v] for d, v in s])

    car = lambda f: by_year(sc(20100025, ["Canada", f, "Total, vehicle type", "Number of vehicles"]), 4)
    allv, zev = car("All fuel types"), dict(car("All zero-emission vehicles"))
    z = [[d, zev[d] / v * 100] for d, v in allv if d in zev]
    expect(5 < z[-1][1] < 40 and all(0.3 < v < 40 for _, v in z), f"zero-emission share of new vehicles {z[-1][1]:.1f}% in {z[-1][0][:4]}")
    parts = [dict(car(f)) for f in ("Battery electric", "Plug-in hybrid electric")]
    expect(all(abs(sum(p[d] for p in parts) - zev[d]) < 50 for d in zev), "zero-emission vehicles are battery electric plus plug-in hybrid")
    out["zevShare"] = series_def("Zero-emission share of new vehicles", "%", "Y", SC + "20-10-0025", table_url(20100025),
        "Battery electric and plug-in hybrid vehicles as a share of all new vehicles registered in a calendar year. Statistics Canada says figures for Alberta and for Newfoundland and Labrador aren’t currently available.", z)
    return out


# ---- Department of Finance: Fiscal Reference Tables ----
FRT = "https://www.canada.ca/en/department-finance/services/publications/fiscal-reference-tables/"


def frt(year, part, table):
    """{first cell: row} plus the header, for one numbered table of one year's edition."""
    for t in htmltables.tables(pages.download(f"{FRT}{year}/part-{part}.html").decode("utf-8", "replace")):
        if re.match(rf"Table {table}(?!\d)", t["caption"] or t["heading"]):
            rows = {r[0][:7]: r for r in t["rows"] if r and re.match(r"\d{4}-\d{2}", r[0])}
            return t["rows"][0], rows
    fail(f"Fiscal Reference Tables {year}: no table {table}")


def column(head, name):
    hit = [i for i, h in enumerate(head) if re.sub(r"\(\d+\)|\s+", " ", h).strip().lower() == name]
    expect(len(hit) == 1, f"one column called {name!r}")
    return hit[0]


def finance_series():
    out = {}
    # The federal balance as first published: the 2015 edition up to 2014-15, then each edition's newest year.
    head, rows = frt(2015, 1, 1)
    c = column(head, "budgetary surplus or deficit (-)")
    bal = {y: htmltables.number(r[c]) for y, r in rows.items() if y >= "2005-06"}
    for ed in range(2016, TODAY.year + 1):
        try:
            head, rows = frt(ed, 1, 1)
        except Exception as x:
            expect(ed == TODAY.year, f"Fiscal Reference Tables {ed} opened ({x})")
            continue
        y = max(rows)
        expect(y == f"{ed - 1}-{ed % 100:02d}", f"the {ed} edition's newest year is {y}")
        bal[y] = htmltables.number(rows[y][column(head, "budgetary surplus or deficit (-)")])
    expect(bal["2014-15"] == 1911 and bal["2020-21"] == -327729 and len(bal) == int(max(bal)[:4]) - 2004, f"federal balance, {len(bal)} years to {max(bal)}: {bal[max(bal)]:,.0f} million")
    out["federalBalance"] = series_def("Federal budget balance", "$B", "FY", "Department of Finance Canada, Fiscal Reference Tables", FRT.rstrip("/") + ".html",
        "Surplus or deficit (−) for each budget year ending 31 March, as first published: later accounting changes restated some years. Years up to 2014–15 are from the 2015 edition.", [[fiscal(y), v / 1000] for y, v in sorted(bal.items())])
    for key, ed, last in [("debtRatio2015", 2015, "2014-15"), ("debtRatio2020", 2020, "2019-20")]:
        head, rows = frt(ed, 1, 2)
        c = column(head, "accumulated deficit")
        vals = {y: htmltables.number(r[c]) for y, r in rows.items() if y >= "2005-06"}
        expect(max(vals) == last and all(v and 25 < v < 40 for v in vals.values()), f"debt ratio, {ed} edition: {vals[max(vals)]}% in {max(vals)}")
        out[key] = series_def("Federal debt as a share of the economy", "%", "FY", f"Department of Finance Canada, Fiscal Reference Tables {ed}", f"{FRT}{ed}/part-1.html",
            f"The accumulated deficit as a share of GDP at 31 March, as published in {ed}. Later editions restated some years.", [[fiscal(y), v] for y, v in sorted(vals.items())])
    for code, part, table in [("NB", 4, 21), ("ON", 4, 23), ("MB", 4, 24), ("SK", 4, 25)]:
        geo = {"NB": "New Brunswick", "ON": "Ontario", "MB": "Manitoba", "SK": "Saskatchewan"}[code]
        ed = TODAY.year
        head, rows = frt(ed, part, table)
        names = [re.sub(r"\(\d+\)|\s+", " ", h).strip().lower() for h in head]
        c = names.index("reported balance") if "reported balance" in names else column(head, "deficit (-) or surplus")
        vals = {y: htmltables.number(r[c]) for y, r in rows.items() if y >= "2005-06"}
        expect(max(vals) == f"{ed - 1}-{ed % 100:02d}" and None not in vals.values(), f"{geo}'s balance {vals[max(vals)]:,.0f} million in {max(vals)}")
        out["balance" + code] = series_def(f"{geo} budget balance", "$B", "FY", f"Department of Finance Canada, Fiscal Reference Tables {ed}", f"{FRT}{ed}/part-{part}.html",
            "Surplus or deficit (−) for each budget year ending 31 March, from the province’s public accounts.", [[fiscal(y), v / 1000] for y, v in sorted(vals.items())])
    return out


# ---- Other official pages ----
GHG = "https://www.canada.ca/en/environment-climate-change/services/environmental-indicators/greenhouse-gas-emissions.html"
GHG_CSV = "https://data-donnees.az.ec.gc.ca/api/file?path=%2Fsubstances%2Fmonitor%2Fcanada-s-official-greenhouse-gas-inventory%2FB-Economic-Sector%2FGHG_Econ_Can_Prov_Terr.csv"
WATER = "https://www.statcan.gc.ca/hub-carrefour/quality-life-qualite-vie/environment-environnement/drinking-water-eau-potable-eng.htm"
STAFF = "https://www.canada.ca/en/treasury-board-secretariat/services/innovation/human-resources-statistics/population-federal-public-service.html"
NATO = "https://nato.int/content/dam/nato/webready/documents/finance/def-exp-2025-en.pdf"


def page_series():
    out = {}
    rows = csv.DictReader(io.StringIO(pages.download(GHG_CSV).decode("utf-8-sig", "replace")))
    tot = {}
    for r in rows:
        if r["Index"] == "0":
            tot.setdefault(r["Region"], {})[r["Year"]] = float(r["Total (kt CO2e)"]) / 1000
    main = next(t for t in htmltables.tables(pages.download(GHG).decode("utf-8", "replace")) if t["caption"].startswith("Greenhouse gas emissions, Canada, 1990"))
    page = {r[0]: htmltables.number(r[1]) for r in main["rows"] if re.fullmatch(r"\d{4}", r[0])}
    ca, ns = tot["Canada"], tot["Nova Scotia"]
    expect(set(page) == set(ca) and all(abs(page[y] - ca[y]) < 1 for y in page), f"Canada's emissions, {len(ca)} years to {max(ca)}, match the indicator page ({ca[max(ca)]:.0f} Mt)")
    expect(abs(ns["2005"] - 22.0) < 0.1 and max(ns) == max(ca), f"Nova Scotia's emissions {ns['2005']:.1f} Mt in 2005, {ns[max(ns)]:.1f} Mt in {max(ns)}")
    for key, name, d in [("emissionsCA", "Greenhouse gas emissions, Canada", ca)]:
        out[key] = series_def(name, "Mt", "Y", "Environment and Climate Change Canada, National Inventory", GHG,
            "Million tonnes of carbon dioxide equivalent in a year, without land use and forestry. Past years get revised with each release.", [[f"{y}-12-31", v] for y, v in sorted(d.items())])

    t = pages.squash(pages.text(WATER))
    pts = re.findall(r"may (20\d\d) \| (\d{1,3}) \|", t)
    expect(len(pts) >= 11 and dict(pts)["2016"] == "103" and all(int(b[0]) - int(a[0]) == 1 for a, b in zip(pts, pts[1:])), f"water advisories, {len(pts)} years: {pts[-1][1]} in May {pts[-1][0]}")
    out["waterAdvisories"] = series_def("Long-term drinking water advisories on reserves", "advisories", "Y", "Statistics Canada, Quality of Life hub, from Indigenous Services Canada", WATER,
        "Long-term drinking water advisories on public water systems on reserves, counted each May.", [[f"{y}-05-31", float(v)] for y, v in pts])

    t = next(t for t in htmltables.tables(pages.download(STAFF).decode("utf-8", "replace")) if t["rows"] and "Year" in t["rows"][0][0])
    staff = {r[0]: htmltables.number(r[1]) for r in t["rows"][1:] if re.fullmatch(r"\d{4}", r[0])}
    expect(len(staff) >= 10 and staff["2024"] == 367772 and 280e3 < staff[max(staff)] < 380e3, f"public service {staff[max(staff)]:,.0f} people in {max(staff)}")
    out["publicService"] = series_def("People in the federal public service", "people", "FY", "Treasury Board of Canada Secretariat", STAFF, "Everyone in the core public administration and separate agencies each 31 March, including term, casual and student staff. People on unpaid leave aren’t counted.", [[f"{y}-03-31", v] for y, v in sorted(staff.items())])

    t = re.sub(r"\s+", " ", pages.text(NATO))
    m = re.findall(r"Share of real GDP \(%\).{0,900}?Canada((?: \d\.\d\d){12})", t)
    expect(len(m) >= 1, "NATO's table of defence spending as a share of GDP has a row for Canada")
    v = [float(x) for x in m[0].split()]
    expect(v[10] == 1.47 and v[11] == 2.01, f"NATO: Canada {v[0]}% in 2014, {v[10]}% in 2024, {v[11]}% in 2025 (estimate)")
    out["natoShare"] = series_def("Defence spending as a share of the economy", "%", "FY", "NATO, Defence Expenditure of NATO Countries (2014–2025)", NATO,
        "NATO’s own definition of defence spending. For Canada each figure covers the budget year from 1 April to 31 March. 2024–25 and 2025–26 are NATO estimates.", [[f"{2015 + i}-03-31", x] for i, x in enumerate(v)])
    return out


# ---- Provinces and territories: figures described in tables.json ----
def period_points(s, period):
    """A table's readings, dated the last day of the period each covers. A year that isn't over yet is left out."""
    if period in ("sum4", "sum12"):
        s = by_year(s, int(period[3:]))
    else:
        end = {"day": lambda d: d, "month": lambda d: month_end(int(d[:4]), int(d[5:7])), "quarter": quarter_end,
               "year": lambda d: d[:4] + "-12-31", "may15": lambda d: d[:4] + "-05-15"}[period]
        s = [[end(d), v] for d, v in s]
    return {d: v for d, v in s if d <= TODAY.isoformat()}


def table_series():
    """tables.json: {key: {title, unit, freq, notes, since, scale, known, and one of statcan / ghg / finance}}.

    statcan   add up the "add" rows, take off "less", divide by "over" ([table, row]) or by the days in the period
    ghg       one region of the national emissions inventory (index 0 is the total, 8 the oil sands)
    finance   one province's column in the Fiscal Reference Tables (the newest edition unless "edition" is given)
    known     a reading seen when the entry was written: a big difference later means the wrong row
    """
    out, ghg = {}, {}
    for r in csv.DictReader(io.StringIO(pages.download(GHG_CSV).decode("utf-8-sig", "replace"))):
        if re.fullmatch(r"[\d.]+", r["Total (kt CO2e)"]):  # some small regions' rows are held back ("x")
            ghg.setdefault((r["Region"], r["Index"]), []).append([r["Year"] + "-12-31", float(r["Total (kt CO2e)"]) / 1000])
    for k, s in json.loads((SRC / "tables.json").read_text())["series"].items():
        scale = s.get("scale", 1)
        if g := s.get("ghg"):
            pts, source, url = sorted(ghg.get((g["region"], g["index"]), [])), "Environment and Climate Change Canada, National Inventory", GHG
        elif g := s.get("finance"):
            ed = g.get("edition", TODAY.year)
            head, rows = frt(ed, g["part"], g["table"])
            c = column(head, g["column"])
            pts = [[fiscal(y), htmltables.number(r[c])] for y, r in sorted(rows.items()) if htmltables.number(r[c]) is not None]
            source, url = f"Department of Finance Canada, Fiscal Reference Tables {ed}", f"{FRT}{ed}/part-{g['part']}.html"
        else:
            c = s["statcan"]
            read = lambda pid, members: period_points([(d, v) for d, v, _ in statcan.series(pid, members)], c["period"])
            add = [read(c["pid"], m) for m in c["add"]]
            v = {d: sum(a.get(d, 0) for a in add) for d in sorted(set().union(*add))}
            used = [c["pid"]]
            if "less" in c:
                x = read(c["pid"], c["less"])
                v = {d: v[d] - x[d] for d in v if d in x}
            if "over" in c:
                x = read(*c["over"])
                v = {d: v[d] / x[d] for d in v if x.get(d)}
                used += [p for p in [c["over"][0]] if p not in used]
            if c.get("perDay"):
                days = lambda d: calendar.monthrange(int(d[:4]), int(d[5:7]))[1] if c["period"] == "month" else 365 + calendar.isleap(int(d[:4]))
                v = {d: x / days(d) for d, x in v.items()}
            pts = [[d, x] for d, x in v.items()]
            name = lambda p: f"{str(p)[:2]}-{str(p)[2:4]}-{str(p)[4:]}"
            source, url = ("Canada Mortgage and Housing Corporation, through Statistics Canada table " if c["pid"] == 34100135 else SC) + " and ".join(map(name, used)), table_url(c["pid"])
        pts = [[d, v * scale] for d, v in pts]
        if len(pts) < 4:
            fail(f"{k}: {len(pts)} points")
        if kn := s.get("known"):
            now = dict(map(tuple, pts)).get(kn[0])
            if now is None or abs(now - kn[1]) > max(0.1 * abs(kn[1]), 0.15):
                fail(f"{k}: {now} for {kn[0]}, was {kn[1]}")
        out[k] = series_def(s["title"], s["unit"], s["freq"], source, url, s["notes"], pts, s.get("since", "2005-01-01"))
        CHECKS.append(f"{s['title']}: {pts[-1][1]:,.1f} {s['unit']} at {pts[-1][0]}")
    return out


# ---- Access to Information: the government's own list of completed requests ----
ATI_FILE = ROOT / "data-raw" / "promises" / "ati" / "ati-all.csv"
ATI_URL = ("https://open.canada.ca/data/dataset/0797e893-751e-4695-8229-a5066e4fe43c/resource/"
           "19383ca2-b01a-487d-88f7-e1ffbc7d39c2/download/ati-all.csv")
ATI_OUTCOME = {"DA": "all", "DP": "part", "NE": "none", "EX": "withheld", "EC": "withheld"}


def requests(ids, bad):
    picked = json.loads((SRC / "requests.json").read_text())["requests"]
    if not ATI_FILE.exists():
        ATI_FILE.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(ATI_URL, headers={"User-Agent": "CanVotes-data/1.0"}), timeout=600) as r:
            ATI_FILE.write_bytes(r.read())
    want = {(r["org"], r["number"]) for rs in picked.values() for r in rs}
    found, n = {}, 0
    csv.field_size_limit(10**9)
    with ATI_FILE.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            n += 1
            if (r["owner_org"], r["request_number"]) in want:
                found.setdefault((r["owner_org"], r["request_number"]), []).append(r)
    expect(n > 200_000, f"{n:,} completed Access to Information requests in the official file")
    one = lambda s: re.sub(r"\s+", " ", s).strip()
    out = {}
    for pid, rs in picked.items():
        if pid not in ids:
            bad.append(f"requests for an unknown promise {pid}")
        for r in rs:
            who, hit = f"request {r['org']} {r['number']}", found.get((r["org"], r["number"]), [])
            if len(hit) != 1:
                bad.append(f"{who}: {len(hit)} matches in the official file")
                continue
            h = hit[0]
            if one(r["asked"]) not in one(h["summary_en"]):
                bad.append(f"{who}: 'asked' isn't in the official summary")
            if h["disposition"] not in ATI_OUTCOME:
                bad.append(f"{who}: outcome {h['disposition']!r}")
                continue
            if LOADED.search(r["why"]):
                bad.append(f"{who}: loaded word")
            out.setdefault(pid, []).append({"number": r["number"], "body": h["owner_org_title"].split(" | ")[0], "asked": one(r["asked"]).strip("'\" "),
                                            "done": month_end(int(h["year"]), int(h["month"])), "outcome": ATI_OUTCOME[h["disposition"]],
                                            "pages": int(h["pages"] or 0), "why": r["why"]})
    CHECKS.append(f"{sum(map(len, out.values()))} Access to Information requests found in it, word for word")
    return out


def main():
    if "--fresh" in sys.argv:
        statcan.FRESH = True
        ATI_FILE.unlink(missing_ok=True)
        for u in [GHG, GHG_CSV, WATER, STAFF, NATO] + [f"{FRT}{TODAY.year}/part-{p}.html" for p in (1, 4, 5)]:
            for f in pages._paths(u):
                f.unlink(missing_ok=True)
    figures = {**statcan_series(), **finance_series(), **page_series(), **table_series()}

    bad, urls = [], set()

    def on_page(who, url, proofs):
        urls.add(url)
        if not url.startswith("https://"):
            bad.append(f"{who}: not https: {url}")
        try:
            t = pages.squash(pages.text(url))
        except Exception as x:
            bad.append(f"{who}: could not open {url}: {x}")
            return
        for p in proofs:
            if not re.search(p, t):
                bad.append(f"{who}: not on the page: {p!r} ({url})")

    hand = json.loads((SRC / "series.json").read_text())["series"]
    old = {k for k, s in json.loads((SRC / "tables.json").read_text())["series"].items() if "edition" in s.get("finance", {})}
    for k, s in hand.items():
        for p in s["points"]:
            if len(p) > 2:
                on_page(k, p[2], p[3])
        for url, proofs in s.get("also", []):
            on_page(k, url, proofs)
        if k in figures or not s["points"] or len(s["points"][0]) < 4:
            bad.append(f"{k}: needs its own key and a source for the first point")
        figures[k] = {**{x: s[x] for x in ("title", "unit", "freq", "source", "url", "notes")}, "points": [p[:2] for p in s["points"]]}
    for k, s in figures.items():
        ds = [p[0] for p in s["points"]]
        if ds != sorted(set(ds)) or len(ds) < 2:
            bad.append(f"{k}: dates out of order or repeated")
        if ds[-1] > TODAY.isoformat():
            bad.append(f"{k}: a point in the future")
        # A table that has quietly stopped being updated must not pass as current. The debt ratios (old editions) and the
        # 2018 poverty line (kept so 2015 compares with later years) are meant to stop.
        limit = {"M": 80, "Q": 200, "Y": 860, "FY": 480}.get(s["freq"])
        if limit and k not in {"debtRatio2015", "debtRatio2020", "povertyRate", "childrenPoverty"} | old and (TODAY - datetime.date.fromisoformat(ds[-1])).days > limit:
            bad.append(f"{k}: newest figure is from {ds[-1]}")

    leaders = json.loads((DATA / "leaders.json").read_text())
    polling = {(e["jurisdiction"], e["year"]): datetime.datetime.strptime(e["date"], "%d %b %Y").date().isoformat()
               for e in json.loads((DATA / "elections.json").read_text())}
    out, ids = [], set()
    for f in sorted(SRC.glob("*-*.json")):
        g = json.loads(f.read_text())
        who = g["id"]
        if f.stem != who or g["place"] not in PLACES or not who.startswith(g["place"] + "-"):
            bad.append(f"{f.name}: id or place doesn't match")
        terms = [l for l in leaders[g["place"]] if l["name"].endswith(g["government"])]
        if not terms or terms[0]["start"] != g["from"] or (terms[-1]["end"] or None) != g["to"] or {l["party"] for l in terms} != {g["party"]}:
            bad.append(f"{who}: dates or party differ from leaders.json: {[(l['start'], l['end'], l['party']) for l in terms]}")
        used, ps = {}, []
        for p in g["promises"]:
            i, m = p["id"], dict(p["measure"])
            if i in ids:
                bad.append(f"{i}: id used twice")
            ids.add(i)
            on_page(i, p["sourceUrl"], p["proof"])
            for url, proofs in p.get("also", []):
                on_page(i, url, proofs)
            if m["series"] not in figures:
                bad.append(f"{i}: no series {m['series']}")
                continue
            s = figures[m["series"]]
            at = dict(map(tuple, s["points"]))
            if t := m.pop("targetOf", None):
                m["target"] = round(dict(map(tuple, figures[t["series"]]["points"]))[t["date"]] * t["times"], 3)
            if b := m.pop("baseOf", None):
                m["base"] = dict(map(tuple, figures[b["series"]]["points"]))[b["date"]]
            if m["kind"] not in KINDS or m["direction"] not in {"atLeast", "atMost"} or "target" not in m or p["how"] not in HOW:
                bad.append(f"{i}: bad measure")
            if any(not isinstance(m.get(x, 0), (int, float)) for x in ("target", "base")):
                bad.append(f"{i}: target and base must be numbers; use targetOf / baseOf for a figure from a series")
            if m["kind"] in {"level", "cumulative", "every", "change"} and m["unit"] != s["unit"]:
                bad.append(f"{i}: promise is in {m['unit']}, its figure in {s['unit']}")
            if len(p["title"]) > 60 or len(p["wording"].split()) > 26 or len(m.get("note", "")) > 330:
                bad.append(f"{i}: too long ({len(p['title'])} letters, {len(p['wording'].split())} words, note {len(m.get('note', ''))})")
            if x := LOADED.search(" ".join([p["title"], m.get("note", ""), s["notes"]])):
                bad.append(f"{i}: loaded word {x.group()}")
            if not g["from"] <= (g["to"] or "9999") or p["made"] > min(g["to"] or "9999", TODAY.isoformat()) or p["made"] < f"{int(g['from'][:4]) - 1}{g['from'][4:]}":
                bad.append(f"{i}: made {p['made']}, outside the government's time")
            if e := p.get("election"):  # tagged with an election only if it was made in the campaign for it
                if not p["made"].startswith(str(e)) or p["made"] > polling.get((g["place"], e), ""):
                    bad.append(f"{i}: made {p['made']}, not before the {e} election")
            if p.get("deadline") and p["deadline"] < p["made"]:
                bad.append(f"{i}: deadline before it was made")
            if min(at) > (m["start"] if m["kind"] in {"change", "changePct"} else "9999"):
                bad.append(f"{i}: no figure on or before {m['start']} to compare with")
            used[m["series"]] = s
            q = {k: p[k] for k in ("id", "title", "wording", "how", "made", "election", "deadline", "category", "source") if k in p}
            q["measure"] = m
            q["sourceUrl"] = urllib.parse.quote(p["sourceUrl"], safe=":/?#[]@!$&'()*+,;=%~")
            ps.append(q)
        out.append({k: g[k] for k in ("id", "place", "government", "party", "from", "to")} | {"checked": TODAY.isoformat(), "promises": ps, "series": used})

    foi = requests(ids, bad)
    unused = set(figures) - {k for g in out for k in g["series"]}
    if unused:
        bad.append(f"figures nobody uses: {unused}")
    fed = [g["government"] for g in out if g["place"] == "federal"]
    if set(fed) != {"Harper", "Trudeau", "Carney"} or len(out) < 12 or sum(len(g["promises"]) for g in out) < 40:
        bad.append(f"expected three federal governments and 40 or more promises, got {fed}, {len(out)}")
    if bad:
        print(f"{len(bad)} problems, nothing written:")
        print("\n".join("  " + b for b in bad))
        sys.exit(1)

    out.sort(key=lambda g: (PLACES.index(g["place"]), g["from"]))
    f = DATA / "promises.json"
    f.write_text(json.dumps({"generated": TODAY.isoformat(), "rule": RULE, "governments": out, "requests": foi}, ensure_ascii=False, separators=(",", ":")))
    print("\n".join("ok  " + c for c in CHECKS if not c.startswith(("StatCan ", "one column"))))
    print(f"{sum(len(g['promises']) for g in out)} promises, {len(out)} governments, {len(figures)} official figures, {len(urls)} source pages checked -> {f.relative_to(ROOT)} ({f.stat().st_size // 1024} KB)")
    for g in out:
        print(f"  {g['id']}: {len(g['promises'])}")


if __name__ == "__main__":
    main()
