# CanVotes

SwiftUI iOS app (iOS 18+) for following Canadian politics: election results by riding, how every MP, senator and party votes, who governs each province and territory, and more. Ported from AusVotes.

- **Home**: the latest federal result, who governs each legislature, the next election, the latest vote, and a search across every sitting member.
- **Map**: every riding coloured by winner, or shaded by one party's share of the vote. Tap a riding for its candidates, the winner's lead and its history.
- **Results**: seats won, vote share, and a searchable list of ridings and candidates.
- **History**: seats and vote share over time, the ridings that changed party at each election, and prime ministers and premiers since 2005.
- **Policies**: a tile for every legislature with who holds its seats, as in AusVotes. The federal one opens how the parties and today's MPs have voted on 81 policies since 2016 (from 167 recorded votes), and every recorded vote this session in the House and the Senate: how each party and member voted, who broke from their party, how far each bill has got, and a voting record for every MP and senator. Seven provinces have their votes too: Quebec, BC, Alberta, Saskatchewan, Nova Scotia, New Brunswick, and Newfoundland and Labrador.
- **Current Parliament**: who sits in the House, the Senate and all 13 provincial and territorial legislatures today, and what changed since each election.
- **Economy**: 72 figures on prices, jobs, incomes, interest rates, housing, trade, crime and the budget, for Canada and each province where they exist, shaded by who governed; charts readers can build themselves; federal spending by party.
- **Political Donations**: gifts to federal parties, riding associations, candidates and leadership contestants since 2007, gifts to parties in Ontario, Quebec, BC and Alberta, and election spending against the legal limit.
- **Cyber Security**: where to report a crime or scam, Cyber Centre alerts, trends, a business checklist, and the laws and money behind it.
- **Tax changes**: 116 new taxes, increases, cuts and repeals since 2006, federal and in every province and territory, with the government that made each.
- **Promise tracker**: 421 promises with a number in them, from 52 federal, province and territory governments since about 2006, judged against official figures by one set of rules, with real access-to-information requests about them.
- **Watch**: 14,500 recordings from 11 official YouTube channels (CPAC, the Senate, Parliament, the Speaker and seven legislatures), leaders' debates by election, which chambers are sitting now or next, and the day's video from a vote's page.
- **Parties**: the federal parties' official websites.
- **Ask AI**: a plain-English explanation of a result, vote, policy or member, on the device with Apple Intelligence or through the reader's own Claude or ChatGPT.

## Build

```bash
xcodegen generate
open CanVotes.xcodeproj
```

Debug builds accept launch arguments for screenshots: `-debug.startTab map` opens on a section, `-debug.jurisdiction qc -debug.election qc-2007` on an election, and `-debug.page guide` on a page that's normally a few taps in (see `DebugPages.swift`).

Tests (`Tests/`) check the live-count reader against a real Elections Canada file, and that every bundled data file decodes and agrees with itself:

```bash
xcodebuild test -project CanVotes.xcodeproj -scheme CanVotes -destination 'platform=iOS Simulator,name=iPhone 17'
```

## Data

The app bundles the JSON in `CanVotes/Resources/Data/`. To regenerate it:

```bash
tools/build_geo.sh              # simplify boundary files -> data-build/geo (needs node, and npm install in tools/)
python3 -I tools/build_data.py  # results + boundaries -> app JSON, with a check of seat totals and map matches
python3 -I tools/fetch_commons.py   # House of Commons votes, MPs and bills -> data-raw/commons (new votes only)
python3 -I tools/build_commons.py   # -> commons.json
tools/make_icon.sh              # app icon and launch logo from the 2023 boundaries
```

| What | Source |
|---|---|
| Federal results | Elections Canada, Official Voting Results, table 12 (candidates by electoral district), one CSV per election in `data-raw/fed/` |
| Federal boundaries | Elections Canada / Natural Resources Canada (ftp.maps.canada.ca): 2003 Representation Order (KMZ; used for 2006-2011), 2013 (2015-2021), 2023 (2025) |
| House votes, MPs | House of Commons Open Data (ourcommons.ca/Members/en/votes); the mover and motion text are read from each vote's web page |
| Bills | LEGISinfo (parl.ca/legisinfo) |
| Coastline | Natural Earth 1:10m land (public domain), pushed 3 km out to sea, used to cut ridings back from open water |

