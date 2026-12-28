"""Federal spending by category (Statistics Canada's CCOFOG), after inflation, and how it changed under each party."""
from datetime import date

from .common import Cube, check, fy_label
from .figures import FY_NOTE, SC, ind, links, table_url

COVID = {2021, 2022, 2023}       # fiscal years ending: the jump, then the two years it fell back
# (id, CCOFOG names added together, names taken away, title, chip, what's in it: from the table's own sub-headings)
CATEGORIES = [
    ("spendWelfare", ["Social protection"], [], "Social protection", "Benefits",
     "Benefits and services for older people, families and children, people who are sick or have a disability, and unemployed people. Old Age Security, child benefits and Employment "
     "Insurance fall here. The biggest area, and it grows as the population ages."),
    ("spendHealth", ["Health"], [], "Health", "Health",
     "Mostly money sent to provinces and territories, which run hospitals and pay doctors, plus public health and health services the federal government provides itself."),
    ("spendStates", ["General public services"], ["Public debt transactions"], "General services and transfers", "General",
     "Parliament, collecting taxes, foreign affairs and aid, basic research, and payments to other governments that aren't tied to one purpose."),
    ("spendInterest", ["Public debt transactions"], [], "Interest on government debt", "Interest",
     "Interest paid on the money the government has borrowed. It rises with debt and with interest rates."),
    ("spendDefence", ["Defence"], [], "Defence", "Defence",
     "The Canadian Armed Forces, civil defence and military aid to other countries. These figures leave out buying equipment and buildings, so this is lower than the defence budget."),
    ("spendEconomy", ["Economic affairs"], ["Transport"], "Industry, farming and energy", "Industry",
     "Support for business, agriculture, fisheries, forestry, mining, fuel and energy, and programs for workers and trade."),
    ("spendTransport", ["Transport"], [], "Transport", "Transport",
     "Roads, rail, air, water and public transit, much of it money for projects run by provinces and cities."),
    ("spendEducation", ["Education"], [], "Education", "Education",
     "Universities and colleges, student aid, and schooling the federal government pays for. From 2023–24 it includes some Indigenous programs that were counted elsewhere before."),
    ("spendSafety", ["Public order and safety"], [], "Police, courts and prisons", "Police & courts",
     "Federal policing, the courts and federal prisons."),
    ("spendEnvironment", ["Environmental protection"], [], "Environment", "Environment",
     "Cutting pollution, managing waste and protecting land, water and wildlife."),
    ("spendHousing", ["Housing and community amenities"], [], "Housing and communities", "Housing",
     "Housing and community development, and water supply. From 2023–24 it includes some Indigenous programs that were counted elsewhere before, so the jump that year is partly a change in counting."),
    ("spendCulture", ["Recreation, culture and religion"], [], "Culture and recreation", "Culture",
     "Broadcasting, the arts, museums, sport and parks for recreation."),
]
TOTAL_ABOUT = ("The federal government's expenses for everything below in a year. It leaves out buying buildings and equipment, and spending by provinces, territories and cities, which run schools, hospitals "
               "and police with help from these payments.")
SOURCE = SC + ", Canadian Classification of Functions of Government, federal government (table 10-10-0024-01)"
CPI_SOURCE = "Consumer Price Index (table 18-10-0004-01)"


