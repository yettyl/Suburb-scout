"""Weekday-morning train time from every Metro and V/Line station to Flinders Street.

Method: reverse connection scan over the PTV timetable for a normal Tuesday.
For several "must arrive by" times (8:30, 8:45, 9:00, 9:15) we find the latest
departure from each station that still arrives in time, and average
(arrive-by - latest departure). That bakes in transfers and service frequency
(an infrequent line forces you onto an earlier train).
Destination = Flinders Street, or Town Hall (Metro Tunnel, joined underground
to Flinders St) + 3 minutes.
Both timetables are combined (they share station ids, e.g. vic:rail:SSS), so a V/Line trip from
Melton changes to a Metro train at Southern Cross or Sunshine just as a passenger would.
"""
import csv
import datetime as dt
import io
import json
import sys
import zipfile
from collections import defaultdict

from common import RAW, INTERIM

FEEDS = {"metro": RAW / "gtfs/train",                    # Metro Trains (unzipped)
         "vline": RAW / "gtfs/1/google_transit.zip"}       # V/Line regional trains
SERVICE_DATE = dt.date(2026, 12, 1)  # a normal Tuesday in the timetable window
DEADLINES = [8 * 60 + 30, 8 * 60 + 45, 9 * 60, 9 * 60 + 15]
TARGETS = {"vic:rail:FSS": 0, "vic:rail:THL": 3}
TRANSFER_MIN = 3


def _rows(feed, name):
    src = FEEDS[feed]
    if src.is_dir():
        with open(src / name, encoding="utf-8-sig") as f:
            yield from csv.DictReader(f)
    else:
        with zipfile.ZipFile(src) as z, z.open(name) as raw:
            yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig"))


def _mins(t):
    h, m, s = t.split(":")
    return int(h) * 60 + int(m) + int(s) / 60


def active_services(feed):
    d = SERVICE_DATE.strftime("%Y%m%d")
    wd = SERVICE_DATE.strftime("%A").lower()
    act = {r["service_id"] for r in _rows(feed, "calendar.txt")
           if r[wd] == "1" and r["start_date"] <= d <= r["end_date"]}
    for r in _rows(feed, "calendar_dates.txt"):
        if r["date"] == d:
            (act.add if r["exception_type"] == "1" else act.discard)(r["service_id"])
    return act


def station_times():
    cache = INTERIM / "station_times.json"
    if cache.exists():
        return json.load(open(cache))
    stops, by_trip = {}, defaultdict(list)
    for feed in FEEDS:
        fstops = {r["stop_id"]: r for r in _rows(feed, "stops.txt")}
        parent = {sid: (r["parent_station"] or sid) for sid, r in fstops.items()}
        for sid, r in fstops.items():
            stops.setdefault(sid, r)
        services = active_services(feed)
        trips = {r["trip_id"] for r in _rows(feed, "trips.txt")
                 if r["service_id"] in services and not r["route_id"].endswith("-R:")}   # skip replacement buses
        for r in _rows(feed, "stop_times.txt"):
            if r["trip_id"] in trips:
                by_trip[feed + ":" + r["trip_id"]].append((int(r["stop_sequence"]), _mins(r["departure_time"]),
                                                           _mins(r["arrival_time"]), parent[r["stop_id"]]))
    conns = []  # (dep_time, arr_time, from, to, trip)
    for tid, st in by_trip.items():
        st.sort()
        for a, b in zip(st, st[1:]):
            conns.append((a[1], b[2], a[3], b[3], tid))
    conns.sort(key=lambda c: -c[0])
    print("train connections", len(conns), file=sys.stderr)

    results = defaultdict(list)
    for deadline in DEADLINES:
        S = defaultdict(lambda: -1e9)  # latest time you can be at stop & still make it
        for t, pen in TARGETS.items():
            S[t] = deadline - pen
        on_trip = set()
        for dep, arr, a, b, trip in conns:
            if dep > deadline:
                continue
            ok = trip in on_trip or arr <= S[b] - (0 if b in TARGETS else TRANSFER_MIN)
            if ok:
                on_trip.add(trip)
                if dep > S[a]:
                    S[a] = dep
        for st, latest in S.items():
            if latest > deadline - 180:
                results[st].append(deadline - latest)
    out = []
    for sid, vals in results.items():
        r = stops.get(sid)
        if not r or len(vals) < len(DEADLINES):
            continue
        out.append({"id": sid, "name": r["stop_name"].strip().replace(" Railway Station", "").replace(" Station", ""),
                    "lat": float(r["stop_lat"]), "lon": float(r["stop_lon"]),
                    "mins": round(sum(vals) / len(vals), 1)})
    json.dump(out, open(cache, "w"))
    print("stations with times", len(out), file=sys.stderr)
    return out


if __name__ == "__main__":
    st = sorted(station_times(), key=lambda s: s["mins"])
    for s in st[:5] + st[100:105] + st[-5:]:
        print(s["name"], s["mins"])
