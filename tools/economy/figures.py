"""Every Economy figure (one national history each) and its breakdowns by province, category or industry."""
from .common import (Cube, NAMES, PROVINCES, TERRITORIES, check, month_average, monthly, quarters, rolling, rounded, scaled,
                     since, valet, year_before, yoy)
from . import sources

SC = "Statistics Canada"
BOC = "Bank of Canada"
# Where a table lists the territories by their city, or in its own words.
CPI_PLACES = {"yt": "Whitehorse, Yukon", "nt": "Yellowknife, Northwest Territories", "nu": "Iqaluit, Nunavut"}
CITY = {"yt": "Yukon (Whitehorse)", "nt": "Northwest Territories (Yellowknife)", "nu": "Nunavut (Iqaluit)"}
TEN = [c for c, _ in PROVINCES if c not in TERRITORIES]
ALL = [c for c, _ in PROVINCES]

FY_NOTE = " Each year is counted under the prime minister in office for most of it."
POLICE_NOTE = (" These are crimes recorded by police: changes in how much people report, police work and recording rules all "
               "affect them, not just how much crime happens.")

indicators, breakdowns, links = [], {}, {}


def table_url(pid):
    return f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={pid}01"


def ind(id, group, title, chip, points, freq, mode, subtitle, context, source, link, dp=1, suffix="%", prefix=None, **extra):
    pts = rounded(since(points), dp)
    if not check(len(pts) > 4 and all(a[0] < b[0] for a, b in zip(pts, pts[1:])), f"{id}: {len(pts)} points, {pts[0][0] if pts else '-'} to {pts[-1][0] if pts else '-'}"):
        return
    d = {"id": id, "group": group, "title": title, "chip": chip, "suffix": suffix, "decimals": dp, "mode": mode, "freq": freq,
         "subtitle": subtitle, "context": context, "source": source, "points": pts}
    if prefix:
        d["prefix"] = prefix
    d.update(extra)
    indicators.append(d)
    links[id] = link if isinstance(link, list) else [SC, table_url(link)]


def split(id, label, rows, freq, change, note, source, dp=1, suffix="%", prefix="", good=None, national=True, sort=False, canada=None):
    """rows: [(name, points, code or None, suffix or None, trend?)]."""
    out = []
    for name, points, *rest in rows:
        code, own, flag = (list(rest) + [None, None, None])[:3]
        pts = rounded(since(points), dp)
        if len(pts) < 2:
            print(f"  {id} by {label.lower()}: nothing for {name}")
            continue
        r = {"name": name, "points": pts}
        if code:
            r["code"] = code
        if own:
            r["suffix"] = own
        if flag:
            r["flag"] = flag
        out.append(r)
    if sort:
        out.sort(key=lambda r: -r["points"][-1][1])
    if label == "Province":
        missing = [NAMES[c] for c in ALL if c not in {r.get("code") for r in out}]
        if missing:
            note = note.rstrip() + " Not published for " + (", ".join(missing[:-1]) + " or " if len(missing) > 1 else "") + missing[-1] + "."
    d = {"label": label, "freq": freq, "decimals": dp, "prefix": prefix, "suffix": suffix, "change": change, "note": note,
         "source": source, "national": national, "rows": out}
    if good:
        d["good"] = good
    if canada:                      # Canada's own figure from the same table, where the national chart uses another frequency
        d["canada"] = rounded(since(canada), dp)
    breakdowns.setdefault(id, []).append(d)


def by_province(series, codes=ALL, names=NAMES):
    return [(names.get(c, NAMES[c]) if names is not NAMES else NAMES[c], series[c], c) for c in codes if c in series]


def places(cube, codes, names, *rest, latest, national="Canada"):
    """{"ca": points, "on": points, ...} for one measure of a table."""
    want = {"ca": (national,) + rest} if national else {}
    want.update({c: (names.get(c, NAMES[c]),) + rest for c in codes})
    return cube.get(want, latest)


# ---------------------------------------------------------------- prices

def prices():
    g = "Prices"
    c = Cube(18100004)
    src = SC + ", Consumer Price Index (table 18-10-0004-01), change on the same month a year earlier"

    def product(name, codes=ALL):
        return {k: yoy(v) for k, v in places(c, codes, CPI_PLACES, name, latest=290).items() if v}

    items = product("All-items")
    ind("inflation", g, "Inflation", "Inflation", items["ca"], "M", "average",
        "How much prices rose over the past year (Consumer Price Index), each month.",
        "Inflation is driven by world prices, interest rates, wages and spending, including government spending. The Bank of Canada "
        "aims to keep it at 2%, the middle of a 1 to 3% range. A government can influence it, but most of the tools sit with the Bank.",
        src, 18100004)
    by_place = "A territory's figure is for its capital, the only place in it where prices are collected for the index."
    split("inflation", "Province", by_province(items, names=CITY), "M", "pts",
          "How much prices rose over the past year in each province. " + by_place, src, good="down")
    groups = [("Food", "Food"), ("Shelter", "Shelter (rent, mortgage interest, utilities)"),
              ("Household operations, furnishings and equipment", "Household operations and furnishings"),
              ("Clothing and footwear", "Clothing and footwear"), ("Transportation", "Transportation (cars, gasoline, transit)"),
              ("Health and personal care", "Health and personal care"),
              ("Recreation, education and reading", "Recreation, education and reading"),
              ("Alcoholic beverages, tobacco products and recreational cannabis", "Alcohol, tobacco and cannabis")]
    got = c.get({name: ("Canada", member) for member, name in groups}, 290)
    split("inflation", "Category", [(n, yoy(v)) for n, v in got.items()], "M", "pts",
          "How much prices rose over the past year for each group of things households buy, across Canada.", src, good="down", sort=True)

    k = Cube(18100256)
    trim = dict(monthly(valet("INDINF_CPI_TRIM_M")))
    ind("underlyingInflation", g, "Core inflation", "Core",
        k.one("Canada", "Measure of core inflation based on a trimmed mean approach, CPI-trim (year-over-year percent change)", latest=290),
        "M", "average",
        "Inflation with the biggest price swings each month left out (CPI-trim), one of the core measures the Bank of Canada watches.",
        "Headline inflation can jump with one-off changes, like gasoline prices or a tax being added or removed. Core inflation strips "
        "out the biggest moves to show the broad trend.", SC + ", Bank of Canada's core inflation measures (table 18-10-0256-01)", 18100256)

    core = [p for p in indicators if p["id"] == "underlyingInflation"][0]["points"]
    both = [(d, v, trim[d]) for d, v in core if d in trim]
    check(len(both) > 200 and all(abs(a - b) < 0.051 for _, a, b in both[-12:]),
          f"core inflation: the Bank of Canada shows the same figures to {both[-1][0][:7] if both else '?'} ({both[-1][2] if both else '?'}%)")
    for id, member, title, chip, sub, ctx in (
        ("rents", "Rent", "Rent increases", "Rents", "How much rents rose over the past year (rent part of the Consumer Price Index).",
         "This covers what all tenants pay, not just new leases, so it moves more slowly than advertised rents. Rents follow how many homes "
         "are for rent against how many people need them, interest rates and, in some provinces, rent rules set by the province."),
        ("groceries", "Food purchased from stores", "Grocery prices", "Groceries",
         "How much food bought from stores rose in price over the past year (Consumer Price Index).",
         "Grocery prices follow world crop and energy prices, the weather, the Canadian dollar, wages and competition between stores."),
        ("gasoline", "Gasoline", "Gasoline prices", "Gasoline",
         "How much gasoline rose in price over the past year (Consumer Price Index).",
         "Gasoline follows the world price of oil most closely, then refining costs, the Canadian dollar and taxes, which differ by province."),
        ("electricity", "Electricity", "Electricity prices", "Electricity",
         "How much household electricity rose in price over the past year (Consumer Price Index).",
         "Most electricity prices are set or regulated by provinces, so they can move very differently across the country. Rebates on bills "
         "are counted as lower prices."),
        ("gas", "Natural gas", "Natural gas prices", "Natural gas",
         "How much household natural gas rose in price over the past year (Consumer Price Index).",
         "Natural gas bills follow the North American market price, delivery charges set by provincial regulators and taxes. They swing a "
         "lot from year to year.")):
        s = product(member)
        ind(id, g, title, chip, s["ca"], "M", "average", sub, ctx, src, 18100004)
        split(id, "Province", by_province(s, names=CITY), "M", "pts", f"{title} over the past year in each province. " + (by_place if any(s.get(x) for x in TERRITORIES) else ""),
              src, good="down")
    return items


