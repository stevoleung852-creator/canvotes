#!/usr/bin/env python3
"""When each chamber is due to sit, for the Live Now section of Watch: the calendars the chambers publish themselves.

- House of Commons, British Columbia and New Brunswick publish calendars as web pages, read here.
- The Senate, Alberta, Saskatchewan, Manitoba, Newfoundland and Labrador, the Northwest Territories and Nunavut publish
  PDFs, and Quebec a page of rules. Their days were read by eye into tools/sittings.json. This script downloads each PDF
  again and stops if it is no longer the one that was read. Manitoba's is the exception: its site bars AI tools, so nothing
  is downloaded, and a person has to check its days against the sessional calendar on the legislature's site. The
  Northwest Territories' site refuses GitHub's servers, so its PDF is only checked when this runs on a Mac.
- Ontario, Prince Edward Island and Yukon refuse automated requests, and Nova Scotia publishes no list of sitting days,
  so the app shows no schedule for those four.

    python3 -I tools/build_sittings.py             # uses files already in data-raw/watch/cal
    python3 -I tools/build_sittings.py --refresh   # downloads every calendar again

Writes CanVotes/Resources/Data/sittings.json. A calendar that can't be read, or whose PDF has changed, keeps the days it had
and the exit code is 1. If a check of the days themselves fails, nothing is written.
"""
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CAL = ROOT / "data-raw" / "watch" / "cal"
HAND = ROOT / "tools" / "sittings.json"
OUT = ROOT / "CanVotes" / "Resources" / "Data" / "sittings.json"
COMMONS = OUT.parent / "commons.json"
AGENT = "CanVotes-data/1.0"
HOUSE = "https://www.ourcommons.ca/en/sitting-calendar/{}"
BC = "https://www.leg.bc.ca/parliamentary-business/parliamentary-calendar"
NB = "https://www.legnb.ca/en/calendar"
REFRESH = "--refresh" in sys.argv


def fetch(url, name):
    path = CAL / name
    if REFRESH or not path.exists():
        CAL.mkdir(parents=True, exist_ok=True)
        time.sleep(1.2)
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as r:
            body = r.read()
        if len(body) < 2000:
            raise ValueError(f"{url} returned only {len(body)} bytes")
        path.write_bytes(body)
    return path.read_bytes()


def spread(months):
    """{"2027-02": "2-4, 9"} -> ["2027-02-02", ...]"""
    days = []
    for month, text in months.items():
        year, m = map(int, month.split("-"))
        for part in text.split(","):
            a, _, b = part.strip().partition("-")
            days += [dt.date(year, m, d) for d in range(int(a), int(b or a) + 1)]
    return [d.isoformat() for d in days]


def between(first, last):
    d, end = dt.date.fromisoformat(first), dt.date.fromisoformat(last)
    while d <= end:
        yield d
        d += dt.timedelta(days=1)


def by_rules(entry):
    skip = {d for a, b in entry["except"] for d in between(a, b)}
    return [d.isoformat() for r in entry["rules"] for d in between(r["from"], r["to"])
            if d.isoweekday() in r["weekdays"] and d not in skip]


def house():
    days = []
    for year in (2026, 2027):
        page = fetch(HOUSE.format(year), f"house-{year}.html").decode("utf-8", "replace")
        found = re.findall(r'class="(\d{4}-\d\d-\d\d)\s+chamber-meeting', page)
        stated = re.search(r"Sitting days\s*\((\d+) in total\)", re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page))))
        print(f"House of Commons {year}: {len(found)} days; the page says {stated and stated[1]}")
        if not found or any(not d.startswith(str(year)) for d in found):
            raise ValueError(f"House of Commons {year}: calendar not understood")
        if stated and int(stated[1]) != len(found):
            raise ValueError(f"House of Commons {year}: the page says {stated[1]} days, found {len(found)}")
        days += found
    return {"place": "federal", "chamber": "house", "calendar": "House of Commons sitting calendar", "page": HOUSE.format(2027),
            "from": "2026-01-01", "to": "2027-12-31", "days": days}


def british_columbia():
    page = fetch(BC, "bc.html").decode("utf-8", "replace")
    settings = json.loads(re.search(r'data-drupal-selector="drupal-settings-json">(.*?)</script>', page, re.S)[1])["fullCalendarView"]
    views = settings if isinstance(settings, list) else list(settings.values())
    days, holidays = set(), set()
    for event in json.loads(views[0]["calendar_options"])["events"]:
        title = event["title"].lower()
        first, last = event["start"][:10], (event.get("end") or event["start"])[:10]
        if "holi" in title or "holdi" in title:
            holidays.add(first)
        elif title in ("in session", "budget day", "speech from the throne"):
            # A range is one sitting week: count its weekdays.
            days |= {d.isoformat() for d in between(first, last) if d.isoweekday() <= 5}
        else:
            raise ValueError(f"British Columbia: new kind of calendar entry {event['title']!r}")
    days = sorted(d for d in days - holidays if d >= "2026-01-01")
    return {"place": "bc", "chamber": "assembly", "calendar": "British Columbia parliamentary calendar", "page": BC,
            "from": "2026-01-01", "to": days[-1], "days": days}


