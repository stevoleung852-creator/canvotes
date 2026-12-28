"""Shared parts of the Economy build: downloads (cached in data-raw/economy), dates, provinces and checks."""
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
RAW = ROOT / "data-raw" / "economy"
DATA = ROOT / "CanVotes" / "Resources" / "Data"
UA = "CanVotes-data/1.0"
START = "2005-01-01"
WDS = "https://www150.statcan.gc.ca/t1/wds/rest/"
VALET = "https://www.bankofcanada.ca/valet/"

# Our codes in the app's order, with the name Statistics Canada uses.
PROVINCES = [("on", "Ontario"), ("qc", "Quebec"), ("bc", "British Columbia"), ("ab", "Alberta"), ("mb", "Manitoba"),
             ("sk", "Saskatchewan"), ("ns", "Nova Scotia"), ("nb", "New Brunswick"), ("nl", "Newfoundland and Labrador"),
             ("pe", "Prince Edward Island"), ("nt", "Northwest Territories"), ("yt", "Yukon"), ("nu", "Nunavut")]
NAMES = dict(PROVINCES)
TERRITORIES = {"nt", "yt", "nu"}

used = []                # every download read, so the app can say when the figures were downloaded
REFETCH = False          # set by the driver's --fetch
problems = []            # every failed check; the driver writes nothing if there is one
notes = []               # what the checks found, printed at the end


def check(ok, text):
    (notes if ok else problems).append(("ok    " if ok else "FAIL  ") + text)
    return ok


# ---------------------------------------------------------------- downloads

_last = {}


def _wait(host):
    """About one request a second to any one site."""
    gap = 1.0 - (time.time() - _last.get(host, 0))
    if gap > 0:
        time.sleep(gap)
    _last[host] = time.time()


def http(url, body=None, tries=3):
    headers = {"User-Agent": UA}
    if body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    for n in range(tries):
        _wait(url.split("/")[2])
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=120) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if n == tries - 1:
                raise
            print(f"  retrying {url.split('?')[0]}: {e}")
            time.sleep(4 * (n + 1))


def cached(name, url):
    """A downloaded file's path; downloaded again only with --fetch."""
    p = RAW / name
    used.append(p)
    if REFETCH or not p.exists():
        d = http(url)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(d)
    return p


# ---------------------------------------------------------------- dates

def month_end(y, m):
    return (date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)).isoformat()


def period_end(ref, freq):
    """The last day of the period a Statistics Canada reference date (its first day) stands for."""
    y, m = int(ref[:4]), int(ref[5:7])
    if freq == 12:
        return f"{y}-12-31"
    if freq == 9:
        return month_end(y, m + 2)
    if freq == 21:                                   # an estimate for one day (1 October): the day before
        return (date(y, m, 1) - timedelta(days=1)).isoformat()
    if freq == 6:
        return month_end(y, m)
    return ref[:10]


def year_before(d):
    y, m = int(d[:4]) - 1, int(d[5:7])
    return month_end(y, m)


# ---------------------------------------------------------------- Statistics Canada

