(function () {
  'use strict';

  var METERS_TO_FEET = 3.280839895013123;
  function fmtLen(meters, mDec, ftDec) {
    var m = Number(meters);
    var md = mDec === undefined ? 2 : mDec;
    var fd = ftDec === undefined ? 1 : ftDec;
    return m.toFixed(md) + ' m (' + (m * METERS_TO_FEET).toFixed(fd) + ' ft)';
  }

  var LIGHT_THEME = {
    dark: false,
    bg: '#FFFFFF',
    border: '#E7E5E4',
    borderStrong: '#D6D3D1',
    text: '#1C1917',
    muted: '#787774',
    teal: '#0D9488',
    amber: '#D97706',
    indigo: '#4F46E5',
    emerald: '#059669',
    rose: '#E11D48',
    wireStroke: 'rgba(28,25,23,0.16)',
    groundFill: 'rgba(28,25,23,0.035)',
    groundLine: 'rgba(28,25,23,0.22)'
  };
  var DARK_THEME = {
    dark: true,
    bg: '#16171D',
    border: '#292A30',
    borderStrong: '#3B3D47',
    text: '#ECE8E2',
    muted: '#9A9895',
    teal: '#0D9488',
    amber: '#D97706',
    indigo: '#4F46E5',
    emerald: '#059669',
    rose: '#E11D48',
    wireStroke: 'rgba(236,232,226,0.18)',
    groundFill: 'rgba(154,152,149,0.06)',
    groundLine: 'rgba(154,152,149,0.28)'
  };
  // Normalized world-space directional light matching the WebGL fragment shader.
  var LIGHT_LEN = Math.hypot(0.5, 0.45, 0.8);
  var LX = 0.5 / LIGHT_LEN, LY = 0.45 / LIGHT_LEN, LZ = 0.8 / LIGHT_LEN;

  function getThemeColors() {
    return document.documentElement.getAttribute('data-theme') === 'dark' ? DARK_THEME : LIGHT_THEME;
  }

  function hexToRgb(hex) {
    var h = hex.replace('#', '');
    return [
      parseInt(h.slice(0, 2), 16),
      parseInt(h.slice(2, 4), 16),
      parseInt(h.slice(4, 6), 16)
    ];
  }

  // Smooth semantic gradient: Teal (#0D9488) -> Indigo (#4F46E5) -> Amber (#D97706) -> Rose (#E11D48).
  var RAMP_STOPS = [
    { t: 0.0, c: hexToRgb('#0D9488') },
    { t: 0.38, c: hexToRgb('#4F46E5') },
    { t: 0.72, c: hexToRgb('#D97706') },
    { t: 1.0, c: hexToRgb('#E11D48') }
  ];

  function gainColorRgb(norm, dark, bgBlend) {
    var t = Math.max(0, Math.min(1, norm));
    var lo = RAMP_STOPS[0];
    var hi = RAMP_STOPS[RAMP_STOPS.length - 1];
    for (var i = 0; i < RAMP_STOPS.length - 1; i++) {
      if (t >= RAMP_STOPS[i].t && t <= RAMP_STOPS[i + 1].t) {
        lo = RAMP_STOPS[i];
        hi = RAMP_STOPS[i + 1];
        break;
      }
    }
    var f = hi.t > lo.t ? (t - lo.t) / (hi.t - lo.t) : 0;
    var r = lo.c[0] + (hi.c[0] - lo.c[0]) * f;
    var g = lo.c[1] + (hi.c[1] - lo.c[1]) * f;
    var b = lo.c[2] + (hi.c[2] - lo.c[2]) * f;
    if (bgBlend && t < 0.2) {
      var bg = dark ? [22, 23, 29] : [255, 255, 255];
      var bf = (0.2 - t) / 0.2 * 0.45;
      r = r * (1 - bf) + bg[0] * bf;
      g = g * (1 - bf) + bg[1] * bf;
      b = b * (1 - bf) + bg[2] * bf;
    }
    return [r, g, b];
  }

  // Precomputed 256-entry RGB lookup tables (plain, light bgBlend, dark bgBlend).
  function buildColorLut(dark, bgBlend) {
    var lut = new Uint8ClampedArray(256 * 3);
    for (var i = 0; i < 256; i++) {
      var rgb = gainColorRgb(i / 255, dark, bgBlend);
      lut[i * 3] = Math.round(rgb[0]);
      lut[i * 3 + 1] = Math.round(rgb[1]);
      lut[i * 3 + 2] = Math.round(rgb[2]);
    }
    return lut;
  }
  var LUT_PLAIN = buildColorLut(false, false);
  var LUT_LIGHT_BLEND = buildColorLut(false, true);
  var LUT_DARK_BLEND = buildColorLut(true, true);
  function getGainColorLut(dark, bgBlend) {
    if (!bgBlend) return LUT_PLAIN;
    return dark ? LUT_DARK_BLEND : LUT_LIGHT_BLEND;
  }

  function scaleRadius(gainDbi, peakDbi, mode) {
    var rel = Math.max(gainDbi - peakDbi, -40);
    if (mode === 'power') {
      return Math.max(0.02, Math.pow(10, rel / 10));
    }
    if (mode === 'dbi') {
      return Math.max(0.02, (rel + 40) / 40);
    }
    // ARRL standard logarithmic scale: -10 dB -> 0.5 radius, -20 dB -> 0.25, -3 dB -> 0.81.
    return Math.max(0.02, Math.pow(10, 0.030103 * rel));
  }

  function mat4Perspective(fovY, aspect, near, far) {
    var f = 1.0 / Math.tan(fovY / 2);
    var nf = 1 / (near - far);
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) * nf, -1,
      0, 0, 2 * far * near * nf, 0
    ]);
  }

  function mat4Multiply(a, b) {
    var out = new Float32Array(16);
    for (var c = 0; c < 4; c++) {
      for (var r = 0; r < 4; r++) {
        out[c * 4 + r] =
          a[0 * 4 + r] * b[c * 4 + 0] +
          a[1 * 4 + r] * b[c * 4 + 1] +
          a[2 * 4 + r] * b[c * 4 + 2] +
          a[3 * 4 + r] * b[c * 4 + 3];
      }
    }
    return out;
  }

  function mat4LookAt(eye, target, up) {
    var zx = eye[0] - target[0], zy = eye[1] - target[1], zz = eye[2] - target[2];
    var zl = Math.hypot(zx, zy, zz) || 1;
    zx /= zl; zy /= zl; zz /= zl;
    var xx = up[1] * zz - up[2] * zy;
    var xy = up[2] * zx - up[0] * zz;
    var xz = up[0] * zy - up[1] * zx;
    var xl = Math.hypot(xx, xy, xz) || 1;
    xx /= xl; xy /= xl; xz /= xl;
    var yx = zy * xz - zz * xy;
    var yy = zz * xx - zx * xz;
    var yz = zx * xy - zy * xx;
    return new Float32Array([
      xx, yx, zx, 0,
      xy, yy, zy, 0,
      xz, yz, zz, 0,
      -(xx * eye[0] + xy * eye[1] + xz * eye[2]),
      -(yx * eye[0] + yy * eye[1] + yz * eye[2]),
      -(zx * eye[0] + zy * eye[1] + zz * eye[2]),
      1
    ]);
  }

  function projectPoint(x, y, z, mvp, w, h) {
    var cx = mvp[0] * x + mvp[4] * y + mvp[8] * z + mvp[12];
    var cy = mvp[1] * x + mvp[5] * y + mvp[9] * z + mvp[13];
    var cz = mvp[2] * x + mvp[6] * y + mvp[10] * z + mvp[14];
    var cw = mvp[3] * x + mvp[7] * y + mvp[11] * z + mvp[15];
    if (cw <= 1e-4) return null;
    return {
      x: (cx / cw * 0.5 + 0.5) * w,
      y: (0.5 - cy / cw * 0.5) * h,
      z: cz / cw
    };
  }

  function Radiation3DViewer(opts) {
    this.wrap = opts.wrap;
    this.glCanvas = opts.glCanvas;
    this.swCanvas = opts.swCanvas;
    this.hudCanvas = opts.hudCanvas;
    this.swCtx = opts.swCanvas.getContext('2d');
    this.hudCtx = opts.hudCanvas.getContext('2d');
    this.metaEl = opts.metaEl;
    this.readoutEl = opts.readoutEl;
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};

    this.yaw = 0.68;
    this.pitch = 0.48;
    this.distance = 3.15;
    this.autoRotate = false;
    this.useWebGL = false;
    this.gl = null;
    this.glProg = null;
    this.buffers = {};

    this.scaleMode = 'arrl';
    this.surfaceMode = 'both';
    this.polMode = 'total';
    this.showWires = true;
    this.showGround = true;
    this.showSlices = true;
    this.showCompare = true;
    this.azSliceElevDeg = 30;
    this.elSliceAzDeg = 0;

    this.primary = null;
    this.comparison = null;
    this.compRings = null;
    this.dragging = false;
    this.lastX = 0;
    this.lastY = 0;
    this.hoverInfo = null;
    this.hoverIdx = -1;
    this._meshDirty = false;
    this._linesDirty = false;
    this._lastMeta = '';
    this._rect = null;
    this._rafPending = false;
    this._pendingRender = false;
    this._pendingHover = null;
    this._gradBar = null;
    this._gradBarH = 0;

    this._initWebGL();
    this._bindEvents();
    this.resize();
  }

  Radiation3DViewer.prototype._initWebGL = function () {
    var gl = null;
    try {
      gl = this.glCanvas.getContext('webgl', { antialias: true, alpha: true }) ||
           this.glCanvas.getContext('experimental-webgl', { antialias: true, alpha: true });
    } catch (_e) {
      gl = null;
    }
    if (!gl) {
      this.gl = null;
      this.useWebGL = false;
      this._syncCanvasVisibility();
      return;
    }

    var vsSrc = [
      'attribute vec3 aPos;',
      'attribute vec3 aNorm;',
      'attribute vec3 aCol;',
      'uniform mat4 uMvp;',
      'uniform float uUseLight;',
      'varying vec3 vCol;',
      'void main() {',
      '  gl_Position = uMvp * vec4(aPos, 1.0);',
      '  if (uUseLight > 0.5) {',
      '    vec3 n = normalize(aNorm);',
      '    vec3 l1 = normalize(vec3(0.55, 0.45, 0.85));',
      '    vec3 l2 = normalize(vec3(-0.6, -0.35, 0.4));',
      '    float d = 0.48 + 0.42 * abs(dot(n, l1)) + 0.16 * max(dot(n, l2), 0.0);',
      '    vCol = clamp(aCol * d, 0.0, 1.0);',
      '  } else {',
      '    vCol = aCol;',
      '  }',
      '}'
    ].join('\n');

    var fsSrc = [
      'precision mediump float;',
      'varying vec3 vCol;',
      'uniform float uAlpha;',
      'void main() { gl_FragColor = vec4(vCol, uAlpha); }'
    ].join('\n');

    function compile(type, src) {
      var sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
        gl.deleteShader(sh);
        return null;
      }
      return sh;
    }

    var vs = compile(gl.VERTEX_SHADER, vsSrc);
    var fs = compile(gl.FRAGMENT_SHADER, fsSrc);
    if (!vs || !fs) {
      this.useWebGL = false;
      this._syncCanvasVisibility();
      return;
    }
    var prog = gl.createProgram();
    gl.attachShader(prog, vs);
    gl.attachShader(prog, fs);
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
      this.useWebGL = false;
      this._syncCanvasVisibility();
      return;
    }

    this.gl = gl;
    this.glProg = {
      prog: prog,
      aPos: gl.getAttribLocation(prog, 'aPos'),
      aNorm: gl.getAttribLocation(prog, 'aNorm'),
      aCol: gl.getAttribLocation(prog, 'aCol'),
      uMvp: gl.getUniformLocation(prog, 'uMvp'),
      uUseLight: gl.getUniformLocation(prog, 'uUseLight'),
      uAlpha: gl.getUniformLocation(prog, 'uAlpha')
    };
    this.buffers = {
      triPos: gl.createBuffer(),
      triNorm: gl.createBuffer(),
      triCol: gl.createBuffer(),
      triIdx: gl.createBuffer(),
      linePos: gl.createBuffer(),
      lineCol: gl.createBuffer(),
      triCount: 0,
      lineCount: 0
    };
    this.useWebGL = true;
    this._syncCanvasVisibility();

    var self = this;
    this.glCanvas.addEventListener('webglcontextlost', function (ev) {
      ev.preventDefault();
      self.gl = null;
      self.useWebGL = false;
      self._syncCanvasVisibility();
      self._syncActiveCanvasSize();
      if (self.mesh) self._ensureSoftwareMesh();
      self.render();
    });
  };

  Radiation3DViewer.prototype._syncCanvasVisibility = function () {
    this.glCanvas.style.display = this.useWebGL ? 'block' : 'none';
    this.swCanvas.style.display = this.useWebGL ? 'none' : 'block';
  };

  Radiation3DViewer.prototype._syncActiveCanvasSize = function () {
    var pw = Math.floor(this.width * this.dpr);
    var ph = Math.floor(this.height * this.dpr);
    var active = this.useWebGL ? this.glCanvas : this.swCanvas;
    if (active.width !== pw || active.height !== ph) {
      active.width = pw;
      active.height = ph;
    }
    if (this.hudCanvas.width !== pw || this.hudCanvas.height !== ph) {
      this.hudCanvas.width = pw;
      this.hudCanvas.height = ph;
    }
    if (this.useWebGL && this.gl) this.gl.viewport(0, 0, this.glCanvas.width, this.glCanvas.height);
  };

  Radiation3DViewer.prototype.setEngine = function (pref) {
    this.useWebGL = pref !== 'software' && !!this.gl;
    this._syncCanvasVisibility();
    this._syncActiveCanvasSize();
    if (this.mesh) {
      if (this.useWebGL) {
        this._ensureWebGLMesh();
        this._uploadBuffers();
      } else {
        this._ensureSoftwareMesh();
      }
    }
    this.render();
  };

  Radiation3DViewer.prototype.setSurfaceMode = function (mode) {
    this.surfaceMode = mode;
    if (this.mesh && this.useWebGL && mode !== 'solid') {
      this._buildWebGLLines(getThemeColors());
      this._uploadLineBuffers();
    }
    this.render();
  };

  Radiation3DViewer.prototype._scheduleInputFrame = function () {
    if (this._rafPending) return;
    this._rafPending = true;
    var self = this;
    requestAnimationFrame(function () {
      self._rafPending = false;
      if (self._pendingRender) {
        self._pendingRender = false;
        self._pendingHover = null;
        self.render();
      } else if (self._pendingHover) {
        var pt = self._pendingHover;
        self._pendingHover = null;
        self._pickHover(pt[0], pt[1]);
      }
    });
  };

  Radiation3DViewer.prototype._bindEvents = function () {
    var self = this;
    var el = this.wrap;
    el.addEventListener('pointerenter', function () { self._rect = el.getBoundingClientRect(); });
    el.addEventListener('pointerdown', function (e) {
      self.dragging = true;
      self._rect = el.getBoundingClientRect();
      self.lastX = e.clientX;
      self.lastY = e.clientY;
      if (self.autoRotate) self.setAutoRotate(false);
      el.setPointerCapture && el.setPointerCapture(e.pointerId);
    });
    el.addEventListener('pointermove', function (e) {
      if (self.dragging) {
        var dx = e.clientX - self.lastX;
        var dy = e.clientY - self.lastY;
        self.lastX = e.clientX;
        self.lastY = e.clientY;
        self.yaw += dx * 0.0085;
        self.pitch = Math.max(-1.45, Math.min(1.48, self.pitch + dy * 0.0085));
        self.hoverInfo = null;
        self.hoverIdx = -1;
        self._pendingRender = true;
        self._scheduleInputFrame();
      } else {
        var rect = self._rect || el.getBoundingClientRect();
        self._pendingHover = [e.clientX - rect.left, e.clientY - rect.top];
        self._scheduleInputFrame();
      }
    });
    function endDrag() { self.dragging = false; }
    el.addEventListener('pointerup', endDrag);
    el.addEventListener('pointercancel', endDrag);
    el.addEventListener('pointerleave', function () {
      self.dragging = false;
      self._pendingHover = null;
      if (self.hoverInfo) {
        self.hoverInfo = null;
        self.hoverIdx = -1;
        self._renderHud();
      }
    });
    el.addEventListener('wheel', function (e) {
      e.preventDefault();
      var factor = e.deltaY > 0 ? 1.1 : 0.91;
      self.distance = Math.max(1.35, Math.min(7.5, self.distance * factor));
      self._pendingRender = true;
      self._scheduleInputFrame();
    }, { passive: false });
  };

  Radiation3DViewer.prototype.zoomIn = function () {
    this.distance = Math.max(1.35, this.distance * 0.84);
    this.render();
  };

  Radiation3DViewer.prototype.zoomOut = function () {
    this.distance = Math.min(7.5, this.distance * 1.19);
    this.render();
  };

  Radiation3DViewer.prototype.reset = function () {
    this.yaw = 0.68;
    this.pitch = 0.48;
    this.distance = 3.15;
    this.setAutoRotate(false);
    this.render();
  };

  Radiation3DViewer.prototype.setView = function (view) {
    if (view === 'iso') { this.yaw = 0.68; this.pitch = 0.48; }
    else if (view === 'top') { this.yaw = 0.0; this.pitch = 1.48; }
    else if (view === 'side') { this.yaw = Math.PI * 0.5; this.pitch = 0.04; }
    else if (view === 'front') { this.yaw = 0.0; this.pitch = 0.04; }
    this.setAutoRotate(false);
    this.render();
  };

  Radiation3DViewer.prototype.setAutoRotate = function (enabled) {
    this.autoRotate = !!enabled;
    this.onAutoRotateChange(this.autoRotate);
  };

  Radiation3DViewer.prototype.tick = function (dt) {
    if (!this.autoRotate) return;
    this.yaw = (this.yaw + dt * 0.55) % (Math.PI * 2);
    this.render();
  };

  Radiation3DViewer.prototype.resize = function () {
    var rect = this.wrap.getBoundingClientRect();
    this._rect = rect;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var w = Math.max(200, Math.floor(rect.width));
    var h = Math.max(200, Math.floor(rect.height));
    if (this.width !== w || this.height !== h || this.dpr !== dpr) {
      this.width = w;
      this.height = h;
      this.dpr = dpr;
      this._syncActiveCanvasSize();
    }
    this.render();
  };

  // Update simulation bundle without resetting camera yaw, pitch, zoom, or autoRotate.
  Radiation3DViewer.prototype.setData = function (primary, comparison) {
    this.primary = primary;
    this.comparison = comparison || null;
    this.hoverInfo = null;
    this.hoverIdx = -1;
    this._meshDirty = true;
    this.compRings = null;
    this.render();
  };

  Radiation3DViewer.prototype._rebuildCompareRings = function () {
    if (!this.comparison || !this.primary) { this.compRings = null; return; }
    var cp = this.comparison.pattern;
    var cPeak = Math.max(this.primary.pattern.peak_gain_dbi, cp.peak_gain_dbi);
    var na = cp.az_deg.length;
    var sinAz = new Float32Array(na);
    var cosAz = new Float32Array(na);
    for (var j = 0; j < na; j++) {
      var ar = cp.az_deg[j] * Math.PI / 180;
      sinAz[j] = Math.sin(ar);
      cosAz[j] = Math.cos(ar);
    }
    var rings = [];
    for (var ce = 0; ce < cp.elev_deg.length; ce += 3) {
      var er = cp.elev_deg[ce] * Math.PI / 180;
      var ceCos = Math.cos(er), ceSin = Math.sin(er);
      var coords = new Float32Array(na * 3);
      var row = cp.gain_dbi[ce];
      for (var ca = 0; ca < na; ca++) {
        var rC = scaleRadius(row[ca], cPeak, this.scaleMode);
        coords[ca * 3] = rC * ceCos * sinAz[ca];
        coords[ca * 3 + 1] = rC * ceCos * cosAz[ca];
        coords[ca * 3 + 2] = rC * ceSin;
      }
      rings.push(coords);
    }
    this.compRings = rings;
  };

  Radiation3DViewer.prototype._getGrid = function (sim) {
    if (this.polMode === 'h') return sim.pattern.gain_h_dbi;
    if (this.polMode === 'v') return sim.pattern.gain_v_dbi;
    return sim.pattern.gain_dbi;
  };

  Radiation3DViewer.prototype._buildMesh = function () {
    if (!this.primary) return;
    var pat = this.primary.pattern;
    var elev = pat.elev_deg;
    var az = pat.az_deg;
    var grid = this._getGrid(this.primary);
    var ne = elev.length;
    var na = az.length;
    var nPts = ne * na;
    var peak = pat.peak_gain_dbi;

    var sinAz = new Float32Array(na);
    var cosAz = new Float32Array(na);
    for (var j = 0; j < na; j++) {
      var ar = az[j] * Math.PI / 180;
      sinAz[j] = Math.sin(ar);
      cosAz[j] = Math.cos(ar);
    }

    var verts = new Float32Array(nPts * 3);
    var colsU8 = new Uint8ClampedArray(nPts * 3);
    var gains = new Float32Array(nPts);
    var inv255 = 1 / 255;
    var cols = this.useWebGL ? new Float32Array(nPts * 3) : null;

    for (var i = 0; i < ne; i++) {
      var er = elev[i] * Math.PI / 180;
      var ce = Math.cos(er), se = Math.sin(er);
      var row = grid[i];
      for (var aj = 0; aj < na; aj++) {
        var g = row[aj];
        var r = scaleRadius(g, peak, this.scaleMode);
        var idx = i * na + aj;
        var v3 = idx * 3;
        // +X East, +Y North, +Z Zenith.
        verts[v3] = r * ce * sinAz[aj];
        verts[v3 + 1] = r * ce * cosAz[aj];
        verts[v3 + 2] = r * se;
        gains[idx] = g;
        var li = Math.max(0, Math.min(255, Math.round((g - (peak - 30)) * (255 / 30)))) * 3;
        var cr = LUT_PLAIN[li], cg = LUT_PLAIN[li + 1], cb = LUT_PLAIN[li + 2];
        colsU8[v3] = cr;
        colsU8[v3 + 1] = cg;
        colsU8[v3 + 2] = cb;
        if (cols) {
          cols[v3] = cr * inv255;
          cols[v3 + 1] = cg * inv255;
          cols[v3 + 2] = cb * inv255;
        }
      }
    }

    this.mesh = {
      verts: verts,
      colsU8: colsU8,
      cols: cols,
      gains: gains,
      elev: elev,
      az: az,
      ne: ne,
      na: na,
      nPts: nPts,
      peak: peak,
      norms: null,
      indices: null,
      linePos: null,
      lineCol: null,
      quadIdx: null,
      quadFill: null,
      quadWire: null,
      quadStride: null,
      projX: new Float32Array(nPts),
      projY: new Float32Array(nPts),
      projZ: new Float32Array(nPts),
      projVis: new Uint8Array(nPts),
      projValid: false
    };
    this._meshDirty = false;
    if (this.useWebGL) {
      this._ensureWebGLMesh();
      this._uploadBuffers();
    } else {
      this._ensureSoftwareMesh();
    }
  };

  Radiation3DViewer.prototype._ensureWebGLMesh = function () {
    var m = this.mesh;
    if (!m || m.indices) return;
    var ne = m.ne, na = m.na, verts = m.verts;
    if (!m.cols) {
      m.cols = new Float32Array(m.nPts * 3);
      for (var c = 0; c < m.nPts * 3; c++) m.cols[c] = m.colsU8[c] / 255;
    }
    var norms = new Float32Array(m.nPts * 3);
    // Uint16Array is safe while ne * na <= 65535 (max supported 3-deg free-space grid is 7381).
    var indices = new Uint16Array((ne - 1) * (na - 1) * 6);
    var ip = 0;
    for (var ei = 0; ei < ne - 1; ei++) {
      for (var ai = 0; ai < na - 1; ai++) {
        var a = ei * na + ai, b = a + 1, c = a + na, d = c + 1;
        indices[ip++] = a; indices[ip++] = b; indices[ip++] = c;
        indices[ip++] = b; indices[ip++] = d; indices[ip++] = c;
        var a3 = a * 3, b3 = b * 3, c3 = c * 3, d3 = d * 3;
        var ax = verts[b3] - verts[a3], ay = verts[b3 + 1] - verts[a3 + 1], azv = verts[b3 + 2] - verts[a3 + 2];
        var bx = verts[c3] - verts[a3], by = verts[c3 + 1] - verts[a3 + 1], bzv = verts[c3 + 2] - verts[a3 + 2];
        var nx = ay * bzv - azv * by, ny = azv * bx - ax * bzv, nz = ax * by - ay * bx;
        norms[a3] += nx; norms[a3 + 1] += ny; norms[a3 + 2] += nz;
        norms[b3] += nx; norms[b3 + 1] += ny; norms[b3 + 2] += nz;
        norms[c3] += nx; norms[c3 + 1] += ny; norms[c3 + 2] += nz;
        norms[d3] += nx; norms[d3 + 1] += ny; norms[d3 + 2] += nz;
      }
    }
    for (var vi = 0; vi < m.nPts * 3; vi += 3) {
      var nl = Math.hypot(norms[vi], norms[vi + 1], norms[vi + 2]) || 1;
      norms[vi] /= nl; norms[vi + 1] /= nl; norms[vi + 2] /= nl;
    }
    m.norms = norms;
    m.indices = indices;
    this._buildWebGLLines(getThemeColors());
  };

  Radiation3DViewer.prototype._buildWebGLLines = function (theme) {
    var m = this.mesh;
    if (!m) return;
    if (this.surfaceMode === 'solid') {
      m.linePos = new Float32Array(0);
      m.lineCol = new Float32Array(0);
      return;
    }
    var ne = m.ne, na = m.na, verts = m.verts, cols = m.cols;
    var isWire = this.surfaceMode === 'wire';
    var maxSegs = (ne - 1) * (na - 1) * 2;
    var lp = new Float32Array(maxSegs * 6);
    var lc = new Float32Array(maxSegs * 6);
    var wr = theme.dark ? 0.92 : 0.11, wg = theme.dark ? 0.91 : 0.10, wb = theme.dark ? 0.89 : 0.09;
    var p = 0;
    for (var ei = 0; ei < ne - 1; ei++) {
      var drawE = isWire || (ei % 2 === 0);
      for (var ai = 0; ai < na - 1; ai++) {
        var drawA = isWire || (ai % 2 === 0);
        if (!drawE && !drawA) continue;
        var a3 = (ei * na + ai) * 3;
        var r0 = isWire ? cols[a3] : wr, g0 = isWire ? cols[a3 + 1] : wg, b0 = isWire ? cols[a3 + 2] : wb;
        if (drawE) {
          var b3 = a3 + 3;
          lp[p] = verts[a3]; lp[p + 1] = verts[a3 + 1]; lp[p + 2] = verts[a3 + 2];
          lp[p + 3] = verts[b3]; lp[p + 4] = verts[b3 + 1]; lp[p + 5] = verts[b3 + 2];
          lc[p] = r0; lc[p + 1] = g0; lc[p + 2] = b0; lc[p + 3] = r0; lc[p + 4] = g0; lc[p + 5] = b0;
          p += 6;
        }
        if (drawA) {
          var c3 = a3 + na * 3;
          lp[p] = verts[a3]; lp[p + 1] = verts[a3 + 1]; lp[p + 2] = verts[a3 + 2];
          lp[p + 3] = verts[c3]; lp[p + 4] = verts[c3 + 1]; lp[p + 5] = verts[c3 + 2];
          lc[p] = r0; lc[p + 1] = g0; lc[p + 2] = b0; lc[p + 3] = r0; lc[p + 4] = g0; lc[p + 5] = b0;
          p += 6;
        }
      }
    }
    m.linePos = lp.subarray(0, p);
    m.lineCol = lc.subarray(0, p);
  };

  Radiation3DViewer.prototype._ensureSoftwareMesh = function () {
    var m = this.mesh;
    if (!m || m.quadIdx) return;
    var ne = m.ne, na = m.na, verts = m.verts, colsU8 = m.colsU8;
    var nQ = (ne - 1) * (na - 1);
    var quadIdx = new Uint16Array(nQ * 4);
    var quadFill = new Array(nQ);
    var quadWire = new Array(nQ);
    var quadStride = new Uint8Array(nQ);
    var qi = 0;
    for (var ei = 0; ei < ne - 1; ei++) {
      var eEven = (ei % 2 === 0) ? 1 : 0;
      for (var ai = 0; ai < na - 1; ai++) {
        var a = ei * na + ai, b = a + 1, c = a + na, d = c + 1;
        var q4 = qi * 4;
        quadIdx[q4] = a; quadIdx[q4 + 1] = b; quadIdx[q4 + 2] = d; quadIdx[q4 + 3] = c;
        quadStride[qi] = eEven | ((ai % 2 === 0) ? 2 : 0);
        var a3 = a * 3, b3 = b * 3, c3 = c * 3, d3 = d * 3;
        var ax = verts[b3] - verts[a3], ay = verts[b3 + 1] - verts[a3 + 1], azv = verts[b3 + 2] - verts[a3 + 2];
        var bx = verts[c3] - verts[a3], by = verts[c3 + 1] - verts[a3 + 1], bzv = verts[c3 + 2] - verts[a3 + 2];
        var nx = ay * bzv - azv * by, ny = azv * bx - ax * bzv, nz = ax * by - ay * bx;
        var nl = Math.hypot(nx, ny, nz) || 1;
        var shade = 0.52 + 0.44 * Math.abs((nx * LX + ny * LY + nz * LZ) / nl);
        var ar = (colsU8[a3] + colsU8[b3] + colsU8[c3] + colsU8[d3]) * 0.25;
        var ag = (colsU8[a3 + 1] + colsU8[b3 + 1] + colsU8[c3 + 1] + colsU8[d3 + 1]) * 0.25;
        var ab = (colsU8[a3 + 2] + colsU8[b3 + 2] + colsU8[c3 + 2] + colsU8[d3 + 2]) * 0.25;
        quadFill[qi] = 'rgba(' + Math.min(255, Math.round(ar * shade)) + ',' + Math.min(255, Math.round(ag * shade)) + ',' + Math.min(255, Math.round(ab * shade)) + ',0.88)';
        quadWire[qi] = 'rgba(' + Math.round(ar) + ',' + Math.round(ag) + ',' + Math.round(ab) + ',0.8)';
        qi += 1;
      }
    }
    m.quadIdx = quadIdx;
    m.quadFill = quadFill;
    m.quadWire = quadWire;
    m.quadStride = quadStride;
    m.quadDepth = new Float32Array(nQ);
    m.quadOrder = new Int32Array(nQ);
    m.nQuads = nQ;
  };

  Radiation3DViewer.prototype._projectAllVerts = function (mvp) {
    var m = this.mesh;
    var verts = m.verts, px = m.projX, py = m.projY, pz = m.projZ, vis = m.projVis;
    var w = this.width, h = this.height, n = m.nPts;
    var m0 = mvp[0], m1 = mvp[1], m2 = mvp[2], m3 = mvp[3];
    var m4 = mvp[4], m5 = mvp[5], m6 = mvp[6], m7 = mvp[7];
    var m8 = mvp[8], m9 = mvp[9], m10 = mvp[10], m11 = mvp[11];
    var m12 = mvp[12], m13 = mvp[13], m14 = mvp[14], m15 = mvp[15];
    for (var i = 0; i < n; i++) {
      var v3 = i * 3;
      var x = verts[v3], y = verts[v3 + 1], z = verts[v3 + 2];
      var cw = m3 * x + m7 * y + m11 * z + m15;
      if (cw <= 1e-4) { vis[i] = 0; continue; }
      var invW = 1 / cw;
      px[i] = ((m0 * x + m4 * y + m8 * z + m12) * invW * 0.5 + 0.5) * w;
      py[i] = (0.5 - (m1 * x + m5 * y + m9 * z + m13) * invW * 0.5) * h;
      pz[i] = (m2 * x + m6 * y + m10 * z + m14) * invW;
      vis[i] = 1;
    }
    m.projValid = true;
  };

  Radiation3DViewer.prototype._uploadLineBuffers = function () {
    var gl = this.gl;
    if (!gl || !this.mesh) return;
    var b = this.buffers;
    gl.bindBuffer(gl.ARRAY_BUFFER, b.linePos);
    gl.bufferData(gl.ARRAY_BUFFER, this.mesh.linePos, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, b.lineCol);
    gl.bufferData(gl.ARRAY_BUFFER, this.mesh.lineCol, gl.STATIC_DRAW);
    b.lineCount = this.mesh.linePos.length / 3;
  };

  Radiation3DViewer.prototype._uploadBuffers = function () {
    var gl = this.gl;
    if (!gl || !this.mesh || !this.mesh.indices) return;
    var b = this.buffers;
    gl.bindBuffer(gl.ARRAY_BUFFER, b.triPos);
    gl.bufferData(gl.ARRAY_BUFFER, this.mesh.verts, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, b.triNorm);
    gl.bufferData(gl.ARRAY_BUFFER, this.mesh.norms, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ARRAY_BUFFER, b.triCol);
    gl.bufferData(gl.ARRAY_BUFFER, this.mesh.cols, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, b.triIdx);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, this.mesh.indices, gl.STATIC_DRAW);
    b.triCount = this.mesh.indices.length;
    this._uploadLineBuffers();
  };

  Radiation3DViewer.prototype._getMvp = function () {
    var aspect = this.width / Math.max(1, this.height);
    var targetZ = (this.primary && !this.primary.pattern.is_free_space) ? 0.25 : 0.0;
    var eye = [
      this.distance * Math.cos(this.pitch) * Math.sin(this.yaw),
      this.distance * Math.cos(this.pitch) * Math.cos(this.yaw),
      targetZ + this.distance * Math.sin(this.pitch)
    ];
    var proj = mat4Perspective(38 * Math.PI / 180, aspect, 0.1, 40.0);
    var view = mat4LookAt(eye, [0, 0, targetZ], [0, 0, 1]);
    return mat4Multiply(proj, view);
  };

  Radiation3DViewer.prototype._pickHover = function (mx, my) {
    var m = this.mesh;
    if (!m || !this.lastMvp) return;
    if (!m.projValid) this._projectAllVerts(this.lastMvp);
    var bestIdx = -1;
    var bestD2 = 16 * 16;
    var bestZ = Infinity;
    var px = m.projX, py = m.projY, pz = m.projZ, vis = m.projVis;
    var step = Math.max(1, Math.floor(m.nPts / 900));
    for (var i = 0; i < m.nPts; i += step) {
      if (!vis[i]) continue;
      var dx = px[i] - mx, dy = py[i] - my;
      var d2 = dx * dx + dy * dy;
      if (d2 < 16 * 16 && (pz[i] < bestZ - 0.02 || (Math.abs(pz[i] - bestZ) <= 0.02 && d2 < bestD2))) {
        bestD2 = d2;
        bestZ = pz[i];
        bestIdx = i;
      }
    }
    if (bestIdx === this.hoverIdx) return;
    this.hoverIdx = bestIdx;
    this.hoverInfo = bestIdx >= 0 ? {
      idx: bestIdx,
      sx: px[bestIdx],
      sy: py[bestIdx],
      g: m.gains[bestIdx],
      e: m.elev[Math.floor(bestIdx / m.na)],
      a: m.az[bestIdx % m.na]
    } : null;
    this._renderHud();
  };

  Radiation3DViewer.prototype.render = function () {
    if (!this.primary) return;
    if (this._meshDirty || !this.mesh) this._buildMesh();
    var mvp = this._getMvp();
    this.lastMvp = mvp;
    this.mesh.projValid = false;
    var theme = getThemeColors();

    if (this.useWebGL && this.gl) {
      this._renderWebGL(mvp, theme);
    } else {
      this._renderSoftware(mvp, theme);
    }
    this._renderHud(theme);

    if (this.metaEl) {
      var pat = this.primary.pattern;
      var txt =
        'Engine: ' + (this.useWebGL ? 'WebGL1' : 'Canvas 2D Software 3D') +
        ' | Grid: ' + pat.elev_deg.length + 'x' + pat.az_deg.length +
        ' | Peak: ' + pat.peak_gain_dbi.toFixed(2) + ' dBi @ El ' +
        pat.takeoff_angle_deg.toFixed(0) + ' deg, Az ' + pat.peak_azimuth_deg.toFixed(0) + ' deg';
      if (txt !== this._lastMeta) {
        this._lastMeta = txt;
        this.metaEl.textContent = txt;
      }
    }
  };

  Radiation3DViewer.prototype._renderWebGL = function (mvp, theme) {
    var gl = this.gl;
    var p = this.glProg;
    var b = this.buffers;
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
    gl.useProgram(p.prog);
    gl.uniformMatrix4fv(p.uMvp, false, mvp);

    if (this.surfaceMode !== 'wire') {
      gl.uniform1f(p.uUseLight, 1.0);
      gl.uniform1f(p.uAlpha, 0.88);
      gl.bindBuffer(gl.ARRAY_BUFFER, b.triPos);
      gl.enableVertexAttribArray(p.aPos);
      gl.vertexAttribPointer(p.aPos, 3, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, b.triNorm);
      gl.enableVertexAttribArray(p.aNorm);
      gl.vertexAttribPointer(p.aNorm, 3, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, b.triCol);
      gl.enableVertexAttribArray(p.aCol);
      gl.vertexAttribPointer(p.aCol, 3, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, b.triIdx);
      gl.enable(gl.POLYGON_OFFSET_FILL);
      gl.polygonOffset(1, 1);
      gl.drawElements(gl.TRIANGLES, b.triCount, gl.UNSIGNED_SHORT, 0);
      gl.disable(gl.POLYGON_OFFSET_FILL);
    }

    if (this.surfaceMode !== 'solid' && b.lineCount > 0) {
      gl.uniform1f(p.uUseLight, 0.0);
      gl.uniform1f(p.uAlpha, this.surfaceMode === 'wire' ? 0.85 : (theme.dark ? 0.22 : 0.20));
      gl.disableVertexAttribArray(p.aNorm);
      gl.vertexAttrib3f(p.aNorm, 0, 0, 1);
      gl.bindBuffer(gl.ARRAY_BUFFER, b.linePos);
      gl.enableVertexAttribArray(p.aPos);
      gl.vertexAttribPointer(p.aPos, 3, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, b.lineCol);
      gl.enableVertexAttribArray(p.aCol);
      gl.vertexAttribPointer(p.aCol, 3, gl.FLOAT, false, 0, 0);
      gl.drawArrays(gl.LINES, 0, b.lineCount);
    }
  };

  Radiation3DViewer.prototype._renderSoftware = function (mvp, theme) {
    var ctx = this.swCtx;
    var m = this.mesh;
    if (!m.quadIdx) this._ensureSoftwareMesh();
    var w = this.width, h = this.height;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    this._projectAllVerts(mvp);
    var px = m.projX, py = m.projY, pz = m.projZ, vis = m.projVis;
    var qIdx = m.quadIdx, qDepth = m.quadDepth, qOrder = m.quadOrder;
    var nVis = 0;
    for (var qi = 0; qi < m.nQuads; qi++) {
      var q4 = qi * 4;
      var a = qIdx[q4], b = qIdx[q4 + 1], d = qIdx[q4 + 2], c = qIdx[q4 + 3];
      if (!vis[a] || !vis[b] || !vis[d] || !vis[c]) continue;
      qDepth[qi] = pz[a] + pz[b] + pz[d] + pz[c];
      qOrder[nVis++] = qi;
    }
    var activeOrder = qOrder.subarray(0, nVis);
    activeOrder.sort(function (u, v) { return qDepth[v] - qDepth[u]; });

    var mode = this.surfaceMode;
    var drawFill = mode !== 'wire';
    var isWire = mode === 'wire';
    var drawBoth = mode === 'both';
    var qFill = m.quadFill, qWire = m.quadWire, qStride = m.quadStride;
    if (drawBoth) {
      ctx.strokeStyle = theme.wireStroke;
      ctx.lineWidth = 0.6;
    } else if (isWire) {
      ctx.lineWidth = 0.9;
    }
    var lastFill = '';
    for (var di = 0; di < nVis; di++) {
      var idx = activeOrder[di];
      var i4 = idx * 4;
      var ia = qIdx[i4], ib = qIdx[i4 + 1], id = qIdx[i4 + 2], ic = qIdx[i4 + 3];
      ctx.beginPath();
      ctx.moveTo(px[ia], py[ia]);
      ctx.lineTo(px[ib], py[ib]);
      ctx.lineTo(px[id], py[id]);
      ctx.lineTo(px[ic], py[ic]);
      ctx.closePath();
      if (drawFill) {
        var fs = qFill[idx];
        if (fs !== lastFill) { ctx.fillStyle = fs; lastFill = fs; }
        ctx.fill();
      }
      if (drawBoth && qStride[idx]) {
        ctx.stroke();
      } else if (isWire) {
        ctx.strokeStyle = qWire[idx];
        ctx.stroke();
      }
    }
  };

  Radiation3DViewer.prototype._renderHud = function (themeArg) {
    var ctx = this.hudCtx;
    var w = this.width, h = this.height;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    if (!this.primary || !this.lastMvp) return;

    var mvp = this.lastMvp;
    var theme = themeArg || getThemeColors();

    function line3(a, b, color, width, dash) {
      var pa = projectPoint(a[0], a[1], a[2], mvp, w, h);
      var pb = projectPoint(b[0], b[1], b[2], mvp, w, h);
      if (!pa || !pb) return;
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = width || 1;
      if (dash) ctx.setLineDash(dash);
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
      ctx.restore();
    }

    // Ground plane concentric rings (at z = 0).
    if (this.showGround && !this.primary.pattern.is_free_space) {
      [0.33, 0.66, 1.0, 1.25].forEach(function (rad, idx) {
        ctx.beginPath();
        var started = false;
        for (var deg = 0; deg <= 360; deg += 10) {
          var ar = deg * Math.PI / 180;
          var pr = projectPoint(rad * Math.sin(ar), rad * Math.cos(ar), 0, mvp, w, h);
          if (!pr) continue;
          if (!started) { ctx.moveTo(pr.x, pr.y); started = true; }
          else ctx.lineTo(pr.x, pr.y);
        }
        ctx.strokeStyle = theme.groundLine;
        ctx.lineWidth = idx === 2 ? 1.1 : 0.7;
        ctx.stroke();
      });
    }

    // Coordinate axes and cardinal labels.
    line3([-1.32, 0, 0], [1.32, 0, 0], theme.groundLine, 1, [3, 3]);
    line3([0, -1.32, 0], [0, 1.32, 0], theme.groundLine, 1, [3, 3]);
    line3([0, 0, this.primary.pattern.is_free_space ? -1.15 : 0], [0, 0, 1.25], theme.groundLine, 1, [3, 3]);

    var labels = [
      { pos: [0, 1.44, 0], text: 'N (0)' },
      { pos: [1.44, 0, 0], text: 'E (90)' },
      { pos: [0, -1.44, 0], text: 'S (180)' },
      { pos: [-1.44, 0, 0], text: 'W (270)' },
      { pos: [0, 0, 1.34], text: '+Z' }
    ];
    ctx.font = '10.5px "IBM Plex Mono", ui-monospace, monospace';
    ctx.fillStyle = theme.muted;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    labels.forEach(function (lb) {
      var pr = projectPoint(lb.pos[0], lb.pos[1], lb.pos[2], mvp, w, h);
      if (pr) ctx.fillText(lb.text, pr.x, pr.y);
    });

    // Optional slice plane rings aligned with the 2D polar plots.
    if (this.showSlices) {
      var er = this.azSliceElevDeg * Math.PI / 180;
      ctx.save();
      ctx.strokeStyle = theme.teal;
      ctx.lineWidth = 1.4;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      var s1 = false;
      for (var d = 0; d <= 360; d += 10) {
        var ar = d * Math.PI / 180;
        var pr = projectPoint(Math.cos(er) * Math.sin(ar) * 1.05, Math.cos(er) * Math.cos(ar) * 1.05, Math.sin(er) * 1.05, mvp, w, h);
        if (!pr) continue;
        if (!s1) { ctx.moveTo(pr.x, pr.y); s1 = true; } else ctx.lineTo(pr.x, pr.y);
      }
      ctx.stroke();

      var azr = this.elSliceAzDeg * Math.PI / 180;
      ctx.strokeStyle = theme.amber;
      ctx.beginPath();
      var s2 = false;
      var eStart = this.primary.pattern.is_free_space ? -180 : 0;
      for (var ed = eStart; ed <= 180; ed += 10) {
        var radE = ed * Math.PI / 180;
        var pr2 = projectPoint(Math.cos(radE) * Math.sin(azr) * 1.05, Math.cos(radE) * Math.cos(azr) * 1.05, Math.sin(radE) * 1.05, mvp, w, h);
        if (!pr2) continue;
        if (!s2) { ctx.moveTo(pr2.x, pr2.y); s2 = true; } else ctx.lineTo(pr2.x, pr2.y);
      }
      ctx.stroke();
      ctx.restore();
    }

    // Optional comparison ghost wireframe along precomputed azimuth rings.
    if (this.showCompare && this.comparison) {
      if (!this.compRings) this._rebuildCompareRings();
      if (this.compRings) {
        ctx.save();
        ctx.strokeStyle = 'rgba(79,70,229,0.55)';
        ctx.lineWidth = 1.1;
        ctx.beginPath();
        for (var ri = 0; ri < this.compRings.length; ri++) {
          var coords = this.compRings[ri];
          var startedC = false;
          for (var ci = 0; ci < coords.length; ci += 3) {
            var prC = projectPoint(coords[ci], coords[ci + 1], coords[ci + 2], mvp, w, h);
            if (!prC) { startedC = false; continue; }
            if (!startedC) { ctx.moveTo(prC.x, prC.y); startedC = true; } else ctx.lineTo(prC.x, prC.y);
          }
        }
        ctx.stroke();
        ctx.restore();
      }
    }

    // Scaled antenna wire geometry inset at origin (z anchored at ground).
    if (this.showWires) {
      var wires = this.primary.geometry.wires;
      var maxSpan = 1e-3;
      wires.forEach(function (wr) {
        [wr.p1, wr.p2].forEach(function (pt) {
          maxSpan = Math.max(maxSpan, Math.abs(pt[0]), Math.abs(pt[1]), Math.abs(pt[2]));
        });
      });
      var sc = 0.55 / maxSpan;
      wires.forEach(function (wr) {
        var col = (wr.role === 'radial' || wr.role === 'inactive_tail') ? theme.muted
          : wr.role === 'reflector' ? theme.indigo
          : wr.role === 'director' ? theme.emerald
          : theme.text;
        line3(
          [wr.p1[0] * sc, wr.p1[1] * sc, wr.p1[2] * sc],
          [wr.p2[0] * sc, wr.p2[1] * sc, wr.p2[2] * sc],
          col,
          wr.role === 'radial' ? 1.0 : (wr.role === 'inactive_tail' ? 1.6 : 2.6),
          wr.role === 'inactive_tail' ? [4, 4] : null
        );
      });
      (this.primary.geometry.insulators || []).forEach(function (ins) {
        var ipr = projectPoint(ins[0] * sc, ins[1] * sc, ins[2] * sc, mvp, w, h);
        if (ipr) {
          ctx.fillStyle = theme.amber;
          ctx.fillRect(ipr.x - 3.5, ipr.y - 3.5, 7, 7);
        }
      });
      var fps = this.primary.geometry.feed_points_m || [this.primary.geometry.feed_point_m];
      fps.forEach(function (fp) {
        var fpr = projectPoint(fp[0] * sc, fp[1] * sc, fp[2] * sc, mvp, w, h);
        if (fpr) {
          ctx.fillStyle = theme.rose;
          ctx.beginPath();
          ctx.arc(fpr.x, fpr.y, 4, 0, Math.PI * 2);
          ctx.fill();
        }
      });
    }

    // Vertical colorbar legend on the left edge (single cached linear gradient).
    var barX = 14, barY = 20, barW = 10, barH = Math.max(20, Math.min(180, h - 54));
    if (!this._gradBar || this._gradBarH !== barH) {
      var grad = ctx.createLinearGradient(barX, barY, barX, barY + barH);
      for (var si = 0; si < RAMP_STOPS.length; si++) {
        var st = RAMP_STOPS[si];
        grad.addColorStop(1 - st.t, 'rgb(' + st.c[0] + ',' + st.c[1] + ',' + st.c[2] + ')');
      }
      this._gradBar = grad;
      this._gradBarH = barH;
    }
    ctx.fillStyle = this._gradBar;
    ctx.fillRect(barX, barY, barW, barH);
    ctx.strokeStyle = theme.borderStrong;
    ctx.lineWidth = 1;
    ctx.strokeRect(barX, barY, barW, barH);
    ctx.textAlign = 'left';
    ctx.fillStyle = theme.muted;
    ctx.font = '10px "IBM Plex Mono", ui-monospace, monospace';
    var pk = this.mesh.peak;
    [0, 0.5, 1].forEach(function (frac) {
      var val = pk - frac * 30;
      ctx.fillText(val.toFixed(1) + ' dBi', barX + barW + 6, barY + frac * barH);
    });

    // Hover crosshair and readout.
    if (this.hoverInfo) {
      var hi = this.hoverInfo;
      ctx.fillStyle = theme.text;
      ctx.strokeStyle = theme.bg;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(hi.sx, hi.sy, 4.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      if (this.readoutEl) {
        this.readoutEl.textContent =
          'Az: ' + hi.a.toFixed(0) + ' deg | El: ' + hi.e.toFixed(0) +
          ' deg | Gain: ' + hi.g.toFixed(2) + ' dBi (' + (hi.g - 2.15).toFixed(2) +
          ' dBd) | Rel: ' + (hi.g - pk).toFixed(2) + ' dB';
      }
    }
  };

  // Dedicated interactive 3D physical antenna wire geometry viewer.
  function WireGeometry3DViewer(opts) {
    this.wrap = opts.wrap;
    this.canvas = opts.canvas;
    this.ctx = opts.canvas.getContext('2d');
    this.metaEl = opts.metaEl;
    this.onAutoRotateChange = opts.onAutoRotateChange || function () {};
    this.yaw = 0.62;
    this.pitch = 0.42;
    this.distance = 2.85;
    this.autoRotate = false;
    this.units = 'both';
    this.showCurrent = true;
    this.showLabels = true;
    this.primary = null;
    this.dragging = false;
    this.lastX = 0;
    this.lastY = 0;
    this._bindEvents();
    this.resize();
  }

  WireGeometry3DViewer.prototype._bindEvents = function () {
    var self = this;
    var el = this.wrap;
    el.addEventListener('pointerdown', function (e) {
      self.dragging = true;
      self.lastX = e.clientX;
      self.lastY = e.clientY;
      if (self.autoRotate) self.setAutoRotate(false);
      el.setPointerCapture && el.setPointerCapture(e.pointerId);
    });
    el.addEventListener('pointermove', function (e) {
      if (!self.dragging) return;
      self.yaw += (e.clientX - self.lastX) * 0.0085;
      self.pitch = Math.max(-0.2, Math.min(1.48, self.pitch + (e.clientY - self.lastY) * 0.0085));
      self.lastX = e.clientX;
      self.lastY = e.clientY;
      self.render();
    });
    el.addEventListener('pointerup', function () { self.dragging = false; });
    el.addEventListener('pointercancel', function () { self.dragging = false; });
    el.addEventListener('wheel', function (e) {
      e.preventDefault();
      self.distance = Math.max(1.2, Math.min(6.5, self.distance * (e.deltaY > 0 ? 1.1 : 0.91)));
      self.render();
    }, { passive: false });
  };

  WireGeometry3DViewer.prototype.zoomIn = function () { this.distance = Math.max(1.2, this.distance * 0.84); this.render(); };
  WireGeometry3DViewer.prototype.zoomOut = function () { this.distance = Math.min(6.5, this.distance * 1.19); this.render(); };
  WireGeometry3DViewer.prototype.reset = function () { this.yaw = 0.62; this.pitch = 0.42; this.distance = 2.85; this.setAutoRotate(false); this.render(); };
  WireGeometry3DViewer.prototype.setAutoRotate = function (en) { this.autoRotate = !!en; this.onAutoRotateChange(this.autoRotate); };
  WireGeometry3DViewer.prototype.tick = function (dt) { if (this.autoRotate) { this.yaw = (this.yaw + dt * 0.5) % (Math.PI * 2); this.render(); } };

  WireGeometry3DViewer.prototype.resize = function () {
    var rect = this.wrap.getBoundingClientRect();
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.width = Math.max(200, Math.floor(rect.width));
    this.height = Math.max(200, Math.floor(rect.height));
    var pw = Math.floor(this.width * this.dpr);
    var ph = Math.floor(this.height * this.dpr);
    if (this.canvas.width !== pw || this.canvas.height !== ph) {
      this.canvas.width = pw;
      this.canvas.height = ph;
    }
    this.render();
  };

  WireGeometry3DViewer.prototype.setData = function (primary) {
    this.primary = primary;
    this.render();
  };

  WireGeometry3DViewer.prototype.render = function () {
    if (!this.primary) return;
    var ctx = this.ctx;
    var w = this.width, h = this.height;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    var theme = getThemeColors();
    var geom = this.primary.geometry;
    var wires = geom.wires;
    var cfg = this.primary.config;
    var isFs = this.primary.pattern.is_free_space;
    var unitMode = this.units;
    function fmtGeomLen(meters) {
      if (unitMode === 'ft') return (meters * METERS_TO_FEET).toFixed(2) + ' ft';
      if (unitMode === 'm') return meters.toFixed(2) + ' m';
      return fmtLen(meters, 2, 1);
    }

    var maxXY = 0.5, maxZ = 0.5;
    wires.forEach(function (wr) {
      [wr.p1, wr.p2].forEach(function (p) {
        maxXY = Math.max(maxXY, Math.hypot(p[0], p[1]));
        maxZ = Math.max(maxZ, Math.abs(p[2]));
      });
    });
    var scale = 1.0 / Math.max(maxXY, maxZ, 0.5);
    var midZ = isFs ? 0 : Math.min(0.45, maxZ * scale * 0.45);

    var eye = [
      this.distance * Math.cos(this.pitch) * Math.sin(this.yaw),
      this.distance * Math.cos(this.pitch) * Math.cos(this.yaw),
      midZ + this.distance * Math.sin(this.pitch)
    ];
    var mvp = mat4Multiply(mat4Perspective(38 * Math.PI / 180, w / Math.max(1, h), 0.1, 40), mat4LookAt(eye, [0, 0, midZ], [0, 0, 1]));

    function proj(p) { return projectPoint(p[0] * scale, p[1] * scale, p[2] * scale, mvp, w, h); }

    // Ground circle and axes.
    if (!isFs) {
      var gRad = Math.max(maxXY * 1.15, maxZ * 0.5);
      ctx.beginPath();
      var st = false;
      for (var d = 0; d <= 360; d += 10) {
        var ar = d * Math.PI / 180;
        var pr = proj([gRad * Math.sin(ar), gRad * Math.cos(ar), 0]);
        if (!pr) continue;
        if (!st) { ctx.moveTo(pr.x, pr.y); st = true; } else ctx.lineTo(pr.x, pr.y);
      }
      ctx.fillStyle = theme.groundFill;
      ctx.fill();
      ctx.strokeStyle = theme.groundLine;
      ctx.lineWidth = 1;
      ctx.stroke();

      // Support mast to feedpoint.
      var fp = geom.feed_point_m;
      if (fp[2] > 0.05) {
        var pBot = proj([fp[0], fp[1], 0]);
        var pTop = proj(fp);
        if (pBot && pTop) {
          ctx.save();
          ctx.strokeStyle = theme.muted;
          ctx.setLineDash([4, 3]);
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.moveTo(pBot.x, pBot.y);
          ctx.lineTo(pTop.x, pTop.y);
          ctx.stroke();
          ctx.restore();
          if (this.showLabels) {
            ctx.font = '10.5px "IBM Plex Mono", ui-monospace, monospace';
            ctx.fillStyle = theme.muted;
            ctx.fillText('h = ' + fmtGeomLen(fp[2]), pBot.x + 8, (pBot.y + pTop.y) * 0.5);
          }
        }
      }
    }

    // Draw wires and current envelopes.
    var maxI = 0.001;
    wires.forEach(function (wr) { if (wr.role !== 'radial' && wr.role !== 'inactive_tail') maxI = Math.max(maxI, wr.current_mag); });

    var showCur = this.showCurrent;
    var showLbl = this.showLabels;
    var atype = cfg.antenna_type;

    wires.forEach(function (wr) {
      var p1 = proj(wr.p1), p2 = proj(wr.p2);
      if (!p1 || !p2) return;
      var isTail = wr.role === 'inactive_tail';
      var col = (wr.role === 'radial' || isTail) ? theme.muted
        : wr.role === 'reflector' ? theme.indigo
        : wr.role === 'director' ? theme.emerald
        : theme.teal;
      ctx.save();
      ctx.strokeStyle = col;
      ctx.lineWidth = wr.role === 'radial' ? 1.1 : (isTail ? 2.0 : 3.0);
      ctx.lineCap = 'round';
      if (isTail) ctx.setLineDash([6, 4]);
      ctx.beginPath();
      ctx.moveTo(p1.x, p1.y);
      ctx.lineTo(p2.x, p2.y);
      ctx.stroke();
      ctx.restore();

      if (showCur && wr.role !== 'radial' && !isTail && wr.current_mag > 0.01) {
        var amp = (wr.current_mag / maxI) * Math.max(maxXY, maxZ) * 0.16;
        var isVert = Math.abs(wr.p2[2] - wr.p1[2]) > Math.hypot(wr.p2[0] - wr.p1[0], wr.p2[1] - wr.p1[1]);
        ctx.save();
        ctx.strokeStyle = theme.rose;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        for (var s = 0; s <= 24; s++) {
          var t = s / 24;
          var env = atype === 'vertical' ? Math.cos(Math.PI * 0.5 * t) : Math.sin(Math.PI * t);
          var wx = wr.p1[0] + (wr.p2[0] - wr.p1[0]) * t;
          var wy = wr.p1[1] + (wr.p2[1] - wr.p1[1]) * t;
          var wz = wr.p1[2] + (wr.p2[2] - wr.p1[2]) * t;
          if (isVert) wx += amp * env;
          else wz += amp * env;
          var pe = proj([wx, wy, wz]);
          if (!pe) continue;
          if (s === 0) ctx.moveTo(pe.x, pe.y); else ctx.lineTo(pe.x, pe.y);
        }
        ctx.stroke();
        ctx.restore();
      }

      if (showLbl && wr.role !== 'radial') {
        var pm = proj([
          (wr.p1[0] + wr.p2[0]) * 0.5,
          (wr.p1[1] + wr.p2[1]) * 0.5,
          (wr.p1[2] + wr.p2[2]) * 0.5
        ]);
        if (pm) {
          ctx.font = '10.5px "IBM Plex Mono", ui-monospace, monospace';
          ctx.fillStyle = theme.text;
          ctx.textAlign = 'center';
          ctx.fillText(wr.name + ': ' + fmtGeomLen(wr.length_m), pm.x, pm.y - 10);
        }
      }
    });

    // Non-conductive plastic insulator connector markers (linked_wire).
    (geom.insulators || []).forEach(function (ins) {
      var ipr = proj(ins);
      if (!ipr) return;
      ctx.fillStyle = theme.amber;
      ctx.strokeStyle = theme.bg;
      ctx.lineWidth = 1.6;
      ctx.fillRect(ipr.x - 5, ipr.y - 5, 10, 10);
      ctx.strokeRect(ipr.x - 5, ipr.y - 5, 10, 10);
      if (showLbl) {
        ctx.font = '9.5px "IBM Plex Mono", ui-monospace, monospace';
        ctx.fillStyle = theme.amber;
        ctx.textAlign = 'center';
        ctx.fillText('INS', ipr.x, ipr.y + 15);
      }
    });

    // Feedpoint marker(s) for single- and multi-driven antennas.
    var fps = geom.feed_points_m || [geom.feed_point_m];
    fps.forEach(function (fp) {
      var fpr = proj(fp);
      if (fpr) {
        ctx.fillStyle = theme.rose;
        ctx.strokeStyle = theme.bg;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(fpr.x, fpr.y, 5.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    });

    if (this.metaEl) {
      var radTxt = geom.radial_count_configured ? ' | ' + geom.radial_count_configured + ' radials' : '';
      this.metaEl.textContent =
        'Conductor: ' + this.primary.summary.wire_name + ' | Heading: ' + cfg.azimuth_deg.toFixed(0) + ' deg' + radTxt;
    }
  };

  window.Antenna3D = {
    Radiation3DViewer: Radiation3DViewer,
    WireGeometry3DViewer: WireGeometry3DViewer,
    getThemeColors: getThemeColors,
    gainColorRgb: gainColorRgb,
    getGainColorLut: getGainColorLut,
    scaleRadius: scaleRadius,
    METERS_TO_FEET: METERS_TO_FEET,
    fmtLen: fmtLen
  };
})();
