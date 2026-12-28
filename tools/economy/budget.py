"""The federal budget update: this year's Spring Economic Update set beside Budget 2026, for each fiscal year."""
import html
import re

from .common import cached, check

SPRING = "https://budget.canada.ca/update-miseajour/2026/report-rapport/anx1-en.html"
BUDGET = "https://budget.canada.ca/2026/report-rapport/anx1-en.html"
RESULTS = "https://www.canada.ca/en/department-finance/services/publications/annual-financial-report/2026.html"
ROWS = [("budget", "budgetary balance"), ("debt", "federal debt"), ("spending", None), ("revenue", "budgetary revenues")]


def _summary(name, url):
    """The "Summary statement of transactions" table as {row: [numbers]}, and its fiscal years."""
    page = cached(name, url).read_text(encoding="utf-8", errors="replace")
    for tb in re.findall(r"<table.*?</table>", page, re.S):
        rows = [[re.sub(r"\s+", " ", html.unescape(re.sub(r"<sup.*?</sup>|<[^>]+>", " ", c, flags=re.S))).strip() for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S)]
                for r in re.findall(r"<tr.*?</tr>", tb, re.S)]
        names = [r[0].lower() for r in rows if r]
        if not any(n.startswith("total liabilities") for n in names) or not any(n.startswith("budgetary revenues") for n in names):
            continue
        years = next([int(m.group(1)) + 1 for c in r if (m := re.match(r"(\d{4})\s*[-–]\s*\d{4}", c))] for r in rows if any(re.match(r"\d{4}\s*[-–]\s*\d{4}", c) for c in r))
        money, share, dest = {}, {}, None
        dest = money
        for r in rows:
            if r and r[0].lower().startswith(("% of gdp", "per cent of gdp")):
                dest = share
            nums = [float(c.replace(",", "").replace("−", "-").replace(" ", "")) for c in r[1:] if re.fullmatch(r"[-−]?[\d, .]+", c)]
            if len(nums) == len(years):
                key = re.sub(r"\s*\d$", "", r[0]).strip().lower()
                dest.setdefault("budgetary balance" if key.endswith("budgetary balance") else key, dict(zip(years, nums)))
        return years, money, share
    raise SystemExit(f"{url}: no summary table found")


def update(accounts):
    ys, sm, _ = _summary("seu-2026-anx1.html", SPRING)
    yb, bm, bs = _summary("budget-2026-anx1.html", BUDGET)
    years = [y for y in yb if y in ys]
    check(len(years) >= 5, f"budget update: {len(years)} fiscal years in both documents, {years[0] - 1}-{years[0] % 100} to {years[-1] - 1}-{years[-1] % 100}")

    def value(m, key, y):
        if key == "spending":              # program expenses, debt charges and actuarial losses together
            return m["budgetary revenues"][y] - m["budgetary balance"][y]
        return m[dict(ROWS)[key]][y]
    out = []
    for key, _ in ROWS:
        for y in years:
            a, b = value(sm, key, y), value(bm, key, y)
            gdp = value(bm, "debt", y) / bs["federal debt"][y] * 100
            # The budget prints shares of GDP for all but total expenses, which is worked out from its own GDP.
            share = bs[dict(ROWS)[key]][y] if key != "spending" else round(b / gdp * 100, 1)
            out.append({"end": f"{y}-03-31", "metric": key, "original": round(a, 1), "latest": round(b, 1), "share": share, "actual": y == years[0]})
    first = {r["metric"]: r["latest"] for r in out if r["actual"]}
    for key in ("budget", "debt", "spending", "revenue"):
        final = accounts[key][-1]
        check(final[0] == f"{years[0]}-03-31" and abs(final[2] - first[key]) < 0.15, f"budget update: {key} for {years[0] - 1}-{years[0] % 100} is ${first[key]}bn, the public accounts say ${final[2]:.1f}bn")
    for m, name in ((sm, "Spring Economic Update"), (bm, "Budget 2026")):
        off = max(abs(m["net debt"][y] - m["non-financial assets"][y] - m["federal debt"][y]) for y in years)
        check(off < 0.21, f"budget update: {name}: net debt less non-financial assets = federal debt (to {off:.1f}bn of rounding)")
    return out