# ---------------------------------------------------------------- incomes

def incomes(cpi, until):
    g = "Incomes"
    c = Cube(14100223)
    agg = "Industrial aggregate excluding unclassified businesses"
    pay = "Average weekly earnings including overtime for all employees"
    wages = places(c, ALL, {}, pay, agg, latest=290)
    src = SC + ", Survey of Employment, Payrolls and Hours (table 14-10-0223-01), seasonally adjusted"
    growth = {k: yoy(v) for k, v in wages.items()}
    ctx = ("This is what employers pay the average employee in a week, overtime included. It also moves when the mix of jobs or hours "
           "changes: in 2020 it jumped because many lower-paid jobs were lost, not because everyone got a raise.")
    ind("wages", g, "Wage growth", "Wages", growth["ca"], "M", "average",
        "How much average weekly earnings rose over the past year, each month. The dashed line is inflation: when wages are above it, pay is "
        "rising faster than prices.", ctx, src, 14100223, compare="inflation", compareLabel="Inflation")
    split("wages", "Province", by_province(growth), "M", "pts",
          "How much average weekly earnings rose over the past year in each province and territory.", src, good="up")
    ind("weeklyEarnings", g, "Average weekly earnings", "Weekly pay", wages["ca"], "M", "change",
        "What the average employee is paid a week before tax, overtime included, in the dollars of the day.",
        "Not adjusted for inflation. Part-time and full-time employees are both counted; people who work for themselves aren't.",
        src, 14100223, dp=0, suffix="", prefix="$")
    split("weeklyEarnings", "Province", by_province(wages), "M", "pct",
          "What the average employee is paid a week before tax in each province and territory. Change is on a year earlier.", src,
          dp=0, suffix="", prefix="$", good="up")

    def real(w, p):
        at = dict((d, v) for d, v in p)
        return [[d, ((1 + v / 100) / (1 + at[d] / 100) - 1) * 100] for d, v in w if d in at]
    ind("realWages", g, "Real wage growth", "Real wages", real(growth["ca"], cpi["ca"]), "M", "average",
        "How much average weekly earnings rose over the past year after taking out inflation. Above zero, pay buys more than a year ago; "
        "below zero, it buys less.",
        "Calculated here from Statistics Canada's average weekly earnings and Consumer Price Index. Over the long run real wages depend mostly "
        "on productivity.", src + "; Consumer Price Index (table 18-10-0004-01)", 14100223)
    split("realWages", "Province", by_province({k: real(growth[k], cpi[k]) for k in ALL}), "M", "pts",
          "Growth in average weekly earnings less inflation in each province. The territories use inflation in Whitehorse, Yellowknife and Iqaluit.",
          src + "; Consumer Price Index", good="up")
    names = [("Mining, quarrying, and oil and gas extraction", "Mining, oil and gas"), ("Utilities", "Utilities"),
             ("Construction", "Construction"), ("Manufacturing", "Manufacturing"), ("Wholesale trade", "Wholesale trade"),
             ("Retail trade", "Retail trade"), ("Transportation and warehousing", "Transportation and warehousing"),
             ("Information and cultural industries", "Information and culture"), ("Finance and insurance", "Finance and insurance"),
             ("Real estate and rental and leasing", "Real estate and rental"),
             ("Professional, scientific and technical services", "Professional, scientific and technical"),
             ("Administrative and support, waste management and remediation services", "Administrative and support"),
             ("Educational services", "Education"), ("Health care and social assistance", "Health care and social assistance"),
             ("Arts, entertainment and recreation", "Arts, entertainment and recreation"),
             ("Accommodation and food services", "Accommodation and food"),
             ("Other services (except public administration)", "Other services"), ("Public administration", "Public administration")]
    ind_ = c.get({n: ("Canada", pay, m) for m, n in names}, 290)
    split("wages", "Industry", [(n, yoy(v)) for n, v in ind_.items()], "M", "pts",
          "How much average weekly earnings rose over the past year in each industry, across Canada.", src, good="up", sort=True)

    mw = sources.minimum_wages(until)
    msrc = "Employment and Social Development Canada, general minimum wage rates (open.canada.ca)"
    mlink = ["Government of Canada", "https://open.canada.ca/data/en/dataset/" + sources.MIN_WAGE]
    ind("minimumWage", g, "Federal minimum wage", "Minimum wage", mw["ca"], "M", "change",
        "The lowest hourly rate for people in federally regulated jobs, such as banks, airlines and telecoms. It began on 29 December 2021.",
        "Most employees are covered by their province's or territory's minimum wage instead: see the breakdown. Before December 2021 "
        "federally regulated employers followed the provincial rate. The federal rate is adjusted for inflation every 1 April.",
        msrc, mlink, dp=2, suffix="", prefix="$")
    split("minimumWage", "Province", by_province(mw), "M", "pct",
          "The general minimum wage set by each province and territory, in dollars an hour. Some provinces have other rates for students or "
          "certain jobs, which aren't shown. Change is on a year earlier.", msrc, dp=2, suffix="", prefix="$", national=False, good="up")


# ---------------------------------------------------------------- interest rates

def policy_rate():
    """Every change to the target for the overnight rate since 2005, from the daily series."""
    old = Cube(10100139).one("Canada", "Target rate", latest=9000)
    new = valet("V39079")
    at = dict((d, v) for d, v in old)
    both = [(d, v, at[d]) for d, v in new if at.get(d)]
    check(len(both) > 3000 and all(a == b for _, a, b in both), f"policy rate: {len(both)} days in both sources agree")
    days = sorted({**{d: v for d, v in at.items() if v}, **dict((d, v) for d, v in new)}.items())
    start = [v for d, v in days if d <= "2005-01-04"][-1]
    points, moves, rate = [["2005-01-01", start]], [], start
    for d, v in days:
        if d > "2005-01-04" and v != rate:
            points.append([d, v])
            moves.append([d, round(v - rate, 2)])
            rate = v
    return points, moves, list(days[-1])


