#!/usr/bin/env python3
"""Download a web page or PDF once, keep it in data-raw/taxes/pages/, and give back its plain text.

    python3 -I tools/taxes/pages.py <url> [regex ...]     # print the lines around each match (or the first lines)

Pages are cached by URL. A site that refuses the request is reported, never worked around.
"""
import hashlib
import html
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CACHE = ROOT / "data-raw" / "taxes" / "pages"
UA = {"User-Agent": "CanVotes-data/1.0", "Accept": "text/html,application/pdf,*/*", "Accept-Language": "en-CA,en;q=0.9"}
PDFTEXT = ROOT / "data-raw" / "taxes" / "pdftext"
_last = {}


def _wait(url):
    """About one request a second to any one site."""
    host = urllib.parse.urlsplit(url).netloc
    gap = time.time() - _last.get(host, 0)
    if gap < 1.1:
        time.sleep(1.1 - gap)
    _last[host] = time.time()


def _paths(url):
    k = hashlib.sha256(url.encode()).hexdigest()[:20]
    return CACHE / f"{k}.bin", CACHE / f"{k}.txt", CACHE / f"{k}.json"


def download(url):
    raw, _, meta = _paths(url)
    if raw.exists():
        return raw.read_bytes()
    # gov.mb.ca's robots.txt bars AI tools: read its pages in a browser instead. (Pages saved before that was noticed still load.)
    if (urllib.parse.urlsplit(url).hostname or "").endswith("gov.mb.ca"):
        raise ValueError(f"{url}: this site bars AI tools, so it isn't downloaded")
    CACHE.mkdir(parents=True, exist_ok=True)
    safe = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%~")
    for attempt in range(3):
        _wait(url)
        try:
            with urllib.request.urlopen(urllib.request.Request(safe, headers=UA), timeout=40) as r:
                data, final, ctype = r.read(), r.geturl(), r.headers.get("Content-Type", "")
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            time.sleep(6 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == 2:
                raise
            time.sleep(4)
    raw.write_bytes(data)
    meta.write_text(json.dumps({"url": url, "final": final, "type": ctype, "fetched": time.strftime("%Y-%m-%d")}))
    return data


def pdf_text(raw, txt):
    if not PDFTEXT.exists():
        subprocess.run(["swiftc", "-O", str(ROOT / "tools" / "taxes" / "pdftext.swift"), "-o", str(PDFTEXT)], check=True)
    subprocess.run([str(PDFTEXT), str(raw), str(txt)], check=True)


def clean(t):
    t = t.replace(" ", " ").replace(" ", " ").replace("‑", "-").replace("‐", "-").replace("­", "")
    return t


def text(url):
    """The page's words, tags removed; a PDF's text page by page."""
    raw, txt, _ = _paths(url)
    if txt.exists():
        return txt.read_text()
    data = download(url)
    if data[:5] == b"%PDF-":
        pdf_text(raw, txt)
        t = clean(txt.read_text())
    else:
        t = data.decode("utf-8", "replace")
        if t.count("�") > 20:
            t = data.decode("cp1252", "replace")
        t = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", t)
        t = re.sub(r"(?i)<(br|/p|/li|/tr|/h\d|/div|/dt|/dd)[^>]*>", "\n", t)
        t = re.sub(r"(?i)</t[dh]>", " | ", t)
        t = clean(html.unescape(re.sub(r"<[^>]+>", " ", t)))
        t = "\n".join(s for s in (re.sub(r"[ \t\r\f]+", " ", x).strip() for x in t.split("\n")) if s)
    txt.write_text(t)
    return t


def squash(s):
    """For comparing: one kind of space, quote and dash, lower case."""
    s = s.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[‒-―−]", "-", s)
    return re.sub(r"\s+", " ", s)


if __name__ == "__main__":
    u = sys.argv[1]
    try:
        t = text(u)
    except Exception as e:
        sys.exit(f"FAILED {u}: {e}")
    print(f"== {u}  ({len(t)} chars)")
    if len(sys.argv) == 2:
        print(t[:2500])
    one = re.sub(r"\s+", " ", t)
    for pat in sys.argv[2:]:
        n, last = 0, -1000
        for m in re.finditer(pat, one, re.I):
            if m.start() - last < 260:
                continue
            last = m.start()
            print(f"  [{pat}] …{one[max(0, m.start() - 160):m.end() + 260]}…")
            n += 1
            if n >= int(__import__("os").environ.get("N", "1")):
                break
        if not n:
            print(f"  [{pat}] no match")
