#!/usr/bin/env python3
"""Download the electoral-district boundaries used at the latest territorial
general elections (Yukon 2025, NWT 2023, Nunavut 2025).

Run from the project root:  python3 -I tools/prov/fetch_geo_territories.py

For each territory the raw official download is kept untouched and a plain
WGS84 GeoJSON FeatureCollection is written next to it, with `properties.name`
set to the elections agency's spelling of the district (the same string used
as seat `name` in data-build/prov/<code>-<year>.json):

  data-raw/geo/prov/yt/yt-districts.geojson   21 features
  data-raw/geo/prov/nt/nt-districts.geojson   19 features
  data-raw/geo/prov/nu/nu-districts.geojson   22 features

Sources
  yt  GeoYukon (Government of Yukon) ArcGIS layer "Yukon Electoral Districts"
      - the 21 districts of the Electoral District Boundaries Act (2024).
  nt  GNWT Centre for Geomatics ArcGIS layer "Electoral District" (attribute
      ElectoralYear = 2023; data credited to Elections NWT) - 19 districts.
  nu  Elections Nunavut shapefile "Maps of Constituencies - 2025"
      (EN_FUTURE_NU_Constituencies.zip) - the 22 constituencies in force after
      21 Sep 2025.  Only the .shp/.dbf members are read, straight from the zip.

Standard library only.  Downloads are treated as untrusted data.
"""
import json
import os
import struct
import time
import urllib.request
import zipfile

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GEO = os.path.join(ROOT, "data-raw", "geo", "prov")

YT_URL = ("https://mapservices.gov.yk.ca/arcgis/rest/services/GeoYukon/"
          "GY_AdministrativeBoundaries/MapServer/75/query"
          "?where=1%3D1&outFields=*&outSR=4326&f=geojson")
NT_URL = ("https://www.apps.geomatics.gov.nt.ca/arcgis/rest/services/GNWT/"
          "Boundaries_LCC/MapServer/2/query"
          "?where=1%3D1&outFields=*&outSR=4326&f=geojson")
NU_URL = ("https://www.elections.nu.ca/sites/default/files/documents/"
          "EN_FUTURE_NU_Constituencies.zip")

# Boundary-file spelling -> elections agency spelling.
YT_RENAME = {   # GeoYukon spaces its hyphens; the Act and Elections Yukon do not
    "Marsh Lake - Mount Lorne - Golden Horn": "Marsh Lake-Mount Lorne-Golden Horn",
    "Mayo - Tatchun": "Mayo-Tatchun",
    "Watson Lake - Ross River - Faro": "Watson Lake-Ross River-Faro",
}
NT_RENAME = {   # Elections NWT results report: "Tu Nedhé-Wiilideh"
    "Tu Nedhé - Wiilideh": "Tu Nedhé-Wiilideh",
}
# Nunavut shapefile names are upper case ("RANKIN INLET NORTH-CHESTERFIELD
# INLET"); Elections Nunavut's results use title case, which str.title() yields
# for all 22 names.
NU_RENAME = {}


def fetch(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    with open(path, "wb") as f:
        f.write(data)
    time.sleep(1.0)


def write_geojson(path, features, expected):
    names = [f["properties"]["name"] for f in features]
    if len(features) != expected or len(set(names)) != expected:
        raise SystemExit("%s: expected %d distinct districts, got %d (%d distinct)"
                         % (path, expected, len(features), len(set(names))))
    features.sort(key=lambda f: f["properties"]["name"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f,
                  ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    print("wrote %s (%d features)" % (os.path.relpath(path, ROOT), len(features)))


def from_arcgis(raw_path, name_field, rename, extra):
    with open(raw_path, encoding="utf-8") as f:
        raw = json.load(f)
    if raw.get("exceededTransferLimit"):
        raise SystemExit(raw_path + ": server truncated the result")
    feats = []
    for ft in raw["features"]:
        src = ft["properties"][name_field].strip()
        props = {"name": rename.get(src, src), "sourceName": src}
        for k_out, k_in in extra.items():
            props[k_out] = ft["properties"].get(k_in)
        feats.append({"type": "Feature", "properties": props, "geometry": ft["geometry"]})
    return feats


# ---- minimal shapefile reader (polygons, lon/lat) ---------------------------
def read_dbf(data):
    n, hlen, rlen = struct.unpack("<IHH", data[4:12])
    fields, o = [], 32
    while data[o] != 0x0D:
        fields.append((data[o:o + 11].split(b"\0")[0].decode("ascii"), data[o + 16]))
        o += 32
    rows = []
    for i in range(n):
        rec = data[hlen + i * rlen: hlen + (i + 1) * rlen]
        p, row = 1, {}
        for name, length in fields:
            row[name] = rec[p:p + length].decode("utf-8", "replace").strip()
            p += length
        rows.append(row)
    return rows


def ring_area(ring):
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:])) / 2.0


