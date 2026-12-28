#!/usr/bin/env python3
"""Earlier general elections since 2005 for New Brunswick, Nova Scotia, Prince Edward Island, Newfoundland and
Labrador, Yukon, the Northwest Territories and Nunavut (the latest one of each has its own script).

Run from the project root, after history_boundaries_atlantic.py and tools/build_geo_prov.sh:
    python3 -I tools/prov/history_atlantic.py            # all 31
    python3 -I tools/prov/history_atlantic.py nb-2010 yt-2021

Writes data-build/prov/<code>-<year>.json in the same shape as the other scripts. Nothing is written unless every
check on that election passes: number of ridings, one winner per riding, seats per party, votes per party against the
published totals, and riding names against the map.

Where the figures come from
  nb-2006 nb-2010            Elections New Brunswick's result workbooks, one per riding (names, parties, votes)
  ns-2013 ns-2017            Elections Nova Scotia's result workbooks (names, parties, votes)
  ns-2021                    the same for votes; it leaves out the parties, which are from Wikipedia
  every other election       Wikipedia's per-riding tables, at the fixed revision given below. Each candidate's votes
                             were compared with the agency's own report (`report` below); FIXES holds every figure
                             that differed, with the official one. The reports are PDFs, so that comparison is not
                             part of this script: it checks the corrected sums against the reports' totals instead.
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
import zipfile
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sheets  # noqa: E402
import wikitables  # noqa: E402

RAW = os.path.join(ROOT, "data-raw", "prov")
OUT = os.path.join(ROOT, "data-build", "prov")
MAPS = os.path.join(ROOT, "data-build", "geo")
UA = "CanVotes-data/1.0"

PLACES = {"nb": "New Brunswick", "ns": "Nova Scotia", "pe": "Prince Edward Island",
          "nl": "Newfoundland and Labrador", "yt": "Yukon", "nt": "Northwest Territories", "nu": "Nunavut"}
AGENCY = {"nb": "Elections New Brunswick", "ns": "Elections Nova Scotia", "pe": "Elections PEI",
          "nl": "Elections Newfoundland and Labrador", "yt": "Elections Yukon", "nt": "Elections NWT",
          "nu": "Elections Nunavut"}
WAYBACK = "https://web.archive.org/web/"
LAC = "https://bac-lac.wayback.archive-it.org/web/"       # Library and Archives Canada's web archive
NLR = "https://www.elections.gov.nl.ca/files/resources-pdf-electionreports-genelections-gereport%d.pdf"
YTF = "https://electionsyukon.ca/sites/default/files/"
NUF = "https://www.elections.nu.ca/sites/default/files/documents/"
PEF = "https://www.electionspei.ca/sites/www.electionspei.ca/files/"

# Nunavut's totals are added up here from the agency's own tables.
# id: (polling day, map, Wikipedia revision or None, official report or workbook,
#      seats per party, votes per party as published)
ELECTIONS = {
    "nb-2006": ("18 Sep 2006", "nb2006", None,
                WAYBACK + "20110827045543id_/http://gnb.ca/elections/xls/prov2006-09-18/Results-Resultats-2006-09-18.zip",
                {"LIB": 29, "PC": 26}, {"PC": 177582, "LIB": 176443, "NDP": 19196, "IND": 935}),
    "nb-2010": ("27 Sep 2010", "nb2006", None,
                WAYBACK + "20110706183337id_/http://gnb.ca/elections/xls/prov2010-09-27/Results-Resultats-2010-09-27.zip",
                {"PC": 42, "LIB": 13},
                {"LIB": 128078, "PC": 181397, "NDP": 38686, "GRN": 16943, "PANB": 4363, "IND": 2275}),
    "nb-2014": ("22 Sep 2014", "nb2013", 1391005926,
                "https://www.legnb.ca/content/house_business/58/1/tabled_documents/3/GeneralElectionGenerale2014.pdf",
                {"LIB": 27, "PC": 21, "GRN": 1},
                {"PC": 128799, "LIB": 158852, "NDP": 48259, "GRN": 24572, "PANB": 7964, "IND": 3293}),
    "nb-2018": ("24 Sep 2018", "nb2013", 1391005163,
                "https://legnb.ca/content/house_business/59/2/tabled_documents/2/39-GeneralElection2018-ElectionGenerale.pdf",
                {"PC": 22, "LIB": 21, "PANB": 3, "GRN": 3},
                {"LIB": 143791, "PC": 121300, "KISS": 366, "NDP": 19039, "GRN": 45186, "PANB": 47860, "IND": 2821}),
    "nb-2020": ("14 Sep 2020", "nb2013", 1391004171,
                "https://legnb.ca/content/house_business/60/1/tabled_documents/2/2020-prov-rpt.pdf",
                {"PC": 27, "LIB": 17, "GRN": 3, "PANB": 2},
                {"PC": 147790, "LIB": 129025, "KISS": 139, "NDP": 6220, "GRN": 57252, "PANB": 34526, "IND": 685}),
    "ns-2006": ("13 Jun 2006", "ns2003", 1368755523,
                WAYBACK + "20180716000112id_/https://electionsnovascotia.ca/sites/default/files/Summary%20of%20Valid%20Votes%20by%20Party%202006.pdf",
                {"PC": 23, "NDP": 20, "LIB": 9},
                {"PC": 160119, "NDP": 140128, "LIB": 94872, "GRN": 9411, "IND": 153}),
    "ns-2009": ("9 Jun 2009", "ns2003", 1372814959,
                WAYBACK + "20150211163119id_/http://electionsnovascotia.ca/sites/default/files/Summary%20of%20Valid%20Votes%20by%20Party%202009.pdf",
                {"NDP": 31, "LIB": 11, "PC": 10},
                {"PC": 101203, "NDP": 186556, "LIB": 112160, "GRN": 9636, "IND": 2796}),
    "ns-2013": ("8 Oct 2013", "ns2012", None,
                WAYBACK + "20240206160401id_/https://electionsnovascotia.ca/sites/default/files/SummaryOfficialResultsbyDistrict2013.xls",
                {"LIB": 33, "PC": 11, "NDP": 7},
                {"LIB": 190112, "NDP": 111622, "PC": 109452, "GRN": 3528, "IND": 1238}),
    "ns-2017": ("30 May 2017", "ns2012", None,
                "https://electionsnovascotia.ca/files/GeneralElection_40th/2017_PollbyPollResultsFinal.xlsx",
                {"LIB": 27, "PC": 17, "NDP": 7},
                {"LIB": 158383, "PC": 143354, "NDP": 86299, "GRN": 11127, "ATL": 1632, "IND": 447}),
    "ns-2021": ("17 Aug 2021", "ns", 1376021491,
                "https://electionsnovascotia.ca/files/GeneralElection_41st/41PGE_PollbyPoll_AllEDs_TurnOut_FINAL.xlsx",
                {"PC": 31, "LIB": 17, "NDP": 6, "IND": 1},
                {"PC": 162473, "LIB": 155026, "NDP": 88477, "GRN": 9042, "ATL": 1023, "IND": 4960}),
    "pe-2007": ("28 May 2007", "pe2006", 1392005614,
                LAC + "20250811022738id_/" + PEF + "2007Report.pdf",
                {"LIB": 23, "PC": 4}, {"GRN": 2482, "LIB": 43205, "NDP": 1597, "PC": 33754, "IND": 594}),
    "pe-2011": ("3 Oct 2011", "pe2006", 1392005296,
                LAC + "20250811022740id_/" + PEF + "2011Report.pdf",
                {"LIB": 22, "PC": 5},                            # added up from the official table
                {"LIB": 38315, "PC": 29950, "GRN": 3254, "NDP": 2355, "ISL": 687, "IND": 15}),
    "pe-2015": ("4 May 2015", "pe2006", 1392004694,
                LAC + "20251206051534id_/" + PEF + "2015%20General%20Election%20Results.pdf",
                {"LIB": 18, "PC": 8, "GRN": 1},
                # Added up from the official table. The article's summary (33,481, 30,663, 8,857 and 8,997) is an
                # earlier count; its own riding tables agree with the official ones.
                {"LIB": 33478, "PC": 30664, "GRN": 8850, "NDP": 8994}),
    "pe-2019": ("23 Apr 2019", "pe", 1392004309,
                LAC + "20250401201219id_/" + PEF + "CEOREPORT2019WEBVERSION.pdf",
                {"PC": 13, "GRN": 8, "LIB": 6},
                {"GRN": 25302, "IND": 282, "LIB": 24346, "NDP": 2454, "PC": 30415}),
    "nl-2007": ("9 Oct 2007", "nl2006", 1392592517, NLR % 2007,
                {"PC": 44, "LIB": 3, "NDP": 1},
                {"LIB": 48598, "NDP": 19028, "PC": 155972, "LAB": 68, "IND": 446}),
    "nl-2011": ("11 Oct 2011", "nl2006", 1392590625, NLR % 2011,
                {"PC": 37, "LIB": 6, "NDP": 5}, {"LIB": 42417, "NDP": 54713, "PC": 124523, "IND": 430}),
    "nl-2015": ("30 Nov 2015", "nl", 1390089764, NLR % 2015,
                {"LIB": 31, "PC": 7, "NDP": 2}, {"LIB": 114272, "NDP": 24176, "PC": 60143, "IND": 1344}),
    "nl-2019": ("16 May 2019", "nl", 1388650425, NLR % 2019,
                {"LIB": 20, "PC": 15, "NDP": 3, "IND": 2},
                # The report's summary (LIB 93,745, PC 90,689, NDP 13,434) is from before the Labrador West recount,
                # which changed the three totals by +1, +1 and -2; the recounted figures are used here.
                {"LIB": 93746, "PC": 90690, "NDP": 13432, "ALL": 5086, "IND": 10096}),
    "nl-2021": ("25 Mar 2021", "nl", 1393289961, NLR % 2021,
                {"LIB": 22, "PC": 13, "NDP": 2, "IND": 3},
                {"LIB": 86180, "PC": 69314, "NDP": 14324, "ALL": 557, "IND": 8257}),
    "yt-2006": ("10 Oct 2006", "", 1390615784,
                LAC + "20240901113717id_/" + YTF + "2024-07/2006.General.Election.Report-ENG.pdf",
                {"YP": 10, "LIB": 5, "NDP": 3}, {"TOTAL": 13545}),
    "yt-2011": ("11 Oct 2011", "yt2008", 1307498404,
                LAC + "20250803134827id_/" + YTF + "2024-06/2011_General_Election_Report.pdf",
                {"YP": 11, "NDP": 6, "LIB": 2},
                {"YP": 6400, "NDP": 5154, "LIB": 4008, "GRN": 104, "FNP": 81, "IND": 79}),
    "yt-2016": ("7 Nov 2016", "yt2008", 1386951901,
                LAC + "20250803134812id_/" + YTF + "2024-06/english_website_2016_election_report_1.56.55_pm.pdf",
                {"LIB": 11, "YP": 6, "NDP": 2},
                # The report's summary has the NDP at 4,928, counted at the close of polls; the Mountainview recount
                # then set aside one ballot, and the report's own table for that riding (used here) has 432.
                {"LIB": 7404, "YP": 6272, "NDP": 4927, "GRN": 145, "IND": 38}),
    "yt-2021": ("12 Apr 2021", "yt2008", 1320530548,
                LAC + "20250803134810id_/" + YTF + "official.election.results.final_.28.apr_.2022.pdf",
                {"LIB": 8, "YP": 8, "NDP": 3}, {"YP": 7477, "LIB": 6155, "NDP": 5356, "IND": 26}),
    # No parties in the two territories below. TOTAL = ballots cast less rejected and declined ones where the report
    # gives those, otherwise the sum of the report's own tables.
    "nt-2007": ("1 Oct 2007", "nt2006", 1350634193,
                LAC + "20180601011013id_/http://www.electionsnwt.ca:80/sites/default/files/official_voting_results_2007.pdf",
                {"NON": 19}, {"TOTAL": 13025 - 99 - 13}),
    "nt-2011": ("3 Oct 2011", "nt2006", 1348114638,
                LAC + "20180601011658id_/http://www.electionsnwt.ca:80/sites/default/files/official_voting_results_2011.pdf",
                {"NON": 19}, {"TOTAL": 11865 - 72 - 17}),
    "nt-2015": ("23 Nov 2015", "nt", 1372720617,
                LAC + "20160126230002id_/http://www.electionsnwt.ca/sites/default/files/2015-12-21_official_voting_results_of_the_2015_general_election_english4.pdf",
                {"NON": 19}, {"TOTAL": 12707 - 71 - 7 - 1}),   # the last 1: Nunakput is 752 in the table, 751 on its page
    "nt-2019": ("1 Oct 2019", "nt", 1371293083,
                "https://ntlegislativeassembly.ca/sites/default/files/legacy/td_6-192.pdf",
                {"NON": 19}, {"TOTAL": 13238 - 76 - 25}),
    "nu-2008": ("27 Oct 2008", "", 1369236136, NUF + "annual-report-2008-2009-1-en.pdf",
                {"NON": 19}, {"TOTAL": 9038}),
    "nu-2013": ("28 Oct 2013", "nu2011", 1371578617,             # no official page found for Uqqummiut
                LAC + "20160403110903id_/http://elections.nu.ca/apps/Elections/dspResults.aspx?election=21",
                {"NON": 22}, {"TOTAL": 9515}),
    "nu-2017": ("30 Oct 2017", "nu2011", 1377484879,
                NUF + "report-conduct-fifth-nunavut-general-election-160-en_2.pdf", {"NON": 22}, {"TOTAL": 10493}),
    "nu-2021": ("25 Oct 2021", "nu2011", 1358728341, NUF + "2021%20GE%20Results_0.pdf",
                {"NON": 22}, {"TOTAL": 7003}),
}
WORKBOOKS = {"nb-2006", "nb-2010", "ns-2013", "ns-2017", "ns-2021"}

# Party labels in the output: the current ones, so a party keeps one name through the years.
LABELS = {
    "nb": {"LIB": "Liberal Party of New Brunswick", "PC": "Progressive Conservative Party of New Brunswick",
           "GRN": "Parti Vert N.B. Green Party", "NDP": "New Brunswick New Democratic Party",
           "PANB": "People's Alliance of New Brunswick", "KISS": "KISS N.B. Political Party"},
    "ns": {"PC": "Progressive Conservative Association of Nova Scotia", "NDP": "Nova Scotia New Democratic Party",
           "LIB": "Nova Scotia Liberal Party", "GRN": "Green Party of Nova Scotia", "ATL": "Atlantica Party"},
    "pe": {"PC": "Progressive Conservative Party of PEI", "LIB": "Liberal Party of PEI", "GRN": "Green Party of PEI",
           "NDP": "New Democratic Party of PEI", "ISL": "Island Party"},
    "nl": {"PC": "Progressive Conservative Party", "LIB": "Liberal Party", "NDP": "New Democratic Party",
           "ALL": "NL Alliance", "LAB": "The Labrador Party"},
    "yt": {"YP": "Yukon Party", "NDP": "Yukon New Democratic Party", "LIB": "Yukon Liberal Party",
           "GRN": "Yukon Green Party", "FNP": "Yukon First Nations Party"},
    "nt": {"NON": "Non-partisan"}, "nu": {"NON": "Non-partisan"},
}
# How the sources write the parties -> the codes above. "Other" columns are read from the mark after the name.
CODES = {"Liberal": "LIB", "PC": "PC", "Progressive Conservatives": "PC", "NDP": "NDP", "Green": "GRN",
         "Yukon": "YP", "PANB": "PANB", "KISS": "KISS", "Atlantica": "ATL", "Island": "ISL", "Labrador": "LAB",
         "Alliance": "ALL", "NL Alliance": "ALL", "FNP": "FNP", "Independent": "IND", "Ind.": "IND", "Ind": "IND",
         # New Brunswick's and Nova Scotia's workbooks
         "L": "LIB", "P": "PC", "NDP/NPD": "NDP", "GREEN": "GRN", "IND": "IND", "NSLP": "LIB", "NSNDP": "NDP", "GPNS": "GRN"}

# Corrections from the official report, by election and riding: a number is a candidate's votes; a two-letter or longer
# code is their party; a list replaces everything in the table's cell for that column (cells holding two people, or
# that the reader can't split), and one under "+" adds people the table leaves out; ("name", new) puts a name right.
FIXES = {
    "nb-2014": {
        "Rothesay": {"Ted Flemming": 3034},
        "Fredericton-York": {"Kirk MacDonald": 2887,
                             "Other": [("Rick Wilkins", "PANB", 379), ("Gerald Bourque", "IND", 240)]},
        "Carleton-Victoria": {"Other": [("Carter Edgar", "IND", 216), ("Terry Ritchie", "IND", 125)]}},
    "nb-2020": {
        "Rothesay": {"Other": [("Neville (NB) Barnett", "IND", 44), ("Liz Kramer", "IND", 56)]},
        "Saint John Harbour": {"Other": [("Mike (Dok) Cyr", "IND", 47), ("Arty Watson", "IND", 114)]}},
    "ns-2006": {"Halifax Clayton Park": {"Sheila Richardson": 228}},
    "ns-2009": {                                                # the article repeats Argyle's 2006 figures
        "Argyle": {"Chris d'Entremont": 2818, "PC": None, "NDP": 759, "Liberal": 752, "Green": 74},
        "Inverness": {"Rodney MacDonald": 5402}},
    "pe-2007": {
        "Stratford-Kinlock": {"NDP": [("Jane McNeil", "NDP", 73)]},
        "Kellys Cross-Cumberland": {"Green": 238, "NDP": 187}},
    "pe-2011": {"Kellys Cross-Cumberland": {"Paul Smitz": 42, "Arthur C. Mackenzie": "IND"}},
    "nl-2007": {
        "Conception Bay South": {"Touria Tougui": 260}, "St. John's East": {"Ed Buckingham": 3650},
        "St. John's West": {"Joan Scott": 343}, "The Isles of Notre Dame": {"Derrick Dalley": 2376},
        "Torngat Mountains": {"Jim Tuttauk": 68}},
    "nl-2011": {
        "Trinity - Bay de Verde": {"PC": 2882}, "Grand Falls-Windsor - Buchans": {"NDP": 302},
        "The Isles of Notre Dame": {"PC": 2764}, "St. Barbe": {"Liberal": 1815},
        "Cartwright - L'Anse au Clair": {"PC": 571}},
    "nl-2015": {
        "St. John's East - Quidi Vidi": {"NDP": 3038}, "Placentia - St. Mary's": {"Liberal": 3790},
        "Virginia Waters - Pleasantville": {"NDP": [("Bob Buckingham", "NDP", 1259)]},
        "Bonavista": {"Liberal": 3508, "PC": 1431, "Johanna Ryan Guy": 259},
        "Terra Nova": {"NDP": [("Bert Blundon", "NDP", 763)]},
        "Gander": {"PC": 329, "NDP": 1184}, "Fortune Bay - Cape La Hune": {"NDP": 497},
        "Grand Falls-Windsor - Buchans": {"Rex Barnes": 962, "Liberal": 2607, "NDP": 149, "PC": 1150},
        "St. George's - Humber": {"PC": 709, "Liberal": 3617},
        "Harbour Main": {"Ted Noseworthy": "IND"}},              # the report names no party for him
    "nl-2019": {"Cartwright - L'Anse au Clair": {"Michael Normore": "PC"}},
    "nl-2021": {"Mount Scio": {"+": [("Larry G. Borne", "IND", 18)]},          # both left out of the article
                "Lake Melville": {"+": [("Andrew T. Abbass", "IND", 17)]},
                "Baie Verte - Green Bay": {"Liberal": 2158}, "St. Barbe - L'Anse aux Meadows": {"Liberal": 2375}},
    "yt-2006": {"Klondike": {"Glen Everitt": "IND"}, "Kluane": {"Freddy Hutter": "IND"},
                "Pelly-Nisutlin": {'Elvis Aaron Presley ("Tagish" Elvis Presley)': ("name", "Elvis Aaron Presley"),
                                   "Elvis Aaron Presley": "IND"},
                "Watson Lake": {"Dale Robert Worsfold": "IND"}},
    "yt-2016": {"Watson Lake": {"Victor Kisoun": "IND"}},
    "nt-2007": {"Nahendeh": {"Kevin A. Menicoche": 548}},
    "nt-2011": {"Nahendeh": {"Kevin Menicoche": 430, "Bertha Norwegian": 132},
                "Thebacha": {"Michael Miltenberger": 522, "Peter Martselos": 434, "Jeannie Marie-Jewell": 271}},
    "nt-2015": {"Sahtu": {"Judy Tutcho": 175, "Paul Andrew": 229},
                "Nahendeh": {"Randy Sibbetson": ("name", "Randy Sibbeston")}},
    "nt-2019": {                                                # the article has the count from polling night
        "Deh Cho": {"Ronald Bonnetrouge": 289, "Michael Nadli": 247},
        "Nahendeh": {"Shane Thompson": 519, "Mike Drake": 183, "Randy Sibbeston": 105},
        "Tu Nedhé-Wiilideh": {"Steve Norn": 201, "Richard Edjericon": 128, "Lila Fraser Erasmus": 115,
                              "Paul Betsina": 102, "Nadine Delorme": 8},
        "Yellowknife Centre": {"Julie Green": 301}, "Yellowknife South": {"Gaeleen Macpherson": 300},
        "Yellowknife North": {"Rylund Johnson": 503, "Cory Vanthuyne": 497}},
    "nu-2017": {
        "Cambridge Bay": {"Jeannie Ehaloak": 260, "Pamela Gross": 249},
        "Rankin Inlet North-Chesterfield Inlet": {"Cathy Towtongie": 170, "Cedric Autut": 144, "Tom Sammurtok": 89,
                                                  "Douglas Aggark": 56},
        "South Baffin": {"David Joanasie": 310, "Michael Salomonie": 195}},
    "nu-2021": {"Iqaluit-Niaqunnguu": {"Noah Papatsie": 21, "Dinos Tikivik": 54}},
}

# Riding -> its name when the election was held, where the map (named as at the last election on it) has a later one.
THEN = {
    "nb-2014": {"Saint Croix": "Charlotte-Campobello", "Oromocto-Lincoln-Fredericton": "Oromocto-Lincoln"},
    "ns-2006": {"Bedford-Birch Cove": "Bedford", "Halifax Citadel-Sable Island": "Halifax Citadel"},
    "pe-2007": {"West Royalty-Springvale": "Winsloe-Springvale"},
    "pe-2011": {"West Royalty-Springvale": "Winsloe-Springvale"},
    "nt-2015": {"Dehcho": "Deh Cho"}, "nt-2019": {"Dehcho": "Deh Cho"},
}
# The source's name for a riding, where punctuation isn't the only difference from the map's.
ALIASES = {"ns-2009": {"Halifax Citadel": "Halifax Citadel-Sable Island"},
           "pe-2007": {"West Royalty-Springvale": "Winsloe-Springvale"},
           "pe-2011": {"West Royalty-Springvale": "Winsloe-Springvale"}}

NOTES = {
    "nl-2007": {
        "Bonavista South": "Roger Fitzgerald was declared elected without a vote after the other candidate withdrew.",
        "Grand Falls-Windsor - Buchans": "Voted on 6 Nov 2007. The vote was put off after a candidate died."},
    "pe-2015": {"Vernon River-Stratford": "Alan McIsaac and Mary Ellen McInnis had 1,173 votes each after a recount. "
                                          "A coin toss decided the seat."},
    "pe-2019": {"Charlottetown-Hillsborough Park": "Voted on 15 Jul 2019. The vote was put off after a candidate died."},
    "yt-2021": {"Vuntut Gwitchin": "Annie Blake and Pauline Frost had 78 votes each after a recount. "
                                   "Drawing lots decided the seat."},
    "nu-2008": {
        "South Baffin": "Voted on 3 Nov 2008.",
        "Akulliq": "These are the votes from 2 Mar 2009. The first vote was cancelled, and the second, on 15 Dec 2008, "
                   "was tied at 157 each after a recount."},
    "nu-2013": {
        "Rankin Inlet South": "These are the votes from 10 Feb 2014. The first vote, on 28 Oct 2013, was tied at 172 "
                              "each after a recount."},
}
# Seats decided by a later vote, or by lot after a tie: the member who took the seat.
DECIDING_VOTE = {
    "nu-2008": {"Akulliq": [("John Ningark", 193), ("Steve Mapsalak", 179), ("Ovide Alakannuark", 83),
                            ("Helena Malliki", 66)]},
    "nu-2013": {"Rankin Inlet South": [("Alexander Sammurtok", 268), ("Lorne Kusugak", 225)]},
}
# Elected without a vote, where the article's table leaves the cell empty.
ACCLAIMED = {"nt-2007": {"Deh Cho": "Michael V. McLeod", "Inuvik Boot Lake": "Floyd Roland",
                         "Sahtu": "Norman Yakeleya"}}


def norm(name):
    s = unicodedata.normalize("NFKD", name.replace("’", "'")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def stop(eid, text):
    raise SystemExit("%s: %s (nothing written)" % (eid, text))


def download(url, path):
    if not os.path.exists(path) or not os.path.getsize(path):
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=300) as r:
            data = r.read()
        if data[:4] not in (b"PK\x03\x04", b"\xd0\xcf\x11\xe0"):
            raise SystemExit("%s did not return a workbook" % url)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".part", "wb") as f:
            f.write(data)
        os.replace(path + ".part", path)
        time.sleep(2)
    return path


# ---------------------------------------------------------------- official workbooks -> [(riding, [cand, ...])]
def cand(name, code, votes, elected=False, acclaimed=False):
    return {"name": re.sub(r"\s+", " ", name).strip(), "code": code, "votes": votes, "elected": elected,
            "acclaimed": acclaimed}


def crown(cands):
    """First past the post: the most votes wins. Only for sources that don't mark the winner."""
    top = max(c["votes"] for c in cands)
    if sum(c["votes"] == top for c in cands) == 1:
        for c in cands:
            c["elected"] = c["votes"] == top
    return cands


