(function () {
  'use strict';

  var theme = window.Antenna3D.getThemeColors;
  var fmtLen = window.Antenna3D.fmtLen;

  function polarRadius(gainDbi, peakDbi, scaleMode) {
    return window.Antenna3D.scaleRadius(gainDbi, peakDbi, scaleMode === 'linear' ? 'dbi' : 'arrl');
  }

  function setupCanvas(canvas, wrap, prev) {
    var rect = wrap.getBoundingClientRect();
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = Math.max(160, Math.floor(rect.width));
    var h = Math.max(160, Math.floor(rect.height));
    var pw = Math.floor(w * dpr);
    var ph = Math.floor(h * dpr);
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
    }
    var ctx = (prev && prev.ctx) ? prev.ctx : canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx: ctx, w: w, h: h, dpr: dpr, rect: rect };
  }

  function nearestIdx(arr, val, keyFn) {
    var n = arr.length;
    if (n <= 1) return 0;
    var lo = 0, hi = n - 1;
    while (lo < hi) {
      var mid = (lo + hi) >> 1;
      var mv = keyFn ? keyFn(arr[mid]) : arr[mid];
      if (mv < val) lo = mid + 1; else hi = mid;
    }
    if (lo === 0) return 0;
    var vHi = keyFn ? keyFn(arr[lo]) : arr[lo];
    var vLo = keyFn ? keyFn(arr[lo - 1]) : arr[lo - 1];
    return Math.abs(vHi - val) < Math.abs(vLo - val) ? lo : lo - 1;
  }

  function attachPanZoom(inst, opts) {
    var el = inst.wrap;
    var rafPending = false;
    var pendingDrag = false;
    var pendingHover = null;
    function flush() {
      rafPending = false;
      if (pendingDrag) {
        pendingDrag = false;
        pendingHover = null;
        inst.render();
      } else if (pendingHover) {
        var pt = pendingHover;
        pendingHover = null;
        opts.onHover(pt[0], pt[1]);
      }
    }
    function schedule() {
      if (!rafPending) { rafPending = true; requestAnimationFrame(flush); }
    }
    el.addEventListener('pointerenter', function () { inst._rect = el.getBoundingClientRect(); });
    el.addEventListener('wheel', function (e) {
      e.preventDefault();
      inst.zoom = Math.max(opts.minZoom || 0.6, Math.min(opts.maxZoom || 6.0, inst.zoom * (e.deltaY > 0 ? 0.9 : 1.11)));
      pendingDrag = true;
      schedule();
    }, { passive: false });
    el.addEventListener('pointerdown', function (e) {
      inst.dragging = true;
      inst._rect = el.getBoundingClientRect();
      inst.lastX = e.clientX;
      inst.lastY = e.clientY;
      el.setPointerCapture && el.setPointerCapture(e.pointerId);
    });
    el.addEventListener('pointermove', function (e) {
      if (inst.dragging) {
        var dx = e.clientX - inst.lastX;
        var dy = e.clientY - inst.lastY;
        inst.lastX = e.clientX;
        inst.lastY = e.clientY;
        if (opts.onDrag) opts.onDrag(dx, dy);
        else { inst.panX += dx; inst.panY += dy; }
        pendingDrag = true;
        schedule();
      } else if (opts.onHover) {
        var rect = inst._rect || (inst.dim && inst.dim.rect) || el.getBoundingClientRect();
        pendingHover = [e.clientX - rect.left, e.clientY - rect.top];
        schedule();
      }
    });
    el.addEventListener('pointerup', function () { inst.dragging = false; });
    el.addEventListener('pointercancel', function () { inst.dragging = false; });
    el.addEventListener('pointerleave', function () {
      inst.dragging = false;
      pendingHover = null;
      if (opts.onLeave) opts.onLeave();
    });
  }

  // 1. 2D Azimuth Polar Chart
  function AzimuthPolarChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.metaEl = opts.metaEl;
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.rotDeg = 0.0;
    this.autoRotate = false;
    this.elevDeg = 30;
    this.scaleMode = 'arrl';
    this.showHV = false;
    this.primary = null;
    this.comparison = null;
    var self = this;
    attachPanZoom(this, {
      onDrag: function (dx) {
        if (self.autoRotate) self.setAutoRotate(false);
        self.rotDeg = (self.rotDeg + dx * 0.6 + 360) % 360;
      },
      onHover: function (mx, my) { self.hoverPos = { x: mx, y: my }; self.render(); },
      onLeave: function () { self.hoverPos = null; self.render(); }
    });
    this.resize();
  }
  AzimuthPolarChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  AzimuthPolarChart.prototype.zoomIn = function () { this.zoom = Math.min(6, this.zoom * 1.2); this.render(); };
  AzimuthPolarChart.prototype.zoomOut = function () { this.zoom = Math.max(0.6, this.zoom / 1.2); this.render(); };
  AzimuthPolarChart.prototype.reset = function () { this.zoom = 1; this.rotDeg = 0; this.setAutoRotate(false); this.render(); };
  AzimuthPolarChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  AzimuthPolarChart.prototype.tick = function (dt) { if (this.autoRotate) { this.rotDeg = (this.rotDeg + dt * 32) % 360; this.render(); } };
  AzimuthPolarChart.prototype.setData = function (p, c) { this.primary = p; this.comparison = c || null; this.render(); };
  AzimuthPolarChart.prototype.render = function () {
    if (!this.primary || !this.dim) return;
    var t = theme();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var cx = w * 0.5;
    var cy = h * 0.5;
    var maxR = Math.min(w, h) * 0.39 * this.zoom;
    var pat = this.primary.pattern;
    var eIdx = nearestIdx(pat.elev_deg, this.elevDeg);
    var az = pat.az_deg;
    var row = pat.gain_dbi[eIdx];
    var peak = pat.peak_gain_dbi;
    var rotRad = this.rotDeg * Math.PI / 180;

    // Concentric dB rings.
    var rings = [0, -3, -6, -10, -20, -30];
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    rings.forEach(function (db, idx) {
      var r = polarRadius(peak + db, peak, this.scaleMode) * maxR;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.strokeStyle = idx === 1 ? 'rgba(5,150,105,0.45)' : t.border;
      ctx.lineWidth = idx === 0 ? 1.2 : 0.8;
      if (idx === 1) ctx.setLineDash([3, 3]); else ctx.setLineDash([]);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = t.muted;
      ctx.textAlign = 'left';
      ctx.fillText(db + ' dB', cx + 3, cy - r + 10);
    }, this);

    // Spokes every 30 deg.
    for (var d = 0; d < 360; d += 30) {
      var ang = (d * Math.PI / 180) - Math.PI / 2 + rotRad;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + maxR * Math.cos(ang), cy + maxR * Math.sin(ang));
      ctx.strokeStyle = t.border;
      ctx.lineWidth = d % 90 === 0 ? 1.0 : 0.6;
      ctx.stroke();
      var lx = cx + (maxR + 16) * Math.cos(ang);
      var ly = cy + (maxR + 16) * Math.sin(ang);
      ctx.fillStyle = d % 90 === 0 ? t.text : t.muted;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      var txt = d === 0 ? 'N 0' : d === 90 ? 'E 90' : d === 180 ? 'S 180' : d === 270 ? 'W 270' : String(d);
      ctx.fillText(txt, lx, ly);
    }

    // -3 dB beamwidth shaded wedge.
    var hpbw = pat.hpbw_azimuth_deg;
    if (hpbw > 0 && hpbw < 355) {
      var a0 = (pat.peak_azimuth_deg - hpbw * 0.5) * Math.PI / 180 - Math.PI / 2 + rotRad;
      var a1 = (pat.peak_azimuth_deg + hpbw * 0.5) * Math.PI / 180 - Math.PI / 2 + rotRad;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, maxR, a0, a1);
      ctx.closePath();
      ctx.fillStyle = 'rgba(5,150,105,0.09)';
      ctx.fill();
    }

    var self = this;
    function strokeCurve(vals, azArr, refPeak, color, width, dash, fillAlpha) {
      ctx.save();
      ctx.beginPath();
      for (var i = 0; i < azArr.length; i++) {
        var r = polarRadius(vals[i], refPeak, self.scaleMode) * maxR;
        var ang = azArr[i] * Math.PI / 180 - Math.PI / 2 + rotRad;
        var x = cx + r * Math.cos(ang), y = cy + r * Math.sin(ang);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.closePath();
      if (fillAlpha) {
        ctx.fillStyle = fillAlpha;
        ctx.fill();
      }
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      if (dash) ctx.setLineDash(dash);
      ctx.stroke();
      ctx.restore();
    }

    var refPeak = peak;
    if (this.comparison) {
      var cp = this.comparison.pattern;
      refPeak = Math.max(peak, cp.peak_gain_dbi);
      var ceIdx = nearestIdx(cp.elev_deg, this.elevDeg);
      strokeCurve(cp.gain_dbi[ceIdx], cp.az_deg, refPeak, t.indigo, 1.8, [5, 4], null);
    }
    if (this.showHV) {
      strokeCurve(pat.gain_h_dbi[eIdx], az, refPeak, t.amber, 1.3, [3, 2], null);
      strokeCurve(pat.gain_v_dbi[eIdx], az, refPeak, t.rose, 1.3, [2, 3], null);
    }
    strokeCurve(row, az, refPeak, t.teal, 2.3, null, 'rgba(13,148,136,0.13)');

    if (this.hoverPos) {
      var angH = Math.atan2(this.hoverPos.y - cy, this.hoverPos.x - cx) + Math.PI / 2 - rotRad;
      var degH = ((angH * 180 / Math.PI) % 360 + 360) % 360;
      var ai = nearestIdx(az, degH);
      var gH = row[ai];
      var rH = polarRadius(gH, refPeak, this.scaleMode) * maxR;
      var pAng = az[ai] * Math.PI / 180 - Math.PI / 2 + rotRad;
      ctx.fillStyle = t.rose;
      ctx.beginPath();
      ctx.arc(cx + rH * Math.cos(pAng), cy + rH * Math.sin(pAng), 4, 0, Math.PI * 2);
      ctx.fill();
      this.readoutEl.textContent = 'Az: ' + az[ai] + ' deg | El: ' + pat.elev_deg[eIdx] + ' deg | Gain: ' + gH.toFixed(2) + ' dBi (' + (gH - 2.15).toFixed(2) + ' dBd) | Rel: ' + (gH - peak).toFixed(2) + ' dB';
    }
    this.metaEl.textContent = 'El slice: ' + pat.elev_deg[eIdx] + ' deg | Outer ring: ' + refPeak.toFixed(2) + ' dBi | HPBW: ' + pat.hpbw_azimuth_deg.toFixed(1) + ' deg | F/B: ' + pat.fb_ratio_db.toFixed(1) + ' dB';
  };

  // 2. 2D Elevation Polar Chart
  function ElevationPolarChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.metaEl = opts.metaEl;
    this.onAzSweep = opts.onAzSweep || function () {};
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.panX = 0;
    this.panY = 0;
    this.autoRotate = false;
    this.azDeg = 0;
    this.azAccum = 0;
    this.scaleMode = 'arrl';
    this.showHV = false;
    this.primary = null;
    this.comparison = null;
    this.catalog = null;
    var self = this;
    attachPanZoom(this, {
      onHover: function (mx, my) { self.hoverPos = { x: mx, y: my }; self.render(); },
      onLeave: function () { self.hoverPos = null; self.render(); }
    });
    this.resize();
  }
  ElevationPolarChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  ElevationPolarChart.prototype.zoomIn = function () { this.zoom = Math.min(6, this.zoom * 1.2); this.render(); };
  ElevationPolarChart.prototype.zoomOut = function () { this.zoom = Math.max(0.6, this.zoom / 1.2); this.render(); };
  ElevationPolarChart.prototype.reset = function () { this.zoom = 1; this.panX = 0; this.panY = 0; this.setAutoRotate(false); this.render(); };
  ElevationPolarChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  ElevationPolarChart.prototype.tick = function (dt) {
    if (!this.autoRotate) return;
    this.azAccum += dt * 38;
    if (this.azAccum >= 5) {
      var step = Math.floor(this.azAccum / 5) * 5;
      this.azAccum -= step;
      this.azDeg = (this.azDeg + step) % 360;
      this.onAzSweep(this.azDeg);
      this.render();
    }
  };
  ElevationPolarChart.prototype.setData = function (p, c, cat) { this.primary = p; this.comparison = c || null; this.catalog = cat; this.render(); };
  ElevationPolarChart.prototype.render = function () {
    if (!this.primary || !this.dim) return;
    var t = theme();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var pat = this.primary.pattern;
    var isFs = pat.is_free_space;
    var cx = w * 0.5 + this.panX;
    var cy = (isFs ? h * 0.5 : h * 0.86) + this.panY;
    var maxR = (isFs ? Math.min(w, h) * 0.39 : Math.min(w * 0.44, h * 0.74)) * this.zoom;
    var peak = pat.peak_gain_dbi;
    var refPeak = this.comparison ? Math.max(peak, this.comparison.pattern.peak_gain_dbi) : peak;

    var startAng = isFs ? 0 : Math.PI;
    var endAng = Math.PI * 2;
    var self = this;

    // Shaded propagation mode target window (both forward and reverse azimuth halves).
    if (!isFs && this.catalog) {
      var prop = this.catalog.propagation_modes[this.primary.config.propagation_mode];
      var eMin = prop.target_elev_min_deg * Math.PI / 180;
      var eMax = prop.target_elev_max_deg * Math.PI / 180;
      ctx.fillStyle = 'rgba(217,119,6,0.11)';
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, maxR, -eMax, -eMin);
      ctx.closePath();
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, maxR, Math.PI + eMin, Math.PI + eMax);
      ctx.closePath();
      ctx.fill();
    }

    // Concentric rings.
    [0, -3, -6, -10, -20, -30].forEach(function (db, idx) {
      var r = polarRadius(refPeak + db, refPeak, self.scaleMode) * maxR;
      ctx.beginPath();
      ctx.arc(cx, cy, r, startAng, endAng);
      ctx.strokeStyle = t.border;
      ctx.lineWidth = idx === 0 ? 1.2 : 0.8;
      ctx.stroke();
    });

    // Elevation spokes every 15 deg.
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    ctx.fillStyle = t.muted;
    ctx.textAlign = 'center';
    for (var ed = isFs ? -90 : 0; ed <= 90; ed += 15) {
      var rad = ed * Math.PI / 180;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + maxR * Math.cos(rad), cy - maxR * Math.sin(rad));
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx - maxR * Math.cos(rad), cy - maxR * Math.sin(rad));
      ctx.strokeStyle = t.border;
      ctx.lineWidth = ed % 30 === 0 ? 0.9 : 0.5;
      ctx.stroke();
      if (ed % 30 === 0 && ed >= 0) {
        ctx.fillText(ed + ' deg', cx + (maxR + 18) * Math.cos(rad), cy - (maxR + 14) * Math.sin(rad));
        if (ed !== 90) {
          ctx.fillText(ed + ' deg', cx - (maxR + 18) * Math.cos(rad), cy - (maxR + 14) * Math.sin(rad));
        }
      }
    }

    if (!isFs) {
      ctx.strokeStyle = t.borderStrong;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.moveTo(cx - maxR - 12, cy);
      ctx.lineTo(cx + maxR + 12, cy);
      ctx.stroke();
      ctx.fillStyle = t.muted;
      ctx.fillText('Az ' + this.azDeg + ' deg (Fwd)', cx + maxR * 0.65, cy + 16);
      ctx.fillText('Az ' + ((this.azDeg + 180) % 360) + ' deg (Rev)', cx - maxR * 0.65, cy + 16);
    }

    function buildElevPolygon(patternObj, grid) {
      var aFwd = nearestIdx(patternObj.az_deg, self.azDeg);
      var aRev = nearestIdx(patternObj.az_deg, (self.azDeg + 180) % 360);
      var pts = [];
      for (var i = 0; i < patternObj.elev_deg.length; i++) {
        var r = polarRadius(grid[i][aFwd], refPeak, self.scaleMode) * maxR;
        var er = patternObj.elev_deg[i] * Math.PI / 180;
        pts.push([cx + r * Math.cos(er), cy - r * Math.sin(er)]);
      }
      for (var j = patternObj.elev_deg.length - 1; j >= 0; j--) {
        var r2 = polarRadius(grid[j][aRev], refPeak, self.scaleMode) * maxR;
        var er2 = patternObj.elev_deg[j] * Math.PI / 180;
        pts.push([cx - r2 * Math.cos(er2), cy - r2 * Math.sin(er2)]);
      }
      return pts;
    }

    function drawPoly(pts, color, width, dash, fill) {
      ctx.save();
      ctx.beginPath();
      pts.forEach(function (pt, idx) { if (idx === 0) ctx.moveTo(pt[0], pt[1]); else ctx.lineTo(pt[0], pt[1]); });
      ctx.closePath();
      if (fill) { ctx.fillStyle = fill; ctx.fill(); }
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      if (dash) ctx.setLineDash(dash);
      ctx.stroke();
      ctx.restore();
    }

    if (this.comparison) {
      drawPoly(buildElevPolygon(this.comparison.pattern, this.comparison.pattern.gain_dbi), t.indigo, 1.8, [5, 4], null);
    }
    if (this.showHV) {
      drawPoly(buildElevPolygon(pat, pat.gain_h_dbi), t.amber, 1.3, [3, 2], null);
      drawPoly(buildElevPolygon(pat, pat.gain_v_dbi), t.rose, 1.3, [2, 3], null);
    }
    drawPoly(buildElevPolygon(pat, pat.gain_dbi), t.teal, 2.3, null, 'rgba(13,148,136,0.13)');

    // Peak takeoff ray.
    var toRad = pat.takeoff_angle_deg * Math.PI / 180;
    ctx.save();
    ctx.strokeStyle = t.rose;
    ctx.lineWidth = 1.3;
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(cx + maxR * Math.cos(toRad), cy - maxR * Math.sin(toRad));
    ctx.stroke();
    ctx.restore();

    if (this.hoverPos) {
      var dx = this.hoverPos.x - cx, dy = cy - this.hoverPos.y;
      var rev = dx < 0;
      var elH = Math.atan2(dy, Math.abs(dx)) * 180 / Math.PI;
      if (isFs || elH >= 0) {
        var ei = nearestIdx(pat.elev_deg, elH);
        var azSel = rev ? (this.azDeg + 180) % 360 : this.azDeg;
        var ai = nearestIdx(pat.az_deg, azSel);
        var gH = pat.gain_dbi[ei][ai];
        this.readoutEl.textContent = 'Az: ' + azSel + ' deg | El: ' + pat.elev_deg[ei] + ' deg | Gain: ' + gH.toFixed(2) + ' dBi | Rel: ' + (gH - peak).toFixed(2) + ' dB';
      }
    }
    this.metaEl.textContent = 'Az cut: ' + this.azDeg + ' deg | Takeoff: ' + pat.takeoff_angle_deg.toFixed(1) + ' deg | HPBW: ' + pat.hpbw_elevation_deg.toFixed(1) + ' deg | Window capture: ' + pat.propagation_capture_pct.toFixed(1) + '%';
  };

  // 3. Interactive Smith Chart
  function SmithChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.metaEl = opts.metaEl;
    this.onSweepHover = opts.onSweepHover || function () {};
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.panX = 0;
    this.panY = 0;
    this.phaseDeg = 0;
    this.autoRotate = false;
    this.showAdmittance = false;
    this.showS1p = true;
    this.primary = null;
    this.comparison = null;
    this.hoverIdx = null;
    var self = this;
    attachPanZoom(this, {
      onHover: function (mx, my) { self._pick(mx, my); },
      onLeave: function () { self.hoverIdx = null; self.onSweepHover(null); self.render(); }
    });
    this.resize();
  }
  SmithChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  SmithChart.prototype.zoomIn = function () { this.zoom = Math.min(8, this.zoom * 1.25); this.render(); };
  SmithChart.prototype.zoomOut = function () { this.zoom = Math.max(0.65, this.zoom / 1.25); this.render(); };
  SmithChart.prototype.reset = function () { this.zoom = 1; this.panX = 0; this.panY = 0; this.phaseDeg = 0; this.setAutoRotate(false); this.render(); };
  SmithChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  SmithChart.prototype.tick = function (dt) { if (this.autoRotate) { this.phaseDeg = (this.phaseDeg + dt * 40) % 360; this.render(); } };
  SmithChart.prototype.setData = function (p, c) { this.primary = p; this.comparison = c || null; this.render(); };
  SmithChart.prototype._pick = function (mx, my) {
    if (!this.primary || !this._geom) return;
    var sw = this.primary.sweep;
    var g = this._geom;
    var best = null, bestD2 = 18 * 18;
    for (var i = 0; i < sw.freq_mhz.length; i++) {
      var pt = g.toPx(sw.gamma_re[i], sw.gamma_im[i]);
      var d2 = (pt[0] - mx) * (pt[0] - mx) + (pt[1] - my) * (pt[1] - my);
      if (d2 < bestD2) { bestD2 = d2; best = i; }
    }
    if (best !== this.hoverIdx) {
      this.hoverIdx = best;
      this.onSweepHover(best);
      this.render();
    }
  };
  SmithChart.prototype.render = function () {
    if (!this.primary || !this.dim) return;
    var t = theme();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var cx = w * 0.5;
    var cy = h * 0.5;
    var R = Math.min(w, h) * 0.43 * this.zoom;
    var pr = this.phaseDeg * Math.PI / 180;
    var cp = Math.cos(pr), sp = Math.sin(pr);
    function toPx(gr, gi) {
      var rx = gr * cp - gi * sp;
      var ry = gr * sp + gi * cp;
      return [cx + rx * R, cy - ry * R];
    }
    this._geom = { cx: cx, cy: cy, R: R, toPx: toPx };

    // Clip to unit circle.
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.clip();

    // Rotate grid only when impedance chart is drawn; keep Smith reference rotated cleanly.
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(-pr);
    ctx.translate(-cx, -cy);

    // Constant resistance circles.
    var rVals = [0, 0.2, 0.5, 1, 2, 5];
    rVals.forEach(function (r) {
      var rc = r / (1 + r);
      var rad = 1 / (1 + r);
      ctx.beginPath();
      ctx.arc(cx + rc * R, cy, rad * R, 0, Math.PI * 2);
      ctx.strokeStyle = r === 1 ? t.borderStrong : t.border;
      ctx.lineWidth = r === 1 ? 1.0 : 0.7;
      ctx.stroke();
    });

    // Constant reactance arcs.
    [0.2, 0.5, 1, 2, 5].forEach(function (x) {
      var rad = 1 / x;
      ctx.beginPath();
      ctx.arc(cx + R, cy - rad * R, rad * R, 0, Math.PI * 2);
      ctx.strokeStyle = t.border;
      ctx.lineWidth = 0.7;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(cx + R, cy + rad * R, rad * R, 0, Math.PI * 2);
      ctx.stroke();
    });

    // Optional admittance grid (mirrored across origin).
    if (this.showAdmittance) {
      ctx.strokeStyle = 'rgba(79,70,229,0.22)';
      ctx.setLineDash([2, 3]);
      [0.2, 0.5, 1, 2, 5].forEach(function (g) {
        var gc = -g / (1 + g);
        ctx.beginPath();
        ctx.arc(cx + gc * R, cy, (1 / (1 + g)) * R, 0, Math.PI * 2);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(cx - R, cy - (1 / g) * R, (1 / g) * R, 0, Math.PI * 2);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(cx - R, cy + (1 / g) * R, (1 / g) * R, 0, Math.PI * 2);
        ctx.stroke();
      });
      ctx.setLineDash([]);
    }

    // Real axis.
    ctx.beginPath();
    ctx.moveTo(cx - R, cy);
    ctx.lineTo(cx + R, cy);
    ctx.strokeStyle = t.borderStrong;
    ctx.lineWidth = 0.9;
    ctx.stroke();
    ctx.restore();

    // VSWR reference circles (1.5, 2.0, 3.0).
    [[1.5, 'rgba(5,150,105,0.55)'], [2.0, 'rgba(217,119,6,0.55)'], [3.0, 'rgba(225,29,72,0.45)']].forEach(function (pair) {
      var rho = (pair[0] - 1) / (pair[0] + 1);
      ctx.beginPath();
      ctx.arc(cx, cy, rho * R, 0, Math.PI * 2);
      ctx.strokeStyle = pair[1];
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1.0;
      ctx.stroke();
      ctx.setLineDash([]);
    });

    // Comparison locus.
    if (this.comparison) {
      var csw = this.comparison.sweep;
      ctx.save();
      ctx.strokeStyle = t.indigo;
      ctx.lineWidth = 1.5;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      for (var ci = 0; ci < csw.freq_mhz.length; ci++) {
        var cpt = toPx(csw.gamma_re[ci], csw.gamma_im[ci]);
        if (ci === 0) ctx.moveTo(cpt[0], cpt[1]); else ctx.lineTo(cpt[0], cpt[1]);
      }
      ctx.stroke();
      ctx.restore();
    }

    // Optional measured .s1p overlay.
    if (this.showS1p && this.primary.measured_s1p) {
      var ms = this.primary.measured_s1p;
      ctx.strokeStyle = t.amber;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      for (var mi = 0; mi < ms.freq_mhz.length; mi++) {
        var mpt = toPx(ms.gamma_re[mi], ms.gamma_im[mi]);
        if (mi === 0) ctx.moveTo(mpt[0], mpt[1]); else ctx.lineTo(mpt[0], mpt[1]);
      }
      ctx.stroke();
    }

    // Primary sweep locus.
    var sw = this.primary.sweep;
    ctx.strokeStyle = t.teal;
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    for (var i = 0; i < sw.freq_mhz.length; i++) {
      var pt = toPx(sw.gamma_re[i], sw.gamma_im[i]);
      if (i === 0) ctx.moveTo(pt[0], pt[1]); else ctx.lineTo(pt[0], pt[1]);
    }
    ctx.stroke();

    // Design frequency marker.
    var fIdx = nearestIdx(sw.freq_mhz, this.primary.config.frequency_mhz);
    var dpt = toPx(sw.gamma_re[fIdx], sw.gamma_im[fIdx]);
    ctx.fillStyle = t.rose;
    ctx.strokeStyle = t.bg;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    ctx.arc(dpt[0], dpt[1], 4.8, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // Hover marker.
    if (this.hoverIdx !== null && sw.freq_mhz[this.hoverIdx] !== undefined) {
      var hi = this.hoverIdx;
      var hpt = toPx(sw.gamma_re[hi], sw.gamma_im[hi]);
      ctx.fillStyle = t.text;
      ctx.beginPath();
      ctx.arc(hpt[0], hpt[1], 4, 0, Math.PI * 2);
      ctx.fill();
      var xs = sw.x_ohm[hi] >= 0 ? '+' : '-';
      this.readoutEl.textContent = sw.freq_mhz[hi].toFixed(4) + ' MHz | Z=' + sw.r_ohm[hi].toFixed(1) + xs + 'j' + Math.abs(sw.x_ohm[hi]).toFixed(1) + ' | SWR ' + sw.vswr[hi].toFixed(2) + ':1';
    }
    ctx.restore();

    // Outer circle border.
    ctx.beginPath();
    ctx.arc(cx, cy, R, 0, Math.PI * 2);
    ctx.strokeStyle = t.borderStrong;
    ctx.lineWidth = 1.3;
    ctx.stroke();

    var wlShift = (this.phaseDeg / 720).toFixed(3);
    this.metaEl.textContent = 'Z0 = ' + this.primary.config.system_z0_ohm.toFixed(0) + ' ohm | Phase rot: ' + this.phaseDeg.toFixed(0) + ' deg (' + wlShift + ' lambda)';
  };

  // Shared helper for 2D Cartesian frequency sweep charts (VSWR & Impedance).
  function drawCartesianFrame(ctx, w, h, pad, t) {
    ctx.strokeStyle = t.borderStrong;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(pad.l, pad.t);
    ctx.lineTo(pad.l, h - pad.b);
    ctx.lineTo(w - pad.r, h - pad.b);
    ctx.stroke();
  }

  // 4. VSWR & Return Loss Sweep Chart
  function SwrSweepChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.metaEl = opts.metaEl;
    this.onSweepHover = opts.onSweepHover || function () {};
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.panFrac = 0.0;
    this.autoRotate = false;
    this.sweepPhase = 0;
    this.showInput = false;
    this.showRl = true;
    this.hoverIdx = null;
    this.primary = null;
    this.comparison = null;
    var self = this;
    attachPanZoom(this, {
      onDrag: function (dx) {
        self.panFrac = Math.max(-0.45, Math.min(0.45, self.panFrac - dx / Math.max(200, self.dim.w * self.zoom)));
      },
      onHover: function (mx) {
        if (!self.primary || !self._xRange) return;
        var sw = self.primary.sweep;
        var frac = (mx - self._pad.l) / Math.max(1, self.dim.w - self._pad.l - self._pad.r);
        if (frac < 0 || frac > 1) return;
        var f = self._xRange[0] + frac * (self._xRange[1] - self._xRange[0]);
        var idx = nearestIdx(sw.freq_mhz, f);
        if (idx === self.hoverIdx) return;
        self.hoverIdx = idx;
        self.onSweepHover(idx);
        self.render();
      },
      onLeave: function () { if (!self.autoRotate) { self.hoverIdx = null; self.onSweepHover(null); self.render(); } }
    });
    this.resize();
  }
  SwrSweepChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  SwrSweepChart.prototype.zoomIn = function () { this.zoom = Math.min(8, this.zoom * 1.25); this.render(); };
  SwrSweepChart.prototype.zoomOut = function () { this.zoom = Math.max(1, this.zoom / 1.25); this.render(); };
  SwrSweepChart.prototype.reset = function () { this.zoom = 1; this.panFrac = 0; this.hoverIdx = null; this.setAutoRotate(false); this.render(); };
  SwrSweepChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  SwrSweepChart.prototype.tick = function (dt) {
    if (!this.autoRotate || !this.primary) return;
    var n = this.primary.sweep.freq_mhz.length;
    this.sweepPhase = (this.sweepPhase + dt * 0.22) % 1;
    var idx = Math.floor(this.sweepPhase * (n - 1));
    if (idx !== this.hoverIdx) { this.hoverIdx = idx; this.onSweepHover(idx); this.render(); }
  };
  SwrSweepChart.prototype.setData = function (p, c) { this.primary = p; this.comparison = c || null; this.render(); };
  SwrSweepChart.prototype.render = function () {
    if (!this.primary || !this.dim) return;
    var t = theme();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var pad = { l: 42, r: this.showRl ? 42 : 16, t: 16, b: 28 };
    this._pad = pad;
    var pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    var sw = this.primary.sweep;
    var f0 = sw.freq_mhz[0], f1 = sw.freq_mhz[sw.freq_mhz.length - 1];
    var span = (f1 - f0) / this.zoom;
    var center = (f0 + f1) * 0.5 + this.panFrac * (f1 - f0);
    var xMin = Math.max(f0, center - span * 0.5);
    var xMax = Math.min(f1, xMin + span);
    xMin = Math.max(f0, xMax - span);
    this._xRange = [xMin, xMax];

    var yMin = 1.0, yMax = 8.0;
    function tx(f) { return pad.l + ((f - xMin) / Math.max(1e-6, xMax - xMin)) * pw; }
    function ty(v) { return pad.t + ph - ((Math.min(yMax, Math.max(yMin, v)) - yMin) / (yMax - yMin)) * ph; }
    function tyRl(rl) { return pad.t + ph - (Math.min(40, Math.max(0, rl)) / 40) * ph; }

    ctx.save();
    ctx.beginPath();
    ctx.rect(pad.l, pad.t, pw, ph);
    ctx.clip();

    // Shaded amateur band edges.
    var bx0 = tx(sw.band_min_mhz), bx1 = tx(sw.band_max_mhz);
    ctx.fillStyle = t.dark ? 'rgba(13,148,136,0.08)' : 'rgba(13,148,136,0.06)';
    ctx.fillRect(bx0, pad.t, Math.max(1, bx1 - bx0), ph);

    // Threshold guides.
    [[1.5, t.emerald], [2.0, t.amber], [3.0, t.rose]].forEach(function (pair) {
      var y = ty(pair[0]);
      ctx.beginPath();
      ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y);
      ctx.strokeStyle = pair[1];
      ctx.globalAlpha = 0.5;
      ctx.setLineDash([4, 3]);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
    });

    function plotLine(xs, ys, mapY, color, width, dash) {
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = width;
      if (dash) ctx.setLineDash(dash);
      ctx.beginPath();
      for (var i = 0; i < xs.length; i++) {
        var px = tx(xs[i]), py = mapY(ys[i]);
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.stroke();
      ctx.restore();
    }

    if (this.showRl) plotLine(sw.freq_mhz, sw.return_loss_db, tyRl, t.indigo, 1.5, null);
    if (this.comparison) plotLine(this.comparison.sweep.freq_mhz, this.comparison.sweep.vswr, ty, t.indigo, 1.5, [4, 4]);
    if (this.primary.measured_s1p) plotLine(this.primary.measured_s1p.freq_mhz, this.primary.measured_s1p.vswr, ty, t.amber, 1.8, null);
    plotLine(sw.freq_mhz, this.showInput ? sw.input_vswr : sw.vswr, ty, t.teal, 2.3, null);

    // Cursor.
    if (this.hoverIdx !== null && sw.freq_mhz[this.hoverIdx] !== undefined) {
      var hi = this.hoverIdx;
      var cxp = tx(sw.freq_mhz[hi]);
      ctx.strokeStyle = t.muted;
      ctx.setLineDash([2, 2]);
      ctx.beginPath(); ctx.moveTo(cxp, pad.t); ctx.lineTo(cxp, pad.t + ph); ctx.stroke();
      ctx.setLineDash([]);
      var sv = (this.showInput ? sw.input_vswr : sw.vswr)[hi];
      ctx.fillStyle = t.rose;
      ctx.beginPath(); ctx.arc(cxp, ty(sv), 3.8, 0, Math.PI * 2); ctx.fill();
      this.readoutEl.textContent = sw.freq_mhz[hi].toFixed(4) + ' MHz | SWR ' + sv.toFixed(2) + ':1 | RL ' + sw.return_loss_db[hi].toFixed(1) + ' dB';
    }
    ctx.restore();

    drawCartesianFrame(ctx, w, h, pad, t);
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    ctx.fillStyle = t.muted;
    ctx.textAlign = 'right';
    [1, 2, 3, 4, 6, 8].forEach(function (v) { ctx.fillText(v + ':1', pad.l - 5, ty(v) + 3); });
    if (this.showRl) {
      ctx.textAlign = 'left';
      ctx.fillStyle = t.indigo;
      [0, 10, 20, 30, 40].forEach(function (v) { ctx.fillText(v + 'dB', w - pad.r + 4, tyRl(v) + 3); });
    }
    ctx.textAlign = 'center';
    ctx.fillStyle = t.muted;
    for (var k = 0; k <= 4; k++) {
      var fv = xMin + (k / 4) * (xMax - xMin);
      ctx.fillText(fv.toFixed(3), tx(fv), h - 9);
    }
    this.metaEl.textContent = 'Min SWR: ' + sw.min_vswr.toFixed(2) + ':1 @ ' + sw.min_vswr_freq_mhz.toFixed(3) + ' MHz | 2:1 BW: ' + sw.bw_2_1_khz.toFixed(0) + ' kHz';
  };

  // 5. Complex Impedance (R and X vs Frequency)
  function ImpedanceSweepChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.metaEl = opts.metaEl;
    this.onSweepHover = opts.onSweepHover || function () {};
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.panFrac = 0.0;
    this.autoRotate = false;
    this.sweepPhase = 0;
    this.showS1p = true;
    this.hoverIdx = null;
    this.primary = null;
    var self = this;
    attachPanZoom(this, {
      onDrag: function (dx) {
        self.panFrac = Math.max(-0.45, Math.min(0.45, self.panFrac - dx / Math.max(200, self.dim.w * self.zoom)));
      },
      onHover: function (mx) {
        if (!self.primary || !self._xRange) return;
        var sw = self.primary.sweep;
        var frac = (mx - self._pad.l) / Math.max(1, self.dim.w - self._pad.l - self._pad.r);
        if (frac < 0 || frac > 1) return;
        var f = self._xRange[0] + frac * (self._xRange[1] - self._xRange[0]);
        var idx = nearestIdx(sw.freq_mhz, f);
        if (idx === self.hoverIdx) return;
        self.hoverIdx = idx;
        self.onSweepHover(idx);
        self.render();
      },
      onLeave: function () { if (!self.autoRotate) { self.hoverIdx = null; self.onSweepHover(null); self.render(); } }
    });
    this.resize();
  }
  ImpedanceSweepChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  ImpedanceSweepChart.prototype.zoomIn = function () { this.zoom = Math.min(8, this.zoom * 1.25); this.render(); };
  ImpedanceSweepChart.prototype.zoomOut = function () { this.zoom = Math.max(1, this.zoom / 1.25); this.render(); };
  ImpedanceSweepChart.prototype.reset = function () { this.zoom = 1; this.panFrac = 0; this.hoverIdx = null; this.setAutoRotate(false); this.render(); };
  ImpedanceSweepChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  ImpedanceSweepChart.prototype.tick = function (dt) {
    if (!this.autoRotate || !this.primary) return;
    var n = this.primary.sweep.freq_mhz.length;
    this.sweepPhase = (this.sweepPhase + dt * 0.22) % 1;
    var idx = Math.floor(this.sweepPhase * (n - 1));
    if (idx !== this.hoverIdx) { this.hoverIdx = idx; this.onSweepHover(idx); this.render(); }
  };
  ImpedanceSweepChart.prototype.setData = function (p) {
    this.primary = p;
    var yLo = -100, yHi = 150;
    if (p && p.sweep) {
      var rs = p.sweep.r_ohm, xs = p.sweep.x_ohm;
      for (var i = 0; i < rs.length; i++) {
        if (rs[i] < yLo) yLo = rs[i];
        if (rs[i] > yHi) yHi = rs[i];
        if (xs[i] < yLo) yLo = xs[i];
        if (xs[i] > yHi) yHi = xs[i];
      }
    }
    var yPad = Math.max(20, (yHi - yLo) * 0.08);
    this._yLo = Math.max(-800, yLo - yPad);
    this._yHi = Math.min(800, yHi + yPad);
    this.render();
  };
  ImpedanceSweepChart.prototype.render = function () {
    if (!this.primary || !this.dim) return;
    var t = theme();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var pad = { l: 48, r: 16, t: 16, b: 28 };
    this._pad = pad;
    var pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    var sw = this.primary.sweep;
    var f0 = sw.freq_mhz[0], f1 = sw.freq_mhz[sw.freq_mhz.length - 1];
    var span = (f1 - f0) / this.zoom;
    var center = (f0 + f1) * 0.5 + this.panFrac * (f1 - f0);
    var xMin = Math.max(f0, center - span * 0.5);
    var xMax = Math.min(f1, xMin + span);
    xMin = Math.max(f0, xMax - span);
    this._xRange = [xMin, xMax];

    var yLo = this._yLo !== undefined ? this._yLo : -120;
    var yHi = this._yHi !== undefined ? this._yHi : 170;

    function tx(f) { return pad.l + ((f - xMin) / Math.max(1e-6, xMax - xMin)) * pw; }
    function ty(v) { return pad.t + ph - ((v - yLo) / Math.max(1e-6, yHi - yLo)) * ph; }

    ctx.save();
    ctx.beginPath(); ctx.rect(pad.l, pad.t, pw, ph); ctx.clip();

    // Band shading.
    ctx.fillStyle = t.dark ? 'rgba(13,148,136,0.08)' : 'rgba(13,148,136,0.06)';
    ctx.fillRect(tx(sw.band_min_mhz), pad.t, Math.max(1, tx(sw.band_max_mhz) - tx(sw.band_min_mhz)), ph);

    // X = 0 and R = Z0 lines.
    ctx.strokeStyle = t.borderStrong;
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(pad.l, ty(0)); ctx.lineTo(w - pad.r, ty(0)); ctx.stroke();
    ctx.strokeStyle = 'rgba(13,148,136,0.45)';
    var z0 = this.primary.config.system_z0_ohm;
    ctx.beginPath(); ctx.moveTo(pad.l, ty(z0)); ctx.lineTo(w - pad.r, ty(z0)); ctx.stroke();
    ctx.setLineDash([]);

    function line(xs, ys, col, lw, dash) {
      ctx.save();
      ctx.strokeStyle = col; ctx.lineWidth = lw;
      if (dash) ctx.setLineDash(dash);
      ctx.beginPath();
      for (var i = 0; i < xs.length; i++) {
        var px = tx(xs[i]), py = ty(ys[i]);
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.stroke();
      ctx.restore();
    }

    if (this.showS1p && this.primary.measured_s1p) {
      var ms = this.primary.measured_s1p;
      line(ms.freq_mhz, ms.r_ohm, t.teal, 1.3, [3, 3]);
      line(ms.freq_mhz, ms.x_ohm, t.amber, 1.3, [3, 3]);
    }
    line(sw.freq_mhz, sw.r_ohm, t.teal, 2.2, null);
    line(sw.freq_mhz, sw.x_ohm, t.amber, 2.2, null);

    if (this.hoverIdx !== null && sw.freq_mhz[this.hoverIdx] !== undefined) {
      var hi = this.hoverIdx;
      var cxp = tx(sw.freq_mhz[hi]);
      ctx.strokeStyle = t.muted; ctx.setLineDash([2, 2]);
      ctx.beginPath(); ctx.moveTo(cxp, pad.t); ctx.lineTo(cxp, pad.t + ph); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = t.teal; ctx.beginPath(); ctx.arc(cxp, ty(sw.r_ohm[hi]), 3.5, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = t.amber; ctx.beginPath(); ctx.arc(cxp, ty(sw.x_ohm[hi]), 3.5, 0, Math.PI * 2); ctx.fill();
      this.readoutEl.textContent = sw.freq_mhz[hi].toFixed(4) + ' MHz | R: ' + sw.r_ohm[hi].toFixed(1) + ' ohm | X: ' + sw.x_ohm[hi].toFixed(1) + ' ohm';
    }
    ctx.restore();

    drawCartesianFrame(ctx, w, h, pad, t);
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    ctx.fillStyle = t.muted;
    ctx.textAlign = 'right';
    for (var yi = 0; yi <= 4; yi++) {
      var yv = yLo + (yi / 4) * (yHi - yLo);
      ctx.fillText(yv.toFixed(0), pad.l - 5, ty(yv) + 3);
    }
    ctx.textAlign = 'center';
    for (var k = 0; k <= 4; k++) {
      var fv = xMin + (k / 4) * (xMax - xMin);
      ctx.fillText(fv.toFixed(3), tx(fv), h - 9);
    }
    this.metaEl.textContent = 'Resonance (X=0): ' + sw.resonant_freq_mhz.toFixed(3) + ' MHz | Raw Z: ' + this.primary.summary.raw_feed_r_ohm.toFixed(0) + ' ohm';
  };

  // 6. Current & Voltage Standing Wave Profile
  function CurrentVoltageChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.metaEl = opts.metaEl;
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.panFrac = 0;
    this.autoRotate = false;
    this.phase = 0;
    this.powerScale = 1.0;
    this.hoverIdx = null;
    this.primary = null;
    var self = this;
    attachPanZoom(this, {
      onDrag: function (dx) { self.panFrac = Math.max(-0.45, Math.min(0.45, self.panFrac - dx / Math.max(200, self.dim.w * self.zoom))); },
      onHover: function (mx) {
        if (!self.primary || !self._pad) return;
        var cp = self.primary.current_profile;
        var frac = (mx - self._pad.l) / Math.max(1, self.dim.w - self._pad.l - self._pad.r);
        if (frac < 0 || frac > 1) return;
        var nextIdx = Math.max(0, Math.min(cp.position_m.length - 1, Math.round((self._x0 + frac * (self._x1 - self._x0)) * (cp.position_m.length - 1))));
        if (nextIdx === self.hoverIdx) return;
        self.hoverIdx = nextIdx;
        self.render();
      },
      onLeave: function () { if (!self.autoRotate) { self.hoverIdx = null; self.render(); } }
    });
    this.resize();
  }
  CurrentVoltageChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  CurrentVoltageChart.prototype.zoomIn = function () { this.zoom = Math.min(6, this.zoom * 1.25); this.render(); };
  CurrentVoltageChart.prototype.zoomOut = function () { this.zoom = Math.max(1, this.zoom / 1.25); this.render(); };
  CurrentVoltageChart.prototype.reset = function () { this.zoom = 1; this.panFrac = 0; this.hoverIdx = null; this.setAutoRotate(false); this.render(); };
  CurrentVoltageChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  CurrentVoltageChart.prototype.tick = function (dt) {
    if (!this.autoRotate || !this.primary) return;
    this.phase = (this.phase + dt * 0.35) % 1;
    var n = this.primary.current_profile.position_m.length;
    this.hoverIdx = Math.floor(this.phase * (n - 1));
    this.render();
  };
  CurrentVoltageChart.prototype.setData = function (p, powerScale) { this.primary = p; this.powerScale = powerScale || 1; this.render(); };
  CurrentVoltageChart.prototype.render = function () {
    if (!this.primary || !this.dim) return;
    var t = theme();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var pad = { l: 48, r: 58, t: 16, b: 28 };
    this._pad = pad;
    var pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    var cp = this.primary.current_profile;
    var ampScale = Math.sqrt(Math.max(0.001, this.powerScale));
    var span = 1 / this.zoom;
    var x0 = Math.max(0, 0.5 + this.panFrac - span * 0.5);
    var x1 = Math.min(1, x0 + span);
    x0 = Math.max(0, x1 - span);
    this._x0 = x0; this._x1 = x1;

    var maxI = Math.max(0.1, cp.max_current_peak_a * ampScale * 1.1);
    var maxV = Math.max(50, cp.max_voltage_peak_v * ampScale * 1.1);
    function tx(fr) { return pad.l + ((fr - x0) / Math.max(1e-6, x1 - x0)) * pw; }
    function tyI(v) { return pad.t + ph - (v / maxI) * ph; }
    function tyV(v) { return pad.t + ph - (v / maxV) * ph; }

    ctx.save();
    ctx.beginPath(); ctx.rect(pad.l, pad.t, pw, ph); ctx.clip();

    if (1500 < maxV) {
      var y15 = tyV(1500);
      ctx.strokeStyle = t.amber; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(pad.l, y15); ctx.lineTo(w - pad.r, y15); ctx.stroke();
      ctx.setLineDash([]);
    }

    // Current area + line.
    ctx.beginPath();
    for (var i = 0; i < cp.position_frac.length; i++) {
      var px = tx(cp.position_frac[i]), py = tyI(cp.current_peak_a[i] * ampScale);
      if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = t.teal; ctx.lineWidth = 2.3; ctx.stroke();
    ctx.lineTo(tx(1), pad.t + ph); ctx.lineTo(tx(0), pad.t + ph); ctx.closePath();
    ctx.fillStyle = 'rgba(13,148,136,0.10)'; ctx.fill();

    // Voltage line.
    ctx.beginPath();
    for (var j = 0; j < cp.position_frac.length; j++) {
      var pxv = tx(cp.position_frac[j]), pyv = tyV(cp.voltage_peak_v[j] * ampScale);
      if (j === 0) ctx.moveTo(pxv, pyv); else ctx.lineTo(pxv, pyv);
    }
    ctx.strokeStyle = t.rose; ctx.lineWidth = 2.2; ctx.stroke();

    if (this.hoverIdx !== null) {
      var hi = this.hoverIdx;
      var cxp = tx(cp.position_frac[hi]);
      var iv = cp.current_peak_a[hi] * ampScale;
      var vv = cp.voltage_peak_v[hi] * ampScale;
      ctx.strokeStyle = t.muted; ctx.setLineDash([2, 2]);
      ctx.beginPath(); ctx.moveTo(cxp, pad.t); ctx.lineTo(cxp, pad.t + ph); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = t.teal; ctx.beginPath(); ctx.arc(cxp, tyI(iv), 3.6, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = t.rose; ctx.beginPath(); ctx.arc(cxp, tyV(vv), 3.6, 0, Math.PI * 2); ctx.fill();
      this.readoutEl.textContent = 'Pos: ' + fmtLen(cp.position_m[hi], 2, 1) + ' (' + Math.round(cp.position_frac[hi] * 100) + '%) | I: ' + iv.toFixed(2) + ' A pk | V: ' + vv.toFixed(0) + ' V pk';
    }
    ctx.restore();

    drawCartesianFrame(ctx, w, h, pad, t);
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    ctx.textAlign = 'right'; ctx.fillStyle = t.teal;
    [0, 0.25, 0.5, 0.75, 1].forEach(function (f) { ctx.fillText((f * maxI).toFixed(1) + 'A', pad.l - 5, tyI(f * maxI) + 3); });
    ctx.textAlign = 'left'; ctx.fillStyle = t.rose;
    [0, 0.25, 0.5, 0.75, 1].forEach(function (f) { ctx.fillText((f * maxV).toFixed(0) + 'V', w - pad.r + 4, tyV(f * maxV) + 3); });
    ctx.textAlign = 'center'; ctx.fillStyle = t.muted;
    for (var k = 0; k <= 4; k++) {
      var fr = x0 + (k / 4) * (x1 - x0);
      var posM = fr * cp.element_length_m;
      ctx.fillText(posM.toFixed(1) + 'm/' + (posM * window.Antenna3D.METERS_TO_FEET).toFixed(0) + 'ft', tx(fr), h - 9);
    }
    this.metaEl.textContent = 'Max I: ' + (cp.max_current_peak_a * ampScale).toFixed(2) + ' A pk | Max V: ' + (cp.max_voltage_peak_v * ampScale).toFixed(0) + ' V pk | Element: ' + fmtLen(cp.element_length_m, 2, 1);
  };

  // 7. Azimuth x Elevation Gain Heatmap
  function GainHeatmapChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.onSelectSlice = opts.onSelectSlice || function () {};
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.azShift = 0;
    this.autoRotate = false;
    this.sliceElev = 30;
    this.sliceAz = 0;
    this.primary = null;
    this.catalog = null;
    this.offscreen = document.createElement('canvas');
    this.octx = this.offscreen.getContext('2d');
    this._imgData = null;
    this._rasterDirty = false;
    var self = this;
    attachPanZoom(this, {
      onDrag: function (dx) { self.azShift = (self.azShift - dx * 0.6 + 360) % 360; },
      onHover: function (mx, my) { self._hover(mx, my, false); }
    });
    this.wrap.addEventListener('click', function (e) {
      var rect = self.wrap.getBoundingClientRect();
      self._hover(e.clientX - rect.left, e.clientY - rect.top, true);
    });
    this.resize();
  }
  GainHeatmapChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  GainHeatmapChart.prototype.zoomIn = function () { this.zoom = Math.min(5, this.zoom * 1.25); this.render(); };
  GainHeatmapChart.prototype.zoomOut = function () { this.zoom = Math.max(1, this.zoom / 1.25); this.render(); };
  GainHeatmapChart.prototype.reset = function () { this.zoom = 1; this.azShift = 0; this.setAutoRotate(false); this.render(); };
  GainHeatmapChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  GainHeatmapChart.prototype.tick = function (dt) { if (this.autoRotate) { this.azShift = (this.azShift + dt * 36) % 360; this.render(); } };
  GainHeatmapChart.prototype._rebuildRaster = function () {
    if (!this.primary) return;
    var pat = this.primary.pattern;
    var ne = pat.elev_deg.length, na = pat.az_deg.length - 1;
    if (this.offscreen.width !== na || this.offscreen.height !== ne || !this._imgData) {
      this.offscreen.width = na;
      this.offscreen.height = ne;
      this._imgData = this.octx.createImageData(na, ne);
    }
    var data = this._imgData.data;
    var pk = pat.peak_gain_dbi;
    var dark = theme().dark;
    var lut = window.Antenna3D.getGainColorLut(dark, true);
    var scale = 255 / 30;
    var floor = pk - 30;
    for (var ei = 0; ei < ne; ei++) {
      var rowY = ne - 1 - ei;
      var row = pat.gain_dbi[ei];
      for (var ai = 0; ai < na; ai++) {
        var li = Math.max(0, Math.min(255, Math.round((row[ai] - floor) * scale))) * 3;
        var p = (rowY * na + ai) * 4;
        data[p] = lut[li];
        data[p + 1] = lut[li + 1];
        data[p + 2] = lut[li + 2];
        data[p + 3] = 255;
      }
    }
    this.octx.putImageData(this._imgData, 0, 0);
    this._lastDark = dark;
    this._rasterDirty = false;
  };
  GainHeatmapChart.prototype.setData = function (p, cat) { this.primary = p; this.catalog = cat; this._rasterDirty = true; this.render(); };
  GainHeatmapChart.prototype._hover = function (mx, my, commit) {
    if (!this.primary || !this._pad) return;
    var pw = this.dim.w - this._pad.l - this._pad.r;
    var ph = this.dim.h - this._pad.t - this._pad.b;
    var fx = (mx - this._pad.l) / Math.max(1, pw);
    var fy = 1 - (my - this._pad.t) / Math.max(1, ph);
    if (fx < 0 || fx > 1 || fy < 0 || fy > 1) return;
    var pat = this.primary.pattern;
    var azSpan = 360 / this.zoom;
    var az = ((this.azShift + fx * azSpan) % 360 + 360) % 360;
    var eMin = pat.elev_deg[0], eMax = pat.elev_deg[pat.elev_deg.length - 1];
    var el = eMin + fy * (eMax - eMin);
    var ei = nearestIdx(pat.elev_deg, el);
    var ai = nearestIdx(pat.az_deg, az);
    this.readoutEl.textContent = 'Az: ' + pat.az_deg[ai] + ' deg | El: ' + pat.elev_deg[ei] + ' deg | Gain: ' + pat.gain_dbi[ei][ai].toFixed(2) + ' dBi';
    if (commit) this.onSelectSlice(pat.elev_deg[ei], pat.az_deg[ai] % 360);
  };
  GainHeatmapChart.prototype.render = function () {
    if (!this.primary || !this.dim) return;
    var t = theme();
    if (this._rasterDirty || this._lastDark !== t.dark) this._rebuildRaster();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var pad = { l: 42, r: 16, t: 14, b: 26 };
    this._pad = pad;
    var pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    var pat = this.primary.pattern;
    var eMin = pat.elev_deg[0], eMax = pat.elev_deg[pat.elev_deg.length - 1];

    ctx.save();
    ctx.beginPath(); ctx.rect(pad.l, pad.t, pw, ph); ctx.clip();
    ctx.imageSmoothingEnabled = true;
    var fullW = pw * this.zoom;
    var shiftPx = (this.azShift / 360) * fullW;
    ctx.drawImage(this.offscreen, pad.l - shiftPx, pad.t, fullW, ph);
    ctx.drawImage(this.offscreen, pad.l - shiftPx + fullW, pad.t, fullW, ph);

    function ty(el) { return pad.t + ph - ((el - eMin) / Math.max(1, eMax - eMin)) * ph; }
    function tx(az) {
      var rel = ((az - this.azShift) % 360 + 360) % 360;
      return pad.l + (rel / (360 / this.zoom)) * pw;
    }

    // Propagation mode elevation band.
    if (this.catalog) {
      var prop = this.catalog.propagation_modes[this.primary.config.propagation_mode];
      ctx.strokeStyle = 'rgba(255,255,255,0.7)';
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1;
      [prop.target_elev_min_deg, prop.target_elev_max_deg].forEach(function (ev) {
        ctx.beginPath(); ctx.moveTo(pad.l, ty(ev)); ctx.lineTo(pad.l + pw, ty(ev)); ctx.stroke();
      });
      ctx.setLineDash([]);
    }

    // Slice crosshairs.
    ctx.strokeStyle = 'rgba(255,255,255,0.85)';
    ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.moveTo(pad.l, ty(this.sliceElev)); ctx.lineTo(pad.l + pw, ty(this.sliceElev)); ctx.stroke();
    var sx = tx.call(this, this.sliceAz);
    ctx.beginPath(); ctx.moveTo(sx, pad.t); ctx.lineTo(sx, pad.t + ph); ctx.stroke();
    ctx.restore();

    drawCartesianFrame(ctx, w, h, pad, t);
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    ctx.fillStyle = t.muted;
    ctx.textAlign = 'right';
    (pat.is_free_space ? [-90, -45, 0, 45, 90] : [0, 30, 60, 90]).forEach(function (ev) {
      ctx.fillText(ev + 'd', pad.l - 5, ty(ev) + 3);
    });
    ctx.textAlign = 'center';
    for (var k = 0; k <= 4; k++) {
      var azv = Math.round((this.azShift + (k / 4) * (360 / this.zoom)) % 360);
      ctx.fillText(azv + ' deg', pad.l + (k / 4) * pw, h - 8);
    }
  };

  // 8. Curved-Earth Ionospheric Skywave Ray Profile
  function SkywaveRayChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.panX = 0;
    this.panY = 0;
    this.autoRotate = false;
    this.sweepElev = null;
    this.sweepDir = 1;
    this.primary = null;
    var self = this;
    attachPanZoom(this, {
      onHover: function (mx) {
        var frac = Math.max(0, Math.min(1, (mx - 36) / Math.max(100, self.dim.w - 72)));
        var nextEl = Math.round((1 - frac) * 90);
        if (nextEl === self.sweepElev) return;
        self.sweepElev = nextEl;
        self.render();
      },
      onLeave: function () { if (!self.autoRotate) { self.sweepElev = null; self.render(); } }
    });
    this.resize();
  }
  SkywaveRayChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  SkywaveRayChart.prototype.zoomIn = function () { this.zoom = Math.min(5, this.zoom * 1.25); this.render(); };
  SkywaveRayChart.prototype.zoomOut = function () { this.zoom = Math.max(0.7, this.zoom / 1.25); this.render(); };
  SkywaveRayChart.prototype.reset = function () { this.zoom = 1; this.panX = 0; this.panY = 0; this.sweepElev = null; this.setAutoRotate(false); this.render(); };
  SkywaveRayChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  SkywaveRayChart.prototype.tick = function (dt) {
    if (!this.autoRotate) return;
    if (this.sweepElev === null) this.sweepElev = 5;
    this.sweepElev += this.sweepDir * dt * 28;
    if (this.sweepElev >= 90) { this.sweepElev = 90; this.sweepDir = -1; }
    if (this.sweepElev <= 0) { this.sweepElev = 0; this.sweepDir = 1; }
    this.render();
  };
  SkywaveRayChart.prototype.setData = function (p) { this.primary = p; this.render(); };
  SkywaveRayChart.prototype.render = function () {
    if (!this.primary || !this.dim) return;
    var t = theme();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var sky = this.primary.skywave;
    var maxDist = 4200; // km displayed across right of TX.
    var maxAlt = 380;   // km
    var pad = { l: 42, r: 20, t: 18, b: 30 };
    var pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    var self = this;

    // Gentle Earth curvature drop proportional to d^2 / (2 * Re_vis) for intuitive visual arc.
    function toPt(distKm, altKm) {
      var u = (distKm / maxDist) * self.zoom;
      var curvDrop = 0.22 * (distKm / maxDist) * (distKm / maxDist) * ph;
      var x = pad.l + u * pw + self.panX;
      var y = pad.t + ph * (1 - altKm / maxAlt) + curvDrop * 0.55 + self.panY;
      return [x, y];
    }

    ctx.save();
    ctx.beginPath(); ctx.rect(pad.l - 10, 0, pw + 30, h - 18); ctx.clip();

    // Draw ionospheric layers (E, F1, F2).
    var layerDefs = [
      { name: 'E', h: 110, col: t.teal },
      { name: 'F1', h: 210, col: t.indigo },
      { name: 'F2', h: 300, col: t.amber }
    ];
    layerDefs.forEach(function (ly) {
      ctx.beginPath();
      for (var d = 0; d <= maxDist; d += 120) {
        var pt = toPt(d, ly.h);
        if (d === 0) ctx.moveTo(pt[0], pt[1]); else ctx.lineTo(pt[0], pt[1]);
      }
      ctx.strokeStyle = ly.col;
      ctx.globalAlpha = 0.65;
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
      var lp = toPt(maxDist * 0.96 / self.zoom, ly.h + 14);
      ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
      ctx.fillStyle = ly.col;
      ctx.fillText(ly.name + ' (' + ly.h + ' km)', Math.min(w - 68, lp[0]), lp[1]);
    });

    // Earth surface arc.
    ctx.beginPath();
    for (var de = 0; de <= maxDist; de += 120) {
      var pte = toPt(de, 0);
      if (de === 0) ctx.moveTo(pte[0], pte[1]); else ctx.lineTo(pte[0], pte[1]);
    }
    ctx.strokeStyle = t.borderStrong;
    ctx.lineWidth = 2.0;
    ctx.stroke();

    // Gain-weighted ray fan bouncing off F2 (300 km).
    var peak = this.primary.pattern.peak_gain_dbi;
    var start = toPt(0, 0);
    sky.rays.forEach(function (ray) {
      var rel = ray.gain_dbi - peak;
      if (rel < -18) return;
      var alpha = Math.max(0.12, Math.min(0.85, 1 + rel / 20));
      var mid = toPt(ray.f2_hop_km * 0.5, 300);
      var end = toPt(ray.f2_hop_km, 0);
      ctx.strokeStyle = t.teal;
      ctx.globalAlpha = alpha;
      ctx.lineWidth = rel > -3 ? 2.0 : 1.0;
      ctx.beginPath();
      ctx.moveTo(start[0], start[1]);
      ctx.lineTo(mid[0], mid[1]);
      ctx.lineTo(end[0], end[1]);
      ctx.stroke();
      ctx.globalAlpha = 1;
    });

    // Highlight active swept/hovered elevation ray.
    var activeEl = this.sweepElev !== null ? this.sweepElev : sky.takeoff_angle_deg;
    var Re = 6371;
    var aRad = Math.max(0, Math.min(90, activeEl)) * Math.PI / 180;
    var f2Hop = 2 * Re * (Math.acos(Math.min(1, Re * Math.cos(aRad) / (Re + 300))) - aRad);
    var eHop = 2 * Re * (Math.acos(Math.min(1, Re * Math.cos(aRad) / (Re + 110))) - aRad);
    var p0 = toPt(0, 0), pm = toPt(f2Hop * 0.5, 300), p1 = toPt(f2Hop, 0);
    ctx.strokeStyle = t.rose;
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    ctx.moveTo(p0[0], p0[1]); ctx.lineTo(pm[0], pm[1]); ctx.lineTo(p1[0], p1[1]);
    ctx.stroke();
    ctx.fillStyle = t.rose;
    ctx.beginPath(); ctx.arc(p0[0], p0[1], 4, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.arc(p1[0], p1[1], 4, 0, Math.PI * 2); ctx.fill();
    ctx.restore();

    // Distance ticks.
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    ctx.fillStyle = t.muted;
    ctx.textAlign = 'center';
    [0, 500, 1000, 1500, 2000, 3000, 4000].forEach(function (dk) {
      var pt = toPt(dk, 0);
      if (pt[0] >= pad.l - 5 && pt[0] <= w - pad.r + 5) {
        ctx.fillText(dk + ' km', pt[0], h - 8);
      }
    });

    this.readoutEl.textContent =
      'Ray El: ' + activeEl.toFixed(1) + ' deg | F2 1-hop: ' + Math.round(f2Hop) + ' km (' + Math.round(f2Hop * 0.6214) +
      ' mi) | E 1-hop: ' + Math.round(eHop) + ' km | VHF/UHF LOS: ' + sky.radio_horizon_km.toFixed(1) + ' km';
  };

  // 9. Height vs Takeoff Angle / NVIS Capture / F-S Ratio Sweep Chart
  function HeightSweepChart(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.readoutEl = opts.readoutEl;
    this.onSelectIndex = opts.onSelectIndex || function () {};
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.zoom = 1.0;
    this.panFrac = 0;
    this.autoRotate = false;
    this.phase = 0;
    this.activeIdx = 0;
    this.sweep = null;
    var self = this;
    attachPanZoom(this, {
      onDrag: function (dx) { self.panFrac = Math.max(-0.4, Math.min(0.4, self.panFrac - dx / Math.max(200, self.dim.w * self.zoom))); },
      onHover: function (mx) {
        var idx = self._idxAt(mx);
        if (idx !== null && self.sweep) {
          var sn = self.sweep.snapshots[idx];
          self.readoutEl.textContent = 'h=' + sn.height_lambda.toFixed(2) + ' lambda (' + fmtLen(sn.height_m, 1, 1) + ') | TO=' + sn.takeoff_angle_deg + ' deg | F/S=' + sn.fs_ratio_db.toFixed(1) + ' dB | NVIS=' + sn.nvis_capture_pct.toFixed(1) + '% | ' + sn.pattern_shape;
        }
      }
    });
    this.wrap.addEventListener('click', function (e) {
      var rect = self.wrap.getBoundingClientRect();
      var idx = self._idxAt(e.clientX - rect.left);
      if (idx !== null) self.onSelectIndex(idx);
    });
    this.resize();
  }
  HeightSweepChart.prototype._idxAt = function (mx) {
    if (!this.sweep || !this._pad || !this._xRange) return null;
    var snaps = this.sweep.snapshots;
    if (!snaps.length) return null;
    var frac = (mx - this._pad.l) / Math.max(1, this.dim.w - this._pad.l - this._pad.r);
    if (frac < 0 || frac > 1) return null;
    var hl = this._xRange[0] + frac * (this._xRange[1] - this._xRange[0]);
    return nearestIdx(snaps, hl, function (s) { return s.height_lambda; });
  };
  HeightSweepChart.prototype.resize = function () { this.dim = setupCanvas(this.canvas, this.wrap, this.dim); this.render(); };
  HeightSweepChart.prototype.zoomIn = function () { this.zoom = Math.min(5, this.zoom * 1.25); this.render(); };
  HeightSweepChart.prototype.zoomOut = function () { this.zoom = Math.max(1, this.zoom / 1.25); this.render(); };
  HeightSweepChart.prototype.reset = function () { this.zoom = 1; this.panFrac = 0; this.setAutoRotate(false); this.render(); };
  HeightSweepChart.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  HeightSweepChart.prototype.tick = function (dt) {
    if (!this.autoRotate || !this.sweep || !this.sweep.snapshots.length) return;
    this.phase += dt * 1.1;
    var n = this.sweep.snapshots.length;
    var idx = Math.floor(this.phase) % n;
    if (idx !== this.activeIdx) {
      this.activeIdx = idx;
      this.onSelectIndex(idx);
    }
  };
  HeightSweepChart.prototype.setData = function (sweep, activeIdx) {
    this.sweep = sweep || null;
    if (typeof activeIdx === 'number') this.activeIdx = activeIdx;
    this.render();
  };
  HeightSweepChart.prototype.render = function () {
    if (!this.dim) return;
    var t = theme();
    var ctx = this.dim.ctx, w = this.dim.w, h = this.dim.h;
    ctx.setTransform(this.dim.dpr, 0, 0, this.dim.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    if (!this.sweep || !this.sweep.snapshots.length) {
      ctx.font = '12px "DM Sans", ui-sans-serif, sans-serif';
      ctx.fillStyle = t.muted;
      ctx.textAlign = 'center';
      ctx.fillText('Height sweep is shown for horizontal/wire antennas over ground.', w * 0.5, h * 0.5);
      return;
    }
    var snaps = this.sweep.snapshots;
    var pad = { l: 46, r: 46, t: 16, b: 28 };
    this._pad = pad;
    var pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
    var x0Full = snaps[0].height_lambda, x1Full = snaps[snaps.length - 1].height_lambda;
    var span = Math.max(0.05, (x1Full - x0Full) / this.zoom);
    var center = (x0Full + x1Full) * 0.5 + this.panFrac * (x1Full - x0Full);
    var xMin = Math.max(x0Full, center - span * 0.5);
    var xMax = Math.min(x1Full, xMin + span);
    xMin = Math.max(x0Full, xMax - span);
    this._xRange = [xMin, xMax];

    function tx(hl) { return pad.l + ((hl - xMin) / Math.max(1e-6, xMax - xMin)) * pw; }
    function tyLeft(v) { return pad.t + ph - (Math.min(100, Math.max(0, v)) / 100) * ph; }
    function tyFs(v) { return pad.t + ph - (Math.min(25, Math.max(0, v)) / 25) * ph; }

    ctx.save();
    ctx.beginPath(); ctx.rect(pad.l, pad.t, pw, ph); ctx.clip();
    // Subtle NVIS height zone (<= 0.25 lambda).
    var nx1 = tx(0.25);
    ctx.fillStyle = 'rgba(5,150,105,0.08)';
    ctx.fillRect(pad.l, pad.t, Math.max(0, nx1 - pad.l), ph);

    function series(key, mapY, col) {
      ctx.strokeStyle = col; ctx.lineWidth = 2.1;
      ctx.beginPath();
      snaps.forEach(function (sn, i) {
        var px = tx(sn.height_lambda), py = mapY(sn[key]);
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      });
      ctx.stroke();
      ctx.fillStyle = col;
      snaps.forEach(function (sn) {
        ctx.beginPath(); ctx.arc(tx(sn.height_lambda), mapY(sn[key]), 2.6, 0, Math.PI * 2); ctx.fill();
      });
    }
    series('takeoff_angle_deg', tyLeft, t.amber);
    series('nvis_capture_pct', tyLeft, t.emerald);
    series('fs_ratio_db', tyFs, t.teal);

    if (snaps[this.activeIdx]) {
      var ax = tx(snaps[this.activeIdx].height_lambda);
      ctx.strokeStyle = t.rose; ctx.lineWidth = 1.4; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(ax, pad.t); ctx.lineTo(ax, pad.t + ph); ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.restore();

    drawCartesianFrame(ctx, w, h, pad, t);
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    ctx.textAlign = 'right'; ctx.fillStyle = t.muted;
    [0, 25, 50, 75, 100].forEach(function (v) { ctx.fillText(String(v), pad.l - 5, tyLeft(v) + 3); });
    ctx.textAlign = 'left'; ctx.fillStyle = t.teal;
    [0, 5, 10, 15, 20, 25].forEach(function (v) { ctx.fillText(v + 'dB', w - pad.r + 4, tyFs(v) + 3); });
    ctx.textAlign = 'center'; ctx.fillStyle = t.muted;
    snaps.forEach(function (sn, i) {
      if (snaps.length <= 9 || i % 2 === 0) {
        var px = tx(sn.height_lambda);
        if (px >= pad.l && px <= w - pad.r) ctx.fillText(sn.height_lambda.toFixed(2) + 'w', px, h - 8);
      }
    });
  };

  window.Antenna2D = {
    nearestIdx: nearestIdx,
    AzimuthPolarChart: AzimuthPolarChart,
    ElevationPolarChart: ElevationPolarChart,
    SmithChart: SmithChart,
    SwrSweepChart: SwrSweepChart,
    ImpedanceSweepChart: ImpedanceSweepChart,
    CurrentVoltageChart: CurrentVoltageChart,
    GainHeatmapChart: GainHeatmapChart,
    SkywaveRayChart: SkywaveRayChart,
    HeightSweepChart: HeightSweepChart
  };
})();
