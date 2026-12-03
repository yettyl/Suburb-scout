import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
INTERIM = ROOT / "data/interim"
INTERIM.mkdir(parents=True, exist_ok=True)
SITE_DATA = ROOT / "docs/data"
SITE_DATA.mkdir(parents=True, exist_ok=True)

CENTRE = (-37.8183, 144.9671)        # Flinders Street Station (lat, lon); commute target and map origin
H3_RES = 9                           # ~175 m hexagon edge, ~0.1 km2 per cell

# Map coverage: the 31 councils of metropolitan Melbourne (boundaries downloaded by download.py)
AREA_FILE = RAW / "vic/metro_lgas.json"
EDGE_PAD_DEG = 0.12                  # ~10 km margin so schools/shops just over the border still count


@lru_cache(None)
def area():
    """Union of the 31 metropolitan council boundaries (shapely geometry, lon/lat)."""
    from shapely.geometry import shape
    from shapely.ops import unary_union
    fc = json.load(open(AREA_FILE))
    return unary_union([shape(f["geometry"]) for f in fc["features"]])


@lru_cache(None)
def _near_area():
    from shapely.prepared import prep
    return prep(area().buffer(EDGE_PAD_DEG))


def area_bbox(pad=EDGE_PAD_DEG):
    w, s, e, n = area().bounds
    return (w - pad, s - pad, e + pad, n + pad)


def near_area(lon, lat):
    """True if a point is inside the metro area or within ~10 km of its border."""
    from shapely.geometry import Point
    return lon == lon and lat == lat and _near_area().contains(Point(lon, lat))


EXTRACT_BBOX = area_bbox() if AREA_FILE.exists() else (144.68, -38.02, 145.30, -37.53)  # OSM coverage (w, s, e, n)

_LAT0 = math.radians(CENTRE[0])


def project(lonlat):
    """lon/lat -> local metres (equirectangular around Melbourne; within ~1.5% across the metro area)."""
    a = np.asarray(lonlat, dtype=np.float64)
    x = (a[..., 0] - CENTRE[1]) * 111_320 * math.cos(_LAT0)
    y = (a[..., 1] - CENTRE[0]) * 110_540
    return np.stack([x, y], axis=-1)


def haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(a))
