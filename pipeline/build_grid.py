"""Step 2: hexagon grid + network travel distances/times to each amenity type.

Outputs data/interim/grid.npz with, per hexagon:
  h3 id, centre lon/lat, walk metres to the nearest station and childcare centre,
  road km to nearest private secondary school, train commute minutes to the CBD station (walk if a station is within
  WALKABLE_STATION_M, otherwise drive, park & ride).
"""
import json
import math
import sys
from pathlib import Path

import h3
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra, connected_components
from scipy.spatial import cKDTree
from shapely.geometry import shape, Point
from shapely.strtree import STRtree

from common import ROOT, INTERIM, CENTRE, H3_RES, EXTRACT_BBOX, project, haversine_m, area
import gtfs_commute
import schools as schools_mod

WALK_SPEED_M_PER_MIN = 80  # ~4.8 km/h
PARK_RIDE_MAX_DRIVE_MIN = 45   # drive & park: best station within this drive (remote areas: the nearest station)
NO_PARK_RIDE_KM = 2.5          # no park & ride at stations this close to the CBD station
WALKABLE_STATION_M = 1200  # nearest station within this walk (~15 min): walk + train; further: drive, park + train


ROAD_MAX_M = 400   # hexagons with no street within this distance (national parks, forests) are left out


def make_grid():
    """Hexagons covering the 31 metropolitan councils, on land, with a street nearby."""
    cells = h3.geo_to_cells(area().__geo_interface__, H3_RES)
    loc = json.load(open(ROOT / "data/raw/vic/localities.json"))
    tree = STRtree([shape(f["geometry"]) for f in loc["features"]])
    r = np.load(INTERIM / "roads.npz")
    used = np.unique(np.concatenate([r["u"][r["drive"]], r["v"][r["drive"]]]))
    pos = np.searchsorted(r["ids"], used) if np.all(np.diff(r["ids"]) > 0) else None
    if pos is None:
        order = np.argsort(r["ids"])
        pos = order[np.searchsorted(r["ids"], used, sorter=order)]
    roads = cKDTree(project(r["coords"][pos]))
    out, no_land, no_road = [], 0, 0
    for c in cells:
        lat, lon = h3.cell_to_latlng(c)
        if len(tree.query(Point(lon, lat), predicate="intersects")) == 0:
            no_land += 1
            continue  # in the bay / outside Victoria's land localities
        out.append((c, lon, lat))
    xy = project(np.array([(lon, lat) for _, lon, lat in out]))
    dist, _ = roads.query(xy)
    keep = dist <= ROAD_MAX_M
    no_road = int((~keep).sum())
    out = [o for o, k in zip(out, keep) if k]
    print(f"cells {len(out)} (dropped {no_land} on water, {no_road} with no street within {ROAD_MAX_M} m)", file=sys.stderr)
    return out


class Network:
    def __init__(self, mode):
        r = np.load(INTERIM / "roads.npz")
        ids, coords = r["ids"], r["coords"]
        mask = r["walk"] if mode == "walk" else r["drive"]
        u, v = r["u"][mask], r["v"][mask]
        if mode == "walk":
            wgt = r["length"][mask].astype(np.float64)
        else:
            spd = np.maximum(r["speed"][mask], 5) * 1000 / 60  # m/min
            wgt = r["length"][mask] / spd  # minutes
            self.length_w = r["length"][mask].astype(np.float64)
        used = np.unique(np.concatenate([u, v]))
        index = {nid: i for i, nid in enumerate(ids)}
        pos = np.array([index[x] for x in used])
        self.xy = project(coords[pos])
        remap = {nid: i for i, nid in enumerate(used)}
        ui = np.fromiter((remap[x] for x in u), dtype=np.int64, count=len(u))
        vi = np.fromiter((remap[x] for x in v), dtype=np.int64, count=len(v))
        self.n = len(used)
        self.ui, self.vi = ui, vi
        self.mode = mode
        self.G = coo_matrix((np.maximum(wgt, 1e-3), (ui, vi)), shape=(self.n + 1, self.n + 1)).tocsr()
        # only snap onto the main connected network (ignore isolated path fragments)
        ncomp, lab = connected_components(self.G, directed=False)
        main = np.bincount(lab).argmax()
        self.snap_ids = np.where(lab[: self.n] == main)[0]
        self.tree = cKDTree(self.xy[self.snap_ids])
        print(mode, "network nodes", self.n, "edges", len(ui), file=sys.stderr)

    def snap(self, lonlat):
        d, i = self.tree.query(project(np.asarray(lonlat)))
        return d, self.snap_ids[i]

    def nearest_cost(self, lonlat_sources, max_snap=400, weight=None):
        """Network cost from every node to the nearest source point."""
        d, i = self.snap(lonlat_sources)
        i = np.unique(i[d < max_snap])
        G = self.G if weight is None else weight
        return dijkstra(G, directed=False, indices=i, min_only=True)

    def nearest_source(self, node_idx):
        """For every node: network cost to the nearest of node_idx, and which node that is."""
        dist, _, src = dijkstra(self.G, directed=False, indices=np.unique(node_idx), min_only=True,
                                return_predecessors=True)
        return dist, src

    def cost_with_offsets(self, node_idx, offsets):
        """Cost from every node to min over sources of (offset + network cost).
        Implemented with a virtual super-source node connected to every source."""
        virt = self.n
        G = self.G.tocoo()
        rows = np.concatenate([G.row, np.full(len(node_idx), virt)])
        cols = np.concatenate([G.col, node_idx])
        vals = np.concatenate([G.data, np.maximum(offsets, 1e-3)])
        G2 = coo_matrix((vals, (rows, cols)), shape=G.shape).tocsr()
        return dijkstra(G2, directed=False, indices=[virt])[0]


