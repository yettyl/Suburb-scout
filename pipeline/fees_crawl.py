"""Find each private secondary school's own published fee schedule and pull out Year 12 tuition.

Starts from the school website listed in ACARA's School Profile, looks for pages or PDFs about
fees, and saves what it finds to data/interim/fees/ plus a summary in data/interim/fees_candidates.json.
Figures are only guesses until reviewed; reviewed figures go in data/manual/private_school_fees.csv.

Polite by design: identifies itself as a script, obeys robots.txt, one request per site at a time
with a pause, and never tries to get around a site that blocks it.

Usage:  .venv/bin/python pipeline/fees_crawl.py            (all schools, skips ones already done)
        .venv/bin/python pipeline/fees_crawl.py --redo     (fetch everything again)
"""
import io
import json
import re
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

warnings.filterwarnings("ignore")
import requests
import pdfplumber
from bs4 import BeautifulSoup

from common import INTERIM
import schools as S

UA = "Mozilla/5.0 (compatible; school-fee-checker/1.0; reads public fee schedules)"
OUT = INTERIM / "fees"
SUMMARY = INTERIM / "fees_candidates.json"
PAUSE = 1.5            # seconds between requests to the same site
MAX_PAGES = 14         # pages/PDFs fetched per school
FEE_WORDS = re.compile(r"fee|tuition|charges|cost", re.I)
NAV_WORDS = re.compile(r"enrol|admission|apply|join|prospective|future famil", re.I)
GUESS_PATHS = ["/fees", "/school-fees", "/fees-and-charges", "/enrolments/fees", "/enrolment/fees",
               "/admissions/fees", "/enrol/fees", "/tuition-fees"]
YEARS = ("2027", "2026", "2025")


