#!/usr/bin/env python3
"""Recordings for the app's Watch section: what CPAC, Parliament and the legislatures have on their official YouTube
channels. No API key and no video is downloaded: yt-dlp lists each channel's titles and lengths, nothing else.

Every channel below was found by following the link on the legislature's (or CPAC's) own website; that page is
recorded with the channel and written to the app's data.

Dates: a YouTube channel listing has no dates. The date used is the one in the video's title ("Question Period –
December 9, 2026"). For recent videos with no date in the title, the script asks for that one video's details and
uses its upload (or broadcast) date, marked "up". Approximate dates ("2 months ago") are never used. A video whose
date is not known is left out and counted in the printed report.

How to run it (needs yt-dlp: `brew install yt-dlp`):

    python3 -I tools/fetch_videos.py               # the usual refresh: the newest 40 of each channel, a few minutes
    python3 -I tools/fetch_videos.py --newest 100  # the same with another limit, after a longer gap

A refresh reads only the newest N of each channel (N of its live streams and N of its uploads, where it has both) and
asks for a missing date only among those. Everything older stays as it is in the cache and in videos.json, so a refresh
also works without the cache (a refresh never removes a deleted video: --full does). Asking for dates is the slow part, about 17 a minute; a date once known isn't asked for again.

    python3 -I tools/fetch_videos.py --offline             # rebuild from the cache in data-raw/watch, no requests
    python3 -I tools/fetch_videos.py --dates --newest 100  # look up the next 100 missing dates of each channel (slow)
    python3 -I tools/fetch_videos.py --full                # list every channel from the start; drops deleted videos

Writes CanVotes/Resources/Data/videos.json. If a check fails nothing is written and the script exits with an error.
"""
import collections
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "watch"
FLAT = RAW / "flat"
DETAILS = RAW / "video-details.json"
OUT = ROOT / "CanVotes" / "Resources" / "Data" / "videos.json"

NEWEST = 40       # how many of each channel's newest videos a run reads, unless --newest says otherwise

# Dates and lengths only: skip everything that is about playing the video.
DETAILS_ONLY = ["--ignore-no-formats-error", "--extractor-args", "youtube:player_skip=js;skip=hls,dash,translated_subs"]

CPAC = "UCFZSV_So_OaXgXVzgu58tJQ"
# Channel, place, name shown in the app, the official page that links to it, tabs, first date to keep, time zone.
CHANNELS = [
    (CPAC, "federal", "CPAC", "https://www.cpac.ca/en",
     ("streams", "videos"), "2025-05-26", "America/Toronto"),
    ("UC1Xn76eNXEO9gV_FFFsH0uQ", "federal", "Senate of Canada", "https://sencanada.ca/en/sencaplus/",
     ("videos",), "", "America/Toronto"),
    ("UCiFJuxEjESPp0-OF1Yu450g", "federal", "Parliament of Canada", "https://www.ourcommons.ca/en/social-media",
     ("videos",), "", "America/Toronto"),
    ("UCLTR9up_lA5O082eKM2MD3A", "federal", "Speaker of the House of Commons", "https://www.ourcommons.ca/en/social-media",
     ("videos",), "", "America/Toronto"),
    ("UCd1jKJCtge4dO6nombTxNDA", "bc", "Legislative Assembly of British Columbia",
     "https://www.leg.bc.ca/parliamentary-business/broadcasts-and-webcasts", ("streams", "videos"), "", "America/Vancouver"),
    ("UCJI0dlZn0CiOjnS8MuKLFVA", "ab", "Legislative Assembly of Alberta",
     "https://www.assembly.ab.ca/assembly-business/watch-the-assembly", ("streams", "videos"), "", "America/Edmonton"),
    ("UCHMLIqXccBvj2zH2g3WwXpw", "mb", "Legislative Assembly of Manitoba",
     "https://www.gov.mb.ca/legislature/business/house_broadcasts.html", ("streams", "videos"), "", "America/Winnipeg"),
    ("UC3FW22U-kHcu6z8GjmBynJQ", "qc", "Assemblée nationale du Québec",
     "https://www.assnat.qc.ca/en/accueil/mediassociaux.html", ("streams", "videos"), "", "America/Toronto"),
    ("UC7uGg4Vl72PojfywgKz8gmA", "ns", "Nova Scotia Legislature",
     "https://nslegislature.ca/legislative-business/legislative-tv", ("streams", "videos"), "", "America/Halifax"),
    ("UCKy9boN7t3PTtWuZ7f5Uh1A", "nl", "Newfoundland and Labrador House of Assembly",
     "https://www.assembly.nl.ca/", ("streams", "videos"), "", "America/St_Johns"),
    ("UCIq8Byxm2nyaAjTZ_-8ovrA", "nt", "Northwest Territories Legislative Assembly",
     "https://www.ntlegislativeassembly.ca/legislative-business/watch-session", ("streams", "videos"), "", "America/Yellowknife"),
]
# A few titles name a day in history ("9 février 1922") or have a typo ("2002" for 2022). A date in the title from
# before these channels had any recordings is not the recording's date.
EARLIEST = {"qc": "2005-01-01", "mb": "2019-01-01"}
# A refresh that suddenly finds far fewer than these has gone wrong (a page change, a block): keep the old file.
FLOOR = {CPAC: 3000, "UC1Xn76eNXEO9gV_FFFsH0uQ": 30, "UCiFJuxEjESPp0-OF1Yu450g": 30,
         "UCLTR9up_lA5O082eKM2MD3A": 8, "UCd1jKJCtge4dO6nombTxNDA": 2500, "UCJI0dlZn0CiOjnS8MuKLFVA": 1500,
         "UCHMLIqXccBvj2zH2g3WwXpw": 600, "UC3FW22U-kHcu6z8GjmBynJQ": 70, "UC7uGg4Vl72PojfywgKz8gmA": 3000,
         "UCKy9boN7t3PTtWuZ7f5Uh1A": 900, "UCIq8Byxm2nyaAjTZ_-8ovrA": 120}

