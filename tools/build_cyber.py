#!/usr/bin/env python3
"""Cyber security: the latest alerts and advisories, and yearly figures on cybercrime and fraud.

  * Alerts and advisories: the Canadian Centre for Cyber Security's list (the data behind
    https://www.cyber.gc.ca/en/alerts-advisories) and its Atom feed, used to check the list is current
  * Police-reported cybercrime: Statistics Canada tables 35-10-0001 and 35-10-0002
  * Businesses affected by cyber security incidents: Statistics Canada table 22-10-0076
  * Reported fraud losses: the Canadian Anti-Fraud Centre's open reporting data (CKAN dataset on open.canada.ca) for
    complete years, and the Centre's own summary page for the latest year

    python3 -I tools/build_cyber.py            everything
    python3 -I tools/build_cyber.py --alerts   alerts and advisories only (small enough to run often)

Writes CanVotes/Resources/Data/cyber.json. A part that cannot be fetched or fails a check keeps what the file already
had, and the exit code is 1. "updated" for the alerts moves only when the list itself changes.
"""
import collections
import csv
import datetime
import html
import io
import json
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "CanVotes" / "Resources" / "Data" / "cyber.json"
RAW = ROOT / "data-raw" / "cyber"
UA = {"User-Agent": "CanVotes-data/1.0"}
BASE = "https://www.cyber.gc.ca"
LIST = BASE + "/api/cccs/threats/v1/get?content_type=cccs_threat&lang=en"
FEED = BASE + "/api/cccs/atom/v1/get?feed=alerts_advisories&lang=en"
STATCAN = "https://www150.statcan.gc.ca/n1/tbl/csv/{}-eng.zip"
FRAUD = "https://open.canada.ca/data/api/action/package_show?id=6a09c998-cddb-4a22-beff-4dca67ab892f"
FRAUD_PAGE = "https://antifraudcentre-centreantifraude.ca/features-vedette/2026/02/top-fraud-2025-fraudes-plus-courantes-eng.htm"
FRAUD_YEAR, FRAUD_LOSS = 2025, 704          # that page: "over 112,000 fraud reports involving more than $704 million"
KEEP = {"alert": 40, "advisory": 60}
KINDS = {"397": "alert", "396": "advisory", "398": "advisory"}      # 398 is an advisory about control systems
PATH = re.compile(r"/en/alerts-advisories/[a-z0-9-]+")


def need(ok, message):
    if not ok:
        raise ValueError(message)
    print("ok    " + message)


def fetch(url, name, hours):
    path = RAW / name
    if path.exists() and time.time() - path.stat().st_mtime < hours * 3600:
        return path.read_bytes()
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        body = r.read()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    time.sleep(1)
    return body


# ---- Alerts and advisories -------------------------------------------------------------------------------------------

def tidy(title, serial):
    """The title without its serial number, which the app shows separately."""
    title = " ".join(html.unescape(title).split())
    short = re.sub(r"^AL\d\d-\d+\s*[-–—:]\s*", "", title)
    short = re.sub(r"\s*[-–—]?\s*\(A[LV]\d\d-\d+\)\s*$", "", short)
    return short or title


