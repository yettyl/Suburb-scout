import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw"
INTERIM = ROOT / "data/interim"
INTERIM.mkdir(parents=True, exist_ok=True)
SITE_DATA = ROOT / "docs/data"
SITE_DATA.mkdir(parents=True, exist_ok=True)

CENTRE = (-37.8183, 144.9671)        # Flinders Street Station (lat, lon)
RADIUS_KM = 30
H3_RES = 9                           # ~175 m hexagon edge, ~0.1 km2 per cell
EXTRACT_BBOX = (144.68, -38.02, 145.30, -37.53)  # OSM extract coverage (w, s, e, n)

_LAT0 = math.radians(CENTRE[0])


def project(lonlat):
    """lon/lat -> local metres (equirectangular around Melbourne; fine for 30 km)."""
    a = np.asarray(lonlat, dtype=np.float64)
    x = (a[..., 0] - CENTRE[1]) * 111_320 * math.cos(_LAT0)
    y = (a[..., 1] - CENTRE[0]) * 110_540
    return np.stack([x, y], axis=-1)


def haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(a))