def rates():
    g = "Interest rates"
    f5 = [BOC, "https://www.bankofcanada.ca/rates/banking-and-financial-statistics/posted-interest-rates-offered-by-chartered-banks/"]
    ind("mortgage", g, "5-year mortgage rate", "Mortgage rate", month_average(valet("V80691335")), "M", "change",
        "The rate big banks post for a 5-year conventional mortgage, averaged over each month. Most borrowers are offered less than this.",
        "Fixed mortgage rates follow government bond yields more than the policy rate; variable rates follow the policy rate. The posted "
        "rate is what banks advertise, so watch its direction rather than its level.", BOC + ", posted interest rates offered by chartered banks (V80691335)", f5, dp=2)
    split("mortgage", "Loan type",
          [("5-year fixed, posted", month_average(valet("V80691335"))), ("3-year fixed, posted", month_average(valet("V80691334"))),
           ("1-year fixed, posted", month_average(valet("V80691333"))), ("Prime rate (variable loans are priced from it)", month_average(valet("V80691311")))],
          "M", "pts", "Rates big banks post for each kind of mortgage, averaged over each month. Borrowers often pay less.",
          BOC + ", posted interest rates offered by chartered banks", dp=2, good="down", national=False)

    m = Cube(10100006)
    def lending(*names):
        """The average rate over several kinds of loan, weighted by dollars."""
        got = m.get({(n, u): ("Canada", n, u) for n in names for u in ("Dollars", "Interest rate")}, 200)
        out = []
        for d, _ in got[(names[0], "Dollars")]:
            pair = [(dict(got[(n, "Dollars")]).get(d), dict(got[(n, "Interest rate")]).get(d)) for n in names]
            if all(a is not None and b is not None for a, b in pair):
                out.append([d, sum(a * b for a, b in pair) / sum(a for a, _ in pair)])
        return out
    msrc = SC + " and " + BOC + ", new and existing lending (table 10-10-0006-01)"
    ind("mortgagePaid", g, "Average mortgage rate paid", "Rate paid",
        lending("Total, outstanding balances, residential mortgages, insured", "Total, outstanding balances, residential mortgages, uninsured"),
        "M", "change", "The average interest rate on all existing home mortgages at chartered banks, what borrowers are actually paying (from July 2016).",
        "Most mortgages are renewed every few years, so this rises and falls more slowly than rates on new loans. Averaged here over insured and "
        "uninsured mortgages by the dollars owing.", msrc, 10100006, dp=2)
    split("mortgagePaid", "Mortgages",
          [("New mortgages, insured", lending("Total, funds advanced, residential mortgages, insured")),
           ("New mortgages, uninsured", lending("Total, funds advanced, residential mortgages, uninsured")),
           ("Existing mortgages, insured", lending("Total, outstanding balances, residential mortgages, insured")),
           ("Existing mortgages, uninsured", lending("Total, outstanding balances, residential mortgages, uninsured"))],
          "M", "pts", "The average rate on mortgages taken out each month and on those already held, at chartered banks. Mortgages with a small down "
          "payment must be insured.", msrc, dp=2, good="down", national=False)
    ind("bizLoanRate", g, "Prime rate", "Prime rate", month_average(valet("V80691311")), "M", "change",
        "The rate big banks use as the starting point for business loans, lines of credit and variable mortgages, averaged over each month.",
        "The prime rate moves with the Bank of Canada's policy rate, usually within days. Loans are priced above or below it depending on the borrower.",
        BOC + ", prime business rate (V80691311)", f5, dp=2)
    ind("bizLoanPaid", g, "Average business rate paid", "Business rate paid", lending("Total, outstanding balances, business loans"),
        "M", "change", "The average interest rate on all existing business loans at chartered banks (from July 2016).",
        "This covers loans to firms of every size, including other lenders, so small firms often pay more.", msrc, 10100006, dp=2)
    bonds = [p for p in Cube(10100139).one("Canada", "Government of Canada benchmark bond yields, 10 year", latest=9000) if p[1]]
    ind("bondYield", g, "10-year bond yield", "Bond yield", month_average(bonds), "M", "change",
        "What investors earn on a 10-year Government of Canada bond, averaged over each month: roughly what it costs the federal government to borrow.",
        "Bond yields follow what investors expect for inflation and the policy rate, and move closely with those in the United States. They also set the "
        "cost of fixed-rate mortgages.", SC + " and " + BOC + ", benchmark bond yields (table 10-10-0139-01)", 10100139, dp=2)


# ---------------------------------------------------------------- jobs

def jobs():
    g = "Jobs"
    c, t = Cube(14100287), Cube(14100292)

    def lfs(member, k=1.0):
        s = places(c, TEN, {}, member, "Total - Gender", "15 years and over", "Estimate", "Seasonally adjusted", latest=290)
        s.update(places(t, sorted(TERRITORIES), {}, member, "Total - Gender", "15 years and over", "Estimate", "Seasonally adjusted",
                        latest=290, national=None))
        return {a: scaled(v, k) for a, v in s.items()}

    def rows(s):
        return [(NAMES[k], s[k], k, None, "3-month average" if k in TERRITORIES else None) for k in ALL]
    src = SC + ", Labour Force Survey (table 14-10-0287-01), seasonally adjusted"
    psrc = SC + ", Labour Force Survey, seasonally adjusted (tables 14-10-0287-01 and 14-10-0292-01)"
    note = (" Seasonally adjusted. The survey is small in the territories, so theirs are three-month averages. Small provinces' "
            "figures jump around from month to month.")
    u = lfs("Unemployment rate")
    ind("unemployment", g, "Unemployment rate", "Unemployment", u["ca"], "M", "average",
        "Share of people in the labour force who don't have a job and are looking for one, each month (seasonally adjusted).",
        "Unemployment follows the wider economy, including interest rates, world events like the 2008 financial crisis and COVID, and population growth.",
        src, 14100287)
    split("unemployment", "Province", rows(u), "M", "pts", "The unemployment rate in each province and territory." + note, psrc, good="down")
    p = lfs("Participation rate")
    ind("participation", g, "Participation rate", "Participation", p["ca"], "M", "change",
        "Share of people aged 15 and over who are working or looking for work, each month.",
        "Participation is shaped by the age of the population, child care costs, health and how easy it is to find work. More people retiring "
        "pulls it down over time.", src, 14100287)
    split("participation", "Province", rows(p), "M", "pts", "The participation rate in each province and territory." + note, psrc, good="up")
    e = lfs("Employment")
    ind("employment", g, "People in work", "Employment", scaled(e["ca"], 1e-6), "M", "change",
        "Number of people with a job, in millions, each month (seasonally adjusted).",
        "Employment grows with the population as well as the economy, so it rises under most governments. Compare it with the unemployment rate and "
        "participation for the fuller picture.", src, 14100287, dp=2, suffix="M")
    split("employment", "Province", rows({k: scaled(v, 1e-3) for k, v in e.items()}), "M", "pct",
          "People with a job in each province and territory, in thousands. Change is on a year earlier." + note, psrc, suffix="k", good="up", national=False)

    r = Cube(14100077)
    r8 = places(r, TEN, {}, "R8 - plus discouraged searchers, waiting group, portion of involuntary part-timers", "Total - Gender", "15 years and over", latest=300)
    r8 = {k: rolling(v, 12, average=True) for k, v in r8.items()}
    rsrc = SC + ", supplementary unemployment rates (table 14-10-0077-01), 12-month average"
    ind("underemployment", g, "Wider unemployment rate", "Wider rate", r8["ca"], "M", "average",
        "Unemployment counted more widely (Statistics Canada's R8): it adds people who gave up looking, people waiting to start or return to a job, and part "
        "of those stuck in part-time work who want full-time.",
        "Always higher than the headline rate because it counts more people. Statistics Canada doesn't adjust it for the seasons, so this is the average "
        "of the past 12 months, worked out here.", rsrc, 14100077)
    split("underemployment", "Province", by_province(r8, TEN), "M", "pts",
          "The wider unemployment rate (R8) in each province, averaged over the past 12 months.", rsrc, good="down")

    v = places(Cube(14100432), ALL, {}, "Job vacancies", latest=290)
    vsrc = SC + ", Job Vacancy and Wage Survey (table 14-10-0432-01), adjusted for seasonality"
    ind("vacancies", g, "Job vacancies", "Vacancies", scaled(v["ca"], 1e-3), "M", "average",
        "Jobs employers are trying to fill, in thousands, each month (from April 2015; the survey stopped from April to September 2020).",
        "Vacancies rise when employers are hiring faster than they can find staff and fall early in downturns, often before unemployment rises.",
        vsrc, 14100432, dp=0, suffix="k")
    split("vacancies", "Province", by_province({k: scaled(x, 1e-3) for k, x in v.items()}), "M", "pct",
          "Jobs employers are trying to fill in each province and territory, in thousands. Change is on a year earlier.", vsrc, suffix="k", good="up", national=False)
    un = lfs("Unemployment")

    def per(k):
        at = dict((d, x) for d, x in v[k])
        return [[d, x / at[d]] for d, x in un[k] if at.get(d)]
    psrc2 = SC + ", Labour Force Survey and Job Vacancy and Wage Survey (tables 14-10-0287-01 and 14-10-0432-01)"
    ind("unemployedPerVacancy", g, "Unemployed people per vacancy", "Per vacancy", per("ca"), "M", "average",
        "How many unemployed people there are for each job vacancy (from April 2015). Lower means jobs are easier to find.",
        "This shows how tight the job market is more directly than the unemployment rate alone. Calculated here from Statistics Canada's unemployed people "
        "and job vacancies in the same month.", psrc2, 14100432, suffix="")
    split("unemployedPerVacancy", "Province", by_province({k: per(k) for k in TEN}, TEN), "M", "pct",
          "Unemployed people for each job vacancy in each province. Change is on a year earlier.", psrc2, suffix="", good="down")


