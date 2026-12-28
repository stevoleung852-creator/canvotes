#!/usr/bin/env python3
"""Riding shapes for EARLIER Atlantic, Yukon, NWT and Nunavut elections (maps that have since been replaced),
made ready for tools/build_geo_prov.sh.

Run from the project root:
    python3 -I tools/prov/history_boundaries_atlantic.py            # all
    python3 -I tools/prov/history_boundaries_atlantic.py nb2006 yt2008

Each set is named after the province and the year of the redistribution. Output, under data-raw/geo/prov/<code>/:
    <set>.geojson     sets from Represent, and Nunavut's own file (longitude/latitude)
    <set>.names.csv   sets from a shapefile with a projected map: the shapefile is used as it is, and this
                      table gives the official name for each name in it
`name` is the riding's official name at the last election held on that map; `fileName` is the source's spelling.

Sources
  nb2006 nb2013 ns2012 pe2006 nl2006   Represent (represent.opennorth.ca, Open North), copies of files from the
                                       provinces' elections agencies
  ns2003 nt2006 yt2008                 shapefiles kept in Open North's public repository (represent-canada-data),
                                       from Elections Nova Scotia, the GNWT Centre for Geomatics and GeoYukon
  nu2011                               Elections Nunavut, "Maps of Constituencies - 2013 to present"
Not found anywhere as a digital file: Yukon's 2002 map (2006 election) and Nunavut's 1999 map (2008 election).
"""
import csv
import json
import os
import re
import struct
import sys
import time
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fetch_geo_territories import read_dbf, read_shp_polygons  # noqa: E402

UA = "CanVotes-data/1.0"
GEO = os.path.join(ROOT, "data-raw", "geo", "prov")
REPRESENT = "https://represent.opennorth.ca"
REPO = "https://raw.githubusercontent.com/opennorth/represent-canada-data/"
OCD = "master/boundaries/ocd-division/country:ca/territory:"
NUNAVUT = "https://www.elections.nu.ca/sites/default/files/documents/EN_PRESENT_2013_Present_NU_Constituencies.zip"

# set -> (province, ridings, Represent boundary set). New Brunswick's 2013 map is filed three times, as used in
# 2014, 2018 and 2020; the 2020 file has the ridings' final names.
FROM_REPRESENT = {
    "nb2006": ("nb", 55, "new-brunswick-electoral-districts-2006"),
    "nb2013": ("nb", 49, "new-brunswick-electoral-districts-2020"),
    "ns2012": ("ns", 51, "nova-scotia-electoral-districts-2012"),
    "pe2006": ("pe", 27, "prince-edward-island-electoral-districts-2006"),
    "nl2006": ("nl", 48, "newfoundland-and-labrador-electoral-districts-2006"),
}
# set -> (province, ridings, folder and file name, name field, where the parts are, parts)
FROM_SHAPEFILE = {
    "ns2003": ("ns", 52, "2003/ProvincialDistricts", "DISTRICT", REPO + "f6db798b7e/ns/ed/",
               ("shp", "shx", "DBF", "prj")),
    "nt2006": ("nt", 19, "2006/BND_LEG_ElectoralDistricts", "ED", REPO + OCD + "nt/2013/",
               ("shp", "shx", "dbf", "prj")),
    "yt2008": ("yt", 19, "2008/Yukon_Electoral_Districts_2015", "ELECT_NAME", REPO + OCD + "yt/",
               ("shp", "shx", "dbf", "prj", "cpg")),
}
# Spellings that differ from the elections agency's.
OFFICIAL = {
    "nb2006": {"Miramichi-Bay-Neguac": "Miramichi Bay-Neguac", "Moncton Crescent": "Moncton-Crescent"},
    "nt2006": {"Mackenzie-Delta": "Mackenzie Delta"},
    "pe2006": {"Georgetown\u2014St Peters": "Georgetown-St. Peters"},
    "nl2006": {"Ths Isles of Notre Dame": "The Isles of Notre Dame",
               "Grand Falls-Windsor/Buchans": "Grand Falls-Windsor - Buchans",
               "Grand Falls-Windsor-Green Bay South": "Grand Falls-Windsor - Green Bay South",
               "Cartwright-L'Anse au Clair": "Cartwright - L'Anse au Clair"},
}


