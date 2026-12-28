"""Statistics Canada tables through its public web data service (no key needed). Answers are cached in data-raw/promises/.

    python3 -I tools/promises/statcan.py 17100121            # list a table's dimensions and members
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "data-raw" / "promises" / "statcan"
API = "https://www150.statcan.gc.ca/t1/wds/rest/"
UA = {"User-Agent": "CanVotes-data/1.0", "Content-Type": "application/json", "Accept": "application/json"}
FRESH = False
_last = 0.0


def _post(method, body, name):
    global _last
    f = CACHE / f"{name}.json"
    if f.exists() and not FRESH:
        return json.loads(f.read_text())
    for attempt in range(4):
        time.sleep(max(0, 1.1 - (time.time() - _last)))
        _last = time.time()
        try:
            req = urllib.request.Request(API + method, data=json.dumps(body).encode(), headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read())
            break
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))
    if not isinstance(d, list) or d[0].get("status") != "SUCCESS":
        raise SystemExit(f"StatCan {method} {body}: {str(d)[:300]}")
    CACHE.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d[0]["object"]))
    return d[0]["object"]


def meta(pid):
    return _post("getCubeMetadata", [{"productId": int(pid)}], f"meta-{pid}")


def coordinate(pid, members):
    """The table coordinate for one member per dimension, by the member's exact English name."""
    dims = sorted(meta(pid)["dimension"], key=lambda d: d["dimensionPositionId"])
    if len(dims) != len(members):
        raise SystemExit(f"{pid}: {len(dims)} dimensions, {len(members)} given: {[d['dimensionNameEn'] for d in dims]}")
    ids = []
    for d, want in zip(dims, members):
        hit = [m for m in d["member"] if m["memberNameEn"].strip().lower() == want.lower() and not m.get("terminated")]
        hit = hit or [m for m in d["member"] if m["memberNameEn"].strip().lower() == want.lower()]
        if len(hit) != 1:
            raise SystemExit(f"{pid}: {len(hit)} members called {want!r} in {d['dimensionNameEn']}")
        ids.append(str(hit[0]["memberId"]))
    return ".".join(ids + ["0"] * (10 - len(ids)))


def series(pid, members, latest=600):
    """[(reference date 'yyyy-mm-dd', value in units, status)], oldest first. Values are multiplied out of thousands or millions."""
    c = coordinate(pid, members)
    o = _post("getDataFromCubePidCoordAndLatestNPeriods", [{"productId": int(pid), "coordinate": c, "latestN": latest}], f"{pid}-{c}")
    out = []
    for p in o["vectorDataPoint"]:
        if p["value"] is None:
            continue
        out.append((p["refPer"], float(p["value"]) * 10 ** int(p["scalarFactorCode"]), p["releaseTime"][:10]))
    out.sort()
    return out


if __name__ == "__main__":
    m = meta(sys.argv[1])
    print(m["cubeTitleEn"], m["cubeStartDate"], m["cubeEndDate"], "released", m["releaseTime"])
    want = sys.argv[2] if len(sys.argv) > 2 else None
    for d in m["dimension"]:
        names = [x["memberNameEn"] for x in d["member"]]
        if want:
            names = [n for n in names if re.search(want, n, re.I)]
        print(f"  {d['dimensionPositionId']} {d['dimensionNameEn']} ({len(d['member'])}):", " | ".join(names[:40]))
