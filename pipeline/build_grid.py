"""Step 2: hexagon grid + network travel distances/times to each amenity type.

Outputs data/interim/grid.npz with, per hexagon:
  h3 id, centre lon/lat, walk metres to station / green space / childcare,
  drive minutes to supermarket / GP / emergency hospital,
  road km to nearest private secondary school, train commute minutes to Flinders Street.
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

from common import ROOT, INTERIM, CENTRE, RADIUS_KM, H3_RES, EXTRACT_BBOX, project, haversine_m
import gtfs_commute
import schools as schools_mod

WALK_SPEED_M_PER_MIN = 80  # ~4.8 km/h


def make_grid():
    lat0, lon0 = CENTRE
    # all cells within radius
    centre_cell = h3.latlng_to_cell(lat0, lon0, H3_RES)
    k = int(RADIUS_KM * 1000 / (h3.average_hexagon_edge_length(H3_RES, "m") * 1.5)) + 2
    cells = h3.grid_disk(centre_cell, k)
    loc = json.load(open(ROOT / "data/raw/vic/localities.json"))
    polys = [shape(f["geometry"]) for f in loc["features"]]
    tree = STRtree(polys)
    out = []
    w, s, e, n = EXTRACT_BBOX
    for c in cells:
        lat, lon = h3.cell_to_latlng(c)
        if haversine_m(lat0, lon0, lat, lon) > RADIUS_KM * 1000:
            continue
        if not (w <= lon <= e and s <= lat <= n):
            continue
        if len(tree.query(Point(lon, lat), predicate="intersects")) == 0:
            continue  # in the bay / outside Victoria's land localities
        out.append((c, lon, lat))
    print("cells", len(out), file=sys.stderr)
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

    green_pts = [(p[0], p[1]) for p in green["park"]] + [tuple(p) for p in green["river"]] + \
                [tuple(p) for p in green["trail"]] + [(p["lon"], p["lat"]) for p in pois["playground"]]
    res["walk_green_m"] = walk.nearest_cost(np.array(green_pts))[snap_i] + snap_d
    res["walk_playground_m"] = walk.nearest_cost(pts(pois["playground"]))[snap_i] + snap_d
    cc_file = INTERIM / "childcare.json"
    if cc_file.exists():  # ACECQA national register (geocoded) - preferred
        cc = json.load(open(cc_file))
        good = [c for c in cc if c["rating"] in ("Meeting", "Exceeding", "Excellent")]
        res["walk_childcare_m"] = walk.nearest_cost(pts(good))[snap_i] + snap_d        # rated Meeting NQS or better
        res["walk_childcare_any_m"] = walk.nearest_cost(pts(cc))[snap_i] + snap_d     # any approved centre
    else:  # fall back to OpenStreetMap
        res["walk_childcare_m"] = walk.nearest_cost(pts(pois["childcare"]))[snap_i] + snap_d
        res["walk_childcare_any_m"] = res["walk_childcare_m"]

    # commute: walk to any station (minutes) + that station's train time to Flinders St
    sd, si = walk.snap(st_ll)
    offs_m = np.array([s["mins"] for s in stations]) * WALK_SPEED_M_PER_MIN + sd
    commute_m = walk.cost_with_offsets(si, offs_m)
    walk_commute = (commute_m[snap_i] + snap_d) / WALK_SPEED_M_PER_MIN

    # ---------------- driving ----------------
    drive = Network("drive")
    dd, di = drive.snap(lonlat)
    access_min = dd / 250  # walk/drive from cell centre onto the road graph (~15 km/h)
    # park & ride: drive to a station + 5 min to park and reach the platform
    sdd, sdi = drive.snap(st_ll)
    drive_commute = drive.cost_with_offsets(sdi, np.array([s["mins"] for s in stations]) + 5)[di] + access_min
    res["commute_min"] = np.minimum(walk_commute, drive_commute)
    res["commute_mode"] = (drive_commute < walk_commute).astype(np.int8)  # 1 = park & ride
    res["drive_super_min"] = drive.nearest_cost(pts(pois["supermarket"]))[di] + access_min
    res["drive_gp_min"] = drive.nearest_cost(pts(pois["gp"]))[di] + access_min
    eds = list(pois["hospital_ed"]) + [p for p in pois["hospital"] if p["name"] in EXTRA_EDS]
    res["drive_hospital_min"] = drive.nearest_cost(pts(eds))[di] + access_min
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
EXTRA_EDS = {"Dandenong Hospital"}

if __name__ == "__main__":
    main()
