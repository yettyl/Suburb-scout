"""Write data/manual/private_school_fees.csv from fee figures reviewed by hand against each school's
own fee schedule (found by fees_crawl.py).

Each figure is checked automatically against the saved copy of the school's document: the amount must
appear in a document from the school, and that document's link becomes the source shown on the map.
Rerun fees_crawl.py each year (schools publish next year's fees around Oct-Dec), review, update REVIEWED.
"""
import csv
import json
import re
import sys

from common import INTERIM, ROOT
import schools as S

CHECKED = "2026-12-03"
# school: (annual tuition, fee year, level shown if not Year 12, note)
REVIEWED = {
    "Academy of Mary Immaculate": (13310, "2027", "", ""),
    "Aitken College": (11076, "2027", "", ""),
    "Al Siraat College": (4152, "2027", "Secondary", "plus a Year 12 levy of $2,332"),
    "Antonine College": (4800, "2027", "Years 7-12", ""),
    "Aquinas College": (10620, "2027", "", ""),
    "Avila College": (11183, "2027", "", ""),
    "Bialik College": (41980, "2026", "", ""),
    "Billanook College": (22305, "2027", "Years 10-12", ""),
    "Camberwell Girls Grammar School": (42666, "2027", "", "net tuition after government funding"),
    "Carey Baptist Grammar School": (45200, "2027", "", ""),
    "Catholic Ladies' College Ltd": (14733, "2027", "", ""),
    "Catholic Regional College Caroline Springs": (5715, "2027", "Year 7", "school teaches Years 7-10"),
    "Catholic Regional College St Albans": (2470, "2027", "Years 7-10", "school teaches Years 7-10"),
    "Catholic Regional College Sydenham": (5950, "2027", "", ""),
    "Caulfield Grammar School": (42789, "2027", "", ""),
    "Christway College": (10050, "2027", "", "Kingston campus"),
    "Cornish College": (28331, "2027", "", ""),
    "Darul Ulum College of Victoria": (3740, "2027", "Years 7-10", ""),
    "De La Salle College": (17593, "2027", "", ""),
    "Donvale Christian College": (15945, "2027", "VCE", ""),
    "Edinburgh College": (11705, "2027", "", ""),
    "Fintona Girls' School": (44916, "2027", "", ""),
    "Genazzano FCJ College": (43600, "2027", "Years 7-12", ""),
    "Glenroy Private": (2350, "2026", "", ""),
    "Haileybury College": (43980, "2027", "Years 9-12", ""),
    "Heathdale Christian College": (13373, "2027", "", "Werribee campus"),
    "Heritage College Knox": (9974, "2027", "", ""),
    "Hume Anglican Grammar": (10750, "2027", "", ""),
    "Islamic College of Melbourne": (5471, "2027", "Years 11-12", ""),
    "Ivanhoe Girls' Grammar School": (38900, "2027", "Years 11-12", ""),
    "Ivanhoe Grammar School": (37400, "2027", "", "Ivanhoe campus"),
    "Kilbreda College": (9800, "2027", "", ""),
    "Kilvington Grammar School": (40588, "2027", "", ""),
    "Kolbe Catholic College": (5765, "2026", "", ""),
    "Korowa Anglican Girls' School": (43740, "2027", "", ""),
    "Lauriston Girls' School": (49100, "2027", "", ""),
    "Loyola College": (10030, "2026", "", ""),
    "Luther College": (24462, "2027", "", ""),
    "Lysterfield Lake College": (12474, "2027", "Years 7-9", ""),
    "Marcellin College": (17970, "2027", "", ""),
    "Marymede Catholic College": (8763, "2026", "", ""),
    "Mater Christi College": (9195, "2026", "", ""),
    "Mazenod College": (11330, "2027", "", ""),
    "Melbourne Girls Grammar": (49900, "2027", "Years 11-12", ""),
    "Melbourne Rudolf Steiner School": (14520, "2025", "", "latest schedule on the school's website"),
    "Mentone Girls' Grammar School": (35500, "2027", "Years 11-12", ""),
    "Mentone Grammar School": (34195, "2027", "", ""),
    "Mercy College": (7160, "2027", "Years 7-12", ""),
    "Mernda Hills Christian College": (10512, "2027", "Years 11-12", ""),
    "Methodist Ladies' College": (46410, "2027", "", ""),
    "Mount Evelyn Christian School": (11995, "2026", "Years 10-12", "first child"),
    "Nazareth College": (6677, "2026", "", ""),
    "Nunawading Christian College - Secondary": (16130, "2027", "Years 11-12", ""),
    "Oakleigh Grammar": (15100, "2027", "", ""),
    "Our Lady of the Sacred Heart College": (12490, "2027", "", ""),
    "Overnewton Anglican Community College": (24600, "2027", "", ""),
    "Oxley Christian College": (17810, "2026", "", ""),
    "Parade College": (10769, "2027", "", ""),
    "Penleigh & Essendon Grammar School": (30141, "2027", "", ""),
    "Penola Catholic College": (5570, "2027", "Years 11-12", ""),
    "Plenty Valley Christian College": (13760, "2027", "Years 11-12", ""),
    "Presbyterian Ladies' College": (59592, "2027", "", ""),
    "Preshil, The Margaret Lyttle Memorial School": (38200, "2027", "", ""),
    "Ruyton Girls' School": (46791, "2027", "Years 11-12", ""),
    "Sacre Coeur": (38210, "2027", "", ""),
    "Sacred Heart Girls' College": (12624, "2027", "", ""),
    "Salesian College Chadstone": (12877, "2027", "", ""),
    "Santa Maria College": (11400, "2027", "Years 7-12", ""),
    "Simonds Catholic College": (7930, "2027", "", ""),
    "Sophia Mundi Steiner School": (22850, "2027", "", ""),
    "Southern Cross Grammar": (16100, "2027", "", ""),
    "St Aloysius College": (10050, "2027", "", ""),
    "St Andrews Christian College": (11400, "2026", "", ""),
    "St Bede's College": (12050, "2027", "", ""),
    "St Bernard's College": (12870, "2026", "", ""),
    "St Catherine's School": (39860, "2027", "Years 7-12", ""),
    "St Columba's College": (14920, "2027", "", ""),
    "St John's College Preston": (9725, "2026", "Years 11-12", ""),
    "St John's Regional College": (5480, "2027", "", ""),
    "St Joseph's College": (8894, "2027", "", ""),
    "St Mary's College Melbourne": (13389, "2027", "", ""),
    "St Michael's Grammar School": (37536, "2027", "", ""),
    "Star of the Sea College": (17850, "2027", "", ""),
    "Strathcona Baptist Girls' Grammar": (42940, "2027", "", ""),
    "The King David School": (40688, "2026", "", ""),
    "The Knox School": (29982, "2027", "", ""),
    "Thomas Carr College": (6600, "2026", "", ""),
    "Tintern Grammar": (38364, "2027", "", ""),
    "Trinity Grammar School Kew": (47460, "2027", "Years 11-12", ""),
    "Waverley Christian College": (14285, "2027", "Years 11-12", ""),
    "Westbourne Grammar School": (45152, "2027", "Years 10-12", ""),
    "Whitefriars College": (20540, "2027", "", ""),
    "Xavier College": (43330, "2027", "Years 11-12", ""),
    "Yarra Valley Grammar": (35577, "2027", "", ""),
    # added 2026-12-03 with the 31-council area
    "Bacchus Marsh Grammar": (16824, "2027", "", ""),
    "Balcombe Grammar School": (14260, "2027", "Years 11-12", ""),
    "Bayside Christian College": (10994, "2027", "VCE", "first child"),
    "Beaconhills College": (13526, "2027", "Years 10-12", "plus a capital levy of $1,150"),
    "Casey Grammar School": (10116, "2027", "Years 11-12", ""),
    "Flinders Christian Community College": (11960, "2027", "VCE", "first child; Tyabb campus"),
    "Heritage College": (9078, "2027", "Years 11-12", "plus a levy of $1,805"),
    "Hillcrest Christian College": (11160, "2027", "VCE/DP", ""),
    "John Paul College": (8200, "2027", "Years 10-12", ""),
    "Lakeside College": (8890, "2027", "Years 11-12", "first child"),
    "Little Yarra Steiner School": (11360, "2026", "Class 11-12", "includes a $1,000 capital levy"),
    "Melton Christian College": (7700, "2027", "", ""),
    "Newhaven College": (10820, "2027", "Years 9-12", ""),
    "Padua College": (9895, "2027", "Years 11-12", ""),
    "Peninsula Grammar": (37218, "2027", "", ""),
    "Red Rock Christian College": (5306, "2027", "Years 11-12", "first child"),
    "St Francis Xavier College": (8250, "2027", "All years", ""),
    "St Margaret's Berwick Grammar": (29505, "2027", "Years 11-12", ""),
    "St Paul's Anglican Grammar School": (16262, "2027", "", ""),
    "St Peter's College": (7680, "2027", "All years", "includes books, camps and technology levies"),
    "St Thomas Aquinas College": (4109, "2026", "Secondary", "first child; plus a Year 12 charge of $880"),
    "Toorak College": (39525, "2027", "", ""),
    "Woodleigh School": (35412, "2027", "", ""),
}
# looked at, but no single tuition figure to show
NO_FIGURE = {
    "Beth Rivkah Ladies College": "fees are assessed per family",
    "Yeshivah College": "fees are assessed per family",
    "SEDA College (Victoria)": "fees vary by program",
}
NOT_FOUND = "not found on the school's website"
BLOCKED = "the school's website couldn't be checked automatically"


