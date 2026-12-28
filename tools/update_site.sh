#!/bin/zsh
# Send the data files to everyone's app from this Mac: commits them, pushes to github.com/stevoleung852-creator/canvotes,
# and waits until https://stevoleung852-creator.github.io/canvotes/v1/ serves them.
#
#   tools/update_site.sh             publish the data files as they are now
#   tools/update_site.sh --refresh   first run tools/refresh.sh
#
# THIS IS PUBLIC. GitHub already refreshes the data once a day, so this is for corrections, for data with its own
# scripts (donations, taxes, promises, photos), and for any source that refuses GitHub's servers.
set -u
cd "${0:A:h}/.."
URL=https://stevoleung852-creator.github.io/canvotes/v1
bad=0
git pull -q --rebase --autostash || exit 1
if [[ "${1:-}" == --refresh ]]; then tools/refresh.sh || bad=1; fi
git add CanVotes/Resources/Data
if ! git diff --cached --quiet -- CanVotes/Resources/Data; then
  git commit -q -m "Update data" -- CanVotes/Resources/Data || exit 1
fi
git push -q || exit 1

# The same build GitHub publishes, to compare with. Then wait for the site, and check every file it lists.
rm -rf site && python3 -I tools/publish.py || exit 1
echo "Waiting for the site to serve it…"
for i in {1..60}; do
  python3 -I tools/check_site.py "$URL" site/v1 && exit $bad
  sleep 15
done
echo "NOT LIVE YET after 15 minutes: see the repository's Actions page"
exit 1
