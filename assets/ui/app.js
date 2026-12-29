(function () {
  'use strict';

  var STORAGE_THEME_KEY = 'antenna_designer_theme_mode';
  var STORAGE_TAB_KEY = 'antenna_designer_active_tab';
  var STORAGE_CUSTOM_KEY = 'antenna_designer_custom_designs_v1';
  var STORAGE_DELETED_KEY = 'antenna_designer_deleted_designs_v1';
  var TAB_IDS = ['3d', 'polar', 'impedance', 'geometry', 'propagation', 'library'];
  var TAB_CHARTS = {
    '3d': ['pattern3d'],
    polar: ['azimuth', 'elevation', 'heightsweep'],
    impedance: ['smith', 'swr', 'impedance'],
    geometry: ['geometry3d', 'current'],
    propagation: ['heatmap', 'skywave'],
    library: []
  };
  var LINKED_TAP_LABELS = {
    '5.00': '10m', '5.68': '12m', '6.66': '15m', '7.82': '17m', '10.00': '20m',
    '14.00': '30m', '19.85': '40m', '26.55': '60m', '37.90': '80m', '74.80': '160m'
  };
  // Starter Yagi geometries: [name, role, length_lambda, position_lambda, phase_deg].
  var YAGI_STARTERS = {
    '2': [['Reflector', 'reflector', 0.498, -0.16, 0], ['Driven', 'driven', 0.468, 0.0, 0]],
    '3': [['Reflector', 'reflector', 0.499, -0.20, 0], ['Driven', 'driven', 0.469, 0.0, 0], ['Director 1', 'director', 0.447, 0.17, 0]],
    '4': [['Reflector', 'reflector', 0.498, -0.20, 0], ['Driven', 'driven', 0.469, 0.0, 0], ['Director 1', 'director', 0.445, 0.16, 0], ['Director 2', 'director', 0.435, 0.34, 0]],
    '5': [['Reflector', 'reflector', 0.499, -0.20, 0], ['Driven', 'driven', 0.469, 0.0, 0], ['Director 1', 'director', 0.446, 0.15, 0], ['Director 2', 'director', 0.438, 0.34, 0], ['Director 3', 'director', 0.432, 0.56, 0]],
    '6': [['Reflector', 'reflector', 0.498, -0.20, 0], ['Driven', 'driven', 0.469, 0.0, 0], ['Director 1', 'director', 0.446, 0.15, 0], ['Director 2', 'director', 0.438, 0.33, 0], ['Director 3', 'director', 0.433, 0.54, 0], ['Director 4', 'director', 0.429, 0.77, 0]],
    '7': [['Reflector', 'reflector', 0.498, -0.20, 0], ['Driven', 'driven', 0.469, 0.0, 0], ['Director 1', 'director', 0.446, 0.14, 0], ['Director 2', 'director', 0.438, 0.32, 0], ['Director 3', 'director', 0.433, 0.54, 0], ['Director 4', 'director', 0.430, 0.78, 0], ['Director 5', 'director', 0.426, 1.04, 0]],
    '8': [['Reflector', 'reflector', 0.498, -0.20, 0], ['Driven', 'driven', 0.469, 0.0, 0], ['Director 1', 'director', 0.446, 0.14, 0], ['Director 2', 'director', 0.438, 0.32, 0], ['Director 3', 'director', 0.433, 0.54, 0], ['Director 4', 'director', 0.430, 0.78, 0], ['Director 5', 'director', 0.427, 1.04, 0], ['Director 6', 'director', 0.423, 1.32, 0]],
    owa5: [['Reflector', 'reflector', 0.498, -0.14, 0], ['Driven', 'driven', 0.474, 0.0, 0], ['Director 1', 'director', 0.460, 0.075, 0], ['Director 2', 'director', 0.440, 0.25, 0], ['Director 3', 'director', 0.422, 0.49, 0]],
    dual4: [['Reflector', 'reflector', 0.498, -0.20, 0], ['Driven 1', 'driven', 0.470, 0.0, 0], ['Driven 2', 'driven', 0.448, 0.08, -25], ['Director 1', 'director', 0.436, 0.28, 0]],
    hb9cv: [['Driven 1', 'driven', 0.492, 0.0, 0], ['Driven 2', 'driven', 0.456, 0.125, -135]]
  };
  var FEET_TO_M = 0.3048;
  var ID_RE = /^[a-z0-9][a-z0-9-]{0,62}$/;
  var TAG_RE = /^[a-z0-9][a-z0-9-]{0,23}$/;
  var NAME_RE = /^[ -;=?-~]{1,80}$/;
  var LABEL_RE = /^[A-Za-z0-9 _.-]{1,64}$/;
  var ELEM_NAME_RE = /^[ -;=?-~]{1,40}$/;
  var ISO_UTC_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
  var FORBIDDEN_KEYS = new Set(['__proto__', 'constructor', 'prototype']);
  var MAX_LOCAL_CUSTOM_DESIGNS = 250;
  var ALLOWED_GRID_STEPS = [3, 5, 6, 10];
  var ALLOWED_LOOP_ORIENTS = ['horizontal', 'vertical'];
  var ALLOWED_LINKED_MODES = ['end_fed', 'center_fed'];
  var ALLOWED_YAGI_MATCH = ['auto', '1:1', '1:2', '1:3', '1:4', '2:1', '4:1'];
  var ALLOWED_YAGI_ROLES = ['reflector', 'driven', 'director'];
  var hasOwn = Object.prototype.hasOwnProperty;

  function nullMap() { return Object.create(null); }
  function isPlainObj(v) { return !!v && typeof v === 'object' && !Array.isArray(v); }
  function hasOwnKey(obj, k) { return isPlainObj(obj) && typeof k === 'string' && !FORBIDDEN_KEYS.has(k) && hasOwn.call(obj, k); }
  function isSafeId(v) { return typeof v === 'string' && ID_RE.test(v) && !FORBIDDEN_KEYS.has(v); }
  function isValidAsciiDesc(v) {
    if (typeof v !== 'string' || v.length > 500) return false;
    for (var i = 0; i < v.length; i++) {
      var c = v.charCodeAt(i);
      if (c > 126 || (c < 32 && c !== 9 && c !== 10)) return false;
    }
    return true;
  }
  function isValidUtc(v) {
    if (typeof v !== 'string' || !ISO_UTC_RE.test(v)) return false;
    var ms = Date.parse(v);
    if (!isFinite(ms)) return false;
    return new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z') === v;
  }
  function copySafePresetMap(dst, src) {
    if (!src || typeof src !== 'object') return dst;
    var catAnts = state.bundle && state.bundle.catalog && state.bundle.catalog.antennas;
    Object.keys(src).forEach(function (k) {
      if (isSafeId(k) || hasOwnKey(catAnts, k)) dst[k] = src[k];
    });
    return dst;
  }
  var API_TOKEN = (function () {
    var m = document.querySelector ? document.querySelector('meta[name="antenna-token"]') : null;
    return m ? (m.getAttribute('content') || '') : '';
  })();
  function apiHeaders(includeJson) {
    var h = {};
    if (includeJson) h['Content-Type'] = 'application/json';
    if (API_TOKEN) h['X-Antenna-Token'] = API_TOKEN;
    return h;
  }

  var state = {
    bundle: window.__ANTENNA_DATA__,
    primary: window.__ANTENNA_DATA__.primary,
    comparison: window.__ANTENNA_DATA__.comparison || null,
    activeDesignId: isSafeId(window.__ANTENNA_DATA__.active_design_id) ? window.__ANTENNA_DATA__.active_design_id : null,
    originDesignId: isSafeId(window.__ANTENNA_DATA__.active_design_id)
      ? window.__ANTENNA_DATA__.active_design_id
      : (isSafeId(window.__ANTENNA_DATA__.source_design_id) ? window.__ANTENNA_DATA__.source_design_id : null),
    knownServerIds: new Set(),
    designs: [],
    designsById: nullMap(),
    liveConnected: false,
    activeTab: '3d',
    heightSnapIdx: null,
    heightPreview: null,
    yagiDraft: null,
    yagiDraftDirty: false,
    yagiUnits: 'm',
    linkedActiveOverride: null,
    powerOverrideW: null,
    modeOverride: null,
    exportTab: 'nec',
    charts: {},
    dirtyCharts: {},
    dirtyRenders: {},
    libraryTableDirty: true,
    localPresets: nullMap(),
    lastRevision: window.__ANTENNA_DATA__.revision || 0,
    pendingDeleteId: null,
    editor: { mode: 'create', idTouched: false, derivedFrom: null, heightUnit: 'm', sourceConfig: null }
  };

  function activePatternData() { return state.heightPreview || state.primary; }
  function mToFt(m) { return Number(m) * window.Antenna3D.METERS_TO_FEET; }
  function fmtLen(m, md, fd) { return window.Antenna3D.fmtLen(m, md, fd); }
  function fmtFt(m, fd) { return mToFt(m).toFixed(fd === undefined ? 1 : fd) + ' ft'; }
  function setMeterHint(inputId, hintId, prefix, fd) {
    var inp = $(inputId), hint = $(hintId);
    if (!inp || !hint) return;
    var raw = inp.value.trim();
    var v = Number(raw);
    hint.textContent = (raw && isFinite(v)) ? (prefix + fmtFt(v, fd === undefined ? 1 : fd) + (prefix === '(' ? ')' : '')) : '';
  }
  function updateEditorHeightHint() {
    var hint = $('hint-ed-height'), inp = $('ed-height');
    if (!hint || !inp) return;
    var raw = inp.value.trim(), v = Number(raw);
    if (!raw || !isFinite(v)) { hint.textContent = ''; return; }
    hint.textContent = state.editor.heightUnit === 'ft'
      ? '= ' + (v * FEET_TO_M).toFixed(2) + ' m'
      : '= ' + fmtFt(v, 1);
  }

  function $(id) { return document.getElementById(id); }
  function clearEl(el) { while (el && el.firstChild) el.removeChild(el.firstChild); }

  function td(text, cls) {
    var cell = document.createElement('td');
    if (cls) cell.className = cls;
    cell.textContent = text;
    return cell;
  }

  function badge(severity, label) {
    var sp = document.createElement('span');
    sp.className = 'badge ' + severity;
    sp.textContent = label || severity;
    return sp;
  }

  function setNotice(text, isError) {
    var el = $('library-notice');
    if (!el) return;
    el.textContent = text;
    el.style.color = isError ? 'var(--rose)' : '';
  }

  function setEditorError(text) {
    var el = $('editor-error');
    if (!el) return;
    el.textContent = text || '';
    el.classList.toggle('hidden', !text);
  }

  function slugify(text, existingSet) {
    var cleaned = String(text || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    var base = (cleaned || 'custom-antenna').slice(0, 58).replace(/-+$/g, '') || 'custom-antenna';
    if (FORBIDDEN_KEYS.has(base)) base = 'custom-' + base;
    if (!existingSet || !existingSet.has(base)) return base;
    var n = 2;
    while (true) {
      var cand = base.slice(0, 62 - String(n).length) + '-' + n;
      if (!existingSet.has(cand)) return cand;
      n += 1;
    }
  }

  function existingIdSet() {
    var s = new Set();
    state.designs.forEach(function (d) { s.add(d.id); });
    return s;
  }

  function stripRuntime(rec) {
    return {
      schema_version: '1.0.0',
      kind: 'antenna-design',
      id: rec.id,
      name: rec.name,
      description: rec.description || '',
      tags: Array.isArray(rec.tags) ? rec.tags.slice() : [],
      derived_from: rec.derived_from || null,
      created_utc: rec.created_utc || new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
      updated_utc: rec.updated_utc || new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
      config: JSON.parse(JSON.stringify(rec.config))
    };
  }

  function downloadText(filename, text, mime) {
    var blob = new Blob([text], { type: mime || 'text/plain;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  // --- Offline localStorage helpers ---
  function readLocalJson(key, fallback) {
    try {
      var raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (_e) {
      return fallback;
    }
  }

  function readLocalArray(key) {
    var val = readLocalJson(key, []);
    return Array.isArray(val) ? val : [];
  }

  function writeLocalJson(key, val) {
    try {
      localStorage.setItem(key, JSON.stringify(val));
      return true;
    } catch (_e) {
      return false;
    }
  }

  function pruneRemovedPresets() {
    var hasDesigns = state.bundle && Array.isArray(state.bundle.designs) && state.bundle.designs.length > 0;
    var catAnts = state.bundle && state.bundle.catalog && state.bundle.catalog.antennas;
    [state.bundle && state.bundle.library_presets, state.localPresets].forEach(function (map) {
      if (!map || typeof map !== 'object') return;
      Object.keys(map).forEach(function (k) {
        if (state.designsById[k]) return;
        if (!hasDesigns && hasOwnKey(catAnts, k)) return;
        delete map[k];
      });
    });
  }

  function removeLocalDesignIds(idSet) {
    if (!idSet || !idSet.size) return true;
    var ok = true;
    var local = readLocalArray(STORAGE_CUSTOM_KEY);
    var nextLocal = local.filter(function (d) { return d && !idSet.has(d.id); });
    if (nextLocal.length !== local.length) ok = writeLocalJson(STORAGE_CUSTOM_KEY, nextLocal) && ok;
    var deleted = readLocalArray(STORAGE_DELETED_KEY);
    var nextDeleted = deleted.filter(function (x) { return !idSet.has(x); });
    if (nextDeleted.length !== deleted.length) ok = writeLocalJson(STORAGE_DELETED_KEY, nextDeleted) && ok;
    return ok;
  }

  function syncServerDesignsToLocal(serverDesigns, extraRemovedId) {
    if (!Array.isArray(serverDesigns)) return true;
    var nextIds = new Set();
    serverDesigns.forEach(function (d) {
      if (isPlainObj(d) && isSafeId(d.id)) nextIds.add(d.id);
    });
    var removed = new Set();
    state.knownServerIds.forEach(function (id) {
      if (!nextIds.has(id)) removed.add(id);
    });
    if (isSafeId(extraRemovedId)) removed.add(extraRemovedId);
    state.knownServerIds = nextIds;
    return removeLocalDesignIds(removed);
  }

  function attachOriginDesignId(req) {
    var srcId = isSafeId(state.activeDesignId) ? state.activeDesignId : state.originDesignId;
    if (isSafeId(srcId) && state.designsById[srcId]) {
      req.design_id = srcId;
    }
    return req;
  }

  function numInRange(v, min, max, exclusiveMin) {
    if (typeof v !== 'number' || !isFinite(v)) return false;
    if (exclusiveMin !== undefined && v <= exclusiveMin) return false;
    if (min !== undefined && v < min) return false;
    if (max !== undefined && v > max) return false;
    return true;
  }

  function intInRange(v, min, max) {
    return typeof v === 'number' && isFinite(v) && Math.floor(v) === v && v >= min && v <= max;
  }

  function sanitizeYagiElements(raw) {
    if (raw === null || raw === undefined) return null;
    if (!Array.isArray(raw) || raw.length < 2 || raw.length > 12) return undefined;
    var out = [];
    var positions = [];
    var drivenActive = 0;
    for (var i = 0; i < raw.length; i++) {
      var el = raw[i];
      if (!isPlainObj(el)) return undefined;
      if (typeof el.name !== 'string' || !ELEM_NAME_RE.test(el.name.trim())) return undefined;
      if (ALLOWED_YAGI_ROLES.indexOf(el.role) < 0) return undefined;
      var amp = el.feed_amp === undefined ? 1.0 : el.feed_amp;
      var phase = el.feed_phase_deg === undefined ? 0.0 : el.feed_phase_deg;
      if (!numInRange(el.length_m, 0.05, 160)) return undefined;
      if (!numInRange(el.position_m, -200, 200)) return undefined;
      if (!numInRange(el.diameter_mm, 0.2, 200)) return undefined;
      if (!numInRange(amp, 0, 10)) return undefined;
      if (!numInRange(phase, -360, 360)) return undefined;
      if (el.role === 'driven' && amp > 0) drivenActive += 1;
      positions.push(el.position_m);
      out.push({
        name: el.name.trim(),
        role: el.role,
        length_m: Number(el.length_m.toFixed(4)),
        position_m: Number(el.position_m.toFixed(4)),
        diameter_mm: Number(el.diameter_mm.toFixed(3)),
        feed_amp: Number(amp.toFixed(4)),
        feed_phase_deg: Number(phase.toFixed(2))
      });
    }
    if (drivenActive < 1 || drivenActive > 6) return undefined;
    positions.sort(function (a, b) { return a - b; });
    for (var j = 1; j < positions.length; j++) {
      if (positions[j] - positions[j - 1] < 0.02) return undefined;
    }
    return out;
  }

  function sanitizeLinkedTaps(raw, totalM) {
    if (raw === null || raw === undefined) return null;
    if (!Array.isArray(raw) || raw.length > 12) return undefined;
    var out = [];
    for (var i = 0; i < raw.length; i++) {
      if (!numInRange(raw[i], 0.5, 160)) return undefined;
      var t = Number(raw[i].toFixed(4));
      if (out.length && t <= out[out.length - 1]) return undefined;
      if (totalM !== null && t > totalM + 1e-6) return undefined;
      out.push(t);
    }
    return out;
  }

  function hasForbiddenOwnKey(obj) {
    return Object.keys(obj).some(function (k) { return FORBIDDEN_KEYS.has(k); });
  }

  function sanitizeConfig(rawCfg, fallbackCfg) {
    if (!isPlainObj(rawCfg) || hasForbiddenOwnKey(rawCfg)) return null;
    var cat = state.bundle && state.bundle.catalog;
    if (!cat) return null;
    var fb = isPlainObj(fallbackCfg) ? fallbackCfg : {};
    function pick(key, defVal) {
      if (hasOwn.call(rawCfg, key)) return rawCfg[key];
      if (hasOwn.call(fb, key)) return fb[key];
      return defVal;
    }
    var ant = pick('antenna_type', 'dipole');
    var band = pick('band', '40m');
    if (!hasOwnKey(cat.antennas, ant) || !hasOwnKey(cat.bands, band)) return null;
    var bInfo = cat.bands[band];
    var bandChanged = hasOwn.call(rawCfg, 'band') && !hasOwn.call(rawCfg, 'frequency_mhz') && rawCfg.band !== fb.band;
    var freq = bandChanged ? Number(bInfo.center_mhz) : pick('frequency_mhz', Number(bInfo.center_mhz));
    if (!numInRange(freq, bInfo.min_mhz * 0.5, bInfo.max_mhz * 2.0, 0)) return null;
    var gnd = pick('ground_type', 'average');
    var prop = pick('propagation_mode', ant === 'nvis' ? 'nvis' : 'general');
    var mode = pick('mode', 'SSB');
    var feed = pick('feedline_type', 'LMR-400');
    var wire = pick('wire_gauge', ant === 'yagi' ? 'AL_19_1MM' : 'AWG_14');
    if (!hasOwnKey(cat.grounds, gnd) || !hasOwnKey(cat.propagation_modes, prop)) return null;
    if (!hasOwnKey(cat.modes, mode) || !hasOwnKey(cat.feedlines, feed) || !hasOwnKey(cat.wires, wire)) return null;
    var label = pick('station_label', 'SYNTH-DESIGN-01');
    if (typeof label !== 'string' || !LABEL_RE.test(label)) return null;
    var minH = (ant === 'vertical' || gnd === 'free_space') ? 0 : 0.1;
    var heightM = pick('height_m', ant === 'vertical' ? 0 : 10);
    if (!hasOwn.call(rawCfg, 'height_m') && numInRange(heightM, 0, 300) && heightM < minH) heightM = minH;
    var power = pick('power_watts', 100);
    var feedLen = pick('feedline_length_m', 20);
    var azRaw = pick('azimuth_deg', 0);
    var yagiEl = pick('yagi_elements', 3);
    var radials = pick('radial_count', 16);
    var apex = pick('apex_angle_deg', 120);
    var nvisRef = pick('nvis_reflector', false);
    var loopOrient = pick('loop_orientation', 'horizontal');
    var vf = pick('velocity_factor', 0.95);
    var z0 = pick('system_z0_ohm', 50);
    var sweepPts = pick('sweep_points', 101);
    var gridStep = pick('grid_step_deg', 5);
    if (!numInRange(heightM, minH, 300) || !numInRange(power, undefined, 1500, 0)) return null;
    if (!numInRange(feedLen, 0, 500) || typeof azRaw !== 'number' || !isFinite(azRaw)) return null;
    if (!intInRange(yagiEl, 2, 8) || !intInRange(radials, 1, 120) || !numInRange(apex, 60, 175)) return null;
    if (typeof nvisRef !== 'boolean' || ALLOWED_LOOP_ORIENTS.indexOf(loopOrient) < 0) return null;
    if (!numInRange(vf, 0.5, 1.0) || !numInRange(z0, 10, 600)) return null;
    if (!intInRange(sweepPts, 21, 401) || ALLOWED_GRID_STEPS.indexOf(gridStep) < 0) return null;

    var yagiMatch = pick('yagi_match_ratio', '1:2');
    if (ALLOWED_YAGI_MATCH.indexOf(yagiMatch) < 0) return null;
    var yagiCustom = sanitizeYagiElements(hasOwn.call(rawCfg, 'yagi_custom_elements') ? rawCfg.yagi_custom_elements : null);
    if (yagiCustom === undefined) return null;
    if (yagiCustom !== null) yagiEl = Math.max(2, Math.min(8, yagiCustom.length));

    var linkedMode = pick('linked_feed_mode', 'end_fed');
    if (ALLOWED_LINKED_MODES.indexOf(linkedMode) < 0) return null;
    var linkedTot = hasOwn.call(rawCfg, 'linked_total_length_m') ? rawCfg.linked_total_length_m : null;
    var linkedAct = hasOwn.call(rawCfg, 'linked_active_length_m') ? rawCfg.linked_active_length_m : null;
    var linkedGap = pick('linked_insulator_gap_m', 0.025);
    if (linkedTot !== null && !numInRange(linkedTot, 1, 160)) return null;
    if (linkedAct !== null && !numInRange(linkedAct, 0.5, 160)) return null;
    if (linkedTot !== null && linkedAct !== null && linkedAct > linkedTot) return null;
    if (!numInRange(linkedGap, 0.005, 0.25)) return null;
    var linkedTaps = sanitizeLinkedTaps(hasOwn.call(rawCfg, 'linked_tap_positions_m') ? rawCfg.linked_tap_positions_m : null, linkedTot);
    if (linkedTaps === undefined) return null;

    return {
      station_label: label,
      antenna_type: ant,
      band: band,
      frequency_mhz: freq,
      height_m: heightM,
      power_watts: power,
      mode: mode,
      ground_type: gnd,
      propagation_mode: prop,
      feedline_type: feed,
      feedline_length_m: feedLen,
      wire_gauge: wire,
      azimuth_deg: ((azRaw % 360) + 360) % 360,
      yagi_elements: yagiEl,
      radial_count: radials,
      apex_angle_deg: apex,
      nvis_reflector: nvisRef,
      loop_orientation: loopOrient,
      velocity_factor: vf,
      system_z0_ohm: z0,
      sweep_points: sweepPts,
      grid_step_deg: gridStep,
      yagi_match_ratio: yagiMatch,
      yagi_custom_elements: yagiCustom,
      linked_feed_mode: linkedMode,
      linked_total_length_m: linkedTot,
      linked_active_length_m: linkedAct,
      linked_insulator_gap_m: linkedGap,
      linked_tap_positions_m: linkedTaps
    };
  }

  function sanitizeDesignRecord(raw, fallbackCfg, forcedId) {
    if (!isPlainObj(raw) || hasForbiddenOwnKey(raw)) return null;
    var id = forcedId !== null && forcedId !== undefined ? forcedId : raw.id;
    if (!isSafeId(id)) return null;
    if (raw.kind !== undefined && raw.kind !== 'antenna-design') return null;
    if (raw.schema_version !== undefined && raw.schema_version !== '1.0.0') return null;
    if (typeof raw.name !== 'string') return null;
    var name = raw.name.trim();
    if (!NAME_RE.test(name)) return null;
    var desc = raw.description === undefined ? '' : raw.description;
    if (!isValidAsciiDesc(desc)) return null;
    var tagsIn = raw.tags === undefined || raw.tags === null ? [] : raw.tags;
    if (!Array.isArray(tagsIn) || tagsIn.length > 12) return null;
    var tags = [];
    var seenTags = new Set();
    for (var i = 0; i < tagsIn.length; i++) {
      var tg = tagsIn[i];
      if (typeof tg !== 'string' || !TAG_RE.test(tg)) return null;
      if (!seenTags.has(tg)) { seenTags.add(tg); tags.push(tg); }
    }
    var derived = raw.derived_from === undefined ? null : raw.derived_from;
    if (derived !== null && !isSafeId(derived)) return null;
    var now = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
    var created = raw.created_utc === undefined || raw.created_utc === null ? now : raw.created_utc;
    var updated = raw.updated_utc === undefined || raw.updated_utc === null ? now : raw.updated_utc;
    if (!isValidUtc(created) || !isValidUtc(updated)) return null;
    var cfg = sanitizeConfig(raw.config, fallbackCfg);
    if (!cfg) return null;
    return {
      schema_version: '1.0.0',
      kind: 'antenna-design',
      id: id,
      name: name,
      description: desc,
      tags: tags,
      derived_from: derived,
      created_utc: created,
      updated_utc: updated,
      config: cfg
    };
  }

  function rebuildDesignsList() {
    var base = Array.isArray(state.bundle.designs) ? state.bundle.designs.slice() : [];
    var byId = nullMap();
    var predefined = [];
    var custom = [];
    var deletedSet = new Set(state.liveConnected ? [] : readLocalArray(STORAGE_DELETED_KEY).filter(isSafeId));

    base.forEach(function (d) {
      if (!isPlainObj(d) || !isSafeId(d.id) || typeof d.name !== 'string' || !isPlainObj(d.config)) return;
      if (!d.readonly && deletedSet.has(d.id)) return;
      byId[d.id] = d;
      if (d.readonly) predefined.push(d);
      else custom.push(d);
    });

    if (!state.liveConnected) {
      var localCustoms = readLocalArray(STORAGE_CUSTOM_KEY);
      localCustoms.forEach(function (d) {
        var clean = sanitizeDesignRecord(d, null, null);
        if (!clean || (byId[clean.id] && byId[clean.id].readonly)) return;
        var rec = Object.assign(clean, { source: 'custom', readonly: false, local_only: true });
        if (byId[rec.id]) {
          custom = custom.filter(function (x) { return x.id !== rec.id; });
        }
        byId[rec.id] = rec;
        custom.push(rec);
      });
    }

    custom.sort(function (a, b) { return a.name.toLowerCase().localeCompare(b.name.toLowerCase()); });
    state.designs = predefined.concat(custom);
    state.designsById = byId;
    if (state.activeDesignId && (!isSafeId(state.activeDesignId) || !byId[state.activeDesignId])) {
      state.activeDesignId = null;
    }
    if (state.originDesignId && (!isSafeId(state.originDesignId) || !byId[state.originDesignId])) {
      state.originDesignId = null;
    }
  }

  // --- Theme Controller (Light / Dark / System with OS fallback) ---
  var mediaQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

  function resolveTheme(mode) {
    if (mode === 'light' || mode === 'dark') return mode;
    if (mediaQuery && typeof mediaQuery.matches === 'boolean') {
      return mediaQuery.matches ? 'dark' : 'light';
    }
    return state.bundle.system_theme === 'dark' ? 'dark' : 'light';
  }

  function applyTheme(mode, persist) {
    var resolved = resolveTheme(mode);
    document.documentElement.setAttribute('data-theme', resolved);
    if (persist) {
      try { localStorage.setItem(STORAGE_THEME_KEY, mode); } catch (_e) {}
    }
    ['light', 'dark', 'system'].forEach(function (m) {
      var btn = $('theme-btn-' + m);
      if (!btn) return;
      var active = m === mode;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    rerenderAllCharts();
  }

  function initTheme() {
    var saved = 'system';
    try {
      var v = localStorage.getItem(STORAGE_THEME_KEY);
      if (v === 'light' || v === 'dark' || v === 'system') saved = v;
    } catch (_e) {}
    applyTheme(saved, false);
    ['light', 'dark', 'system'].forEach(function (m) {
      var btn = $('theme-btn-' + m);
      if (btn) btn.addEventListener('click', function () { applyTheme(m, true); });
    });
    if (mediaQuery && mediaQuery.addEventListener) {
      mediaQuery.addEventListener('change', function () {
        var cur = 'system';
        try { cur = localStorage.getItem(STORAGE_THEME_KEY) || 'system'; } catch (_e) {}
        if (cur === 'system') applyTheme('system', false);
      });
    }
  }

  function activePowerScale() {
    var base = state.primary.config.power_watts || 100;
    var cur = state.powerOverrideW !== null ? state.powerOverrideW : base;
    return Math.max(0.001, cur / base);
  }

  function activeAvgScale() {
    var catModes = state.bundle.catalog.modes;
    var baseMode = catModes[state.primary.config.mode];
    var curMode = catModes[state.modeOverride || state.primary.config.mode] || baseMode;
    return activePowerScale() * (curMode.pep_to_avg / Math.max(0.01, baseMode.pep_to_avg));
  }

  // --- Populate Static Selectors & Preset Rows ---
  function fillSelect(sel, entries) {
    clearEl(sel);
    entries.forEach(function (pair) {
      var opt = document.createElement('option');
      opt.value = pair[0];
      opt.textContent = pair[1];
      sel.appendChild(opt);
    });
  }

  function populateControls() {
    var cat = state.bundle.catalog;
    var antEntries = Object.keys(cat.antennas).map(function (k) { return [k, cat.antennas[k].name]; });
    var bandEntries = Object.keys(cat.bands).map(function (k) { return [k, k + ' (' + cat.bands[k].min_mhz + '-' + cat.bands[k].max_mhz + ')']; });
    var propEntries = Object.keys(cat.propagation_modes).map(function (k) { return [k, cat.propagation_modes[k].name]; });
    var gndEntries = Object.keys(cat.grounds).map(function (k) { return [k, cat.grounds[k].name]; });
    var modeEntries = Object.keys(cat.modes).map(function (k) { return [k, k + ' (' + Math.round(cat.modes[k].pep_to_avg * 100) + '%)']; });
    var feedEntries = Object.keys(cat.feedlines).map(function (k) { return [k, cat.feedlines[k].name]; });
    var wireEntries = Object.keys(cat.wires).map(function (k) { return [k, cat.wires[k].name]; });

    fillSelect($('ctrl-antenna'), antEntries);
    fillSelect($('ctrl-band'), bandEntries);
    fillSelect($('ctrl-propagation'), propEntries);
    fillSelect($('ctrl-ground'), gndEntries);
    fillSelect($('ctrl-mode'), modeEntries);
    fillSelect($('ctrl-feedline'), feedEntries);

    fillSelect($('ed-antenna'), antEntries);
    fillSelect($('ed-band'), bandEntries);
    fillSelect($('ed-propagation'), propEntries);
    fillSelect($('ed-ground'), gndEntries);
    fillSelect($('ed-mode'), modeEntries);
    fillSelect($('ed-feedline'), feedEntries);
    fillSelect($('ed-wire'), wireEntries);

    var bandKeys = Object.keys(cat.bands).sort(function (a, b) {
      return Number(cat.bands[b].min_mhz) - Number(cat.bands[a].min_mhz);
    });
    var bandFilterEntries = [['', 'All Bands']].concat(bandKeys.map(function (k) { return [k, k]; }));
    fillSelect($('filter-design-band'), bandFilterEntries);
    fillSelect($('filter-design-type'), [['', 'All Types']].concat(antEntries));
    fillSelect($('lib-filter-band'), bandFilterEntries);

    var pRow = $('power-preset-row');
    while (pRow.children.length > 1) pRow.removeChild(pRow.lastChild);
    (cat.power_presets_w || [5, 20, 100, 500, 1500]).forEach(function (pw) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'btn';
      b.textContent = pw + ' W';
      b.dataset.powerW = String(pw);
      b.addEventListener('click', function () {
        state.powerOverrideW = pw;
        $('ctrl-power').value = String(pw);
        updatePowerScaledViews();
        updateCliPreview();
      });
      pRow.appendChild(b);
    });
  }

  function renderDesignDropdown() {
    var sel = $('ctrl-design-preset');
    clearEl(sel);
    var presets = state.bundle.library_presets || nullMap();
    var catAnts = state.bundle.catalog.antennas;

    if (!state.activeDesignId) {
      var adhoc = document.createElement('option');
      adhoc.value = '__adhoc__';
      var cfg = state.primary.config;
      adhoc.textContent = 'Unsaved / Ad-Hoc (' + (catAnts[cfg.antenna_type] ? catAnts[cfg.antenna_type].short_name : cfg.antenna_type) + ', ' + cfg.band + ', ' + cfg.frequency_mhz.toFixed(3) + ' MHz)';
      sel.appendChild(adhoc);
    }

    function appendGroup(label, items, frag) {
      if (!items.length) return;
      var grp = document.createElement('optgroup');
      grp.label = label;
      items.forEach(function (d) {
        var opt = document.createElement('option');
        opt.value = d.id;
        var hasSim = !!(presets[d.id] || state.localPresets[d.id]);
        var suffix = (!state.liveConnected && !hasSim) ? ' [config only]' : '';
        opt.textContent = d.name + ' (' + d.config.band + ', ' + Number(d.config.frequency_mhz).toFixed(3) + ' MHz, ' + d.config.power_watts + ' W)' + suffix;
        grp.appendChild(opt);
      });
      frag.appendChild(grp);
    }

    var frag = document.createDocumentFragment();
    var fBand = $('filter-design-band') ? $('filter-design-band').value : '';
    var fType = $('filter-design-type') ? $('filter-design-type').value : '';
    var filtered = state.designs.filter(function (d) {
      if (fBand && d.config.band !== fBand) return false;
      if (fType && d.config.antenna_type !== fType) return false;
      return true;
    });
    var active = state.activeDesignId ? state.designsById[state.activeDesignId] : null;
    if (active && !filtered.some(function (d) { return d.id === active.id; })) {
      appendGroup('Current Design', [active], frag);
    }
    appendGroup('Custom Designs', filtered.filter(function (d) { return !d.readonly; }), frag);
    var preFiltered = filtered.filter(function (d) { return d.readonly; });
    var byBand = nullMap();
    preFiltered.forEach(function (d) {
      var b = d.config.band;
      if (!byBand[b]) byBand[b] = [];
      byBand[b].push(d);
    });
    var catBands = state.bundle.catalog.bands;
    Object.keys(byBand).sort(function (a, b) {
      var ma = hasOwnKey(catBands, a) ? Number(catBands[a].min_mhz || 0) : 0;
      var mb = hasOwnKey(catBands, b) ? Number(catBands[b].min_mhz || 0) : 0;
      return mb - ma;
    }).forEach(function (b) {
      appendGroup(b + ' Band (' + byBand[b].length + ')', byBand[b], frag);
    });
    sel.appendChild(frag);
    sel.value = state.activeDesignId || '__adhoc__';

    var isReadonly = !active || !!active.readonly;
    $('btn-design-edit').disabled = isReadonly;
    $('btn-design-delete').disabled = isReadonly;
    $('btn-design-edit').title = isReadonly ? 'Duplicate a predefined design to edit a custom copy' : 'Edit ' + active.name;
    $('btn-design-delete').title = isReadonly ? 'Predefined defaults are read-only; only custom designs can be deleted' : 'Delete ' + active.id + '.json';

    if (active) {
      var origin = active.readonly ? 'Predefined (read-only)' : (active.local_only ? 'Custom (browser storage)' : 'Custom (designs/' + active.id + '.json)');
      var derived = active.derived_from ? ' | Derived from: ' + active.derived_from : '';
      var desc = active.description ? ' -- ' + active.description : '';
      setNotice(origin + derived + desc, false);
    }

    // Refresh comparison dropdown inside editor.
    var cmpSel = $('ed-compare-id');
    if (cmpSel) {
      var prev = cmpSel.value;
      var entries = [['', 'None']].concat(state.designs.map(function (d) {
        return [d.id, d.name + ' (' + d.config.band + ')'];
      }));
      fillSelect(cmpSel, entries);
      cmpSel.value = prev;
    }
  }

  function syncFormFromConfig(cfg) {
    $('ctrl-antenna').value = cfg.antenna_type;
    $('ctrl-band').value = cfg.band;
    $('ctrl-freq').value = Number(cfg.frequency_mhz).toFixed(3);
    $('ctrl-propagation').value = cfg.propagation_mode;
    $('ctrl-ground').value = cfg.ground_type;
    $('ctrl-height').value = String(cfg.height_m);
    $('ctrl-power').value = String(state.powerOverrideW !== null ? state.powerOverrideW : cfg.power_watts);
    $('ctrl-mode').value = state.modeOverride || cfg.mode;
    $('ctrl-feedline').value = cfg.feedline_type;
    setMeterHint('ctrl-height', 'hint-ctrl-height', '= ', 1);
    updateCliPreview();
  }

  function updateCliPreview() {
    var parts = ['python3 scripts/antenna_designer.py'];
    if (isSafeId(state.activeDesignId)) {
      parts.push('--design', state.activeDesignId);
    } else {
      var cat = state.bundle.catalog;
      var cfg = state.primary.config;
      var ant = hasOwnKey(cat.antennas, $('ctrl-antenna').value) ? $('ctrl-antenna').value : cfg.antenna_type;
      var band = hasOwnKey(cat.bands, $('ctrl-band').value) ? $('ctrl-band').value : cfg.band;
      var freq = Number($('ctrl-freq').value);
      var prop = hasOwnKey(cat.propagation_modes, $('ctrl-propagation').value) ? $('ctrl-propagation').value : cfg.propagation_mode;
      var gnd = hasOwnKey(cat.grounds, $('ctrl-ground').value) ? $('ctrl-ground').value : cfg.ground_type;
      var h = Number($('ctrl-height').value);
      var pwr = Number($('ctrl-power').value);
      var mode = hasOwnKey(cat.modes, $('ctrl-mode').value) ? $('ctrl-mode').value : cfg.mode;
      var feed = hasOwnKey(cat.feedlines, $('ctrl-feedline').value) ? $('ctrl-feedline').value : cfg.feedline_type;
      parts.push(
        '--antenna', ant,
        '--band', band,
        '--freq', String(isFinite(freq) && freq > 0 ? freq : 7.15),
        '--propagation', prop,
        '--ground', gnd,
        '--height-m', String(isFinite(h) && h >= 0 ? h : 10),
        '--power', String(isFinite(pwr) && pwr > 0 ? pwr : 100),
        '--mode', mode,
        '--feedline', feed
      );
    }
    if (state.linkedActiveOverride !== null) {
      parts.push('--linked-active-m', Number(state.linkedActiveOverride).toFixed(2));
    }
    parts.push('--bundle-library');
    $('cli-command-preview').textContent = parts.join(' ');
  }

  // --- Design Editor (New / Edit / Duplicate) ---
  function updateBandHint() {
    var b = state.bundle.catalog.bands[$('ed-band').value];
    if (!b) return;
    $('ed-band-hint').textContent = b.min_mhz + ' - ' + b.max_mhz + ' MHz | max ' + b.max_power_w + ' W ' + b.power_basis;
  }

  function syncEditorTopologyFields() {
    var topo = $('ed-antenna').value;
    var anyVisible = false;
    Array.prototype.forEach.call(document.querySelectorAll('#ed-topo-group [data-topo]'), function (el) {
      var show = el.getAttribute('data-topo') === topo;
      el.classList.toggle('hidden', !show);
      if (show) anyVisible = true;
    });
    $('ed-topo-group').classList.toggle('hidden', !anyVisible);
  }

  function openEditor(mode, sourceDesign) {
    state.editor.mode = mode;
    state.editor.heightUnit = 'm';
    $('ed-height-unit').value = 'm';
    setEditorError('');

    var src = sourceDesign || (state.activeDesignId ? state.designsById[state.activeDesignId] : null);
    var cfg = src ? src.config : Object.assign({}, state.primary.config, {
      antenna_type: $('ctrl-antenna').value || state.primary.config.antenna_type,
      band: $('ctrl-band').value || state.primary.config.band,
      frequency_mhz: Number($('ctrl-freq').value) || state.primary.config.frequency_mhz,
      propagation_mode: $('ctrl-propagation').value || state.primary.config.propagation_mode,
      ground_type: $('ctrl-ground').value || state.primary.config.ground_type,
      height_m: isFinite(Number($('ctrl-height').value)) ? Number($('ctrl-height').value) : state.primary.config.height_m,
      power_watts: Number($('ctrl-power').value) || state.primary.config.power_watts,
      mode: $('ctrl-mode').value || state.primary.config.mode,
      feedline_type: $('ctrl-feedline').value || state.primary.config.feedline_type
    });
    var ids = existingIdSet();

    if (mode === 'create') {
      $('editor-title').textContent = 'New Antenna Design';
      $('editor-source-badge').textContent = 'new';
      $('ed-name').value = '';
      $('ed-id').value = slugify('custom-' + cfg.band + '-' + cfg.antenna_type, ids);
      $('ed-id').disabled = false;
      $('ed-station-label').value = 'SYNTH-CUSTOM-' + String(ids.size + 1).padStart(2, '0');
      $('ed-tags').value = cfg.band.toLowerCase().replace('.', '-') + ', custom';
      $('ed-description').value = '';
      state.editor.idTouched = false;
      state.editor.derivedFrom = null;
    } else if (mode === 'duplicate') {
      var baseName = src ? src.name : state.primary.summary.antenna_name;
      var baseId = src ? src.id : cfg.antenna_type + '-' + cfg.band;
      var newId = slugify(baseId + '-copy', ids);
      $('editor-title').textContent = 'Duplicate Antenna Design';
      $('editor-source-badge').textContent = 'duplicate';
      $('ed-name').value = (baseName.slice(0, 72) + ' (Copy)').trim();
      $('ed-id').value = newId;
      $('ed-id').disabled = false;
      $('ed-station-label').value = 'SYNTH-' + newId.toUpperCase().slice(0, 48);
      $('ed-tags').value = (src && src.tags ? src.tags : []).join(', ');
      $('ed-description').value = src && src.description ? src.description : '';
      state.editor.idTouched = false;
      state.editor.derivedFrom = src ? src.id : null;
    } else {
      $('editor-title').textContent = 'Edit Antenna Design';
      $('editor-source-badge').textContent = src.local_only ? 'local' : 'custom';
      $('ed-name').value = src.name;
      $('ed-id').value = src.id;
      $('ed-id').disabled = true;
      $('ed-station-label').value = cfg.station_label;
      $('ed-tags').value = (src.tags || []).join(', ');
      $('ed-description').value = src.description || '';
      state.editor.idTouched = true;
      state.editor.derivedFrom = src.derived_from || null;
    }

    state.editor.sourceConfig = JSON.parse(JSON.stringify(cfg));
    $('ed-antenna').value = cfg.antenna_type;
    $('ed-band').value = cfg.band;
    $('ed-freq').value = Number(cfg.frequency_mhz).toFixed(3);
    $('ed-propagation').value = cfg.propagation_mode;
    $('ed-power').value = String(cfg.power_watts);
    $('ed-mode').value = cfg.mode;
    $('ed-height').value = String(cfg.height_m);
    $('ed-ground').value = cfg.ground_type;
    $('ed-azimuth').value = String(cfg.azimuth_deg || 0);
    $('ed-wire').value = cfg.wire_gauge;
    $('ed-feedline').value = cfg.feedline_type;
    $('ed-feedline-len').value = String(cfg.feedline_length_m);
    $('ed-vf').value = String(cfg.velocity_factor);
    $('ed-z0').value = String(cfg.system_z0_ohm);
    $('ed-yagi-el').value = String(cfg.yagi_elements || 3);
    $('ed-yagi-match').value = (cfg.antenna_type === 'yagi' && state.yagiDraftDirty && $('yb-match')) ? $('yb-match').value : (cfg.yagi_match_ratio || '1:2');
    $('ed-linked-mode').value = cfg.linked_feed_mode || 'end_fed';
    var ls = state.primary.geometry && state.primary.geometry.linked_summary;
    $('ed-linked-total').value = cfg.linked_total_length_m != null ? String(cfg.linked_total_length_m) : (cfg.antenna_type === 'linked_wire' && ls ? String(ls.total_length_m) : '');
    $('ed-linked-active').value = cfg.linked_active_length_m != null ? String(cfg.linked_active_length_m) : (cfg.antenna_type === 'linked_wire' && ls ? String(ls.active_length_m) : '');
    $('ed-linked-gap').value = String(cfg.linked_insulator_gap_m != null ? cfg.linked_insulator_gap_m : 0.025);
    $('ed-radials').value = String(cfg.radial_count || 16);
    $('ed-apex').value = String(cfg.apex_angle_deg || 120);
    $('ed-nvis-ref').value = cfg.nvis_reflector ? 'true' : 'false';
    $('ed-loop-orient').value = cfg.loop_orientation || 'horizontal';
    $('ed-sweep-points').value = String(cfg.sweep_points || 101);
    $('ed-grid-step').value = String(cfg.grid_step_deg || 5);
    $('ed-compare-id').value = '';

    updateBandHint();
    updateEditorHeightHint();
    setMeterHint('ed-feedline-len', 'hint-ed-feedline', '= ', 1);
    setMeterHint('ed-linked-total', 'hint-ed-linked-total', '= ', 2);
    setMeterHint('ed-linked-active', 'hint-ed-linked-active', '= ', 2);
    syncEditorTopologyFields();
    $('design-editor-panel').classList.remove('hidden');
    if ($('design-editor-panel').scrollIntoView) {
      $('design-editor-panel').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  function closeEditor() {
    setEditorError('');
    $('design-editor-panel').classList.add('hidden');
  }

  function readAndValidateEditor() {
    var name = $('ed-name').value.trim();
    var id = $('ed-id').value.trim().toLowerCase();
    var label = $('ed-station-label').value.trim() || 'SYNTH-CUSTOM-01';
    var desc = $('ed-description').value;
    var tagsRaw = $('ed-tags').value.split(',').map(function (t) { return t.trim().toLowerCase(); }).filter(Boolean);

    if (!NAME_RE.test(name)) return { error: 'Design Name must be 1 to 80 printable ASCII characters (no < or >).' };
    if (!ID_RE.test(id)) return { error: 'Design ID must be a lowercase slug (1-63 chars, [a-z0-9-], starting with letter or digit).' };
    if (state.editor.mode !== 'edit' && state.designsById[id]) {
      return { error: 'Design ID "' + id + '" already exists. Choose a unique slug.' };
    }
    if (!/^[A-Za-z0-9 _.-]{1,64}$/.test(label)) {
      return { error: 'Station Label must match [A-Za-z0-9 _.-] (1 to 64 chars).' };
    }
    if (!isValidAsciiDesc(desc)) {
      return { error: 'Description must be printable ASCII up to 500 characters.' };
    }
    for (var i = 0; i < tagsRaw.length; i++) {
      if (!TAG_RE.test(tagsRaw[i])) return { error: 'Invalid tag "' + tagsRaw[i] + '". Use lowercase letters, digits, and hyphens.' };
    }
    if (tagsRaw.length > 12) return { error: 'At most 12 tags are allowed.' };

    var ant = $('ed-antenna').value;
    var band = $('ed-band').value;
    var bInfo = state.bundle.catalog.bands[band];
    var freq = Number($('ed-freq').value);
    var power = Number($('ed-power').value);
    var hRaw = Number($('ed-height').value);
    var heightM = state.editor.heightUnit === 'ft' ? Number((hRaw * FEET_TO_M).toFixed(3)) : hRaw;
    var gnd = $('ed-ground').value;
    var minH = (ant === 'vertical' || gnd === 'free_space') ? 0 : 0.1;

    if (!isFinite(freq) || freq < bInfo.min_mhz * 0.5 || freq > bInfo.max_mhz * 2.0) {
      return { error: 'Frequency must be between ' + (bInfo.min_mhz * 0.5).toFixed(3) + ' and ' + (bInfo.max_mhz * 2.0).toFixed(3) + ' MHz for ' + band + '.' };
    }
    if (!isFinite(power) || power <= 0 || power > 1500) return { error: 'TX Power PEP must be between 0.1 and 1500 W.' };
    if (!isFinite(heightM) || heightM < minH || heightM > 300) return { error: 'Height must be between ' + minH + ' and 300 m.' };

    var feedLen = Number($('ed-feedline-len').value);
    var vf = Number($('ed-vf').value);
    var z0 = Number($('ed-z0').value);
    var sweepPts = parseInt($('ed-sweep-points').value, 10);
    var gridStep = parseInt($('ed-grid-step').value, 10);
    var yagiEl = parseInt($('ed-yagi-el').value, 10);
    var radials = parseInt($('ed-radials').value, 10);
    var apex = Number($('ed-apex').value);
    var az = ((Number($('ed-azimuth').value) || 0) % 360 + 360) % 360;

    if (!isFinite(feedLen) || feedLen < 0 || feedLen > 500) return { error: 'Feedline length must be 0 to 500 m.' };
    if (!isFinite(vf) || vf < 0.5 || vf > 1.0) return { error: 'Velocity factor must be 0.50 to 1.00.' };
    if (!isFinite(z0) || z0 < 10 || z0 > 600) return { error: 'Reference Z0 must be 10 to 600 ohm.' };
    if (!isFinite(sweepPts) || sweepPts < 21 || sweepPts > 401) return { error: 'Sweep points must be 21 to 401.' };
    if ([3, 5, 6, 10].indexOf(gridStep) < 0) return { error: '3D grid step must be 3, 5, 6, or 10.' };
    if (!isFinite(yagiEl) || yagiEl < 2 || yagiEl > 8) return { error: 'Yagi elements must be 2 to 8.' };
    if (!isFinite(radials) || radials < 1 || radials > 120) return { error: 'Radial count must be 1 to 120.' };
    if (!isFinite(apex) || apex < 60 || apex > 175) return { error: 'Apex angle must be 60 to 175 deg.' };

    var now = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
    var record = {
      schema_version: '1.0.0',
      kind: 'antenna-design',
      id: id,
      name: name,
      description: desc,
      tags: Array.from(new Set(tagsRaw)),
      derived_from: state.editor.derivedFrom || null,
      created_utc: now,
      updated_utc: now,
      config: {
        station_label: label,
        antenna_type: ant,
        band: band,
        frequency_mhz: freq,
        height_m: heightM,
        power_watts: power,
        mode: $('ed-mode').value,
        ground_type: gnd,
        propagation_mode: $('ed-propagation').value,
        feedline_type: $('ed-feedline').value,
        feedline_length_m: feedLen,
        wire_gauge: $('ed-wire').value,
        azimuth_deg: az,
        yagi_elements: yagiEl,
        radial_count: radials,
        apex_angle_deg: apex,
        nvis_reflector: $('ed-nvis-ref').value === 'true',
        loop_orientation: $('ed-loop-orient').value,
        velocity_factor: vf,
        system_z0_ohm: z0,
        sweep_points: sweepPts,
        grid_step_deg: gridStep
      }
    };
    var srcCfg = state.editor.sourceConfig;
    if (ant === 'yagi') {
      record.config.yagi_match_ratio = $('ed-yagi-match').value || '1:2';
      if (state.yagiDraftDirty && Array.isArray(state.yagiDraft) && state.yagiDraft.length >= 2) {
        record.config.yagi_custom_elements = state.yagiDraft.map(function (el) { return Object.assign({}, el); });
        record.config.yagi_elements = Math.max(2, Math.min(8, state.yagiDraft.length));
      } else if (srcCfg && Array.isArray(srcCfg.yagi_custom_elements) && srcCfg.yagi_custom_elements.length >= 2) {
        if (yagiEl === Math.max(2, Math.min(8, srcCfg.yagi_custom_elements.length))) {
          record.config.yagi_custom_elements = srcCfg.yagi_custom_elements.map(function (el) { return Object.assign({}, el); });
        }
      }
    } else if (ant === 'linked_wire') {
      var lMode = $('ed-linked-mode').value === 'center_fed' ? 'center_fed' : 'end_fed';
      var lTotRaw = $('ed-linked-total').value.trim();
      var lActRaw = $('ed-linked-active').value.trim();
      var lGap = Number($('ed-linked-gap').value);
      var lTot = lTotRaw ? Number(lTotRaw) : null;
      var lAct = lActRaw ? Number(lActRaw) : null;
      if (lTot !== null && (!isFinite(lTot) || lTot < 1 || lTot > 160)) return { error: 'Total wire length must be 1 to 160 m.' };
      if (lAct !== null && (!isFinite(lAct) || lAct < 0.5 || lAct > 160)) return { error: 'Active length must be 0.5 to 160 m.' };
      if (lTot !== null && lAct !== null && lAct > lTot) return { error: 'Active length cannot exceed total wire length.' };
      if (!isFinite(lGap) || lGap < 0.005 || lGap > 0.25) return { error: 'Insulator gap must be 0.005 to 0.25 m.' };
      record.config.linked_feed_mode = lMode;
      if (lTot !== null) record.config.linked_total_length_m = lTot;
      if (lAct !== null) record.config.linked_active_length_m = lAct;
      record.config.linked_insulator_gap_m = lGap;
      if (srcCfg && Array.isArray(srcCfg.linked_tap_positions_m)) {
        var taps = srcCfg.linked_tap_positions_m.filter(function (t) { return lTot === null || t <= lTot + 1e-6; });
        if (taps.length) record.config.linked_tap_positions_m = taps;
      }
    }
    return { record: record, compareId: $('ed-compare-id').value || '' };
  }

  function saveDesign(andSimulate) {
    var parsed = readAndValidateEditor();
    if (parsed.error) { setEditorError(parsed.error); return; }
    var rec = parsed.record;
    setEditorError('');

    if (state.liveConnected) {
      var isEdit = state.editor.mode === 'edit';
      var url = (isEdit ? '/api/designs/' + encodeURIComponent(rec.id) : '/api/designs') + '?simulate=' + (andSimulate && !parsed.compareId ? '1' : '0');
      fetch(url, {
        method: isEdit ? 'PUT' : 'POST',
        headers: apiHeaders(true),
        body: JSON.stringify(rec)
      })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
        .then(function (res) {
          if (!res.ok) { setEditorError(res.body.error || 'Failed to save design.'); return; }
          state.bundle.designs = res.body.designs;
          var localSyncOk = removeLocalDesignIds(new Set([rec.id])) && syncServerDesignsToLocal(res.body.designs, null);
          rebuildDesignsList();
          pruneRemovedPresets();
          closeEditor();
          if (res.body.payload) {
            applyBundleUpdate(res.body.payload);
          } else if (andSimulate) {
            runLiveSimulationForDesign(rec.id, parsed.compareId);
          } else {
            renderDesignDropdown();
            renderLibraryTable();
          }
          setNotice(
            localSyncOk
              ? 'Saved designs/' + rec.id + '.json'
              : 'Saved designs/' + rec.id + '.json, but failed to clear matching browser storage cache.',
            !localSyncOk
          );
        })
        .catch(function () { setEditorError('Lost connection to local server.'); });
      return;
    }

    // Also reject offline saves beyond MAX_LOCAL_CUSTOM_DESIGNS.
    var local = readLocalArray(STORAGE_CUSTOM_KEY).filter(function (d) { return d && d.id !== rec.id; });
    if (local.length >= MAX_LOCAL_CUSTOM_DESIGNS) {
      setEditorError('Custom design limit (' + MAX_LOCAL_CUSTOM_DESIGNS + ') reached. Delete unused designs first.');
      return;
    }
    local.push(Object.assign({}, rec, { source: 'custom', readonly: false, local_only: true }));
    if (!writeLocalJson(STORAGE_CUSTOM_KEY, local)) {
      setEditorError('Failed to save design to browser storage (storage unavailable or quota exceeded).');
      return;
    }
    var deleted = readLocalArray(STORAGE_DELETED_KEY).filter(function (x) { return x !== rec.id; });
    writeLocalJson(STORAGE_DELETED_KEY, deleted);
    // Drop stale cached simulation if editing an existing custom design offline.
    if (state.bundle.library_presets && state.bundle.library_presets[rec.id]) {
      delete state.bundle.library_presets[rec.id];
    }
    rebuildDesignsList();
    state.activeDesignId = rec.id;
    state.originDesignId = rec.id;
    closeEditor();
    syncFormFromConfig(rec.config);
    renderDesignDropdown();
    renderLibraryTable();
    renderExportPreview();
    setNotice(
      andSimulate
        ? 'Saved "' + rec.name + '" in browser storage. Run serve_dashboard.py or CLI to recompute EM pattern.'
        : 'Saved "' + rec.name + '" in browser storage. Click Export JSON to save ' + rec.id + '.json.',
      false
    );
  }

  function isDeleteConfirmed() {
    var inp = $('input-delete-confirm');
    return !!inp && inp.value.trim() === 'yes';
  }

  function closeDeleteModal() {
    state.pendingDeleteId = null;
    $('input-delete-confirm').value = '';
    $('btn-delete-confirm').disabled = true;
    $('delete-modal-backdrop').classList.add('hidden');
  }

  function openDeleteModal(rec) {
    state.pendingDeleteId = rec.id;
    var loc = state.liveConnected
      ? 'designs/' + rec.id + '.json (permanent disk deletion)'
      : (rec.local_only ? 'browser localStorage' : rec.id + '.json (hidden in offline view)');
    $('delete-modal-meta').textContent = loc;
    $('delete-modal-desc').textContent = state.liveConnected
      ? 'You are about to permanently delete "' + rec.name + '" (designs/' + rec.id + '.json). This cannot be undone.'
      : 'You are about to remove custom design "' + rec.name + '" (' + rec.id + '.json) from this dashboard.';
    var inp = $('input-delete-confirm');
    inp.value = '';
    $('btn-delete-confirm').disabled = true;
    $('delete-modal-backdrop').classList.remove('hidden');
    if (inp.focus) inp.focus();
  }

  function deleteDesign(id) {
    var rec = state.designsById[id];
    if (!rec) return;
    if (rec.readonly) {
      setNotice('Predefined designs are read-only. Duplicate to create an editable/deletable copy.', true);
      return;
    }
    openDeleteModal(rec);
  }

  function executeDeleteDesign(id) {
    var rec = state.designsById[id];
    if (!rec || rec.readonly) return;
    if (state.liveConnected) {
      fetch('/api/designs/' + encodeURIComponent(id), { method: 'DELETE', headers: apiHeaders(false) })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
        .then(function (res) {
          if (!res.ok) { setNotice(res.body.error || 'Delete failed.', true); return; }
          state.bundle.designs = res.body.designs;
          if (state.bundle.library_presets) delete state.bundle.library_presets[id];
          delete state.localPresets[id];
          var localCleared = syncServerDesignsToLocal(res.body.designs, id);
          rebuildDesignsList();
          pruneRemovedPresets();
          if (res.body.payload) {
            applyBundleUpdate(res.body.payload);
          } else {
            renderDesignDropdown();
            renderLibraryTable();
          }
          setNotice(
            localCleared
              ? 'Deleted designs/' + id + '.json'
              : 'Deleted designs/' + id + '.json, but failed to remove matching browser storage copy.',
            !localCleared
          );
        })
        .catch(function () { setNotice('Lost connection to local server.', true); });
      return;
    }

    var local = readLocalArray(STORAGE_CUSTOM_KEY).filter(function (d) { return d && d.id !== id; });
    if (!writeLocalJson(STORAGE_CUSTOM_KEY, local)) {
      setNotice('Failed to remove "' + rec.name + '" from browser storage (storage unavailable).', true);
      return;
    }
    var wasEmbedded = (state.bundle.designs || []).some(function (d) { return d && d.id === id; });
    if (wasEmbedded) {
      var deleted = readLocalArray(STORAGE_DELETED_KEY);
      if (deleted.indexOf(id) < 0) deleted.push(id);
      if (!writeLocalJson(STORAGE_DELETED_KEY, deleted)) {
        setNotice('Failed to persist offline removal state for "' + rec.name + '" in browser storage.', true);
        return;
      }
    }
    if (state.bundle.library_presets) delete state.bundle.library_presets[id];
    delete state.localPresets[id];
    var wasActive = state.activeDesignId === id;
    rebuildDesignsList();
    if (wasActive) {
      state.activeDesignId = state.designs.length ? state.designs[0].id : null;
      if (state.activeDesignId && state.bundle.library_presets && state.bundle.library_presets[state.activeDesignId]) {
        selectDesign(state.activeDesignId);
      }
    }
    renderDesignDropdown();
    renderLibraryTable();
    renderExportPreview();
    if (wasEmbedded && isSafeId(id)) {
      setNotice('Hidden offline. To delete the file on disk and remove the embedded copy, run: python3 scripts/antenna_designer.py --delete-design ' + id + ' and regenerate dashboard.html.', false);
    } else {
      setNotice('Removed "' + rec.name + '" from browser storage.', false);
    }
  }

  function exportDesignJson(rec) {
    if (!rec) {
      rec = {
        id: slugify(state.primary.config.antenna_type + '-' + state.primary.config.band),
        name: state.primary.summary.antenna_name + ' (' + state.primary.config.band + ')',
        description: 'Exported from Antenna Designer dashboard.',
        tags: [state.primary.config.band.toLowerCase().replace('.', '-')],
        derived_from: null,
        config: state.primary.config
      };
    }
    downloadText(rec.id + '.json', JSON.stringify(stripRuntime(rec), null, 2) + '\n', 'application/json;charset=utf-8');
  }

  function exportLibraryJson() {
    var customs = state.designs.filter(function (d) { return !d.readonly; });
    var chosen = customs.length ? customs : state.designs;
    var bundle = {
      schema_version: '1.0.0',
      kind: 'antenna-design-bundle',
      exported_utc: new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
      designs: chosen.map(stripRuntime)
    };
    downloadText('antenna-designs-bundle.json', JSON.stringify(bundle, null, 2) + '\n', 'application/json;charset=utf-8');
    setNotice('Exported ' + chosen.length + ' ' + (customs.length ? 'custom' : 'predefined') + ' design(s) to antenna-designs-bundle.json.', false);
  }

  function importDesignFile(file) {
    if (!file) return;
    if (file.size > 256 * 1024) {
      setNotice('Import rejected: file exceeds 256 KB limit.', true);
      return;
    }
    var reader = new FileReader();
    reader.onload = function () {
      var parsed;
      try {
        parsed = JSON.parse(String(reader.result || ''));
      } catch (_e) {
        setNotice('Import failed: invalid JSON syntax.', true);
        return;
      }
      if (state.liveConnected) {
        fetch('/api/designs/import?conflict=rename', {
          method: 'POST',
          headers: apiHeaders(true),
          body: JSON.stringify(parsed)
        })
          .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
          .then(function (res) {
            if (!res.ok) { setNotice('Import failed: ' + (res.body.error || 'invalid file'), true); return; }
            state.bundle.designs = res.body.designs;
            var localImpOk = syncServerDesignsToLocal(res.body.designs, null);
            rebuildDesignsList();
            pruneRemovedPresets();
            renderDesignDropdown();
            renderLibraryTable();
            if (res.body.imported && res.body.imported.length) {
              selectDesign(res.body.imported[0]);
            }
            setNotice(
              localImpOk
                ? 'Imported ' + res.body.count + ' design(s): ' + (res.body.imported || []).join(', ')
                : 'Imported ' + res.body.count + ' design(s), but failed to prune stale browser storage.',
              !localImpOk
            );
          })
          .catch(function () { setNotice('Import failed: server unreachable.', true); });
        return;
      }

      // Offline import into localStorage with strict schema and bound checks.
      var items = [];
      if (isPlainObj(parsed) && parsed.kind === 'antenna-design-bundle' && Array.isArray(parsed.designs)) {
        if (!parsed.designs.length || parsed.designs.length > 100) {
          setNotice('Import failed: bundle must contain 1 to 100 designs.', true);
          return;
        }
        items = parsed.designs;
      } else if (isPlainObj(parsed) && parsed.kind === 'antenna-design' && isPlainObj(parsed.config)) {
        items = [parsed];
      } else if (isPlainObj(parsed) && typeof parsed.antenna_type === 'string') {
        var rawStem = file.name.replace(/\.json$/i, '');
        var rawLabel = typeof parsed.station_label === 'string' && NAME_RE.test(parsed.station_label.trim())
          ? parsed.station_label.trim()
          : (rawStem.replace(/[^ -;=?-~]+/g, ' ').trim().slice(0, 80) || 'Imported Design');
        items = [{
          schema_version: '1.0.0',
          kind: 'antenna-design',
          id: slugify(rawStem),
          name: rawLabel,
          description: 'Imported legacy config.',
          tags: ['imported'],
          config: parsed
        }];
      } else {
        setNotice('Import failed: unrecognized design JSON format.', true);
        return;
      }
      var ids = existingIdSet();
      var local = readLocalArray(STORAGE_CUSTOM_KEY);
      var importedIds = [];
      var fallbackCfg = Object.assign({}, state.primary.config);
      delete fallbackCfg.compare;
      for (var k = 0; k < items.length; k++) {
        var it = items[k];
        if (local.length >= MAX_LOCAL_CUSTOM_DESIGNS) break;
        if (!isPlainObj(it) || !isPlainObj(it.config) || typeof it.config.antenna_type !== 'string') continue;
        if (!isSafeId(it.id)) continue;
        var nid = slugify(it.id, ids);
        var clean = sanitizeDesignRecord(it, fallbackCfg, nid);
        if (!clean) continue;
        ids.add(clean.id);
        local.push(Object.assign(clean, {
          source: 'custom',
          readonly: false,
          local_only: true
        }));
        importedIds.push(clean.id);
      }
      if (!importedIds.length) { setNotice('Import failed: no valid designs found.', true); return; }
      if (!writeLocalJson(STORAGE_CUSTOM_KEY, local)) {
        setNotice('Import failed: could not write to browser storage (quota exceeded or unavailable).', true);
        return;
      }
      rebuildDesignsList();
      renderDesignDropdown();
      renderLibraryTable();
      selectDesign(importedIds[0]);
      setNotice('Imported ' + importedIds.length + ' design(s) into browser storage: ' + importedIds.join(', '), false);
    };
    reader.readAsText(file);
  }

  // --- KPIs, Diagnostics, Tables, Exports ---
  function updatePowerScaledViews() {
    var p = state.primary;
    var s = p.summary;
    var pb = p.power_budget;
    var rf = p.rf_safety;
    var cp = p.current_profile;
    var pScale = activePowerScale();
    var aScale = activeAvgScale();
    var distScale = Math.sqrt(aScale);
    var vScale = Math.sqrt(pScale);

    var txPep = pb.tx_pep_w * pScale;
    var txAvg = pb.tx_avg_w * aScale;
    var eirpW = pb.eirp_pep_w * pScale;
    var eirpDbw = 10 * Math.log10(Math.max(1e-6, eirpW));
    var refW = pb.reflected_pep_w * pScale;
    var radW = pb.radiated_pep_w * pScale;
    var dUnM = rf.uncontrolled_dist_m * distScale;
    var dUnFt = rf.uncontrolled_dist_ft * distScale;
    var dCtM = rf.controlled_dist_m * distScale;
    var dCtFt = rf.controlled_dist_ft * distScale;
    var maxV = cp.max_voltage_peak_v * vScale;

    $('kpi-eirp').textContent = eirpW >= 1000 ? (eirpW / 1000).toFixed(2) + ' kW' : eirpW.toFixed(0) + ' W';
    $('kpi-eirp-sub').textContent = eirpDbw.toFixed(1) + ' dBW | Refl: ' + refW.toFixed(1) + ' W | TX: ' + txPep.toFixed(0) + ' W';

    var mpeEl = $('kpi-mpe');
    mpeEl.textContent = dUnM.toFixed(2) + ' m';
    mpeEl.className = 'kpi-value' + (dUnM > 15 ? ' err' : dUnM > 6 ? ' warn' : '');
    $('kpi-mpe-sub').textContent = dUnFt.toFixed(1) + ' ft unctrl | ' + fmtLen(dCtM, 2, 1) + ' ctrl';

    var tbody = $('table-power').querySelector('tbody');
    clearEl(tbody);
    var curMode = state.modeOverride || p.config.mode;
    var rows = [
      ['TX Output (PEP / Avg)', txPep.toFixed(1) + ' W / ' + txAvg.toFixed(1) + ' W', curMode + ' emission duty weighting'],
      ['Reflected Power (PEP)', refW.toFixed(2) + ' W', 'At input VSWR ' + pb.input_vswr.toFixed(2) + ':1'],
      ['Feedline Matched Loss', pb.feedline_matched_loss_db.toFixed(3) + ' dB', s.feedline_name + ', ' + fmtLen(p.config.feedline_length_m, 1, 1)],
      ['Additional SWR Loss', pb.feedline_swr_loss_db.toFixed(3) + ' dB', 'Exact ARRL line-loss expansion'],
      ['Balun / Unun Loss', pb.transformer_loss_db.toFixed(3) + ' dB', s.transformer_type],
      ['Total System Loss', pb.total_system_loss_db.toFixed(3) + ' dB', 'Line + mismatch + transformer + ground/ohmic'],
      ['Net Radiated Power (PEP)', radW.toFixed(1) + ' W', 'Delivered to far field'],
      ['Peak EIRP (PEP)', eirpW.toFixed(1) + ' W (' + eirpDbw.toFixed(1) + ' dBW)', 'At peak gain ' + s.peak_gain_dbi.toFixed(2) + ' dBi'],
      ['Peak Wire Voltage / Current', maxV.toFixed(0) + ' V pk / ' + (cp.max_current_peak_a * vScale).toFixed(2) + ' A pk', maxV > 1500 ? 'High-voltage insulator caution' : 'Nominal'],
      ['OET-65 MPE Limit (Unctrl / Ctrl)', rf.uncontrolled_mpe_mw_cm2.toFixed(3) + ' / ' + rf.controlled_mpe_mw_cm2.toFixed(3) + ' mW/cm^2', '47 CFR 1.1310 plane-wave equivalent'],
      ['Safe Distance (Uncontrolled)', dUnM.toFixed(2) + ' m (' + dUnFt.toFixed(1) + ' ft)', 'Includes ' + rf.ground_reflection_factor + 'x E-field ground reflection'],
      ['Safe Distance (Controlled)', dCtM.toFixed(2) + ' m (' + dCtFt.toFixed(1) + ' ft)', 'Free-space ref: ' + fmtLen(rf.controlled_fs_dist_m * distScale, 2, 1)]
    ];
    rows.forEach(function (r) {
      var tr = document.createElement('tr');
      tr.appendChild(td(r[0]));
      tr.appendChild(td(r[1], 'num'));
      tr.appendChild(td(r[2], 'prose'));
      tbody.appendChild(tr);
    });

    Array.prototype.forEach.call($('power-preset-row').querySelectorAll('button'), function (btn) {
      var pw = Number(btn.dataset.powerW);
      btn.classList.toggle('active', Math.abs(pw - txPep) < 0.01);
    });

    updateChartOrDefer('current', true);
  }

  function renderLibraryTable(force) {
    if (force !== true && state.activeTab !== 'library') {
      state.libraryTableDirty = true;
      return;
    }
    state.libraryTableDirty = false;
    var lBody = $('table-library').querySelector('tbody');
    clearEl(lBody);
    var catAnts = state.bundle.catalog.antennas;
    var fBand = $('lib-filter-band') ? $('lib-filter-band').value : '';
    var q = $('lib-filter-search') ? $('lib-filter-search').value.trim().toLowerCase() : '';
    var frag = document.createDocumentFragment();
    state.designs.forEach(function (d) {
      if (fBand && d.config.band !== fBand) return;
      if (q) {
        var hay = (d.name + ' ' + d.id + ' ' + d.config.band + ' ' + d.config.antenna_type + ' ' + (d.tags || []).join(' ')).toLowerCase();
        if (hay.indexOf(q) < 0) return;
      }
      var tr = document.createElement('tr');
      var isActive = state.activeDesignId === d.id;
      tr.appendChild(td(d.name, 'prose'));
      var srcCell = document.createElement('td');
      srcCell.appendChild(badge(d.readonly ? 'nominal' : 'warning', d.readonly ? 'predefined' : (d.local_only ? 'local' : 'custom')));
      tr.appendChild(srcCell);
      var antInfo = catAnts[d.config.antenna_type];
      tr.appendChild(td(antInfo ? antInfo.short_name : d.config.antenna_type, 'prose'));
      tr.appendChild(td(d.config.band + ' / ' + Number(d.config.frequency_mhz).toFixed(3)));
      tr.appendChild(td(d.config.power_watts + ' W', 'num'));

      var act = document.createElement('td');
      var wrap = document.createElement('div');
      wrap.className = 'btn-group-inline';

      var bLoad = document.createElement('button');
      bLoad.type = 'button';
      bLoad.className = 'btn' + (isActive ? ' active' : '');
      bLoad.textContent = isActive ? 'Active' : 'Load';
      bLoad.addEventListener('click', function () { selectDesign(d.id); });
      wrap.appendChild(bLoad);

      var bDup = document.createElement('button');
      bDup.type = 'button';
      bDup.className = 'btn';
      bDup.textContent = 'Duplicate';
      bDup.addEventListener('click', function () { openEditor('duplicate', d); });
      wrap.appendChild(bDup);

      var bExp = document.createElement('button');
      bExp.type = 'button';
      bExp.className = 'btn';
      bExp.textContent = 'JSON';
      bExp.addEventListener('click', function () { exportDesignJson(d); });
      wrap.appendChild(bExp);

      if (!d.readonly) {
        var bDel = document.createElement('button');
        bDel.type = 'button';
        bDel.className = 'btn danger';
        bDel.textContent = 'Delete';
        bDel.addEventListener('click', function () { deleteDesign(d.id); });
        wrap.appendChild(bDel);
      }
      act.appendChild(wrap);
      tr.appendChild(act);
      frag.appendChild(tr);
    });
    lBody.appendChild(frag);
  }

  function renderAllMetadataAndTables() {
    var p = state.primary;
    var cfg = p.config;
    var s = p.summary;
    var xSign = s.feed_x_ohm >= 0 ? '+' : '-';
    var active = state.activeDesignId ? state.designsById[state.activeDesignId] : null;

    $('header-title').textContent = active ? active.name : s.antenna_name;
    $('header-subtitle').textContent =
      cfg.station_label + ' | ' + cfg.band + ' (' + cfg.frequency_mhz.toFixed(4) + ' MHz, lambda ' +
      fmtLen(s.wavelength_m, 2, 1) + ') | h = ' + fmtLen(cfg.height_m, 2, 1) + ' (' + s.height_lambda.toFixed(2) +
      ' lambda) | ' + s.ground_name;

    $('kpi-gain').textContent = s.peak_gain_dbi.toFixed(2) + ' dBi';
    $('kpi-gain-sub').textContent = s.peak_gain_dbd.toFixed(2) + ' dBd | TO ' + s.takeoff_angle_deg.toFixed(0) + ' deg @ Az ' + s.peak_azimuth_deg.toFixed(0) + ' deg' + (s.pattern_shape ? ' | ' + s.pattern_shape : '');

    var zEl = $('kpi-z');
    zEl.textContent = s.feed_r_ohm.toFixed(1) + ' ' + xSign + ' j' + Math.abs(s.feed_x_ohm).toFixed(1) + ' ohm';
    zEl.className = 'kpi-value' + (s.vswr > 3 ? ' err' : s.vswr > 2 ? ' warn' : ' good');
    $('kpi-z-sub').textContent = 'VSWR ' + s.vswr.toFixed(2) + ':1 | RL ' + s.return_loss_db.toFixed(1) + ' dB | ' + s.transformer_ratio;

    var effEl = $('kpi-eff');
    effEl.textContent = s.radiation_efficiency_pct.toFixed(1) + '%';
    effEl.className = 'kpi-value' + (s.radiation_efficiency_pct < 50 ? ' warn' : '');
    $('kpi-eff-sub').textContent = 'Rrad ' + s.radiation_resistance_ohm.toFixed(1) + ' / Rloss ' + s.loss_resistance_ohm.toFixed(1) + ' ohm';

    $('kpi-fb').textContent = s.fb_ratio_db.toFixed(1) + ' dB';
    $('kpi-fb-sub').textContent = '2:1 BW ' + s.bw_2_1_khz.toFixed(0) + ' kHz (' + s.bw_2_1_pct.toFixed(2) + '%)';

    updatePowerScaledViews();

    var dList = $('diagnostics-list');
    clearEl(dList);
    p.diagnostics.forEach(function (d) {
      var item = document.createElement('div');
      item.className = 'diag-item';
      var col1 = document.createElement('div');
      col1.appendChild(badge(d.severity, d.severity));
      var col2 = document.createElement('div');
      var head = document.createElement('div');
      var title = document.createElement('span');
      title.className = 'diag-title';
      title.textContent = d.title;
      var code = document.createElement('span');
      code.className = 'diag-code';
      code.textContent = d.code;
      head.appendChild(title);
      head.appendChild(code);
      var det = document.createElement('div');
      det.className = 'diag-detail';
      det.textContent = d.detail;
      col2.appendChild(head);
      col2.appendChild(det);
      item.appendChild(col1);
      item.appendChild(col2);
      dList.appendChild(item);
    });

    var cutBody = $('table-cutlist').querySelector('tbody');
    clearEl(cutBody);
    p.geometry.wires.forEach(function (w) {
      if (w.role === 'radial' && w.tag > 5) return;
      var tr = document.createElement('tr');
      tr.appendChild(td(w.name + (w.is_feed ? ' [FEED]' : '')));
      tr.appendChild(td(w.role, 'prose'));
      tr.appendChild(td(w.length_m.toFixed(3), 'num'));
      tr.appendChild(td(w.length_ft.toFixed(2), 'num'));
      var midZ = (w.p1[2] + w.p2[2]) * 0.5;
      tr.appendChild(td(midZ.toFixed(2) + ' / ' + mToFt(midZ).toFixed(1), 'num'));
      var isPassive = w.role === 'radial' || w.role === 'inactive_tail';
      tr.appendChild(td(isPassive ? '-' : w.current_mag.toFixed(3), 'num'));
      tr.appendChild(td(isPassive ? '-' : w.current_phase_deg.toFixed(1), 'num'));
      cutBody.appendChild(tr);
    });
    if (p.geometry.radial_count_configured > 4 && p.geometry.wires.length > 1) {
      var radW = p.geometry.wires[1];
      var radZ = (radW.p1[2] + radW.p2[2]) * 0.5;
      var rTr = document.createElement('tr');
      rTr.appendChild(td('Additional Radials'));
      rTr.appendChild(td('radial', 'prose'));
      rTr.appendChild(td(radW.length_m.toFixed(3), 'num'));
      rTr.appendChild(td(radW.length_ft.toFixed(2), 'num'));
      rTr.appendChild(td(radZ.toFixed(2) + ' / ' + mToFt(radZ).toFixed(1), 'num'));
      rTr.appendChild(td('-', 'num'));
      rTr.appendChild(td('x' + (p.geometry.radial_count_configured - 4), 'num'));
      cutBody.appendChild(rTr);
    }
    $('meta-cutlist').textContent = 'Total wavelength: ' + s.wavelength_m.toFixed(3) + ' m (' + s.wavelength_ft.toFixed(2) + ' ft) | VF: ' + cfg.velocity_factor;

    var mBody = $('table-matching').querySelector('tbody');
    clearEl(mBody);
    p.matching.solutions.forEach(function (sol) {
      var tr = document.createElement('tr');
      tr.appendChild(td(sol.topology, 'prose'));
      tr.appendChild(td(sol.shunt_side, 'prose'));
      var sc = sol.series_component;
      var sh = sol.shunt_component;
      tr.appendChild(td(sc.kind === 'None' ? 'None' : sc.kind + ' ' + sc.value + ' ' + sc.unit));
      tr.appendChild(td(sh.kind === 'None' ? 'None' : sh.kind + ' ' + sh.value + ' ' + sh.unit));
      tr.appendChild(td(sol.loaded_q.toFixed(2), 'num'));
      tr.appendChild(td(sol.est_loss_db.toFixed(2) + ' dB', 'num'));
      mBody.appendChild(tr);
    });
    $('meta-matching').textContent = 'Matching ' + s.feed_r_ohm.toFixed(1) + ' ' + xSign + ' j' + Math.abs(s.feed_x_ohm).toFixed(1) + ' ohm to ' + cfg.system_z0_ohm.toFixed(0) + ' ohm @ ' + cfg.frequency_mhz.toFixed(3) + ' MHz';

    var hBody = $('table-harmonics').querySelector('tbody');
    clearEl(hBody);
    p.harmonics.forEach(function (hm) {
      var tr = document.createElement('tr');
      tr.appendChild(td(String(hm.order) + 'x', 'num'));
      tr.appendChild(td(hm.frequency_mhz.toFixed(3), 'num'));
      tr.appendChild(td(hm.matched_band));
      var stCell = document.createElement('td');
      stCell.appendChild(badge(hm.status, hm.in_amateur_band ? 'in-band' : 'check'));
      tr.appendChild(stCell);
      tr.appendChild(td(hm.notes, 'prose'));
      hBody.appendChild(tr);
    });

    var skBody = $('table-skywave').querySelector('tbody');
    clearEl(skBody);
    p.skywave.layers.forEach(function (ly) {
      var tr = document.createElement('tr');
      tr.appendChild(td(ly.layer));
      tr.appendChild(td(String(ly.height_km), 'num'));
      tr.appendChild(td(ly.peak_hop1_km + ' / ' + ly.peak_hop1_mi, 'num'));
      tr.appendChild(td(String(ly.peak_hop2_km), 'num'));
      tr.appendChild(td(ly.lobe_min_km + ' - ' + ly.lobe_max_km, 'num'));
      skBody.appendChild(tr);
    });

    renderLinkedWireUi();
    renderYagiBuilder();
    renderHeightSweepUi();
    renderLibraryTable();
    renderDesignDropdown();
    renderExportPreview();
    $('footer-provenance').textContent =
      p.provenance.engine + ' v' + p.provenance.engine_version +
      ' | Catalog v' + p.provenance.catalog_version +
      ' | Generated ' + p.provenance.generated_utc +
      ' | Ground eps_r=' + p.provenance.ground_eps_r + ', sigma=' + p.provenance.ground_sigma_s_m + ' S/m';
  }

  // --- Tab Controller, Linked Wire, Height/NVIS Explorer, and Yagi Builder ---
  function activateTab(tabId, persist) {
    var target = TAB_IDS.indexOf(tabId) >= 0 ? tabId : '3d';
    state.activeTab = target;
    TAB_IDS.forEach(function (id) {
      var btn = $('tab-btn-' + id);
      var panel = $('panel-' + id);
      var isOn = id === target;
      if (btn) {
        btn.classList.toggle('active', isOn);
        btn.setAttribute('aria-selected', isOn ? 'true' : 'false');
      }
      if (panel) panel.classList.toggle('hidden', !isOn);
    });
    (TAB_CHARTS[target] || []).forEach(function (k) {
      var ch = state.charts[k];
      if (!ch) return;
      if (state.dirtyCharts[k]) {
        applyChartData(k);
        delete state.dirtyCharts[k];
        delete state.dirtyRenders[k];
      }
      // Every chart's resize() also invokes render().
      ch.resize();
      delete state.dirtyRenders[k];
    });
    if (target === 'library' && state.libraryTableDirty) renderLibraryTable(true);
    syncAnimLoop();
    if (persist) {
      try { localStorage.setItem(STORAGE_TAB_KEY, target); } catch (_e) {}
    }
  }

  function renderLinkedWireUi() {
    var ls = state.primary.geometry && state.primary.geometry.linked_summary;
    var bar = $('linked-wire-bar');
    var card = $('linked-segments-card');
    if (!ls) {
      bar.classList.add('hidden');
      card.classList.add('hidden');
      return;
    }
    bar.classList.remove('hidden');
    card.classList.remove('hidden');
    var curAct = state.linkedActiveOverride !== null ? state.linkedActiveOverride : ls.active_length_m;
    var modeLabel = ls.feed_mode === 'center_fed' ? 'Center-Fed 1:1' : 'End-Fed 49:1';
    $('linked-bar-stats').textContent =
      modeLabel + ' | Total: ' + fmtLen(ls.total_length_m, 2, 1) + ' | Active: ' +
      fmtLen(ls.active_length_m, 2, 1) + ' | Tail: ' + fmtLen(ls.tail_length_m, 2, 1) +
      ' | Est f0: ' + ls.estimated_resonant_mhz.toFixed(3) + ' MHz';

    var sl = $('slider-linked-active');
    sl.min = '0.5';
    sl.max = String(ls.total_length_m);
    sl.step = '0.05';
    sl.value = String(curAct);
    $('val-linked-active').textContent = fmtLen(curAct, 2, 1);

    var tapWrap = $('linked-tap-buttons');
    clearEl(tapWrap);
    (ls.tap_positions_m || []).forEach(function (tVal) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'btn' + (Math.abs(tVal - curAct) < 0.03 ? ' active' : '');
      var lbl = LINKED_TAP_LABELS[Number(tVal).toFixed(2)];
      var dim = Number(tVal).toFixed(2) + 'm / ' + mToFt(tVal).toFixed(1) + 'ft';
      b.textContent = lbl ? lbl + ' (' + dim + ')' : dim;
      b.addEventListener('click', function () {
        sl.value = String(tVal);
        $('val-linked-active').textContent = fmtLen(tVal, 2, 1);
        applyLinkedActiveLength(Number(tVal));
      });
      tapWrap.appendChild(b);
    });

    var tbody = $('table-linked-segments').querySelector('tbody');
    clearEl(tbody);
    (ls.segments || []).forEach(function (seg) {
      var tr = document.createElement('tr');
      tr.appendChild(td(String(seg.segment), 'num'));
      tr.appendChild(td(seg.start_m.toFixed(3) + ' / ' + mToFt(seg.start_m).toFixed(2), 'num'));
      tr.appendChild(td(seg.end_m.toFixed(3) + ' / ' + mToFt(seg.end_m).toFixed(2), 'num'));
      tr.appendChild(td(seg.length_m.toFixed(3), 'num'));
      tr.appendChild(td(seg.length_ft.toFixed(2), 'num'));
      tr.appendChild(td(seg.band_hint || 'Tap'));
      var st = document.createElement('td');
      st.appendChild(badge(seg.active ? 'nominal' : 'warning', seg.active ? 'Active' : 'Isolated Tail'));
      tr.appendChild(st);
      tbody.appendChild(tr);
    });
  }

  function applyLinkedActiveLength(valM) {
    var ls = state.primary.geometry && state.primary.geometry.linked_summary;
    if (!ls || !isFinite(valM)) return;
    var clamped = Math.max(0.5, Math.min(ls.total_length_m, Number(valM)));
    if (state.liveConnected) {
      var req = Object.assign({}, state.primary.config, {
        linked_total_length_m: ls.total_length_m,
        linked_active_length_m: Number(clamped.toFixed(3))
      });
      delete req.compare;
      postSimulate(attachOriginDesignId(req));
      return;
    }
    state.linkedActiveOverride = clamped;
    renderLinkedWireUi();
    updateCliPreview();
    setNotice('Selected active tap ' + fmtLen(clamped, 2, 1) + ' (total stays ' + fmtLen(ls.total_length_m, 2, 1) + '). Run serve_dashboard.py or CLI with --linked-active-m ' + clamped.toFixed(2) + ' to recompute.', false);
  }

  function renderHeightSweepUi() {
    var p = state.primary;
    var cfg = p.config;
    var hs = p.height_sweep;
    var snaps = (hs && Array.isArray(hs.snapshots)) ? hs.snapshots : [];
    var shapeBadge = $('badge-pattern-shape');
    var shapeText = p.summary.pattern_shape || '-';
    shapeBadge.textContent = shapeText;
    shapeBadge.className = 'badge ' + (shapeText === 'Transitional' ? 'warning' : 'nominal');

    var wrap3d = $('wrap-height-3d');
    var bar = $('height-slider-bar');
    var tbody = $('table-heightsweep').querySelector('tbody');
    clearEl(tbody);

    if (!snaps.length) {
      wrap3d.classList.add('hidden');
      bar.classList.add('hidden');
      if (cfg.antenna_type === 'vertical' || p.pattern.is_free_space) {
        $('meta-heightsweep').textContent = 'Height sweep applies to horizontal/wire antennas over ground.';
      } else {
        $('meta-heightsweep').textContent = 'Height sweep is precomputed for the active design. Start serve_dashboard.py or run --design ' + (isSafeId(state.activeDesignId) ? state.activeDesignId : '<id>') + ' to inspect height snapshots.';
      }
    if (state.charts.heightsweep) updateChartOrDefer('heightsweep', true);
      return;
    }

    wrap3d.classList.remove('hidden');
    bar.classList.remove('hidden');
    $('meta-heightsweep').textContent =
      'Drag the height slider to morph 3D and 2D patterns across ' +
      snaps[0].height_lambda.toFixed(2) + ' to ' + snaps[snaps.length - 1].height_lambda.toFixed(2) +
      ' wavelengths (lambda = ' + fmtLen(hs.wavelength_m, 2, 1) + ')';

    var bestIdx = state.heightSnapIdx !== null
      ? state.heightSnapIdx
      : window.Antenna2D.nearestIdx(snaps, cfg.height_m, function (sn) { return sn.height_m; });
    bestIdx = Math.max(0, Math.min(snaps.length - 1, bestIdx));
    var curSn = snaps[bestIdx];
    [$('slider-height-sweep'), $('slider-height-3d')].forEach(function (sl) {
      sl.min = '0';
      sl.max = String(snaps.length - 1);
      sl.step = '1';
      sl.value = String(bestIdx);
    });
    var lblText = curSn.height_lambda.toFixed(2) + ' wl (' + fmtLen(curSn.height_m, 1, 1) + ')';
    $('val-height-sweep').textContent = lblText;
    $('val-height-3d').textContent = lblText;
    $('input-height-exact').value = String(cfg.height_m);
    setMeterHint('input-height-exact', 'hint-height-exact', '(', 1);

    var pWrap = $('height-preset-buttons');
    clearEl(pWrap);
    [[0.15, '0.15 wl NVIS'], [0.25, '0.25 wl'], [0.35, '0.35 wl'], [0.50, '0.50 wl Fig-8'], [0.75, '0.75 wl'], [1.00, '1.00 wl']].forEach(function (pair) {
      var idx = -1;
      for (var i = 0; i < snaps.length; i++) {
        if (Math.abs(snaps[i].height_lambda - pair[0]) < 0.005) { idx = i; break; }
      }
      if (idx < 0) return;
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'btn' + (idx === bestIdx ? ' active' : '');
      b.dataset.snapIdx = String(idx);
      b.textContent = pair[1];
      b.addEventListener('click', function () { selectHeightSnapshot(idx); });
      pWrap.appendChild(b);
    });

    snaps.forEach(function (sn, i) {
      var tr = document.createElement('tr');
      tr.dataset.snapIdx = String(i);
      tr.style.cursor = 'pointer';
      if (i === bestIdx) tr.style.background = 'rgba(13,148,136,0.10)';
      var xSign = sn.feed_x_ohm >= 0 ? '+' : '-';
      tr.appendChild(td(sn.height_lambda.toFixed(2), 'num'));
      tr.appendChild(td(sn.height_m.toFixed(1) + ' / ' + sn.height_ft.toFixed(0), 'num'));
      tr.appendChild(td(sn.peak_gain_dbi.toFixed(2), 'num'));
      tr.appendChild(td(String(sn.takeoff_angle_deg), 'num'));
      tr.appendChild(td(sn.fs_ratio_db.toFixed(1), 'num'));
      tr.appendChild(td(sn.nvis_capture_pct.toFixed(1) + '%', 'num'));
      tr.appendChild(td(sn.feed_r_ohm.toFixed(1) + ' ' + xSign + ' j' + Math.abs(sn.feed_x_ohm).toFixed(1), 'num'));
      tr.appendChild(td(sn.vswr.toFixed(2) + ':1', 'num'));
      tr.appendChild(td(sn.pattern_shape, 'prose'));
      tr.addEventListener('click', function () { selectHeightSnapshot(i); });
      tbody.appendChild(tr);
    });
    state._heightBestIdx = bestIdx;
    updateChartOrDefer('heightsweep', true);
  }

  function selectHeightSnapshot(idx) {
    var p = state.primary;
    var hs = p.height_sweep;
    if (!hs || !hs.snapshots || !hs.snapshots.length) return;
    var clamped = Math.max(0, Math.min(hs.snapshots.length - 1, idx));
    var snap = hs.snapshots[clamped];
    state.heightSnapIdx = clamped;

    var lblText = snap.height_lambda.toFixed(2) + ' wl (' + fmtLen(snap.height_m, 1, 1) + ')';
    $('slider-height-sweep').value = String(clamped);
    $('slider-height-3d').value = String(clamped);
    $('val-height-sweep').textContent = lblText;
    $('val-height-3d').textContent = lblText;
    $('input-height-exact').value = String(snap.height_m);
    setMeterHint('input-height-exact', 'hint-height-exact', '(', 1);

    var shapeBadge = $('badge-pattern-shape');
    shapeBadge.textContent = snap.pattern_shape;
    shapeBadge.className = 'badge ' + (snap.pattern_shape === 'Transitional' ? 'warning' : 'nominal');

    Array.prototype.forEach.call($('height-preset-buttons').querySelectorAll('button'), function (b) {
      b.classList.toggle('active', Number(b.dataset.snapIdx) === clamped);
    });
    Array.prototype.forEach.call($('table-heightsweep').querySelectorAll('tbody tr'), function (tr) {
      tr.style.background = Number(tr.dataset.snapIdx) === clamped ? 'rgba(13,148,136,0.10)' : '';
    });

    if (state.charts.heightsweep) {
      state.charts.heightsweep.activeIdx = clamped;
      updateChartOrDefer('heightsweep', false);
    }
    if (!snap.gain_dbi) return;

    var gainDbd = Number((snap.peak_gain_dbi - 2.15).toFixed(2));
    var preview = Object.assign({}, p, {
      summary: Object.assign({}, p.summary, {
        height_lambda: snap.height_lambda,
        peak_gain_dbi: snap.peak_gain_dbi,
        peak_gain_dbd: gainDbd,
        takeoff_angle_deg: snap.takeoff_angle_deg,
        fb_ratio_db: snap.fb_ratio_db,
        fs_ratio_db: snap.fs_ratio_db,
        hpbw_azimuth_deg: snap.hpbw_azimuth_deg,
        pattern_shape: snap.pattern_shape
      }),
      pattern: {
        elev_deg: snap.elev_deg,
        az_deg: snap.az_deg,
        is_free_space: false,
        gain_dbi: snap.gain_dbi,
        gain_h_dbi: snap.gain_dbi,
        gain_v_dbi: snap.gain_dbi,
        peak_gain_dbi: snap.peak_gain_dbi,
        peak_gain_dbd: gainDbd,
        takeoff_angle_deg: snap.takeoff_angle_deg,
        peak_azimuth_deg: p.pattern.peak_azimuth_deg,
        default_az_slice_deg: snap.default_az_slice_deg,
        default_el_slice_deg: p.pattern.default_el_slice_deg,
        fb_ratio_db: snap.fb_ratio_db,
        fs_ratio_db: snap.fs_ratio_db,
        hpbw_azimuth_deg: snap.hpbw_azimuth_deg,
        hpbw_elevation_deg: p.pattern.hpbw_elevation_deg,
        propagation_capture_pct: snap.nvis_capture_pct
      }
    });
    state.heightPreview = preview;

    $('kpi-gain').textContent = snap.peak_gain_dbi.toFixed(2) + ' dBi';
    $('kpi-gain-sub').textContent = gainDbd.toFixed(2) + ' dBd | TO ' + snap.takeoff_angle_deg.toFixed(0) + ' deg | h=' + snap.height_lambda.toFixed(2) + ' wl (' + fmtLen(snap.height_m, 1, 1) + ') | ' + snap.pattern_shape;

    var slAz = $('slider-az-elev');
    slAz.min = String(snap.elev_deg[0]);
    slAz.max = String(snap.elev_deg[snap.elev_deg.length - 1]);
    slAz.step = '10';
    slAz.value = String(snap.default_az_slice_deg);
    $('val-az-elev').textContent = snap.default_az_slice_deg + ' deg';

    state.charts.pattern3d.azSliceElevDeg = snap.default_az_slice_deg;
    state.charts.azimuth.elevDeg = snap.default_az_slice_deg;
    state.charts.heatmap.sliceElev = snap.default_az_slice_deg;
    updateChartOrDefer('pattern3d', true);
    updateChartOrDefer('azimuth', true);
    updateChartOrDefer('elevation', true);
    updateChartOrDefer('heatmap', true);
  }

  function applyExactHeight() {
    var hVal = Number($('input-height-exact').value);
    if (!isFinite(hVal) || hVal < 0.1 || hVal > 300) {
      setNotice('Height must be between 0.1 and 300 m (0.3 to 984.3 ft).', true);
      return;
    }
    if (state.liveConnected) {
      var req = Object.assign({}, state.primary.config, { height_m: Number(hVal.toFixed(3)) });
      delete req.compare;
      postSimulate(attachOriginDesignId(req));
      return;
    }
    var hs = state.primary.height_sweep;
    if (hs && hs.snapshots && hs.snapshots.length) {
      var best = window.Antenna2D.nearestIdx(hs.snapshots, hVal, function (sn) { return sn.height_m; });
      selectHeightSnapshot(best);
      $('ctrl-height').value = String(hVal);
      setMeterHint('ctrl-height', 'hint-ctrl-height', '= ', 1);
      updateCliPreview();
      setNotice('Offline: snapped to nearest precomputed snapshot (' + fmtLen(hs.snapshots[best].height_m, 1, 1) + '). Start serve_dashboard.py or run CLI with --height-m ' + hVal + ' for exact height.', false);
    }
  }

  function initYagiDraftFromPrimary() {
    var p = state.primary;
    var cfg = p.config;
    if (Array.isArray(cfg.yagi_custom_elements) && cfg.yagi_custom_elements.length >= 2) {
      return cfg.yagi_custom_elements.map(function (el) { return Object.assign({}, el); });
    }
    var azRad = ((cfg.azimuth_deg || 0) * Math.PI) / 180;
    var sAz = Math.sin(azRad), cAz = Math.cos(azRad);
    return p.geometry.wires.map(function (w) {
      var mx = 0.5 * (w.p1[0] + w.p2[0]);
      var my = 0.5 * (w.p1[1] + w.p2[1]);
      var pos = mx * sAz + my * cAz;
      return {
        name: w.name,
        role: w.role,
        length_m: Number(w.length_m.toFixed(4)),
        position_m: Number(pos.toFixed(4)),
        diameter_mm: Number((w.diameter_mm || 19.05).toFixed(3)),
        feed_amp: w.role === 'driven' ? Number((w.feed_amp || 1.0).toFixed(3)) : 1.0,
        feed_phase_deg: w.role === 'driven' ? Number((w.feed_phase_deg || 0.0).toFixed(1)) : 0.0
      };
    });
  }

  function yagiToDisplay(meters, wl) {
    if (state.yagiUnits === 'ft') return meters / FEET_TO_M;
    if (state.yagiUnits === 'wl') return meters / Math.max(0.01, wl);
    return meters;
  }

  function yagiFromDisplay(val, wl) {
    if (state.yagiUnits === 'ft') return val * FEET_TO_M;
    if (state.yagiUnits === 'wl') return val * wl;
    return val;
  }

  function renderYagiBuilder() {
    var p = state.primary;
    var cfg = p.config;
    var card = $('yagi-builder-card');
    if (cfg.antenna_type !== 'yagi') {
      card.classList.add('hidden');
      return;
    }
    card.classList.remove('hidden');
    if (!Array.isArray(state.yagiDraft)) {
      state.yagiDraft = initYagiDraftFromPrimary();
    }
    var draft = state.yagiDraft;
    var wl = p.summary.wavelength_m;
    var unitLbl = state.yagiUnits === 'ft' ? 'ft' : (state.yagiUnits === 'wl' ? 'wl' : 'm');
    $('yb-col-len').textContent = 'Length (' + unitLbl + ')';
    $('yb-col-pos').textContent = 'Boom Pos (' + unitLbl + ')';
    $('yb-units').value = state.yagiUnits;
    if (!state.yagiDraftDirty) {
      $('yb-match').value = cfg.yagi_match_ratio || p.summary.transformer_ratio || '1:2';
    }

    var drivenCount = draft.filter(function (e) { return e.role === 'driven' && Number(e.feed_amp) > 0; }).length;
    var posArr = draft.map(function (e) { return Number(e.position_m) || 0; });
    var boomM = posArr.length ? Math.max.apply(null, posArr) - Math.min.apply(null, posArr) : 0;
    $('meta-yagi-builder').textContent =
      draft.length + ' elements (' + drivenCount + ' driven) | Boom: ' + boomM.toFixed(2) +
      ' m (' + (boomM / FEET_TO_M).toFixed(1) + ' ft, ' + (boomM / wl).toFixed(3) + ' lambda)';

    var tbody = $('table-yagi-builder').querySelector('tbody');
    clearEl(tbody);
    draft.forEach(function (el, idx) {
      var tr = document.createElement('tr');

      var inName = document.createElement('input');
      inName.type = 'text';
      inName.value = el.name;
      inName.maxLength = 40;
      inName.style.width = '110px';
      inName.addEventListener('change', function () { el.name = inName.value.trim() || ('Element ' + (idx + 1)); state.yagiDraftDirty = true; });
      var cName = document.createElement('td'); cName.appendChild(inName); tr.appendChild(cName);

      var selRole = document.createElement('select');
      ['reflector', 'driven', 'director'].forEach(function (r) {
        var o = document.createElement('option'); o.value = r; o.textContent = r; selRole.appendChild(o);
      });
      selRole.value = el.role;
      selRole.addEventListener('change', function () {
        el.role = selRole.value;
        if (el.role === 'driven' && (!isFinite(el.feed_amp) || el.feed_amp <= 0)) el.feed_amp = 1.0;
        state.yagiDraftDirty = true;
        renderYagiBuilder();
      });
      var cRole = document.createElement('td'); cRole.appendChild(selRole); tr.appendChild(cRole);

      function numInput(val, step, min, max, disabled, onSet, hintFn) {
        var inp = document.createElement('input');
        inp.type = 'number';
        inp.value = Number(val).toFixed(3);
        inp.step = String(step);
        inp.min = String(min);
        inp.max = String(max);
        inp.disabled = !!disabled;
        inp.style.width = '78px';
        var cell = document.createElement('td'); cell.className = 'num'; cell.appendChild(inp);
        var hintEl = null;
        if (hintFn) {
          hintEl = document.createElement('div');
          hintEl.className = 'field-hint';
          hintEl.textContent = hintFn();
          cell.appendChild(hintEl);
        }
        inp.addEventListener('change', function () {
          var v = Number(inp.value);
          if (isFinite(v)) {
            onSet(v);
            state.yagiDraftDirty = true;
            if (hintEl && hintFn) hintEl.textContent = hintFn();
          }
        });
        return cell;
      }

      function yagiEquiv(meters) {
        return state.yagiUnits === 'ft'
          ? Number(meters).toFixed(3) + ' m'
          : (state.yagiUnits === 'wl' ? fmtLen(meters, 2, 1) : fmtFt(meters, 2));
      }

      var isDrv = el.role === 'driven';
      tr.appendChild(numInput(yagiToDisplay(el.length_m, wl), 0.005, 0.005, 500, false, function (v) { el.length_m = Number(yagiFromDisplay(v, wl).toFixed(4)); }, function () { return yagiEquiv(el.length_m); }));
      tr.appendChild(numInput(yagiToDisplay(el.position_m, wl), 0.005, -500, 500, false, function (v) { el.position_m = Number(yagiFromDisplay(v, wl).toFixed(4)); renderYagiBuilder(); }, function () { return yagiEquiv(el.position_m); }));
      tr.appendChild(numInput(el.diameter_mm, 0.5, 0.2, 200, false, function (v) { el.diameter_mm = Number(v.toFixed(3)); }));
      tr.appendChild(numInput(el.feed_amp, 0.1, 0, 10, !isDrv, function (v) { el.feed_amp = Number(v.toFixed(3)); }));
      tr.appendChild(numInput(el.feed_phase_deg, 1, -360, 360, !isDrv, function (v) { el.feed_phase_deg = Number(v.toFixed(1)); }));

      var bRem = document.createElement('button');
      bRem.type = 'button';
      bRem.className = 'btn danger';
      bRem.textContent = 'Remove';
      bRem.disabled = draft.length <= 2 || (isDrv && drivenCount <= 1);
      bRem.addEventListener('click', function () {
        if (draft.length <= 2) return;
        draft.splice(idx, 1);
        state.yagiDraftDirty = true;
        renderYagiBuilder();
      });
      var cAct = document.createElement('td'); cAct.appendChild(bRem); tr.appendChild(cAct);
      tbody.appendChild(tr);
    });

    var ports = (p.geometry && p.geometry.yagi_ports) || [];
    var pWrap = $('wrap-yagi-ports');
    pWrap.classList.toggle('hidden', !ports.length);
    var pBody = $('table-yagi-ports').querySelector('tbody');
    clearEl(pBody);
    ports.forEach(function (pt) {
      var tr = document.createElement('tr');
      tr.appendChild(td(pt.name));
      tr.appendChild(td(pt.feed_amp.toFixed(3), 'num'));
      tr.appendChild(td(pt.feed_phase_deg.toFixed(1), 'num'));
      tr.appendChild(td(pt.r_ohm.toFixed(2), pt.r_ohm < 0 ? 'num err' : 'num'));
      tr.appendChild(td(pt.x_ohm.toFixed(2), 'num'));
      tr.appendChild(td(pt.current_rel.toFixed(3), 'num'));
      pBody.appendChild(tr);
    });
  }

  function loadYagiStarter(key) {
    var tpl = YAGI_STARTERS[key];
    if (!tpl) return;
    var wl = state.primary.summary.wavelength_m;
    var wireInfo = state.bundle.catalog.wires[state.primary.config.wire_gauge];
    var diam = wireInfo ? Number(wireInfo.diameter_mm) : 19.05;
    state.yagiDraft = tpl.map(function (row) {
      return {
        name: row[0],
        role: row[1],
        length_m: Number((row[2] * wl).toFixed(4)),
        position_m: Number((row[3] * wl).toFixed(4)),
        diameter_mm: diam,
        feed_amp: 1.0,
        feed_phase_deg: row[4]
      };
    });
    state.yagiDraftDirty = true;
    renderYagiBuilder();
  }

  function addYagiElement(role) {
    if (!Array.isArray(state.yagiDraft)) state.yagiDraft = initYagiDraftFromPrimary();
    var draft = state.yagiDraft;
    if (draft.length >= 12) { setNotice('Yagi builder supports at most 12 elements.', true); return; }
    var drvCount = draft.filter(function (e) { return e.role === 'driven'; }).length;
    if (role === 'driven' && drvCount >= 6) { setNotice('At most 6 driven elements are supported.', true); return; }
    var wl = state.primary.summary.wavelength_m;
    var positions = draft.map(function (e) { return e.position_m; });
    var minP = Math.min.apply(null, positions), maxP = Math.max.apply(null, positions);
    var diam = draft[0] ? draft[0].diameter_mm : 19.05;
    var item;
    if (role === 'reflector') {
      item = { name: 'Reflector ' + (draft.filter(function (e) { return e.role === 'reflector'; }).length + 1), role: 'reflector', length_m: Number((0.498 * wl).toFixed(4)), position_m: Number((minP - 0.15 * wl).toFixed(4)), diameter_mm: diam, feed_amp: 1.0, feed_phase_deg: 0.0 };
      draft.unshift(item);
    } else if (role === 'driven') {
      var drvs = draft.filter(function (e) { return e.role === 'driven'; });
      var lastP = drvs.length ? drvs[drvs.length - 1].position_m : 0.0;
      var candP = Number((lastP + 0.08 * wl).toFixed(4));
      while (draft.some(function (e) { return Math.abs(e.position_m - candP) < 0.05; })) candP = Number((candP + 0.05).toFixed(4));
      item = { name: 'Driven ' + (drvCount + 1), role: 'driven', length_m: Number((0.455 * wl).toFixed(4)), position_m: candP, diameter_mm: diam, feed_amp: 1.0, feed_phase_deg: -25.0 * drvCount };
      draft.push(item);
      draft.sort(function (a, b) { return a.position_m - b.position_m; });
    } else {
      item = { name: 'Director ' + (draft.filter(function (e) { return e.role === 'director'; }).length + 1), role: 'director', length_m: Number((0.432 * wl).toFixed(4)), position_m: Number((maxP + 0.16 * wl).toFixed(4)), diameter_mm: diam, feed_amp: 1.0, feed_phase_deg: 0.0 };
      draft.push(item);
    }
    state.yagiDraftDirty = true;
    renderYagiBuilder();
  }

  function applyYagiBuilder() {
    if (!Array.isArray(state.yagiDraft) || state.yagiDraft.length < 2 || state.yagiDraft.length > 12) {
      setNotice('Yagi requires between 2 and 12 elements.', true);
      return;
    }
    var activeDrv = state.yagiDraft.filter(function (e) { return e.role === 'driven' && Number(e.feed_amp) > 0; }).length;
    if (activeDrv < 1 || activeDrv > 6) {
      setNotice('Yagi requires 1 to 6 active driven elements (feed_amp > 0).', true);
      return;
    }
    var sortedPos = state.yagiDraft.map(function (e) { return Number(e.position_m); }).sort(function (a, b) { return a - b; });
    for (var i = 1; i < sortedPos.length; i++) {
      if (sortedPos[i] - sortedPos[i - 1] < 0.02) {
        setNotice('All Yagi elements must be separated by at least 0.02 m along the boom.', true);
        return;
      }
    }
    var matchRatio = $('yb-match').value || 'auto';
    if (state.liveConnected) {
      var req = Object.assign({}, state.primary.config, {
        yagi_elements: Math.max(2, Math.min(8, state.yagiDraft.length)),
        yagi_match_ratio: matchRatio,
        yagi_custom_elements: state.yagiDraft.map(function (e) { return Object.assign({}, e); })
      });
      delete req.compare;
      postSimulate(attachOriginDesignId(req));
      return;
    }
    state.yagiDraftDirty = true;
    setNotice('Yagi draft updated (' + state.yagiDraft.length + ' elements, ' + activeDrv + ' driven, match ' + matchRatio + '). Click Duplicate/New to save JSON, or run serve_dashboard.py to recompute.', false);
  }

  function getExportPayload() {
    var p = state.primary;
    var active = state.activeDesignId ? state.designsById[state.activeDesignId] : null;
    var stem = (active && isSafeId(active.id)) ? active.id : slugify(p.config.antenna_type + '-' + p.config.band);
    if (state.exportTab === 'nec') return { name: stem + '.nec', text: (p.exports && p.exports.nec2) || ('NEC-2 export omitted in compact offline bundle.\nRun serve_dashboard.py or: python3 scripts/antenna_designer.py --design ' + stem + ' --export-nec ' + stem + '.nec') };
    if (state.exportTab === 's1p') return { name: stem + '.s1p', text: (p.exports && p.exports.s1p) || ('Touchstone S1P export omitted in compact offline bundle.\nRun serve_dashboard.py or: python3 scripts/antenna_designer.py --design ' + stem + ' --export-s1p ' + stem + '.s1p') };
    if (state.exportTab === 'json') {
      var rec = active ? stripRuntime(active) : stripRuntime({
        id: slugify(stem),
        name: p.summary.antenna_name + ' (' + p.config.band + ')',
        description: '',
        tags: [p.config.band.toLowerCase().replace('.', '-')],
        derived_from: null,
        config: p.config
      });
      return { name: rec.id + '.json', text: JSON.stringify(rec, null, 2) + '\n' };
    }
    return {
      name: stem + '_provenance.json',
      text: JSON.stringify({ provenance: p.provenance, config: p.config, summary: p.summary }, null, 2) + '\n'
    };
  }

  function renderExportPreview() {
    $('export-preview').textContent = getExportPayload().text;
    ['nec', 's1p', 'json', 'prov'].forEach(function (k) {
      $('tab-exp-' + k).classList.toggle('active', state.exportTab === k);
    });
  }

  // --- Charts Initialization & Data Binding ---
  function setAutoRotateButton(chartKey, active) {
    var btn = document.querySelector('button[data-chart="' + chartKey + '"][data-action="auto-rotate"]');
    if (btn) {
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    }
    syncAnimLoop();
  }

  function syncSweepHover(idx) {
    ['smith', 'swr', 'impedance'].forEach(function (k) {
      if (state.charts[k] && state.charts[k].hoverIdx !== idx) {
        state.charts[k].hoverIdx = idx;
        state.charts[k].render();
      }
    });
  }

  function syncSliceAngles(elevDeg, azDeg) {
    var pat = activePatternData().pattern;
    var eMin = pat.elev_deg[0], eMax = pat.elev_deg[pat.elev_deg.length - 1];
    var eClamped = Math.max(eMin, Math.min(eMax, elevDeg));
    var aNorm = ((azDeg % 360) + 360) % 360;
    $('slider-az-elev').value = String(eClamped);
    $('val-az-elev').textContent = eClamped + ' deg';
    $('slider-el-az').value = String(aNorm);
    $('val-el-az').textContent = aNorm + ' deg';
    state.charts.pattern3d.azSliceElevDeg = eClamped;
    state.charts.pattern3d.elSliceAzDeg = aNorm;
    state.charts.azimuth.elevDeg = eClamped;
    state.charts.elevation.azDeg = aNorm;
    state.charts.heatmap.sliceElev = eClamped;
    state.charts.heatmap.sliceAz = aNorm;
    updateChartOrDefer('pattern3d', false);
    updateChartOrDefer('azimuth', false);
    updateChartOrDefer('elevation', false);
    updateChartOrDefer('heatmap', false);
  }

  function initCharts() {
    state.charts.pattern3d = new window.Antenna3D.Radiation3DViewer({
      wrap: $('wrap-pattern3d'),
      glCanvas: $('canvas-pattern3d-gl'),
      swCanvas: $('canvas-pattern3d-2d'),
      hudCanvas: $('canvas-pattern3d-hud'),
      metaEl: $('meta-3d'),
      readoutEl: $('readout-pattern3d'),
      onAutoRotateChange: function (a) { setAutoRotateButton('pattern3d', a); }
    });
    state.charts.geometry3d = new window.Antenna3D.WireGeometry3DViewer({
      wrap: $('wrap-geometry3d'),
      canvas: $('canvas-geometry3d'),
      metaEl: $('meta-geom'),
      onAutoRotateChange: function (a) { setAutoRotateButton('geometry3d', a); }
    });
    state.charts.azimuth = new window.Antenna2D.AzimuthPolarChart({
      wrap: $('wrap-azimuth'),
      canvas: $('canvas-azimuth'),
      metaEl: $('meta-az'),
      readoutEl: $('readout-azimuth'),
      onAutoRotateChange: function (a) { setAutoRotateButton('azimuth', a); }
    });
    state.charts.elevation = new window.Antenna2D.ElevationPolarChart({
      wrap: $('wrap-elevation'),
      canvas: $('canvas-elevation'),
      metaEl: $('meta-el'),
      readoutEl: $('readout-elevation'),
      onAzSweep: function (az) {
        $('slider-el-az').value = String(az);
        $('val-el-az').textContent = az + ' deg';
        state.charts.pattern3d.elSliceAzDeg = az;
        state.charts.heatmap.sliceAz = az;
        updateChartOrDefer('pattern3d', false);
        updateChartOrDefer('heatmap', false);
      },
      onAutoRotateChange: function (a) { setAutoRotateButton('elevation', a); }
    });
    state.charts.smith = new window.Antenna2D.SmithChart({
      wrap: $('wrap-smith'),
      canvas: $('canvas-smith'),
      metaEl: $('meta-smith'),
      readoutEl: $('readout-smith'),
      onSweepHover: syncSweepHover,
      onAutoRotateChange: function (a) { setAutoRotateButton('smith', a); }
    });
    state.charts.swr = new window.Antenna2D.SwrSweepChart({
      wrap: $('wrap-swr'),
      canvas: $('canvas-swr'),
      metaEl: $('meta-swr'),
      readoutEl: $('readout-swr'),
      onSweepHover: syncSweepHover,
      onAutoRotateChange: function (a) { setAutoRotateButton('swr', a); }
    });
    state.charts.impedance = new window.Antenna2D.ImpedanceSweepChart({
      wrap: $('wrap-impedance'),
      canvas: $('canvas-impedance'),
      metaEl: $('meta-imp'),
      readoutEl: $('readout-impedance'),
      onSweepHover: syncSweepHover,
      onAutoRotateChange: function (a) { setAutoRotateButton('impedance', a); }
    });
    state.charts.current = new window.Antenna2D.CurrentVoltageChart({
      wrap: $('wrap-current'),
      canvas: $('canvas-current'),
      metaEl: $('meta-cv'),
      readoutEl: $('readout-current'),
      onAutoRotateChange: function (a) { setAutoRotateButton('current', a); }
    });
    state.charts.heatmap = new window.Antenna2D.GainHeatmapChart({
      wrap: $('wrap-heatmap'),
      canvas: $('canvas-heatmap'),
      readoutEl: $('readout-heatmap'),
      onSelectSlice: syncSliceAngles,
      onAutoRotateChange: function (a) { setAutoRotateButton('heatmap', a); }
    });
    state.charts.skywave = new window.Antenna2D.SkywaveRayChart({
      wrap: $('wrap-skywave'),
      canvas: $('canvas-skywave'),
      readoutEl: $('readout-skywave'),
      onAutoRotateChange: function (a) { setAutoRotateButton('skywave', a); }
    });
    state.charts.heightsweep = new window.Antenna2D.HeightSweepChart({
      wrap: $('wrap-heightsweep'),
      canvas: $('canvas-heightsweep'),
      readoutEl: $('readout-heightsweep'),
      onSelectIndex: selectHeightSnapshot,
      onAutoRotateChange: function (a) { setAutoRotateButton('heightsweep', a); }
    });
  }

  function isChartVisible(key) {
    return (TAB_CHARTS[state.activeTab] || []).indexOf(key) >= 0;
  }

  function applyChartData(key) {
    var ch = state.charts[key];
    if (!ch || !state.primary) return;
    var p = state.primary, patData = activePatternData(), c = state.comparison, cat = state.bundle.catalog;
    if (key === 'pattern3d') ch.setData(patData, c);
    else if (key === 'geometry3d') ch.setData(p);
    else if (key === 'azimuth') ch.setData(patData, c);
    else if (key === 'elevation') ch.setData(patData, c, cat);
    else if (key === 'smith') ch.setData(p, c);
    else if (key === 'swr') ch.setData(p, c);
    else if (key === 'impedance') ch.setData(p);
    else if (key === 'current') ch.setData(p, activePowerScale());
    else if (key === 'heatmap') ch.setData(patData, cat);
    else if (key === 'skywave') ch.setData(p);
    else if (key === 'heightsweep') {
      var idx = state.heightSnapIdx !== null ? state.heightSnapIdx : (state._heightBestIdx || 0);
      ch.setData(p.height_sweep || null, idx);
    }
  }

  function updateChartOrDefer(key, dataChanged) {
    var ch = state.charts[key];
    if (!ch) return;
    if (isChartVisible(key)) {
      if (dataChanged || state.dirtyCharts[key]) {
        applyChartData(key);
        delete state.dirtyCharts[key];
      } else {
        ch.render();
      }
      delete state.dirtyRenders[key];
    } else if (dataChanged) {
      state.dirtyCharts[key] = true;
    } else {
      state.dirtyRenders[key] = true;
    }
  }

  function pushDataToCharts(resetSlices) {
    var p = state.primary;
    var pat = p.pattern;
    var step = p.config.grid_step_deg;
    var slAz = $('slider-az-elev');
    var slEl = $('slider-el-az');
    slAz.min = String(pat.elev_deg[0]);
    slAz.max = String(pat.elev_deg[pat.elev_deg.length - 1]);
    slAz.step = String(step);
    slEl.step = String(step);
    if (resetSlices) {
      slAz.value = String(pat.default_az_slice_deg);
      slEl.value = String(pat.default_el_slice_deg);
    }
    var curElev = Number(slAz.value);
    var curAz = Number(slEl.value);
    $('val-az-elev').textContent = curElev + ' deg';
    $('val-el-az').textContent = curAz + ' deg';

    state.charts.pattern3d.azSliceElevDeg = curElev;
    state.charts.pattern3d.elSliceAzDeg = curAz;
    state.charts.azimuth.elevDeg = curElev;
    state.charts.elevation.azDeg = curAz;
    state.charts.heatmap.sliceElev = curElev;
    state.charts.heatmap.sliceAz = curAz;
    Object.keys(state.charts).forEach(function (k) { updateChartOrDefer(k, true); });
  }

  function rerenderAllCharts() {
    if (!state.primary) return;
    Object.keys(state.charts).forEach(function (k) {
      updateChartOrDefer(k, k === 'pattern3d');
    });
  }

  function resetTransientState() {
    state.heightSnapIdx = null;
    state._heightBestIdx = 0;
    state.heightPreview = null;
    state.yagiDraft = null;
    state.yagiDraftDirty = false;
    state.linkedActiveOverride = null;
    state.powerOverrideW = null;
    state.modeOverride = null;
  }

  function applyBundleUpdate(newBundle) {
    if (typeof newBundle.revision === 'number' && newBundle.revision <= state.lastRevision) {
      return;
    }
    if (typeof newBundle.revision === 'number') state.lastRevision = newBundle.revision;
    var prevId = state.activeDesignId;
    var mergedPresets = copySafePresetMap(nullMap(), state.bundle && state.bundle.library_presets);
    copySafePresetMap(mergedPresets, newBundle.library_presets);
    var nextActiveId = isSafeId(newBundle.active_design_id) ? newBundle.active_design_id : null;
    if (nextActiveId && newBundle.primary) {
      state.localPresets[nextActiveId] = newBundle.primary;
    }
    state.bundle = Object.assign({}, newBundle, { library_presets: mergedPresets });
    state.primary = newBundle.primary;
    state.comparison = newBundle.comparison || null;
    state.activeDesignId = nextActiveId;
    if (nextActiveId) {
      state.originDesignId = nextActiveId;
    } else if (newBundle.source_design_id !== undefined) {
      state.originDesignId = isSafeId(newBundle.source_design_id) ? newBundle.source_design_id : null;
    }
    var localBundleOk = state.liveConnected ? syncServerDesignsToLocal(newBundle.designs, null) : true;
    resetTransientState();
    rebuildDesignsList();
    pruneRemovedPresets();
    syncFormFromConfig(state.primary.config);
    renderAllMetadataAndTables();
    pushDataToCharts(state.activeDesignId !== prevId);
    if (!localBundleOk) setNotice('Synced server update, but failed to prune stale browser storage.', true);
  }

  function selectDesign(id) {
    if (id === '__adhoc__') return;
    var rec = state.designsById[id];
    if (!rec) return;
    if (state.liveConnected) {
      runLiveSimulationForDesign(id, '');
      return;
    }
    var presets = state.bundle.library_presets || nullMap();
    var sim = presets[id] || state.localPresets[id];
    state.activeDesignId = id;
    state.originDesignId = id;
    resetTransientState();
    if (sim) {
      state.primary = sim;
      syncFormFromConfig(state.primary.config);
      renderAllMetadataAndTables();
      pushDataToCharts(true);
    } else {
      syncFormFromConfig(rec.config);
      renderDesignDropdown();
      renderLibraryTable();
      renderExportPreview();
      $('header-title').textContent = rec.name;
      setNotice('Loaded "' + rec.name + '" configuration. Pattern shown is the last simulated design; run serve_dashboard.py or CLI to recompute.', false);
    }
  }

  function postSimulate(req) {
    fetch('/api/simulate', {
      method: 'POST',
      headers: apiHeaders(true),
      body: JSON.stringify(req)
    })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
      .then(function (res) {
        if (!res.ok) {
          setNotice('Simulation error: ' + (res.body.error || 'failed'), true);
          return;
        }
        applyBundleUpdate(res.body);
      })
      .catch(function () {
        state.liveConnected = false;
        rebuildDesignsList();
        renderDesignDropdown();
        setNotice('Lost connection to local server; using offline browser mode.', true);
      });
  }

  function runLiveSimulationForDesign(designId, compareId) {
    var req = { design_id: designId };
    if (compareId) req.compare_design_id = compareId;
    postSimulate(req);
  }

  function runLiveSimulationFromStrip() {
    var req = Object.assign({}, state.primary.config, {
      antenna_type: $('ctrl-antenna').value,
      band: $('ctrl-band').value,
      frequency_mhz: Number($('ctrl-freq').value),
      propagation_mode: $('ctrl-propagation').value,
      ground_type: $('ctrl-ground').value,
      height_m: Number($('ctrl-height').value),
      power_watts: Number($('ctrl-power').value),
      mode: $('ctrl-mode').value,
      feedline_type: $('ctrl-feedline').value
    });
    delete req.compare;
    postSimulate(attachOriginDesignId(req));
  }

  function initSse() {
    if (window.location.protocol !== 'http:' && window.location.protocol !== 'https:') return;
    if (typeof EventSource === 'undefined') return;
    try {
      var es = new EventSource('/events');
      es.onopen = function () {
        state.liveConnected = true;
        if (state.bundle && Array.isArray(state.bundle.designs) && !state.knownServerIds.size) {
          syncServerDesignsToLocal(state.bundle.designs, null);
        }
        rebuildDesignsList();
        renderDesignDropdown();
        renderLibraryTable();
      };
      es.addEventListener('simulation', function (ev) {
        try { applyBundleUpdate(JSON.parse(ev.data)); } catch (_e) {}
      });
      es.addEventListener('designs', function (ev) {
        try {
          var msg = JSON.parse(ev.data);
          if (Array.isArray(msg.designs)) {
            state.bundle.designs = msg.designs;
            if (msg.active_design_id !== undefined) {
              state.activeDesignId = isSafeId(msg.active_design_id) ? msg.active_design_id : null;
            }
            var sseLocalOk = syncServerDesignsToLocal(msg.designs, null);
            rebuildDesignsList();
            pruneRemovedPresets();
            renderDesignDropdown();
            renderLibraryTable();
            if (!sseLocalOk) setNotice('Synced design list, but failed to prune deleted browser storage entries.', true);
          }
        } catch (_e) {}
      });
      es.onerror = function () {
        state.liveConnected = false;
        rebuildDesignsList();
        renderDesignDropdown();
        renderLibraryTable();
      };
    } catch (_e) {}
  }

  function bindUiControls() {
    // Unified toolbar actions (zoom-in, zoom-out, reset, auto-rotate) for all 11 charts.
    Array.prototype.forEach.call(document.querySelectorAll('button[data-chart][data-action]'), function (btn) {
      btn.addEventListener('click', function () {
        var chart = state.charts[btn.dataset.chart];
        if (!chart) return;
        var act = btn.dataset.action;
        if (act === 'zoom-in') chart.zoomIn();
        else if (act === 'zoom-out') chart.zoomOut();
        else if (act === 'reset') chart.reset();
        else if (act === 'auto-rotate') chart.setAutoRotate(!chart.autoRotate);
      });
    });

    // Design library dropdown, filters, tabs, and CRUD toolbar.
    $('filter-design-band').addEventListener('change', renderDesignDropdown);
    $('filter-design-type').addEventListener('change', renderDesignDropdown);
    $('lib-filter-band').addEventListener('change', renderLibraryTable);
    $('lib-filter-search').addEventListener('input', renderLibraryTable);
    $('btn-toggle-strip').addEventListener('click', function () {
      var wrap = $('quick-strip-wrap');
      var hidden = wrap.classList.toggle('hidden');
      $('btn-toggle-strip').setAttribute('aria-expanded', hidden ? 'false' : 'true');
    });
    TAB_IDS.forEach(function (id) {
      var btn = $('tab-btn-' + id);
      if (btn) btn.addEventListener('click', function () { activateTab(id, true); });
    });
    $('dashboard-tabs').addEventListener('keydown', function (e) {
      var cur = TAB_IDS.indexOf(state.activeTab);
      if (cur < 0) return;
      var next = null;
      if (e.key === 'ArrowRight') next = (cur + 1) % TAB_IDS.length;
      else if (e.key === 'ArrowLeft') next = (cur - 1 + TAB_IDS.length) % TAB_IDS.length;
      else if (e.key === 'Home') next = 0;
      else if (e.key === 'End') next = TAB_IDS.length - 1;
      if (next !== null) {
        e.preventDefault();
        activateTab(TAB_IDS[next], true);
        var nb = $('tab-btn-' + TAB_IDS[next]);
        if (nb && nb.focus) nb.focus();
      }
    });

    // Linked-wire active length slider and apply.
    $('slider-linked-active').addEventListener('input', function (e) {
      $('val-linked-active').textContent = fmtLen(e.target.value, 2, 1);
    });
    $('btn-linked-apply').addEventListener('click', function () {
      applyLinkedActiveLength(Number($('slider-linked-active').value));
    });

    // Height and NVIS snapshot sliders and exact recompute.
    $('slider-height-sweep').addEventListener('input', function (e) { selectHeightSnapshot(parseInt(e.target.value, 10)); });
    $('slider-height-3d').addEventListener('input', function (e) { selectHeightSnapshot(parseInt(e.target.value, 10)); });
    $('input-height-exact').addEventListener('input', function () {
      setMeterHint('input-height-exact', 'hint-height-exact', '(', 1);
    });
    $('btn-height-apply').addEventListener('click', applyExactHeight);

    // Multi-element Yagi builder actions.
    $('btn-yb-load-tpl').addEventListener('click', function () { loadYagiStarter($('yb-template').value); });
    $('yb-units').addEventListener('change', function (e) { state.yagiUnits = e.target.value; renderYagiBuilder(); });
    $('yb-match').addEventListener('change', function () { state.yagiDraftDirty = true; });
    $('btn-yb-add-ref').addEventListener('click', function () { addYagiElement('reflector'); });
    $('btn-yb-add-drv').addEventListener('click', function () { addYagiElement('driven'); });
    $('btn-yb-add-dir').addEventListener('click', function () { addYagiElement('director'); });
    $('btn-yb-scale').addEventListener('click', function () {
      var fac = Number($('yb-scale').value);
      if (!isFinite(fac) || fac < 0.5 || fac > 2.0 || !Array.isArray(state.yagiDraft)) return;
      state.yagiDraft.forEach(function (el) { el.length_m = Number((el.length_m * fac).toFixed(4)); });
      $('yb-scale').value = '1.00';
      state.yagiDraftDirty = true;
      renderYagiBuilder();
    });
    $('btn-yb-apply').addEventListener('click', applyYagiBuilder);

    $('ctrl-design-preset').addEventListener('change', function (e) { selectDesign(e.target.value); });
    $('btn-design-new').addEventListener('click', function () { openEditor('create', null); });
    $('btn-design-edit').addEventListener('click', function () {
      var rec = state.activeDesignId ? state.designsById[state.activeDesignId] : null;
      if (rec && !rec.readonly) openEditor('edit', rec);
    });
    $('btn-design-duplicate').addEventListener('click', function () {
      var rec = state.activeDesignId ? state.designsById[state.activeDesignId] : null;
      openEditor('duplicate', rec);
    });
    $('btn-design-delete').addEventListener('click', function () {
      if (state.activeDesignId) deleteDesign(state.activeDesignId);
    });
    $('input-delete-confirm').addEventListener('input', function () {
      $('btn-delete-confirm').disabled = !isDeleteConfirmed();
    });
    $('input-delete-confirm').addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && isDeleteConfirmed() && state.pendingDeleteId) {
        e.preventDefault();
        var targetId = state.pendingDeleteId;
        closeDeleteModal();
        executeDeleteDesign(targetId);
      } else if (e.key === 'Escape') {
        closeDeleteModal();
      }
    });
    $('btn-delete-cancel').addEventListener('click', closeDeleteModal);
    $('delete-modal-backdrop').addEventListener('click', function (e) {
      if (e.target === $('delete-modal-backdrop')) closeDeleteModal();
    });
    $('btn-delete-confirm').addEventListener('click', function () {
      if (!isDeleteConfirmed() || !state.pendingDeleteId) return;
      var targetId = state.pendingDeleteId;
      closeDeleteModal();
      executeDeleteDesign(targetId);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && state.pendingDeleteId) closeDeleteModal();
    });
    $('btn-design-export').addEventListener('click', function () {
      var rec = state.activeDesignId ? state.designsById[state.activeDesignId] : null;
      exportDesignJson(rec);
    });
    $('btn-design-export-all').addEventListener('click', exportLibraryJson);
    $('btn-design-import').addEventListener('click', function () {
      $('input-design-import').value = '';
      $('input-design-import').click();
    });
    $('input-design-import').addEventListener('change', function (e) {
      var files = e.target.files;
      if (files && files[0]) importDesignFile(files[0]);
    });

    // Editor form events.
    $('ed-name').addEventListener('input', function () {
      if (state.editor.mode !== 'edit' && !state.editor.idTouched) {
        var ids = existingIdSet();
        var slug = slugify($('ed-name').value, ids);
        $('ed-id').value = slug;
        $('ed-station-label').value = 'SYNTH-' + slug.toUpperCase().slice(0, 48);
      }
    });
    $('ed-id').addEventListener('input', function () { state.editor.idTouched = true; });
    $('ed-antenna').addEventListener('change', syncEditorTopologyFields);
    $('ed-band').addEventListener('change', function () {
      var b = state.bundle.catalog.bands[$('ed-band').value];
      if (b) $('ed-freq').value = Number(b.center_mhz).toFixed(3);
      updateBandHint();
    });
    $('ed-height-unit').addEventListener('change', function () {
      var next = $('ed-height-unit').value;
      var cur = Number($('ed-height').value);
      if (isFinite(cur) && next !== state.editor.heightUnit) {
        $('ed-height').value = next === 'ft' ? (cur / FEET_TO_M).toFixed(2) : (cur * FEET_TO_M).toFixed(2);
      }
      state.editor.heightUnit = next;
      updateEditorHeightHint();
    });
    $('ed-height').addEventListener('input', updateEditorHeightHint);
    $('ed-feedline-len').addEventListener('input', function () { setMeterHint('ed-feedline-len', 'hint-ed-feedline', '= ', 1); });
    $('ed-linked-total').addEventListener('input', function () { setMeterHint('ed-linked-total', 'hint-ed-linked-total', '= ', 2); });
    $('ed-linked-active').addEventListener('input', function () { setMeterHint('ed-linked-active', 'hint-ed-linked-active', '= ', 2); });
    $('btn-ed-save-run').addEventListener('click', function () { saveDesign(true); });
    $('btn-ed-save').addEventListener('click', function () { saveDesign(false); });
    $('btn-ed-download').addEventListener('click', function () {
      var parsed = readAndValidateEditor();
      if (parsed.error) { setEditorError(parsed.error); return; }
      exportDesignJson(parsed.record);
    });
    $('btn-ed-cancel').addEventListener('click', closeEditor);

    // 3D and 2D viewer options.
    $('btn-3d-iso').addEventListener('click', function () { state.charts.pattern3d.setView('iso'); });
    $('btn-3d-top').addEventListener('click', function () { state.charts.pattern3d.setView('top'); });
    $('btn-3d-side').addEventListener('click', function () { state.charts.pattern3d.setView('side'); });
    $('btn-3d-front').addEventListener('click', function () { state.charts.pattern3d.setView('front'); });

    $('opt-3d-scale').addEventListener('change', function (e) { state.charts.pattern3d.scaleMode = e.target.value; state.charts.pattern3d.setData(activePatternData(), state.comparison); });
    $('opt-3d-surface').addEventListener('change', function (e) { state.charts.pattern3d.setSurfaceMode(e.target.value); });
    $('opt-3d-pol').addEventListener('change', function (e) { state.charts.pattern3d.polMode = e.target.value; state.charts.pattern3d.setData(activePatternData(), state.comparison); });
    $('opt-3d-engine').addEventListener('change', function (e) { state.charts.pattern3d.setEngine(e.target.value); });
    $('opt-3d-wires').addEventListener('change', function (e) { state.charts.pattern3d.showWires = e.target.checked; state.charts.pattern3d._renderHud(); });
    $('opt-3d-ground').addEventListener('change', function (e) { state.charts.pattern3d.showGround = e.target.checked; state.charts.pattern3d._renderHud(); });
    $('opt-3d-slices').addEventListener('change', function (e) { state.charts.pattern3d.showSlices = e.target.checked; state.charts.pattern3d._renderHud(); });
    $('opt-3d-compare').addEventListener('change', function (e) { state.charts.pattern3d.showCompare = e.target.checked; state.charts.pattern3d._renderHud(); });

    $('slider-az-elev').addEventListener('input', function (e) { syncSliceAngles(Number(e.target.value), Number($('slider-el-az').value)); });
    $('slider-el-az').addEventListener('input', function (e) { syncSliceAngles(Number($('slider-az-elev').value), Number(e.target.value)); });
    $('opt-az-scale').addEventListener('change', function (e) { state.charts.azimuth.scaleMode = e.target.value; state.charts.azimuth.render(); });
    $('opt-az-hv').addEventListener('change', function (e) { state.charts.azimuth.showHV = e.target.checked; state.charts.azimuth.render(); });
    $('opt-el-scale').addEventListener('change', function (e) { state.charts.elevation.scaleMode = e.target.value; state.charts.elevation.render(); });
    $('opt-el-hv').addEventListener('change', function (e) { state.charts.elevation.showHV = e.target.checked; state.charts.elevation.render(); });

    $('opt-smith-admittance').addEventListener('change', function (e) { state.charts.smith.showAdmittance = e.target.checked; state.charts.smith.render(); });
    $('opt-smith-s1p').addEventListener('change', function (e) { state.charts.smith.showS1p = e.target.checked; state.charts.smith.render(); });
    $('opt-swr-input').addEventListener('change', function (e) { state.charts.swr.showInput = e.target.checked; state.charts.swr.render(); });
    $('opt-swr-rl').addEventListener('change', function (e) { state.charts.swr.showRl = e.target.checked; state.charts.swr.render(); });
    $('opt-imp-s1p').addEventListener('change', function (e) { state.charts.impedance.showS1p = e.target.checked; state.charts.impedance.render(); });

    $('opt-geom-units').addEventListener('change', function (e) { state.charts.geometry3d.units = e.target.value; state.charts.geometry3d.render(); });
    $('opt-geom-current').addEventListener('change', function (e) { state.charts.geometry3d.showCurrent = e.target.checked; state.charts.geometry3d.render(); });
    $('opt-geom-labels').addEventListener('change', function (e) { state.charts.geometry3d.showLabels = e.target.checked; state.charts.geometry3d.render(); });

    // Quick configuration strip.
    $('ctrl-band').addEventListener('change', function () {
      var b = state.bundle.catalog.bands[$('ctrl-band').value];
      if (b) $('ctrl-freq').value = Number(b.center_mhz).toFixed(3);
      state.activeDesignId = null;
      renderDesignDropdown();
      updateCliPreview();
    });
    ['ctrl-antenna', 'ctrl-freq', 'ctrl-propagation', 'ctrl-ground', 'ctrl-height', 'ctrl-feedline'].forEach(function (id) {
      $(id).addEventListener('change', function () {
        state.activeDesignId = null;
        renderDesignDropdown();
        updateCliPreview();
      });
    });
    $('ctrl-height').addEventListener('input', function () {
      setMeterHint('ctrl-height', 'hint-ctrl-height', '= ', 1);
    });
    $('ctrl-power').addEventListener('input', function (e) {
      var val = Number(e.target.value);
      if (isFinite(val) && val > 0 && val <= 1500) {
        state.powerOverrideW = val;
        updatePowerScaledViews();
        updateCliPreview();
      }
    });
    $('ctrl-mode').addEventListener('change', function (e) {
      state.modeOverride = e.target.value;
      updatePowerScaledViews();
      updateCliPreview();
    });
    $('btn-run-sim').addEventListener('click', function () {
      if (state.liveConnected) {
        runLiveSimulationFromStrip();
      } else {
        updatePowerScaledViews();
        updateCliPreview();
        var cfg = state.primary.config;
        var geomChanged = $('ctrl-antenna').value !== cfg.antenna_type ||
          $('ctrl-band').value !== cfg.band ||
          Math.abs(Number($('ctrl-freq').value) - cfg.frequency_mhz) > 0.0005 ||
          $('ctrl-ground').value !== cfg.ground_type ||
          $('ctrl-propagation').value !== cfg.propagation_mode ||
          $('ctrl-feedline').value !== cfg.feedline_type ||
          Math.abs(Number($('ctrl-height').value) - cfg.height_m) > 0.01;
        if (geomChanged) {
          setNotice('Power and mode scale live offline. Start serve_dashboard.py or run the CLI command above to recompute EM pattern.', false);
        }
      }
    });

    $('btn-copy-cli').addEventListener('click', function () {
      if (navigator.clipboard) navigator.clipboard.writeText($('cli-command-preview').textContent).catch(function () {});
    });

    $('tab-exp-nec').addEventListener('click', function () { state.exportTab = 'nec'; renderExportPreview(); });
    $('tab-exp-s1p').addEventListener('click', function () { state.exportTab = 's1p'; renderExportPreview(); });
    $('tab-exp-json').addEventListener('click', function () { state.exportTab = 'json'; renderExportPreview(); });
    $('tab-exp-prov').addEventListener('click', function () { state.exportTab = 'prov'; renderExportPreview(); });
    $('btn-copy-export').addEventListener('click', function () {
      if (navigator.clipboard) navigator.clipboard.writeText(getExportPayload().text).catch(function () {});
    });
    $('btn-download-export').addEventListener('click', function () {
      var exp = getExportPayload();
      downloadText(exp.name, exp.text, 'text/plain;charset=utf-8');
    });
  }

  // On-demand animation loop: only ticks while an auto-rotate chart is visible.
  var lastTs = 0;
  var animRunning = false;
  function hasVisibleAutoRotate() {
    var keys = TAB_CHARTS[state.activeTab] || [];
    for (var i = 0; i < keys.length; i++) {
      var ch = state.charts[keys[i]];
      if (ch && ch.autoRotate) return true;
    }
    return false;
  }
  function syncAnimLoop() {
    if (!animRunning && hasVisibleAutoRotate()) {
      animRunning = true;
      lastTs = 0;
      requestAnimationFrame(animLoop);
    }
  }
  function animLoop(ts) {
    if (!hasVisibleAutoRotate()) {
      animRunning = false;
      return;
    }
    if (!lastTs) lastTs = ts;
    var dt = Math.min(0.1, (ts - lastTs) / 1000);
    lastTs = ts;
    (TAB_CHARTS[state.activeTab] || []).forEach(function (k) {
      if (state.charts[k] && state.charts[k].autoRotate) state.charts[k].tick(dt);
    });
    requestAnimationFrame(animLoop);
  }

  var resizeTimer = null;
  window.addEventListener('resize', function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      (TAB_CHARTS[state.activeTab] || []).forEach(function (k) {
        if (state.charts[k]) state.charts[k].resize();
      });
    }, 80);
  });

  function boot() {
    var savedTab = '3d';
    try {
      var t = localStorage.getItem(STORAGE_TAB_KEY);
      if (TAB_IDS.indexOf(t) >= 0) savedTab = t;
    } catch (_e) {}
    state.activeTab = savedTab;
    if (state.bundle) {
      state.bundle.library_presets = copySafePresetMap(nullMap(), state.bundle.library_presets);
      if (API_TOKEN && Array.isArray(state.bundle.designs)) {
        syncServerDesignsToLocal(state.bundle.designs, null);
      }
    }
    rebuildDesignsList();
    initTheme();
    populateControls();
    initCharts();
    bindUiControls();
    syncFormFromConfig(state.primary.config);
    renderAllMetadataAndTables();
    pushDataToCharts(true);
    activateTab(savedTab, false);
    initSse();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
