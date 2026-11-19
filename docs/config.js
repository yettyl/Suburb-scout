// Criteria, thresholds and default weights. Edit here to change scoring.
// dir: "low" = smaller is better (distances, times, crime), "high" = bigger is better (ICSEA)
// green / yellow: thresholds. low: v < green -> green, v < yellow -> yellow, else red.
//                             high: v >= green -> green, v >= yellow -> yellow, else red.
window.CRITERIA = [
  { key: "primary",   label: "Zoned public primary",   group: "Schools",   weight: 12, dir: "high", green: 1100, yellow: 1000,
    unit: "ICSEA", help: "ICSEA of the government primary school whose zone this location is in (guaranteed entry)." },
  { key: "secondary", label: "Zoned public high",      group: "Schools",   weight: 12, dir: "high", green: 1100, yellow: 1000,
    unit: "ICSEA", help: "ICSEA of the Year 7 government secondary zone this location is in." },
  { key: "private",   label: "Nearest private high",   group: "Schools",   weight: 6,  dir: "low",  green: 5, yellow: 10,
    unit: "km", help: "Road distance to the nearest Catholic or Independent secondary school." },
  { key: "station",   label: "Train station (walk)",   group: "Transport", weight: 12, dir: "low",  green: 800, yellow: 1500,
    unit: "m", help: "Walking distance along streets/paths to the nearest metro train station. 800 m is about a 10 minute walk." },
  { key: "green",     label: "Green space (walk)",     group: "Lifestyle", weight: 12, dir: "low",  green: 400, yellow: 1000,
    unit: "m", help: "Walk to the nearest park with a playground, large (2 ha+) park/reserve, river or named walking trail." },
  { key: "crime",     label: "Safety (crime index)",   group: "Safety",    weight: 12, dir: "low",  green: 35, yellow: 70,
    unit: "per 1,000", help: "Suburb crime index: (2 x crimes against the person + residential property crime) per 1,000 residents per year. Under 35 = very safe, 35-70 = safe, 70+ = less safe." },
  { key: "childcare", label: "Childcare (walk)",       group: "Family",    weight: 8,  dir: "low",  green: 1000, yellow: 2000,
    unit: "m", help: "Walk to the nearest long day care centre or kindergarten rated Meeting NQS or better (ACECQA National Register)." },
  { key: "commute",   label: "Train to Flinders St",   group: "Transport", weight: 8,  dir: "low",  green: 30, yellow: 45,
    unit: "min", help: "Door-to-platform-to-Flinders St on a weekday morning: walk (or drive & park where quicker) to a station + train time incl. average wait and changes." },
  { key: "super",     label: "Supermarket (drive)",    group: "Everyday",  weight: 6,  dir: "low",  green: 5, yellow: 10,
    unit: "min", help: "Typical driving time to the nearest supermarket." },
  { key: "gp",        label: "GP (drive)",             group: "Health",    weight: 5,  dir: "low",  green: 5, yellow: 10,
    unit: "min", help: "Driving time to the nearest GP / medical centre (OpenStreetMap - indicative)." },
  { key: "hospital",  label: "Emergency dept (drive)", group: "Health",    weight: 4,  dir: "low",  green: 10, yellow: 20,
    unit: "min", help: "Driving time to the nearest hospital with a 24h emergency department." },
  { key: "hazard",    label: "Flood & bushfire risk",  group: "Safety",    weight: 3,  dir: "low",  green: 0.5, yellow: 1.5,
    unit: "", help: "Green: not in a hazard area. Yellow: Designated Bushfire Prone Area. Red: inside a Bushfire Management Overlay or flood overlay (LSIO / FO / SBO)." },
];

window.COLORS = { green: "#1a9850", yellow: "#f2b632", red: "#d73027", none: "#b8b8b8" };
window.MAP_CENTRE = [144.9671, -37.8183];