def money_variants(a):
    return [f"{a:,}", str(a), f"{a:,}.00", f"{a / 4:,.2f}" if a % 4 else f"{a // 4:,}"]


def main():
    recs = {r["school"]: r for r in json.load(open(INTERIM / "fees_candidates.json"))}
    names = {s["name"] for s in S.private_secondary()}
    rows, problems = [], []
    for name in sorted(names):
        rec = recs.get(name, {"pages": [], "status": "", "home": ""})
        if name in REVIEWED:
            amt, year, level, note = REVIEWED[name]
            # find the school's document that contains this figure; that is the source we link to
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            f = INTERIM / "fees" / f"{slug}.txt"
            src = ""
            if f.exists():
                blocks = f.read_text().split("\n\n===== ")[1:]
                blocks.sort(key=lambda b: (year not in b.split("\n", 1)[0], "international" in b[:200].lower()))
                for block in blocks:
                    head, _, body = block.partition("\n")
                    if any(v in body for v in money_variants(amt)):
                        src = head.split(" (")[0]
                        break
            if not src:
                problems.append(f"{name}: ${amt:,} not found in any saved document")
            rows.append([name, amt, year, level, "tuition", src, CHECKED, note])
        else:
            if name in NO_FIGURE:
                note = NO_FIGURE[name]
            elif rec["status"].startswith("home") or not rec["status"]:
                note = BLOCKED
            else:
                note = NOT_FOUND
            fee_page = next((p["url"] for p in rec["pages"] if not p.get("overseas")), "")
            rows.append([name, "", "", "", "", fee_page, CHECKED, note])
    with open(ROOT / "data/manual/private_school_fees.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["school", "year12_fee", "fee_year", "level", "includes", "source_url", "checked", "note"])
        w.writerows(rows)
    have = sum(1 for r in rows if r[1])
    print(f"{len(rows)} schools: {have} with a fee, {len(rows) - have} without", file=sys.stderr)
    for p in problems:
        print("CHECK:", p, file=sys.stderr)
    unknown = set(REVIEWED) - names
    if unknown:
        print("names not in school list:", sorted(unknown), file=sys.stderr)


if __name__ == "__main__":
    main()