def main():
    cells = make_grid()
    lonlat = np.array([(lon, lat) for _, lon, lat in cells])
    pois = json.load(open(INTERIM / "pois.json"))
    green = json.load(open(INTERIM / "green.json"))
    res = {"h3": np.array([c for c, _, _ in cells]), "lon": lonlat[:, 0], "lat": lonlat[:, 1]}

    def pts(lst):
        return np.array([(p["lon"], p["lat"]) for p in lst])

    # ---------------- walking ----------------
    walk = Network("walk")
    snap_d, snap_i = walk.snap(lonlat)
    stations = gtfs_commute.station_times()  # list of dicts lon, lat, name, mins
    st_ll = np.array([(s["lon"], s["lat"]) for s in stations])
    res["walk_station_m"] = walk.nearest_cost(st_ll)[snap_i] + snap_d

    cc_file = INTERIM / "childcare.json"
    if cc_file.exists():  # ACECQA national register (geocoded) - preferred
        cc = json.load(open(cc_file))
        good = [c for c in cc if c["rating"] in ("Meeting", "Exceeding", "Excellent")]
        res["walk_childcare_m"] = walk.nearest_cost(pts(good))[snap_i] + snap_d        # rated Meeting NQS or better
        res["walk_childcare_any_m"] = walk.nearest_cost(pts(cc))[snap_i] + snap_d     # any approved centre
    else:  # fall back to OpenStreetMap
        res["walk_childcare_m"] = walk.nearest_cost(pts(pois["childcare"]))[snap_i] + snap_d
        res["walk_childcare_any_m"] = res["walk_childcare_m"]

    # commute = get to the NEAREST station + that station's train time to the CBD station.
    # Nearest station within WALKABLE_STATION_M on foot: walk there. Otherwise: drive to the nearest
    # station by road, plus 5 min to park and reach the platform.
    st_mins = np.array([s["mins"] for s in stations])

    def train_mins(snapped_nodes):
        best = {}
        for node, m in zip(snapped_nodes, st_mins):
            best[node] = min(m, best.get(node, 1e9))
        return best

    sd, si = walk.snap(st_ll)
    wdist, wsrc = walk.nearest_source(si)
    wmins = train_mins(si)
    walk_commute = (wdist[snap_i] + snap_d) / WALK_SPEED_M_PER_MIN + np.array([wmins.get(n, np.nan) for n in wsrc[snap_i]])

    # ---------------- driving ----------------
    drive = Network("drive")
    dd, di = drive.snap(lonlat)
    access_min = dd / 250  # walk/drive from cell centre onto the road graph (~15 km/h)
    # drive & park: best (drive + 5 min to park and reach the platform + train) among stations within
    # PARK_RIDE_MAX_DRIVE_MIN, skipping stations near the CBD (no commuter parking there).
    # Remote areas with no station in that range: the nearest station.
    sdd, sdi = drive.snap(st_ll)
    pr = [k for k, s in enumerate(stations) if haversine_m(s["lat"], s["lon"], *CENTRE) > NO_PARK_RIDE_KM * 1000]
    best = np.full(drive.G.shape[0], np.inf)
    for k in pr:
        d = dijkstra(drive.G, directed=False, indices=sdi[k], limit=PARK_RIDE_MAX_DRIVE_MIN)
        np.minimum(best, d + 5 + st_mins[k], out=best)
    if not np.isfinite(best[di]).all():
        ddist, dsrc = drive.nearest_source(sdi)
        dmins = train_mins(sdi)
        best = np.where(np.isfinite(best), best, ddist + 5 + np.array([dmins.get(n, np.nan) for n in dsrc]))
    drive_commute = best[di] + access_min
    park_ride = res["walk_station_m"] > WALKABLE_STATION_M
    res["commute_min"] = np.where(park_ride, drive_commute, walk_commute)
    res["commute_mode"] = park_ride.astype(np.int8)  # 1 = drive, park & ride
    # road distance (km) to nearest non-government secondary school
    G_len = coo_matrix((np.maximum(drive.length_w, 1e-3), (drive.ui, drive.vi)),
                       shape=(drive.n + 1, drive.n + 1)).tocsr()
    priv = schools_mod.private_secondary()
    res["private_km"] = (drive.nearest_cost(np.array([(s["lon"], s["lat"]) for s in priv]), weight=G_len)[di] + dd) / 1000

    np.savez_compressed(INTERIM / "grid.npz", **res)
    for k, v in res.items():
        if v.dtype.kind == "f":
            print(f"{k:22s} median {np.nanmedian(v):8.1f}  p90 {np.nanpercentile(v, 90):8.1f}  inf {np.isinf(v).sum()}", file=sys.stderr)


# hospitals with 24h emergency departments that OSM doesn't tag emergency=yes

if __name__ == "__main__":
    main()
