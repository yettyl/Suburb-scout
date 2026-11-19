#!/bin/sh
# Rebuild all website data from the downloaded sources in data/raw.
# Usage (from the suburb-scout folder):  sh pipeline/run_all.sh
set -e
cd "$(dirname "$0")"
PY=../.venv/bin/python
$PY osm_extract.py      # roads, parks, playgrounds, childcare, supermarkets, GPs, hospitals
rm -f ../data/interim/station_times.json
$PY gtfs_commute.py     # train minutes to Flinders St
$PY childcare.py       # ACECQA childcare register, geocoded with Vicmap Address
$PY prices.py         # median house prices from the Valuer-General PDF
$PY build_grid.py       # hexagons + walking/driving distances
$PY build_layers.py     # school zones, crime, hazards -> docs/data/*.json
echo "Done. Website data is in docs/data/"
