#!/usr/bin/env python3
"""Photos of prime ministers and premiers (leaders.json), sitting MPs (commons.json) and senators (senate.json), from Wikimedia Commons (freely licensed), found via
Wikidata. People with no free photo are skipped; the app then shows their initials.

Crops each photo to a small square with macOS's sips. Downloads are cached in
data-raw/photos/ and only redone when the Commons file changes. Writes CanVotes/Resources/Data/photos.json
(images inline as base64, with the photographer and licence for each, which the app shows as a credit).

    python3 -I tools/fetch_leaders.py && python3 -I tools/fetch_photos.py
"""
import base64
import html
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "CanVotes" / "Resources" / "Data"
CACHE = ROOT / "data-raw" / "photos"
OUT = DATA / "photos.json"
UA = {"User-Agent": "CanVotes-data/1.0"}
SIZE = 128        # px square; shown at up to ~56pt, cropped to a circle
PROCESS = 2       # bump to redo every cached photo after changing how they're cropped


def key(name):
    """How the app looks people up: lower-case ASCII words of the name."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z ]+", " ", s).split())


def get_json(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return json.load(r)
        except Exception:
            if attempt == 3:
                raise
            time.sleep(10 * (attempt + 1))


class RateLimited(Exception):
    """Wikimedia is still refusing after a long wait: stop asking and pick the rest up on the next run."""


def get_bytes(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            wait = e.headers.get("Retry-After", "")
            wait = max(int(wait) if wait.isdigit() else 0, 60 * (attempt + 1))
            print(f"rate limited; asked to wait {e.headers.get('Retry-After')} s, waiting {wait} s", flush=True)
            if attempt == 2 or wait > 900:
                raise RateLimited(f"still limited (Retry-After {e.headers.get('Retry-After')})")
            time.sleep(wait)


def square(raw):
    """Crop to a square from near the top (portraits put the face there) and shrink to SIZE px.
    Uses macOS's sips, so nothing needs installing."""
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in", Path(tmp) / "out.jpg"
        src.write_bytes(raw)
        info = subprocess.run(["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", str(src)],
                              capture_output=True, text=True, check=True).stdout
        w = int(re.search(r"pixelWidth: (\d+)", info).group(1))
        h = int(re.search(r"pixelHeight: (\d+)", info).group(1))
        side = min(w, h)
        top = 0 if h <= w else min(int(h * 0.04), h - side)
        subprocess.run(["/usr/bin/sips", "-c", str(side), str(side), "--cropOffset", str(top), str((w - side) // 2),
                        "-z", str(SIZE), str(SIZE), "-s", "format", "jpeg", "-s", "formatOptions", "62",
                        str(src), "--out", str(dst)], capture_output=True, check=True)
        return dst.read_bytes()


def find_on_wikidata(name):
    """(qid, image file) for a leader added by hand: the Canadian politician of that exact name, if there's one."""
    url = ("https://www.wikidata.org/w/api.php?action=wbsearchentities&language=en&format=json&limit=5&search="
           + urllib.parse.quote(name))
    hits = [h for h in get_json(url).get("search", [])
            if h.get("label") == name and "politician" in h.get("description", "").lower()
            and any(w in h.get("description", "").lower() for w in ("canad", "yukon", "nunavut", "northwest"))]
    time.sleep(2)
    if len(hits) != 1:
        return None, None
    qid = hits[0]["id"]
    claims = get_json(f"https://www.wikidata.org/w/api.php?action=wbgetclaims&format=json&property=P18&entity={qid}")
    time.sleep(2)
    imgs = claims.get("claims", {}).get("P18", [])
    return qid, (imgs[0]["mainsnak"]["datavalue"]["value"] if imgs else None)


def sitting():
    """[(name in our data, qid, image file or None)] for every sitting MP and senator Wikidata knows."""
    found = []
    for file, position, extra in (("commons.json", "Q15964890", "pq:P2937 wd:Q134270611"),
                                  ("senate.json", "Q18524027", "")):
        query = f"""SELECT ?p ?pLabel ?img ?ridingLabel WHERE {{ ?p p:P39 ?st . ?st ps:P39 wd:{position} {"; " + extra if extra else ""} .
          FILTER NOT EXISTS {{ ?st pq:P582 ?end }} OPTIONAL {{ ?p wdt:P18 ?img }} OPTIONAL {{ ?st pq:P768 ?riding }}
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,fr,mul". }} }}"""
        rows = get_json("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(query))["results"]["bindings"]
        val = lambda r, k: r.get(k, {}).get("value", "")
        people = {}   # qid -> (label, image, riding)
        for r in rows:
            img = urllib.parse.unquote(val(r, "img").rsplit("/", 1)[-1]).replace("_", " ")
            people.setdefault(val(r, "p").rsplit("/", 1)[-1], (val(r, "pLabel"), img, val(r, "ridingLabel")))
        by_name = {}
        for qid, (label, _, _) in people.items():
            by_name.setdefault(key(label), []).append(qid)
        missing = []
        for m in json.loads((DATA / file).read_text())["people"]:
            hits = by_name.get(key(m["name"]), [])
            if not hits:   # "Judy A. Sgro" is "Judy Sgro" there; same surname plus the same first name or riding settles it
                words = key(m["name"]).split()
                hits = [q for q, (label, _, riding) in people.items() if key(label).split()[-1:] == words[-1:]
                        and (key(label).split()[0] == words[0] or (riding and key(riding) == key(m["riding"])))]
            if len(hits) == 1:
                found.append((m["name"], hits[0], people[hits[0]][1] or None))
            else:
                missing.append(m["name"])
        print(f"{file}: {len(missing)} not matched on Wikidata: {missing}")
        time.sleep(2)
    return found


def commons_meta(files):
    """File name -> {credit, license, licenseURL, page, sha1, thumb} from Commons.
    Wikimedia asks scripts to download thumbnails in its standard widths, not original files. A picture narrower
    than the width asked for comes back as the original, so those are asked for again at the next width down."""
    out = {}
    for width in (330, 250, 120):
        left = [f for f in files if "/thumb/" not in out.get(f, {}).get("thumb", "")]
        out.update(commons_meta_at(left, width))
    return out


def commons_meta_at(files, width):
    out = {}
    for i in range(0, len(files), 40):
        titles = "|".join("File:" + f for f in files[i:i + 40])
        url = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&prop=imageinfo"
               f"&iiprop=extmetadata|sha1|url|user&iiurlwidth={width}&titles=" + urllib.parse.quote(titles))
        q = get_json(url)["query"]
        back = {n["to"]: n["from"] for n in q.get("normalized", [])}
        for page in q["pages"].values():
            info = (page.get("imageinfo") or [{}])[0]
            m = info.get("extmetadata", {})
            val = lambda k: html.unescape(re.sub(r"<[^>]+>", "", m.get(k, {}).get("value", ""))).strip()
            title = page.get("title", "")
            fname = back.get(title, title).removeprefix("File:")
            artist = re.sub(r"\s+", " ", val("Artist"))[:80]
            uploader = info.get("user", "").split("~")[0]     # some old pages name nobody else
            out[fname] = {"credit": artist or val("Credit")[:80] or (f"uploaded by {uploader}" if uploader else ""), "license": val("LicenseShortName"),
                          "licenseURL": val("LicenseUrl"), "page": info.get("descriptionurl", ""),
                          "sha1": info.get("sha1", ""), "thumb": info.get("thumburl", "")}
        time.sleep(4)
    return out


def main():
    matched = {}   # qid -> ({qid, img, label}, names)
    no_photo = []
    for terms in json.loads((DATA / "leaders.json").read_text()).values():
        for t in terms:
            qid, img = t.get("qid"), t.get("img")
            if not qid:
                known = next((c for c, names in matched.values() if t["name"] in names), None)
                if known:
                    continue
                qid, img = find_on_wikidata(t["name"])
                print(f"looked up {t['name']}: {qid or 'not found'}{'' if img else ' (no photo)'}")
            if qid and img:
                img = img.replace("_", " ")
                matched.setdefault(qid, ({"qid": qid, "img": img, "label": t["name"]}, set()))[1].add(t["name"])
            else:
                no_photo.append(t["name"])

    for name, qid, img in sitting():
        if img:
            matched.setdefault(qid, ({"qid": qid, "img": img, "label": name}, set()))[1].add(name)
        else:
            no_photo.append(name)

    CACHE.mkdir(parents=True, exist_ok=True)
    index_file = CACHE / "index.json"
    cache = json.loads(index_file.read_text()) if index_file.exists() else {}
    meta = commons_meta(sorted({c["img"] for c, _ in matched.values()}))

    photos, downloaded = [], 0
    limited, skipped = False, []
    for qid, (c, names) in sorted(matched.items()):
        m = meta.get(c["img"])
        if not m or not m["license"]:
            no_photo.append(c["label"])
            continue   # no licence information: don't use it
        jpg = CACHE / f"{qid}.jpg"
        cached = cache.get(qid, {})
        if cached.get("sha1") != m["sha1"] or cached.get("v") != PROCESS or not jpg.exists():
            if not m["thumb"]:
                continue
            if limited:
                skipped.append(c["label"])
                continue
            try:
                jpg.write_bytes(square(get_bytes(m["thumb"])))
            except RateLimited as e:
                print("STOPPED DOWNLOADING:", e, flush=True)
                limited = True
                skipped.append(c["label"])
                continue
            except Exception as e:
                print("FAILED", c["label"], e)
                continue
            downloaded += 1
            time.sleep(8)
        cache[qid] = {"sha1": m["sha1"], "file": c["img"], "v": PROCESS}
        photos.append({"names": sorted(key(n) for n in names | {c["label"]}),
                       "image": base64.b64encode(jpg.read_bytes()).decode(),
                       "credit": m["credit"], "license": m["license"],
                       "licenseURL": m["licenseURL"], "page": m["page"]})

    index_file.write_text(json.dumps({k: v for k, v in cache.items() if k in matched}, indent=1, sort_keys=True))
    OUT.write_text(json.dumps({"source": "Wikimedia Commons (via Wikidata)", "photos": photos},
                              separators=(",", ":"), ensure_ascii=False))
    print(f"{len(photos)} photos, downloaded {downloaded}; photos.json {OUT.stat().st_size // 1024} KB; "
          f"no free photo for {len(set(no_photo))}: {sorted(set(no_photo)) or '-'}")
    if skipped:
        print(f"run again later for {len(skipped)}: {skipped}")
    if not photos:
        sys.exit(1)


if __name__ == "__main__":
    main()
