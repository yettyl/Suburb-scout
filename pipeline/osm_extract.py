"""Step 1: pull roads + points of interest for metro Melbourne out of the Victoria OpenStreetMap extract.

Outputs (data/interim/):
  roads.npz   - edge list (node ids, lengths, drive speeds, walk/drive flags) + node coords
  pois.json   - categorised points of interest (playgrounds, supermarkets, GPs, ...)
  green.json  - sample points along qualifying green spaces (large parks, rivers, trails)
"""
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import osmium
from shapely import wkb
from shapely.geometry import LineString

ROOT = Path(__file__).resolve().parents[1]
from common import EXTRACT_BBOX
PBF = ROOT / "data/raw/osm/victoria.osm.pbf"
W, S, E, N = EXTRACT_BBOX


def inside(lon, lat):
    return W <= lon <= E and S <= lat <= N
OUT = ROOT / "data/interim"
OUT.mkdir(parents=True, exist_ok=True)

WALK = {"trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
        "living_street", "service", "primary_link", "secondary_link", "tertiary_link",
        "pedestrian", "footway", "path", "cycleway", "steps", "track", "road"}
# default car speeds (km/h); real-world average incl. intersections, not the speed limit
DRIVE = {"motorway": 80, "motorway_link": 50, "trunk": 50, "trunk_link": 40,
         "primary": 42, "primary_link": 35, "secondary": 38, "secondary_link": 30,
         "tertiary": 34, "tertiary_link": 28, "unclassified": 30, "residential": 28,
         "living_street": 12, "service": 12, "road": 25}
TRAIL_RE = re.compile(r"trail|track|creek|river|linear|parklands|yarra|maribyrnong|bay", re.I)
MIN_PARK_M2 = 20_000   # "large recreation area" = 2 ha or more

def m2(geom):
    """Approximate area in m2 of a lon/lat shapely geometry."""
    lat = geom.centroid.y
    kx, ky = 111_320 * math.cos(math.radians(lat)), 110_540
    return geom.area * kx * ky


def sample_line(coords, step_m=150):
    """Return points every ~step_m along a coordinate list."""
    pts = [coords[0]]
    acc = 0.0
    for (x1, y1), (x2, y2) in zip(coords, coords[1:]):
        d = math.hypot((x2 - x1) * 88_000, (y2 - y1) * 111_000)
        acc += d
        if acc >= step_m:
            pts.append((x2, y2)); acc = 0.0
    pts.append(coords[-1])
    return pts


