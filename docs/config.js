// The city this build covers. Everything city-specific in the page text comes from here,
// so adding another city means a new data build plus a new CITY block.
window.CITY = {
  name: "Metropolitan Melbourne",
  coverage: "31 councils",
  hub: "Flinders Street Station",   // the CBD station commute times are measured to
};

// Criteria, thresholds and default weights. Edit here to change scoring.
// dir: "low" = smaller is better (distances, times, crime), "high" = bigger is better (ICSEA)
// green / yellow: thresholds. low: v < green -> green, v < yellow -> yellow, else red.
//                             high: v >= green -> green, v >= yellow -> yellow, else red.
window.CRITERIA = [
  { key: "primary",   label: "Zoned public primary",   group: "Schools",   weight: 24, dir: "high", green: 1100, yellow: 1000,
    unit: "ICSEA", help: "ICSEA of the government primary school whose zone this location is in (guaranteed entry)." },
  { key: "secondary", label: "Zoned public high",      group: "Schools",   weight: 24, dir: "high", green: 1100, yellow: 1000,
    unit: "ICSEA", help: "ICSEA of the Year 7 government secondary zone this location is in." },
  { key: "private",   label: "Nearest private high",   group: "Schools",   weight: 12,  dir: "low",  green: 5, yellow: 10,
    unit: "km", help: "Road distance to the nearest Catholic or Independent secondary school." },
  { key: "childcare", label: "Childcare (walk)",       group: "Family",    weight: 12,  dir: "low",  green: 1000, yellow: 2000,
    unit: "m", help: "Walk to the nearest long day care centre or kindergarten rated Meeting NQS or better (ACECQA National Register)." },
  { key: "crime",     label: "Safety (crime index)",   group: "Safety",    weight: 16, dir: "low",  green: 35, yellow: 70,
    unit: "per 1,000", help: "Suburb crime index: (2 x crimes against the person + residential property crime) per 1,000 residents per year. Under 35 = very safe, 35-70 = safe, 70+ = less safe." },
  { key: "commute",   label: "Train to CBD",          group: "Transport", weight: 12,  dir: "low",  green: 30, yellow: 45,
    unit: "min", help: `Door to ${CITY.hub} on a weekday morning. Walk to the nearest station if it is within 1.2 km; otherwise drive & park at the best station within 45 min. Includes average wait and changes.` },
];

window.COLORS = { green: "#1a9850", yellow: "#f2b632", red: "#d73027", none: "#b8b8b8" };
window.MAP_CENTRE = [144.9671, -37.8183];
