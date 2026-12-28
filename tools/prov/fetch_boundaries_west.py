#!/usr/bin/env python3
"""Download the riding boundaries used at EARLIER elections in British Columbia, Alberta, Saskatchewan and
Manitoba (the current maps come from fetch_boundaries.py).

Run from the project root:
    python3 -I tools/prov/fetch_boundaries_west.py            # all
    python3 -I tools/prov/fetch_boundaries_west.py bc1999 sk2002

    set      used at                 source
    bc1999   2005 (and 2001)         Elections BC voting-area shapefiles of Oct 2004, one per district, from the
                                     Internet Archive's copy of elections.bc.ca/map/04GIS/ (Dec 2007)
    bc2008   2009, 2013              Represent (Open North)
    bc2015   2017, 2020              Represent
    ab2003   2008 (and 2004)         Government of Alberta geospatial service, "Provincial Electoral Division -
                                     Historical 2003" (Open Government Licence - Alberta)
    ab2010   2012, 2015              Represent
    sk2002   2007, 2011 (and 2003)   Represent
    sk2012   2016, 2020              Represent
    mb2008   2011, 2016              Represent

Manitoba's 1998 map (1999, 2003 and 2007 elections) is not here: no digital boundary file was found, only PDF maps.

Output: data-raw/geo/prov/<province>/<set>.geojson, WGS84, each feature with "name", the riding's name as the elections
agency spells it (Saskatchewan's sets come with long dashes, its agency uses hyphens). A riding can have several
features (bc1999 is made of voting areas); build_geo_prov.sh joins them.
"""
import io
import json
import math
import os
import struct
import sys
import time
import urllib.request
import zipfile

UA = "CanVotes-data/1.0"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(ROOT, "data-raw", "geo", "prov")
REPRESENT = "https://represent.opennorth.ca"
AB_URL = ("https://geospatial.alberta.ca/titan/rest/services/boundary/goa_administrative_area/MapServer/5/query"
          "?where=1%3D1&outFields=EDNUMBER,EDNAME&returnGeometry=true&outSR=4326&f=geojson")
WAYBACK = "https://web.archive.org/web/20071215id_/http://www.elections.bc.ca/map/04GIS/%s.exe"

# set -> (Represent slug, or None if it has its own reader below; number of ridings)
SETS = {
    "bc1999": (None, 79),
    "bc2008": ("british-columbia-electoral-districts-2008-redistribution", 85),
    "bc2015": ("british-columbia-electoral-districts-2015-redistribution", 87),
    "ab2003": (None, 83),
    "ab2010": ("alberta-electoral-districts-2010", 87),
    "sk2002": ("saskatchewan-electoral-districts-representation-act-2002", 58),
    "sk2012": ("saskatchewan-electoral-districts-representation-act-2012", 61),
    "mb2008": ("manitoba-electoral-districts-2008", 57),
}

# Spellings the agencies use where the boundary file's differs by more than the dash.
SPELLING = {"Regina Qu'appelle Valley": "Regina Qu'Appelle Valley", "La Verendrye": "La Vérendrye"}

