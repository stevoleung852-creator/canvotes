#!/usr/bin/env python3
"""Download House of Commons open data into data-raw/commons/ (run with python3 -I).

  votes.xml        every recorded vote this session            ourcommons.ca/Members/en/votes/xml
  votes/<n>.xml    how each MP voted                           ourcommons.ca/Members/en/votes/<parl>/<session>/<n>/xml
  meta/<n>.json    who moved the motion and its text, read from the vote's web page (the XML has neither)
  members.xml      sitting MPs                                 ourcommons.ca/Members/en/search/xml
  bills.json       every bill this session and how far it got  parl.ca/legisinfo/en/bills/json

Votes already downloaded are kept (a recorded vote does not change), so a re-run fetches only new ones.
"""
import html, json, pathlib, re, sys, time, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent / "data-raw" / "commons"
BASE = "https://www.ourcommons.ca/Members/en"
UA = "CanVotes-data/1.0"


def get(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            if i == tries - 1:
                raise
            print(f"  retry {url}: {e}", file=sys.stderr)
            time.sleep(3 * (i + 1))


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def page_meta(page):
    """Sponsor tile and motion text from a vote's web page."""
    out = {}
    m = re.search(r"<h2>Sponsor of this Motion</h2>(.*?)<div class=\"mip-vote-subject-section\">", page, re.S)
    if m:
        tile = m.group(1)
        def cls(c):
            x = re.search(r'class="ce-mip-mp-%s"[^>]*>(.*?)</div>' % c, tile, re.S)
            return text(x.group(1)) if x else ""
        pid = re.search(r'mp-tile-person-id-(\d+)', tile)
        out["sponsor"] = {"name": cls("name"), "party": cls("party"), "riding": cls("constituency"),
                          "id": int(pid.group(1)) if pid else 0}
    m = re.search(r'id="mip-vote-text-collapsible-text">(.*?)</div>', page, re.S)
    if m:
        t = re.sub(r"<br\s*/?>", "\n", m.group(1))
        t = "\n".join(text(line) for line in t.split("\n"))
        t = re.sub(r"\n{2,}", "\n", t).strip()
        if t and "not available at this time" not in t:
            out["text"] = t
    m = re.search(r'See the published vote in the\s*<a href="([^"]+)"', page)
    if m:
        out["journals"] = html.unescape(m.group(1)).strip()
    return out


def main():
    (ROOT / "votes").mkdir(parents=True, exist_ok=True)
    (ROOT / "meta").mkdir(exist_ok=True)
    (ROOT / "members.xml").write_bytes(get(f"{BASE}/search/xml"))
    votes = get(f"{BASE}/votes/xml")
    (ROOT / "votes.xml").write_bytes(votes)
    v = votes.decode("utf-8-sig")
    parl = re.search(r"<ParliamentNumber>(\d+)<", v).group(1)
    sess = re.search(r"<SessionNumber>(\d+)<", v).group(1)
    (ROOT / "bills.json").write_bytes(get(f"https://www.parl.ca/legisinfo/en/bills/json?parlsession={parl}-{sess}"))
    numbers = sorted({int(n) for n in re.findall(r"<DecisionDivisionNumber>(\d+)<", v)})
    new = 0
    for n in numbers:
        x, j = ROOT / "votes" / f"{n}.xml", ROOT / "meta" / f"{n}.json"
        if not x.exists():
            x.write_bytes(get(f"{BASE}/votes/{parl}/{sess}/{n}/xml")); time.sleep(0.3); new += 1
        if not j.exists():
            page = get(f"{BASE}/votes/{parl}/{sess}/{n}").decode("utf-8", "replace")
            j.write_text(json.dumps(page_meta(page), ensure_ascii=False)); time.sleep(0.3)
    print(f"Parliament {parl}, session {sess}: {len(numbers)} votes ({new} new)")


if __name__ == "__main__":
    main()
