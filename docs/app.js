/* Suburb Scout - heatmap of Melbourne neighbourhood scores. */
(async function () {
  const C = window.CRITERIA, COL = window.COLORS;
  const WKEY = "suburb-scout-weights-v1";
  const $ = (id) => document.getElementById(id);

  // ---------- load data ----------
  const get = (f) => fetch("data/" + f).then((r) => r.json());
  const [cells, schools, subData, stations, meta] = await Promise.all(
    ["cells.json", "schools.json", "suburbs.json", "stations.json", "meta.json"].map(get));
  const suburbs = subData.suburbs;
  const childcare = await get("childcare.json").catch(() => []);
  const RATING_COL = { Excellent: "#00695c", Exceeding: "#1a9850", Meeting: "#7cb342", "Working Towards": "#f2b632", "Significant Improvement Required": "#d73027", "Not yet rated": "#9e9e9e" };
  $("crime-year").textContent = "year to June " + subData.crime_year;
  $("built").textContent = "Data built " + meta.built + " - " + meta.cells.toLocaleString() + " hexagons.";
  const N = cells.h3.length;

  // ---------- raw value per criterion per cell ----------
  const icsea = (i) => (i >= 0 && schools[i] ? schools[i].icsea : null);
  function hazardLevel(h) { return (h & 6) ? 2 : (h & 1) ? 1 : 0; }
  function raw(key, i) {
    switch (key) {
      case "primary": return icsea(cells.prim[i]);
      case "secondary": return icsea(cells.sec[i]);
      case "private": return cells.private_km[i];
      case "station": return cells.station_m[i];
      case "green": return cells.green_m[i];
      case "crime": { const s = suburbs[cells.sub[i]]; return s && s.crime != null ? s.crime : null; }
      case "childcare": return cells.childcare_m[i];
      case "commute": return cells.commute_min[i];
      case "super": return cells.super_min[i];
      case "gp": return cells.gp_min[i];
      case "hospital": return cells.hosp_min[i];
      case "hazard": return hazardLevel(cells.hz[i]);
    }
  }
  function band(c, v) {
    if (v == null) return "none";
    if (c.dir === "high") return v >= c.green ? "green" : v >= c.yellow ? "yellow" : "red";
    return v < c.green ? "green" : v < c.yellow ? "yellow" : "red";
  }
  // continuous 0-100 points: 100 inside green, 50 at the yellow/red boundary, 0 well into red
  function points(c, v) {
    if (v == null) return null;
    if (c.key === "hazard") return [100, 50, 0][v];
    let g = c.green, y = c.yellow, x = v;
    if (c.dir === "high") { g = -g; y = -y; x = -x; }
    if (x <= g) return 100;
    if (x <= y) return 100 - 50 * (x - g) / (y - g);
    return Math.max(0, 50 - 50 * (x - y) / (y - g));
  }
  const RAW = {};
  C.forEach((c) => { RAW[c.key] = Float64Array.from({ length: N }, (_, i) => { const v = raw(c.key, i); return v == null ? NaN : v; }); });

  // ---------- weights ----------
  let weights = {};
  try { weights = JSON.parse(localStorage.getItem(WKEY)) || {}; } catch (e) { weights = {}; }
  C.forEach((c) => { if (weights[c.key] == null) weights[c.key] = c.weight; });
  const saveWeights = () => { try { localStorage.setItem(WKEY, JSON.stringify(weights)); } catch (e) {} };

  function overall(i) {
    let s = 0, w = 0;
    for (const c of C) {
      const wt = weights[c.key]; if (!wt) continue;
      const v = RAW[c.key][i]; if (Number.isNaN(v)) continue;
      s += wt * points(c, v); w += wt;
    }
    return w ? s / w : null;
  }

  window.__scout = { overall: (i) => overall(i), N }; // handy for debugging in the console

  // ---------- map ----------
  const map = new maplibregl.Map({
    container: "map",
    style: "https://tiles.openfreemap.org/styles/positron",
    center: window.MAP_CENTRE, zoom: 10.2, minZoom: 8.5, maxZoom: 17,
    attributionControl: { compact: true, customAttribution: "Data: DataVic, ACARA, CSA Victoria, PTV, ABS, &copy; OpenStreetMap" },
  });
  new ResizeObserver(() => map.resize()).observe($("map"));
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  map.addControl(new maplibregl.GeolocateControl({ trackUserLocation: false }), "top-right");

  const hexFeatures = cells.h3.map((h, i) => ({
    type: "Feature", id: i, properties: { i, v: 0 },
    geometry: { type: "Polygon", coordinates: [h3.cellToBoundary(h, true)] },
  }));
  const hexFC = { type: "FeatureCollection", features: hexFeatures };
  const idxByH3 = new Map(cells.h3.map((h, i) => [h, i]));

  let layerKey = "overall";

  function recolour() {
    const crit = C.find((c) => c.key === layerKey);
    for (let i = 0; i < N; i++) {
      const p = hexFeatures[i].properties;
      if (layerKey === "price") { const s = suburbs[cells.sub[i]]; p.v = s && s.median ? s.median : -1; }
      else if (!crit) { const o = overall(i); p.v = o == null ? -1 : o; }
      else { const b = band(crit, Number.isNaN(RAW[crit.key][i]) ? null : RAW[crit.key][i]); p.v = { green: 100, yellow: 50, red: 0, none: -1 }[b]; }
    }
    const src = map.getSource("hex");
    if (src) src.setData(hexFC);
    renderLegend();
    if (selected != null) showDetail(selected);
  }

  const rampExpr = ["case", ["<", ["get", "v"], 0], COL.none,
    ["interpolate", ["linear"], ["get", "v"], 35, COL.red, 50, "#ec6a3d", 65, COL.yellow, 80, "#8cc152", 92, COL.green]];

  // median house price bands (information only - not part of the score)
  const PRICE_BANDS = [[0, "#f2f0f7", "under $800k"], [800000, "#dadaeb", "$800k - $1.2m"], [1200000, "#bcbddc", "$1.2m - $1.6m"],
    [1600000, "#9e9ac8", "$1.6m - $2.2m"], [2200000, "#756bb1", "$2.2m - $3m"], [3000000, "#54278f", "$3m+"]];
  const priceExpr = ["case", ["<", ["get", "v"], 0], COL.none,
    ["step", ["get", "v"], PRICE_BANDS[0][1], ...PRICE_BANDS.slice(1).flatMap(([t, c]) => [t, c])]];
  const money = (v) => v >= 1e6 ? "$" + (v / 1e6).toFixed(2) + "m" : "$" + Math.round(v / 1000) + "k";

  map.on("load", () => {
    recolour();
    map.addSource("hex", { type: "geojson", data: hexFC });
    const firstLabel = (map.getStyle().layers.find((l) => l.type === "symbol") || {}).id;
    map.addLayer({ id: "hex-fill", type: "fill", source: "hex", paint: { "fill-color": rampExpr, "fill-opacity": 0.6 } }, firstLabel);
    map.addLayer({ id: "hex-line", type: "line", source: "hex", minzoom: 12.5,
      paint: { "line-color": "#ffffff", "line-width": 0.4, "line-opacity": 0.6 } }, firstLabel);

    // overlay highlights (flight path / hazards)
    const flagFC = (bitTest) => ({ type: "FeatureCollection", features: hexFeatures.filter((f, i) => bitTest(cells.hz[i])) });
    map.addSource("flight", { type: "geojson", data: flagFC((h) => h & 8) });
    map.addLayer({ id: "flight", type: "fill", source: "flight", layout: { visibility: "none" },
      paint: { "fill-color": "#5b4bc4", "fill-opacity": 0.45, "fill-outline-color": "#3d2f9c" } });
    map.addSource("hazard", { type: "geojson", data: flagFC((h) => h & 6) });
    map.addLayer({ id: "hazard", type: "fill", source: "hazard", layout: { visibility: "none" },
      paint: { "fill-color": "#1d1d1d", "fill-opacity": 0.35 } });

    // zone outlines for the selected location
    map.addSource("zones-prim", { type: "geojson", data: "data/zones_prim.json" });
    map.addSource("zones-sec", { type: "geojson", data: "data/zones_sec.json" });
    map.addLayer({ id: "zone-prim", type: "line", source: "zones-prim", filter: ["==", ["get", "s"], -99],
      paint: { "line-color": "#1f6f5c", "line-width": 2.5, "line-dasharray": [2, 1] } });
    map.addLayer({ id: "zone-sec", type: "line", source: "zones-sec", filter: ["==", ["get", "s"], -99],
      paint: { "line-color": "#3c4f9a", "line-width": 2.5 } });

    // selected hexagon
    map.addSource("sel", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    map.addLayer({ id: "sel", type: "line", source: "sel", paint: { "line-color": "#111", "line-width": 3 } });

    // stations
    map.addSource("stations", { type: "geojson", data: { type: "FeatureCollection", features: stations.map((s) => ({
      type: "Feature", properties: { name: s.name, mins: s.mins }, geometry: { type: "Point", coordinates: [s.lon, s.lat] } })) } });
    map.addLayer({ id: "stations", type: "circle", source: "stations",
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 2.5, 14, 6], "circle-color": "#0072ce",
        "circle-stroke-color": "#fff", "circle-stroke-width": 1.2 } });

    // childcare centres, coloured by National Quality Standard rating
    map.addSource("childcare", { type: "geojson", data: { type: "FeatureCollection", features: childcare.map((c, i) => ({
      type: "Feature", properties: { i, col: RATING_COL[c.rating] || "#9e9e9e" }, geometry: { type: "Point", coordinates: [c.lon, c.lat] } })) } });
    map.addLayer({ id: "childcare", type: "circle", source: "childcare", layout: { visibility: "none" },
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 2, 14, 6], "circle-color": ["get", "col"],
        "circle-stroke-color": "#fff", "circle-stroke-width": 1 } });

    // schools
    const kinds = { primary: "#2e7d32", secondary: "#3c4f9a", private: "#8e3b8e", selective: "#c2185b" };
    map.addSource("schools", { type: "geojson", data: { type: "FeatureCollection", features: schools.map((s, i) => ({
      type: "Feature", properties: { i, kind: s.kind }, geometry: { type: "Point", coordinates: [s.lon, s.lat] } })) } });
    Object.entries(kinds).forEach(([k, colr]) => {
      map.addLayer({ id: "sch-" + k, type: "circle", source: "schools", filter: ["==", ["get", "kind"], k],
        layout: { visibility: $("t-" + k).checked ? "visible" : "none" },
        paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, k === "selective" ? 5 : 3, 14, 8], "circle-color": colr,
          "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
    });

    // hover popups
    const pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 8, maxWidth: "280px" });
    const schoolLayers = Object.keys(kinds).map((k) => "sch-" + k);
    schoolLayers.forEach((id) => {
      map.on("mouseenter", id, (e) => { map.getCanvas().style.cursor = "pointer"; pop.setLngLat(e.features[0].geometry.coordinates).setHTML(schoolHTML(schools[e.features[0].properties.i])).addTo(map); });
      map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; pop.remove(); });
      map.on("click", id, (e) => { pop.setLngLat(e.features[0].geometry.coordinates).setHTML(schoolHTML(schools[e.features[0].properties.i])).addTo(map); });
    });
    map.on("mouseenter", "stations", (e) => { const p = e.features[0].properties; map.getCanvas().style.cursor = "pointer";
      pop.setLngLat(e.features[0].geometry.coordinates).setHTML(`<div class="pop"><h4>${esc(p.name)} Station</h4><div class="row">~${Math.round(p.mins)} min to Flinders St (weekday AM, incl. wait)</div></div>`).addTo(map); });
    map.on("mouseleave", "stations", () => { map.getCanvas().style.cursor = ""; pop.remove(); });
    const ccHTML = (c) => `<div class="pop"><h4>${esc(c.name)}</h4>
      <div class="row">${[c.ldc && "Long day care", c.kinder && "Kindergarten"].filter(Boolean).join(" &middot; ")}${c.places ? " &middot; " + c.places + " places" : ""}</div>
      <div class="fee"><span class="dot" style="background:${RATING_COL[c.rating] || "#9e9e9e"};width:9px;height:9px"></span> ${esc(c.rating)}${c.rating === "Not yet rated" ? "" : " NQS"}</div></div>`;
    map.on("mouseenter", "childcare", (e) => { map.getCanvas().style.cursor = "pointer";
      pop.setLngLat(e.features[0].geometry.coordinates).setHTML(ccHTML(childcare[e.features[0].properties.i])).addTo(map); });
    map.on("mouseleave", "childcare", () => { map.getCanvas().style.cursor = ""; pop.remove(); });

    map.on("click", (e) => {
      const hit = map.queryRenderedFeatures(e.point, { layers: schoolLayers.concat(["stations", "childcare"]) });
      if (hit.length) return;
      const f = map.queryRenderedFeatures(e.point, { layers: ["hex-fill"] })[0];
      if (f) select(f.properties.i);
    });

    $("loading").remove();
    const q = new URLSearchParams(location.search).get("q");
    if (q) { $("search").value = q; runSearch(q); }
  });

  // ---------- UI: layer select & legend ----------
  const sel = $("layer");
  sel.innerHTML = `<option value="overall">Overall score (weighted)</option>` +
    C.map((c) => `<option value="${c.key}">${c.label}</option>`).join("") +
    `<option value="price">Median house price (info only)</option>`;
  sel.onchange = () => {
    layerKey = sel.value;
    map.setPaintProperty("hex-fill", "fill-color", layerKey === "price" ? priceExpr : rampExpr);
    recolour();
  };

  function fmtThreshold(c, which) {
    const t = c[which];
    if (c.unit === "m") return t >= 1000 ? (t / 1000) + " km" : t + " m";
    return t + (c.unit && c.unit !== "ICSEA" ? " " + c.unit : "");
  }
  function renderLegend() {
    const c = C.find((x) => x.key === layerKey);
    if (layerKey === "price") {
      $("legend").innerHTML = `<div class="keys">${PRICE_BANDS.map(([, col, t]) => `<div class="key"><span class="dot" style="background:${col}"></span>${t}</div>`).join("")}
        <div class="key"><span class="dot none"></span>Too few house sales to report</div></div>
        <p class="hint">Suburb median house price, 12 months to ${esc(subData.price_period || "latest quarter")} (Valuer-General Victoria). Shown for information &ndash; it does not affect the score.</p>`;
      return;
    }
    if (!c) {
      $("legend").innerHTML = `<div class="ramp"></div><div class="ramp-labels"><span>&le;35 poor</span><span>65 ok</span><span>92+ great</span></div>
        <p class="hint">Weighted blend of all factors. Click any hexagon for the breakdown.</p>`;
      return;
    }
    let rows;
    if (c.key === "hazard") rows = [["green", "Not in a mapped hazard area"], ["yellow", "Bushfire Prone Area"], ["red", "Bushfire or flood overlay"]];
    else if (c.dir === "high") rows = [["green", `${c.unit} ${c.green}+`], ["yellow", `${c.unit} ${c.yellow} - ${c.green - 1}`], ["red", `${c.unit} under ${c.yellow}`]];
    else rows = [["green", `under ${fmtThreshold(c, "green")}`], ["yellow", `${fmtThreshold(c, "green")} - ${fmtThreshold(c, "yellow")}`], ["red", `${fmtThreshold(c, "yellow")}+`]];
    if (c.key === "crime") rows = [["green", "Very safe (under 35)"], ["yellow", "Safe (35 - 70)"], ["red", "Less safe (70+)"]];
    rows.push(["none", "No data"]);
    $("legend").innerHTML = `<div class="keys">${rows.map(([b, t]) => `<div class="key"><span class="dot ${b}"></span>${t}</div>`).join("")}</div><p class="hint">${c.help}</p>`;
  }

  // ---------- UI: weights ----------
  function renderWeights() {
    const tot = C.reduce((a, c) => a + (weights[c.key] || 0), 0) || 1;
    $("weights").innerHTML = C.map((c) => `
      <div class="weight"><label for="w-${c.key}" title="${esc(c.help)}">${c.label}</label>
        <input type="range" id="w-${c.key}" min="0" max="30" step="1" value="${weights[c.key]}">
        <span class="pct">${Math.round(100 * (weights[c.key] || 0) / tot)}%</span></div>`).join("");
    C.forEach((c) => {
      $("w-" + c.key).oninput = (e) => {
        weights[c.key] = +e.target.value; saveWeights();
        const t = C.reduce((a, x) => a + (weights[x.key] || 0), 0) || 1;
        document.querySelectorAll(".weight .pct").forEach((el, j) => { el.textContent = Math.round(100 * (weights[C[j].key] || 0) / t) + "%"; });
        if (layerKey === "overall") recolourSoon(); else if (selected != null) showDetail(selected);
      };
    });
  }
  let rcTimer = null;
  const recolourSoon = () => { clearTimeout(rcTimer); rcTimer = setTimeout(recolour, 60); };
  $("reset").onclick = () => { C.forEach((c) => (weights[c.key] = c.weight)); saveWeights(); renderWeights(); recolour(); };
  renderWeights();

  // ---------- UI: toggles ----------
  const vis = (id, on) => map.getLayer(id) && map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
  ["primary", "secondary", "private", "selective"].forEach((k) => ($("t-" + k).onchange = (e) => vis("sch-" + k, e.target.checked)));
  $("t-stations").onchange = (e) => vis("stations", e.target.checked);
  $("t-childcare").onchange = (e) => vis("childcare", e.target.checked);
  $("t-flight").onchange = (e) => vis("flight", e.target.checked);
  $("t-hazard").onchange = (e) => vis("hazard", e.target.checked);
  $("opacity").oninput = (e) => map.setPaintProperty("hex-fill", "fill-opacity", +e.target.value);
  $("collapse").onclick = () => $("panel").classList.toggle("collapsed");

  // ---------- detail card ----------
  let selected = null;
  function select(i, label) {
    selected = i;
    selectedLabel = label || null;
    map.getSource("sel").setData({ type: "FeatureCollection", features: [hexFeatures[i]] });
    map.setFilter("zone-prim", ["==", ["get", "s"], cells.prim[i]]);
    map.setFilter("zone-sec", ["==", ["get", "s"], cells.sec[i]]);
    showDetail(i);
    if (window.innerWidth <= 760) $("panel").classList.remove("collapsed");
  }
  let selectedLabel = null;

  function valueText(c, v, i) {
    if (v == null) return "no data";
    switch (c.unit) {
      case "ICSEA": return "ICSEA " + v;
      case "m": return v >= 1000 ? (v / 1000).toFixed(1) + " km" : Math.round(v / 10) * 10 + " m";
      case "km": return v.toFixed(1) + " km";
      case "min": return Math.round(v) + " min";
      case "per 1,000": return v.toFixed(0) + " /1,000";
      default: return c.key === "hazard" ? ["None", "Bushfire prone", "Overlay"][v] : String(v);
    }
  }
  function showDetail(i) {
    const s = suburbs[cells.sub[i]] || {};
    const o = overall(i);
    const ob = o == null ? "none" : o >= 80 ? "green" : o >= 60 ? "yellow" : "red";
    const prim = schools[cells.prim[i]], sec = schools[cells.sec[i]];
    const rows = C.map((c) => {
      const v = Number.isNaN(RAW[c.key][i]) ? null : RAW[c.key][i];
      let note = "";
      if (c.key === "primary" && prim) note = esc(prim.name) + (prim.note ? " - " + prim.note : "");
      if (c.key === "secondary" && sec) note = esc(sec.name) + (sec.note ? " - " + sec.note : "");
      if (c.key === "commute" && cells.commute_pr[i]) note = "via drive &amp; park at station";
      if (c.key === "childcare" && childcare.length) {
        const near = nearestChildcare(i, 2);
        note = near.map((x) => `${esc(x.c.name)} &ndash; ${esc(x.c.rating)} (${x.km < 1 ? Math.round(x.km * 100) * 10 + " m" : x.km.toFixed(1) + " km"} direct)`).join("<br>");
        const anyM = cells.childcare_any_m && cells.childcare_any_m[i];
        if (anyM != null && v != null && anyM < v - 50) note += `<br>Any approved centre: ${valueText(c, anyM)} walk`;
      }
      if (c.key === "crime" && s.person != null) note = `${s.person} person + ${s.property} property crimes /1,000 (${esc(s.name)})`;
      const muted = !weights[c.key] ? ' style="opacity:.45"' : "";
      return `<div class="crit"${muted}><span class="dot ${band(c, v)}"></span><span>${c.label}</span><span class="val">${valueText(c, v, i)}</span>${note ? `<span class="note">${note}</span>` : ""}</div>`;
    }).join("");
    const flags = [];
    if (cells.hz[i] & 2) flags.push(`<span class="flag">Bushfire Management Overlay</span>`);
    if (cells.hz[i] & 4) flags.push(`<span class="flag">Flood overlay</span>`);
    if ((cells.hz[i] & 1) && !(cells.hz[i] & 2)) flags.push(`<span class="flag">Bushfire Prone Area</span>`);
    if (cells.hz[i] & 8) flags.push(`<span class="flag info">Airport noise / flight path zone</span>`);
    const nearPriv = nearestSchools(i, "private", 3);
    $("detail").hidden = false;
    $("detail").innerHTML = `
      <div class="top"><div><h3>${esc(selectedLabel || s.name || "Selected area")}</h3>
        <div class="where">${esc(s.name || "")}${s.postcodes ? " " + s.postcodes.join(", ") : ""} &middot; hexagon ~0.1 km&sup2;</div></div>
        <div style="display:flex;align-items:flex-start"><div class="score-badge" style="background:${COL[ob] || COL.none}">${o == null ? "-" : Math.round(o)}<small>/ 100</small></div>
        <button class="close" id="close-detail" aria-label="Close">&times;</button></div></div>
      <div class="facts">
        <div class="fact"><b>${s.median ? money(s.median) : "n/a"}</b><span>Median house price, 12 months (${esc(s.name || "suburb")})${s.median_q ? `<br>Latest quarter ${money(s.median_q)}, ${s.median_n} sale${s.median_n === 1 ? "" : "s"}` : ""}</span></div>
        <div class="fact"><b>${s.pop ? s.pop.toLocaleString() : "n/a"}</b><span>Residents (Census 2021)</span></div>
      </div>
      ${flags.length ? `<div class="flags">${flags.join("")}</div>` : ""}
      <div style="margin-top:10px">${rows}</div>
      <div class="crit"><span></span><span>Closest private high schools</span><span></span>
        <span class="note">${nearPriv.map((x) => `${esc(x.s.name)} &ndash; ${x.km.toFixed(1)} km${x.s.fee ? ", ~$" + x.s.fee.amount.toLocaleString() + "/yr" : ""}`).join("<br>")}</span></div>
      <p class="hint">Dashed green line = primary zone, blue line = Year 7 zone. Confirm at findmyschool.vic.gov.au.</p>`;
    $("close-detail").onclick = () => { $("detail").hidden = true; selected = null;
      map.getSource("sel").setData({ type: "FeatureCollection", features: [] });
      map.setFilter("zone-prim", ["==", ["get", "s"], -99]); map.setFilter("zone-sec", ["==", ["get", "s"], -99]); };
  }
  function nearestSchools(i, kind, n) {
    const [lat, lon] = h3.cellToLatLng(cells.h3[i]);
    return schools.filter((s) => s.kind === kind)
      .map((s) => ({ s, km: h3.greatCircleDistance([lat, lon], [s.lat, s.lon], "km") }))
      .sort((a, b) => a.km - b.km).slice(0, n);
  }
  function nearestChildcare(i, n) {
    const [lat, lon] = h3.cellToLatLng(cells.h3[i]);
    return childcare.map((c) => ({ c, km: h3.greatCircleDistance([lat, lon], [c.lat, c.lon], "km") }))
      .sort((a, b) => a.km - b.km).slice(0, n);
  }
  function schoolHTML(s) {
    const sector = s.kind === "selective" ? "Government selective-entry (exam)" : s.sector;
    const fee = s.fee ? `<div class="fee">Year 12 tuition ~$${s.fee.amount.toLocaleString()}/yr (${esc(s.fee.year)})</div><div class="row">Approximate, from a third-party list &ndash; confirm with the school</div>` :
      (s.kind === "private" ? `<div class="row">Fees: not in our list yet${s.sector === "Catholic" ? " (Catholic colleges are typically $8k&ndash;$20k)" : ""}</div>` : "");
    return `<div class="pop"><h4>${esc(s.name)}</h4>
      <div class="row">${esc(sector)}${s.type ? " &middot; " + esc(s.type) : ""}${s.years ? " &middot; " + esc(s.years) : ""}</div>
      <div class="row">ICSEA ${s.icsea ?? "n/a"}${s.enrol ? " &middot; " + s.enrol.toLocaleString() + " students" : ""}</div>${fee}
      ${s.note ? `<div class="row">${esc(s.note)}</div>` : ""}</div>`;
  }

  // ---------- search ----------
  const input = $("search"), box = $("suggest");
  let active = -1, items = [];
  function suggestions(q) {
    q = q.trim().toLowerCase(); if (q.length < 2) return [];
    if (/^\d{3,4}$/.test(q)) return suburbs.filter((s) => (s.postcodes || []).some((p) => String(p).startsWith(q)))
      .slice(0, 8).map((s) => ({ label: s.name, meta: (s.postcodes || []).join(", "), s }));
    return suburbs.filter((s) => s.name.toLowerCase().startsWith(q)).concat(suburbs.filter((s) => !s.name.toLowerCase().startsWith(q) && s.name.toLowerCase().includes(q)))
      .slice(0, 8).map((s) => ({ label: s.name, meta: (s.postcodes || []).join(", "), s }));
  }
  function renderSuggest() {
    if (!items.length) { box.hidden = true; return; }
    box.innerHTML = items.map((it, j) => `<li class="${j === active ? "active" : ""}" data-j="${j}"><span>${esc(it.label)}</span><span class="meta">${esc(it.meta)}</span></li>`).join("");
    box.hidden = false;
    box.querySelectorAll("li").forEach((li) => (li.onmousedown = (e) => { e.preventDefault(); pick(items[+li.dataset.j]); }));
  }
  function pick(it) { box.hidden = true; input.value = it.label; goTo(it.s.lon, it.s.lat, 13, it.label); }
  input.oninput = () => { items = suggestions(input.value); active = -1; renderSuggest(); };
  input.onkeydown = (e) => {
    if (e.key === "ArrowDown") { active = Math.min(active + 1, items.length - 1); renderSuggest(); e.preventDefault(); }
    else if (e.key === "ArrowUp") { active = Math.max(active - 1, 0); renderSuggest(); e.preventDefault(); }
    else if (e.key === "Enter") { if (active >= 0 && items[active]) pick(items[active]); else runSearch(input.value); }
    else if (e.key === "Escape") box.hidden = true;
  };
  input.onblur = () => setTimeout(() => (box.hidden = true), 150);
  $("go").onclick = () => runSearch(input.value);

  async function runSearch(q) {
    q = q.trim(); if (!q) return;
    const local = suggestions(q);
    const exact = local.find((x) => x.label.toLowerCase() === q.toLowerCase()) || (/^\d{4}$/.test(q) && local[0]);
    if (exact) return pick(exact);
    try {
      const url = "https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=au&viewbox=144.55,-37.45,145.40,-38.15&bounded=1&q=" + encodeURIComponent(q);
      const r = await fetch(url, { headers: { "Accept-Language": "en" } }).then((x) => x.json());
      if (r && r[0]) return goTo(+r[0].lon, +r[0].lat, 15, r[0].display_name.split(",").slice(0, 2).join(","));
    } catch (e) { /* fall through */ }
    if (local[0]) return pick(local[0]);
    alert("Couldn't find that within the map area. Try a suburb name or postcode.");
  }
  function goTo(lon, lat, zoom, label) {
    map.flyTo({ center: [lon, lat], zoom, speed: 1.6 });
    const h = h3.latLngToCell(lat, lon, 9);
    const i = idxByH3.get(h);
    if (i != null) select(i, label);
    else { $("detail").hidden = false; $("detail").innerHTML = `<p>That location is outside the scored area (30 km of the CBD, land only).</p>`; }
  }

  function esc(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
})();
