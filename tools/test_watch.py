#!/usr/bin/env python3
"""Checks for the Watch section's scripts, data and the app code that reads channel feeds and calendars.

    python3 -I tools/test_watch.py

No network. The Swift checks compile VideoFeed.swift and ChamberBroadcasts.swift for the Mac (needs Xcode).
"""
import datetime as dt
import importlib.util
import contextlib
import io
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "CanVotes" / "Resources" / "Data"


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


videos, debates = script("fetch_videos"), script("build_debates")

TITLES = [  # title, place, date, title left over
    ("Question Period – December 9, 2026", "federal", "2026-12-09", "Question Period"),
    ("Période des questions – 9 décembre 2026", "federal", "2026-12-09", "Période des questions"),
    ("NL HOA 11/26/2026 Live Stream", "nl", "2026-11-26", "NL HOA · Live Stream"),
    ("Session 02/03/2026", "nt", None, "Session 02/03/2026"),                     # can be read two ways
    ("NL HoA Live Stream - 2026-05-06", "nl", "2026-05-06", "NL HoA Live Stream"),
    ("GO 97-20-26 Review of the 2025–26 report", "nt", None, "GO 97-20-26 Review of the 2025–26 report"),
    ("Session 25/03/2026", "nt", "2026-03-25", "Session"),
    ("House Broadcast - November 24, 2002", "mb", None, "House Broadcast - November 24, 2002"),   # before the channel
    ("From May 1, 2026 to May 3, 2026", "federal", None, "From May 1, 2026 to May 3, 2026"),      # two dates
    ("February 30, 2026", "bc", None, "February 30, 2026"),
    ("Dossiers – 1er décembre 20222", "federal", None, "Dossiers – 1er décembre 20222"),
    ("Update December 20222", "federal", None, "Update December 20222"),
]


