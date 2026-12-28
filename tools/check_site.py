#!/usr/bin/env python3
"""Does the data site serve exactly these files?   python3 -I tools/check_site.py <address of v1> <folder>

Compares the site's manifest with the folder's, then downloads every file and checks its hash.
"""
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path


def get(url):
    # GitHub keeps copies for ten minutes: a changing address asks for the newest.
    req = urllib.request.Request(f"{url}?{int(time.time())}", headers={"User-Agent": "CanVotes-data/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


base, folder = sys.argv[1].rstrip("/"), Path(sys.argv[2])
want = json.loads((folder / "manifest.json").read_text())["files"]
try:
    have = json.loads(get(f"{base}/manifest.json"))["files"]
    wrong = sorted(n for n in want.keys() | have.keys() if want.get(n) != have.get(n))
    wrong = wrong or sorted(n for n in want if hashlib.sha256(get(f"{base}/{n}")).hexdigest() != want[n]["sha256"])
except OSError as e:
    sys.exit(f"not yet: {e}")
if wrong:
    sys.exit(f"not yet: {', '.join(wrong[:6])}")
print(f"Live: {base} ({len(want)} files checked)")
