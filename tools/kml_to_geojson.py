#!/usr/bin/env python3
"""Elections Canada publishes the 2003 Representation Order boundaries only as KMZ or file geodatabase.
Turn the unzipped KML into GeoJSON with each riding's number (FEDNUM) and English name, for mapshaper.

Run:  python3 -I tools/kml_to_geojson.py data-raw/geo/fed2003/doc.kml data-raw/geo/fed2003/fed2003.geojson
"""
import json
import re
import sys


def ring(text):
    return [[float(x) for x in p.split(",")[:2]] for p in text.split()]


def main(src, dst):
    kml = open(src, encoding="utf-8").read()
    feats = []
    for pm in re.findall(r"<Placemark.*?</Placemark>", kml, flags=re.S):
        num = re.search(r"<td>FEDNUM:</td>\s*<td>(\d+)</td>", pm)
        name = re.search(r"<td>ENNAME:</td>\s*<td>(.*?)</td>", pm, flags=re.S)
        if not num:
            continue
        polys = []
        for poly in re.findall(r"<Polygon.*?</Polygon>", pm, flags=re.S):
            outer = re.search(r"<outerBoundaryIs>.*?<coordinates>(.*?)</coordinates>", poly, flags=re.S)
            inner = re.findall(r"<innerBoundaryIs>.*?<coordinates>(.*?)</coordinates>", poly, flags=re.S)
            polys.append([ring(outer.group(1))] + [ring(i) for i in inner])
        feats.append({"type": "Feature", "properties": {"FED_NUM": int(num.group(1)), "NAME": name.group(1).strip()},
                      "geometry": {"type": "MultiPolygon", "coordinates": polys}})
    json.dump({"type": "FeatureCollection", "features": feats}, open(dst, "w"))
    print(f"{len(feats)} ridings -> {dst}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
