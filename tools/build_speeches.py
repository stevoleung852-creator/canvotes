#!/usr/bin/env python3
"""Short quotes from the speeches fetch_speeches.py collected -> CanVotes/Resources/Data/speeches.json.

    python3 -I tools/build_speeches.py [--show]

Every quote is one to three whole sentences in a row, word for word. The script picks the ones that say most plainly
where the speaker stands on the policy; tools/data/speech_quotes.json overrides it where a better one was picked by
hand ("12/CON": the quote's exact words, or null to leave that speech out). A quote that isn't in the speech stops the build.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "CanVotes" / "Resources" / "Data"
SPEECHES = ROOT / "data-build" / "speeches.json"
BY_HAND = ROOT / "tools" / "data" / "speech_quotes.json"
OWN = {"LIB": r"liberals|liberal party|liberal government|the government|our government|this government",
       "CON": r"conservatives|conservative party|conservative caucus|official opposition",
       "NDP": r"new democrats|ndp|new democratic party", "BQ": r"bloc québécois|bloc", "GRN": r"greens|green party"}
POSITION = (r"(support(?:s|ing|ed)?|oppos(?:e|es|ed|ing|ition to)|vot(?:e|es|ing) (?:for|against|in favour|yes|no)|in favour of|"
            r"against|cannot support|agrees? (?:with|that)|disagrees? with|call(?:s|ing)? (?:on|for)|believes?|urg(?:e|es|ing)|"
            r"want(?:s)? to|is committed to|are committed to|reject(?:s)?|repeal|scrap|axe)")
OTHERS = re.compile(r"\b(conservatives?|liberals?|ndp|new democrats?|bloc|greens?)\b", re.I)
ABOUT = re.compile(r"\b(this|the|that|our|my) (\w+ ){0,2}(bill|motion|legislation|act|amendments?|measure|policy|program|law)\b|\bBill [CS].\d+", re.I)
REASON = re.compile(r"\b(because|since|would|so that|which means|in order to|to ensure|need to|must|should)\b", re.I)
FILLER = re.compile(r"(mr\. speaker|madam speaker|thank|hon\. member|honou?r to|pleasure|rise today|colleague|splitting my time|\?|standing order|"
                    r"unanimous consent|moved that|I quote|he said|she said|they said|wrote|according to|“|[:;]$)", re.I)
HANGING = re.compile(r"^(this is|that is|that|it|he|she|they|them|these|those|however|but|and|so|also|therefore|as i|as such|for example|in addition|again|moreover|or|then|instead|there)\b", re.I)
STOP = set("the a an of to and in on for with by from that this should would be is are as at or their they people more than not it its which who when if into over under act canada canadian federal government".split())
ABBREV = re.compile(r"\b(Mr|Mrs|Ms|Dr|Hon|St|No|vs|e\.g|i\.e|U\.S|a\.m|p\.m|Jr|Sr)\.$")


def sentences(par):
    out, cur = [], ""
    for bit in re.split(r"(?<=[.!?])\s+(?=[\"“A-Z0-9])", par):
        cur = f"{cur} {bit}".strip()
        if not ABBREV.search(cur):
            out.append(cur)
            cur = ""
    return out + ([cur] if cur else [])


def clean(par):
    return re.sub(r"^(He|She|They) said:\s*", "", par.strip())


def best(paras, party, words):
    """(score, quote): the lines where the speaker says what they or their party think, and ideally why."""
    own = re.compile(rf"\b(i|we|{OWN[party]})\b[^.]{{0,45}}\b{POSITION}\b", re.I)
    top, seen = (-99, None), 0
    for p in map(clean, paras):
        ss = sentences(p)
        for i in range(len(ss)):
            for k in (1, 2, 3):
                q = " ".join(ss[i:i + k])
                if i + k > len(ss) or not 100 <= len(q) <= 340:
                    continue
                low = q.lower()
                others = [x for x in OTHERS.findall(q) if not re.search(rf"\b({OWN[party]})\b", x, re.I)]
                score = 5 * bool(own.search(q)) + 2 * bool(ABOUT.search(q)) + bool(REASON.search(q)) \
                    + 1.5 * min(3, sum(w in low for w in words)) - 1.5 * len(others) - 4 * len(FILLER.findall(q)) \
                    - 2.5 * bool(HANGING.match(q)) - 0.4 * (k - 1) - (seen + i) / 40
                top = max(top, (score, q), key=lambda t: t[0])
        seen += len(ss)
    return top


def main():
    speeches = json.loads(SPEECHES.read_text())
    policies = {str(p["id"]): p for p in json.loads((DATA / "policies.json").read_text())["policies"]}
    hand = json.loads(BY_HAND.read_text()) if BY_HAND.exists() else {}
    out, n, bad = {}, 0, []
    for pid, items in speeches.items():
        if pid not in policies:
            continue
        p = policies[pid]
        words = {w for w in re.findall(r"[a-z]{4,}", f"{p['name']} {p['description']}".lower()) if w not in STOP}
        rows = []
        for party in dict.fromkeys(x["party"] for x in items):
            k = f"{pid}/{party}"
            mine = [x for x in items if x["party"] == party]
            if k in hand:
                q, score = hand[k], 0
                s = next((x for x in mine if q and any(q in clean(y) for y in x["paras"])), mine[0])
            else:
                # The earliest speech wins unless a later one is a good deal clearer.
                picks = [(best(x["paras"], party, words), i, x) for i, x in enumerate(mine)]
                (score, q), _, s = max(picks, key=lambda t: t[0][0] - t[1] * 0.75)
            if not q:
                continue
            if not any(q in clean(x) for x in s["paras"]):
                bad.append(k)
                continue
            rows.append({"name": s["name"], "party": s["party"], "of": s["of"], "date": s["date"],
                         "debate": s["debate"] + (f" ({s['bill']})" if s["bill"] and s["bill"] not in s["debate"] else ""),
                         "quote": q, "url": s["url"]})
            if "--show" in sys.argv:
                print(f"{k}{'*' if k in hand else ''} {score:.0f} {s['name']}: {q}")
        if rows:
            out[pid] = rows
            n += len(rows)
    if bad:
        sys.exit(f"these quotes aren't word for word in the speech: {bad}")
    (DATA / "speeches.json").write_text(json.dumps({"source": "House of Commons Debates (Hansard)", "policies": out},
                                                   ensure_ascii=False, separators=(",", ":")))
    print(f"{n} quotes on {len(out)} policies; without any: {[int(k) for k in policies if k not in out] or '-'}")


if __name__ == "__main__":
    main()
