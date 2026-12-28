#!/bin/zsh
# Simplify each province's and territory's riding boundaries (data-raw/geo/prov/<code>/, downloaded by
# tools/prov/*.py) into small GeoJSON: data-build/geo/<code>.geojson, one feature per riding with "name".
# Coastal ridings are cut back to the land with the same mask as the federal map (see build_geo.sh).
# Needs node on PATH and `npm install` in tools/ (mapshaper). Run build_geo.sh first (it makes the mask).
set -euo pipefail
cd "${0:A:h}"
M=node_modules/.bin/mapshaper
G=../data-raw/geo/prov
O=../data-build/geo
MASK=../data-raw/geo/ne/canada-land-mask.geojson
mkdir -p $O

prov() { # prov <map> <source file under data-raw/geo/prov> <name field> <simplify interval in metres> <min island km2>
         #      [shoreline: a map already built here, for older files that run out over rivers and lakes]
  local shore=(); [[ -n "${6:-}" ]] && shore=(-clip $O/$6.geojson)
  $M $G/$2 -rename-fields name=$3 -filter-fields name -dissolve2 fields=name \
    -proj wgs84 -clip $MASK $shore -simplify interval=$4 keep-shapes -filter-islands min-area=${5}km2 -clean \
    -o $O/$1.geojson precision=0.0001 2>&1 | grep '\[o\]'
}

[[ $# -eq 0 || " $* " == *" on "* ]] && prov on on/on-2015.geojson name 150 3
[[ $# -eq 0 || " $* " == *" qc "* ]] && prov qc qc/qc-2026.geojson name 150 3
[[ $# -eq 0 || " $* " == *" bc "* ]] && prov bc bc/british-columbia-electoral-districts-2023-redistribution.geojson name 200 5
[[ $# -eq 0 || " $* " == *" ab "* ]] && prov ab ab/alberta-electoral-districts-2017.geojson name 150 3
[[ $# -eq 0 || " $* " == *" sk "* ]] && prov sk sk/saskatchewan-electoral-districts-representation-act-2022.geojson name 150 3
[[ $# -eq 0 || " $* " == *" mb "* ]] && prov mb mb/manitoba-electoral-districts-2018.geojson name 150 3
[[ $# -eq 0 || " $* " == *" yt "* ]] && prov yt yt/yt-districts.geojson name 120 5
[[ $# -eq 0 || " $* " == *" nt "* ]] && prov nt nt/nt-districts.geojson name 150 10
[[ $# -eq 0 || " $* " == *" nu "* ]] && prov nu nu/nu-districts.geojson name 250 20
[[ $# -eq 0 || " $* " == *" nb "* ]] && prov nb nb/new-brunswick-electoral-districts-2024.geojson name 80 1
[[ $# -eq 0 || " $* " == *" ns "* ]] && prov ns ns/nova-scotia-electoral-districts-2019.geojson name 80 1
[[ $# -eq 0 || " $* " == *" pe "* ]] && prov pe pe/prince-edward-island-electoral-districts-2017.geojson name 40 0.5
[[ $# -eq 0 || " $* " == *" nl "* ]] && prov nl nl/newfoundland-and-labrador-electoral-districts.geojson name 150 5

# Earlier maps, named <code><year of the redistribution>; build_data.py's PROV_MAPS says which election used which.
[[ $# -eq 0 || " $* " == *" bc1999 "* ]] && prov bc1999 bc/bc1999.geojson name 200 5
[[ $# -eq 0 || " $* " == *" bc2008 "* ]] && prov bc2008 bc/bc2008.geojson name 200 5
[[ $# -eq 0 || " $* " == *" bc2015 "* ]] && prov bc2015 bc/bc2015.geojson name 200 5
[[ $# -eq 0 || " $* " == *" ab2003 "* ]] && prov ab2003 ab/ab2003.geojson name 150 3
[[ $# -eq 0 || " $* " == *" ab2010 "* ]] && prov ab2010 ab/ab2010.geojson name 150 3
[[ $# -eq 0 || " $* " == *" sk2002 "* ]] && prov sk2002 sk/sk2002.geojson name 150 3
[[ $# -eq 0 || " $* " == *" sk2012 "* ]] && prov sk2012 sk/sk2012.geojson name 150 3
[[ $# -eq 0 || " $* " == *" mb2008 "* ]] && prov mb2008 mb/mb2008.geojson name 150 3
[[ $# -eq 0 || " $* " == *" on2005 "* ]] && prov on2005 on/on-2005.geojson name 150 3 on
[[ $# -eq 0 || " $* " == *" qc2017 "* ]] && prov qc2017 qc/circ_2017_sanseau.json nom 150 3
[[ $# -eq 0 || " $* " == *" qc2011 "* ]] && prov qc2011 qc/CEP_2011/CEP_2011.shp NomCEP2011 200 4
[[ $# -eq 0 || " $* " == *" qc2001 "* ]] && prov qc2001 qc/CEP_2001/CEP_2001.shp NomCEP2001 200 4 qc2011

shp() { # like prov, for a shapefile whose riding names are put right by a table (last argument)
  $M $G/$2 -rename-fields fileName=$3 -join $G/$6 keys=fileName,fileName fields=name string-fields=fileName \
    -filter-fields name -dissolve2 fields=name -proj wgs84 -clip $MASK -simplify interval=$4 keep-shapes \
    -filter-islands min-area=${5}km2 -clean -o $O/$1.geojson precision=0.0001 2>&1 | grep '\[o\]'
}
[[ $# -eq 0 || " $* " == *" nb2006 "* ]] && prov nb2006 nb/nb2006.geojson name 80 1
[[ $# -eq 0 || " $* " == *" nb2013 "* ]] && prov nb2013 nb/nb2013.geojson name 80 1
[[ $# -eq 0 || " $* " == *" ns2003 "* ]] && shp ns2003 ns/2003/ProvincialDistricts.shp DISTRICT 150 2 ns/ns2003.names.csv
[[ $# -eq 0 || " $* " == *" ns2012 "* ]] && prov ns2012 ns/ns2012.geojson name 80 1
[[ $# -eq 0 || " $* " == *" pe2006 "* ]] && prov pe2006 pe/pe2006.geojson name 40 0.5
[[ $# -eq 0 || " $* " == *" nl2006 "* ]] && prov nl2006 nl/nl2006.geojson name 300 10
[[ $# -eq 0 || " $* " == *" yt2008 "* ]] && shp yt2008 yt/2008/Yukon_Electoral_Districts_2015.shp ELECT_NAME 120 5 yt/yt2008.names.csv
[[ $# -eq 0 || " $* " == *" nt2006 "* ]] && shp nt2006 nt/2006/BND_LEG_ElectoralDistricts.shp ED 150 10 nt/nt2006.names.csv
[[ $# -eq 0 || " $* " == *" nu2011 "* ]] && prov nu2011 nu/nu2011.geojson name 600 50
true