Raw boundary files go in `data-raw/geo/fed2003`, `fed2013`, `fed2023` and `ne` (git-ignored; the URLs are in the table above and the script comments).

## How results are read

- First past the post: no preferences. A riding's margin is the winner's lead over the runner-up in points.
- A candidate's change in vote share is shown only where the riding kept its boundaries from the previous election (same Representation Order and riding number).
- Within one set of boundaries a riding keeps one history through renames (matched by riding number). Across a redistribution (2015, 2025) only ridings that kept their name carry on.
- Party "Other" groups the minor parties; each candidate keeps their party's own name.
- Seats are as won at each general election. By-elections, floor crossings and court-ordered changes since are not applied.

## Votes, policies and members

```sh
python3 -I tools/fetch_commons.py        # House of Commons votes, MPs and bills this session (new votes only)
python3 -I tools/build_commons.py        # -> commons.json
python3 -I tools/fetch_senate.py         # Senate votes, senators and bills
python3 -I tools/build_senate.py         # -> senate.json
python3 -I tools/fetch_policy_votes.py   # House votes of the four sessions before this one
python3 -I tools/build_policies.py       # tools/data/policies.json + those votes -> policies.json
python3 -I tools/provvotes/qc.py         # a province's recorded votes -> votes-qc.json (also bc, ab, sk, ns, nb, nl)
python3 -I tools/fetch_current.py        # members of the 13 provincial and territorial legislatures -> current.json
```

- `tools/data/policies.json` is hand-made: Canada has no equivalent of They Vote For You. Each of the 81 policies lists its recorded votes and which side supported it. Every vote's wording and party split was read before it was added; votes on procedure and motions that mix several questions were left out. When a new vote belongs to a policy, add it there and rebuild.
- A party's percentage counts every vote its MPs cast on the policy at the time. The for/against bar in the list counts today's MPs only.
- Senators mostly sit in groups that don't tell them how to vote, so "voted against most of their group" is not breaking ranks.
- `current.json` comes from each legislature's own member list, except Manitoba, Ontario, PEI, Yukon and the Northwest Territories, whose sites refuse scripts, AI tools or GitHub's servers: those use Wikipedia's member tables (CC BY-SA 4.0, credited in the app). Run it before the provincial vote scripts, which match names against it.

### Provincial votes

| Province | Votes | From |
|---|---|---|
| Quebec | 53, 4 to 11 Dec 2026 | National Assembly's register of recorded divisions |
| British Columbia | 38, Feb to May 2026; none yet since the Oct 2026 election | Votes and Proceedings |
| Alberta | newest 150, May 2025 to Dec 2026 | Votes and Proceedings |
| Saskatchewan | 38, Dec 2024 to Dec 2026 | Minutes |
| Nova Scotia | 19, Feb 2025 to Apr 2026 | Hansard |
| New Brunswick | 43, Nov 2024 to Dec 2026 | Journals |
| Newfoundland and Labrador | 15, Mar to Nov 2026 | Hansard |

- A vote is kept only if its names add up to the printed totals and every name matches a member; otherwise the script stops, or leaves the vote out and says so in the file's `note`, which the app shows under the list.
- Only votes with names are here. Most provincial decisions are made by voice. 44 of Quebec's 53 are grievance motions voted on in the opening-speech debate, nearly all of them on 11 Dec 2026.
- `tools/provvotes/*_motions.json` holds headings written by hand from the official text. When a new motion appears the script stops and says which line to add.
- Add `--cached` to rebuild from `data-raw/provvotes/` (134 MB, git-ignored). Nova Scotia's and New Brunswick's sites ask for 10 seconds between pages, so downloading them again is slow.
- Party changes in BC and Nova Scotia since the election, and Nova Scotia's by-election dates, come from Wikipedia.
- Not available: Ontario, PEI and Yukon refuse automated requests; Manitoba's site bars AI tools (its `robots.txt`), so no script here downloads from it; the Northwest Territories prints votes only inside each day's Hansard; Nunavut wasn't checked.

## Economy

