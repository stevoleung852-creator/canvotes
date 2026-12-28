#!/bin/zsh
# Simplify raw riding boundary files (data-raw/geo) into small GeoJSON (data-build/geo).
# Each output feature has "num" (Elections Canada's riding number) and "name" (English name).
#   Federal: fed<representation order year>.geojson, whole country
#     fed2003  308 ridings  (2004, 2006, 2008, 2011 elections)
#     fed2013  338 ridings  (2015, 2019, 2021)
#     fed2023  343 ridings  (2025)
# Needs node on PATH and `npm install` in tools/ (mapshaper).
set -euo pipefail
cd "${0:A:h}"
M=node_modules/.bin/mapshaper
G=../data-raw/geo
O=../data-build/geo
mkdir -p $O

# The 2003 boundaries come only as KMZ: unzip to fed2003/doc.kml, then convert.
[[ -f $G/fed2003/fed2003.geojson ]] || python3 -I kml_to_geojson.py $G/fed2003/doc.kml $G/fed2003/fed2003.geojson

# Elections Canada draws ridings out over the sea (Hudson Bay, the Arctic Ocean up to the pole). Cut them back to
# the land, using Natural Earth's 1:10m coastline (public domain; ne_10m_land in data-raw/geo/ne) pushed 3 km out
# to sea so its coarser coast never trims real shoreline. Lakes are left alone.
MASK=$G/ne/canada-land-mask.geojson
[[ -f $MASK ]] || $M $G/ne/ne_10m_land.shp -clip bbox=-145,40,-50,86 -explode -filter-islands min-area=2km2 \
  -buffer 3km -dissolve2 -o $MASK 2>&1 | grep '\[o\]'

fed() { # fed <source> <number field> <name field> <out>
  $M $G/$1 -rename-fields num=$2,name=$3 -filter-fields num,name -dissolve2 fields=num,name \
    -proj wgs84 -clip $MASK -simplify 4% keep-shapes -filter-islands min-area=10km2 -clean \
    -o $O/$4.geojson precision=0.0005 2>&1 | grep '\[o\]'
}

fed fed2023/FED_CA_2023_EN.shp   FED_NUM ED_NAMEE fed2023
fed fed2013/FED_CA_2_2_ENG.shp   FED_NUM ENNAME   fed2013
fed fed2003/fed2003.geojson      FED_NUM NAME     fed2003