def parse_list(raw, limits=None):
    """Newest first. Only a relative path on cyber.gc.ca is stored, never a link from the data."""
    found = {}
    for x in json.loads(raw)["response"]:
        kind = KINDS.get(str(x.get("alert_type")))
        path = str(x.get("url") or "")
        if kind is None or x.get("moderation_state") != "published" or not PATH.fullmatch(path) or not x.get("title"):
            continue
        made = datetime.datetime.strptime(x["date_created"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        serial = str(x.get("serial_number") or "")
        found[path] = (made, {"kind": kind, "serial": serial if re.fullmatch(r"A[LV]\d\d-\d+", serial) else "",
                              "title": tidy(x["title"], serial), "path": path,
                              "date": made.astimezone(ZoneInfo("America/Toronto")).date().isoformat()})
    out, count = [], collections.Counter()
    for _, item in sorted(found.values(), key=lambda v: (v[0], v[1]["path"]), reverse=True):
        count[item["kind"]] += 1
        if count[item["kind"]] <= (limits or KEEP)[item["kind"]]:
            out.append(item)
    return out


def parse_feed(raw):
    text = raw.decode("utf-8")
    return re.search(r"<updated>([^<]+)</updated>", text)[1], re.findall(r"<entry><id>https://(?:www\.)?cyber\.gc\.ca(/en/alerts-advisories/[a-z0-9-]+)</id>", text)


def refresh_alerts(doc, get=fetch, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    items = parse_list(get(LIST, "threats.json", 0.5))
    _, feed = parse_feed(get(FEED, "feed.xml", 0.5))
    need(sum(i["kind"] == "alert" for i in items) >= 10 and sum(i["kind"] == "advisory" for i in items) >= 30,
         f"{len(items)} alerts and advisories read, newest {items[0]['date']}")
    known = {i["path"] for i in items}
    need(feed and sum(p in known for p in feed[:20]) >= min(18, len(feed)), "the newest entries in the Cyber Centre's feed are in the list")
    if doc.get("bulletins", {}).get("items") != items:
        doc["bulletins"] = {"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "items": items}


# ---- Yearly figures --------------------------------------------------------------------------------------------------

def table(raw, name):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return list(csv.DictReader(io.TextIOWrapper(z.open(name + ".csv"), encoding="utf-8-sig", newline="")))


def points(rows, scale=1):
    return [{"year": int(r["REF_DATE"]), "value": float(r["VALUE"]) * scale} for r in sorted(rows, key=lambda r: r["REF_DATE"]) if r["VALUE"]]


def police():
    a = table(fetch(STATCAN.format("35100001"), "35100001.zip", 24 * 7), "35100001")
    b = table(fetch(STATCAN.format("35100002"), "35100002.zip", 24 * 7), "35100002")
    total = points([r for r in a if r["Cyber-related violation"] == "Total, all violations"])
    fraud = points([r for r in a if r["Cyber-related violation"] == "Fraud"])
    same = points([r for r in b if r["GEO"] == "Total police-reported cybercrime" and r["Statistics"] == "Number of cybercrime incidents"])
    need(total == same, "Statistics Canada tables 35-10-0001 and 35-10-0002 give the same national totals")
    years = [p["year"] for p in total]
    need(years == list(range(2014, years[-1] + 1)) and years[-1] >= 2025 and len(fraud) == len(total), f"police-reported cybercrime covers {years[0]} to {years[-1]}")
    need(all(f["value"] < t["value"] for f, t in zip(fraud, total)) and 10_000 < total[-1]["value"] < 500_000,
         f"{years[-1]}: {total[-1]['value']:,.0f} incidents, {fraud[-1]['value']:,.0f} of them fraud")
    return total, fraud


def businesses():
    rows = table(fetch(STATCAN.format("22100076"), "22100076.zip", 24 * 7), "22100076")
    everyone = [r for r in rows if r["Cyber security incidents"] == "Business was impacted by cyber security incidents"
                and r["North American Industry Classification System (NAICS)"] == "Private sector"]
    sizes = {"all": "Total, all enterprises", "small": "Small size enterprises", "medium": "Medium size enterprises", "large": "Large size enterprises"}
    out = {k: points([r for r in everyone if r["Size of enterprise"] == v]) for k, v in sizes.items()}
    for k, series in out.items():
        need([p["year"] for p in series] == [2017, 2019, 2021, 2023, 2025] and all(0 < p["value"] < 100 for p in series), f"businesses affected ({k}): {[p['value'] for p in series]}")
    latest = {k: round(s[-1]["value"]) for k, s in out.items()}
    # The Daily, 21 October 2026: 16% overall, 15% small, 21% medium, 25% large.
    need(latest == {"all": 16, "small": 15, "medium": 21, "large": 25}, f"2025 shares {latest} match The Daily")
    return out


def losses():
    package = json.loads(fetch(FRAUD, "fraud_package.json", 24))["result"]
    url = next(r["url"] for r in package["resources"] if r["format"] == "CSV")
    raw = fetch(url, "fraud_reports.csv", 24 * 30)
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    head = next(rows)
    day, loss = next(i for i, h in enumerate(head) if h.startswith("Date Received")), next(i for i, h in enumerate(head) if h.startswith("Dollar Loss"))
    total, newest = collections.Counter(), ""
    for r in rows:
        total[int(r[day][:4])] += float(re.sub(r"[^0-9.]", "", r[loss]) or 0)
        newest = max(newest, r[day])
    complete = [y for y in sorted(total) if f"{y}-12-25" <= newest]
    # Published by the Centre: about $383 million (2021), $530.4 million (2022), $643,716,736 (2024).
    for year, published in ((2021, 383e6), (2022, 530.4e6), (2024, 643_716_736)):
        need(abs(total[year] / published - 1) < 0.02, f"fraud losses {year}: ${total[year]:,.0f} against ${published:,.0f} in the Centre's annual report (within 2%)")
    need(complete[:4] == [2021, 2022, 2023, 2024], f"open fraud data runs to {newest}; complete years {complete}")
    out = [{"year": y, "value": round(total[y] / 1e6, 1)} for y in complete]
    if FRAUD_YEAR not in complete:
        page = html.unescape(re.sub(r"<[^>]+>", " ", fetch(FRAUD_PAGE, "fraud_page.html", 24 * 7).decode("utf-8", "replace")))
        need(re.search(r"In 2025, .{0,80}received over 112,000 fraud reports involving more than \$704 million", " ".join(page.split())),
             "the Centre's 2025 summary still gives more than $704 million")
        out.append({"year": FRAUD_YEAR, "value": FRAUD_LOSS, "prefix": "Over "})
    return out


def refresh_figures(doc):
    total, fraud = police()
    size = businesses()
    stat = "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid="
    series = [
        {"id": "police", "title": "Police-reported cybercrime", "caption": "Incidents reported by police", "unit": "count", "points": total,
         "note": "Crimes known to police where a computer or the internet was the target or the tool. Many incidents are never reported. "
                 "Coverage varies by year and some police services are not included.",
         "source": "Statistics Canada, table 35-10-0001", "url": stat + "3510000101"},
        {"id": "fraud", "title": "Cyber-related fraud", "caption": "Fraud incidents reported by police", "unit": "count", "points": fraud,
         "note": "The part of police-reported cybercrime recorded as fraud. Identity theft and identity fraud are counted separately.",
         "source": "Statistics Canada, table 35-10-0001", "url": stat + "3510000101"},
        {"id": "losses", "title": "Reported fraud losses", "caption": "Losses reported to the Canadian Anti-Fraud Centre", "unit": "millions", "points": losses(),
         "note": "All kinds of fraud, not only online. Counts reports the Centre has processed, and figures can change as more are processed. "
                 "The Centre estimates that 5% to 10% of fraud is reported.",
         "source": "Canadian Anti-Fraud Centre", "url": "https://antifraudcentre-centreantifraude.ca/index-eng.htm"},
        {"id": "business", "title": "Businesses affected", "caption": "Businesses affected by a cyber security incident", "unit": "percent",
         "points": size["all"], "sizes": [{"name": n, "points": size[k]} for n, k in (("Small (10 to 49 employees)", "small"), ("Medium (50 to 249)", "medium"), ("Large (250 or more)", "large"))],
         "note": "A survey of businesses with 10 or more employees, run every two years. Counts only incidents that had an effect on the business.",
         "source": "Statistics Canada, table 22-10-0076", "url": stat + "2210007601"},
    ]
    doc["series"] = series


def main():
    doc = json.loads(SNAPSHOT.read_text("utf-8")) if SNAPSHOT.exists() else {}
    before, failed = json.dumps(doc, sort_keys=True), False
    jobs = [("alerts", refresh_alerts)] + ([] if "--alerts" in sys.argv else [("figures", refresh_figures)])
    for name, job in jobs:
        try:
            job(doc)
        except Exception as error:                       # keep the saved part, report, carry on with the other
            failed = True
            print(f"FAIL  {name} not updated: {type(error).__name__}: {error}")
    if not doc.get("bulletins") or not doc.get("series"):
        print("FAIL  nothing written: the file would be incomplete")
        return 1
    if json.dumps(doc, sort_keys=True) != before:
        SNAPSHOT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), "utf-8")
        print(f"Wrote {SNAPSHOT.relative_to(ROOT)} ({SNAPSHOT.stat().st_size:,} bytes)")
    else:
        print("No change")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