def new_brunswick(eid, url):
    """A zip with one workbook per riding; candidates are column headings, "Greg Davis (PC)"."""
    folder, out = os.path.join(RAW, "nb", eid[3:]), []
    with zipfile.ZipFile(download(url, os.path.join(folder, os.path.basename(url)))) as z:
        for member in sorted(z.namelist()):
            name = os.path.basename(member)
            if not re.fullmatch(r"Results-Resultats-ED-CE-\d+\.xlsx?", name):
                continue
            path = os.path.join(folder, name)
            if not os.path.exists(path):
                with open(path, "wb") as f:
                    f.write(z.read(member))
            rows = next(iter(sheets.book(path)))[1]
            head = next(r for r in rows if str(r[0]).startswith("No"))
            total = next(r for r in rows if len(r) > 1 and str(r[1]).strip() == "TOTAL")
            cols = [i for i, h in enumerate(head) if re.search(r"\([^)]*\)\s*$", str(h)) and i > 1]
            people = []
            for i in cols:
                person, party = re.fullmatch(r"\s*(.*?)\s*\(([^()]*)\)\s*", str(head[i]), re.S).groups()
                people.append(cand(person, party.split("/")[0].strip() if party != "NDP/NPD" else "NDP", total[i]))
            i = next(i for i, h in enumerate(head) if "Total Votes" in str(h))
            if sum(c["votes"] for c in people) != total[i]:
                stop(eid, "%s: candidates don't add up to the riding's total" % name)
            riding = re.sub(r"^\d+\s*-\s*", "", str(rows[0][0])).strip(" /")
            out.append((riding, crown(people)))
    return out