# MARK: dates in titles

EN = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
FR = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "août": 8,
      "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}
MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
PATTERNS = [
    (re.compile(MONTH + r"\.?\s*(\d{1,2})(?:st|nd|rd|th)?\s*[,.]?\s*((?:19|20)\d\d)\b", re.I),
     lambda m: (int(m[3]), EN[m[1][:3].lower()], int(m[2]))),
    (re.compile(r"\b(\d{1,2})(?:er|st|nd|rd|th)?\s+" + MONTH + r"\.?,?\s+((?:19|20)\d\d)\b", re.I),
     lambda m: (int(m[3]), EN[m[2][:3].lower()], int(m[1]))),
    (re.compile(r"\b(\d{1,2})(?:er)?\s+(" + "|".join(FR) + r")\s+((?:19|20)\d\d)\b", re.I),
     lambda m: (int(m[3]), FR[m[2].lower()], int(m[1]))),
    (re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
]
SLASHED = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b")


def title_date(title, place):
    """(yyyy-MM-dd, title without the date), or (None, title). A title with two different dates counts as undated."""
    day, short = read_date(title, place)
    return (None, title) if day and day < EARLIEST.get(place, "") else (day, short)


def read_date(title, place):
    found = []
    for pattern, read in PATTERNS:
        for m in pattern.finditer(title):
            try:
                found.append((dt.date(*read(m)).isoformat(), m.span()))
            except ValueError:
                pass
        if found:
            break
    if not found:
        m = SLASHED.search(title)
        if m:
            a, b, year = int(m[1]), int(m[2]), int(m[3])
            # Newfoundland and Labrador writes month/day (11/26/2026). Elsewhere only take one that can't be misread.
            if place == "nl" or (b > 12 >= a):
                month, day = a, b
            elif a > 12 >= b:
                month, day = b, a
            else:
                return None, title
            try:
                found = [(dt.date(year, month, day).isoformat(), m.span())]
            except ValueError:
                pass
    if len({d for d, _ in found}) != 1:
        return None, title
    day, (start, end) = found[0]
    joined = title[:start].rstrip(" -–—|,(:") + " ␟ " + title[end:].lstrip(" -–—|,):.")
    before, after = (x.strip() for x in joined.split("␟"))
    rest = " · ".join(x for x in (before, after) if x)
    return day, re.sub(r"\s{2,}", " ", rest) or title


# MARK: what a video is

# The first pattern found in the publisher's own title decides; none means "other". They are written into the app's data
# too, so the app sorts videos posted after this file was built in exactly the same way.
CPAC_RULES = [
    ("qt", r"^(question period|période des questions)\b"),
    ("program", r"primetime politics|\bpanel\b|bureau chiefs|strategists|inside centre block|outburst|conversations avec|"
                r"l'essentiel|campaign politics|the challenges|in-depth coverage|^découvrez l'édifice"),
    ("other", r"^(?!.*(news conference|scrum|reporters|journalistes)).*"
              r"\b(meets? with|attends?|welcomes?|ceremony|gala|convention|dinner|cérémonie|rencontre|visite)\b"),
    ("press", r"(news|press) conference|scrum|reporters|\bcomments?\b|\bspeaks?\b|\breacts?\b|reaction|announce|\bupdates?\b|"
              r"unveils|releases|\bcalls?\b|discuss|\btalks\b|presents|outlines|highlights|proposes|criticizes|urges|recaps|"
              r"launches|warns?|raises?|addresse|responds?|provides|point de presse|conférence de presse|journalistes|"
              r"réagi|commente|annonce|dévoile|s'entretient|présente|s'adresse"),
]
RULES = [
    ("qt", r"question period|période des questions|questions et réponses orales|oral questions"),
    ("press", r"(news|press) conference|conférence de presse|point de presse|\bscrum"),
    ("committee", r"committee|commission parlementaire|management commission|public hearing|audition|\bestimates\b|"
                  r"\bscosd\b|\bscogo\b|\bscedi\b|\bpac\b|\bmcm\b|clause-by-clause|public (technical )?briefing|public review|public meeting"),
    ("statement", r"^members?'? ?s?'? statements?|^statements?\b|^member for "),
]
# Only titles that say so. Alberta also streams committees and events under the bare title "Legislative Assembly of
# Alberta", and B.C. its committee rooms as "BC Legislature Live Stream", and sign-language streams as "ASL" without saying what
# part of the day they cover: all of those stay "other".
SITTING = {"ns": r"house of assembly proceedings", "mb": r"^house broadcast", "nl": r"^nl hoa\b.*live stream|^special session",
           "ab": r"(morning|midday|afternoon|evening|night) (session|sitting)",
           "nt": r"\bassembly\b.*\bday ?\d",
           "qc": r"national assembly.*(sitting|session)|^séance"}


def rules(place, channel):
    if channel == CPAC:
        return CPAC_RULES
    return RULES + ([("sitting", SITTING[place])] if place in SITTING else [])


def kind(place, channel, title):
    """qt | sitting | committee | statement | press | program | other, from the publisher's own title."""
    t = title.lower().replace("’", "'")
    return next((k for k, pattern in rules(place, channel) if re.search(pattern, t)), "other")


# MARK: listings

def yt_dlp(*args):
    tool = shutil.which("yt-dlp") or "/opt/homebrew/bin/yt-dlp"
    done = subprocess.run([tool, "--ignore-config", "--no-warnings", *args], capture_output=True, text=True, timeout=3600)
    return [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")], done.stderr


def listing(channel, tab, mode, newest=NEWEST):
    """The channel tab's videos, newest first, from the cache plus anything among its newest few that is new."""
    cache = FLAT / f"{channel}.{tab}.jsonl"
    saved = [json.loads(x) for x in cache.read_text().splitlines()] if cache.exists() else []
    if mode in ("offline", "dates"):
        return saved
    limit = ["--playlist-end", str(newest)] if mode != "full" else []
    fresh, errors = yt_dlp("--flat-playlist", "--sleep-requests", "1", *limit, "--print",
                           "%(.{id,title,duration,live_status,channel_id,playlist_channel_id})j",
                           f"https://www.youtube.com/channel/{channel}/{tab}")
    if not fresh:
        if saved:
            print(f"  {channel}/{tab}: nothing returned, keeping the cached list. {errors.strip()[-120:]}")
        return saved
    owners = {v.get("playlist_channel_id") or v.get("channel_id") for v in fresh} - {None}
    if owners - {channel}:
        raise ValueError(f"{channel}/{tab}: listing came from another channel {owners}")
    rows = [{k: v.get(k) for k in ("id", "title", "duration", "live_status")} for v in fresh]
    if limit:
        seen = {r["id"] for r in rows}
        if saved and not seen & {r["id"] for r in saved}:
            print(f"  {channel}/{tab}: more than {newest} new videos; run again with a larger --newest to fill the gap")
        rows += [r for r in saved if r["id"] not in seen]
    FLAT.mkdir(parents=True, exist_ok=True)
    cache.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    return rows


def window(items, place, since):
    """How far down a newest-first listing videos from `since` on can be: up to where 15 dated titles in a row are older.
    (One old date on its own is a typing mistake or an old recording posted late.)"""
    if not since:
        return len(items)
    dated = [(i, day) for i, day in ((i, title_date(r["title"], place)[0]) for i, r in enumerate(items)) if day]
    return next((dated[k][0] for k in range(len(dated)) if all(day < since for _, day in dated[k:k + 15])), len(items))


def doubtful(items, place):
    """Ids whose title date is a month or more away from the videos listed around them. These tabs are posted in order,
    so it is a typing mistake ("January 15, 2025" among videos from January 2026) or something posted late."""
    day = lambda d: dt.date.fromisoformat(d).toordinal()
    dated = [(day(d), r["id"]) for d, r in ((title_date(r["title"], place)[0], r) for r in items) if d]
    out = set()
    for i, (d, video) in enumerate(dated):
        near = sorted(x for x, _ in dated[max(0, i - 6):i] + dated[i + 1:i + 7])
        if near and abs(d - near[len(near) // 2]) > 30:
            out.add(video)
    return out


def look_up(ids, details):
    """Exact dates for undated videos, a few at a time. Cached for good: an upload date doesn't change."""
    for start in range(0, len(ids), 10):
        batch = ids[start:start + 10]
        found, errors = yt_dlp("--skip-download", "--ignore-errors", "--sleep-requests", "0.5", *DETAILS_ONLY, "--print",
                               "%(.{id,channel_id,timestamp,release_timestamp,upload_date,duration,playable_in_embed,live_status})j",
                               *("https://www.youtube.com/watch?v=" + i for i in batch))
        for v in found:
            details[v["id"]] = v
        DETAILS.write_text(json.dumps(details, indent=0))
        if re.search(r"not a bot|429|rate.?limit", errors, re.I):
            print("  YouTube asked us to slow down: stopping the date lookups here")
            return False
        time.sleep(2)
    return True


def local_day(v, zone):
    stamp = v.get("release_timestamp") or v.get("timestamp")
    if stamp:
        return dt.datetime.fromtimestamp(stamp, ZoneInfo(zone)).date().isoformat()
    d = v.get("upload_date") or ""
    return f"{d[:4]}-{d[4:6]}-{d[6:]}" if len(d) == 8 else None


# Tabs posted day by day through the year, where a date out of step with its neighbours is worth checking.
IN_STEP = {(CPAC, "streams"), (CPAC, "videos"), ("UC7uGg4Vl72PojfywgKz8gmA", "streams")}


# MARK: build

def ottawa_day():
    return dt.datetime.now(ZoneInfo("America/Toronto")).date().isoformat()


def build(mode, newest=NEWEST):
    today = ottawa_day()
    # What the app has now: dates already known, and the older videos when there is no cache of the listings.
    before = {f["channel"]: f for f in json.loads(OUT.read_text())["feeds"]} if OUT.exists() else {}
    details = json.loads(DETAILS.read_text()) if DETAILS.exists() else {}
    feeds, seen, may_look = [], set(), mode != "offline"
    for channel, place, name, link, tabs, since, zone in CHANNELS:
        rows, left_out, listed = [], collections.Counter(), set()
        had = {v["id"]: v for v in before.get(channel, {}).get("videos", [])}
        posted = {i: v["d"] for i, v in had.items() if v.get("up")}      # upload dates found by an earlier run
        for tab in tabs:
            items = [r for r in listing(channel, tab, mode, newest) if r.get("title")]
            listed |= {r["id"] for r in items}
            recent = items[:window(items, place, since)]
            doubt = doubtful(recent, place) if (channel, tab) in IN_STEP else set()
            # A refresh looks only among the newest few; --dates goes further back, to the next few without a date.
            undated = [r["id"] for r in (recent if mode == "dates" else recent[:newest])
                       if r.get("live_status") not in ("is_upcoming", "is_live") and r["id"] not in details and r["id"] not in posted
                       and (r["id"] in doubt or not title_date(r["title"], place)[0])][:newest]
            if may_look and undated:
                may_look = look_up(undated, details)
            for order, r in enumerate(items):
                if r["id"] in seen:
                    continue
                if r.get("live_status") in ("is_upcoming", "is_live"):
                    left_out["not finished yet"] += 1
                    continue
                if not re.fullmatch(r"[\w-]{11}", r["id"]):
                    raise ValueError(f"odd video id {r['id']!r}")
                day, short = title_date(r["title"], place)
                more = details.get(r["id"])
                if more and more.get("channel_id") not in (None, channel):
                    raise ValueError(f"{r['id']} belongs to {more['channel_id']}, not {channel}")
                uploaded = False
                if r["id"] in doubt:
                    day, short = None, r["title"]      # use the day it was posted, and keep the title whole
                if not day and more:
                    day, uploaded = local_day(more, zone), True
                if not day and r["id"] in posted:
                    day, uploaded = posted[r["id"]], True
                if not day:
                    left_out["no date known" if order < len(recent) else f"before {since}"] += 1
                    continue
                if day > today:
                    left_out["dated in the future"] += 1
                    continue
                if day < since:
                    left_out[f"before {since}"] += 1
                    continue
                seen.add(r["id"])
                row = {"id": r["id"], "t": short, "k": kind(place, channel, short if short != r["title"] else r["title"]),
                       "d": day, "len": int(r.get("duration") or (more or {}).get("duration") or 0)}
                if uploaded:
                    row["up"] = True
                if more and more.get("playable_in_embed") is False:
                    row["externalOnly"] = True
                rows.append((day, -order, row))
        if mode != "full":      # the cache may hold only the newest few: keep the older ones the app already has
            for order, v in enumerate(had.values(), 1_000_000):
                if v["id"] not in listed and v["id"] not in seen and v["d"] >= since:
                    seen.add(v["id"])
                    rows.append((v["d"], -order, {**v, "k": kind(place, channel, v["t"])}))
        rows.sort(key=lambda x: (x[0], x[1]), reverse=True)
        videos = [r for _, _, r in rows]
        # Without the full cache only the newest few were counted: go by the last count, less those dated since.
        undated = left_out["no date known"]
        if mode != "full":
            undated = max(undated, before.get(channel, {}).get("undated", 0) - sum(v.get("up", False) and v["id"] not in had for v in videos))
        feeds.append({"channel": channel, "jurisdiction": place, "source": name, "link": link, "zone": zone,
                      "rules": rules(place, channel), "undated": undated, "videos": videos})
        span = f"{videos[-1]['d']} to {videos[0]['d']}" if videos else "none"
        kinds = dict(collections.Counter(v["k"] for v in videos).most_common())
        print(f"{name}: {len(videos)} videos, {span}, {kinds}; left out {dict(left_out)}")
    return feeds


def check(feeds):
    problems = []
    ids = [v["id"] for f in feeds for v in f["videos"]]
    if len(ids) != len(set(ids)):
        problems.append("a video appears twice")
    for f in feeds:
        n = len(f["videos"])
        if n < FLOOR[f["channel"]]:
            problems.append(f"{f['source']}: only {n} videos, expected at least {FLOOR[f['channel']]}")
        for v in f["videos"]:
            if not v["t"].strip() or not re.fullmatch(r"\d{4}-\d\d-\d\d", v["d"]) or not 0 <= v["len"] < 60 * 3600:
                problems.append(f"{f['source']}: bad entry {v}")
    # The House votes in the app should line up with days that have a Question Period recording.
    commons = OUT.parent / "commons.json"
    if commons.exists():
        days = {v["date"] for v in json.loads(commons.read_text())["votes"]}
        qp = {v["d"] for f in feeds if f["source"] == "CPAC" for v in f["videos"] if v["k"] == "qt"}
        print(f"House vote days with a CPAC Question Period recording: {len(days & qp)} of {len(days)}")
        if qp and len(days & qp) < len(days) * 0.6:
            problems.append("too few vote days match a Question Period recording")
    return problems


def main():
    mode = "full" if "--full" in sys.argv else "offline" if "--offline" in sys.argv else "dates" if "--dates" in sys.argv else "new"
    newest = NEWEST
    if "--newest" in sys.argv:
        given = sys.argv[sys.argv.index("--newest") + 1:][:1]
        if not given or not given[0].isdigit() or int(given[0]) < 1:
            sys.exit("--newest needs a number, for example --newest 40")
        newest = int(given[0])
    feeds = build(mode, newest)
    problems = check(feeds)
    if problems:
        sys.exit("Not written:\n  " + "\n  ".join(problems[:20]))
    OUT.write_text(json.dumps({"fetched": ottawa_day(), "feeds": feeds}, ensure_ascii=False, separators=(",", ":")))
    print(f"{sum(len(f['videos']) for f in feeds)} videos from {len(feeds)} channels, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