# ---------------------------------------------------------------- growth

def growth(population):
    g = "Economic growth"
    c = Cube(36100104)
    real = ("Canada", "Chained (2017) dollars", "Seasonally adjusted at annual rates")
    nominal = ("Canada", "Current prices", "Seasonally adjusted at annual rates")
    want = {"gdp": "Gross domestic product at market prices", "home": "Household final consumption expenditure",
            "biz": "Non-residential structures, machinery and equipment", "x": "Exports of goods and services",
            "m": "Less: imports of goods and services"}
    r = c.get({k: real + (v,) for k, v in want.items()}, 100)
    n = c.get({k: nominal + (v,) for k, v in want.items()}, 100)
    src = SC + ", gross domestic product, expenditure-based (table 36-10-0104-01), chained 2017 dollars"
    a = Cube(36100222)
    prov = {k: places(a, ALL, {}, "Chained (2017) dollars", want[k], latest=24) for k in ("gdp", "home", "biz")}
    asrc = SC + ", provincial and territorial GDP, expenditure-based, annual (table 36-10-0222-01), chained 2017 dollars"
    ind("gdp", g, "Economic growth", "GDP growth", yoy(r["gdp"]), "Q", "average",
        "How much the economy grew over the past year (real GDP, after inflation), each quarter.",
        "GDP growth swings with world conditions, commodity prices, interest rates, trade and events like the 2008 financial crisis and COVID. Population "
        "growth adds to it, so also look at GDP per person.", src, 36100104)
    split("gdp", "Province", by_province({k: yoy(v) for k, v in prov["gdp"].items()}), "Y", "pts",
          "How much each province's and territory's economy grew each calendar year, after inflation. Provincial figures come out once a year. One mine or oil "
          "project opening or closing can swing a small economy.", asrc, good="up", canada=yoy(prov["gdp"]["ca"]))
    i = Cube(36100449)
    inds = [("Agriculture, forestry, fishing and hunting", "Farming, forestry and fishing"), ("Mining, quarrying, and oil and gas extraction", "Mining, oil and gas"),
            ("Utilities", "Utilities"), ("Construction", "Construction"), ("Manufacturing", "Manufacturing"), ("Wholesale trade", "Wholesale trade"),
            ("Retail trade", "Retail trade"), ("Transportation and warehousing", "Transportation and warehousing"),
            ("Information and cultural industries", "Information and culture"), ("Finance and insurance", "Finance and insurance"),
            ("Real estate and rental and leasing", "Real estate and rental"), ("Professional, scientific and technical services", "Professional, scientific and technical"),
            ("Administrative and support, waste management and remediation services", "Administrative and support"), ("Educational services", "Education"),
            ("Health care and social assistance", "Health care and social assistance"), ("Arts, entertainment and recreation", "Arts, entertainment and recreation"),
            ("Accommodation and food services", "Accommodation and food"), ("Other services (except public administration)", "Other services"),
            ("Public administration", "Public administration")]
    got = i.get({n_: ("Canada", "Seasonally adjusted at annual rates", "Chained (2017) dollars", m) for m, n_ in inds}, 100)
    split("gdp", "Industry", [(k, yoy(v)) for k, v in got.items()], "Q", "pts",
          "How much each industry's output grew over the past year, after inflation, across Canada.",
          SC + ", GDP at basic prices by industry (table 36-10-0449-01), chained 2017 dollars", good="up", sort=True)
    pc = Cube(36100706)
    prices = dict((d, v / dict(map(tuple, r["home"]))[d]) for d, v in n["home"])      # what households pay, 2017 = 1
    income = [[d, v / prices[d]] for d, v in pc.one("Canada", "Current prices", "Household disposable income per capita", latest=100)]
    ind("householdIncome", "Incomes", "Household income growth", "Household income", yoy(income), "Q", "average",
        "How much after-tax household income per person grew over the past year, after inflation (real disposable income per capita).",
        "It counts wages, business and investment income and government payments, less income tax and interest. The jump in 2020 came from COVID income support. Calculated here: Statistics Canada's "
        "income per person, adjusted by the prices of what households buy.", SC + ", per capita indicators (table 36-10-0706-01) and GDP, expenditure-based (table 36-10-0104-01)", 36100706)
    ind("gdpPerPerson", g, "Growth per person", "GDP per person", yoy(pc.one("Canada", "Chained (2017) dollars", "Gross domestic product per capita", latest=100)),
        "Q", "average", "How much the economy grew over the past year per person (real GDP per capita). Below zero, output per person shrank.",
        "When the population grows faster than the economy, GDP can rise while output per person falls. This shows growth in living standards more closely than "
        "total GDP.", SC + ", per capita indicators (table 36-10-0706-01), chained 2017 dollars", 36100706)

    def per_person(k):
        by = {}
        for d, v in population[k]:                 # 1 January is dated 31 December of the year before
            by.setdefault(int(d[:4]) + (1 if d[5:7] == "12" else 0), []).append(v)
        avg = {y: sum(v) / 4 for y, v in by.items() if len(v) == 4}
        return yoy([[d, v / avg[int(d[:4])]] for d, v in prov["gdp"][k] if int(d[:4]) in avg])
    split("gdpPerPerson", "Province", by_province({k: per_person(k) for k in ALL}), "Y", "pts",
          "How much each province's and territory's economy grew per person each calendar year, after inflation. Calculated here from Statistics Canada's "
          "provincial GDP and quarterly population estimates.", asrc + "; population estimates (table 17-10-0009-01)", good="up", canada=per_person("ca"))
    ind("householdSpending", g, "Household spending growth", "Household spending", yoy(r["home"]), "Q", "average",
        "How much households' spending grew over the past year, after inflation. It is more than half of the economy.",
        "Household spending slows when interest rates rise, real incomes fall or confidence drops, and grows with the number of people.", src, 36100104)
    split("householdSpending", "Province", by_province({k: yoy(v) for k, v in prov["home"].items()}), "Y", "pts",
          "How much households' spending grew in each province and territory each calendar year, after inflation.", asrc, good="up", canada=yoy(prov["home"]["ca"]))

    # Retail: the survey was rebuilt in 2017, so growth is worked out inside each table and never across the join.
    names = {}
    new = places(Cube(20100056), ALL, names, "Retail trade", "Total retail sales", "Seasonally adjusted", latest=150)
    old = places(Cube(20100008), ALL, names, "Retail trade", "Seasonally adjusted", latest=240)
    unadj = [k for k in ["ca"] + ALL if not new[k] or not old[k]]
    if unadj:                                        # the territories are only published unadjusted
        new.update({k: v for k, v in places(Cube(20100056), ALL, names, "Retail trade", "Total retail sales", "Unadjusted", latest=150).items() if k in unadj})
        old.update({k: v for k, v in places(Cube(20100008), ALL, names, "Retail trade", "Unadjusted", latest=240).items() if k in unadj})

    def sales(k):
        late = yoy(new[k])
        return [p for p in yoy(old[k]) if p[0] < late[0][0]] + late
    rsrc = SC + ", retail trade sales (table 20-10-0056-01; to 2017, table 20-10-0008-01)"
    ind("retail", g, "Retail sales growth", "Retail sales", sales("ca"), "M", "average",
        "How much more was spent in stores than a year earlier, each month, in the dollars of the day.",
        "Not adjusted for inflation, so rising prices push it up too. It covers goods bought from retailers, including cars and gasoline, but not services such as "
        "restaurants, rent or travel.", rsrc + ", seasonally adjusted", 20100056)
    split("retail", "Province", by_province({k: sales(k) for k in ALL}), "M", "pts",
          "How much more was spent in stores than a year earlier in each province and territory.", rsrc, good="up")
    ind("productivity", g, "Productivity growth", "Productivity", yoy(Cube(36100206).one("Canada", "Business sector", "Labour productivity", latest=100)), "Q", "average",
        "How much more businesses produced per hour worked than a year earlier.",
        "Productivity is what lets wages and living standards rise over time. It swung widely during COVID as lower-paid jobs disappeared and came back.",
        SC + ", labour productivity of the business sector (table 36-10-0206-01)", 36100206)

    b = "Business"
    ind("businessInvestment", b, "Business investment growth", "Investment", yoy(r["biz"]), "Q", "average",
        "How much businesses' spending on buildings, machinery and equipment grew over the past year, after inflation. Homes aren't counted.",
        "Business investment builds the economy's future capacity. It swings with oil and mining projects, interest rates, trade and confidence.", src, 36100104)
    split("businessInvestment", "Province", by_province({k: yoy(v) for k, v in prov["biz"].items()}), "Y", "pts",
          "How much business investment in buildings, machinery and equipment grew in each province and territory each calendar year, after inflation. Single projects "
          "can double or halve it in a small economy.", asrc, good="up", canada=yoy(prov["biz"]["ca"]))
    y = Cube(36100103).get({k: ("Canada", "Seasonally adjusted at annual rates", v) for k, v in
                            (("profit", "Net operating surplus: corporations"), ("gdp", "Gross domestic product at market prices"))}, 100)
    whole = dict((d, v) for d, v in y["gdp"])
    ind("profitShare", b, "Corporate profit share", "Profit share", [[d, v / whole[d] * 100] for d, v in y["profit"]], "Q", "change",
        "Corporations' operating profits (net operating surplus) as a share of the economy's output.",
        "The share rises when oil and other commodity prices are high and falls when they drop. Calculated here; profits are before income tax and after wear and tear on "
        "equipment.", SC + ", gross domestic product, income-based (table 36-10-0103-01)", 36100103)

    m = "Trade and the dollar"
    tot = [[d, (v / dict(map(tuple, r["x"]))[d]) / (dict(map(tuple, n["m"]))[d] / dict(map(tuple, r["m"]))[d]) * 100] for d, v in n["x"]]
    ind("termsOfTrade", m, "Terms of trade", "Terms of trade", tot, "Q", "change",
        "Export prices compared with import prices (2017 = 100). Higher means the same exports buy more imports.",
        "Oil and gas prices move it most. A higher figure raises national income without producing more. Calculated here from Statistics Canada's export and import values and volumes.",
        src, 36100104, suffix="")