class Handler(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.wkb = osmium.geom.WKBFactory()
        self.u, self.v, self.length, self.speed, self.walk, self.drive = [], [], [], [], [], []
        self.nodes = {}
        self.pois = {k: [] for k in ["playground", "supermarket", "gp", "hospital_ed",
                                     "hospital", "childcare"]}
        self.green = {"park": [], "river": [], "trail": []}

    # ---------- points of interest (nodes, ways and areas) ----------
    def classify(self, tags):
        cats = []
        lei, am, hc, shop = tags.get("leisure"), tags.get("amenity"), tags.get("healthcare"), tags.get("shop")
        if lei == "playground":
            cats.append("playground")
        if shop == "supermarket":
            cats.append("supermarket")
        if am in ("doctors",) or hc == "doctor" or (am == "clinic" and hc in (None, "clinic", "doctor")):
            cats.append("gp")
        if am == "hospital" or hc == "hospital":
            cats.append("hospital_ed" if tags.get("emergency") == "yes" else "hospital")
        if am in ("childcare", "kindergarten"):
            cats.append("childcare")
        return cats

    def add_poi(self, cats, lon, lat, tags):
        for c in cats:
            self.pois[c].append({"lon": round(lon, 6), "lat": round(lat, 6),
                                 "name": tags.get("name", "")})

    def node(self, n):
        cats = self.classify(n.tags)
        if cats and n.location.valid() and inside(n.location.lon, n.location.lat):
            self.add_poi(cats, n.location.lon, n.location.lat, n.tags)

    def way(self, w):
        ends = [n.location for n in (w.nodes[0], w.nodes[len(w.nodes) - 1]) if n.location.valid()] if len(w.nodes) else []
        if not any(inside(l.lon, l.lat) for l in ends):
            return
        hw = w.tags.get("highway")
        if hw and w.tags.get("area") != "yes":
            access = w.tags.get("access", "")
            walkable = hw in WALK and w.tags.get("foot") != "no" and access not in ("private", "no")
            drivable = hw in DRIVE and access not in ("private", "no") and w.tags.get("motor_vehicle") != "no"
            if walkable or drivable:
                spd = DRIVE.get(hw, 0)
                ms = w.tags.get("maxspeed", "")
                if drivable and ms.isdigit():
                    spd = min(spd, int(ms) * 0.8) if spd else int(ms) * 0.7
                prev = None
                for nd in w.nodes:
                    if not nd.location.valid():
                        prev = None; continue
                    self.nodes[nd.ref] = (nd.location.lon, nd.location.lat)
                    if prev is not None:
                        (x1, y1), (x2, y2) = self.nodes[prev], self.nodes[nd.ref]
                        d = math.hypot((x2 - x1) * 111_320 * math.cos(math.radians(y1)), (y2 - y1) * 110_540)
                        self.u.append(prev); self.v.append(nd.ref); self.length.append(d)
                        self.speed.append(spd); self.walk.append(walkable); self.drive.append(drivable)
                    prev = nd.ref
            # named walking/cycling trails count as green space
            if hw in ("path", "footway", "cycleway") and TRAIL_RE.search(w.tags.get("name", "")):
                coords = [(n.location.lon, n.location.lat) for n in w.nodes if n.location.valid()]
                if len(coords) > 1:
                    ls = LineString(coords)
                    if ls.length * 95_000 > 300:  # ignore tiny connector stubs
                        self.green["trail"] += [(round(x, 6), round(y, 6)) for x, y in sample_line(coords)]
        if w.tags.get("waterway") == "river":
            coords = [(n.location.lon, n.location.lat) for n in w.nodes if n.location.valid()]
            if len(coords) > 1:
                self.green["river"] += [(round(x, 6), round(y, 6)) for x, y in sample_line(coords)]
        cats = self.classify(w.tags)
        if cats and not w.is_closed():
            locs = [n.location for n in w.nodes if n.location.valid()]
            if locs:
                self.add_poi(cats, locs[0].lon, locs[0].lat, w.tags)

    def area(self, a):
        tags = a.tags
        cats = self.classify(tags)
        lei = tags.get("leisure")
        is_green = lei in ("park", "nature_reserve", "recreation_ground") or tags.get("boundary") == "protected_area"
        if not cats and not is_green:
            return
        try:
            geom = wkb.loads(self.wkb.create_multipolygon(a), hex=True)
        except Exception:
            return
        c0 = geom.representative_point()
        if not inside(c0.x, c0.y):
            return
        if cats:
            c = geom.representative_point()
            self.add_poi(cats, c.x, c.y, tags)
        if is_green and m2(geom) >= MIN_PARK_M2:
            name = tags.get("name", "")
            for poly in getattr(geom, "geoms", [geom]):
                pts = sample_line(list(poly.exterior.coords), step_m=120)
                self.green["park"] += [(round(x, 6), round(y, 6), name) for x, y in pts]


def main():
    h = Handler()
    print("reading", PBF, file=sys.stderr)
    h.apply_file(str(PBF), locations=True)
    ids = np.array(list(h.nodes.keys()), dtype=np.int64)
    coords = np.array(list(h.nodes.values()), dtype=np.float64)
    np.savez_compressed(OUT / "roads.npz", ids=ids, coords=coords,
                        u=np.array(h.u, dtype=np.int64), v=np.array(h.v, dtype=np.int64),
                        length=np.array(h.length, dtype=np.float32),
                        speed=np.array(h.speed, dtype=np.float32),
                        walk=np.array(h.walk, dtype=bool), drive=np.array(h.drive, dtype=bool))
    json.dump(h.pois, open(OUT / "pois.json", "w"))
    json.dump(h.green, open(OUT / "green.json", "w"))
    print("nodes", len(ids), "edges", len(h.u), file=sys.stderr)
    for k, v in h.pois.items():
        print(f"  {k}: {len(v)}", file=sys.stderr)
    for k, v in h.green.items():
        print(f"  green/{k}: {len(v)} sample points", file=sys.stderr)


if __name__ == "__main__":
    main()