def build(terms, accounts):
    c = Cube(10100024)
    tops = ["General public services", "Defence", "Public order and safety", "Economic affairs", "Environmental protection", "Housing and community amenities", "Health",
            "Recreation, culture and religion", "Education", "Social protection"]
    got = c.get({n: ("Canada", "Federal government", n) for n in tops + ["Public debt transactions", "Transport"]}, 25)
    # "End of fiscal year closest to December 31st": reference year 2025 is the fiscal year that ended on 31 March 2026.
    raw = {n: {int(d[:4]) + 1: v / 1e9 for d, v in pts} for n, pts in got.items()}
    years = sorted(raw["Health"])
    check(years == list(range(2009, years[-1] + 1)) and all(sorted(v) == years for v in raw.values()), f"spending by category: {len(years)} fiscal years, {fy_label(years[0])} to {fy_label(years[-1])}")
    total = {y: sum(raw[n][y] for n in tops) for y in years}
    whole = {int(p[0][:4]): p for p in accounts["spending"]}
    interest = {int(p[0][:4]): p for p in accounts["interest"]}
    gaps = [total[y] / whole[y][2] - 1 for y in years]
    check(max(abs(g) for g in gaps) < 0.12, f"spending by category: the total is {min(gaps) * 100:+.1f}% to {max(gaps) * 100:+.1f}% of the public accounts' total expenses each year")
    # The same fiscal year must fit best: shifting by one year must fit the public accounts worse.
    fit = lambda k: sum(abs(total[y] / whole[y + k][2] - 1) for y in years[1:-1])
    check(fit(0) < fit(-1) and fit(0) < fit(1), "spending by category: years line up with the public accounts' fiscal years")
    ig = [raw["Public debt transactions"][y] / interest[y][2] - 1 for y in years]
    check(max(abs(g) for g in ig) < 0.35, f"interest by category: {min(ig) * 100:+.0f}% to {max(ig) * 100:+.0f}% of public debt charges each year")

    # Dollars of the latest fiscal year, by the average of the CPI over each April to March.
    cpi = {}
    for d, v in Cube(18100004).one("Canada", "All-items", latest=290):
        cpi.setdefault(int(d[:4]) + (1 if int(d[5:7]) >= 4 else 0), []).append(v)
    cpi = {y: sum(v) / 12 for y, v in cpi.items() if len(v) == 12}
    base = years[-1]
    real = lambda v, y: v * cpi[base] / cpi[y]
    gdp = {y: p[2] / p[1] * 100 for y, p in {int(p[0][:4]): p for p in accounts["debt"]}.items()}   # $bn, from debt in dollars and as a share

    series = {"spendTotal": {y: real(total[y], y) for y in years}}
    for cid, plus, minus, title, chip, about in CATEGORIES:
        value = {y: sum(raw[n][y] for n in plus) - sum(raw[n][y] for n in minus) for y in years}
        series[cid] = {y: real(value[y], y) for y in years}
        ind(cid, "Spending by category", title, chip, [[f"{y}-03-31", series[cid][y], value[y] / gdp[y] * 100] for y in years], "FY", "change",
            f"Federal spending on this area each fiscal year, in {fy_label(base)} dollars (adjusted for inflation). {about}",
            "Spending changes with decisions by governments, but also with things they don't fully control: an ageing population, more people claiming benefits in a downturn, interest rates, and programs "
            "agreed by earlier governments." + FY_NOTE, SOURCE + "; " + CPI_SOURCE + " (inflation adjustment)", 10100024, suffix="B", prefix="$", extraLabel="% of GDP")
    links["spendTotal"] = [SC, table_url(10100024)]
    check(abs(sum(series[cid][base] for cid, *_ in CATEGORIES) - series["spendTotal"][base]) < 0.01, f"spending by category: 12 categories add to the total, ${series['spendTotal'][base]:.1f}bn")

    def party_for(y):
        a, b, days = date(y - 1, 4, 1), date(y, 3, 31), {}
        for t in terms:
            s, e = max(a, date.fromisoformat(t["start"])), min(b, date.fromisoformat(t["end"]) if t.get("end") else b)
            if e > s:
                days[t["party"]] = days.get(t["party"], 0) + (e - s).days
        return max(days, key=days.get)
    party = {y: party_for(y) for y in years}
    named = [("spendTotal", "Total federal spending", "Total", TOTAL_ABOUT)] + [(i, t, ch, a) for i, _, _, t, ch, a in CATEGORIES]

    def growth(skip):
        out = []
        for cid, title, chip, about in named:
            s, by = series[cid], {}
            for prev, y in zip(years, years[1:]):
                if y not in skip:
                    f = by.setdefault(party[y], ([], []))
                    f[0].append(s[y] / s[prev])
                    f[1].append(s[y] - s[prev])
            row = {"id": cid, "name": title, "chip": chip, "about": about, "latest": round(s[base], 1)}
            for p, (factors, bn) in by.items():
                product = 1.0
                for f in factors:
                    product *= f
                # Compound average, so one huge year doesn't swamp the others the way a plain mean would.
                row[p] = {"pct": round((product ** (1 / len(factors)) - 1) * 100, 1), "bn": round(sum(bn) / len(bn), 2), "years": len(factors)}
            out.append(row)
        return out

    runs = []
    for y in years:
        if runs and runs[-1][0] == party[y]:
            runs[-1][1].append(y)
        else:
            runs.append((party[y], [y]))
    govs = []
    for p, ys in runs:
        first, last = ys[0], ys[-1]
        start = first - 1 if first > years[0] else first       # no earlier year: measured from its first year
        a, b = date(first - 1, 4, 1), date(last, 3, 31)
        pms = list(dict.fromkeys(t["pm"] for t in terms if t["party"] == p and date.fromisoformat(t["start"]) < b and (not t.get("end") or date.fromisoformat(t["end"]) > a)))
        n = last - start
        govs.append({"party": p, "pms": " – ".join(pms), "from": fy_label(start), "to": fy_label(last), "years": n, "partial": start == first,
                     "rows": [{"id": i, "name": t, "chip": ch, "about": ab, "from": round(series[i][start], 1), "to": round(series[i][last], 1),
                               "pct": round((series[i][last] / series[i][start] - 1) * 100, 1),
                               "perYear": round(((series[i][last] / series[i][start]) ** (1 / n) - 1) * 100, 1)} for i, t, ch, ab in named]})
    parties = ("LIB", "CON")
    of = lambda p, skip=(): [fy_label(y) for y in years[1:] if party[y] == p and y not in skip]
    return {"base": fy_label(base), "from": fy_label(years[0]), "to": fy_label(base),
            "covid": f"{fy_label(min(COVID))} to {fy_label(max(COVID))}",
            "years": {p: of(p) for p in parties}, "yearsNoCovid": {p: of(p, COVID) for p in parties},
            "all": growth(set()), "noCovid": growth(COVID), "governments": govs,
            "note": (f"Each year's change is counted under the party in office for most of that fiscal year (April to March), in {fy_label(base)} dollars. Statistics Canada's figures by category start in "
                     f"{fy_label(years[0])}, so this covers the Harper government from then on, and the Trudeau and Carney governments. Big events fall unevenly: spending to counter the 2008 to 2009 recession came "
                     "early in the period, and COVID spending jumped in 2020–21 and fell back over the next two years, all under the Liberals, so you can leave those years out. Many costs, like Old Age Security and health "
                     "transfers, grow under any government."),
            "source": SOURCE + "; " + CPI_SOURCE}