def nova_scotia(eid, url):
    path = download(url, os.path.join(RAW, "ns", os.path.basename(url)))
    if eid == "ns-2013":                                         # one sheet: name and votes side by side per party
        rows = next(iter(sheets.book(path)))[1]
        out = []
        for r in rows:
            if isinstance(r[0], int):
                people = [cand(r[i], code, r[i + 1])
                          for i, code in ((3, "LIB"), (5, "NDP"), (7, "PC"), (9, "GRN"), (11, "IND")) if r[i]]
                if sum(c["votes"] for c in people) + r[13] != r[14]:
                    stop(eid, "%s doesn't add up" % r[1])
                out.append((r[1], crown(people)))
        return out
    out = []
    for _, rows in sheets.book(path):                            # one sheet per riding, polls down the side
        riding = next(re.sub(r"^\s*\d+\s*-?\s*|\s+\d\s*$", "", str(x)) for r in rows[:2] for x in r
                      if re.match(r"\s*\d\d?\s*-?\s*[A-Z]", str(x)))
        at = next(i for i, r in enumerate(rows) if any(str(x).strip() == "Poll" for x in r))
        head = [str(x).strip() for x in rows[at] if str(x).strip()]
        first = next(i for i, x in enumerate(head) if x.startswith("Total")) + 1
        people = [x for x in head[first:next(i for i, x in enumerate(head) if x.startswith("Rejected"))]
                  if x != "Turnout"]
        total = next(r for r in rows[at + 1:] if any(str(x).strip() == "Total" for x in r))
        nums = [v for v in total if isinstance(v, int)]          # electors, votes cast, candidates, rejected[, declined]
        votes = nums[2:2 + len(people)]
        if len(votes) != len(people) or sum(nums[2:]) != nums[1]:
            stop(eid, "%s doesn't add up" % riding)
        # 2017 headings are "Randy Delorey\nNSLP"; 2021 ones are names only, sometimes over two lines.
        split = [x.rsplit("\n", 1) if eid == "ns-2017" else (x, None) for x in people]
        out.append((riding, crown([cand(who, party, v) for (who, party), v in zip(split, votes)])))
    return out