def point_in_ring(pt, ring):
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def read_shp_polygons(data):
    """Yield one GeoJSON geometry per record (shape type 5, Polygon)."""
    if struct.unpack(">i", data[0:4])[0] != 9994:
        raise SystemExit("not a shapefile")
    pos = 100
    while pos < len(data):
        _, clen = struct.unpack(">ii", data[pos:pos + 8])
        rec = data[pos + 8: pos + 8 + clen * 2]
        pos += 8 + clen * 2
        stype = struct.unpack("<i", rec[0:4])[0]
        if stype != 5:
            raise SystemExit("unsupported shape type %d" % stype)
        nparts, npoints = struct.unpack("<ii", rec[36:44])
        parts = list(struct.unpack("<%di" % nparts, rec[44:44 + 4 * nparts]))
        base = 44 + 4 * nparts
        pts = struct.unpack("<%dd" % (2 * npoints), rec[base:base + 16 * npoints])
        pts = [[pts[i], pts[i + 1]] for i in range(0, 2 * npoints, 2)]
        parts.append(npoints)
        rings = [pts[parts[i]:parts[i + 1]] for i in range(nparts)]
        # Shapefile: outer rings clockwise (negative area), holes counter-clockwise.
        outers = [r for r in rings if ring_area(r) < 0]
        holes = [r for r in rings if ring_area(r) >= 0]
        if not outers:                       # degenerate winding: treat all as outers
            outers, holes = rings, []
        polys = [[o] for o in outers]
        for h in holes:
            for poly in polys:
                if point_in_ring(h[0], poly[0]):
                    poly.append(h)
                    break
            else:
                polys.append([h])
        # GeoJSON (RFC 7946) wants outer rings counter-clockwise, holes clockwise.
        polys = [[r[::-1] for r in poly] for poly in polys]
        if len(polys) == 1:
            yield {"type": "Polygon", "coordinates": polys[0]}
        else:
            yield {"type": "MultiPolygon", "coordinates": polys}


def yukon():
    d = os.path.join(GEO, "yt")
    raw = os.path.join(d, "yukon-electoral-districts-2025.geojson")
    fetch(YT_URL, raw)
    feats = from_arcgis(raw, "ELECTORAL_DISTRICT_NAME", YT_RENAME,
                        {"nameFr": "FR_ELECTORAL_DISTRICT_NAME"})
    write_geojson(os.path.join(d, "yt-districts.geojson"), feats, 21)


def nwt():
    d = os.path.join(GEO, "nt")
    raw = os.path.join(d, "nwt-electoral-districts-2023.geojson")
    fetch(NT_URL, raw)
    with open(raw, encoding="utf-8") as f:
        years = {ft["properties"].get("ElectoralYear") for ft in json.load(f)["features"]}
    if years != {2023}:
        raise SystemExit("NWT layer no longer describes the 2023 districts: %r" % years)
    feats = from_arcgis(raw, "ED", NT_RENAME, {"nameFr": "EDFrench"})
    write_geojson(os.path.join(d, "nt-districts.geojson"), feats, 19)


def nunavut():
    d = os.path.join(GEO, "nu")
    raw = os.path.join(d, "EN_FUTURE_NU_Constituencies.zip")
    fetch(NU_URL, raw)
    with zipfile.ZipFile(raw) as z:
        members = {os.path.basename(n).lower(): n for n in z.namelist()}
        shp = z.read(members["en_future_nu_constituencies.shp"])
        dbf = z.read(members["en_future_nu_constituencies.dbf"])
    rows = read_dbf(dbf)
    geoms = list(read_shp_polygons(shp))
    if len(rows) != len(geoms):
        raise SystemExit("Nunavut: %d attribute rows, %d shapes" % (len(rows), len(geoms)))
    feats = []
    for row, geom in zip(rows, geoms):
        src = row["Name_E"]
        name = NU_RENAME.get(src, src.title())
        feats.append({"type": "Feature",
                      "properties": {"name": name, "sourceName": src,
                                     "nameIu": row.get("Name_I") or None,
                                     "nameFr": row.get("Name_Fr") or None,
                                     "nameIkt": row.get("Name_Inu") or None},
                      "geometry": geom})
    write_geojson(os.path.join(d, "nu-districts.geojson"), feats, 22)


if __name__ == "__main__":
    yukon()
    nwt()
    nunavut()