class Scripts(unittest.TestCase):
    def test_title_dates(self):
        for title, place, day, short in TITLES:
            self.assertEqual(videos.title_date(title, place), (day, short), title)

    def test_upload_time_is_a_local_day(self):
        late = {"timestamp": 1765339200}   # 2025-12-10 04:00 UTC
        self.assertEqual(videos.local_day(late, "America/Vancouver"), "2025-12-09")
        self.assertEqual(videos.local_day(late, "America/St_Johns"), "2025-12-10")
        self.assertIsNone(videos.local_day({}, "America/Toronto"))

    def test_a_date_out_of_step_is_doubted(self):
        rows = [{"id": str(i), "title": f"Update – January {20 - i}, 2026"} for i in range(12)]
        rows[4]["title"] = "Update – January 16, 2025"
        self.assertEqual(videos.doubtful(rows, "federal"), {"4"})
        self.assertEqual(videos.window(rows + [{"title": f"Old – March {28 - i}, 2025"} for i in range(20)], "federal", "2025-05-26"), 12)

    def test_kinds(self):
        for title, place, channel, kind in [
            ("Question Period", "federal", videos.CPAC, "qt"), ("PM Mark Carney speaks with reporters", "federal", videos.CPAC, "press"),
            ("PrimeTime Politics", "federal", videos.CPAC, "program"), ("PM meets with premier", "federal", videos.CPAC, "other"),
            ("Oral Questions", "ns", "x", "qt"), ("Standing Committee on Health", "bc", "x", "committee"),
            ("House of Assembly Proceedings", "ns", "x", "sitting"), ("Holiday greetings", "ns", "x", "other")]:
            self.assertEqual(videos.kind(place, channel, title), kind, title)

    def test_a_refresh_reads_only_the_newest_and_keeps_the_rest(self):
        """With no cache folder: the newest N are listed, dates are asked for only among those, older videos stay."""
        channel = "UCd1jKJCtge4dO6nombTxNDA"
        row = lambda i, title: {"id": i * 11, "title": title, "duration": 60, "playlist_channel_id": channel}
        page = [row("a", "December 10 2026 Question Period"), row("b", "Room tour"), row("c", "December 9 2026 Question Period")]
        had = {"feeds": [{"channel": channel, "undated": 9, "videos": [
            {"id": "c" * 11, "t": "Question Period", "k": "qt", "d": "2026-12-09", "len": 60},
            {"id": "z" * 11, "t": "Old tour", "k": "other", "d": "2020-01-02", "len": 9, "up": True}]}]}
        asked = []

        def fake(*args):
            asked.append(args)
            if "--flat-playlist" in args:
                n = int(args[args.index("--playlist-end") + 1])
                return page[:n], ""
            return [{"id": "b" * 11, "channel_id": channel, "timestamp": 1796000000}], ""

        with tempfile.TemporaryDirectory() as d, mock.patch.object(videos, "FLAT", Path(d) / "flat"), \
                mock.patch.object(videos, "DETAILS", Path(d) / "details.json"), mock.patch.object(videos, "OUT", Path(d) / "videos.json"), \
                mock.patch.object(videos, "CHANNELS", [next((*c[:4], ("videos",), *c[5:]) for c in videos.CHANNELS if c[0] == channel)]), \
                mock.patch.object(videos, "yt_dlp", side_effect=fake), mock.patch.object(videos.time, "sleep"), \
                contextlib.redirect_stdout(io.StringIO()):
            videos.OUT.write_text(json.dumps(had))
            feed = videos.build("new", 2)[0]
            self.assertEqual([v["id"][0] for v in feed["videos"]], ["a", "c", "b", "z"])
            self.assertTrue(feed["videos"][2]["up"])
            self.assertEqual(feed["undated"], 8)
            self.assertEqual(len(asked), 2)
            # Again, now with a cache and the date known: only the list is read.
            self.assertEqual(len(videos.build("new", 2)[0]["videos"]), 4)
            self.assertEqual(len(asked), 3)
            # No answer from YouTube: what was there stays.
            with mock.patch.object(videos, "yt_dlp", return_value=([], "no network")):
                self.assertEqual(len(videos.build("new", 2)[0]["videos"]), 4)

    def test_a_listing_from_another_channel_is_refused(self):
        row = {"id": "a" * 11, "title": "x", "duration": 1, "playlist_channel_id": "UCsomebodyelse"}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(videos, "FLAT", Path(d)), \
                mock.patch.object(videos, "yt_dlp", return_value=([row], "")), self.assertRaises(ValueError):
            videos.listing(videos.CPAC, "videos", "full")

    def test_nothing_is_written_when_a_check_fails(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "videos.json"
            out.write_text("good")
            short = [{"channel": c[0], "jurisdiction": c[1], "source": c[2], "link": c[3], "videos": []} for c in videos.CHANNELS]
            with mock.patch.object(videos, "OUT", out), mock.patch.object(videos, "build", return_value=short), self.assertRaises(SystemExit):
                videos.main()
            self.assertEqual(out.read_text(), "good")

    def test_a_debate_from_an_unlisted_channel_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            out, info = Path(d) / "debates.json", Path(d) / "info"
            out.write_text("good")
            info.mkdir()
            first = json.loads(debates.LIST.read_text())["debates"][0]["videos"][0]["id"]
            for f in debates.INFO.glob("*.json"):
                record = json.loads(f.read_text())
                if record["id"] == first:
                    record["channel_id"] = "UCsomebodyelse"
                (info / f.name).write_text(json.dumps(record))
            with mock.patch.object(debates, "OUT", out), mock.patch.object(debates, "INFO", info), self.assertRaises(SystemExit) as stop:
                debates.main()
            self.assertIn("isn't on the list", str(stop.exception))
            self.assertEqual(out.read_text(), "good")


class Data(unittest.TestCase):
    def test_recordings(self):
        data = json.loads((DATA / "videos.json").read_text())
        known = {c[0]: c for c in videos.CHANNELS}
        ids = [v["id"] for f in data["feeds"] for v in f["videos"]]
        self.assertEqual(len(ids), len(set(ids)))
        for f in data["feeds"]:
            self.assertEqual((f["jurisdiction"], f["source"], f["link"]), known[f["channel"]][1:4])
            days = [v["d"] for v in f["videos"]]
            self.assertEqual(days, sorted(days, reverse=True))
            self.assertLessEqual(max(days), data["fetched"])
            self.assertLessEqual({v["k"] for v in f["videos"]}, {"qt", "sitting", "committee", "statement", "press", "program", "other"})

    def test_debates(self):
        elections = {e["id"] for e in json.loads((DATA / "elections.json").read_text())}
        listed = json.loads((DATA / "debates.json").read_text())["debates"]
        with_results = {d["election"] for d in listed} & elections
        self.assertTrue({"fed-2015", "fed-2019", "fed-2021", "fed-2025"} <= with_results)
        self.assertEqual(len({d["election"] + d["title"] for d in listed}), len(listed))   # the app's ids

    def test_calendars(self):
        for c in json.loads((DATA / "sittings.json").read_text())["chambers"]:
            for day in c["days"] + c.get("possible", []) + [x for p in c.get("periods", []) for x in p]:
                self.assertTrue(c["from"] <= day <= c["to"], (c["calendar"], day))
            for day in c["days"]:
                self.assertLess(dt.date.fromisoformat(day).weekday(), 5, (c["calendar"], day))
            self.assertEqual(c["days"], sorted(set(c["days"])))
            self.assertFalse(set(c["days"]) & set(c.get("possible", [])))


class App(unittest.TestCase):
    """The app's Swift code, compiled for the Mac."""
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.tool = Path(cls.dir.name) / "check"
        app = ROOT / "CanVotes"
        # Models.swift needs iOS: take only the list of places from it.
        models = (app / "Models.swift").read_text()
        places = Path(cls.dir.name) / "Places.swift"
        places.write_text("import Foundation\n" + models[models.index("enum Jurisdiction"):models.index("struct ElectionInfo")])
        subprocess.run(["swiftc", "-swift-version", "6", "-o", cls.tool, app / "VideoFeed.swift", app / "ChamberBroadcasts.swift",
                        places, app / "ElectionCalendar.swift", ROOT / "tools" / "watch_check" / "main.swift"], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def ask(self, *requests):
        lines = "\n".join(json.dumps(r) for r in requests)
        done = subprocess.run([self.tool, "-AppleLocale", "en_CA"], input=lines, capture_output=True, text=True, check=True)
        answers = [json.loads(x) for x in done.stdout.splitlines()]
        self.assertEqual(len(answers), len(requests))
        return answers

    def test_titles_match_the_script(self):
        """Every cached title gives the same date, short title and kind in the app as in the script."""
        rows = [(t, place, videos.CPAC if place == "federal" else "x") for t, place, _, _ in TITLES]
        for channel, place, _, _, tabs, _, _ in videos.CHANNELS:
            for tab in tabs:
                f = videos.FLAT / f"{channel}.{tab}.jsonl"
                rows += [(json.loads(x)["title"] or "", place, channel) for x in f.read_text().splitlines()] if f.exists() else []
        got = self.ask(*({"what": "title", "title": t, "place": p, "rules": videos.rules(p, c)} for t, p, c in rows))
        for (title, place, channel), a in zip(rows, got):
            day, short = videos.title_date(title, place)
            self.assertEqual((a["day"], a["title"], a["kind"]), (day or "", short, videos.kind(place, channel, short)), title)
        print(f"\n{len(rows)} titles read the same way by the app and the script")

    def test_feed(self):
        entry = """<entry><yt:videoId>{id}</yt:videoId><yt:channelId>{ch}</yt:channelId><title>{t}</title>
            <link rel="alternate" href="https://www.youtube.com/{path}"/><published>{at}</published>
            <media:group><media:title>not this one</media:title></media:group></entry>"""
        rows = [dict(id="aaaaaaaaaaa", ch="UCx", t="Question Period &amp; more – December 9, 2026", path="watch?v=a", at="2026-12-09T22:00:00+00:00"),
                dict(id="bbbbbbbbbbb", ch="UCx", t="A short", path="shorts/b", at="2026-12-09T22:00:00+00:00"),
                dict(id="ccccccccccc", ch="UCother", t="Someone else", path="watch?v=c", at="2026-12-09T22:00:00+00:00"),
                dict(id="ddddddddddd", ch="UCx", t="Session – December 20, 2026", path="watch?v=d", at="2026-12-09T22:00:00+00:00"),
                dict(id="eeeeeeeeeee", ch="UCx", t="Committee meeting", path="watch?v=e", at="2026-12-10T04:00:00+00:00"),
                dict(id="fffffffffff", ch="UCx", t="Premier speaks – January 9, 2026", path="watch?v=f", at="2026-12-09T22:00:00+00:00"),
                dict(id="ggggggggggg", ch="UCx", t="May 25, 1999 - Budget", path="watch?v=g", at="2026-12-09T22:00:00+00:00")]
        xml = '<?xml version="1.0"?><feed xmlns:yt="y" xmlns:media="m" xmlns="http://www.w3.org/2005/Atom"><title>The channel</title>' \
              + "".join(entry.format(**r) for r in rows) + "</feed>"
        feed = {"channel": "UCx", "jurisdiction": "bc", "source": "s", "link": "l", "zone": "America/Vancouver", "rules": videos.RULES, "videos": []}
        [a] = self.ask({"what": "feed", "text": xml, "feed": feed, "now": "2026-12-10T12:00:00Z"})
        self.assertEqual(a["videos"], [
            {"id": "aaaaaaaaaaa", "t": "Question Period & more", "k": "qt", "d": "2026-12-09", "up": False},
            {"id": "eeeeeeeeeee", "t": "Committee meeting", "k": "committee", "d": "2026-12-09", "up": True},
            {"id": "fffffffffff", "t": "Premier speaks – January 9, 2026", "k": "other", "d": "2026-12-09", "up": True},
            {"id": "ggggggggggg", "t": "Budget", "k": "other", "d": "1999-05-25", "up": False}])
        [a] = self.ask({"what": "feed", "text": "<html>not a feed", "feed": feed, "now": "2026-12-10T12:00:00Z"})
        self.assertEqual(a["videos"], [])

    def test_calendar_status(self):
        chambers = {(c["place"], c["chamber"]): c for c in json.loads((DATA / "sittings.json").read_text())["chambers"]}
        for key, day, status, detail in [
            (("federal", "house"), "2026-12-29", "No sitting scheduled today", "Next: Monday, January 25, 2027"),
            (("federal", "house"), "2027-01-25", "Sitting today", ""),
            (("federal", "house"), "2028-01-10", "Status unavailable", ""),
            (("federal", "senate"), "2026-12-04", "May sit today", "Marked on the calendar as a possible sitting day"),
            (("nu", "assembly"), "2027-03-01", "Sitting period under way", "Until Thursday, March 18, 2027; sitting days aren’t published"),
            (("nu", "assembly"), "2027-04-01", "No sitting scheduled today", "Next sitting starts Thursday, May 27, 2027")]:
            [a] = self.ask({"what": "sitting", "sittings": chambers[key], "day": day})
            self.assertEqual((a["status"], a["detail"]), (status, detail), (key, day))

    def test_live_reports(self):
        page = '<input type="hidden" id="isMeetingInProgress" value="{}" /><span class="now-in-the-house-subtitle"> The House is <b>adjourned</b>. </span>'
        on, off, odd = self.ask(*({"what": "house", "text": t} for t in (page.format("True"), page.format("False"), "<html>redesigned</html>")))
        self.assertEqual((on["live"], off, odd["live"]), ("yes", {"live": "no", "words": "The House is adjourned ."}, "unknown"))
        self.assertEqual([a["live"] for a in self.ask(*({"what": "quebec", "text": t} for t in ('{"d":[]}', '{"d":[{"x":1}]}', "<html>")))], ["no", "yes", "unknown"])
        ns = '<a href="https://nslegislature.ca/about/how-legislature-works" class="link-status link-status-large">The House is adjourned</a>'
        self.assertEqual([a["words"] for a in self.ask({"what": "novascotia", "text": ns}, {"what": "novascotia", "text": "<html>"})], ["The House is adjourned", ""])

    def test_days_belong_to_the_chamber(self):
        ask = lambda p: self.ask({"what": "localday", "place": p, "now": "2027-01-25T04:10:00Z"})[0]["day"]
        self.assertEqual([ask(p) for p in ("federal", "bc", "ns", "nl")], ["2027-01-24", "2027-01-24", "2027-01-25", "2027-01-25"])


if __name__ == "__main__":
    unittest.main()