# ---------------------------------------------------------------- Wikipedia -> [(riding, [cand, ...])]
def wikipedia(eid, revision):
    code, year = eid.split("-")
    slug = "%s_%s_general_election" % (year, PLACES[code].replace(" ", "_"))
    text = wikitables.article(slug, revision, os.path.join(RAW, code, "wikipedia-%s.json" % year))
    parties = code not in ("nt", "nu")
    out = []
    for riding, rows in (wikitables.party_seats if parties else wikitables.territory_seats)(text):
        fixes = dict(FIXES.get(eid, {}).get(riding_fix(eid, riding), {}))
        used, people = set(), []
        for r in rows:
            who, col = r["name"], r["col"]
            if isinstance(fixes.get(col), list):                 # a whole cell given by hand
                people += [cand(n, c, v, r["elected"]) for n, c, v in fixes[col]]
                used.add(col)
                continue
            if isinstance(fixes.get(who), tuple):
                used.add(who)
                who = fixes[who][1]
            votes, party = r["votes"], CODES.get(r["mark"] or col)
            for k in (who, col):
                if isinstance(fixes.get(k), int):
                    if fixes[k] == votes:
                        stop(eid, "%s: the correction for %s is already in the article" % (riding, k))
                    votes = fixes[k]
                    used.add(k)
                elif isinstance(fixes.get(k), str):
                    party = fixes[k]
                    used.add(k)
            people.append(cand(who, party if parties else "NON", votes, r["elected"], r["acclaimed"]))
        if "+" in fixes:
            people += [cand(n, c, v) for n, c, v in fixes["+"]]
            used.add("+")
        unused = {k for k, v in fixes.items() if v is not None} - used
        if unused:
            stop(eid, "%s: correction not used: %s" % (riding, sorted(unused)))
        out.append((riding, people))
    if not parties:
        out = territories(eid, out)
    return out