# Elections BC's codes for the 79 districts of the 1999 map (ED_ABBREVIATION and ED_NAME in its results file).
BC1999 = {
    "abc": "Abbotsford-Clayburn", "abm": "Abbotsford-Mount Lehman", "alq": "Alberni-Qualicum",
    "bls": "Bulkley Valley-Stikine", "bne": "Burnaby-Edmonds", "bnn": "Burnaby North", "bnw": "Burnaby-Willingdon",
    "bur": "Burquitlam", "cbn": "Cariboo North", "cbs": "Cariboo South", "chk": "Chilliwack-Kent",
    "chs": "Chilliwack-Sumas", "clr": "Columbia River-Revelstoke", "cmx": "Comox Valley",
    "cqm": "Coquitlam-Maillardville", "cwl": "Cowichan-Ladysmith", "dln": "Delta North", "dls": "Delta South",
    "ekt": "East Kootenay", "esm": "Esquimalt-Metchosin", "fla": "Fort Langley-Aldergrove", "kam": "Kamloops",
    "kat": "Kamloops-North Thompson", "kll": "Kelowna-Lake Country", "klm": "Kelowna-Mission", "lly": "Langley",
    "mjf": "Malahat-Juan de Fuca", "mrm": "Maple Ridge-Mission", "mrp": "Maple Ridge-Pitt Meadows",
    "nan": "Nanaimo", "nap": "Nanaimo-Parksville", "nel": "Nelson-Creston", "new": "New Westminster",
    "noc": "North Coast", "noi": "North Island", "nvl": "North Vancouver-Lonsdale",
    "nvs": "North Vancouver-Seymour", "obg": "Oak Bay-Gordon Head", "okv": "Okanagan-Vernon",
    "okw": "Okanagan-Westside", "pcn": "Peace River North", "pcs": "Peace River South",
    "pen": "Penticton-Okanagan Valley", "pkm": "Port Coquitlam-Burke Mountain", "pmw": "Port Moody-Westwood",
    "por": "Powell River-Sunshine Coast", "prm": "Prince George-Mount Robson", "prn": "Prince George North",
    "pro": "Prince George-Omineca", "rcc": "Richmond Centre", "rce": "Richmond East", "rcs": "Richmond-Steveston",
    "san": "Saanich North and the Islands", "sas": "Saanich South", "shu": "Shuswap", "skn": "Skeena",
    "src": "Surrey-Cloverdale", "srg": "Surrey-Green Timbers", "srn": "Surrey-Newton",
    "srp": "Surrey-Panorama Ridge", "srt": "Surrey-Tynehead", "swh": "Surrey-Whalley", "swr": "Surrey-White Rock",
    "vbu": "Vancouver-Burrard", "vfa": "Vancouver-Fairview", "vfv": "Vancouver-Fraserview",
    "vha": "Vancouver-Hastings", "vke": "Vancouver-Kensington", "vki": "Vancouver-Kingsway",
    "vla": "Vancouver-Langara", "vmp": "Vancouver-Mount Pleasant", "vpg": "Vancouver-Point Grey",
    "vql": "Vancouver-Quilchena", "vtb": "Victoria-Beacon Hill", "vth": "Victoria-Hillside",
    "wkb": "West Kootenay-Boundary", "wvc": "West Vancouver-Capilano", "wvg": "West Vancouver-Garibaldi",
    "yal": "Yale-Lillooet",
}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                data = r.read()
            time.sleep(1.0)
            return data
        except OSError as e:
            print("  retry", url, e)
            time.sleep(15 * (attempt + 1))
    sys.exit("could not download " + url)


def feature(name, geometry):
    name = name.replace("—", "-").replace("–", "-")
    return {"type": "Feature", "properties": {"name": SPELLING.get(name, name)}, "geometry": geometry}


def represent(code):
    slug, _ = SETS[code]
    feats, url = [], "%s/boundaries/%s/shape?limit=20" % (REPRESENT, slug)
    while url:
        d = json.loads(get(url).decode("utf-8"))
        feats += [feature(o["name"], o["shape"]) for o in d["objects"]]
        nxt = d.get("meta", {}).get("next")
        url = REPRESENT + nxt if nxt else None
        print(code, len(feats), "ridings so far")
    return feats


def alberta_2003():
    return [feature(f["properties"]["EDNAME"], f["geometry"]) for f in json.loads(get(AB_URL).decode("utf-8"))["features"]]


# BC Albers (the projection each file's .prj names) back to longitude and latitude: Snyder, "Map Projections: A Working
# Manual", equations 14-3 to 14-19, on the GRS 80 ellipsoid.
_A, _E2 = 6378137.0, 0.00669438002290
_E = math.sqrt(_E2)


def _q(phi):
    s = math.sin(phi)
    return (1 - _E2) * (s / (1 - _E2 * s * s) - math.log((1 - _E * s) / (1 + _E * s)) / (2 * _E))


def _m(phi):
    return math.cos(phi) / math.sqrt(1 - _E2 * math.sin(phi) ** 2)


_P0, _P1, _P2 = (math.radians(d) for d in (45.0, 50.0, 58.5))
_N = (_m(_P1) ** 2 - _m(_P2) ** 2) / (_q(_P2) - _q(_P1))
_C = _m(_P1) ** 2 + _N * _q(_P1)
_RHO0 = _A * math.sqrt(_C - _N * _q(_P0)) / _N


