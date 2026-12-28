#!/usr/bin/env python3
"""Build the data site in site/, on this computer only. It uploads nothing (tools/update_site.sh does that).

    python3 -I tools/publish.py [--pages] [--out folder]

site/v1/     the data files the app downloads, and manifest.json, which lists each with a hash, so the app only
             downloads what changed (CanVotes/RemoteData.swift)
site/        README.md (sources and terms, from web/data-readme.md); with --pages, also the home, support and privacy
             pages from web/ and the app's icon

Left out:
- results and maps that came with the app's first version (tools/data/first_version_files.json). The app never
  downloads those, and some of the maps' licences limit passing them on. Elections added since are included.
- videos.json, until YouTube's terms have been checked. The app reads new videos from the channels' feeds itself.
"""
import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "CanVotes/Resources/Data"
ICON = ROOT / "CanVotes/Assets.xcassets/AppIcon.appiconset/AppIcon.png"
LEFT_OUT = {"videos.json"} | set(json.loads((ROOT / "tools/data/first_version_files.json").read_text()))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=ROOT / "site")
    p.add_argument("--pages", action="store_true", help="also the home, support and privacy pages")
    a = p.parse_args()
    v1 = a.out / "v1"
    if a.out.exists() and not (v1 / "manifest.json").exists() and any(a.out.iterdir()):
        sys.exit(f"{a.out} has something else in it; choose another folder with --out")
    v1.mkdir(parents=True, exist_ok=True)

    shutil.copy2(ROOT / "web/data-readme.md", a.out / "README.md")
    (a.out / ".nojekyll").touch()      # GitHub Pages: serve the files as they are
    if a.pages:
        shutil.copytree(ROOT / "web", a.out, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".DS_Store", "data-readme.md"))
        shutil.copy2(ICON, a.out / "icon.png")

    files = {}
    for f in sorted(DATA.glob("*.json")):
        if f.name in LEFT_OUT:
            continue
        body = f.read_bytes()
        json.loads(body)   # stop on a broken file
        if not (v1 / f.name).exists() or (v1 / f.name).read_bytes() != body:
            (v1 / f.name).write_bytes(body)
        files[f.name] = {"sha256": hashlib.sha256(body).hexdigest(), "bytes": len(body)}
    for old in v1.glob("*.json"):
        if old.name not in files and old.name != "manifest.json":
            old.unlink()

    # The build time decides whether a download beats the copy bundled in the app, so it only moves when a file does.
    m = v1 / "manifest.json"
    before = json.loads(m.read_text()) if m.exists() else {}
    if before.get("files") == files:
        print("Nothing changed since", before["generated"])
        return
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    m.write_text(json.dumps({"version": 1, "generated": now, "files": files}, separators=(",", ":")))
    changed = [n for n in files if files[n] != before.get("files", {}).get(n)]
    print(f"{len(files)} files, {sum(f['bytes'] for f in files.values()) / 1e6:.1f} MB in {v1}; {len(changed)} changed: {', '.join(changed)}")


if __name__ == "__main__":
    main()
