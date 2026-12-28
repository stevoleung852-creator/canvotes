#!/usr/bin/env python3
"""Election debate videos for the app's Watch section, from the hand-picked list in tools/debates.json. Fills in each
video's title, channel, date and length with yt-dlp (details only: no video is downloaded and no key is needed), and
stops if a video has gone or was posted by a channel that isn't on the list below.

    python3 -I tools/build_debates.py             # uses details already in data-raw/watch/info
    python3 -I tools/build_debates.py --refresh   # asks YouTube again

Writes CanVotes/Resources/Data/debates.json. If a check fails nothing is written and the script exits with an error.
"""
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
LIST = ROOT / "tools" / "debates.json"
INFO = ROOT / "data-raw" / "watch" / "info"
OUT = ROOT / "CanVotes" / "Resources" / "Data" / "debates.json"

# Debate organisers, broadcasters and news networks. All but Munk Debates and TVO Today carry YouTube's verified mark.
OFFICIAL = {
    "UCpaHWzCB7GD6sjmoMNAh51g": "Leaders' Debates Commission",
    "UCFZSV_So_OaXgXVzgu58tJQ": "CPAC",
    "UCuFFtHWoLl5fauMMD5Ww2jA": "CBC News",
    "UCKjU3KzdbJE1EFcHVqXC3_g": "CBC News: The National",
    "UCFsB6ruUukbK9KYuPIRFH7Q": "CBC News Toronto",
    "UCRsN95JWuHHZpG4GAA97BJg": "CBC News Manitoba",
    "UCxQXcwZ1Ls0spDyHCpwUs4Q": "CBC News Nova Scotia",
    "UCpPLxYC6uNNfNrSQokButSg": "CBC News NL",
    "UCiKE6mqbKmGGlNAtccn04MA": "CBC British Columbia",
    "UClxaaAzHu1B5EoTtBYea7ig": "Radio-Canada Info",
    "UCi7Zk9baY1tvdlgxIML8MXg": "CTV News",
    "UCjI_T7AUeGteW8MAET8QGaQ": "CTV Vancouver",
    "UChLtXXpo4Ge1ReTEboVvTDg": "Global News",
    "UCVKAcQQCO8vv87Gk62SutAg": "CityNews",
    "UC4Snt90pJvXHWoUAMsYSN0w": "Maclean's",
    "UCsZYUb8C_19bWOCKF9jRwSg": "The Globe and Mail",
    "UCO2aPSqobmHAeeV7SOOEtIw": "Munk Debates",
    "UCu_u-P3cBFO7D-sAjxd_I-w": "TVO Today",
}
PARTS = {"full", "segment", "closing", "after", "analysis", "report"}
OTTAWA = ZoneInfo("America/Toronto")
KEEP = ("id", "title", "channel", "channel_id", "duration", "timestamp", "release_timestamp", "upload_date",
        "playable_in_embed", "availability", "live_status", "channel_is_verified", "description")


def details(video):
    path = INFO / f"{video}.json"
    if path.exists() and "--refresh" not in sys.argv:
        return json.loads(path.read_text())
    tool = shutil.which("yt-dlp") or "/opt/homebrew/bin/yt-dlp"
    time.sleep(1.5)
    done = subprocess.run([tool, "--ignore-config", "--no-warnings", "--skip-download", "--print", "%(.{" + ",".join(KEEP) + "})j",
                           f"https://www.youtube.com/watch?v={video}"], capture_output=True, text=True, timeout=120)
    if done.returncode or not done.stdout.startswith("{"):
        raise ValueError(f"{video}: {done.stderr.strip()[-200:] or 'no details returned'}")
    INFO.mkdir(parents=True, exist_ok=True)
    path.write_text(done.stdout)
    return json.loads(done.stdout)


def main():
    problems, out, seen = [], [], set()
    for d in json.loads(LIST.read_text())["debates"]:
        day, videos = dt.date.fromisoformat(d["date"]), []
        if not re.fullmatch(r"(fed|bc|ab|sk|mb|on|qc|nb|ns|pe|nl|yt|nt|nu)-\d{4}", d["election"]) or int(d["election"][-4:]) != day.year:
            problems.append(f"{d['title']}: election {d['election']} and date {d['date']} don't match")
        for v in d["videos"]:
            if v["id"] in seen or v["part"] not in PARTS:
                problems.append(f"{v['id']}: listed twice, or an unknown part {v['part']}")
            seen.add(v["id"])
            try:
                y = details(v["id"])
            except ValueError as e:
                problems.append(str(e))
                continue
            stamp, u = y.get("release_timestamp") or y.get("timestamp"), y.get("upload_date") or ""   # upload_date is a UTC day
            posted = dt.datetime.fromtimestamp(stamp, OTTAWA).date() if stamp else dt.date(int(u[:4]), int(u[4:6]), int(u[6:]))
            if y["channel_id"] not in OFFICIAL:
                problems.append(f"{v['id']}: posted by {y['channel']}, which isn't on the list of official channels")
                continue
            if y.get("availability") not in (None, "public"):
                problems.append(f"{v['id']}: {y['availability']}")
            if not -1 <= (posted - day).days <= 14:
                problems.append(f"{v['id']}: posted {posted}, but the debate was {day}")
            if v["part"] == "full" and y["duration"] < 2700:
                problems.append(f"{v['id']}: only {y['duration']} seconds, too short for a full debate")
            if not 0 <= v.get("start", 0) < y["duration"]:
                problems.append(f"{v['id']}: start is past the end")
            videos.append({"id": v["id"], "part": v["part"], "t": y["title"], "ch": OFFICIAL[y["channel_id"]].replace("'", "’"), "d": posted.isoformat(),
                           "len": int(y["duration"]), **({"start": v["start"]} if v.get("start") else {}),
                           **({"externalOnly": True} if y.get("playable_in_embed") is False else {})})
        out.append({k: d[k].replace("'", "’") for k in ("election", "title", "date", "host", "note")} | {"videos": videos})
    print(f"{sum(len(d['videos']) for d in out)} videos for {len(out)} debates in {len({d['election'] for d in out})} elections, "
          f"{sum(any(v['part'] == 'full' for v in d['videos']) for d in out)} with a full recording")
    if problems:
        sys.exit("Not written:\n  " + "\n  ".join(problems))
    OUT.write_text(json.dumps({"debates": out}, separators=(",", ":"), ensure_ascii=False))
    print(f"{OUT.name}: {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
