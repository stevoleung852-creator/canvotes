#!/bin/bash
# Download new votes, members, cyber alerts, economy figures and sitting days into CanVotes/Resources/Data.
# GitHub runs this every day (.github/workflows/update-data.yml); it also runs on a Mac. It publishes nothing.
#
# A source that can't be read or fails its checks keeps its previous file, is listed at the end, and makes this exit 1.
# Three provinces publish PDFs: a Mac reads them with Apple's PDFKit, other machines need  pip install pypdfium2.
set -u
cd "$(dirname "$0")/.."
failed=()
run() {
  echo "== $*"
  local out
  if out=$(python3 -I "$@" 2>&1); then
    tail -3 <<< "$out"
    return 0
  fi
  grep -E "KEPT|STOPPED|Error" <<< "$out" | head -20
  tail -6 <<< "$out"
  failed+=("$1")
  return 1
}

run tools/fetch_commons.py && run tools/build_commons.py && run tools/fetch_policy_votes.py && run tools/build_policies.py
run tools/fetch_senate.py && run tools/build_senate.py
run tools/fetch_current.py
for p in qc bc ab sk ns nb nl; do run tools/provvotes/$p.py; done
run tools/build_cyber.py
run tools/build_economy.py --fetch
run tools/build_sittings.py --refresh
run tools/keep_unchanged.py
find tools -name __pycache__ -not -path '*/node_modules/*' -prune -exec rm -rf {} +

(( ${#failed[@]} == 0 )) && { echo "Everything refreshed."; exit 0; }
echo "KEPT THE OLD DATA, look at: ${failed[*]}"
exit 1