# ---------------------------------------------------------------- housing

def housing():
    g = "Housing"
    h = {k: yoy(v) for k, v in places(Cube(18100205), TEN, {}, "Total (house and land)", latest=290).items()}
    hsrc = SC + ", New Housing Price Index (table 18-10-0205-01), change on the same month a year earlier"
    ind("newHomePrices", g, "New home prices", "New home prices", h["ca"], "M", "average",
        "How much builders' prices for new houses rose over the past year (house and land together).",
        "This covers new houses sold by builders, not condos or existing homes, whose prices have swung more. There is no free official series for the resale "
        "market, so it isn't shown.", hsrc, 18100205)
    split("newHomePrices", "Province", by_province(h, TEN), "M", "pts",
          "How much builders' prices for new houses rose over the past year in each province.", hsrc)
    ind("affordability", g, "Housing costs to income", "Housing costs", scaled(monthly_quarter(valet("INDINF_AFFORD_Q")), 100), "Q", "change",
        "Share of an average household's disposable income needed for mortgage payments and utilities on an average home, each quarter. Higher means less affordable.",
        "The Bank of Canada works this out from resale prices, mortgage rates and incomes. It describes buying at today's prices, not what existing owners pay.",
        BOC + ", housing affordability index", [BOC, "https://www.bankofcanada.ca/rates/indicators/capacity-and-inflation-pressures/real-estate-market-definitions/"])

    new = places(Cube(34100292), ALL, {}, "Total residential", "Types of work, total", "Number of dwelling-units created", "Seasonally adjusted, current", latest=140)
    old = places(Cube(34100066), ALL, {}, "Total residential", "Types of work, total", "Number of dwelling-units created", "Seasonally adjusted, current", latest=170)
    both = {k: [p for p in old[k] if p[0] < new[k][0][0]] + new[k] for k in new}
    over = [(v, dict(map(tuple, old["ca"])).get(d)) for d, v in new["ca"] if dict(map(tuple, old["ca"])).get(d)]
    gap = sum(a for a, _ in over) / sum(b for _, b in over) - 1
    check(abs(gap) < 0.03, f"building permits: the two tables differ by {gap * 100:.1f}% over {len(over)} shared months")
    psrc = SC + ", building permits (table 34-10-0292-01; to 2017, table 34-10-0066-01)"
    ind("approvals", g, "Home building permits", "Permits", scaled(rolling(both["ca"], 12), 1e-3), "M", "average",
        "New homes given a building permit over the past 12 months, in thousands (from the end of 2011). Conversions that add homes count too.",
        "Permits rise and fall with interest rates, building costs and demand. Municipalities issue them under provincial planning rules. A permit isn't a "
        "finished home, and some are never built.", psrc, 34100292, suffix="k")
    split("approvals", "Province", by_province({k: rolling(v, 12) for k, v in both.items()}), "M", "pct",
          "New homes given a building permit over the past 12 months in each province and territory. Change is on a year earlier.", psrc, dp=0, suffix=" homes", good="up", national=False)

    s = places(Cube(34100158), TEN, {}, latest=290)
    ssrc = "Canada Mortgage and Housing Corporation, housing starts, seasonally adjusted at annual rates (" + SC + " table 34-10-0158-01)"
    unit = 1.0 if s["ca"][-1][1] > 1000 else 1000.0
    starts = {k: scaled(rolling(v, 12, average=True), unit) for k, v in s.items()}
    ind("starts", g, "Homes started", "Starts", scaled(starts["ca"], 1e-3), "M", "average",
        "New homes on which building began over the past 12 months, in thousands.",
        "Starts follow permits by a few months and depend on interest rates, building costs, labour and demand. This is the average of the past 12 months' yearly rates, "
        "because single months jump around.", ssrc, 34100158, dp=0, suffix="k")
    split("starts", "Province", by_province(starts, TEN), "M", "pct",
          "New homes on which building began over the past 12 months in each province. Change is on a year earlier.", ssrc,
          dp=0, suffix=" homes", good="up", national=False)
    # Homes completed: Statistics Canada's copies of CMHC's completions stop in December 2022, so they aren't shown.
    d = Cube(38100238).one("Canada", "Credit market debt to disposable income", latest=100)
    ind("householdDebt", g, "Household debt to income", "Household debt", d, "Q", "change",
        "What households owe, mostly mortgages, as a share of a year's disposable income.",
        "Higher debt makes households more sensitive to interest rate rises. Most of it is backed by homes, whose value isn't counted here.",
        SC + ", household sector credit market summary (table 38-10-0238-01), seasonally adjusted", 38100238)
    ind("debtService", g, "Household debt payments", "Debt payments",
        Cube(11100065).one("Canada", "Seasonally adjusted at annual rates", "Debt service ratio", latest=100), "Q", "change",
        "Share of households' disposable income that goes to required debt payments, interest and principal together.",
        "It rises with interest rates and with how much households owe. It is an average over everyone, including people with no debt.",
        SC + ", debt service indicators of households (table 11-10-0065-01)", 11100065, dp=2)