class Cube:
    """One Statistics Canada table. Members are picked by their exact name, so a renumbered table fails loudly."""

    def __init__(self, pid):
        self.pid = str(pid)
        p = RAW / "meta" / f"{self.pid}.json"
        if REFETCH or not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(http(WDS + "getCubeMetadata", [{"productId": int(self.pid)}]))
        m = json.loads(p.read_text())[0]["object"]
        self.title, self.freq = m["cubeTitleEn"], m["frequencyCode"]
        self.released = m["releaseTime"][:10]
        self.dims = [d["member"] for d in sorted(m["dimension"], key=lambda d: d["dimensionPositionId"])]
        self.store_path = RAW / "statcan" / f"{self.pid}.json"
        used.append(self.store_path)
        self.store = json.loads(self.store_path.read_text()) if self.store_path.exists() and not REFETCH else {}

    def member(self, dim, name):
        if isinstance(name, int):
            return name
        want = name.strip()
        hits = [x["memberId"] for x in self.dims[dim] if x["memberNameEn"].strip() == want]
        if not hits:                                 # "Ontario [35]" in the crime tables
            hits = [x["memberId"] for x in self.dims[dim] if re.fullmatch(re.escape(want) + r" \[\d+\]", x["memberNameEn"].strip())]
        if len(hits) > 1:                            # a group and its only part share a name: the group
            parents = {x["memberId"]: x.get("parentMemberId") for x in self.dims[dim]}
            hits = [h for h in hits if parents[h] not in hits]
        if len(hits) != 1:
            raise SystemExit(f"table {self.pid}: {len(hits)} members named {want!r} in dimension {dim + 1}")
        return hits[0]

    def coord(self, *names):
        ids = [self.member(i, n) for i, n in enumerate(names)]
        if len(ids) != len(self.dims):
            raise SystemExit(f"table {self.pid} has {len(self.dims)} dimensions, not {len(ids)}")
        return ".".join(str(i) for i in ids + [0] * (10 - len(ids)))

    def get(self, wanted, latest):
        """{key: [[date, value]]} for {key: (member names...)}, from the start of 2004 or later."""
        coords = {k: self.coord(*names) for k, names in wanted.items()}
        need = [c for c in dict.fromkeys(coords.values()) if c not in self.store]
        for i in range(0, len(need), 40):
            batch = need[i:i + 40]
            reply = json.loads(http(WDS + "getDataFromCubePidCoordAndLatestNPeriods",
                                    [{"productId": int(self.pid), "coordinate": c, "latestN": latest} for c in batch]))
            for item in reply:
                o = item["object"]
                if item["status"] != "SUCCESS":
                    # Asked for something the table has no series for: kept as empty, the checks decide if it matters.
                    c = o.get("coordinate") if isinstance(o, dict) else None
                    if c:
                        self.store[c] = []
                    continue
                self.store[o["coordinate"]] = [
                    [period_end(p["refPer"], self.freq), float(p["value"]) * 10 ** p["scalarFactorCode"]]
                    for p in o["vectorDataPoint"] if p["value"] is not None]
            for c in batch:
                self.store.setdefault(c, [])
        if need:
            self.store_path.parent.mkdir(parents=True, exist_ok=True)
            self.store_path.write_text(json.dumps(self.store))
        return {k: sorted(p for p in self.store[c] if p[0] >= "2003-12-31") for k, c in coords.items()}

    def one(self, *names, latest):
        return self.get({"x": names}, latest)["x"]


# ---------------------------------------------------------------- Bank of Canada

def valet(sid, start="2004-01-01"):
    p = cached(f"valet/{sid}.json", f"{VALET}observations/{sid}/json?start_date={start}")
    return [[o["d"], float(o[sid]["v"])] for o in json.loads(p.read_text())["observations"] if o.get(sid, {}).get("v")]


def monthly(rows):
    """Bank of Canada monthly figures (dated the 1st) dated at the month's end instead."""
    return [[month_end(int(d[:4]), int(d[5:7])), v] for d, v in rows]


def month_average(rows):
    by = {}
    for d, v in rows:
        by.setdefault(d[:7], []).append(v)
    return [[month_end(int(k[:4]), int(k[5:])), sum(v) / len(v)] for k, v in sorted(by.items())]


# ---------------------------------------------------------------- sums

def since(points, start=START):
    return [p for p in points if p[0] >= start]


def yoy(points):
    """Per cent change on the same period a year earlier."""
    at = dict((p[0], p[1]) for p in points)
    return [[d, (v / at[year_before(d)] - 1) * 100] for d, v in points if at.get(year_before(d))]


def scaled(points, by):
    return [[d, v * by] for d, v in points]


def rolling(points, n, average=False):
    """Sum (or average) of the last n periods, only where all of them are there without a gap."""
    out, months = [], {12: 1, 4: 3}[n]
    for i in range(n - 1, len(points)):
        w = points[i - n + 1:i + 1]
        first, last = w[0][0], w[-1][0]
        span = (int(last[:4]) - int(first[:4])) * 12 + int(last[5:7]) - int(first[5:7])
        if span == months * (n - 1):
            s = sum(p[1] for p in w)
            out.append([last, s / n if average else s])
    return out


def rounded(points, dp):
    return [[p[0], round(p[1], dp) + 0.0] + [round(x, 2) for x in p[2:]] for p in points]


def quarters(points):
    """Monthly amounts added up into whole quarters."""
    by = {}
    for d, v in points:
        q = (int(d[5:7]) + 2) // 3
        by.setdefault((int(d[:4]), q), []).append(v)
    return [[month_end(y, q * 3), sum(v)] for (y, q), v in sorted(by.items()) if len(v) == 3]


def fiscal_year(d):
    """The fiscal year ending 31 March that a date falls in, by the year it ends."""
    return int(d[:4]) + (1 if int(d[5:7]) >= 4 else 0)


def fy_label(end_year):
    return f"{end_year - 1}–{end_year % 100:02d}"
