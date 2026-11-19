"""Childcare centres from the ACECQA National Register (Victoria export), geocoded
against Vicmap Address (Victorian Government open data WFS).

Keeps centre-based long day care and kindergartens (not outside-school-hours care
or family day care, whose address is just the coordinator's office), not temporarily
closed, in suburbs inside the map area.

Output: data/interim/childcare.json  [{name, lat, lon, rating, places, ldc, kinder, how}]
        how = "address" (exact house match) or "street" (house number not found; middle of that street in the suburb)
Cache:  data/interim/childcare_geocode.json (so re-runs don't re-query)
"""
import glob
import json
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from common import RAW, INTERIM

WFS = "https://opendata.maps.vic.gov.au/geoserver/wfs"
ROAD_TYPES = {"ST", "STREET", "RD", "ROAD", "AVE", "AV", "AVENUE", "CRES", "CRESCENT", "CR", "CT", "COURT",
              "DR", "DRIVE", "PDE", "PARADE", "HWY", "HIGHWAY", "BVD", "BLVD", "BOULEVARD", "BOULEVARDE", "LANE", "LN",
              "PL", "PLACE", "WAY", "TCE", "TERRACE", "CL", "CLOSE", "GR", "GROVE", "GVE", "CCT", "CIRCUIT", "ESP",
              "ESPLANADE", "RISE", "SQ", "SQUARE", "WALK", "MEWS", "PROM", "PROMENADE", "HTS", "HEIGHTS", "GDNS",
              "GARDENS", "LOOP", "CIRCLE", "VIEW", "VW", "TRACK", "TRL", "GLEN", "CRT", "PKWY", "PARKWAY", "RDGE",
              "RIDGE", "VALE", "CRST", "CREST", "CNR", "BEND", "FWY", "LINK", "PATH", "PASS", "RTT", "RETREAT"}
UNIT_RE = re.compile(r"^(unit|shop|suite|level|lot|building|bldg|factory|tenancy|kiosk|room|g)\b\.?\s*[\w-]+\s*[,/]?\s*", re.I)
NUM_RE = re.compile(r"^(?:\d+[a-z]?\s*/\s*)?(\d+)[a-z]?(?:\s*-\s*\d+[a-z]?)?\s+(.+)$", re.I)


def parse_address(addr):
    """'Spring Street Kindergarten, 16 Spring St' -> (16, 'SPRING').
    Street-only or corner addresses ('Cnr Kett St & Busana Way') -> (None, 'KETT')."""
    a = str(addr)
    a = re.sub(r"\b(\d+[A-Za-z]?),\s*", r"\1 ", a)                    # '70, Wootten Road'
    a = re.sub(r"\b(\d+)\s+([A-Za-z])\s+(?=[A-Za-z]{3})", r"\1\2 ", a)  # '14 A Southwold St'
    parts = [p.strip() for p in a.split(",") if p.strip()]
    for part in reversed(parts):
        p = UNIT_RE.sub("", part)
        m = NUM_RE.match(p)
        if m and _road(m.group(2)):
            return int(m.group(1)), _road(m.group(2))
    for part in reversed(parts):  # no house number: a street name or a corner
        p = re.sub(r"^(cnr\.?|corner(\s+of)?)\s+", "", part, flags=re.I)
        first = re.split(r"\s+(?:&|and)\s+", p, flags=re.I)[0]
        if _road(first) and any(w.rstrip(".") in ROAD_TYPES for w in first.upper().split()):
            return None, _road(first)
    return None, None


def _road(text):
    words = re.sub(r"[^A-Za-z' -]", " ", text).upper().split()
    if len(words) > 2 and words[-1] in {"N", "S", "E", "W", "NORTH", "SOUTH", "EAST", "WEST"}:
        words = words[:-1]  # 'Main Rd E' -> road suffix, not part of the name
    if words and words[0] == "THE" and len(words) == 2:
        return " ".join(words)  # 'The Avenue' is the whole name
    if len(words) > 1 and words[-1].rstrip(".") in ROAD_TYPES | {"STR", "VSTA", "VISTA"}:
        words = words[:-1]
    return " ".join(words).replace("'", "''") if words else None