def new_brunswick():
    page = fetch(NB, "nb.html").decode("utf-8", "replace")
    days, day = set(), None
    for m in re.finditer(r"<span>(\w+ \d{1,2}, \d{4})</span>|(Daily Sitting \d+)", page):
        if m[1]:
            day = dt.datetime.strptime(m[1], "%B %d, %Y").date().isoformat()
        elif day:
            days.add(day)
    days = sorted(days)
    return {"place": "nb", "chamber": "assembly", "calendar": "New Brunswick legislative calendar", "page": NB,
            "from": days[0], "to": days[-1], "days": days,
            "note": "The calendar lists only the next few sitting days."}


def by_hand(kept):
    chambers = []
    for entry in json.loads(HAND.read_text())["chambers"]:
        for f in entry.pop("files", []):
            if f.get("refusesGitHub") and os.environ.get("GITHUB_ACTIONS"):
                print(f"{entry['calendar']}: not checked here, because the site refuses GitHub's servers")
                continue
            try:
                now = hashlib.sha256(fetch(f["url"], f["file"])).hexdigest()
            except OSError as e:      # the days that were read still stand; only the check is missing
                kept.append(f"{entry['calendar']}: couldn't check {f['url']} ({e})")
                continue
            if now != f["sha256"]:
                kept.append(f"{entry['calendar']}: {f['url']} has changed since it was read. Read it again, "
                            f"then update the days and sha256 ({now}) in tools/sittings.json")
        if "rules" in entry:
            entry["days"] = by_rules(entry)
            del entry["rules"], entry["except"]
        else:
            entry["days"] = spread(entry.get("days", {}))
        if "possible" in entry:
            entry["possible"] = spread(entry["possible"])
        chambers.append(entry)
    return chambers


def check(chambers):
    problems = []
    for c in chambers:
        name, days, maybe = c["calendar"], c["days"], c.get("possible", [])
        listed = days + maybe
        if len(set(listed)) != len(listed) or days != sorted(days) or maybe != sorted(maybe):
            problems.append(f"{name}: a day is repeated or out of order")
        for d in listed:
            if dt.date.fromisoformat(d).isoweekday() > 5:
                problems.append(f"{name}: {d} is on a weekend")
            if not c["from"] <= d <= c["to"]:
                problems.append(f"{name}: {d} is outside {c['from']} to {c['to']}")
        if not days and not c.get("periods"):
            problems.append(f"{name}: no days")
        ahead = [d for d in days if d >= dt.datetime.now(ZoneInfo("America/Toronto")).date().isoformat()]
        print(f"{name}: {len(days)} days{f' and {len(maybe)} possible' if maybe else ''}, {c['from']} to {c['to']}; next {ahead[0] if ahead else 'none listed'}")
    if len({(c["place"], c["chamber"]) for c in chambers}) != len(chambers):
        problems.append("a chamber appears twice")
    # Every recorded vote in the House was held on a day the House calendar says it sat.
    if COMMONS.exists():
        sat = set(chambers[0]["days"])
        votes = {v["date"] for v in json.loads(COMMONS.read_text())["votes"] if v["date"] >= "2026-01-01"}
        print(f"House vote days in 2026 that are on the House calendar: {len(votes & sat)} of {len(votes)}")
        if votes - sat:
            problems.append(f"House votes on days not in its calendar: {sorted(votes - sat)}")
    return problems


def main():
    kept, chambers = [], []
    before = {(c["place"], c["chamber"]): c for c in json.loads(OUT.read_text())["chambers"]} if OUT.exists() else {}
    for read, place in ((house, ("federal", "house")), (british_columbia, ("bc", "assembly")), (new_brunswick, ("nb", "assembly"))):
        try:
            chambers.append(read())
        except Exception as e:  # noqa: BLE001
            if place not in before:
                raise
            chambers.append(before[place])
            kept.append(f"{before[place]['calendar']}: {getattr(e, 'url', '')} {e}")
    chambers += by_hand(kept)
    problems = check(chambers)
    if problems:
        sys.exit("Not written:\n  " + "\n  ".join(problems))
    OUT.write_text(json.dumps({"read": json.loads(HAND.read_text())["read"], "chambers": chambers}, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(chambers)} chambers, {OUT.stat().st_size // 1024} KB")
    if kept:
        sys.exit("KEPT WHAT IT HAD FOR:\n  " + "\n  ".join(kept))


if __name__ == "__main__":
    main()