def riding_fix(eid, riding):
    return next((k for k in FIXES.get(eid, {}) if norm(k) == norm(riding)), None)


def territories(eid, seats):
    """The article lists a riding again when it voted later; the later vote has the figures."""
    merged = {}
    for riding, people in seats:
        if people or riding not in merged:
            merged[riding] = people
    for riding, people in DECIDING_VOTE.get(eid, {}).items():
        merged[riding] = [cand(n, "NON", v) for n, v in people]
    for riding, name in ACCLAIMED.get(eid, {}).items():
        merged[riding] = [cand(name, "NON", 0, acclaimed=True)]
    for riding, people in merged.items():
        if len(people) == 1:
            people[0]["elected"] = people[0]["acclaimed"]
        elif people:
            crown(people)
    return list(merged.items())


def parties_from_wikipedia(eid, revision, seats):
    """Nova Scotia's 2021 workbook has no party names: take each candidate's from the article. Votes must agree."""
    article = {norm(r): c for r, c in wikipedia(eid, revision)}
    for riding, people in seats:
        other = article.get(norm(riding)) or stop(eid, "%s isn't in the article" % riding)
        if sorted(c["votes"] for c in people) != sorted(c["votes"] for c in other):
            stop(eid, "%s: the article's votes differ from the workbook's" % riding)
        for c in people:
            match = [o for o in other if norm(o["name"].split()[-1]) == norm(c["name"].split()[-1])
                     and o["votes"] == c["votes"]]
            if len(match) != 1:
                stop(eid, "%s: can't match %s" % (riding, c["name"]))
            c["code"], c["name"] = match[0]["code"], match[0]["name"]      # the workbook has surnames in capitals
    return seats


