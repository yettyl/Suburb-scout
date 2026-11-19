# Suburb Scout – Melbourne

An interactive heatmap that scores every ~0.1 km² hexagon within 30 km of Flinders Street
on schools, transport, green space, safety and everyday amenities, using open public data.

- **Website:** everything in `docs/`. It's a static site, so there's no server to run; GitHub Pages hosts it for free.
- **Data pipeline:** `pipeline/` (Python). It turns the raw downloads into the small JSON files in `docs/data/`.

## Scoring

| Factor | Measure | Green | Yellow | Red | Default weight |
|---|---|---|---|---|---|
| Zoned public primary | ICSEA of zoned school | 1100+ | 1000–1099 | <1000 | 12 |
| Zoned public high (Yr 7 zone) | ICSEA of zoned school | 1100+ | 1000–1099 | <1000 | 12 |
| Nearest private high | road km | <5 | 5–10 | 10+ | 6 |
| Train station | walking m | <800 | 800–1500 | 1500+ | 12 |
| Green space* | walking m | <400 | 400–1000 | 1000+ | 12 |
| Safety | crime index† | <35 very safe | 35–70 safe | 70+ less safe | 12 |
| Childcare | walking m | <1000 | 1000–2000 | 2000+ | 8 |
| Train to Flinders St | minutes | <30 | 30–45 | 45+ | 8 |
| Supermarket | drive min | <5 | 5–10 | 10+ | 6 |
| GP | drive min | <5 | 5–10 | 10+ | 5 |
| Emergency department | drive min | <10 | 10–20 | 20+ | 4 |
| Flood & bushfire | planning overlays | none | Bushfire Prone Area | BMO / flood overlay | 3 |

\* Park with a playground, a park or reserve of 2 ha or more, a river, or a named walking trail.
† (2 × crimes against the person + residential property crime) per 1,000 residents per year, by suburb.
Excludes shop theft, fraud and business burglary.

Thresholds and default weights live in `docs/config.js`. The weight sliders in the app are saved per browser.

## Updating the data

1. Download fresh source files into `data/raw/`. The sources are listed in the app's "Data sources" panel.
2. Run `sh pipeline/run_all.sh` (about 2 minutes).
3. Commit and push `docs/`.

**Optional manual files** (these sites block automated downloads):
- `data/raw/prices/*.xls`: Valuer-General "Median house by suburb" spreadsheet from land.vic.gov.au. Adds median prices.
- `data/manual/private_school_fees.csv`: add or correct private school fees here.
