#!/usr/bin/env python3
"""Tests for build_cyber.py:  python3 tools/test_cyber.py"""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_cyber import FEED, SNAPSHOT, parse_feed, parse_list, refresh_alerts, tidy


def row(n, kind="397", **extra):
    return {"title": f"AL26-{n:03} - Example &amp; test {n}", "serial_number": f"AL26-{n:03}", "alert_type": kind,
            "url": f"/en/alerts-advisories/example-{n}", "date_created": f"2026-12-{n % 28 + 1:02}T03:30:00Z",
            "moderation_state": "published", **extra}


def listing(*rows):
    return json.dumps({"ERROR": None, "response": list(rows)}).encode()


def feed(*paths):
    entries = "".join(f"<entry><id>https://cyber.gc.ca{p}</id><title>x</title></entry>" for p in paths)
    return f"<feed><updated>2026-12-24T15:39:41Z</updated>{entries}</feed>".encode()


class CyberData(unittest.TestCase):
    def test_titles_dates_and_unsafe_rows(self):
        items = parse_list(listing(row(1), row(2, url="https://example.com/x"), row(3, url="javascript:bad"),
                                   row(4, moderation_state="archived"), row(5, alert_type="None"), row(1)))
        # 03:30 UTC on the 2nd is still the 1st in Ottawa.
        self.assertEqual(items, [{"kind": "alert", "serial": "AL26-001", "title": "Example & test 1",
                                  "path": "/en/alerts-advisories/example-1", "date": "2026-12-01"}])
        self.assertEqual(tidy("Grafana security advisory (AV26-1303)", "AV26-1303"), "Grafana security advisory")

    def test_limits(self):
        items = parse_list(listing(*(row(n) for n in range(20))), {"alert": 5, "advisory": 5})
        self.assertEqual(len(items), 5)

    def test_unchanged_list_keeps_its_date_and_bad_list_is_refused(self):
        alerts = [row(n) for n in range(12)]
        advisories = [row(n, "396", url=f"/en/alerts-advisories/other-{n}") for n in range(40)]
        raw = listing(*alerts, *advisories)
        newest = [i["path"] for i in parse_list(raw)]
        def get(url, name, hours):
            return feed(*newest[:20]) if url == FEED else raw
        doc = {}
        refresh_alerts(doc, get, datetime(2026, 12, 19, tzinfo=timezone.utc))
        refresh_alerts(doc, get, datetime(2026, 12, 20, tzinfo=timezone.utc))
        self.assertEqual(doc["bulletins"]["updated"], "2026-12-19T00:00:00Z")
        with self.assertRaises(ValueError):
            refresh_alerts(doc, lambda u, n, h: feed(*newest[:20]) if u == FEED else listing(row(1)))
        self.assertEqual(len(doc["bulletins"]["items"]), 52)

    def test_feed(self):
        self.assertEqual(parse_feed(feed("/en/alerts-advisories/a-1")), ("2026-12-24T15:39:41Z", ["/en/alerts-advisories/a-1"]))

    def test_bundled_data(self):
        doc = json.loads(SNAPSHOT.read_text("utf-8"))
        items = doc["bulletins"]["items"]
        self.assertEqual(items, sorted(items, key=lambda i: i["date"], reverse=True))
        self.assertEqual({i["kind"] for i in items}, {"alert", "advisory"})
        self.assertEqual([s["id"] for s in doc["series"]], ["police", "fraud", "losses", "business"])
        for s in doc["series"]:
            years = [p["year"] for p in s["points"]]
            self.assertEqual(years, sorted(set(years)))
            self.assertTrue(s["url"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()
