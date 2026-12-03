# Whereto

An interactive heatmap that scores every ~0.1 km² hexagon in a city's metropolitan area
(currently metropolitan Melbourne's 31 councils; more cities planned)
for a school-centric suburb search: zoned schools, private schools, childcare, safety and the train
commute, using open public data.

- **Website:** everything in `docs/`. It's a static site, so there's no server to run; GitHub Pages hosts it for free.
- **Data pipeline:** `pipeline/` (Python). It turns the raw downloads into the small JSON files in `docs/data/`.

## Scoring

| Factor | Measure | Green | Yellow | Red | Default weight |
|---|---|---|---|---|---|
| Zoned public primary | ICSEA of zoned school | 1100+ | 1000–1099 | <1000 | 24 |
| Zoned public high (Yr 7 zone) | ICSEA of zoned school | 1100+ | 1000–1099 | <1000 | 24 |
| Nearest private high | road km | <5 | 5–10 | 10+ | 12 |
| Childcare | walking m | <1000 | 1000–2000 | 2000+ | 12 |
| Safety | crime index* | <35 very safe | 35–70 safe | 70+ less safe | 16 |
| Train to CBD† | minutes | <30 | 30–45 | 45+ | 12 |

\* (2 × crimes against the person + residential property crime) per 1,000 residents per year, by suburb.
Excludes shop theft, fraud and business burglary.
† Door to the city's central station (Flinders Street Station in Melbourne). Walk to the nearest station if it
is within 1.2 km; otherwise drive & park at the best station within 45 minutes' drive (not at CBD stations).

**Shown but not scored:** median house and unit prices (Valuer-General, all dwelling sizes), a Census 2021
profile of each suburb, and flood / bushfire overlay warnings.

Thresholds and default weights live in `docs/config.js`. The weight sliders in the app are saved per browser.

## Updating the data

1. Download fresh source files into `data/raw/`. The sources are listed in the app's "Data sources" panel.
2. Run `sh pipeline/run_all.sh` (about 2 minutes).
3. Commit and push `docs/`.

**Optional manual files** (these sites block automated downloads):
- `data/raw/prices/*.xls`: Valuer-General "Median house by suburb" spreadsheet from land.vic.gov.au. Adds median prices.
- `data/manual/private_school_fees.csv`: add or correct private school fees here.
