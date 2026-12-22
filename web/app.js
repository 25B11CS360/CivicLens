/* CivicLens Data Integration Hub — vanilla JS console (no build step, no external runtime deps) */
(function () {
  "use strict";

  // ------------------------------------------------------------------ icons
  const ICON_PATHS = {
    database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
    building: '<path d="M4 21V5a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v16"/><path d="M15 9h3a2 2 0 0 1 2 2v10M2 21h20M8 7h2M8 11h2M8 15h2"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 13 9 5 9-5"/><path d="m3 17 9 5 9-5" opacity=".45"/>',
    alert: '<path d="M12 9v4m0 4h.01"/><path d="M10.3 3.9 2.4 17.5A2 2 0 0 0 4.1 20.5h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/>',
    download: '<path d="M12 3v12m0 0 4-4m-4 4-4-4M4 20h16"/>',
    code: '<path d="m8 6-5 6 5 6M16 6l5 6-5 6M14 4l-4 16"/>',
    arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
    pin: '<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
    check: '<path d="m5 12 4.5 4.5L19 7"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/>',
    copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    shield: '<path d="M12 3 4 6v6c0 5 3.4 8 8 9 4.6-1 8-4 8-9V6l-8-3Z"/><path d="m9 12 2 2 4-4"/>',
    map: '<path d="m3 6 6-3 6 3 6-3v15l-6 3-6-3-6 3V6Z"/><path d="M9 3v15M15 6v15"/>',
    table: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 10v10"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.9-4M4 4v4h4M4 13a8 8 0 0 0 14.9 4M20 20v-4h-4"/>'
  };

  function icon(name) {
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (ICON_PATHS[name] || "") + "</svg>";
  }

  // ------------------------------------------------------------------ helpers
  const $ = (selector, root) => (root || document).querySelector(selector);
  const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));
  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (value) => String(value === null || value === undefined ? "" : value).replace(/[&<>"']/g, (ch) => ESC_MAP[ch]);
  const num = (value) => (Number.isFinite(Number(value)) ? Number(value) : 0);
  const fmtInt = (value) => new Intl.NumberFormat("en-IN").format(Math.round(num(value)));
  const pctText = (value) => num(value).toFixed(1) + "%";
  const pctRound = (value) => Math.round(num(value)) + "%";
  const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
  const titleCase = (value) => String(value || "").replace(/[_-]+/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());

  const TAB_IDS = ["overview", "quality", "explorer"];
  const DEPT_STYLES = {
    "DEP-PWD": { main: "#00A8C8", soft: "#E6F7FB", dark: "#08748D" },
    "DEP-HLT": { main: "#DF5B55", soft: "#FDEEED", dark: "#B03C37" },
    "DEP-EDU": { main: "#E89A22", soft: "#FFF5E2", dark: "#98610A" },
    "DEP-MUN": { main: "#6875EE", soft: "#EEF0FE", dark: "#4A55C7" },
    "DEP-WTR": { main: "#178F6E", soft: "#E6F6F0", dark: "#0E7358" },
    "DEP-FIN": { main: "#8B66D9", soft: "#F2ECFD", dark: "#6244AC" }
  };
  const FALLBACK_PALETTE = [
    { main: "#6875EE", soft: "#EEF0FE", dark: "#4A55C7" },
    { main: "#178F6E", soft: "#E6F6F0", dark: "#0E7358" },
    { main: "#8B66D9", soft: "#F2ECFD", dark: "#6244AC" },
    { main: "#D9772B", soft: "#FDF0E4", dark: "#A8571A" }
  ];
  const DELAYED_TYPES = {
    unknown_freshness: "Freshness unknown",
    outside_expected_bounds: "Bounds check",
    duplicates_removed: "Duplicates removed",
    records_quarantined: "Rows quarantined",
    duplicate_conflicts: "Duplicate conflicts",
    source_failed: "Source failed"
  };
  const MAP_W = 800;
  const MAP_H = 470;
  const MAP_PAD = 30;

  const state = {
    overview: null,
    quality: null,
    map: null,
    mapLookup: new Map(),
    lineDatasets: new Set(),
    layers: {},
    mapView: { zoom: 1, cx: MAP_W / 2, cy: MAP_H / 2 },
    mapDrag: null,
    tab: "overview",
    filters: { q: "", dataset_id: "", department_id: "" },
    page: 0,
    pageSize: 25,
    records: null,
    recordsSeq: 0,
    explorerLoaded: false,
    explorerDirty: false,
    searchTimer: null,
    drawerSeq: 0,
    drawerRecord: null,
    lastFocused: null,
    toastTimer: null
  };

  function deptStyle(departmentId) {
    if (DEPT_STYLES[departmentId]) return DEPT_STYLES[departmentId];
    let hash = 0;
    for (const ch of String(departmentId || "")) hash = (hash * 31 + ch.charCodeAt(0)) % 997;
    return FALLBACK_PALETTE[hash % FALLBACK_PALETTE.length];
  }

  function completeColor(pct) {
    if (num(pct) >= 80) return "#179B78";
    if (num(pct) >= 50) return "#E39A25";
    return "#DF6A62";
  }

  function safeUrl(value) {
    try {
      const url = new URL(String(value), window.location.origin);
      if (url.protocol === "http:" || url.protocol === "https:") return url.href;
    } catch (_) { /* ignore invalid URL */ }
    return "#";
  }

  async function fetchJSON(url) {
    let response;
    try {
      response = await fetch(url, { headers: { Accept: "application/json" } });
    } catch (_) {
      throw new Error("The API could not be reached. Make sure the server is running.");
    }
    if (!response.ok) {
      let detail = "";
      try {
        const payload = await response.json();
        detail = payload && payload.detail ? payload.detail : "";
      } catch (_) { /* non-JSON error */ }
      const error = new Error(detail || ("Request failed with HTTP " + response.status));
      error.status = response.status;
      throw error;
    }
    return response.json();
  }

  function formatDateTime(value) {
    if (!value) return "Not available";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    return new Intl.DateTimeFormat("en-GB", {
      day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
      timeZone: "UTC", timeZoneName: "short"
    }).format(date);
  }

  function formatSourceDate(value) {
    if (!value) return "Not supplied";
    const date = new Date(value + "T00:00:00Z");
    if (Number.isNaN(date.getTime())) return String(value);
    return new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" }).format(date);
  }

  function datasetFor(datasetId) {
    if (!state.overview) return null;
    return state.overview.datasets.find((item) => item.dataset_id === datasetId) || null;
  }

  function departmentFor(departmentId) {
    if (!state.overview) return null;
    return state.overview.departments.find((item) => item.department_id === departmentId) || null;
  }

  function deptName(departmentId) {
    const dept = departmentFor(departmentId);
    return dept ? dept.name : departmentId;
  }

  function deptShort(departmentId) {
    const dept = departmentFor(departmentId);
    return dept ? (dept.short_name || dept.name) : departmentId;
  }

  function deptAbbr(departmentId) {
    const dept = departmentFor(departmentId);
    if (!dept) return "DP";
    const short = String(dept.short_name || dept.name || "").trim();
    if (short.length <= 3) return short.toUpperCase();
    const words = String(dept.name || short).split(/\s+/).filter(Boolean);
    if (words.length >= 2 && words[0].toLowerCase() === "public" && words[1].toLowerCase() === "works") return "PWD";
    return (words.length >= 2 ? words[0][0] + words[1][0] : short.slice(0, 2)).toUpperCase();
  }

  function datasetTitle(datasetId) {
    const dataset = datasetFor(datasetId);
    return dataset ? dataset.title : datasetId;
  }

  function displayRecordName(record) {
    if (record.name) return record.name;
    const category = record.category ? titleCase(record.category) : "";
    if (String(record.dataset_id).indexOf("road") !== -1) {
      return category ? "Unnamed road \u00b7 " + category : "Unnamed road";
    }
    return category ? "Unnamed " + category.toLowerCase() : "Unnamed record";
  }

  function showToast(message) {
    const toast = $("#toast");
    toast.textContent = message;
    toast.classList.remove("hidden");
    window.clearTimeout(state.toastTimer);
    state.toastTimer = window.setTimeout(() => toast.classList.add("hidden"), 2600);
  }

  // ------------------------------------------------------------------ boot
  async function init() {
    hydrateStaticIcons();
    wireStaticEvents();
    try {
      const [overview, quality] = await Promise.all([fetchJSON("/api/overview"), fetchJSON("/api/quality")]);
      let map = null;
      try {
        map = await fetchJSON("/api/map");
      } catch (error) {
        map = { location: { location_id: "", name: "Pilot location", district: "", state: "", mandal: "" },
          bbox: [77.232, 15.586, 77.312, 15.666], count: 0, outside_expected_bounds: 0, records: [] };
      }
      state.overview = overview;
      state.quality = quality;
      state.map = map;
      prepareDerivedState();
      renderAll();
      $("#loading").classList.add("hidden");
      $("#content").classList.remove("hidden");
      const initialTab = TAB_IDS.indexOf(window.location.hash.slice(1)) !== -1 ? window.location.hash.slice(1) : "overview";
      switchTab(initialTab, { updateHash: false });
      if (initialTab === "explorer") loadRecordsIfNeeded();
    } catch (error) {
      $("#loading").classList.add("hidden");
      $("#fatal-message").textContent = error.message || "The API could not load the built database.";
      $("#fatal").classList.remove("hidden");
    }
  }

  function hydrateStaticIcons() {
    $$("[data-icon]").forEach((element) => {
      element.innerHTML = icon(element.getAttribute("data-icon"));
    });
  }

  function prepareDerivedState() {
    state.mapLookup = new Map();
    state.lineDatasets = new Set();
    state.layers = {};
    (state.map.records || []).forEach((record) => {
      state.mapLookup.set(record.record_id, record);
      if (record.geometry && record.geometry.type === "LineString") state.lineDatasets.add(record.dataset_id);
    });
    state.overview.datasets.forEach((dataset) => { state.layers[dataset.dataset_id] = true; });
  }

  function renderAll() {
    renderPilotBanner();
    renderHero();
    renderKpis();
    renderMapCard();
    renderDepartmentCards();
    renderFunnel();
    renderEndpoints();
    renderQuality();
    populateSelects();
    syncExplorerControls();
    renderFooter();
  }

  // ------------------------------------------------------------------ hero
  function renderPilotBanner() {
    const k = state.overview.kpis;
    const datasets = state.overview.datasets;
    const loc = state.map && state.map.location ? state.map.location : null;
    const allOsm = datasets.length > 0 && datasets.every((dataset) => /openstreetmap/i.test(dataset.source_name || ""));
    let body;
    if (allOsm) {
      const place = loc && loc.name ? [loc.name, loc.district, loc.state].filter(Boolean).join(", ") : "Adoni, Kurnool district, Andhra Pradesh";
      body = "<strong>Pilot data note:</strong> The supplied " + esc(place) + " archive is an OpenStreetMap sample (ODbL 1.0), not official government data. It carries no source update date, so freshness is unknown. Department and location IDs are reviewed dataset-level mappings. " +
        (k.outside_expected_bounds ? fmtInt(k.outside_expected_bounds) + " road records fall outside the registered bounds and are flagged." : "All records fall inside the registered bounds.");
    } else {
      body = "<strong>Provenance note:</strong> Records come from the configured sources listed under Datasets &amp; quality. Verify each source's license, update cycle and mapping decisions before publishing decisions based on this pilot.";
    }
    $("#pilot-banner").innerHTML = '<span class="banner-icon">' + icon("info") + "</span><div>" + body + "</div>";
  }

  function renderHero() {
    const k = state.overview.kpis;
    const steps = [
      { title: "Collect", copy: fmtInt(k.raw_records || 0) + " raw rows from " + fmtInt(k.datasets_total) + " configured source" + (k.datasets_total === 1 ? "" : "s") + " (files and REST API)." },
      { title: "Clean", copy: fmtInt(k.duplicates_removed || 0) + " duplicate rows removed \u00b7 " + fmtInt(k.rejected_records || 0) + " incomplete or invalid rows quarantined." },
      { title: "Standardise", copy: fmtInt(k.fields_tracked || 0) + " fields tracked \u00b7 dates to ISO, names and categories cleaned, units preserved as supplied." },
      { title: "Link", copy: fmtInt(k.departments) + " department" + (k.departments === 1 ? "" : "s") + " and " + fmtInt(k.locations) + " location" + (k.locations === 1 ? "" : "s") + " joined through reviewed IDs." },
      { title: "Serve", copy: fmtInt(k.records) + " clean records published to SQLite, REST API, CSV, JSON and GeoJSON." }
    ];
    $("#hero-pipeline").innerHTML = steps.map((step) => (
      '<li class="pipeline-step"><span class="step-check">' + icon("check") + '</span><span class="step-copy"><strong>' +
      esc(step.title) + "</strong><span>" + esc(step.copy) + "</span></span></li>"
    )).join("");
    const livePill = $(".live-pill");
    if (livePill) {
      const failed = num(k.datasets_failed) + num(k.datasets_ready) === 0 ? 1 : num(k.datasets_failed);
      livePill.innerHTML = "<span></span> " + (failed ? "Review" : "Ready");
    }
    $("#hero-run-id").textContent = "Run " + state.overview.run.run_id + " \u00b7 finished " + formatDateTime(state.overview.run.finished_at);
  }

  // ------------------------------------------------------------------ KPIs
  function renderKpis() {
    const k = state.overview.kpis;
    const cards = [
      {
        label: "Integrated records", value: fmtInt(k.records), icon: "database", accent: "#00A8C8", soft: "#E6F7FB", dark: "#08748D",
        sub: fmtInt(k.datasets_ready) + " of " + fmtInt(k.datasets_total) + " datasets ready for use",
        foot: "<b>" + fmtInt(k.duplicates_removed) + "</b> duplicate rows removed across all sources", meter: 100
      },
      {
        label: "Departments linked", value: fmtInt(k.departments), icon: "building", accent: "#6875EE", soft: "#EEF0FE", dark: "#4A55C7",
        sub: fmtInt(k.datasets_total) + " datasets joined to " + fmtInt(k.locations) + " pilot location" + (k.locations === 1 ? "" : "s"),
        foot: "<b>100%</b> of clean records carry a reviewed department and location ID", meter: null
      },
      {
        label: "Mean field completeness", value: num(k.mean_completeness_pct).toFixed(1) + "<small>%</small>", icon: "layers", accent: "#E39A25", soft: "#FFF5E2", dark: "#98610A",
        sub: "Weighted mean across " + fmtInt(k.fields_tracked) + " tracked fields and " + fmtInt(k.records) + " records",
        foot: "<b>" + fmtInt(k.missing_source_dates) + "</b> dataset" + (k.missing_source_dates === 1 ? "" : "s") + " without a source update date", meter: clamp(num(k.mean_completeness_pct), 0, 100)
      },
      {
        label: "Records flagged for review", value: fmtInt(k.outside_expected_bounds), icon: "alert", accent: "#DF5B55", soft: "#FDEEED", dark: "#B03C37",
        sub: "Fall outside the registered location bounds and are flagged, not deleted",
        foot: "<b>" + fmtInt(k.rejected_records) + "</b> quarantined \u00b7 <b>" + fmtInt(k.duplicates_removed) + "</b> duplicates removed", meter: null
      }
    ];
    $("#kpi-grid").innerHTML = cards.map((card) => (
      '<article class="kpi-card" style="--accent:' + card.accent + ";--accent-soft:" + card.soft + ";--accent-dark:" + card.dark + '">' +
        '<div class="kpi-top"><span class="kpi-label">' + esc(card.label) + '</span><span class="kpi-icon">' + icon(card.icon) + "</span></div>" +
        '<div class="kpi-value">' + card.value + "</div>" +
        '<div class="kpi-sub">' + esc(card.sub) + "</div>" +
        (card.meter !== null ? '<div class="kpi-meter"><span style="width:' + clamp(card.meter, 0, 100) + '%"></span></div>' : "") +
        '<div class="kpi-foot">' + card.foot + "</div>" +
      "</article>"
    )).join("");
  }

  // ------------------------------------------------------------------ map
  function renderMapCard() {
    const data = state.map;
    const loc = data.location || {};
    const place = loc.name || "Pilot location";
    const region = [loc.district, loc.state].filter(Boolean).join(", ");
    $("#map-title").textContent = place + " at a glance";
    $("#map-sub").textContent = "Every dot and line is one integrated record" + (region ? " in " + place + ", " + region : "") + ". Click any feature to inspect its source record.";

    const layers = state.overview.datasets.map((dataset) => {
      const style = deptStyle(dataset.department_id);
      return '<label class="layer-pill" style="--layer-color:' + style.main + '">' +
        '<input type="checkbox" data-layer="' + esc(dataset.dataset_id) + '" checked>' +
        '<span class="layer-check">' + icon("check") + "</span>" +
        '<span class="layer-swatch"></span>' +
        "<span>" + esc(dataset.title) + ' <span class="layer-count">' + fmtInt(dataset.clean_count) + "</span></span></label>";
    }).join("");
    $("#map-layers").innerHTML = layers;
    $$("#map-layers input[data-layer]").forEach((input) => {
      input.addEventListener("change", () => {
        state.layers[input.getAttribute("data-layer")] = input.checked;
        input.closest(".layer-pill").classList.toggle("is-off", !input.checked);
        renderPilotMap();
      });
    });

    const legendItems = state.overview.datasets.map((dataset) => {
      const style = deptStyle(dataset.department_id);
      const isLine = state.lineDatasets.has(dataset.dataset_id);
      return '<span class="legend-item"><span class="legend-swatch' + (isLine ? " is-line" : "") + '" style="background:' + style.main + '"></span>' +
        esc(dataset.title) + "</span>";
    }).join("");
    $("#map-legend").innerHTML = legendItems;

    const bbox = data.bbox || [0, 0, 1, 1];
    $("#map-bounds").textContent = num(bbox[1]).toFixed(3) + "\u00b0\u2013" + num(bbox[3]).toFixed(3) + "\u00b0N \u00b7 " +
      num(bbox[0]).toFixed(3) + "\u00b0\u2013" + num(bbox[2]).toFixed(3) + "\u00b0E";
    const outside = num(data.outside_expected_bounds);
    $("#map-note").textContent = fmtInt(data.count) + " plottable records. " +
      (outside ? fmtInt(outside) + " record" + (outside === 1 ? " is" : "s are") + " flagged outside the registered bounding box and clipped from this view; full geometry is kept in exports." : "All records fall inside the registered bounding box.");
    renderPilotMap();
  }

  function applyMapView() {
    const svg = $("#pilot-map");
    if (!svg) return;
    const view = state.mapView;
    const width = MAP_W / view.zoom;
    const height = MAP_H / view.zoom;
    svg.setAttribute("viewBox", [view.cx - width / 2, view.cy - height / 2, width, height].map((v) => v.toFixed(2)).join(" "));
  }

  function clampMapView() {
    const view = state.mapView;
    const halfW = MAP_W / (2 * view.zoom);
    const halfH = MAP_H / (2 * view.zoom);
    view.cx = clamp(view.cx, halfW, MAP_W - halfW);
    view.cy = clamp(view.cy, halfH, MAP_H - halfH);
  }

  function zoomMap(factor) {
    const view = state.mapView;
    const next = clamp(view.zoom * factor, 1, 8);
    if (next === 1) { view.cx = MAP_W / 2; view.cy = MAP_H / 2; }
    view.zoom = next;
    clampMapView();
    applyMapView();
  }

  function renderPilotMap() {
    const svg = $("#pilot-map");
    const data = state.map;
    if (!svg || !data) return;
    const records = data.records || [];
    if (!records.length) {
      svg.innerHTML = "";
      $("#map-empty").classList.remove("hidden");
      return;
    }
    $("#map-empty").classList.add("hidden");
    const bbox = data.bbox;
    const west = num(bbox[0]), south = num(bbox[1]), east = num(bbox[2]), north = num(bbox[3]);
    const spanX = Math.max(east - west, 1e-9);
    const spanY = Math.max(north - south, 1e-9);
    const px = (lon) => MAP_PAD + ((lon - west) / spanX) * (MAP_W - 2 * MAP_PAD);
    const py = (lat) => MAP_PAD + ((north - lat) / spanY) * (MAP_H - 2 * MAP_PAD);

    const parts = [];
    parts.push('<defs><clipPath id="pilot-clip"><rect x="' + MAP_PAD + '" y="' + MAP_PAD + '" width="' + (MAP_W - 2 * MAP_PAD) + '" height="' + (MAP_H - 2 * MAP_PAD) + '" rx="12"/></clipPath></defs>');
    parts.push('<rect x="0" y="0" width="' + MAP_W + '" height="' + MAP_H + '" fill="#edf5f9"/>');
    for (let i = 0; i <= 6; i += 1) {
      const x = MAP_PAD + ((MAP_W - 2 * MAP_PAD) * i) / 6;
      parts.push('<line class="map-grid-line" x1="' + x.toFixed(1) + '" y1="' + MAP_PAD + '" x2="' + x.toFixed(1) + '" y2="' + (MAP_H - MAP_PAD) + '"/>');
    }
    for (let j = 0; j <= 4; j += 1) {
      const y = MAP_PAD + ((MAP_H - 2 * MAP_PAD) * j) / 4;
      parts.push('<line class="map-grid-line" x1="' + MAP_PAD + '" y1="' + y.toFixed(1) + '" x2="' + (MAP_W - MAP_PAD) + '" y2="' + y.toFixed(1) + '"/>');
    }

    parts.push('<g clip-path="url(#pilot-clip)">');
    const lines = [];
    const points = [];
    records.forEach((record) => {
      if (state.layers[record.dataset_id] === false) return;
      const style = deptStyle(record.department_id);
      const geometry = record.geometry;
      if (geometry && geometry.type === "LineString" && Array.isArray(geometry.coordinates) && geometry.coordinates.length >= 2) {
        const coords = geometry.coordinates.filter((pair) => Array.isArray(pair) && pair.length >= 2 && Number.isFinite(Number(pair[0])) && Number.isFinite(Number(pair[1])));
        if (coords.length < 2) return;
        const pts = coords.map((pair) => px(Number(pair[0])).toFixed(1) + "," + py(Number(pair[1])).toFixed(1)).join(" ");
        lines.push('<polyline class="map-road" points="' + pts + '" data-record-id="' + esc(record.record_id) + '"/>');
        return;
      }
      const lat = Number(record.latitude), lon = Number(record.longitude);
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
      if (lon < west || lon > east || lat < south || lat > north) return;
      points.push('<circle class="map-point' + (record.outside_expected_bounds ? " map-outside" : "") + '" cx="' + px(lon).toFixed(1) + '" cy="' + py(lat).toFixed(1) +
        '" r="' + (record.geometry && record.geometry.type === "LineString" ? 2.6 : 4.4) + '" fill="' + style.main + '" data-record-id="' + esc(record.record_id) + '"/>');
    });
    parts.push(lines.join(""));
    parts.push(points.join(""));
    parts.push("</g>");
    parts.push('<rect class="map-frame" x="' + MAP_PAD + '" y="' + MAP_PAD + '" width="' + (MAP_W - 2 * MAP_PAD) + '" height="' + (MAP_H - 2 * MAP_PAD) + '" rx="12"/>');
    svg.innerHTML = parts.join("");
    applyMapView();
  }

  function showMapTooltip(event) {
    const tooltip = $("#map-tooltip");
    const wrap = $("#map-wrap");
    const target = event.target && event.target.closest ? event.target.closest("[data-record-id]") : null;
    if (!target || state.mapDrag) { tooltip.classList.add("hidden"); return; }
    const record = state.mapLookup.get(target.getAttribute("data-record-id"));
    if (!record) { tooltip.classList.add("hidden"); return; }
    const style = deptStyle(record.department_id);
    tooltip.innerHTML = "<strong>" + esc(displayRecordName(record)) + "</strong><span>" + esc(deptShort(record.department_id)) + " \u00b7 " +
      esc(titleCase(record.category)) + " \u00b7 " + pctText(record.completeness_pct) + " complete</span>";
    const rect = wrap.getBoundingClientRect();
    const left = clamp(event.clientX - rect.left, 118, Math.max(118, rect.width - 118));
    const top = Math.max(62, event.clientY - rect.top);
    tooltip.style.left = left + "px";
    tooltip.style.top = top + "px";
    tooltip.classList.remove("hidden");
  }

  function wireMapEvents() {
    const svg = $("#pilot-map");
    if (!svg) return;
    svg.addEventListener("pointerdown", (event) => {
      if (event.button !== undefined && event.button !== 0) return;
      const target = event.target && event.target.closest ? event.target.closest("[data-record-id]") : null;
      state.mapDrag = {
        x: event.clientX, y: event.clientY, cx: state.mapView.cx, cy: state.mapView.cy,
        moved: false, id: target ? target.getAttribute("data-record-id") : null
      };
      try { svg.setPointerCapture(event.pointerId); } catch (_) { /* ignore */ }
      if (!target) svg.classList.add("is-dragging");
      $("#map-tooltip").classList.add("hidden");
    });
    svg.addEventListener("pointermove", (event) => {
      const drag = state.mapDrag;
      if (!drag) { showMapTooltip(event); return; }
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (Math.hypot(dx, dy) > 4) drag.moved = true;
      if (!drag.moved) return;
      svg.classList.add("is-dragging");
      const rect = svg.getBoundingClientRect();
      const unitsX = (MAP_W / state.mapView.zoom) / Math.max(rect.width, 1);
      const unitsY = (MAP_H / state.mapView.zoom) / Math.max(rect.height, 1);
      state.mapView.cx = drag.cx - dx * unitsX;
      state.mapView.cy = drag.cy - dy * unitsY;
      clampMapView();
      applyMapView();
    });
    const endDrag = (event) => {
      const drag = state.mapDrag;
      state.mapDrag = null;
      svg.classList.remove("is-dragging");
      if (!drag) return;
      try { svg.releasePointerCapture(event.pointerId); } catch (_) { /* ignore */ }
      if (!drag.moved && drag.id) openDrawer(drag.id);
    };
    svg.addEventListener("pointerup", endDrag);
    svg.addEventListener("pointercancel", () => { state.mapDrag = null; svg.classList.remove("is-dragging"); });
    svg.addEventListener("pointerleave", () => $("#map-tooltip").classList.add("hidden"));
  }

  // ------------------------------------------------------------------ departments / funnel / endpoints
  function renderDepartmentCards() {
    const departments = state.overview.departments || [];
    const datasets = state.overview.datasets || [];
    $("#dept-count-chip").textContent = fmtInt(departments.length) + " linked";
    $("#dept-list").innerHTML = departments.map((dept) => {
      const style = deptStyle(dept.department_id);
      const own = datasets.filter((dataset) => dataset.department_id === dept.department_id && dataset.clean_count > 0);
      const completeness = own.length
        ? own.reduce((sum, dataset) => sum + num(dataset.completeness_pct) * num(dataset.clean_count), 0) / Math.max(own.reduce((sum, dataset) => sum + num(dataset.clean_count), 0), 1)
        : 0;
      return '<button class="dept-row" type="button" data-dept="' + esc(dept.department_id) + '" aria-label="Explore ' + esc(dept.name) + ' records">' +
        '<span class="dept-badge" style="background:' + style.soft + ";color:" + style.dark + '">' + esc(deptAbbr(dept.department_id)) + "</span>" +
        '<span class="dept-main"><span class="dept-name">' + esc(dept.name) + "</span>" +
        '<span class="dept-meta">' + fmtInt(own.length) + " dataset" + (own.length === 1 ? "" : "s") + " \u00b7 " + pctText(completeness) + " complete</span>" +
        '<span class="dept-bar"><span style="width:' + clamp(completeness, 0, 100).toFixed(1) + "%;background:" + style.main + '"></span></span></span>' +
        '<span class="dept-right"><span class="dept-count">' + fmtInt(dept.record_count) + '</span><span class="dept-pct">records</span></span></button>';
    }).join("") || '<p class="micro-note">No departments have linked records yet.</p>';
    $$("#dept-list .dept-row").forEach((button) => {
      button.addEventListener("click", () => openExplorerWith({ department_id: button.getAttribute("data-dept") }));
    });
  }

  function renderFunnel() {
    const k = state.overview.kpis;
    const steps = [
      { icon: "database", label: "Collect", detail: "Configured files and REST API", value: fmtInt(k.raw_records || 0), unit: "raw rows" },
      { icon: "layers", label: "De-duplicate", detail: "Source record ID key; most complete row wins", value: fmtInt(k.duplicates_removed || 0), unit: "removed" },
      { icon: "alert", label: "Validate & quarantine", detail: "Required fields, coordinate ranges, date parsing", value: fmtInt(k.rejected_records || 0), unit: "rejected", warn: num(k.rejected_records) > 0 },
      { icon: "check", label: "Standardise", detail: "ISO dates, canonical categories, reviewed IDs", value: fmtInt(k.fields_tracked || 0), unit: "fields" },
      { icon: "database", label: "Link & serve", detail: "SQLite + REST API + CSV + JSON + GeoJSON", value: fmtInt(k.records), unit: "clean records" }
    ];
    $("#run-funnel").innerHTML = steps.map((step) => (
      '<div class="funnel-step"><span class="funnel-dot' + (step.warn ? " is-warn" : "") + '">' + icon(step.icon) + "</span>" +
      '<span class="funnel-label"><strong>' + esc(step.label) + "</strong><span>" + esc(step.detail) + "</span></span>" +
      '<span class="funnel-value">' + step.value + "<small>" + esc(step.unit) + "</small></span></div>"
    )).join("");
  }

  function renderEndpoints() {
    const locationId = state.map && state.map.location ? state.map.location.location_id : "LOC-AP-KUR-ADONI";
    const endpoints = [
      { path: "/api/locations/" + locationId + "/profile", label: "Joined location profile" },
      { path: "/api/departments/DEP-HLT", label: "Department datasets and categories" },
      { path: "/api/records?department_id=DEP-EDU&limit=25", label: "Filtered, paginated records" },
      { path: "/api/quality", label: "Field gaps, alerts and freshness" }
    ];
    $("#endpoint-list").innerHTML = endpoints.map((endpoint) => (
      '<a class="endpoint-row" href="' + esc(endpoint.path) + '" target="_blank" rel="noopener">' +
      '<span class="method-chip">GET</span><span class="endpoint-copy"><code>' + esc(endpoint.path) + "</code><span>" + esc(endpoint.label) + "</span></span>" +
      '<span class="endpoint-arrow">' + icon("arrow") + "</span></a>"
    )).join("");
  }

  // ------------------------------------------------------------------ quality
  function renderQuality() {
    const quality = state.quality;
    const summary = quality.summary || {};
    const tiles = [
      { label: "Fields \u2265 80% filled", value: summary.fields_complete || 0, color: "#179B78", soft: "#E6F6F0", icon: "shield" },
      { label: "Fields 50\u201379% filled", value: summary.fields_partial || 0, color: "#E39A25", soft: "#FFF5E2", icon: "layers" },
      { label: "Fields below 50% filled", value: summary.fields_sparse || 0, color: "#DF5B55", soft: "#FDEEED", icon: "alert" },
      { label: "Quarantined rows", value: summary.quarantined_records || 0, color: "#0B1F3A", soft: "#E9EFF5", icon: "table" }
    ];
    $("#quality-summary").innerHTML = tiles.map((tile) => (
      '<div class="qs-tile"><span class="qs-icon" style="background:' + tile.soft + ";color:" + tile.color + '">' + icon(tile.icon) + "</span>" +
      "<div><strong>" + fmtInt(tile.value) + "</strong><span>" + esc(tile.label) + "</span></div></div>"
    )).join("");

    // alerts
    const alerts = quality.alerts || [];
    $("#alerts-count").textContent = fmtInt(alerts.length) + " open";
    $("#quality-alerts").innerHTML = alerts.length ? alerts.map((alert) => {
      const title = alert.dataset_id ? datasetTitle(alert.dataset_id) : "Pipeline";
      const typeLabel = DELAYED_TYPES[alert.type] || titleCase(alert.type);
      const dotClass = alert.severity === "info" ? "info" : alert.severity === "high" ? "high" : "";
      return '<div class="alert-item"><span class="alert-dot ' + dotClass + '"></span><div class="alert-copy"><strong>' + esc(title) + " \u00b7 " + esc(typeLabel) +
        "</strong><span>" + esc(alert.message) + "</span></div></div>";
    }).join("") : emptyState("No open quality alerts", "Every dataset has a source date and no rows were quarantined or flagged.");

    // weakest fields
    const gaps = (quality.top_gaps || []).slice(0, 8);
    $("#weakest-fields").innerHTML = gaps.length ? gaps.map((gap) => (
      '<div class="weak-row"><div class="weak-main"><div class="weak-name"><code>' + esc(gap.field) + "</code><small>" + esc(gap.dataset_title) + "</small></div>" +
      '<div class="weak-track"><span style="width:' + clamp(num(gap.pct), 0, 100).toFixed(1) + '%"></span></div></div>' +
      '<div class="weak-pct">' + pctText(gap.pct) + "</div></div>"
    )).join("") : emptyState("No field gaps", "Every tracked field is at least 80% filled.");
    const weakCard = $("#weakest-fields").closest(".gaps-card");
    if (weakCard && gaps.length) {
      const note = document.createElement("p");
      note.className = "micro-note";
      note.textContent = "Showing " + gaps.length + " of " + fmtInt(summary.gaps_below_80_pct || 0) + " fields below 80%.";
      weakCard.appendChild(note);
    }

    // dataset cards
    $("#quality-datasets").innerHTML = (quality.datasets || []).map(renderQualityDataset).join("");

    // rejected rows
    const rejected = quality.rejected_sample || [];
    const totalRejected = num(summary.quarantined_records);
    if (!rejected.length) {
      $("#rejected-content").innerHTML = emptyState("No rows were quarantined in this build",
        "All " + fmtInt(state.overview.kpis.raw_records || 0) + " raw rows passed required-field validation. Duplicate checks still ran on every source.");
    } else {
      const rows = rejected.map((row) => (
        "<tr><td><code>" + esc(row.dataset_id) + "</code></td><td>" + esc(row.row_number) + "</td><td>" +
        (row.reasons || []).map((reason) => '<span class="badge badge-coral">' + esc(reason) + "</span>").join(" ") +
        '</td><td><code class="rec-mono">' + esc(JSON.stringify(row.raw).slice(0, 180)) + (JSON.stringify(row.raw).length > 180 ? "\u2026" : "") + "</code></td></tr>"
      )).join("");
      $("#rejected-content").innerHTML = '<div class="table-wrap"><table class="rejected-table"><thead><tr><th>Dataset</th><th>Row</th><th>Reasons</th><th>Raw payload (excerpt)</th></tr></thead><tbody>' + rows + "</tbody></table></div>" +
        (totalRejected > rejected.length ? '<p class="micro-note" style="margin-top:10px">Showing ' + rejected.length + " of " + fmtInt(totalRejected) + " quarantined rows. Use the Rejected JSON endpoint for the full review queue.</p>" : "");
    }
  }

  function renderQualityDataset(dataset) {
    const k = state.overview.kpis;
    const completeness = clamp(num(dataset.completeness_pct), 0, 100);
    const gaugeColor = completeColor(completeness);
    const style = deptStyle(dataset.department_id);
    const quality = dataset.quality || {};
    const freshness = quality.freshness || {};
    const statusBadge = dataset.status === "ready"
      ? '<span class="badge badge-green">' + icon("check") + " Ready</span>"
      : '<span class="badge badge-coral">' + icon("alert") + " " + esc(titleCase(dataset.status)) + "</span>";
    const freshStatus = dataset.freshness_status || "unknown";
    const freshBadge = freshStatus === "fresh"
      ? '<span class="badge badge-green">' + icon("calendar") + " Fresh</span>"
      : freshStatus === "overdue"
        ? '<span class="badge badge-coral">' + icon("alert") + " Overdue</span>"
        : '<span class="badge badge-amber">' + icon("calendar") + " Freshness unknown</span>";
    const formatLabel = dataset.source_format === "geojson" ? "GeoJSON" : dataset.source_format === "data.gov.in API" ? "data.gov.in API" : String(dataset.source_format || "").toUpperCase();
    const cycle = dataset.update_frequency_days ? "Update cycle: every " + fmtInt(dataset.update_frequency_days) + " days" : "No update cycle configured";
    const sourceUrl = safeUrl(dataset.source_url);
    const sourceBlock = sourceUrl !== "#"
      ? '<a href="' + esc(sourceUrl) + '" target="_blank" rel="noopener">' + esc(dataset.source_name || "Source") + "</a>"
      : esc(dataset.source_name || "Source");
    const warnings = (dataset.warnings || []).map((warning) => {
      const info = /LineString features/i.test(warning);
      return '<div class="qc-warning' + (info ? " is-info" : "") + '">' + icon(info ? "info" : "alert") + "<span>" + esc(warning) + "</span></div>";
    }).join("");
    const fields = dataset.fields || [];
    const fieldRows = fields.map((field) => {
      const pct = clamp(num(field.pct), 0, 100);
      const status = field.status || "sparse";
      const barClass = status === "complete" ? "bar-green" : status === "partial" ? "bar-amber" : "bar-coral";
      const flags = (field.required ? '<span class="field-flag is-req">Required</span>' : "") + (field.recommended ? '<span class="field-flag">Recommended</span>' : "");
      return '<div class="field-row"><div class="field-name">' + esc(field.field) + flags + '</div><div class="field-track"><span class="' + barClass + '" style="width:' + pct.toFixed(1) + '%"></span></div>' +
        '<div class="field-pct">' + pctText(field.pct) + '</div><div class="field-count">' + fmtInt(field.filled) + " / " + fmtInt(field.total) + "</div>" +
        '<div class="field-status"><span class="field-pill ' + status + '">' + esc(status) + "</span></div></div>";
    }).join("");
    const missingName = num(quality.name_missing);
    const footNote = missingName
      ? fmtInt(missingName) + " record" + (missingName === 1 ? "" : "s") + " have no name in the source (recommended field)"
      : "Required fields are complete for every clean record";
    return '<article class="quality-card">' +
      '<div class="qc-head"><div><div class="qc-title-row"><h3>' + esc(dataset.title) + "</h3>" + statusBadge + freshBadge + '<span class="badge badge-navy">' + esc(formatLabel) + '</span></div>' +
      '<div class="qc-title-row"><span class="qc-id">' + esc(dataset.dataset_id) + "</span>" +
      '<span class="badge" style="background:' + style.soft + ";color:" + style.dark + '">' + esc(deptShort(dataset.department_id)) + " \u00b7 " + esc(dataset.department_id) + "</span></div>" +
      '<p class="qc-desc">' + esc(dataset.description || "") + "</p></div>" +
      '<div class="gauge" style="--pct:' + completeness.toFixed(1) + ";--gauge-color:" + gaugeColor + '"><div class="gauge-copy"><strong>' + pctRound(completeness) + "</strong><span>complete</span></div></div></div>" +
      '<div class="qc-meta">' +
        '<div class="meta-cell"><small>Source</small><strong>' + sourceBlock + "</strong><span>" + esc(dataset.license || "License not specified") + "</span></div>" +
        '<div class="meta-cell"><small>Source date</small><strong>' + esc(formatSourceDate(dataset.source_updated_at)) + "</strong><span>" + esc(freshness.label || "Freshness unknown") + "</span></div>" +
        '<div class="meta-cell"><small>Row accounting</small><strong>' + fmtInt(dataset.clean_count) + " clean / " + fmtInt(dataset.raw_count) + " raw</strong><span>" + fmtInt(dataset.duplicates_removed) + " duplicates \u00b7 " + fmtInt(dataset.rejected_count) + " quarantined</span></div>" +
        '<div class="meta-cell"><small>Schema</small><strong>' + fmtInt(dataset.field_count) + " tracked fields</strong><span>" + esc(cycle) + "</span></div>" +
      "</div>" +
      (dataset.error ? '<div class="qc-error">' + icon("alert") + "<span><strong>Source error:</strong> " + esc(dataset.error) + "</span></div>" : "") +
      (warnings ? '<div class="qc-warnings">' + warnings + "</div>" : "") +
      '<div class="qc-fields-head"><h4>Field completeness</h4><div class="field-legend"><span>Complete \u2265 80%</span><span>Partial 50\u201379%</span><span>Sparse &lt; 50%</span></div></div>' +
      '<div class="field-list">' + (fieldRows || '<p class="micro-note">No fields were tracked for this dataset.</p>') + "</div>" +
      '<div class="qc-foot"><a class="btn btn-outline btn-sm" href="/api/datasets/' + esc(dataset.dataset_id) + '" target="_blank" rel="noopener">' + icon("code") + " Dataset JSON</a>" +
      '<a class="btn btn-outline btn-sm" href="/api/export/records.csv?dataset_id=' + encodeURIComponent(dataset.dataset_id) + '">' + icon("download") + " CSV</a>" +
      (dataset.source_format === "geojson" ? '<a class="btn btn-outline btn-sm" href="/api/export/geojson/' + encodeURIComponent(dataset.dataset_id) + '.geojson" target="_blank" rel="noopener">' + icon("map") + " GeoJSON</a>" : "") +
      '<span class="micro-note">' + esc(footNote) + "</span></div></article>";
  }

  function emptyState(title, copy) {
    return '<div class="empty-state"><span class="empty-icon">' + icon("check") + "</span><div><strong>" + esc(title) + "</strong><span>" + esc(copy) + "</span></div></div>";
  }

  // ------------------------------------------------------------------ explorer
  function populateSelects() {
    const datasetSelect = $("#filter-dataset");
    const departmentSelect = $("#filter-department");
    datasetSelect.innerHTML = '<option value="">All datasets (' + fmtInt(state.overview.kpis.datasets_total) + ")</option>" +
      state.overview.datasets.map((dataset) => '<option value="' + esc(dataset.dataset_id) + '">' + esc(dataset.title) + " (" + fmtInt(dataset.clean_count) + ")</option>").join("");
    departmentSelect.innerHTML = '<option value="">All departments (' + fmtInt(state.overview.departments.length) + ")</option>" +
      state.overview.departments.map((dept) => '<option value="' + esc(dept.department_id) + '">' + esc(dept.name) + " (" + fmtInt(dept.record_count) + ")</option>").join("");
  }

  function syncExplorerControls() {
    $("#filter-dataset").value = state.filters.dataset_id || "";
    $("#filter-department").value = state.filters.department_id || "";
    const search = $("#record-search");
    if (search.value !== state.filters.q) search.value = state.filters.q || "";
  }

  function filterParams(includePaging) {
    const params = new URLSearchParams();
    if (state.filters.q) params.set("q", state.filters.q);
    if (state.filters.dataset_id) params.set("dataset_id", state.filters.dataset_id);
    if (state.filters.department_id) params.set("department_id", state.filters.department_id);
    if (includePaging) {
      params.set("limit", String(state.pageSize));
      params.set("offset", String(state.page * state.pageSize));
    }
    return params;
  }

  function updateExportLinks() {
    const query = filterParams(false).toString();
    $("#export-csv").href = "/api/export/records.csv" + (query ? "?" + query : "");
    $("#export-json").href = "/api/export/records.json" + (query ? "?" + query : "");
  }

  function renderActiveFilters() {
    const container = $("#active-filters");
    const chips = [];
    if (state.filters.q) chips.push({ key: "q", label: 'Search: "' + state.filters.q + '"' });
    if (state.filters.dataset_id) chips.push({ key: "dataset_id", label: "Dataset: " + datasetTitle(state.filters.dataset_id) });
    if (state.filters.department_id) chips.push({ key: "department_id", label: "Department: " + deptName(state.filters.department_id) });
    container.classList.toggle("is-visible", chips.length > 0);
    container.innerHTML = chips.map((chip) => (
      '<span class="active-filter">' + esc(chip.label) + '<button type="button" data-clear-filter="' + chip.key + '" aria-label="Remove ' + esc(chip.label) + ' filter">' + icon("x") + "</button></span>"
    )).join("") + (chips.length > 1 ? '<button type="button" data-clear-filter="all">Clear all</button>' : "");
  }

  function loadRecordsIfNeeded() {
    if (!state.overview) return;
    if (!state.explorerLoaded || state.explorerDirty) loadRecords();
  }

  async function loadRecords() {
    const seq = ++state.recordsSeq;
    state.explorerDirty = false;
    updateExportLinks();
    renderActiveFilters();
    renderRecordsLoading();
    try {
      const data = await fetchJSON("/api/records?" + filterParams(true).toString());
      if (seq !== state.recordsSeq) return;
      state.records = data;
      state.explorerLoaded = true;
      state.page = Math.floor(num(data.offset) / Math.max(num(data.limit), 1));
      renderRecords();
    } catch (error) {
      if (seq !== state.recordsSeq) return;
      state.explorerLoaded = false;
      $("#record-count-label").textContent = "Records could not be loaded";
      $("#record-page-label").textContent = "";
      $("#records-body").innerHTML = '<tr><td colspan="8"><div class="records-empty"><strong>Could not load records</strong>' + esc(error.message || "Please try again.") + "</div></td></tr>";
      $("#pagination").innerHTML = "";
    }
  }

  function renderRecordsLoading() {
    $("#record-count-label").textContent = "Loading records\u2026";
    $("#record-page-label").textContent = "";
    $("#records-body").innerHTML = '<tr><td colspan="8"><div class="records-skeleton">' + '<div class="skeleton-row"></div>'.repeat(6) + "</div></td></tr>";
    $("#pagination").innerHTML = "";
  }

  function renderRecords() {
    const data = state.records;
    if (!data) return;
    const items = data.items || [];
    const total = num(data.total);
    const offset = num(data.offset);
    const limit = Math.max(num(data.limit), 1);
    $("#record-count-label").textContent = fmtInt(total) + " matching record" + (total === 1 ? "" : "s");
    if (!items.length) {
      $("#record-page-label").textContent = "";
      $("#records-body").innerHTML = '<tr><td colspan="8"><div class="records-empty"><strong>No records match these filters</strong>Try a different search term, dataset or department.</div></td></tr>';
      $("#pagination").innerHTML = "";
      return;
    }
    $("#record-page-label").textContent = "Showing " + fmtInt(offset + 1) + "\u2013" + fmtInt(offset + items.length) + " of " + fmtInt(total);
    $("#records-body").innerHTML = items.map((record) => {
      const style = deptStyle(record.department_id);
      const pct = clamp(num(record.completeness_pct), 0, 100);
      const name = displayRecordName(record);
      const lat = record.latitude, lon = record.longitude;
      const coords = lat !== null && lat !== undefined && lon !== null && lon !== undefined
        ? Number(lat).toFixed(5) + ", " + Number(lon).toFixed(5) : "\u2014";
      const sourceDate = record.source_updated_at ? formatSourceDate(record.source_updated_at) : "Not supplied";
      return '<tr tabindex="0" data-record-id="' + esc(record.record_id) + '" aria-label="Open record ' + esc(name) + '">' +
        '<td><div class="rec-title"><span class="rec-swatch" style="background:' + style.main + '"></span><div class="rec-title-copy"><strong title="' + esc(name) + '">' + esc(name) + "</strong><span>#" + esc(record.source_record_id) + "</span></div></div></td>" +
        '<td><span class="rec-dept"><i style="background:' + style.main + '"></i>' + esc(deptShort(record.department_id)) + "</span></td>" +
        "<td>" + esc(datasetTitle(record.dataset_id)) + "</td>" +
        '<td><span class="cat-chip">' + esc(titleCase(record.category) || "\u2014") + "</span></td>" +
        '<td><span class="coord">' + esc(coords) + "</span></td>" +
        '<td><div class="compact-comp"><span class="bar"><span style="width:' + pct.toFixed(1) + "%;background:" + completeColor(pct) + '"></span></span><b>' + pctRound(pct) + "</b></div></td>" +
        '<td><span class="rec-mono">' + esc(sourceDate) + "</span></td>" +
        '<td><span class="row-arrow">' + icon("arrow") + "</span></td></tr>";
    }).join("");
    renderPagination(offset, limit, total);
  }

  function pageNumbers(current, totalPages) {
    const pages = [];
    for (let i = 0; i < totalPages; i += 1) {
      if (i === 0 || i === totalPages - 1 || Math.abs(i - current) <= 1) pages.push(i);
    }
    const output = [];
    let previous = -1;
    pages.forEach((page) => {
      if (previous !== -1 && page - previous > 1) output.push("dots-" + page);
      output.push(page);
      previous = page;
    });
    return output;
  }

  function renderPagination(offset, limit, total) {
    const totalPages = Math.max(1, Math.ceil(total / limit));
    const current = Math.floor(offset / limit);
    const buttons = ['<button class="btn btn-outline btn-sm" type="button" data-page="' + (current - 1) + '"' + (current <= 0 ? " disabled" : "") + ">Previous</button>"];
    pageNumbers(current, totalPages).forEach((page) => {
      if (typeof page === "string") buttons.push('<span class="page-dots">\u2026</span>');
      else buttons.push('<button class="page-num' + (page === current ? " is-active" : "") + '" type="button" data-page="' + page + '"' + (page === current ? ' aria-current="page"' : "") + ">" + (page + 1) + "</button>");
    });
    buttons.push('<button class="btn btn-outline btn-sm" type="button" data-page="' + (current + 1) + '"' + (current >= totalPages - 1 ? " disabled" : "") + ">Next</button>");
    $("#pagination").innerHTML = '<span class="pagination-info">Page ' + (current + 1) + " of " + totalPages + "</span>" +
      '<div class="pagination-btns">' + buttons.join("") + "</div>";
  }

  function clearFilters() {
    state.filters = { q: "", dataset_id: "", department_id: "" };
    state.page = 0;
    syncExplorerControls();
    loadRecords();
  }

  function openExplorerWith(filters) {
    state.filters = { q: "", dataset_id: "", department_id: "", ...filters };
    state.page = 0;
    syncExplorerControls();
    switchTab("explorer");
    loadRecords();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // ------------------------------------------------------------------ drawer
  async function openDrawer(recordId) {
    const drawer = $("#record-drawer");
    const backdrop = $("#drawer-backdrop");
    state.lastFocused = document.activeElement;
    state.drawerRecord = null;
    const seq = ++state.drawerSeq;
    $("#drawer-title").textContent = "Loading record\u2026";
    $("#drawer-body").innerHTML = '<div class="drawer-loading">Fetching the integrated record from the API\u2026</div>';
    backdrop.classList.remove("hidden");
    drawer.classList.add("is-open");
    drawer.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
    $("#drawer-close").focus();
    try {
      const record = await fetchJSON("/api/records/" + encodeURIComponent(recordId));
      if (seq !== state.drawerSeq) return;
      state.drawerRecord = record;
      renderDrawer(record);
    } catch (error) {
      if (seq !== state.drawerSeq) return;
      $("#drawer-title").textContent = "Record unavailable";
      $("#drawer-body").innerHTML = '<div class="empty-state"><span class="empty-icon">' + icon("alert") + "</span><div><strong>Could not load this record</strong><span>" + esc(error.message || "Unknown error") + "</span></div></div>";
    }
  }

  function closeDrawer() {
    const drawer = $("#record-drawer");
    state.drawerSeq += 1;
    drawer.classList.remove("is-open");
    drawer.setAttribute("aria-hidden", "true");
    $("#drawer-backdrop").classList.add("hidden");
    document.body.style.overflow = "";
    if (state.lastFocused && typeof state.lastFocused.focus === "function") {
      try { state.lastFocused.focus(); } catch (_) { /* ignore */ }
    }
  }

  function kv(label, value, options) {
    const opts = options || {};
    const shown = (value === null || value === undefined || value === "") ? (opts.empty || "\u2014") : value;
    return '<div class="kv' + (opts.wide ? " is-wide" : "") + '"><small>' + esc(label) + "</small>" + (opts.code ? "<code>" + esc(shown) + "</code>" : "<strong>" + esc(shown) + "</strong>") + "</div>";
  }

  function renderDrawer(record) {
    const style = deptStyle(record.department_id);
    const completeness = clamp(num(record.completeness_pct), 0, 100);
    const name = displayRecordName(record);
    $("#drawer-title").textContent = name;
    const metrics = record.metrics || {};
    const metricKeys = Object.keys(metrics);
    const flags = record.flags || [];
    const geometry = record.geometry;
    const dates = [
      ["Source updated", record.source_updated_at ? formatSourceDate(record.source_updated_at) : "Not supplied"],
      ["Source created", record.source_created_at ? formatSourceDate(record.source_created_at) : "Not supplied"],
      ["Start date", record.start_date ? formatSourceDate(record.start_date) : "Not supplied"],
      ["End date", record.end_date ? formatSourceDate(record.end_date) : "Not supplied"]
    ];

    const topline = '<div class="drawer-topline">' +
      '<span class="badge" style="background:' + style.soft + ";color:" + style.dark + '">' + esc(datasetTitle(record.dataset_id)) + "</span>" +
      '<span class="badge badge-navy">' + esc(deptName(record.department_id)) + "</span>" +
      '<span class="badge" style="background:' + completeColor(completeness) + '18;color:' + completeColor(completeness) + '">' + icon("layers") + " " + pctText(completeness) + " complete</span>" +
      "</div>";

    const identity = '<section class="drawer-section"><h4>Identity &amp; linkage</h4><div class="kv-grid">' +
      kv("Record ID", record.record_id, { code: true, wide: true }) +
      kv("Source record ID", record.source_record_id, { code: true }) +
      kv("Source row", record.source_row_number !== null && record.source_row_number !== undefined ? "#" + record.source_row_number : "\u2014") +
      kv("Dataset ID", record.dataset_id, { code: true }) +
      kv("Department ID", record.department_id, { code: true }) +
      kv("Location ID", record.location_id, { code: true }) +
      kv("Generated ID", record.generated_id ? "Yes (content hash)" : "No \u2014 from source") +
      "</div></section>";

    const classification = '<section class="drawer-section"><h4>Classification</h4><div class="kv-grid">' +
      kv("Name", record.name || "Not supplied in source", { wide: true }) +
      kv("Category", titleCase(record.category) || "\u2014") +
      kv("Status", record.status || "Not supplied") +
      kv("Address", record.address || "Not supplied", { wide: true }) +
      kv("Pincode", record.pincode || "Not supplied") +
      kv("Ingested at", formatDateTime(record.ingested_at), { wide: true }) +
      "</div></section>";

    const datesSection = '<section class="drawer-section"><h4>Dates &amp; completeness</h4><div class="kv-grid">' +
      dates.map((pair) => kv(pair[0], pair[1])).join("") +
      kv("Completeness", pctText(completeness) + " of tracked fields", { wide: true }) +
      '</div><p class="micro-note" style="margin-top:8px">Source dates are standardised to ISO YYYY-MM-DD when present. A missing date is shown as not supplied, never guessed.</p></section>';

    const attributes = '<section class="drawer-section"><h4>Attributes from source</h4>' +
      (metricKeys.length
        ? '<table class="metric-table"><tbody>' + metricKeys.map((key) => "<tr><td>" + esc(key) + "</td><td>" + esc(metrics[key]) + "</td></tr>").join("") + "</tbody></table>"
        : '<p class="micro-note">No additional source attributes were supplied for this record.</p>') +
      "</section>";

    let geometrySection = '<section class="drawer-section"><h4>Geometry</h4>';
    if (geometry && geometry.type) {
      const coords = geometry.coordinates;
      if (geometry.type === "LineString" && Array.isArray(coords)) {
        const first = coords[0] || [], last = coords[coords.length - 1] || [];
        geometrySection += '<div class="geo-summary">' + icon("map") + "<span><strong>" + esc(geometry.type) + "</strong> \u00b7 " + fmtInt(coords.length) + " vertices \u00b7 shown on the map using its mid-point</span></div>" +
          '<div class="kv-grid">' + kv("Start (lat, lon)", Number(first[1]).toFixed(6) + ", " + Number(first[0]).toFixed(6)) +
          kv("End (lat, lon)", Number(last[1]).toFixed(6) + ", " + Number(last[0]).toFixed(6)) +
          kv("Representative point", Number(record.latitude).toFixed(6) + ", " + Number(record.longitude).toFixed(6), { wide: true }) + "</div>";
      } else {
        geometrySection += '<div class="geo-summary">' + icon("map") + "<span><strong>" + esc(geometry.type) + "</strong> geometry attached to this record</span></div>" +
          '<div class="kv-grid">' + kv("Latitude", record.latitude !== null && record.latitude !== undefined ? Number(record.latitude).toFixed(6) : "\u2014") +
          kv("Longitude", record.longitude !== null && record.longitude !== undefined ? Number(record.longitude).toFixed(6) : "\u2014") + "</div>";
      }
    } else {
      geometrySection += '<p class="micro-note">No geometry was supplied for this record.</p>';
      geometrySection += '<div class="kv-grid" style="margin-top:8px">' + kv("Latitude", record.latitude !== null && record.latitude !== undefined ? Number(record.latitude).toFixed(6) : "\u2014") +
        kv("Longitude", record.longitude !== null && record.longitude !== undefined ? Number(record.longitude).toFixed(6) : "\u2014") + "</div>";
    }
    geometrySection += "</section>";

    const flagsSection = '<section class="drawer-section"><h4>Quality flags</h4><div class="flag-list">' +
      (flags.length
        ? flags.map((flag) => '<span class="badge badge-amber">' + icon("alert") + " " + esc(flag) + "</span>").join("")
        : '<span class="badge badge-green">' + icon("check") + " No structural flags</span>") +
      "</div></section>";

    const json = JSON.stringify(record, null, 2);
    const sourceJson = '<section class="drawer-section"><h4>Integrated record JSON</h4>' +
      '<div class="drawer-actions" style="margin-bottom:10px">' +
      '<button class="btn btn-outline btn-sm" type="button" data-copy-json>' + icon("copy") + " Copy JSON</button>" +
      '<a class="btn btn-outline btn-sm" href="/api/records/' + encodeURIComponent(record.record_id) + '" target="_blank" rel="noopener">' + icon("code") + " API record</a>" +
      '<a class="btn btn-outline btn-sm" href="/api/export/records.csv?dataset_id=' + encodeURIComponent(record.dataset_id) + '">' + icon("download") + " Dataset CSV</a>" +
      '</div><pre class="json-box" id="drawer-json">' + esc(json) + "</pre></section>";

    $("#drawer-body").innerHTML = topline + identity + classification + datesSection + attributes + geometrySection + flagsSection + sourceJson;
  }

  async function copyDrawerJson(button) {
    if (!state.drawerRecord) return;
    const text = JSON.stringify(state.drawerRecord, null, 2);
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const area = document.createElement("textarea");
        area.value = text;
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        area.remove();
      }
      button.innerHTML = icon("check") + " Copied";
      showToast("Record JSON copied to clipboard");
      window.setTimeout(() => { if (button.isConnected) button.innerHTML = icon("copy") + " Copy JSON"; }, 1800);
    } catch (_) {
      showToast("Clipboard access was blocked. Select the JSON and copy it manually.");
    }
  }

  // ------------------------------------------------------------------ tabs
  function switchTab(tab, options) {
    const opts = options || {};
    if (TAB_IDS.indexOf(tab) === -1) tab = "overview";
    state.tab = tab;
    $$(".nav-item").forEach((button) => {
      const active = button.getAttribute("data-tab") === tab;
      button.classList.toggle("is-active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    $$(".tab-panel").forEach((panel) => panel.classList.toggle("hidden", panel.id !== "tab-" + tab));
    // The hero and provenance banner belong to the overview; other tabs open directly on their own heading.
    $$(".overview-only").forEach((element) => element.classList.toggle("hidden", tab !== "overview"));
    if (opts.updateHash !== false) history.replaceState(null, "", "#" + tab);
  }

  function renderFooter() {
    const k = state.overview.kpis;
    const loc = state.map && state.map.location ? state.map.location : null;
    const place = loc && loc.name ? "Pilot: " + loc.name + (loc.district ? ", " + loc.district + " district" : "") : "Pilot location";
    $("#footer-meta").innerHTML = "<span>" + esc(place) + "</span>" +
      "<span>" + fmtInt(k.records) + " linked records</span><span>Module 01 \u00b7 Unified Data Collection &amp; Integration</span><span>Run " + esc(state.overview.run.run_id) + "</span>";
  }

  // ------------------------------------------------------------------ events
  function wireStaticEvents() {
    $$(".nav-item").forEach((button) => {
      button.addEventListener("click", () => {
        const tab = button.getAttribute("data-tab");
        switchTab(tab);
        if (tab === "explorer") loadRecordsIfNeeded();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
    $$("[data-tab-link]").forEach((link) => {
      link.addEventListener("click", (event) => {
        event.preventDefault();
        switchTab(link.getAttribute("data-tab-link"));
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
    window.addEventListener("hashchange", () => {
      const tab = window.location.hash.slice(1);
      if (TAB_IDS.indexOf(tab) !== -1 && state.overview) {
        switchTab(tab, { updateHash: false });
        if (tab === "explorer") loadRecordsIfNeeded();
      }
    });
    $("#fatal-retry").addEventListener("click", () => window.location.reload());

    // map controls
    $("#map-zoom-in").addEventListener("click", () => zoomMap(1.35));
    $("#map-zoom-out").addEventListener("click", () => zoomMap(1 / 1.35));
    $("#map-reset").addEventListener("click", () => { state.mapView = { zoom: 1, cx: MAP_W / 2, cy: MAP_H / 2 }; applyMapView(); });
    wireMapEvents();

    // explorer filters
    $("#record-search").addEventListener("input", (event) => {
      window.clearTimeout(state.searchTimer);
      const value = event.target.value.trim();
      state.searchTimer = window.setTimeout(() => {
        if (state.filters.q === value) return;
        state.filters.q = value;
        state.page = 0;
        loadRecords();
      }, 240);
    });
    $("#record-search").addEventListener("keydown", (event) => {
      if (event.key === "Escape" && event.target.value) {
        event.target.value = "";
        state.filters.q = "";
        state.page = 0;
        loadRecords();
      }
    });
    $("#filter-dataset").addEventListener("change", (event) => {
      state.filters.dataset_id = event.target.value;
      state.page = 0;
      loadRecords();
    });
    $("#filter-department").addEventListener("change", (event) => {
      state.filters.department_id = event.target.value;
      state.page = 0;
      loadRecords();
    });
    $("#filter-reset").addEventListener("click", clearFilters);
    $("#active-filters").addEventListener("click", (event) => {
      const button = event.target.closest("[data-clear-filter]");
      if (!button) return;
      const key = button.getAttribute("data-clear-filter");
      if (key === "all") { clearFilters(); return; }
      state.filters[key] = "";
      state.page = 0;
      syncExplorerControls();
      loadRecords();
    });
    $("#records-body").addEventListener("click", (event) => {
      const row = event.target.closest("tr[data-record-id]");
      if (row) openDrawer(row.getAttribute("data-record-id"));
    });
    $("#records-body").addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const row = event.target.closest("tr[data-record-id]");
      if (!row) return;
      event.preventDefault();
      openDrawer(row.getAttribute("data-record-id"));
    });
    $("#pagination").addEventListener("click", (event) => {
      const button = event.target.closest("button[data-page]");
      if (!button || button.disabled) return;
      const next = Number(button.getAttribute("data-page"));
      if (!Number.isFinite(next) || next < 0 || next === state.page) return;
      state.page = next;
      loadRecords();
      const card = $(".explorer-card");
      if (card) card.scrollIntoView({ behavior: "smooth", block: "start" });
    });

    // drawer
    $("#drawer-close").addEventListener("click", closeDrawer);
    $("#drawer-backdrop").addEventListener("click", closeDrawer);
    $("#drawer-body").addEventListener("click", (event) => {
      const copyButton = event.target.closest("[data-copy-json]");
      if (copyButton) copyDrawerJson(copyButton);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && $("#record-drawer").classList.contains("is-open")) closeDrawer();
    });
  }

  window.addEventListener("DOMContentLoaded", init);
})();
