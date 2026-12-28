"""Files that aren't Statistics Canada tables or Bank of Canada series: insolvencies, minimum wages, public accounts."""
import csv
import json
import re
from datetime import date, timedelta

from .common import NAMES, PROVINCES, RAW, cached, check, http, month_end, rounded
from .xlsx import Workbook

CKAN = "https://open.canada.ca/data/api/3/action/package_show?id="
OSB_MONTHLY = "746709f1-c729-44a1-ba84-7be5eadd3664"
OSB_ANNUAL = "ed4d48f3-750f-4eeb-93f9-cb62be138264"
OSB_NAICS = "eaee474c-4b7f-4940-8d48-59123d0da436"
MIN_WAGE = "390ee890-59bb-4f34-a37c-9732781ef8a0"
OSB_PAGE = "https://ised-isde.canada.ca/site/office-superintendent-bankruptcy/en/statistics-and-research"


def open_canada(name, package, ending):
    """A file from an open.canada.ca package. Its address changes with each release, so the package is asked for it."""
    from . import common
    p = RAW / name
    if common.REFETCH or not p.exists():
        res = json.loads(http(CKAN + package))["result"]["resources"]
        urls = [r["url"] for r in res if r["url"].lower().split("?")[0].endswith(ending)]
        if not urls:
            raise SystemExit(f"no {ending} file in open.canada.ca package {package}")
        p.write_bytes(http(sorted(urls)[-1]))
    return p


# ---------------------------------------------------------------- insolvencies

def _english(s):
    return re.sub(r"\s+", " ", str(s or "").split("/")[0]).strip()


def _code(name):
    return next((c for c, n in PROVINCES if n == name), "ca" if name == "Canada" else None)


