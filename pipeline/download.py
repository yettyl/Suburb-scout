"""Download the datasets that can be fetched automatically, for the 31 metropolitan Melbourne councils.

  metro council boundaries      Vicmap Admin (lga_polygon)                      -> data/raw/vic/metro_lgas.json
  suburbs / postcodes           Vicmap Admin (locality_polygon, postcode_polygon) -> data/raw/vic/localities.json, postcodes.json
  bushfire prone areas          DEECA (bushfire_prone_area)                     -> data/raw/vic/bpa.json
  flood / bushfire / airport    Vicmap Planning overlays (plan_overlay)         -> data/raw/vic/overlays.json
  streets, parks, shops, etc.   OpenStreetMap Victoria extract (openstreetmap.fr) -> data/raw/osm/victoria.osm.pbf

Usage:  .venv/bin/python pipeline/download.py [--only name ...]
Sources that block scripts (crime statistics, ACECQA childcare register, Valuer-General prices) are
downloaded by hand; see README.
"""
import json
import sys
import time

import requests
from shapely.geometry import shape
from shapely.ops import unary_union

from common import RAW

UA = {"User-Agent": "whereto-data-refresh/1.0 (open data download)"}
WFS = "https://opendata.maps.vic.gov.au/geoserver/wfs"
OSM_PBF = "https://download.openstreetmap.fr/extracts/oceania/australia/victoria-latest.osm.pbf"

# The 31 councils of metropolitan Melbourne (Victorian Government definition)
METRO_LGAS = [
    "BANYULE", "BAYSIDE", "BOROONDARA", "BRIMBANK", "CARDINIA", "CASEY", "DAREBIN", "FRANKSTON",
    "GLEN EIRA", "GREATER DANDENONG", "HOBSONS BAY", "HUME", "KINGSTON", "KNOX", "MANNINGHAM",
    "MARIBYRNONG", "MAROONDAH", "MELBOURNE", "MELTON", "MERRI-BEK", "MONASH", "MOONEE VALLEY",
    "MORNINGTON PENINSULA", "NILLUMBIK", "PORT PHILLIP", "STONNINGTON", "WHITEHORSE", "WHITTLESEA",
    "WYNDHAM", "YARRA", "YARRA RANGES",
]
HAZARD_CODES = ("BMO", "LSIO", "FO", "SBO")


def wfs(layer, cql=None, props=None, page=5000):
    """All features of a layer (optionally filtered), paging through the server's limit."""
    feats, start = [], 0
    while True:
        params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "outputFormat": "application/json",
                  "typeNames": f"open-data-platform:{layer}", "srsName": "EPSG:4326", "count": page,
                  "startIndex": start, "sortBy": "ufi" if layer != "plan_overlay" and layer != "bushfire_prone_area" else "pfi"}
        if layer == "bushfire_prone_area":
            params.pop("sortBy")
        if cql:
            params["CQL_FILTER"] = cql
        if props:
            params["propertyName"] = props
        for attempt in range(4):
            try:
                r = requests.post(WFS, data=params, headers=UA, timeout=300)
                r.raise_for_status()
                d = r.json()
                break
            except (requests.RequestException, ValueError):
                if attempt == 3:
                    raise
                time.sleep(10 * (attempt + 1))
        batch = d.get("features", [])
        feats += batch
        print(f"  {layer}: {len(feats)} features", file=sys.stderr)
        if len(batch) < page:
            return {"type": "FeatureCollection", "features": feats}
        start += page


def bbox_cql(b, geom="geom"):
    w, s, e, n = b
    return f"BBOX({geom},{s},{w},{n},{e},'urn:ogc:def:crs:EPSG::4326')"   # this server wants lat,lon order


def save(fc, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    json.dump(fc, open(path, "w"), separators=(",", ":"))
    print(f"saved {path.relative_to(RAW.parent.parent)} ({len(fc['features'])} features)", file=sys.stderr)


def metro_lgas():
    names = ",".join(f"'{n}'" for n in METRO_LGAS)
    fc = wfs("lga_polygon", cql=f"lga_name IN ({names})")
    found = {f["properties"]["lga_name"] for f in fc["features"]}
    missing = set(METRO_LGAS) - found
    if missing:
        raise SystemExit(f"council boundaries missing for: {sorted(missing)}")
    save(fc, RAW / "vic/metro_lgas.json")


def area_bbox(pad=0.02):
    fc = json.load(open(RAW / "vic/metro_lgas.json"))
    w, s, e, n = unary_union([shape(f["geometry"]) for f in fc["features"]]).bounds
    return (w - pad, s - pad, e + pad, n + pad)


def admin():
    b = area_bbox()
    save(wfs("locality_polygon", cql=bbox_cql(b)), RAW / "vic/localities.json")
    save(wfs("postcode_polygon", cql=bbox_cql(b)), RAW / "vic/postcodes.json")


def hazards():
    b = area_bbox()
    save(wfs("bushfire_prone_area", cql=bbox_cql(b)), RAW / "vic/bpa.json")
    codes = " OR ".join(f"zone_code LIKE '{c}%'" for c in HAZARD_CODES)
    save(wfs("plan_overlay", cql=f"({codes}) AND {bbox_cql(b)}"), RAW / "vic/overlays.json")


def osm():
    dest = RAW / "osm/victoria.osm.pbf"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    with requests.get(OSM_PBF, headers=UA, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
                done += len(chunk)
        if total and done != total:
            raise SystemExit(f"OSM download incomplete ({done} of {total} bytes)")
    tmp.replace(dest)
    print(f"saved {dest.name} ({done / 1e6:.0f} MB)", file=sys.stderr)


STEPS = {"metro_lgas": metro_lgas, "admin": admin, "hazards": hazards, "osm": osm}

if __name__ == "__main__":
    only = sys.argv[sys.argv.index("--only") + 1:] if "--only" in sys.argv else list(STEPS)
    for name in only:
        print(f"== {name}", file=sys.stderr)
        STEPS[name]()