def monthly_quarter(rows):
    """Bank of Canada quarterly figures (dated the first day of the quarter) dated at its end."""
    from .common import month_end
    return [[month_end(int(d[:4]), int(d[5:7]) + 2), v] for d, v in rows]


# ---------------------------------------------------------------- business

def business():
    g = "Business"
    o = sources.insolvencies()
    src = "Office of the Superintendent of Bankruptcy, insolvency statistics"
    link = ["Superintendent of Bankruptcy", sources.OSB_PAGE]
    note = " Counted by filings under the Bankruptcy and Insolvency Act, so a business that simply closes isn't included."
    ind("insolvencies", g, "Business insolvencies", "Insolvencies", rolling(o["ca"]["business"], 12), "M", "average",
        "Businesses that went bankrupt or made a formal deal with their creditors over the past 12 months.",
        "Insolvencies rise with interest rates, costs and falling demand. They dropped during COVID while support programs ran, then caught up." + note, src, link, dp=0, suffix="")
    split("insolvencies", "Province", by_province({k: rolling(o[k]["business"], 12) for k in ALL}), "M", "pct",
          "Business insolvencies over the past 12 months in each province and territory. Change is on a year earlier. Quebec files more than half of Canada's total.",
          src, dp=0, suffix="", good="down", national=False)
    by = sources.insolvencies_by_industry(o["ca"]["business"])
    short = {"Agriculture, Forestry, Fishing and Hunting": "Farming, forestry and fishing", "Mining and Oil and Gas Extraction": "Mining, oil and gas",
             "Administrative and Support, Waste Management and Remediation Services": "Administrative and support",
             "Other Services (except Public Administration)": "Other services", "Professional, Scientific and Technical Services": "Professional, scientific and technical",
             "Information and Cultural Industries": "Information and culture", "Real Estate and Rental and Leasing": "Real estate and rental",
             "Management of Companies and Enterprises": "Company management", "Educational Services": "Education",
             "Health Care and Social Assistance": "Health care and social assistance", "Accommodation and Food Services": "Accommodation and food",
             "Arts, Entertainment and Recreation": "Arts, entertainment and recreation"}
    split("insolvencies", "Industry", [(short.get(k, k[0] + k[1:].lower()), rolling(v, 12)) for k, v in by.items() if k != "Public Administration"], "M", "pct",
          "Business insolvencies over the past 12 months in each industry, across Canada. A few filings have no industry recorded. Change is on a year earlier.",
          src + ", by industry", dp=0, suffix="", good="down", sort=True, national=False)
    ind("consumerInsolvencies", g, "Consumer insolvencies", "Consumer insolvencies", scaled(rolling(o["ca"]["consumer"], 12), 1e-3), "M", "average",
        "People who went bankrupt or made a formal deal with their creditors over the past 12 months, in thousands.",
        "Most are now consumer proposals, where a person repays part of what they owe over time, rather than bankruptcies.", src, link, suffix="k")
    split("consumerInsolvencies", "Province", by_province({k: rolling(o[k]["consumer"], 12) for k in ALL}), "M", "pct",
          "Consumer insolvencies over the past 12 months in each province and territory. Change is on a year earlier.", src, dp=0, suffix="", good="down", national=False)
    e = places(Cube(18100204), TEN, {}, "Electric power selling price under 5000kw", latest=290)
    esrc = SC + ", Electric Power Selling Price Index (table 18-10-0204-01), change on the same month a year earlier"
    ind("bizElectricity", g, "Business electricity prices", "Business power", yoy(e["ca"]), "M", "average",
        "How much the price of electricity sold to small and mid-sized business customers (using under 5,000 kilowatts) rose over the past year.",
        "Provinces regulate most power prices, and large users pay market rates in some of them, so this can swing sharply.", esrc, 18100204)
    split("bizElectricity", "Province", by_province({k: yoy(e[k]) for k in TEN}, TEN), "M", "pts",
          "How much electricity prices for small and mid-sized business customers rose over the past year in each province.", esrc, good="down")


# ---------------------------------------------------------------- trade and the dollar

