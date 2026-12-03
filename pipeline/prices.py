"""Median house and unit prices by suburb from the Valuer-General's Victorian Property Sales Report PDF.

The PDF's "MEDIAN HOUSE PRICES" and "MEDIAN UNIT PRICES" tables give five quarterly medians per locality
(all sizes - the report does not split by number of bedrooms).
Single quarters are noisy for suburbs with few sales (marked ^ in the report),
so we keep both the latest quarter and a smoothed 12-month figure
(median of the last four quarterly medians).
Output: data/interim/prices.json  {period, suburbs: {SUBURB: {...}}, units: {SUBURB: {...}}}
        each {latest, latest_sales, smoothed}
"""
import glob
import json
import re
import statistics
import sys

import pdfplumber

from common import RAW, INTERIM

NUM = r"(\d{5,8}|NA|-)([\^*]?)"
ROW = re.compile(rf"^([A-Z][A-Z' .()-]+?) {NUM} {NUM} {NUM} {NUM} {NUM} (\d+|-)\b")


def parse(pdf_path, table="MEDIAN HOUSE PRICES"):
    out, period = {}, None
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            if not text.startswith(table):
                continue
            if period is None:
                m = re.search(r"to (\w{3}-\w{3} \d{4})", text)
                period = m.group(1) if m else ""
            for line in text.splitlines():
                m = ROW.match(line.strip())
                if not m:
                    continue
                name = m.group(1).strip()
                vals = [m.group(i) for i in range(2, 12, 2)]
                nums = [int(v) for v in vals if v.isdigit()]
                latest = int(vals[-1]) if vals[-1].isdigit() else None
                sales = int(m.group(12)) if m.group(12).isdigit() else 0
                last4 = [int(v) for v in vals[1:] if v.isdigit()]
                out[name] = {"latest": latest, "latest_sales": sales,
                             "smoothed": int(statistics.median(last4)) if last4 else (nums[-1] if nums else None)}
    return out, period


def main():
    files = sorted(glob.glob(str(RAW / "prices/*.pdf")))
    if not files:
        print("no price PDF in data/raw/prices", file=sys.stderr)
        return
    data, period = parse(files[-1])
    units, _ = parse(files[-1], "MEDIAN UNIT PRICES")
    json.dump({"period": period, "suburbs": data, "units": units}, open(INTERIM / "prices.json", "w"))
    print(f"prices: {len(data)} localities (houses), {len(units)} (units), period ending {period}", file=sys.stderr)


if __name__ == "__main__":
    main()
