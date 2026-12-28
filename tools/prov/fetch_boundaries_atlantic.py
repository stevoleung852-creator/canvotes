#!/usr/bin/env python3
"""Download Atlantic provincial electoral district shapes from the Represent
API (Open North) and save them as a GeoJSON FeatureCollection.

Run from the project root:
    python3 -I tools/prov/fetch_boundaries_atlantic.py nb ns pe nl

Output: data-raw/geo/prov/<code>/<set>.geojson
    properties.name          = district name as the elections agency spells it
                               (equals the seat "name" in data-build/prov/<code>-<year>.json)
    properties.representName = the name exactly as served by Represent
Geometry is exactly as served (WGS84 lon/lat, not simplified).

Only punctuation/capitalisation differs between the two names:
    nb  identical
    ns  Represent uses an em dash, Elections Nova Scotia a hyphen
    pe  Represent uses " - ", Elections PEI a hyphen without spaces
    nl  Represent uses an em dash, Elections NL " - " (and "Grand Falls-Windsor"),
        plus three capitalisation differences (see NL_SPECIAL)
"""
import json
import os
import sys
import time
import urllib.request

UA = "CanVotes-data/1.0"
BASE = "https://represent.opennorth.ca"
SETS = {
    "nb": "new-brunswick-electoral-districts-2024",
    "ns": "nova-scotia-electoral-districts-2019",
    "pe": "prince-edward-island-electoral-districts-2017",
    "nl": "newfoundland-and-labrador-electoral-districts",
}
NL_SPECIAL = {
    "Cartwright\u2014L'Anse Au Clair": "Cartwright - L'Anse au Clair",
    "Grand Falls\u2014Windsor\u2014Buchans": "Grand Falls-Windsor - Buchans",
    "St. Barbe\u2014L'anse aux Meadows": "St. Barbe - L'Anse aux Meadows",
    "Stephenville\u2014Port Au Port": "Stephenville - Port au Port",
}


def agency_name(code, name):
    """Represent's district name -> the elections agency's spelling."""
    if code == "ns":
        return name.replace("\u2014", "-")
    if code == "pe":
        return name.replace(" - ", "-")
    if code == "nl":
        return NL_SPECIAL.get(name) or name.replace("\u2014", " - ")
    return name


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def fetch(code):
    bset = SETS[code]
    out_dir = os.path.join(ROOT, "data-raw", "geo", "prov", code)
    out = os.path.join(out_dir, bset + ".geojson")
    if os.path.exists(out):
        print(code, "already have", out)
        return
    os.makedirs(out_dir, exist_ok=True)
    feats = []
    url = "%s/boundaries/%s/shape?limit=500" % (BASE, bset)
    while url:
        d = get_json(url)
        for o in d["objects"]:
            feats.append({
                "type": "Feature",
                "properties": {"name": agency_name(code, o["name"]), "representName": o["name"]},
                "geometry": o["shape"],
            })
        nxt = (d.get("meta") or {}).get("next")
        url = (BASE + nxt) if nxt else None
        time.sleep(1)
    feats.sort(key=lambda f: f["properties"]["name"])
    fc = {"type": "FeatureCollection", "source": "%s/boundary-sets/%s/" % (BASE, bset),
          "features": feats}
    tmp = out + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(fc, f, ensure_ascii=False)
    os.replace(tmp, out)
    print(code, len(feats), "features ->", out)


if __name__ == "__main__":
    for c in sys.argv[1:] or sorted(SETS):
        fetch(c)
