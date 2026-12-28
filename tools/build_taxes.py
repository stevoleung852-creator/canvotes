#!/usr/bin/env python3
"""Tax changes: tools/data/tax_changes.json -> CanVotes/Resources/Data/taxes.json

    python3 -I tools/build_taxes.py            # check against cached pages (downloads what's missing)
    python3 -I tools/build_taxes.py --fresh    # download every source page again first

Every entry was written by hand from a page we opened. This script opens each page again and looks for the words and
numbers the entry rests on, works out who was in office from leaders.json, and only then writes the app's file.
Any failed check stops it with a non-zero exit and leaves the old file alone.
"""
import datetime
import json
import re
import sys
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "taxes"))
import pages  # noqa: E402

DATA = ROOT / "CanVotes" / "Resources" / "Data"
KINDS = {"new", "increase", "cut", "repeal"}
STATUS = {"inForce", "ended", "announced", "paused", "cancelled"}
PLACES = ["federal", "bc", "ab", "sk", "mb", "on", "qc", "nb", "ns", "pe", "nl", "yt", "nt", "nu"]
KEYS = {"id", "place", "date", "decided", "government", "kind", "status", "ended", "title", "detail", "source", "url", "proof", "also"}
# Never described in judgement words.
LOADED = re.compile(r"\b(tax grab|broken|slashed|punish\w*|unfair\w*|generous|massive|finally|failed)\b", re.I)


def day(s):
    return datetime.date.fromisoformat(s)


def main():
    if "--fresh" in sys.argv:
        for f in pages.CACHE.glob("*"):
            f.unlink()
    src = json.loads((ROOT / "tools/data/tax_changes.json").read_text())
    leaders = json.loads((DATA / "leaders.json").read_text())
    today = datetime.date.today()
    bad, out, seen, urls = [], [], set(), set()

    for e in src["changes"]:
        i = e.get("id", "?")
        err = lambda m: bad.append(f"{i}: {m}")
        if extra := set(e) - KEYS:
            err(f"unknown keys {extra}")
        if missing := {"id", "place", "date", "government", "kind", "status", "title", "detail", "source", "url", "proof"} - set(e):
            err(f"missing {missing}")
            continue
        if i in seen:
            err("id used twice")
        seen.add(i)
        if e["place"] not in PLACES or e["kind"] not in KINDS or e["status"] not in STATUS:
            err("bad place, kind or status")
        d = day(e["date"])
        if not datetime.date(2006, 1, 1) <= d <= today + datetime.timedelta(days=400):
            err(f"date {d} out of range")
        if d > today and e["status"] not in {"announced", "paused"}:
            err("dated in the future but not marked announced or paused")
        if e["status"] == "announced" and d <= today:
            err("marked announced but the date has passed: check whether it is now in force")
        if (e["status"] in {"ended", "cancelled"}) != ("ended" in e):
            err("ended/cancelled entries need an ended date, others must not have one")
        if "ended" in e and (day(e["ended"]) <= d or day(e["ended"]) > today):
            err("ended date must be after the start and not in the future")
        if len(e["title"]) > 60 or len(e["detail"]) > 330:
            err(f"too long ({len(e['title'])}/{len(e['detail'])})")
        if m := LOADED.search(e["title"] + " " + e["detail"]):
            err(f"loaded word: {m.group()}")

        # Who was in office when it took effect (or was decided, when that's given).
        when = e.get("decided", e["date"])
        at = min(day(when), today).isoformat()
        inoffice = [l for l in leaders[e["place"]] if l["start"] <= at and (not l["end"] or at < l["end"])]
        party = None
        if len(inoffice) != 1:
            err(f"{len(inoffice)} leaders in office on {at}")
        elif not inoffice[0]["name"].replace(".", "").endswith(e["government"]):
            err(f"{inoffice[0]['name']} was in office on {at}, not {e['government']}")
        else:
            party = inoffice[0]["party"]

        for url, proofs in [(e["url"], e["proof"])] + [tuple(a) for a in e.get("also", [])]:
            urls.add(url)
            if not url.startswith("https://"):
                err(f"not https: {url}")
            try:
                t = pages.squash(pages.text(url))
            except Exception as x:
                err(f"could not open {url}: {x}")
                continue
            for p in proofs:
                if not re.search(p, t):
                    err(f"not on the page: {p!r} ({url})")

        o = {k: e[k] for k in ("id", "place", "date", "government", "kind", "status", "ended", "title", "detail", "source") if k in e}
        o["party"] = party
        o["url"] = urllib.parse.quote(e["url"], safe=":/?#[]@!$&'()*+,;=%~")
        out.append(o)

    counts = {p: sum(1 for o in out if o["place"] == p) for p in PLACES}
    for p, n in counts.items():
        if n < 2:
            bad.append(f"only {n} entries for {p}")
    if len(out) < 100:
        bad.append(f"only {len(out)} entries")
    if bad:
        print(f"{len(bad)} problems, nothing written:")
        print("\n".join("  " + b for b in bad))
        sys.exit(1)

    out.sort(key=lambda o: (o["date"], o["id"]))
    f = DATA / "taxes.json"
    f.write_text(json.dumps({"generated": today.isoformat(), "note": src["note"], "changes": out}, ensure_ascii=False, separators=(",", ":")))
    by = lambda k: dict(sorted({v: sum(1 for o in out if o[k] == v) for v in {o[k] for o in out}}.items()))
    print(f"{len(out)} changes, {out[0]['date']} to {out[-1]['date']}, {len(urls)} source pages checked -> {f.relative_to(ROOT)}")
    print("places", counts)
    print("kinds", by("kind"), "\nstatus", by("status"), "\nparties", by("party"))


if __name__ == "__main__":
    main()
