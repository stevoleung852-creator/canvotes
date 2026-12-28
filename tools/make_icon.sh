#!/bin/zsh
# Regenerate the app icon and launch logo (white Canada + red tick on navy) from the bundled 2023 riding boundaries.
set -euo pipefail
cd "${0:A:h}/.."
A=CanVotes/Assets.xcassets
mkdir -p build
swiftc -O -o build/make_icon tools/make_icon.swift
build/make_icon CanVotes/Resources/Data/geo-fed2023.json $A/AppIcon.appiconset/AppIcon.png build/launch-1024.png
for spec in "132 LaunchLogo.png" "264 LaunchLogo@2x.png" "396 LaunchLogo@3x.png"; do
  parts=(${=spec})
  sips -z $parts[1] $parts[1] build/launch-1024.png --out $A/LaunchLogo.imageset/$parts[2] >/dev/null
done
echo "Wrote the app icon and launch logo"