```sh
python3 -I tools/build_economy.py            # from data-raw/economy -> economy.json, with its checks
python3 -I tools/build_economy.py --fetch    # download everything again first
```

- Sources: Statistics Canada, the Bank of Canada, CMHC, the Department of Finance and others; each figure links to its own. The Fiscal Reference Tables workbook has to be saved by hand, because www.canada.ca doesn't answer scripts (`tools/economy/sources.py` says where).
- Housing starts are CMHC data under CMHC's own licence. There is no free official series for resale home prices, so "New home prices" covers new houses only.
- Provinces keep their books differently, so their budget balances are hard to compare with each other.

## Donations and cyber security

```sh
python3 -I tools/build_donations.py    # -> donations.json
python3 -I tools/build_cyber.py        # -> cyber.json
python3 -I tools/test_cyber.py
```

- `data-raw/donations/` holds public returns that name individual donors. Never bundle, commit or publish it: the app's file has party, province and agency names only, and the script stops if anything else appears in it.
- Riding association, candidate and leadership figures add up returns as submitted; Elections Canada's reviewed figures for later years are incomplete. A few Ontario gifts appear in both the annual and campaign lists (at most 1.5% of a party's year).
- Cyber Centre alerts are as of the last build or data site update, whichever is newer.

## Photos

`python3 -I tools/fetch_photos.py` finds MPs, senators and premiers on Wikidata and downloads their freely licensed photo from Wikimedia Commons, with its credit. It skips pictures without licence information, and people without one show their initials. Wikimedia only serves scripts thumbnails in its standard widths.

### What each party said

```sh
python3 -I tools/fetch_speeches.py     # Hansard for the debates behind each policy's votes -> data-build/speeches.json
python3 -I tools/build_speeches.py     # one quote per party -> speeches.json; --show lists them
```