def official(sid, name):
    return OFFICIAL.get(sid, {}).get(name) or name.replace("\u2014", "-")


def get(url, path):
    """Download once; later runs use the file already there."""
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=240) as r:
        data = r.read()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    time.sleep(1)


def check(sid, names, count):
    if len(names) != count or len(set(names)) != count:
        raise SystemExit("%s: expected %d different ridings, got %d (%d different)"
                         % (sid, count, len(names), len(set(names))))


def write_geojson(sid, code, count, shapes):
    feats = [{"type": "Feature", "properties": {"name": official(sid, n), "fileName": n}, "geometry": g}
             for n, g in sorted(shapes, key=lambda s: s[0])]
    check(sid, [f["properties"]["name"] for f in feats], count)
    path = os.path.join(GEO, code, sid + ".geojson")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": feats}, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    print("%s: %d ridings -> %s" % (sid, count, os.path.relpath(path, ROOT)))


def from_represent(sid):
    code, count, bset = FROM_REPRESENT[sid]
    cache = os.path.join(GEO, code, "raw", bset + ".json")
    if not os.path.exists(cache):
        shapes, url = [], "%s/boundaries/%s/shape?limit=500" % (REPRESENT, bset)
        while url:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=240) as r:
                d = json.load(r)
            shapes += [{"name": o["name"], "shape": o["shape"]} for o in d["objects"]]
            url = REPRESENT + d["meta"]["next"] if (d.get("meta") or {}).get("next") else None
            time.sleep(1)
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache + ".part", "w", encoding="utf-8") as f:
            json.dump(shapes, f, ensure_ascii=False)
        os.replace(cache + ".part", cache)
    with open(cache, encoding="utf-8") as f:
        write_geojson(sid, code, count, [(o["name"], o["shape"]) for o in json.load(f)])


def dbf_column(path, field):
    """One text column of a dBase table (UTF-8, or Latin-1 in the older files)."""
    with open(path, "rb") as f:
        data = f.read()
    count, head, size = struct.unpack("<IHH", data[4:12])
    o, start = 32, 1
    while data[o] != 0x0D:
        name, length = data[o:o + 11].split(b"\0")[0].decode("ascii"), data[o + 16]
        if name == field:
            cells = [data[head + i * size + start:][:length] for i in range(count)]
            try:
                return [c.decode("utf-8").strip() for c in cells]
            except UnicodeDecodeError:
                return [c.decode("latin-1").strip() for c in cells]
        start, o = start + length, o + 32
    raise SystemExit("%s has no column %s" % (path, field))


def from_shapefile(sid):
    code, count, stem, field, base, parts = FROM_SHAPEFILE[sid]
    path = os.path.join(GEO, code, stem)
    for ext in parts:
        get(base + os.path.basename(stem) + "." + ext, path + "." + ext)
    names = dbf_column(path + "." + next(p for p in parts if p.lower() == "dbf"), field)
    check(sid, [official(sid, n) for n in names], count)
    out = os.path.join(GEO, code, sid + ".names.csv")
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["fileName", "name"])
        w.writerows([n, official(sid, n)] for n in sorted(names))
    print("%s: %d ridings -> %s" % (sid, count, os.path.relpath(out, ROOT)))


def nunavut():
    path = os.path.join(GEO, "nu", "2011", "EN_PRESENT_2013_Present_NU_Constituencies.zip")
    get(NUNAVUT, path)
    with zipfile.ZipFile(path) as z:
        members = {re.sub(r".*/", "", n).lower().rsplit(".", 1)[1]: n for n in z.namelist() if n.count(".") == 1}
        rows, shapes = read_dbf(z.read(members["dbf"])), list(read_shp_polygons(z.read(members["shp"])))
    # The file has the names in capitals; Elections Nunavut's results use title case.
    write_geojson("nu2011", "nu", 22, [(r["Name_E"].title(), g) for r, g in zip(rows, shapes)])


def main():
    for sid in sys.argv[1:] or [*FROM_REPRESENT, *FROM_SHAPEFILE, "nu2011"]:
        if sid in FROM_REPRESENT:
            from_represent(sid)
        elif sid in FROM_SHAPEFILE:
            from_shapefile(sid)
        elif sid == "nu2011":
            nunavut()
        else:
            raise SystemExit("Unknown set " + sid)


if __name__ == "__main__":
    main()