def money():
    g = "Trade and the dollar"
    fx = [BOC, "https://www.bankofcanada.ca/rates/exchange/"]

    def worth(new, old, k=1.0):
        """What one Canadian dollar buys: the Bank publishes the other way round."""
        a, b = monthly(valet(new)), monthly(valet(old))
        first = a[0][0]
        for d, v in b:
            if d == first:
                check(abs(dict(map(tuple, a))[d] / v - 1) < 0.02, f"exchange rate {new}: agrees with the older series in {d[:7]}")
        return [[d, k / v] for d, v in [p for p in b if p[0] < first] + a]
    ind("cad", g, "Canadian dollar", "Loonie", worth("FXMUSDCAD", "IEXM0101", 100), "M", "change",
        "What one Canadian dollar buys in US cents, averaged over each month.",
        "The dollar moves with oil prices, interest rates here and in the United States, trade and investors' mood. A lower dollar helps exporters and makes imports and "
        "travel abroad dearer.", BOC + ", monthly average exchange rates", fx, suffix="¢ US")
    ceer = monthly(valet("CEER_BROADNM"))
    split("cad", "Currency",
          [("Against Canada's main trading partners (index, 1999 = 100)", ceer, None, " index"),
           ("US dollar", worth("FXMUSDCAD", "IEXM0101"), None, " USD"), ("Euro", worth("FXMEURCAD", "EUROCAM01"), None, " EUR"),
           ("British pound", worth("FXMGBPCAD", "IEXM1201"), None, " GBP"), ("Chinese renminbi", worth("FXMCNYCAD", "IEXM2201"), None, " CNY"),
           ("Japanese yen", worth("FXMJPYCAD", "IEXM0701"), None, " JPY"), ("Mexican peso", worth("FXMMXNCAD", "IEXM2001"), None, " MXN"),
           ("Indian rupee", worth("FXMINRCAD", "IEXM3001"), None, " INR"), ("South Korean won", worth("FXMKRWCAD", "IEXM3101"), None, " KRW")],
          "M", "pct", "What one Canadian dollar buys in other currencies, averaged over each month. The first row measures it against 17 trading partners' currencies together "
          "(the Bank's effective exchange rate). Change is on a year earlier.", BOC + ", monthly average exchange rates and the Canadian Effective Exchange Rate index", dp=2,
          suffix="", good="up", national=False)
    b = Cube(36100018).one("Canada", "Balances, seasonally adjusted", "Goods and services", latest=100)
    ind("trade", g, "Trade balance", "Trade", scaled(b, 1e-9), "Q", "average",
        "Exports minus imports of goods and services each quarter, in billions of dollars. Above zero means Canada sold more than it bought.",
        "The balance swings mostly with the price of oil, and with cars, gold and demand in the United States, which buys most of Canada's exports.",
        SC + ", balance of international payments (table 36-10-0018-01), seasonally adjusted", 36100018, suffix="B", prefix="$")
    t = Cube(12100163)
    parts = [("Energy products", "Energy (oil, gas, coal, power)"), ("Motor vehicles and parts", "Motor vehicles and parts"), ("Consumer goods", "Consumer goods"),
             ("Metal and non-metallic mineral products", "Metals and mineral products (incl. gold)"), ("Metal ores and non-metallic minerals", "Metal ores and minerals"),
             ("Farm, fishing and intermediate food products", "Farm, fishing and food ingredients"),
             ("Basic and industrial chemical, plastic and rubber products", "Chemicals, plastics and rubber"),
             ("Forestry products and building and packaging materials", "Forestry, building and packaging"),
             ("Industrial machinery, equipment and parts", "Industrial machinery"), ("Electronic and electrical equipment and parts", "Electronics and electrical"),
             ("Aircraft and other transportation equipment and parts", "Aircraft and other transport")]
    tsrc = SC + ", international merchandise trade by commodity (table 12-10-0163-01), balance of payments basis, seasonally adjusted"
    for label, member, verb in (("Exports", "Export", "sold abroad"), ("Imports", "Import", "bought from abroad")):
        got = t.get({n: ("Canada", member, "Balance of payments", "Seasonally adjusted", m) for m, n in [("Total of all merchandise", "all")] + parts}, 290)
        q = {n: scaled(quarters(v), 1e-9) for n, v in got.items()}
        last = q["all"][-1][0]
        part = sum(dict(map(tuple, v))[last] for n, v in q.items() if n != "all")
        check(0.9 < part / q["all"][-1][1] <= 1.001, f"{label.lower()} by type: 11 groups cover {part / q['all'][-1][1] * 100:.1f}% of goods in {last}")
        split("trade", label, [(n, v) for n, v in q.items() if n != "all"], "Q", "pct",
              f"Goods Canada {verb} each quarter, by type, in billions of dollars. Services aren't included. Change is on a year earlier.", tsrc, suffix="B", prefix="$",
              national=False, sort=True)
    ind("commodityPrices", g, "Commodity prices", "Commodities", monthly(valet("M.BCPI")), "M", "change",
        "An index of prices for the raw materials Canada produces, such as oil, gas, metals, lumber and crops, in US dollars (January 1972 = 100).",
        "Commodity prices drive export income, company profits and government revenue, most of all in Alberta, Saskatchewan and Newfoundland and Labrador. Higher prices also tend "
        "to lift the Canadian dollar.", BOC + ", commodity price index (monthly)", [BOC, "https://www.bankofcanada.ca/rates/price-indexes/bcpi/"], dp=0, suffix="")


# ---------------------------------------------------------------- population

def people():
    g = "Population"
    pop = places(Cube(17100009), ALL, {}, latest=100)
    psrc = SC + ", quarterly population estimates (table 17-10-0009-01)"
    c = Cube(17100040)
    parts = {n: places(c, ALL, {}, n, latest=100) for n in ("Immigrants", "Net emigration", "Net non-permanent residents")}
    msrc = SC + ", components of international migration (table 17-10-0040-01)"
    mig = {}
    for k in ["ca"] + ALL:
        out, npr = dict(map(tuple, parts["Net emigration"][k])), dict(map(tuple, parts["Net non-permanent residents"][k]))
        mig[k] = rolling([[d, v - out[d] + npr[d]] for d, v in parts["Immigrants"][k] if d in out and d in npr], 4)
    im = {k: rolling(v, 4) for k, v in parts["Immigrants"].items()}
    ind("migration", g, "Net international migration", "Migration", scaled(mig["ca"], 1e-3), "Q", "average",
        "How many more people moved to Canada than left over the past four quarters, in thousands. It counts permanent immigrants and the change in temporary residents.",
        "The federal government sets how many permanent and temporary residents it aims to admit. Study and work permits, world events and the economy move the total from year to "
        "year.", msrc, 17100040, dp=0, suffix="k")
    split("migration", "Province", by_province(mig), "Q", "abs",
          "Net international migration to each province and territory over the past four quarters. People moving between provinces aren't counted. Change is on a year earlier.",
          msrc, dp=0, suffix="", national=False)
    ind("immigration", g, "Permanent immigration", "Immigration", scaled(im["ca"], 1e-3), "Q", "average",
        "People who became permanent residents over the past four quarters, in thousands.",
        "Many already lived in Canada as students or workers. The federal government sets targets each year; Quebec chooses many of its own immigrants under an agreement.", msrc, 17100040, dp=0, suffix="k")
    split("immigration", "Province", by_province(im), "Q", "abs",
          "People who became permanent residents over the past four quarters, by the province or territory they settled in. Change is on a year earlier.", msrc, dp=0, suffix="", national=False)
    n = places(Cube(17100121), ALL, {}, "Total, non-permanent residents", latest=60)

    def share(k):
        at = dict(map(tuple, pop[k]))
        return [[d, v / at[d] * 100] for d, v in n[k]]
    nsrc = SC + ", non-permanent residents by type (table 17-10-0121-01) and population estimates (table 17-10-0009-01)"
    ind("nonPermanent", g, "Temporary residents", "Temporary residents", share("ca"), "Q", "change",
        "Non-permanent residents (people on work or study permits, and asylum claimants and protected persons) as a share of the population, each quarter from mid-2021.",
        "In 2024 the federal government set out to bring the share down to 5%. Statistics Canada estimates the number of people living here, so it differs from counts of permits issued.",
        nsrc, 17100121)
    split("nonPermanent", "Province", by_province({k: share(k) for k in ALL}), "Q", "pts",
          "Non-permanent residents as a share of the population in each province and territory.", nsrc)
    grow = {k: yoy(v) for k, v in pop.items()}
    ind("populationGrowth", g, "Population growth", "Population growth", grow["ca"], "Q", "average",
        "How much Canada's population grew over the past year (births minus deaths, plus net international migration).",
        "Migration makes up nearly all of the growth and swings the most: borders closed in 2020, then arrivals climbed quickly.", psrc, 17100009)
    split("populationGrowth", "Province", by_province(grow), "Q", "pts",
          "How much each province's and territory's population grew over the past year. This includes people moving between provinces.", psrc)
    return pop


# ---------------------------------------------------------------- crime

