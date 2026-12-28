#!/usr/bin/env python3
"""Prime ministers and premiers since 2005, from Wikidata ("position held" with start/end dates), with each
leader's party during their term.

Writes CanVotes/Resources/Data/leaders.json: {"federal": [{name, party, partyName, start, end, qid, img}], "bc": [...]},
oldest first; "end" is empty for whoever is in office now.

    python3 -I tools/fetch_leaders.py
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "CanVotes" / "Resources" / "Data" / "leaders.json"
UA = {"User-Agent": "CanVotes-data/1.0"}
SINCE = "2005-01-01"

OFFICES = {   # Wikidata item for each office
    "federal": "Q839078", "bc": "Q7240349", "ab": "Q3401750", "sk": "Q6578215", "mb": "Q3401758",
    "on": "Q2560704", "qc": "Q2911019", "nb": "Q12270252", "ns": "Q7240360", "pe": "Q7240361",
    "nl": "Q7240356", "yt": "Q12270260", "nt": "Q7240368", "nu": "Q4377222",
}
PLACE = {"federal": "canada", "bc": "british columbia", "ab": "alberta", "sk": "saskatchewan", "mb": "manitoba",
         "on": "ontario", "qc": "quebec", "nb": "new brunswick", "ns": "nova scotia", "pe": "prince edward island",
         "nl": "newfoundland", "yt": "yukon"}
# Parties that have held each office since 2005 (a premier's federal or earlier memberships are ignored).
HELD = {"federal": {"LIB", "CON"}, "bc": {"LIB", "NDP", "CON"}, "ab": {"PC", "NDP", "UCP"}, "sk": {"NDP", "SKP"},
        "mb": {"NDP", "PC"}, "on": {"LIB", "PC"}, "qc": {"LIB", "PQ", "CAQ"}, "nb": {"LIB", "PC"},
        "ns": {"LIB", "PC", "NDP"}, "pe": {"LIB", "PC"}, "nl": {"LIB", "PC"}, "yt": {"LIB", "YP"}}
QUERY = """
SELECT ?office ?person ?personLabel ?start ?end ?party ?partyLabel ?pStart ?pEnd ?img WHERE {
  VALUES ?office { %s }
  ?person p:P39 ?st . ?st ps:P39 ?office .
  OPTIONAL { ?st pq:P580 ?start } OPTIONAL { ?st pq:P582 ?end }
  OPTIONAL { ?person wdt:P18 ?img }
  OPTIONAL { ?person p:P102 ?ps . ?ps ps:P102 ?party .
             OPTIONAL { ?ps pq:P580 ?pStart } OPTIONAL { ?ps pq:P582 ?pEnd } }
  FILTER(!BOUND(?end) || ?end >= "%sT00:00:00Z"^^xsd:dateTime)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en" }
}"""


def party_key(label):
    l = label.lower()
    for words, key in (("progressive conservative", "PC"), ("united conservative", "UCP"),
                       ("saskatchewan party", "SKP"), ("coalition avenir", "CAQ"), ("parti québécois", "PQ"),
                       ("parti quebecois", "PQ"), ("yukon party", "YP"), ("new democratic", "NDP"),
                       ("liberal", "LIB"), ("conservative", "CON"), ("green", "GRN")):
        if words in l:
            return key
    return ""


def main():
    ids = {i: j for j, i in OFFICES.items()}
    q = QUERY % (" ".join(f"wd:{i}" for i in ids), SINCE)
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)
    for attempt in range(3):
        try:
            rows = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90))["results"]["bindings"]
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(15)

    terms = {}   # (jurisdiction, person, start) -> term, with candidate parties
    for r in rows:
        g = lambda k: r.get(k, {}).get("value", "")
        j = ids[g("office").rsplit("/", 1)[1]]
        start, end = g("start")[:10], g("end")[:10]
        if not start:
            continue
        t = terms.setdefault((j, g("person"), start), {"name": g("personLabel"), "start": start, "end": end, "parties": [],
                                                       "qid": g("person").rsplit("/", 1)[1], "img": ""})
        if g("img") and not t["img"]:
            t["img"] = urllib.parse.unquote(g("img").rsplit("/", 1)[1])
        if g("partyLabel") and party_key(g("partyLabel")) in HELD.get(j, ()):
            t["parties"].append((g("partyLabel"), g("pStart")[:10], g("pEnd")[:10]))

    doc = {j: [] for j in OFFICES}
    for (j, _, _), t in terms.items():
        if j in ("nt", "nu"):   # consensus government: premiers have no party
            doc[j].append({"name": t["name"], "party": "NON", "partyName": "Non-partisan",
                           "start": t["start"], "end": t["end"], "qid": t["qid"], "img": t["img"]})
            continue
        # The party they belonged to during the term (memberships without dates count as always),
        # preferring the provincial party ("Ontario Liberal Party") over a federal namesake.
        mid = t["start"]
        fits = [p for p in t["parties"] if (not p[1] or p[1] <= mid) and (not p[2] or p[2] >= mid)] or t["parties"]
        local = [p for p in fits if PLACE[j] in p[0].lower().replace("é", "e")] or fits
        label = max(local, key=lambda p: len(p[0]))[0] if local else ""
        doc[j].append({"name": t["name"], "party": party_key(label) or "OTH", "partyName": label,
                       "start": t["start"], "end": t["end"], "qid": t["qid"], "img": t["img"]})
    for j in doc:
        doc[j].sort(key=lambda t: t["start"])
        seen, out = set(), []
        for t in doc[j]:
            if (t["name"], t["start"]) not in seen:
                seen.add((t["name"], t["start"]))
                out.append(t)
        doc[j] = out
    apply_overrides(doc)
    missing = [j for j, ts in doc.items() if not ts or ts[-1]["end"]]
    for j, ts in doc.items():
        unknown = [t["name"] for t in ts if t["party"] == "OTH"]
        print(f"{j:8} " + "; ".join(f"{t['name']} [{t['party']}] {t['start']}..{t['end'] or 'now'}" for t in ts)
              + (f"  !! party unknown: {unknown}" if unknown else ""))
    if missing:
        sys.exit(f"No current leader found for {missing}; leaders.json not written")
    OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))


def apply_overrides(doc):
    """Corrections where Wikidata is wrong, missing or behind: tools/data/leader_overrides.json (see its note)."""
    f = ROOT / "tools" / "data" / "leader_overrides.json"
    if not f.exists():
        return
    for j, o in json.loads(f.read_text()).items():
        if j.startswith("_") or j not in doc:
            continue
        terms = doc[j]
        for t in terms:
            t.update(o.get("fix", {}).get(t["name"], {}))
        for e in o.get("add", []):
            if any(t["name"] == e["name"] and t["start"][:7] == e["start"][:7] for t in terms):
                continue   # Wikidata has caught up
            terms.append({"qid": "", "img": "", "end": ""} | e)
            print(f"{j}: added {e['name']} from {e['start']} (override)")
        terms.sort(key=lambda t: t["start"])


if __name__ == "__main__":
    main()