# ---------------------------------------------------------------- one election
def build(eid):
    code, year = eid.split("-")
    date, bset, revision, url, want_seats, want_votes = ELECTIONS[eid]
    if eid in WORKBOOKS:
        seats = (new_brunswick if code == "nb" else nova_scotia)(eid, url)
        source = AGENCY[code]
        if revision:
            seats = parties_from_wikipedia(eid, revision, seats)
            source += ", with candidates’ parties from Wikipedia"
    else:
        seats = wikipedia(eid, revision)
        source = "Wikipedia, checked against %s’s official figures" % AGENCY[code]

    # Riding names: the map's spelling, or the name the riding had then.
    names = {}
    if bset:
        with open(os.path.join(MAPS, bset + ".geojson"), encoding="utf-8") as f:
            names = {norm(ft["properties"]["name"]): ft["properties"]["name"] for ft in json.load(f)["features"]}
    then = THEN.get(eid, {})
    lookup = {**names, **{norm(old): new for new, old in then.items()}}
    lookup.update({norm(a): next((new for new, old in then.items() if old == b), b)
                   for a, b in ALIASES.get(eid, {}).items()})
    out, seen = [], set()
    for riding, people in seats:
        shape = lookup.get(norm(riding)) if bset else riding
        if not shape:
            stop(eid, "%s isn't on the map %s" % (riding, bset))
        name = then.get(shape, shape)
        seen.add(shape)
        winners = [c for c in people if c["elected"]]
        if len(winners) != 1 or winners[0]["votes"] != max(c["votes"] for c in people):
            stop(eid, "%s: winner isn't clear" % name)
        row = []
        for c in sorted(people, key=lambda c: (-c["votes"], not c["elected"])):
            party = CODES.get(c["code"], c["code"])
            label = "Independent" if party == "IND" else LABELS[code].get(party)
            if not label or not c["name"] or re.search(r"[\d|{}\[\]]", c["name"]) or not isinstance(c["votes"], int):
                stop(eid, "%s: can't read %r" % (name, c))
            c["code"] = party
            if c["votes"] == 0 and not c["acclaimed"] and eid != "nu-2017":
                stop(eid, "%s: %s has no votes" % (name, c["name"]))
            row.append({"name": c["name"], "partyName": label, "votes": c["votes"], "elected": c["elected"],
                        **({"acclaimed": True} if c["acclaimed"] else {})})
        note = NOTES.get(eid, {}).get(name)
        out.append({"name": name, "candidates": row, **({"note": note} if note else {})})

    # Checks against what was published.
    won = Counter(c["code"] for _, p in seats for c in p if c["elected"])
    votes = Counter()
    for _, p in seats:
        for c in p:
            votes[c["code"]] += c["votes"]
    if len(out) != sum(want_seats.values()) or len({s["name"] for s in out}) != len(out):
        stop(eid, "%d ridings, expected %d" % (len(out), sum(want_seats.values())))
    if bset and seen != set(names.values()):
        stop(eid, "ridings on the map without a result: %s" % sorted(set(names.values()) - seen))
    if dict(won) != want_seats:
        stop(eid, "seats %s, published %s" % (dict(won), want_seats))
    got = {"TOTAL": sum(votes.values())} if set(want_votes) == {"TOTAL"} else dict(votes)
    if got != want_votes:
        stop(eid, "votes %s, published %s" % (got, want_votes))
    missing = [r for r in NOTES.get(eid, {}) if not any(s["name"] == r for s in out)]
    if missing:
        stop(eid, "note for an unknown riding: %s" % missing)

    out.sort(key=lambda s: s["name"])
    doc = {"jurisdiction": code, "year": int(year), "date": date, "title": "%s %s Election" % (year, PLACES[code]),
           "source": source, "sourceURL": url, "final": True, "seats": out}
    if revision:
        doc["wikipediaURL"] = "https://en.wikipedia.org/w/index.php?oldid=%d" % revision
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, eid + ".json")
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(path + ".part", path)
    print("%s  %2d ridings, %3d candidates, %7d votes | %s | %s" % (
        eid, len(out), sum(len(s["candidates"]) for s in out), sum(votes.values()),
        ", ".join("%s %d" % x for x in won.most_common()), "votes match"))


if __name__ == "__main__":
    for eid in sys.argv[1:] or ELECTIONS:
        build(eid)