class Site:
    def __init__(self, url):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.last = 0.0
        self.robots = RobotFileParser()
        p = urlparse(url)
        try:
            r = self.s.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=15)
            self.robots.parse(r.text.splitlines() if r.ok else [])
        except requests.RequestException:
            self.robots.parse([])

    def get(self, url):
        if not self.robots.can_fetch(UA, url):
            return None, "robots.txt disallows"
        wait = PAUSE - (time.time() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.time()
        try:
            r = self.s.get(url, timeout=25, allow_redirects=True)
        except requests.RequestException as e:
            return None, type(e).__name__
        if r.status_code != 200:
            return None, f"HTTP {r.status_code}"
        return r, "ok"


def page_text(r):
    ctype = r.headers.get("content-type", "")
    if "pdf" in ctype or r.url.lower().split("?")[0].endswith(".pdf"):
        try:
            with pdfplumber.open(io.BytesIO(r.content)) as pdf:
                return "\n".join((pg.extract_text() or "") for pg in pdf.pages[:12]), [], "pdf"
        except Exception:
            return "", [], "pdf-unreadable"
    soup = BeautifulSoup(r.text, "html.parser")
    links = []
    for a in soup.find_all("a", href=True):
        label = " ".join(a.get_text(" ").split())[:80]
        links.append((urljoin(r.url, a["href"]).split("#")[0], label))
    for t in soup(["script", "style", "noscript", "svg"]):
        t.decompose()
    return "\n".join(l.strip() for l in soup.get_text("\n").splitlines() if l.strip()), links, "html"


def same_site(a, b):
    ha, hb = (urlparse(a).hostname or "").lower(), (urlparse(b).hostname or "").lower()
    strip = lambda h: h[4:] if h.startswith("www.") else h
    return strip(ha) == strip(hb) or ha.endswith("." + strip(hb)) or hb.endswith("." + strip(ha))


def score_link(url, label):
    s = (url + " " + label).lower()
    sc = 0
    if re.search(r"fee", s):
        sc += 5
    if "tuition" in s:
        sc += 4
    if url.lower().endswith(".pdf"):
        sc += 2
    if "2027" in s:
        sc += 8
    elif "2026" in s:
        sc += 2
    elif re.search(r"20(1\d|2[0-5])", s):
        sc -= 3
    if re.search(r"concession|refund|policy|uniform|bus|camp|music|term-dates|scholarship|international|overseas|ffpos|cricos|direct.?debit|csef|application", s):
        sc -= 4
    return sc


AMOUNT = re.compile(r"\$\s?(\d{1,2},\d{3}(?:\.\d{2})?|\d{4,5}(?:\.\d{2})?)")
Y12 = re.compile(r"\b(year|yr)s?\.?\s*(1[0-2]\s*(?:[-–&/]|and|to)\s*)?12\b|\bvce\b|\byear 11 ?(?:&|and|-|–) ?12\b", re.I)


OVERSEAS = re.compile(r"international|overseas|ffpos|full.fee.paying.overseas|cricos", re.I)
NOT_TUITION = re.compile(r"enrol(l)?ment fee|application fee|confirmation|deposit|scholarship|raffle|registration|"
                         r"discount|bond|refund|late payment|boarding|academy|music|bus|camp only|donation", re.I)
YEAR_TOK = re.compile(r"\b(?:year|yr)s?\s*(prep|p|k|\d{1,2})(?:\s*(?:-|–|&|/|and|to)\s*(?:year\s*)?(\d{1,2}))?", re.I)


def is_overseas(url, text):
    """Fee schedules for international students list much higher fees; skip them."""
    head = text[:3000]
    return bool(OVERSEAS.search(url) or (OVERSEAS.search(head) and not re.search(r"domestic|local student", head, re.I)))


def fee_year(url, text):
    for y in YEARS:
        if y in url or re.search(rf"{y}[^\n]{{0,40}}(fee|tuition|schedule|charges)|(fee|tuition|schedule|charges)[^\n]{{0,40}}{y}", text[:4000], re.I):
            return y
    return None


def extract(text):
    """Year 12 annual tuition from fee-schedule text: (amount, line) or None.

    Handles the two common layouts:
      row per year level:   "Year 12   $11,076   $1,200   $12,276"  -> first amount (tuition)
      year levels across:   "Year 7 ... Year 12" header, then "Tuition $10,406 ... $10,769" -> the Year 12 column
    """
    lines = [l for l in text.splitlines() if l.strip()]
    best = None
    for i, line in enumerate(lines):
        toks = YEAR_TOK.findall(line)
        covers12 = [t for t in toks if t[0] == "12" or t[1] == "12"]
        if not covers12 and not re.search(r"\bvce\b", line, re.I):
            continue
        ctx = " ".join(lines[max(0, i - 1):i + 2])
        if NOT_TUITION.search(line) or OVERSEAS.search(ctx):
            continue
        amts = [float(a.replace(",", "")) for a in AMOUNT.findall(line)]
        if len(toks) >= 4:                       # header row of year levels; amounts on this or the next line
            nxt = amts or [float(a.replace(",", "")) for a in AMOUNT.findall(lines[i + 1] if i + 1 < len(lines) else "")]
            if len(nxt) >= len(toks):
                col = next(j for j, t in enumerate(toks) if t in covers12) if covers12 else len(toks) - 1
                cand = nxt[col]
            else:
                continue
        else:
            # the Year 12 label should start the row (allowing a short prefix like "VCE" or "Senior")
            m = YEAR_TOK.search(line)
            if m and m.start() > 25:
                continue
            if not amts and i + 1 < len(lines):  # amount wrapped onto the next line
                amts = [float(a.replace(",", "")) for a in AMOUNT.findall(lines[i + 1])]
            amts = [a for a in amts if a >= 1500]
            if not amts:
                continue
            cand = amts[0]
            if re.search(r"per term|termly", ctx, re.I) and not re.search(r"annual|per year|p\.?a\.?\b|total", ctx, re.I):
                cand *= 4
        if 1500 <= cand <= 70000 and (best is None or cand > best[0]):
            best = (cand, line[:220])
    return best


def crawl(school):
    name, url = school["name"], school["url"].strip()
    if not url.startswith("http"):
        url = "https://" + url
    rec = {"school": name, "home": url, "pages": [], "status": "", "guess": None}
    site = Site(url)
    home, st = site.get(url)
    if home is None and url.startswith("http://"):
        home, st = site.get("https://" + url[7:])
    if home is None:
        rec["status"] = f"home: {st}"
        return rec
    base = home.url
    _, links, _ = page_text(home)
    queue = sorted({(score_link(u, l), u) for u, l in links if same_site(u, base) and score_link(u, l) > 0}, reverse=True)
    queue = [u for _, u in queue[:6]]
    # one hop through enrolment pages, which is where fee links usually live
    for u, l in links:
        if same_site(u, base) and NAV_WORDS.search(u + " " + l) and u not in queue and len(queue) < 8:
            queue.append(u)
    queue += [urljoin(base, p) for p in GUESS_PATHS]
    seen, fetched, others = set(), 0, {}
    while queue and fetched < MAX_PAGES:
        u = queue.pop(0)
        if u in seen:
            continue
        seen.add(u)
        if same_site(u, base):
            r, st = site.get(u)
        else:
            host = urlparse(u).hostname
            others.setdefault(host, Site(u))
            r, st = others[host].get(u)
        if r is None:
            continue
        fetched += 1
        text, sub, kind = page_text(r)
        has_fees = bool(re.search(r"tuition|school fees|annual fee|fee schedule|schedule of fees", text, re.I))
        if has_fees:
            rec["pages"].append(page_record(r.url, kind, text))
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            with open(OUT / f"{slug}.txt", "a") as f:
                f.write(f"\n\n===== {r.url} ({kind})\n{text[:20000]}")
        # follow fee links found on enrolment pages; fee PDFs may sit on another host (S3, a CDN)
        for su, sl in sorted(sub, key=lambda x: score_link(*x)):
            is_pdf = su.lower().split("?")[0].endswith(".pdf")
            if su not in seen and score_link(su, sl) >= 5 and (same_site(su, base) or is_pdf):
                queue.insert(0, su)
    return choose(rec)


def page_record(url, kind, text):
    overseas = is_overseas(url, text)
    best = None if overseas else extract(text)
    return {"url": url, "kind": kind, "year": fee_year(url, text), "overseas": overseas,
            "guess": best[0] if best else None, "line": best[1] if best else ""}


def choose(rec):
    hits = [p for p in rec["pages"] if p["guess"]]
    if hits:
        # prefer the newest fee year, then PDFs (usually the formal schedule)
        hits.sort(key=lambda p: (p["year"] or "0", p["kind"] == "pdf"), reverse=True)
        rec["guess"] = hits[0]
        rec["status"] = "found"
    elif any(not p.get("overseas") for p in rec["pages"]):
        rec["guess"], rec["status"] = None, "fee page found, no Year 12 figure read"
    elif rec["pages"]:
        rec["guess"], rec["status"] = None, "only international fee schedules found"
    elif not rec["status"].startswith("home"):
        rec["guess"], rec["status"] = None, "no fee page found"
    return rec


def reextract():
    """Re-read the saved fee documents with the current extraction rules (no web requests)."""
    recs = json.load(open(SUMMARY))
    for rec in recs:
        slug = re.sub(r"[^a-z0-9]+", "-", rec["school"].lower()).strip("-")
        f = OUT / f"{slug}.txt"
        rec["pages"] = []
        if f.exists():
            for block in f.read_text().split("\n\n===== ")[1:]:
                head, _, body = block.partition("\n")
                url, kind = head.split(" (")[0], ("pdf" if "(pdf" in head else "html")
                rec["pages"].append(page_record(url, kind, body))
        choose(rec)
    json.dump(recs, open(SUMMARY, "w"), indent=1)
    print("found", sum(r["status"] == "found" for r in recs), "of", len(recs), file=sys.stderr)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if "--reextract" in sys.argv:
        return reextract()
    redo = "--redo" in sys.argv
    done = {} if redo or not SUMMARY.exists() else {r["school"]: r for r in json.load(open(SUMMARY))}
    if redo:
        for f in OUT.glob("*.txt"):
            f.unlink()
    todo = [s for s in S.private_secondary() if s["name"] not in done]
    print(f"{len(todo)} schools to check ({len(done)} already done)", file=sys.stderr)
    results = list(done.values())
    with ThreadPoolExecutor(8) as ex:        # 8 different schools at once, each site visited one request at a time
        for i, rec in enumerate(ex.map(crawl, todo), 1):
            results.append(rec)
            g = rec["guess"]
            print(f"[{i}/{len(todo)}] {rec['school'][:45]:45s} {rec['status'][:40]:40s} "
                  f"{'$%.0f (%s)' % (g['guess'], g['year']) if g else ''}", file=sys.stderr)
            json.dump(results, open(SUMMARY, "w"), indent=1)
    found = sum(r["status"] == "found" for r in results)
    print(f"done: {found}/{len(results)} with a Year 12 figure", file=sys.stderr)


if __name__ == "__main__":
    main()
