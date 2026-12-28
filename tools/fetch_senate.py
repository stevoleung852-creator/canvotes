#!/usr/bin/env python3
"""Download the Senate's public pages into data-raw/senate/ (run with python3 -I).

  senators.html, standings.html   who sits in the Senate and in which group    sencanada.ca/en/senators
  votes.html                      every recorded vote this session              sencanada.ca/en/in-the-chamber/votes
  votes/<id>.html                 how each senator voted

Votes already downloaded are kept (a recorded vote does not change). Then run tools/build_senate.py.
"""
import pathlib, re, sys, time, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent / "data-raw" / "senate"
BASE = "https://sencanada.ca"
UA = "CanVotes-data/1.0"


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            print(f"  retry {url}: {e}", file=sys.stderr)
            time.sleep(4 * (i + 1))


def main():
    (ROOT / "votes").mkdir(parents=True, exist_ok=True)
    for view, name in (("senatorslist", "senators"), ("senatorsstandings", "standings")):
        page = get(f"{BASE}/umbraco/surface/SenatorsAjax/GetSenators?displayFor={view}&Lang=en")
        if b"<table" not in page:
            sys.exit(f"{name}: no table on the page; kept the old copy")
        (ROOT / f"{name}.html").write_bytes(page)
        time.sleep(1)
    votes = get(f"{BASE}/en/in-the-chamber/votes/")
    ids = sorted(set(re.findall(rb"/votes/details/(\d+)/(\d+-\d+)", votes)))
    if not ids:
        sys.exit("votes: none listed; kept the old copy")
    (ROOT / "votes.html").write_bytes(votes)
    new = 0
    for vid, session in ids:
        path = ROOT / "votes" / f"{vid.decode()}.html"
        if path.exists():
            continue
        path.write_bytes(get(f"{BASE}/en/in-the-chamber/votes/details/{vid.decode()}/{session.decode()}"))
        new += 1
        time.sleep(1)
    print(f"{len(ids)} Senate votes ({new} new)")


if __name__ == "__main__":
    main()