def bc_albers_to_lonlat(x, y):
    x, dy = x - 1000000.0, _RHO0 - y
    q = (_C - (x * x + dy * dy) * _N * _N / (_A * _A)) / _N
    phi = math.asin(q / 2)
    for _ in range(6):
        s = math.sin(phi)
        phi += (1 - _E2 * s * s) ** 2 / (2 * math.cos(phi)) * (
            q / (1 - _E2) - s / (1 - _E2 * s * s) + math.log((1 - _E * s) / (1 + _E * s)) / (2 * _E))
    return [round(-126.0 + math.degrees(math.atan2(x, dy) / _N), 6), round(math.degrees(phi), 6)]


def area(ring):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:])) / 2


def inside(pt, ring):
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > pt[1]) != (y2 > pt[1]) and pt[0] < (x2 - x1) * (pt[1] - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def read_polygons(shp):
    """The polygons of an ESRI shapefile, each as [outer ring, hole, ...]. Outer rings run clockwise."""
    pos, polys = 100, []
    while pos < len(shp):
        size = struct.unpack_from(">i", shp, pos + 4)[0] * 2
        rec = shp[pos + 8:pos + 8 + size]
        pos += 8 + size
        if struct.unpack_from("<i", rec)[0] != 5:
            continue
        n_parts, n_pts = struct.unpack_from("<2i", rec, 36)
        starts = struct.unpack_from("<%di" % n_parts, rec, 44) + (n_pts,)
        xy = struct.unpack_from("<%dd" % (2 * n_pts), rec, 44 + 4 * n_parts)
        rings = [[(xy[2 * i], xy[2 * i + 1]) for i in range(a, b)] for a, b in zip(starts, starts[1:])]
        outer = [[r] for r in rings if area(r) < 0]
        for hole in (r for r in rings if area(r) > 0):
            around = [p for p in outer if inside(hole[0], p[0])]
            if around:
                min(around, key=lambda p: -area(p[0])).append(hole)
        polys += outer
    return polys


def bc_1999():
    folder = os.path.join(RAW, "bc", "bc1999")
    os.makedirs(folder, exist_ok=True)
    feats = []
    for code, name in BC1999.items():
        exe = os.path.join(folder, code + ".exe")   # a self-extracting zip: read as a zip, never run
        if not os.path.exists(exe):
            data = get(WAYBACK % ("prn_5" if code == "prn" else code))
            zipfile.ZipFile(io.BytesIO(data))
            with open(exe, "wb") as f:
                f.write(data)
            print("bc1999", code, len(data))
            time.sleep(5)   # the Internet Archive turns away faster requests
        z = zipfile.ZipFile(exe)
        shp = [n for n in z.namelist() if n.endswith(".shp") and "_pts_" not in n]
        if len(shp) != 1 or b'PROJCS["BC Albers"' not in z.read(shp[0][:-3] + "prj"):
            sys.exit("unexpected contents in " + exe)
        polys = read_polygons(z.read(shp[0]))
        feats.append(feature(name, {"type": "MultiPolygon", "coordinates":
                                    [[[bc_albers_to_lonlat(*pt) for pt in ring] for ring in p] for p in polys]}))
    return feats


OWN = {"bc1999": bc_1999, "ab2003": alberta_2003}


def main():
    for code in sys.argv[1:] or SETS:
        d = os.path.join(RAW, code[:2])
        os.makedirs(d, exist_ok=True)
        out = os.path.join(d, code + ".geojson")
        if os.path.exists(out):
            print(code, "already present:", out)
            continue
        feats = OWN[code]() if code in OWN else represent(code)
        names = {f["properties"]["name"] for f in feats}
        if len(names) != SETS[code][1]:
            sys.exit("%s: %d ridings, expected %d" % (code, len(names), SETS[code][1]))
        with open(out + ".part", "w", encoding="utf-8") as f:
            json.dump({"type": "FeatureCollection", "features": feats}, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(out + ".part", out)
        print(code, "wrote", out, len(names), "ridings")


if __name__ == "__main__":
    main()