def crime():
    g = "Crime and safety"
    c = Cube(35100177)
    rate = "Rate per 100,000 population"
    src = SC + ", Uniform Crime Reporting Survey (table 35-10-0177-01)"
    h = places(Cube(35100068), ALL, {}, "Homicide rates per 100,000 population", latest=25)
    hsrc = SC + ", Homicide Survey (table 35-10-0068-01)"
    ind("homicide", g, "Homicide rate", "Homicide", h["ca"], "Y", "average",
        "Victims of homicide (murder, manslaughter and infanticide) per 100,000 people, each calendar year.",
        "Homicide is rare, so a few events can move the rate. Provinces and municipalities run most police forces and the federal government writes the criminal law.", hsrc, 35100068, dp=2, suffix=" per 100k")
    split("homicide", "Province", by_province(h), "Y", "abs",
          "Victims of homicide per 100,000 people, each calendar year. In the territories and the smallest provinces one or two deaths change the rate a lot. Change is on a year earlier.", hsrc, dp=2,
          suffix=" per 100k", good="down")

    def add(*members):
        got = [places(c, ALL, {}, m, rate, latest=25) for m in members]
        out = {}
        for k in ["ca"] + ALL:
            series = [dict(map(tuple, s[k])) for s in got]
            out[k] = [[d, sum(s[d] for s in series)] for d in sorted(series[0]) if all(d in s for s in series)]
        return out
    for id, title, chip, members, sub, ctx in (
        ("assault", "Assault rate", "Assault", ("Assault, level 1", "Assault, level 2, weapon or bodily harm", "Assault, level 3, aggravated"),
         "Assaults (levels 1 to 3) recorded by police per 100,000 people, each calendar year.",
         "Most are level 1, the least serious kind. The three levels are added together here. Sexual assaults and assaults on police officers are counted separately."),
        ("sexualAssault", "Sexual assault rate", "Sexual assault", ("Sexual assault, level 1", "Sexual assault, level 2, weapon or bodily harm", "Sexual assault, level 3, aggravated"),
         "Sexual assaults (levels 1 to 3) recorded by police per 100,000 people, each calendar year.",
         "Many sexual assaults are never reported. Recorded rates rose from about 2017 as more people came forward and police changed how they classify cases, so a higher figure doesn't "
         "simply mean more assaults."),
        ("carTheft", "Car theft", "Car theft", ("Total theft of motor vehicle",),
         "Motor vehicle thefts recorded by police per 100,000 people, each calendar year.",
         "Car theft fell for years as engine immobilizers became standard. Police, border officers, insurers and car makers all affect it."),
        ("breakIns", "Break-ins", "Break-ins", ("Total breaking and entering",),
         "Break-ins to homes, businesses and other buildings recorded by police per 100,000 people, each calendar year.",
         "People don't always report small ones, and insurance rules affect whether they do.")):
        s = add(*members)
        ind(id, g, title, chip, s["ca"], "Y", "average", sub, ctx + POLICE_NOTE, src, 35100177, dp=0, suffix=" per 100k")
        split(id, "Province", by_province(s), "Y", "pct", sub + " Change is on a year earlier." + POLICE_NOTE, src, dp=0, suffix=" per 100k", good="down")
    i = places(Cube(35100026), ALL, {}, "Crime severity index", latest=25)
    isrc = SC + ", Crime Severity Index (table 35-10-0026-01)"
    ind("crimeSeverity", g, "Crime Severity Index", "Crime severity", i["ca"], "Y", "average",
        "All police-reported crime in one figure, with serious crimes counting for more (2006 = 100).",
        "Weights come from the sentences courts hand down, so one homicide counts for far more than one theft." + POLICE_NOTE, isrc, 35100026, suffix="")
    split("crimeSeverity", "Province", by_province(i), "Y", "pct",
          "The Crime Severity Index in each province and territory. 100 is all of Canada in 2006. Change is on a year earlier.", isrc, suffix="", good="down")
    p = Cube(35100076)
    r = places(p, ALL, {}, "Police officers per 100,000 population", latest=25)
    n = places(p, ALL, {}, "Total number of police officers", latest=25)
    ps = SC + ", Police Administration Survey (table 35-10-0076-01)"
    ctx = ("Municipal, provincial and RCMP officers are all counted. Provinces and municipalities pay for most policing, including where the RCMP works under contract. More police "
           "doesn't by itself mean less crime, and less crime doesn't mean more police.")
    ind("police", g, "Police officers per person", "Police", r["ca"], "Y", "average", "Police officers per 100,000 people, each year.", ctx, ps, 35100076, dp=0, suffix=" per 100k")
    split("police", "Province", by_province(r), "Y", "pct", "Police officers per 100,000 people in each province and territory. The territories cover huge areas with few people, "
          "so their figures are high. Change is on a year earlier.", ps, dp=0, suffix=" per 100k")
    ind("policeOfficers", g, "Police officers", "Police officers", scaled(n["ca"], 1e-3), "Y", "average", "All police officers, in thousands, each year.", ctx, ps, 35100076, suffix="k")
    split("policeOfficers", "Province", by_province(n), "Y", "pct", "Police officers in each province and territory. Change is on a year earlier.", ps, dp=0, suffix="", national=False)


# ---------------------------------------------------------------- government finances

def finances():
    g = "Government finances"
    f = sources.federal_accounts()
    src = "Department of Finance Canada, Fiscal Reference Tables (November 2026)"
    link = ["Department of Finance Canada", sources.FRT_PAGE]
    common = dict(source=src, link=link, suffix="% of GDP", extraLabel="$B")
    ind("budget", g, "Budget balance", "Budget", f["budget"], "FY", "average",
        "The federal government's budgetary balance each fiscal year (to 31 March), as a share of the economy. Above zero is a surplus, below is a deficit.",
        "Budgets swing with the economy as well as government decisions: revenue falls and spending rises in downturns, as in 2008 to 2010 and during COVID." + FY_NOTE, style="bars", **common)
    ind("debt", g, "Federal debt", "Federal debt", f["debt"], "FY", "change",
        "Federal debt at the end of each fiscal year (the accumulated deficit: everything owed, less everything owned), as a share of the economy.",
        "Debt builds up when budgets are in deficit and is measured against the size of the economy. Earlier deficits, interest rates and economic growth all affect it. Some reports use net debt, "
        "which leaves out buildings and equipment and is higher." + FY_NOTE, style="bars", **common)
    ind("spending", g, "Government spending", "Spending", f["spending"], "FY", "change",
        "The federal government's total expenses each fiscal year, interest included, as a share of the economy.",
        "Spending rises in downturns as support payments grow, and with long-term costs such as Old Age Security, health transfers, defence and interest on debt." + FY_NOTE, **common)
    ind("tax", g, "Tax revenue", "Tax revenue", f["tax"], "FY", "change",
        "Tax the federal government collected each fiscal year (mostly personal and corporate income tax and GST), as a share of the economy. Employment Insurance premiums aren't counted.",
        "Tax revenue rises when wages, profits and prices are high, and falls in downturns and with tax cuts." + FY_NOTE, **common)
    p, interim = sources.provincial_accounts()
    psrc = "Department of Finance Canada, Fiscal Reference Tables (November 2026), from each government's public accounts"
    late = " " + " and ".join(NAMES[c] for c in interim) + "'s latest year is an interim figure." if interim else ""
    limits = (" Provinces don't all count the same bodies (some include hospitals and school boards, some don't) and several have changed how they count, so compare a province with itself over time "
              "rather than with others.") + late
    split("budget", "Province", by_province(p["budget"]), "FY", "abs",
          "Each provincial and territorial government's surplus or deficit for the fiscal year to 31 March, in billions of dollars. Quebec's is before money set aside in its Generations Fund, "
          "so its own reported balance is lower." + limits, psrc, dp=2, suffix="B", prefix="$", good="up", national=False)
    split("debt", "Province", by_province(p["debt"]), "FY", "abs",
          "Each provincial and territorial government's net debt at 31 March, in billions of dollars: what it owes less its financial assets. Below zero means it held more than it owed." + limits,
          psrc, dp=2, suffix="B", prefix="$", good="down", national=False)
    split("spending", "Province", by_province(p["spending"]), "FY", "pct",
          "Each provincial and territorial government's total spending for the fiscal year to 31 March, interest included, in billions of dollars, not adjusted for inflation. Change is on a year earlier." + limits,
          psrc, dp=2, suffix="B", prefix="$", national=False)
    return f