def wfs(cql, n=60):
    q = urllib.parse.urlencode({"service": "WFS", "version": "1.1.0", "request": "GetFeature",
                                "typeName": "open-data-platform:address", "outputFormat": "application/json",
                                "srsName": "EPSG:4326", "propertyName": "house_number_1,geom",
                                "maxFeatures": n, "CQL_FILTER": cql})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(WFS + "?" + q, timeout=30) as r:
                return json.load(r)["features"]
        except Exception:
            time.sleep(1 + attempt * 2)
    return []


def _pick(features, num):
    """Closest house number on the street, or the middle of the street if no number."""
    if num is None:
        ft = sorted(features, key=lambda f: f["properties"].get("house_number_1") or 0)[len(features) // 2]
    else:
        ft = min(features, key=lambda f: abs((f["properties"].get("house_number_1") or 0) - num))
    x, y = ft["geometry"]["coordinates"]
    return {"lon": x, "lat": y, "how": "street"}


def geocode(key):
    num, road, loc, pc = key
    if road is None:
        return None
    # try the listed suburb first, then the postcode (suburb names sometimes differ from Vicmap)
    for area in (f"locality_name='{loc}'", f"postcode='{pc}'"):
        base = f"{area} AND road_name='{road}'"
        if num is not None:
            f = wfs(f"{base} AND house_number_1={num}", 5)
            if f:
                x, y = f[0]["geometry"]["coordinates"]
                return {"lon": x, "lat": y, "how": "address"}
        f = wfs(base, 300)
        if f:
            return _pick(f, num)
    return None


def main():
    csv = sorted(glob.glob(str(RAW / "childcare/*.csv")))[-1]
    d = pd.read_csv(csv, encoding="latin-1", low_memory=False)
    loc = json.load(open(RAW / "vic/localities.json"))
    area = {f["properties"]["locality_name"].upper() for f in loc["features"]}
    d = d[(d["Temporarily Closed"] != "Yes") & (d.ServiceType == "Centre-Based Care")]
    d["ldc"] = d["Long Day Care"] == "Yes"
    d["kinder"] = (d["Preschool/Kindergarten - Stand alone"] == "Yes") | (d["Preschool/Kindergarten - Part of a School"] == "Yes")
    d = d[(d.ldc | d.kinder) & d.Suburb.str.upper().isin(area)]
    print("centres in area:", len(d), file=sys.stderr)

    cache_f = INTERIM / "childcare_geocode.json"
    cache = json.load(open(cache_f)) if cache_f.exists() else {}
    cache = {k: v for k, v in cache.items() if v and k.count("|") == 3}  # retry earlier misses
    keys = {}
    for _, r in d.iterrows():
        num, road = parse_address(r.ServiceAddress)
        keys[r.ServiceApprovalNumber] = (num, road, str(r.Suburb).upper().replace("'", "''"), str(r.Postcode))
    todo = sorted({k for k in keys.values() if "|".join(map(str, k)) not in cache}, key=str)
    print("addresses to geocode:", len(todo), file=sys.stderr)
    with ThreadPoolExecutor(max_workers=2) as ex:
        for k, res in zip(todo, ex.map(geocode, todo)):
            cache["|".join(map(str, k))] = res
    json.dump(cache, open(cache_f, "w"))

    out, miss = [], []
    for _, r in d.iterrows():
        g = cache.get("|".join(map(str, keys[r.ServiceApprovalNumber])))
        if not g:
            miss.append(f"{r.ServiceName} | {r.ServiceAddress}, {r.Suburb}")
            continue
        rating = r.OverallRating if isinstance(r.OverallRating, str) else "Not yet rated"
        out.append({"name": r.ServiceName, "lat": round(g["lat"], 6), "lon": round(g["lon"], 6),
                    "rating": rating.replace(" NQS", ""), "places": None if r.NumberOfApprovedPlaces != r.NumberOfApprovedPlaces else int(r.NumberOfApprovedPlaces),
                    "ldc": bool(r.ldc), "kinder": bool(r.kinder), "how": g["how"]})
    json.dump(out, open(INTERIM / "childcare.json", "w"))
    how = pd.Series([o["how"] for o in out]).value_counts().to_dict()
    print(f"geocoded {len(out)} ({how}); unmatched {len(miss)}", file=sys.stderr)
    for m in miss[:25]:
        print("  unmatched:", m, file=sys.stderr)


if __name__ == "__main__":
    main()
