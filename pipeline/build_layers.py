"""Step 3: join everything onto the hexagon grid and write the website's data files.

docs/data/cells.json     per-hexagon raw values (the browser turns them into scores)
docs/data/schools.json   schools shown on the map (zoned public, private secondary, selective)
docs/data/suburbs.json   suburb crime index, population, median house price
docs/data/zones_*.json   simplified school-zone outlines (shown when you click a hexagon)
docs/data/stations.json  train stations with minutes to Flinders Street
"""
import glob
import json
import re
import sys

import numpy as np
import pandas as pd
from shapely.geometry import shape, Point, mapping
from shapely.strtree import STRtree

from common import RAW, INTERIM, SITE_DATA, CENTRE, RADIUS_KM, haversine_m
import schools as S

# ---- crime index definition -------------------------------------------------
PERSON_DIVS = ("A20", "A50", "A70", "Other")              # assault, robbery, stalking/threats, sexual & other
PROPERTY_SUBGROUPS = ("B11", "B21", "B22", "B29", "B311", "B319", "B321", "B329",
                      "B41", "B42", "B44", "B49")           # damage, arson, home burglary, car & other theft
PERSON_WEIGHT = 2


def load_suburbs():
    loc = json.load(open(RAW / "vic/localities.json"))
    feats = [(f["properties"]["locality_name"].upper(), shape(f["geometry"])) for f in loc["features"]]
    return feats


def crime_table():
    c = pd.read_excel(RAW / "crime/incidents_lga.xlsx", sheet_name="Table 03")
    year = int(c.Year.max())
    c = c[c.Year == year].copy()
    c["name"] = c["Suburb/Town Name"].str.upper().str.strip()
    sub = c["Offence Subdivision"].astype(str)
    grp = c["Offence Subgroup"].astype(str)
    is_person = c["Offence Division"].str.startswith("A") & sub.str.startswith(PERSON_DIVS)
    is_prop = grp.str.split(" ").str[0].isin(PROPERTY_SUBGROUPS)
    c["person"] = np.where(is_person, c["Incidents Recorded"], 0)
    c["property"] = np.where(is_prop, c["Incidents Recorded"], 0)
    agg = c.groupby("name")[["person", "property"]].sum()
    pc = c.groupby("name")["Postcode"].agg(lambda s: sorted({int(x) for x in s}))
    agg["postcodes"] = pc
    return agg, year


def population():
    names = {}
    for f in glob.glob(str(RAW / "abs/sal_names_*.json")):
        for ft in json.load(open(f))["features"]:
            a = ft["attributes"]
            names["SAL" + a["sal_code_2021"]] = re.sub(r" \(Vic\.\)$", "", a["sal_name_2021"]).upper()
    g = pd.read_csv(glob.glob(str(RAW / "abs/*/2021Census_G01_VIC_SAL.csv"))[0], usecols=["SAL_CODE_2021", "Tot_P_P"])
    g["name"] = g.SAL_CODE_2021.map(names)
    return g.groupby("name").Tot_P_P.sum().to_dict()


def median_prices():
    """Suburb median house prices parsed from the Valuer-General PDF by prices.py."""
    f = INTERIM / "prices.json"
    if not f.exists():
        return {}, ""
    d = json.load(open(f))
    return d["suburbs"], d["period"]


def point_lookup(geoms, lon, lat):
    tree = STRtree(geoms)
    pts = [Point(x, y) for x, y in zip(lon, lat)]
    res = np.full(len(pts), -1)
    pi, gi = tree.query(pts, predicate="intersects")
    # if a point falls in several polygons keep the first
    for p, g in zip(pi[::-1], gi[::-1]):
        res[p] = g
    return res