def insolvencies():
    """{region: {"business"/"consumer"/"total": [[month end, count]]}} from the Superintendent of Bankruptcy."""
    book = Workbook(open_canada("osb-monthly.xlsx", OSB_MONTHLY, ".xlsx"))
    rows = book.rows(next(iter(book.sheets)))
    head = rows[0]
    n = len(head) - 2
    months = [month_end(1987 + i // 12, i % 12 + 1) for i in range(n)]
    # The header mixes "Jan/janv 1988" with Excel dates: both must agree with counting on from January 1987.
    for i, h in enumerate(head[2:]):
        if isinstance(h, float):
            d = date(1899, 12, 30) + timedelta(days=int(h))
            if d.isoformat()[:7] != months[i][:7]:
                raise SystemExit(f"insolvency header {i}: {d} isn't {months[i]}")
        elif (y := re.search(r"(\d{4})\s*$", str(h))) and y.group(1) != months[i][:4]:
            raise SystemExit(f"insolvency header {i}: {h!r} isn't {months[i]}")
    want = {"Total Insolvencies": "total", "Consumer Insolvencies": "consumer", "Business Insolvencies": "business"}
    out, region = {}, None
    for r in rows[1:]:
        if r and r[0]:
            region = _code(_english(r[0]))
            if region:
                out[region] = {}
        key = want.get(_english(r[1])) if len(r) > 1 else None
        if region and key:
            out[region][key] = [[m, v] for m, v in zip(months, r[2:] + [None] * n) if isinstance(v, float) and m >= "2003-12-31"]
    # Blank cells: a month with no filings. Business filings are what's left of the total after consumers'.
    for region, d in out.items():
        total = {**{m: 0.0 for m in months if "2003-12-31" <= m <= max(p[0] for p in out["ca"]["total"])}, **dict(d["total"])}
        consumer = dict(d["consumer"])
        business = dict(d["business"])
        d["total"] = sorted([m, v] for m, v in total.items())
        d["consumer"] = [[m, consumer.get(m, 0.0)] for m in sorted(total)]
        d["business"] = [[m, business.get(m, total[m] - consumer.get(m, 0.0))] for m in sorted(total)]
    ca = out["ca"]
    check(all(t[1] == c[1] + b[1] for t, c, b in zip(ca["total"], ca["consumer"], ca["business"])),
          "insolvencies: consumer + business = total in every month since 2004")
    for m in (ca["business"][-1][0], ca["business"][-120][0]):
        added = sum(dict(out[c]["business"])[m] for c in NAMES)
        check(added == dict(ca["business"])[m], f"insolvencies: provinces' business filings in {m[:7]} add to {added:.0f}, Canada {dict(ca['business'])[m]:.0f}")
    check(len(out) == 14, f"insolvencies: Canada and 13 provinces and territories ({len(out)} found)")
    # The yearly file is a separate publication: the monthly counts must add up to it.
    a = Workbook(open_canada("osb-annual.xlsx", OSB_ANNUAL, ".xlsx"))
    ar = a.rows(next(iter(a.sheets)))
    last = int(max(h for h in ar[0] if isinstance(h, float)))
    volume = ar[0].index(float(last))                 # the first of the year's three columns: number of filings
    for label, key in (("Business Insolvencies", "business"), ("Consumer Insolvencies", "consumer")):
        at = next(i for i, r in enumerate(ar) if r and _english(r[0]) == label)
        block = {_code(_english(r[1])): r[volume] for r in ar[at:at + 14] if len(r) > volume and isinstance(r[volume], float)}
        for region in ("ca", "qc", "pe", "nu"):
            added = sum(v for m, v in out[region][key] if m[:4] == str(last))
            check((block.get(region) or 0) == added, f"insolvencies: {label.lower()} in {last}, {region}: months add to {added:.0f}, "
                                                     f"yearly file says {block.get(region) or 0:.0f}")
    return out


def insolvencies_by_industry(total):
    """{industry: [[month end, count]]} for Canada: the provinces' business insolvencies added up."""
    p = open_canada("osb-naics-monthly.csv", OSB_NAICS, ".csv")
    rows = list(csv.reader(p.open(encoding="cp1252")))
    first = next(i for i, y in enumerate(rows[0]) if y == "1987")
    months = [month_end(1987 + i // 12, i % 12 + 1) for i in range(len(rows[0]) - first)]
    if rows[0][-1] != months[-1][:4]:
        raise SystemExit("insolvencies by industry: the year header doesn't count on from 1987")
    out, regions = {}, 0
    for r in rows[2:]:
        if r[0].strip():
            regions += 1
        name = _english(r[2])
        if not name or name in ("Bankruptcies", "Proposals", "Business Bankruptcies", "Business Proposals"):
            continue
        dest = out.setdefault(name, {})
        for m, v in zip(months, r[first:]):
            v = v.replace(",", "").strip()
            if v and m >= "2003-12-31":
                dest[m] = dest.get(m, 0) + float(v)
    out = {k: sorted([m, v] for m, v in d.items()) for k, d in out.items() if d}
    own = dict(out.pop("Business Insolvencies"))
    for m in (total[-1][0], total[-13][0]):
        added = sum(v for s in out.values() for d, v in s if d == m)
        check(added == own[m], f"insolvencies by industry, {m[:7]}: {len(out)} industries add to {added:.0f}, the file's own total is {own[m]:.0f}")
    year = [p for p in total[-12:]]
    whole, part = sum(v for _, v in year), sum(own[m] for m, _ in year)
    check(0.97 <= part / whole <= 1.0, f"insolvencies by industry: {part:.0f} of the {whole:.0f} business insolvencies in 12 months have an industry")
    return out


# ---------------------------------------------------------------- minimum wages

def minimum_wages(until):
    """{region: [[month end, $ an hour]]}: the rate in force at each month's end."""
    p = open_canada("minwage.csv", MIN_WAGE, "wages_general-2.csv")
    rows = list(csv.DictReader(p.open(encoding="utf-8-sig")))
    out = {}
    for code, name in [("ca", "Federal")] + PROVINCES:
        steps = [(r["effective_date"], float(r["wage"].strip("$"))) for r in rows if r["jurisdiction"].strip() == name and r["wage"].strip()]
        # Where one date is listed twice the later row wins (B.C., June 2026: $17.85 then $18.25, the rate in force).
        rate = dict(steps)
        if code == "ca":
            # Between 1996 and December 2021 the federal minimum was the province's own, so there was no one figure.
            rate = {d: v for d, v in rate.items() if d >= "2021-12-29"}
        pts, days = [], sorted(rate)
        for y in range(2005, int(until[:4]) + 1):
            for m in range(1, 13):
                e = month_end(y, m)
                live = [d for d in days if d <= e]
                if e <= until and live:
                    pts.append([e, rate[live[-1]]])
        out[code] = pts
        check(bool(pts) and 5 <= pts[0][1] <= 20 and 15 <= pts[-1][1] <= 25, f"minimum wage {name}: ${pts[0][1]:.2f} to ${pts[-1][1]:.2f}")
    return out


# ---------------------------------------------------------------- public accounts

FRT = "frt-2026.xlsx"
FRT_PAGE = "https://www.canada.ca/en/department-finance/services/publications/fiscal-reference-tables/2026.html"
FRT_SHEETS = {"nl": "18-NFLD", "pe": "19-PEI", "ns": "20-NS", "nb": "21-NB", "qc": "22-Que", "on": "23-Ont", "mb": "24-MAN",
              "sk": "25-SAS", "ab": "26-ALTA", "bc": "27-BC", "yt": "28-YUK", "nt": "29-NWT", "nu": "30 Nunavut"}


def _frt():
    p = RAW / FRT
    if not p.exists():
        raise SystemExit(f"{p} is missing. www.canada.ca doesn't answer scripts: open {FRT_PAGE} in a browser, "
                         "download the XLS and save it under that name.")
    return Workbook(p)


def _table(book, sheet):
    """({fiscal year end: [cells]}, {column heading: index}, {years marked interim})."""
    rows = book.rows(sheet)
    data, heads, interim = {}, [], set()
    for r in rows:
        first = str(r[0]) if r and r[0] is not None else ""
        m = re.match(r"(\d{4})-(\d{2})\b", first)
        if m:
            end = int(m.group(1)) + 1
            data[end] = r
            if "interim" in first.lower():
                interim.add(end)
        elif not data and not first.startswith("Table"):
            heads.append(r)
    width = max(len(r) for r in data.values())
    cols = {}
    for i in range(1, width):
        name = " ".join(str(h[i]).strip() for h in heads if len(h) > i and h[i] and not str(h[i]).startswith("("))
        cols[re.sub(r"\s*\([\d)(]+\)|\s+", " ", name).strip().lower()] = i
    return data, cols, interim


def _pick(table, *names):
    """The column with one of these headings (Alberta words two of them its own way)."""
    data, cols, _ = table
    hits = [i for h, i in cols.items() if h in names]
    if len(hits) != 1:
        raise SystemExit(f"public accounts: {len(hits)} columns named {names} in {sorted(cols)}")
    return {y: r[hits[0]] for y, r in data.items() if len(r) > hits[0] and r[hits[0]] not in (None, "")}


def federal_accounts():
    """{measure: [[31 March, % of GDP, $bn]]} for the federal government."""
    b = _frt()
    t1, t2 = _table(b, "1 - Fiscal transactions"), _table(b, "2 - Fiscal transactions % GDP")
    t3, t4 = _table(b, "3 - Revenues"), _table(b, "4 - Revenues % GDP")
    t7, t8 = _table(b, "7 - Expenses"), _table(b, "8 - Expenses % GDP")
    pairs = {"budget": (_pick(t2, "budgetary surplus or deficit (-)"), _pick(t1, "budgetary surplus or deficit (-)")),
             "debt": (_pick(t2, "accumulated deficit"), _pick(t1, "accumulated deficit")),
             "spending": (_pick(t8, "total expenses"), _pick(t7, "total expenses")),
             "tax": (_pick(t4, "total tax revenues"), _pick(t3, "total tax revenues")),
             "revenue": (_pick(t4, "total revenues"), _pick(t3, "total revenues")),
             "interest": (_pick(t8, "public debt charges"), _pick(t7, "public debt charges"))}
    out = {k: [[f"{y}-03-31", float(p[y]) + 0.0, float(m[y]) / 1000] for y in sorted(p) if y >= 2006 and y in m] for k, (p, m) in pairs.items()}
    for k, v in out.items():
        check(len(v) == int(v[-1][0][:4]) - 2005, f"federal {k}: {len(v)} fiscal years, to {v[-1][0]} ({v[-1][1]}% of GDP, ${v[-1][2]:.1f}bn)")
    r, e, bal = (dict((p[0], p[2]) for p in out[k]) for k in ("revenue", "spending", "budget"))
    check(all(abs(r[d] - e[d] - bal[d]) < 0.01 for d in bal), "federal accounts: revenues less expenses = the balance in every year")
    return out


PROVINCIAL = (("budget", ("deficit (-) or surplus",)), ("debt", ("net debt", "net financial debt / assets (-)")),
              ("spending", ("total expenditures", "total expense")))


def provincial_accounts():
    """({measure: {province: [[31 March, $bn]]}}, provinces whose latest year is interim)."""
    b = _frt()
    out, interim = {"budget": {}, "debt": {}, "spending": {}}, []
    for code, sheet in FRT_SHEETS.items():
        t = _table(b, sheet)
        for key, headings in PROVINCIAL:
            col = _pick(t, *headings)
            out[key][code] = [[f"{y}-03-31", float(v) / 1000] for y, v in sorted(col.items()) if y >= 2006]
        if t[2]:
            interim.append(code)
    total = _table(b, "31-PROVS")
    for key, headings in PROVINCIAL:
        col = _pick(total, *headings)
        for y in (2006, 2016, max(col)):
            added = sum(dict(out[key][c]).get(f"{y}-03-31", 0) for c in out[key])
            check(abs(added - float(col[y]) / 1000) < max(0.5, abs(float(col[y])) / 1000 * 0.01),
                  f"provinces' {key} {y - 1}-{y % 100:02d}: 13 add to ${added:.1f}bn, the all-provinces table says ${float(col[y]) / 1000:.1f}bn")
    return out, interim
