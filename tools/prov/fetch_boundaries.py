#!/usr/bin/env python3
"""Download provincial electoral-district boundaries from the Represent API
(Open North) and save them as a GeoJSON FeatureCollection.

Run from the project root:
    python3 -I tools/prov/fetch_boundaries.py bc ab sk mb

Output: data-raw/geo/prov/<code>/<set>.geojson  (properties.name = district name)
Coordinates are WGS84 lon/lat exactly as served (not simplified).
"""
import json
import os
import sys
import time
import urllib.request

UA = "CanVotes-data/1.0"
BASE = "https://represent.opennorth.ca"
SETS = {
    "bc": "british-columbia-electoral-districts-2023-redistribution",
    "ab": "alberta-electoral-districts-2017",
    "sk": "saskatchewan-electoral-districts-representation-act-2022",
    "mb": "manitoba-electoral-districts-2018",
}
# Boundary-side renames so that properties.name carries the elections agency's
# public spelling.  The untouched Represent name is kept in
# properties.represent_name.
#  ab: the division was renamed Calgary-Bhullar-McCall in 2022 (same boundary).
#  sk: Represent uses em dashes and "Qu'appelle"; Elections Saskatchewan writes
#      hyphens and "Qu'Appelle".
RENAME = {
    "ab": {"Calgary-McCall": "Calgary-Bhullar-McCall"},
    "sk": {"White City\u2014Qu'appelle": "White City-Qu'Appelle"},
}


def public_name(code, name):
    name = RENAME.get(code, {}).get(name, name)
    if code == "sk":
        name = name.replace("\u2014", "-")
    return name


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch(code):
    set_slug = SETS[code]
    out_dir = os.path.join(ROOT, "data-raw", "geo", "prov", code)
    out = os.path.join(out_dir, set_slug + ".geojson")
    if os.path.exists(out):
        print(code, "already present:", out)
        return out
    os.makedirs(out_dir, exist_ok=True)
    feats = []
    url = "%s/boundaries/%s/shape?limit=40" % (BASE, set_slug)
    while url:
        d = get_json(url)
        for o in d["objects"]:
            feats.append({
                "type": "Feature",
                "properties": {"name": public_name(code, o["name"]),
                               "represent_name": o["name"]},
                "geometry": o["shape"],
            })
        nxt = d.get("meta", {}).get("next")
        url = (BASE + nxt) if nxt else None
        print(code, len(feats), "features so far")
        time.sleep(1.0)
    fc = {"type": "FeatureCollection", "name": set_slug, "features": feats}
    tmp = out + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(fc, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, out)
    print(code, "wrote", out, len(feats), "features")
    return out


if __name__ == "__main__":
    for c in sys.argv[1:] or sorted(SETS):
        fetch(c)