def main():
    g = np.load(INTERIM / "grid.npz")
    lon, lat = g["lon"], g["lat"]
    n = len(lon)

    # ---------- schools & zones ----------
    lut = S.government_lookup()
    school_list, school_idx = [], {}

    def add_school(rec):
        key = (rec["name"], rec["kind"])
        if key not in school_idx:
            school_idx[key] = len(school_list)
            school_list.append(rec)
        return school_idx[key]

    zone_cols = {}
    for label, fname, kind in [("prim", "Primary_Integrated_2026", "primary"),
                               ("sec", "Secondary_Integrated_Year7_2026", "secondary")]:
        z = json.load(open(RAW / f"zones/{fname}.geojson"))
        geoms, zone_school, outlines = [], [], []
        for f in z["features"]:
            geom = shape(f["geometry"])
            c = geom.centroid
            if haversine_m(CENTRE[0], CENTRE[1], c.y, c.x) > (RADIUS_KM + 15) * 1000:
                continue
            r = S.match_zone_school(f["properties"]["School_Name"], lut)
            if r is None or r["Latitude"] != r["Latitude"]:
                rec = {"name": f["properties"]["School_Name"], "kind": kind, "sector": "Government",
                       "icsea": None, "lat": round(c.y, 6), "lon": round(c.x, 6), "type": "", "years": "",
                       "suburb": "", "enrol": None, "url": "", "note": "New school - no ICSEA published yet"}
            else:
                rec = S.record(r, kind)
            si = add_school(rec)
            geoms.append(geom)
            zone_school.append(si)
            outlines.append({"type": "Feature", "properties": {"s": si},
                             "geometry": mapping(geom.simplify(0.00015, preserve_topology=True))})
        hit = point_lookup(geoms, lon, lat)
        zone_cols[label] = np.where(hit >= 0, np.array(zone_school)[np.maximum(hit, 0)], -1)
        # coordinates to 5 dp (~1 m) keeps the outline file small
        txt = json.dumps({"type": "FeatureCollection", "features": outlines}, separators=(",", ":"))
        txt = re.sub(r"(\d+\.\d{5})\d+", r"\1", txt)
        open(SITE_DATA / f"zones_{label}.json", "w").write(txt)
        print(f"{label}: {len(geoms)} zones, {np.mean(hit >= 0):.1%} of cells zoned", file=sys.stderr)

    for rec in S.private_secondary():
        add_school(rec)
    for rec in S.selective():
        add_school(rec)
    json.dump(school_list, open(SITE_DATA / "schools.json", "w"), separators=(",", ":"))
    priced = sum(1 for s in school_list if s.get("fee"))
    print("schools", len(school_list), "with fees", priced, file=sys.stderr)

    # ---------- suburbs, crime, prices ----------
    subs = load_suburbs()
    sub_hit = point_lookup([s[1] for s in subs], lon, lat)
    crime, crime_year = crime_table()
    pop = population()
    prices, price_period = median_prices()
    used = sorted(set(sub_hit[sub_hit >= 0]))
    remap = {old: i for i, old in enumerate(used)}
    suburbs = []
    for old in used:
        name, geom = subs[old]
        p = pop.get(name)
        rec = {"name": name.title(), "lat": round(geom.representative_point().y, 5),
               "lon": round(geom.representative_point().x, 5), "pop": p}
        if name in crime.index and p and p >= 500:
            r = crime.loc[name]
            rec["person"] = round(r.person / p * 1000, 1)
            rec["property"] = round(r.property / p * 1000, 1)
            rec["crime"] = round((PERSON_WEIGHT * r.person + r.property) / p * 1000, 1)
            rec["postcodes"] = r.postcodes
        elif name in crime.index:
            rec["postcodes"] = crime.loc[name].postcodes
        pr = prices.get(name)
        if pr and pr.get("smoothed"):
            rec["median"] = pr["smoothed"]            # 12-month (median of last 4 quarters)
            rec["median_q"] = pr["latest"]            # latest quarter
            rec["median_n"] = pr["latest_sales"]      # sales in latest quarter
        suburbs.append(rec)
    json.dump({"crime_year": crime_year, "price_period": price_period, "suburbs": suburbs}, open(SITE_DATA / "suburbs.json", "w"),
              separators=(",", ":"))
    with_crime = [s["crime"] for s in suburbs if "crime" in s]
    print("suburbs", len(suburbs), "with crime index", len(with_crime),
          "pctiles", np.percentile(with_crime, [10, 25, 50, 75, 90]).round(1), file=sys.stderr)
    missing = [s["name"] for s in suburbs if "median" not in s and (s.get("pop") or 0) > 1000]
    print("suburbs with median price", sum("median" in s for s in suburbs), "| missing (pop>1000):", missing, file=sys.stderr)

    # ---------- hazards & flight paths ----------
    hz = np.zeros(n, dtype=np.int8)  # bitmask: 1 bushfire-prone area, 2 bushfire overlay, 4 flood overlay, 8 airport noise
    bpa = [shape(f["geometry"]) for f in json.load(open(RAW / "vic/bpa.json"))["features"]]
    hz[point_lookup(bpa, lon, lat) >= 0] |= 1
    ov = json.load(open(RAW / "vic/overlays.json"))["features"]
    for bit, prefixes in [(2, ("BMO",)), (4, ("LSIO", "FO", "SBO")), (8, ("MAEO",))]:
        geoms = [shape(f["geometry"]) for f in ov if f["properties"]["zone_code"].startswith(prefixes)]
        if geoms:
            hz[point_lookup(geoms, lon, lat) >= 0] |= bit
        print(f"hazard bit {bit}: {(hz & bit > 0).mean():.1%} of cells", file=sys.stderr)

    # ---------- childcare centres (ACECQA) ----------
    cc_file = INTERIM / "childcare.json"
    if cc_file.exists():
        cc = [{k: c[k] for k in ("name", "lat", "lon", "rating", "places", "ldc", "kinder")}
              for c in json.load(open(cc_file))
              if haversine_m(CENTRE[0], CENTRE[1], c["lat"], c["lon"]) < (RADIUS_KM + 3) * 1000]
        json.dump(cc, open(SITE_DATA / "childcare.json", "w"), separators=(",", ":"))
        print("childcare centres on map:", len(cc), file=sys.stderr)

    # ---------- stations ----------
    import gtfs_commute
    st = [s for s in gtfs_commute.station_times()
          if haversine_m(CENTRE[0], CENTRE[1], s["lat"], s["lon"]) < (RADIUS_KM + 5) * 1000]
    json.dump(st, open(SITE_DATA / "stations.json", "w"), separators=(",", ":"))

    # ---------- cells ----------
    def r(a, k=0):
        return [None if not np.isfinite(x) else (round(float(x), k) if k else int(round(float(x)))) for x in a]

    cells = {
        "h3": [str(x) for x in g["h3"]],
        "prim": zone_cols["prim"].tolist(),
        "sec": zone_cols["sec"].tolist(),
        "sub": [remap.get(int(x), -1) for x in sub_hit],
        "station_m": r(g["walk_station_m"]),
        "green_m": r(g["walk_green_m"]),
        "play_m": r(g["walk_playground_m"]),
        "childcare_m": r(g["walk_childcare_m"]),
        "childcare_any_m": r(g["walk_childcare_any_m"]),
        "commute_min": r(g["commute_min"]),
        "commute_pr": g["commute_mode"].tolist(),
        "super_min": r(g["drive_super_min"], 1),
        "gp_min": r(g["drive_gp_min"], 1),
        "hosp_min": r(g["drive_hospital_min"], 1),
        "private_km": r(g["private_km"], 1),
        "hz": hz.tolist(),
    }
    json.dump(cells, open(SITE_DATA / "cells.json", "w"), separators=(",", ":"))
    meta = {"built": pd.Timestamp.now().strftime("%Y-%m-%d"), "cells": n, "crime_year": crime_year}
    json.dump(meta, open(SITE_DATA / "meta.json", "w"))
    for f in sorted(SITE_DATA.glob("*.json")):
        print(f"  {f.name:22s} {f.stat().st_size/1e6:6.2f} MB", file=sys.stderr)


if __name__ == "__main__":
    main()
