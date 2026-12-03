"""School records: ACARA profile (ICSEA) + location, matched to Victorian school zones."""
import csv
import json
import re
import sys
from functools import lru_cache

import pandas as pd

from common import RAW, ROOT, near_area

SELECTIVE = ["Melbourne High School", "MacRobertson Girls High School", "Nossal High School",
             "Suzanne Cory High School", "John Monash Science School", "Elizabeth Blackburn Sciences"]
FEES_CSV = ROOT / "data/manual/private_school_fees.csv"


def norm(name):
    s = str(name).lower().replace("&", " and ").replace("’", "'")
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(the|campus)\b", " ", s)
    s = s.replace("secondary college", "college").replace("primary school", "ps").replace("high school", "hs")
    s = s.replace("p 12", "").replace("p 9", "").replace("college", "c")
    return re.sub(r"\s+", " ", s).strip()


@lru_cache(None)
def acara():
    p = pd.read_excel(RAW / "acara/profile2025.xlsx", sheet_name=1)
    l = pd.read_excel(RAW / "acara/location2025.xlsx", sheet_name=1)
    p = p[p.State == "VIC"]
    l = l[l.State == "VIC"][["ACARA SML ID", "Latitude", "Longitude", "Special school"]]
    d = p.merge(l, on="ACARA SML ID", how="left")
    d = d[d["School Type"] != "Special"]
    d["near"] = [near_area(lo, la) for la, lo in zip(d.Latitude, d.Longitude)]
    d["key"] = d["School Name"].map(norm)
    return d


def record(r, kind):
    icsea = r["ICSEA"]
    return {"name": r["School Name"], "suburb": r["Suburb"], "sector": r["School Sector"],
            "type": r["School Type"], "years": str(r["Year Range"]), "kind": kind,
            "icsea": None if icsea != icsea else int(icsea),
            "enrol": None if r["Total Enrolments"] != r["Total Enrolments"] else int(r["Total Enrolments"]),
            "lat": round(float(r["Latitude"]), 6), "lon": round(float(r["Longitude"]), 6),
            "url": r["School URL"] if isinstance(r["School URL"], str) else ""}


def private_secondary():
    d = acara()
    d = d[d["School Sector"].isin(["Catholic", "Independent"]) & d["School Type"].isin(["Secondary", "Combined"])
          & d.near]
    # keep campuses that actually teach secondary years
    d = d[~d["Year Range"].astype(str).str.fullmatch(r"(Prep|U|K)-[1-6]")]
    fees = load_fees()
    out = []
    for _, r in d.iterrows():
        rec = record(r, "private")
        rec["fee"] = fees.get(norm(r["School Name"]))
        out.append(rec)
    return out


def load_fees():
    """Reviewed fees, one row per school, each taken from the school's own published fee schedule.
    A row with no amount means we looked and the school does not publish fees online."""
    fees = {}
    if FEES_CSV.exists():
        for row in csv.DictReader(open(FEES_CSV)):
            amt = (row.get("year12_fee") or "").strip()
            fees[norm(row["school"])] = {"amount": int(amt) if amt else None, "year": row.get("fee_year", ""),
                                         "level": row.get("level", ""),
                                         "includes": row.get("includes", ""), "url": row.get("source_url", ""),
                                         "checked": row.get("checked", ""), "note": row.get("note", "")}
    return fees


def government_lookup():
    d = acara()
    g = d[d["School Sector"] == "Government"]
    # prefer the head campus / single entity record (they carry the ICSEA)
    g = g.sort_values("ICSEA", na_position="last")
    lut = {}
    for _, r in g.iterrows():
        lut.setdefault(r.key, r)
    return lut


def match_zone_school(name, lut):
    k = norm(name)
    if k in lut:
        return lut[k]
    # loose fallback: drop trailing campus words
    for key, r in lut.items():
        if key.startswith(k) or k.startswith(key):
            return r
    return None


def selective():
    d = acara()
    keys = {norm(n) for n in SELECTIVE}
    return [record(r, "selective") for _, r in d.iterrows() if r.key in keys]


if __name__ == "__main__":
    ps = private_secondary()
    print("private secondary within area:", len(ps))
    print("selective:", [s["name"] for s in selective()])
    lut = government_lookup()
    for f in ["Primary_Integrated_2026", "Secondary_Integrated_Year7_2026"]:
        z = json.load(open(RAW / f"zones/{f}.geojson"))
        names = {ft["properties"]["School_Name"] for ft in z["features"]}
        miss = [n for n in names if match_zone_school(n, lut) is None]
        print(f, len(names), "unmatched", len(miss), miss[:25], file=sys.stderr)
