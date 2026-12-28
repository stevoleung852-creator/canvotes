#!/usr/bin/env python3
"""Everything on the Economy page, in one file: CanVotes/Resources/Data/economy.json (standard library only).

    python3 -I tools/build_economy.py            # from the downloads already in data-raw/economy
    python3 -I tools/build_economy.py --fetch    # download everything again first

Sources: Statistics Canada (Web Data Service), Bank of Canada (Valet), Office of the Superintendent of Bankruptcy and
Employment and Social Development Canada (open.canada.ca), Department of Finance Canada (Fiscal Reference Tables, budgets).
www.canada.ca doesn't answer scripts, so the Fiscal Reference Tables workbook is saved by hand (see economy/sources.py).

Prints what every check found, then each figure's first date, last date and latest value. Nothing is written, and the
exit code is 1, if any check fails: the app keeps the file it has.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from economy import budget, common, figures, spending   # noqa: E402
from economy.common import DATA, check, rounded          # noqa: E402

CARDS = [
    ("prices", "Prices", "cart", ["inflation", "underlyingInflation", "rents", "groceries", "gasoline", "electricity", "gas", "migration"], ["inflation", "underlyingInflation", "rents", "migration"]),
    ("incomes", "Incomes", "banknote", ["wages", "realWages", "weeklyEarnings", "minimumWage", "householdIncome"], ["wages", "realWages"]),
    ("rates", "Interest rates", "percent", ["cashRate", "mortgage", "mortgagePaid", "bizLoanRate", "bizLoanPaid", "bondYield"], ["cashRate", "mortgagePaid"]),
    ("jobs", "Jobs", "briefcase", ["unemployment", "underemployment", "participation", "employment", "vacancies", "unemployedPerVacancy"], ["unemployment", "underemployment"]),
    ("growth", "Economic growth", "chart.line.uptrend.xyaxis", ["gdpPerPerson", "gdp", "householdSpending", "retail", "productivity"], ["gdpPerPerson", "gdp"]),
    ("housing", "Housing", "house", ["newHomePrices", "affordability", "approvals", "starts", "householdDebt", "debtService"], ["approvals", "starts"]),
    ("business", "Business", "storefront", ["insolvencies", "consumerInsolvencies", "businessInvestment", "profitShare", "bizElectricity"], ["insolvencies"]),
    ("budget", "Government finances", "building.columns", ["budget", "debt", "spending", "tax"], ["budget", "debt", "spending", "tax"]),
    ("spendingCats", "Spending by category", "chart.pie", [c[0] for c in spending.CATEGORIES], ["spendWelfare", "spendHealth", "spendStates", "spendDefence"]),
    ("money", "Trade and the dollar", "dollarsign.circle", ["cad", "trade", "commodityPrices", "termsOfTrade"], ["cad"]),
    ("people", "Population", "person.3", ["migration", "immigration", "nonPermanent", "populationGrowth"], ["migration", "immigration"]),
    ("crime", "Crime and safety", "shield.lefthalf.filled", ["homicide", "assault", "sexualAssault", "carTheft", "breakIns", "crimeSeverity", "police", "policeOfficers"], ["homicide"]),
]
# How old a figure may be, in days from today, by how often it comes out.
FRESH = {"M": 150, "Q": 260, "FY": 700, "Y": 800}
# Each figure must stay inside these limits in every period: a scale or column mix-up falls outside.
LIMITS = {
    "inflation": (-2, 10), "underlyingInflation": (0, 8), "rents": (-3, 12), "groceries": (-6, 15), "gasoline": (-50, 80), "electricity": (-20, 25), "gas": (-50, 60),
    "wages": (-1, 13), "realWages": (-8, 13), "weeklyEarnings": (600, 1700), "minimumWage": (14, 20), "householdIncome": (-10, 20), "mortgage": (3, 9), "mortgagePaid": (1.5, 7),
    "bizLoanRate": (2, 8), "bizLoanPaid": (1.5, 9), "bondYield": (0.3, 6), "unemployment": (4, 15), "participation": (59, 69), "employment": (15, 23), "underemployment": (5, 20),
    "vacancies": (250, 1100), "unemployedPerVacancy": (0.8, 6), "gdp": (-16, 16), "gdpPerPerson": (-17, 16), "householdSpending": (-18, 18), "retail": (-35, 65), "productivity": (-12, 18),
    "businessInvestment": (-30, 30), "profitShare": (5, 25), "termsOfTrade": (80, 125), "newHomePrices": (-5, 15), "affordability": (20, 60), "approvals": (140, 320), "starts": (120, 320),
    "householdDebt": (110, 200), "debtService": (10, 17), "insolvencies": (2000, 11000), "consumerInsolvencies": (70, 180), "bizElectricity": (-30, 60), "cad": (60, 110),
    "trade": (-40, 45), "commodityPrices": (150, 1100), "migration": (-250, 1400), "immigration": (150, 520), "nonPermanent": (3, 9), "populationGrowth": (-1.5, 4), "homicide": (1, 3), "assault": (400, 900),
    "sexualAssault": (40, 130), "carTheft": (150, 500), "breakIns": (200, 900), "crimeSeverity": (50, 110), "police": (170, 215), "policeOfficers": (55, 80), "budget": (-16, 2), "debt": (25, 55),
    "spending": (12, 30), "tax": (10, 15),
}
LAYOUT = {"linesWithBars": ["spending", "tax"],
          "ownScale": ["homicide", "participation", "householdDebt", "affordability", "profitShare", "debtService", "nonPermanent", "police", "policeOfficers", "minimumWage", "weeklyEarnings", "unemployedPerVacancy",
                       "termsOfTrade", "commodityPrices", "crimeSeverity"]}


def main():
    common.REFETCH = "--fetch" in sys.argv
    today = datetime.now(timezone.utc).date()
    federal = sorted(json.loads((DATA / "leaders.json").read_text())["federal"], key=lambda x: x["start"])
    terms = [{"pm": x["name"].split()[-1], "party": x["party"], "start": x["start"], "end": x["end"] or None} for x in federal]
    check(terms[0]["start"] <= common.START and terms[-1]["end"] is None and all(a["end"] == b["start"] for a, b in zip(terms, terms[1:])),
          f"prime ministers without a gap since 2005: {', '.join(t['pm'] for t in terms)}")

    points, moves, latest = figures.policy_rate()
    in_office = lambda d: [t for t in terms if t["start"] <= d][-1]
    rate = {"points": [{"date": d, "rate": v} for d, v in points],
            "moves": [{"date": d, "change": c, "pm": in_office(d)["pm"], "party": in_office(d)["party"]} for d, c in moves],
            "latest": {"date": latest[0], "rate": latest[1]}}
    check(abs(points[0][1] + sum(c for _, c in moves) - latest[1]) < 0.001 and all(abs(c * 4) % 1 == 0 and abs(c) <= 1 for _, c in moves),
          f"policy rate: {len(moves)} moves since 2005 add up to today's {latest[1]}%")
    check((today - datetime.fromisoformat(latest[0]).date()).days < 14, f"policy rate is current to {latest[0]}")

    cpi = figures.prices()
    figures.incomes(cpi, common.month_end(today.year, today.month))
    figures.rates()
    figures.jobs()
    population = figures.people()
    figures.growth(population)
    figures.housing()
    figures.business()
    figures.money()
    figures.crime()
    accounts = figures.finances()
    compare = spending.build(terms, accounts)
    update = budget.update(accounts)

    known = {i["id"]: i for i in figures.indicators}
    check(not set(LIMITS) - set(known), f"every expected figure has data (missing: {sorted(set(LIMITS) - set(known))})")
    for id, (low, high) in LIMITS.items():
        if id not in known:
            continue
        v = [p[1] for p in known[id]["points"]]
        check(low <= min(v) and max(v) <= high, f"{id} stays within {low} to {high}: {min(v)} to {max(v)}")
    for i in figures.indicators:
        age = (today - datetime.fromisoformat(i["points"][-1][0]).date()).days
        check(age < FRESH[i["freq"]], f"{i['id']} is current: {i['points'][-1][0]} ({age} days old)")
    for id, splits in figures.breakdowns.items():
        for s in splits:
            if s["label"] == "Province" and s["national"] and s["freq"] == known[id]["freq"]:
                # Canada must lie between its lowest and highest province.
                d = known[id]["points"][-1][0]
                v = [dict((p[0], p[1]) for p in r["points"]).get(d) for r in s["rows"]]
                v = [x for x in v if x is not None]
                check(len(v) >= 0.7 * len(s["rows"]) and min(v) - 0.06 <= known[id]["points"][-1][1] <= max(v) + 0.06, f"{id}: Canada ({known[id]['points'][-1][1]}) is between the provinces ({min(v)} to {max(v)}) in {d}")
    for id in ("migration", "immigration", "approvals", "employment"):
        s = next(x for x in figures.breakdowns[id] if x["label"] == "Province")
        d = known[id]["points"][-1][0]
        k = {"employment": 1e-3}.get(id, 1e-3)
        v = sum(dict((p[0], p[1]) for p in r["points"]).get(d, 0) for r in s["rows"] if id != "employment" or r["code"] not in common.TERRITORIES) * k
        check(abs(v / known[id]["points"][-1][1] - 1) < 0.02, f"{id}: provinces add to {v:.1f}, Canada is {known[id]['points'][-1][1]}")
    ids = set(known) | {"cashRate"}
    check(all(s in ids for c in CARDS for s in c[3] + c[4]) and all(any(i in c[3] for c in CARDS) for i in ids), "every figure is on a card, and every card's figures exist")

    figures.links["cashRate"] = [figures.BOC, "https://www.bankofcanada.ca/core-functions/monetary-policy/key-interest-rate/"]
    doc = {"terms": terms, "cashRate": rate, "indicators": figures.indicators, "breakdowns": figures.breakdowns, "spendingCompare": compare, "fiscalUpdate": update,
           "sources": {"cashRate": "Bank of Canada, target for the overnight rate, daily (V39079; before April 2009, Statistics Canada table 10-10-0139-01)"},
           "layout": {"cards": [{"id": a, "title": b, "symbol": c, "series": d, "defaultOn": e} for a, b, c, d, e in CARDS], "links": figures.links, **LAYOUT},
           "built": datetime.fromtimestamp(min(p.stat().st_mtime for p in common.used), timezone.utc).isoformat(timespec="seconds")}   # the oldest download used

    print("\n".join(common.notes))
    print(f"\n{'figure':22}{'freq':5}{'first':12}{'last':12}{'latest':>12}  unit; provinces, other breakdowns")
    print(f"{'cashRate':22}{'day':5}{points[0][0]:12}{latest[0]:12}{latest[1]:>12}  %; {len(moves)} moves")
    for i in figures.indicators:
        p = i["points"]
        b = "; ".join(f"{s['label']} {len(s['rows'])} (from {min(r['points'][0][0] for r in s['rows'])[:7]}, to {max(r['points'][-1][0] for r in s['rows'])[:7]})" for s in figures.breakdowns.get(i["id"], []))
        print(f"{i['id']:22}{i['freq']:5}{p[0][0]:12}{p[-1][0]:12}{p[-1][1]:>12}  {i.get('prefix', '')}{i['suffix']}; {b}")
    if common.problems:
        print("\n" + "\n".join(common.problems))
        sys.exit(f"\n{len(common.problems)} checks failed: economy.json not written")
    out = DATA / "economy.json"
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False))
    tmp.replace(out)
    print(f"\n{len(common.notes)} checks passed. Wrote {out} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