The speeches come from one rule for every party: its first three full speeches in the debate before the vote, from the newest vote back. The quote from them is picked by hand (`tools/data/speech_quotes.json`), and the build stops if one isn't word for word in Hansard. The House permits reproducing its proceedings if they're accurate and not presented as official, but **not for commercial purposes** ([Speaker's permission](https://www.ourcommons.ca/en/important-notices)): a paid app or one with ads needs written authorization from the Office of the Speaker.

## Taxes and promises

```sh
python3 -I tools/build_taxes.py        # tools/data/tax_changes.json, checked against each source page -> taxes.json
python3 -I tools/build_promises.py     # tools/data/promises/ and the official figures -> promises.json
```

- A promise is included if it has a number that an official figure can test. Federal, province and territory governments since about 2006 are covered; Nunavut and the Northwest Territories have no parties, so they aren't. The rules are the same for every party (`Promises.swift`, with tests in `PromiseTests.swift`).
- Homes promises are judged on homes started: Statistics Canada stopped publishing completions for the whole country in 2022.
- 150 promises rest on a news report's or another summary's account of them, and 28 Quebec quotes are our own translations; the app says so on each.
- `tables.json` says which official table each provincial figure comes from and how it's worked out; `series.json` holds rates and counts read from a page by hand. The hand-read ones don't update themselves: check them when a government changes a rate.
- A government that left office is judged on its last figures: a rate it had set by then counts as delivered, while a level that could still move (emissions, a balance) stays unfinished until its deadline.

## Live counts

`LiveCount.swift` reads Elections Canada's election-night download (`enr.elections.ca/DownloadResults.aspx`) from the phone, once at launch and then every minute while votes are being counted. By-elections show on Home; a general election appears as the newest federal election on the map and in the results. The file doesn't say how many polls have reported. Provincial counts aren't live: each province has its own format and none is due before October 2027.

## Watch

```sh
python3 -I tools/fetch_videos.py     # the newest 40 of each channel -> videos.json (needs yt-dlp; reads titles, downloads no video)
python3 -I tools/build_debates.py    # leaders' debates, from tools/debates.json
python3 -I tools/build_sittings.py   # sitting calendars, from tools/sittings.json: re-read them as new ones come out
python3 -I tools/test_watch.py
```

Videos with no known date are left out, and the app says how many. While Watch is open the app reads each channel's own YouTube feed for new videos, and the home pages of the House, Quebec and Nova Scotia for whether they're sitting; no other legislature publishes that. ParlVU asks scripts to stay away, so the app only links to it. YouTube's `robots.txt` also excludes its feeds: they're meant for feed readers, which is how the app uses them, but check YouTube's terms before release. No official channel was found for Saskatchewan, New Brunswick or Nunavut, and Ontario, PEI and Yukon couldn't be checked.

## Data site

**https://stevoleung852-creator.github.io/canvotes/v1/** (GitHub Pages, from this repository).

GitHub runs `.github/workflows/update-data.yml` every day: `tools/refresh.sh` downloads new votes, members, cyber alerts, economy figures and sitting days, commits what changed, and publishes it. A push that changes the data publishes it straight away, without downloading anything. A source that fails its checks keeps its previous file, the rest are still published, and the run is marked as failed so GitHub emails the owner.

The Northwest Territories' site refuses GitHub's servers, so its members come from Wikipedia and its sitting calendar is only checked for changes when `tools/build_sittings.py --refresh` runs on a Mac. The days in it run to 31 Aug 2027. Manitoba's calendar has to be checked by a person. A server that is merely down gets two more tries.

```sh
tools/update_site.sh             # publish the data files as they are now, from a Mac
tools/update_site.sh --refresh   # refresh them first
```

Donations, taxes, promises, photos and leaders aren't in the daily run. Run their scripts (above), then `tools/update_site.sh`.

- The app (`DATA_BASE_URL` in `project.yml`) checks the site's manifest and downloads only files that changed and differ from its own copy. It checks each download against the manifest, and picks up elections held since its version (results and, if the ridings were redrawn, the map).
- A file where only the date of checking moved isn't published again for a week (`tools/keep_unchanged.py`), so apps don't download it for nothing.
- `tools/publish.py` leaves out the results and maps the first version came with, because the app never downloads them, and `videos.json` until YouTube's terms are checked. Add a new election's files and they're published.
- The [home](https://stevoleung852-creator.github.io/canvotes/), [support](https://stevoleung852-creator.github.io/canvotes/support/) and [privacy](https://stevoleung852-creator.github.io/canvotes/privacy/) pages come from `web/` and are published the same way.
- After any data change, check what the site serves, not just the app's own copy: `python3 -I tools/check_site.py <address of v1> site/v1`.
- Sources and terms of the published data: `web/data-readme.md`.

### Not in this repository

`.gitignore` says why each is left out:

- `videos.json`, and the maps whose terms don't clearly allow passing them on (Manitoba, Newfoundland and Labrador, Nova Scotia, the NWT, Nunavut, Ontario, PEI, Saskatchewan, New Brunswick 2024 and BC 2005). A build from a fresh copy works but has no map for those elections, and Watch has no recordings. **App Store builds need the full project folder.**
- `data-raw/`, apart from one workbook. The scripts download it again. `data-raw/donations/` names individual donors and must never be added.

## Provinces and territories

The newest general election in each of the 13 provinces and territories, by riding.

```sh
for c in bc ab sk mb on qc nb ns pe nl yt nt nu; do python3 -I tools/prov/$c.py; done   # download + normalise
tools/build_geo_prov.sh        # simplify boundaries (needs node; run build_geo.sh first for the land mask)
python3 -I tools/build_data.py # writes <code>-<year>.json and geo-<code>.json
```

| | Election | Results from | Boundaries from |
|---|---|---|---|
| BC | 24 Oct 2026 | Elections BC results site (final count) | Represent (Open North), 2023 redistribution |
| AB | 29 May 2023 | Elections Alberta official results | Represent, 2017 |
| SK | 28 Oct 2024 | Elections Saskatchewan poll-by-poll CSV | Represent, 2022 |
| MB | 3 Oct 2023 | Elections Manitoba Statement of Votes | Represent, 2018 |
| ON | 27 Feb 2025 | Elections Ontario data explorer | Represent, 2015 |
| QC | 5 Oct 2026 | Élections Québec results feed | Élections Québec 2026 map (127 ridings) |
| NB | 21 Oct 2024 | Elections NB report as tabled in the Legislature (PDF) | Represent, 2024 |
| NS | 26 Nov 2024 | Elections Nova Scotia poll-by-poll workbook | Represent, 2019 |
| PE | 3 Apr 2023 | Elections PEI official results (PDF) | Represent, 2017 |
| NL | 14 Oct 2025 | Elections NL official results releases | Represent |
| YT | 3 Nov 2025 | Elections Yukon figures **via Wikipedia** (the agency's site blocks scripts) | GeoYukon |
| NT | 14 Nov 2023 | Elections NWT official results report (PDF) | GNWT Geomatics |
| NU | 27 Oct 2025 | Elections Nunavut results pages | Elections Nunavut 2025 shapefile |

By-elections since each general election are not included here; Current Parliament shows today's members. The NWT and Nunavut have no parties.

### Earlier elections: Ontario and Quebec

```sh
python3 -I tools/prov/on_past.py   # 2007, 2011, 2014, 2018, 2022 (run on.py first)
python3 -I tools/prov/qc_past.py   # 2007, 2008, 2012, 2014, 2018, 2022
```

then `tools/build_geo_prov.sh` and `tools/build_data.py` as above. `PROV_MAPS` in `build_data.py` says which map each election used.

| | Elections | Results from | Boundaries |
|---|---|---|---|
| ON | 2007, 2011, 2014 | Elections Ontario data explorer | `on2005`: Represent, Representation Act, 2005 (107 ridings) |
| ON | 2018, 2022 | Elections Ontario data explorer | `on`: the same map as 2025 (124) |
| QC | 2007, 2008 | Élections Québec results archive | `qc2001`: Élections Québec historical atlas (125) |
| QC | 2012, 2014 | Élections Québec results archive | `qc2011`: historical atlas (125) |
| QC | 2018, 2022 | Élections Québec results archive | `qc2017`: Élections Québec 2017 map (125) |

- Party seats and votes are checked against Elections Ontario's published summaries and Élections Québec's own party totals.
- Ontario's data explorer disagrees with the statement of votes published after the election in a few places (two pairs of same-surname candidates with their votes swapped, some party labels, two misspelled names). `CORRECTIONS` in `on_past.py` follows the statement; no winner changes.
- The two older maps run out over lakes and rivers, so they are cut to the shoreline of the next map.
- A riding keeps one history while its name carries on from one map to the next, or if it was renamed on the same map (Bourget, now Camille-Laurin). Quebec's Prévost of 2007-2008 and the Prévost created in 2017 are kept apart.
- The Action démocratique du Québec merged into the Coalition avenir Québec in 2012; the app shows them as separate parties.
- Élections Québec allows free reproduction of its maps with the source named, but asks for permission first for commercial use. The Ontario maps come under Elections Ontario's limited use licence.

### Earlier elections: British Columbia, Alberta, Saskatchewan and Manitoba

```sh
python3 -I tools/prov/fetch_boundaries_west.py   # the older maps
python3 -I tools/prov/west_history.py            # results; add bc, ab, sk or mb to do only those
```

then `tools/build_geo_prov.sh` and `tools/build_data.py` as above.

| | Elections | Results from | Boundaries |
|---|---|---|---|
| BC | 2005 | Elections BC open data, by voting area | `bc1999`: Elections BC voting-area shapefiles of Oct 2004, joined by district (79 ridings; Internet Archive copy) |
| BC | 2009, 2013 | the same | `bc2008`: Represent (85) |
| BC | 2017, 2020 | the same | `bc2015`: Represent (87) |
| BC | 2024 | Elections BC open data, by voting place | `bc`: the same map as 2026 (93) |
| AB | 2008 | Elections Alberta official results, one workbook per division | `ab2003`: Government of Alberta map service (83) |
| AB | 2012, 2015 | the same | `ab2010`: Represent (87) |
| AB | 2019 | the same | `ab`: the same map as 2023 (87) |
| SK | 2007 | Statement of Votes, a scanned PDF, typed out in `tools/data/sk-2007-statement-of-votes.csv` | `sk2002`: Represent (58) |
| SK | 2011 | Elections Saskatchewan poll-by-poll workbook | `sk2002` |
| SK | 2016, 2020 | Elections Saskatchewan poll-by-poll CSV | `sk2012`: Represent (61) |
| MB | 2007 | Elections Manitoba, Summary of Votes Received | **no map**: no digital file of the 1998 boundaries was found |
| MB | 2011, 2016 | the same | `mb2008`: Represent (57) |
| MB | 2019 | the same | `mb`: the same map as 2023 (57) |

- `west_history.py` stops without writing anything if a party's seats or votes differ from the total the agency published (`PUBLISHED` in the script, with the address of each table and a note wherever two official tables disagree).
- Alberta 2015: Jim Prentice won Calgary-Foothills but gave it up on election night, which voided the result. It is counted as won by the PCs, as on Elections Alberta's page, with a note on the riding.
- Wildrose and the Progressive Conservatives merged into the United Conservative Party in 2017; the app shows them as separate parties, so a riding that went from either of them to the UCP in 2019 is listed as changing hands.
- The Alberta Party has its own colour up to 2019 and stays under "Other" in 2023: remove the `"ab-2023"` line in `PROV_PARTIES` to change that.

### Earlier elections: Atlantic provinces and territories

```sh
python3 -I tools/prov/history_boundaries_atlantic.py   # the older maps
tools/build_geo_prov.sh                                # before the results: they are checked against the maps
python3 -I tools/prov/history_atlantic.py              # results; add ids such as nb-2006 to do only those
python3 -I tools/build_data.py
```

| | Elections | Results from | Boundaries |
|---|---|---|---|
| NB | 2006, 2010 | Elections New Brunswick workbooks (Internet Archive copies) | `nb2006`: Represent (55 ridings) |
| NB | 2014, 2018, 2020 | Wikipedia, checked | `nb2013`: Represent (49) |
| NS | 2006, 2009 | Wikipedia, checked | `ns2003`: Elections Nova Scotia, from Open North's repository (52) |
| NS | 2013, 2017 | Elections Nova Scotia workbooks | `ns2012`: Represent (51) |
| NS | 2021 | Elections Nova Scotia workbook; candidates' parties from Wikipedia | `ns`: the same map as 2024 (55) |
| PE | 2007, 2011, 2015 | Wikipedia, checked | `pe2006`: Represent (27) |
| PE | 2019 | the same | `pe`: the same map as 2023 (27) |
| NL | 2007, 2011 | Wikipedia, checked | `nl2006`: Represent (48) |
| NL | 2015, 2019, 2021 | the same | `nl`: the same map as 2025 (40) |
| YT | 2006 | Wikipedia, checked | **no map**: no digital file of the 2002 boundaries was found |
| YT | 2011, 2016, 2021 | the same | `yt2008`: GeoYukon, from Open North's repository (19) |
| NT | 2007, 2011 | Wikipedia, checked | `nt2006`: GNWT Centre for Geomatics, from Open North's repository (19) |
| NT | 2015, 2019 | the same | `nt`: the same map as 2023 (19) |
| NU | 2008 | Wikipedia, checked | **no map**: no digital file of the 1999 boundaries was found |
| NU | 2013, 2017, 2021 | the same | `nu2011`: Elections Nunavut (22) |

- "Wikipedia, checked" means the riding tables of one fixed revision of the election's article, compared with the elections agency's own report. `FIXES` in `history_atlantic.py` lists each place where the report differs and was followed. The script stops without writing if seats or votes differ from the totals in `ELECTIONS`.
- The NWT 2015 and 2019 ridings are on the current map. Elections decided by a later vote or by lot after a tie carry a note on the riding.
- The People's Alliance of New Brunswick has its own colour up to 2020 and stays under "Other" in 2024: remove the `"nb-2024"` line in `PROV_PARTIES` to change that.
- The metadata of the Nova Scotia 2003 file restricts passing it on without permission; Open North states that it has the province's permission.

## Prime ministers and premiers

```sh
python3 -I tools/fetch_leaders.py   # Wikidata + tools/data/leader_overrides.json -> leaders.json
python3 -I tools/fetch_photos.py    # Wikimedia Commons portraits (with credits) -> photos.json
```

Wikidata is behind or wrong for several premiers; `tools/data/leader_overrides.json` holds the corrections
(checked 28 Dec 2026). Re-check it whenever a premier changes.
