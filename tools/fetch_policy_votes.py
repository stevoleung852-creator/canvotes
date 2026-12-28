#!/usr/bin/env python3
"""Download the House of Commons votes that tools/data/policies.json refers to (run with python3 -I).

For each session: its vote list (data-raw/commons/<session>/votes.xml), and for each vote a policy uses, how each
MP voted (votes/<n>.xml) and its web page's sponsor and motion text (meta/<n>.json), plus the session's bills
(bills.json, LEGISinfo). Votes from the current session come from fetch_commons.py.
"""
import importlib.util, json, pathlib, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data-raw" / "commons"
spec = importlib.util.spec_from_file_location("fetch_commons", ROOT / "tools" / "fetch_commons.py")
fc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fc)
CURRENT = "45-1"


def main():
    refs = sorted({(v["s"], v["n"]) for p in json.loads((ROOT / "tools/data/policies.json").read_text())["policies"] for v in p["votes"]})
    new = 0
    for s, n in refs:
        if s == CURRENT:
            continue
        folder = RAW / s
        for sub in ("votes", "meta"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        if not (folder / "votes.xml").exists():
            (folder / "votes.xml").write_bytes(fc.get(f"{fc.BASE}/votes/xml?s={s}"))
            time.sleep(1)
        if not (folder / "bills.json").exists():
            (folder / "bills.json").write_bytes(fc.get(f"https://www.parl.ca/legisinfo/en/bills/json?parlsession={s}"))
            time.sleep(1)
        path = f"{fc.BASE}/votes/{s.replace('-', '/')}/{n}"
        x, j = folder / "votes" / f"{n}.xml", folder / "meta" / f"{n}.json"
        if not x.exists():
            x.write_bytes(fc.get(path + "/xml"))
            time.sleep(0.5)
            new += 1
        if not j.exists():
            j.write_text(json.dumps(fc.page_meta(fc.get(path).decode("utf-8", "replace")), ensure_ascii=False))
            time.sleep(0.5)
    print(f"{len(refs)} votes used by policies ({new} new)")


if __name__ == "__main__":
    main()
