/**
 * BlueMoon v1.0 — Landing Page Architectural Showcase 3D Diorama
 * High-detail, cinema-grade architectural showcase model with minimal UI controls:
 * articulated 30-story tower, fountain water arcs, glowing lantern pergola, fireflies,
 * koi fish, lily pads, strolling residents & pets (strictly on land/bridges),
 * detailed cratered moon, drifting clouds & 12 zodiac constellations.
 */
(function () {
  "use strict";

  const root = document.getElementById("bmLanding3dRoot");
  const canvas = document.getElementById("bmLanding3dCanvas");
  if (!root || !canvas) return;

  const ctx = canvas.getContext("2d");
  const moodBtn = document.getElementById("bmL3dMood");
  const spinBtn = document.getElementById("bmL3dSpin");

  let atmosphere = "night"; // 'night' | 'twilight'
  let autoSpin = true;
  let dragging = false;
  let lastPtr = { x: 0, y: 0 };
  let width = 1000;
  let height = 560;

  const MIN_ZOOM = 0.94;
  const MAX_ZOOM = 1.42;
  const cam = {
    yaw: -0.58,
    pitch: 0.41,
    zoom: 1.04,
    panY: 4,
    targetYaw: -0.58,
    targetPitch: 0.41,
    targetZoom: 1.04,
    targetPanY: 4,
  };

  // Pre-seeded realistic evening window lighting pattern (warm lived-in look)
  const WINDOW_PALETTE = ["#fde68a", "#fcd34d", "#fed7aa", "#fef3c7"];
  const FLOOR_LIGHTS = [];
  for (let f = 1; f <= 30; f++) {
    const mask = [];
    for (let w = 0; w < 8; w++) {
      const h = (f * 37 + w * 19 + f * w * 7) % 11;
      const lit = f <= 2 || f === 30 || h < 6;
      mask.push({ lit: lit, col: WINDOW_PALETTE[(f + w) % WINDOW_PALETTE.length] });
    }
    FLOOR_LIGHTS.push(mask);
  }

  const STARS = Array.from({ length: 78 }, (_, i) => ({
    x: ((i * 73) % 98) / 100,
    y: ((i * 41) % 54) / 100,
    r: 0.65 + (i % 3) * 0.45,
    phase: i * 1.13,
  }));

  const METEORS = [
    { x: 0.82, y: 0.12, offset: 0.0 },
    { x: 0.48, y: 0.08, offset: 0.44 },
    { x: 0.94, y: 0.22, offset: 0.77 },
  ];

  const CLOUDS = [
    { x: 0.11, y: 0.14, scale: 1.1, speed: 0.000007, puffs: [[-28, 4, 19], [0, -5, 26], [28, 3, 20], [48, 7, 14]] },
    { x: 0.56, y: 0.10, scale: 0.95, speed: 0.000005, puffs: [[-24, 4, 16], [2, -5, 23], [26, 2, 18], [-42, 7, 13]] },
    { x: 0.84, y: 0.22, scale: 1.18, speed: 0.000006, puffs: [[-30, 5, 20], [-4, -4, 26], [24, 2, 20], [46, 6, 14]] },
    { x: 0.34, y: 0.27, scale: 0.82, speed: 0.000009, puffs: [[-20, 3, 14], [0, -3, 19], [20, 3, 15]] },
  ];

  function getCurrentZodiacId() {
    const now = new Date();
    const m = now.getMonth() + 1;
    const d = now.getDate();
    if ((m === 3 && d >= 21) || (m === 4 && d <= 19)) return "aries";
    if ((m === 4 && d >= 20) || (m === 5 && d <= 20)) return "taurus";
    if ((m === 5 && d >= 21) || (m === 6 && d <= 20)) return "gemini";
    if ((m === 6 && d >= 21) || (m === 7 && d <= 22)) return "cancer";
    if ((m === 7 && d >= 23) || (m === 8 && d <= 22)) return "leo";
    if ((m === 8 && d >= 23) || (m === 9 && d <= 22)) return "virgo";
    if ((m === 9 && d >= 23) || (m === 10 && d <= 22)) return "libra";
    if ((m === 10 && d >= 23) || (m === 11 && d <= 21)) return "scorpius";
    if ((m === 11 && d >= 22) || (m === 12 && d <= 21)) return "sagittarius";
    if ((m === 12 && d >= 22) || (m === 1 && d <= 19)) return "capricornus";
    if ((m === 1 && d >= 20) || (m === 2 && d <= 18)) return "aquarius";
    return "pisces";
  }

  const ACTIVE_ZODIAC_ID = getCurrentZodiacId();

  const ZODIAC = [
    { id: "aries", sym: "♈", vi: "Bạch Dương", cx: 0.29, cy: 0.10, stars: [[-16, -4], [-4, -2], [8, 2], [14, 9]], edges: [[0, 1], [1, 2], [2, 3]] },
    { id: "taurus", sym: "♉", vi: "Kim Ngưu", cx: 0.40, cy: 0.09, stars: [[-16, -10], [-4, -2], [6, 3], [-14, 8], [-2, 4], [15, 10]], edges: [[0, 1], [1, 2], [3, 4], [4, 2], [2, 5]] },
    { id: "gemini", sym: "♊", vi: "Song Tử", cx: 0.52, cy: 0.09, stars: [[-10, -12], [6, -12], [-8, 0], [8, 0], [-12, 12], [4, 12], [14, 10]], edges: [[0, 1], [0, 2], [2, 4], [1, 3], [3, 5], [3, 6], [2, 3]] },
    { id: "cancer", sym: "♋", vi: "Cự Giải", cx: 0.64, cy: 0.09, stars: [[0, -13], [0, -1], [-12, 10], [12, 9], [10, -8]], edges: [[0, 1], [1, 2], [1, 3], [1, 4]] },
    { id: "leo", sym: "♌", vi: "Sư Tử", cx: 0.76, cy: 0.10, stars: [[-14, -10], [-7, -14], [-3, -6], [-10, 0], [-2, 6], [10, 2], [16, 10]], edges: [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 6], [4, 6]] },
    { id: "virgo", sym: "♍", vi: "Xử Nữ", cx: 0.89, cy: 0.11, stars: [[-14, -8], [-4, -2], [8, -10], [6, 2], [-6, 10], [15, 10]], edges: [[0, 1], [1, 2], [1, 3], [3, 2], [1, 4], [3, 5]] },
    { id: "libra", sym: "♎", vi: "Thiên Bình", cx: 0.11, cy: 0.30, stars: [[0, -12], [-12, -2], [12, -2], [-8, 10], [8, 10]], edges: [[0, 1], [0, 2], [1, 2], [1, 3], [2, 4]] },
    { id: "scorpius", sym: "♏", vi: "Bọ Cạp", cx: 0.24, cy: 0.33, stars: [[-14, -10], [-8, -6], [-12, 0], [-2, -2], [4, 4], [8, 11], [15, 11], [16, 4]], edges: [[0, 1], [2, 1], [1, 3], [3, 4], [4, 5], [5, 6], [6, 7]] },
    { id: "sagittarius", sym: "♐", vi: "Nhân Mã", cx: 0.37, cy: 0.24, stars: [[-12, -6], [0, -12], [10, -4], [-8, 6], [6, 8], [16, 2], [-16, 2]], edges: [[0, 1], [1, 2], [0, 3], [3, 4], [4, 2], [2, 5], [0, 6]] },
    { id: "capricornus", sym: "♑", vi: "Ma Kết", cx: 0.73, cy: 0.24, stars: [[-15, -8], [-2, -2], [14, -10], [8, 4], [-4, 10], [-12, 2]], edges: [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 0]] },
    { id: "aquarius", sym: "♒", vi: "Bảo Bình", cx: 0.85, cy: 0.27, stars: [[-14, -8], [-4, -10], [2, -2], [12, -6], [8, 8], [-6, 10]], edges: [[0, 1], [1, 2], [2, 3], [2, 4], [4, 5]] },
    { id: "pisces", sym: "♓", vi: "Song Ngư", cx: 0.93, cy: 0.36, stars: [[-14, -10], [-8, -2], [0, 10], [10, 0], [14, -8], [6, -10]], edges: [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 3]] },
  ];

  // Koi fish strictly inside the river channel
  const FISH = [
    { path: [[-188, 72], [-126, 60], [-78, 50]], speed: 0.00012, offset: 0.05, col: "#fb923c" },
    { path: [[-174, 84], [-104, 70], [-62, 60]], speed: 0.00009, offset: 0.48, col: "#facc15" },
    { path: [[-18, 74], [38, 96], [96, 114]], speed: 0.00011, offset: 0.22, col: "#f87171" },
    { path: [[12, 96], [68, 114], [130, 128]], speed: 0.00010, offset: 0.68, col: "#fef08a" },
    { path: [[82, 118], [148, 130], [202, 138]], speed: 0.00013, offset: 0.34, col: "#fb923c" },
    { path: [[112, 108], [166, 122], [206, 126]], speed: 0.00008, offset: 0.82, col: "#e0f2fe" },
    { path: [[-146, 56], [-94, 44], [-58, 36]], speed: 0.00010, offset: 0.16, col: "#fb7185" },
    { path: [[44, 106], [102, 120], [162, 132]], speed: 0.00011, offset: 0.54, col: "#ffffff" },
  ];

  // Residents strictly on dry plaza, park paths & bridge decks
  const WALKERS = [
    { path: [[-8, 24], [48, 28], [106, 32]], y: 1.5, speed: 0.00007, offset: 0.1, shirt: "#f472b6", hair: "#312e81" },
    { path: [[124, 14], [156, 36], [134, 66]], y: 1.5, speed: 0.00008, offset: 0.38, shirt: "#60a5fa", hair: "#451a03" },
    { path: [[-146, -6], [-102, -10], [-68, -4]], y: 1.5, speed: 0.00007, offset: 0.64, shirt: "#fbbf24", hair: "#1e293b" },
    { path: [[-66, 52], [-26, 52]], y: 10.8, speed: 0.00011, offset: 0.78, shirt: "#a78bfa", hair: "#4c1d95" },
    { path: [[128, 96], [128, 138]], y: 7.2, speed: 0.00010, offset: 0.25, shirt: "#34d399", hair: "#1e293b" },
  ];

  // Dogs & cats strictly on dry plaza, garden deck, pier deck & south lawn
  const PETS = [
    { type: "dog", path: [[122, 50], [150, 70], [126, 72]], y: 1.2, speed: 0.00012, offset: 0.15, body: "#f59e0b", accent: "#fef3c7" },
    { type: "dog", path: [[10, 26], [62, 30], [92, 24]], y: 1.2, speed: 0.00010, offset: 0.58, body: "#f8fafc", accent: "#a16207" },
    { type: "cat", path: [[92, 16], [122, 18]], y: 1.2, speed: 0.00006, offset: 0.25, body: "#fb923c", accent: "#ffedd5" },
    { type: "cat", path: [[14, 86], [36, 94]], y: 5.2, speed: 0.00005, offset: 0.72, body: "#64748b", accent: "#f8fafc" },
    { type: "cat", path: [[152, 8], [182, 14]], y: 1.2, speed: 0.00007, offset: 0.44, body: "#fde68a", accent: "#d97706" },
    { type: "dog", path: [[-102, 114], [-66, 118]], y: 1.2, speed: 0.00009, offset: 0.88, body: "#d97706", accent: "#fffbeb" },
  ];

  // Floating ambient fireflies near trees and riverside park
  const FIREFLIES = Array.from({ length: 16 }, (_, i) => ({
    x: -170 + ((i * 53) % 360),
    y: 12 + (i % 4) * 7,
    z: -95 + ((i * 67) % 210),
    phase: i * 1.4,
  }));

  function resize() {
    const wrap = canvas.parentElement;
    if (!wrap) return;
    const rect = wrap.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = Math.max(300, rect.width);
    height = Math.max(360, rect.height);
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function project(x, y, z) {
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const rx = x * cy - z * sy;
    const rz = x * sy + z * cy;
    const ry = y * cp - rz * sp;
    const camZ = y * sp + rz * cp;

    const persp = 1420 / (1420 - camZ * 0.45);
    const scale = Math.min(width, height) * 0.00192 * cam.zoom * persp;
    return {
      x: width * 0.51 + rx * scale,
      y: height * 0.72 + cam.panY * cam.zoom - ry * scale,
      depth: camZ,
    };
  }

  function isFaceVisible(nx, ny, nz) {
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const rnz = nx * sy + nz * cy;
    return ny * sp + rnz * cp > 0.001;
  }

  function polyPath(pts) {
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
    ctx.closePath();
  }

  function buildBoxFaces(cx, cy, cz, sx, sy, sz, colors) {
    const hx = sx / 2, hy = sy / 2, hz = sz / 2;
    const v = [
      project(cx - hx, cy - hy, cz - hz),
      project(cx + hx, cy - hy, cz - hz),
      project(cx + hx, cy + hy, cz - hz),
      project(cx - hx, cy + hy, cz - hz),
      project(cx - hx, cy - hy, cz + hz),
      project(cx + hx, cy - hy, cz + hz),
      project(cx + hx, cy + hy, cz + hz),
      project(cx - hx, cy + hy, cz + hz),
    ];
    const defs = [
      { idx: [3, 2, 6, 7], n: [0, 1, 0], col: colors.top, side: "top" },
      { idx: [4, 5, 6, 7], n: [0, 0, 1], col: colors.front, side: "front" },
      { idx: [1, 0, 3, 2], n: [0, 0, -1], col: colors.back || colors.front, side: "back" },
      { idx: [5, 1, 2, 6], n: [1, 0, 0], col: colors.right, side: "right" },
      { idx: [0, 4, 7, 3], n: [-1, 0, 0], col: colors.left || colors.right, side: "left" },
    ];
    const vis = [];
    for (const d of defs) {
      if (isFaceVisible(d.n[0], d.n[1], d.n[2])) {
        const pts = d.idx.map((i) => v[i]);
        const avgD = pts.reduce((s, p) => s + p.depth, 0) / 4;
        vis.push({ pts, col: d.col, side: d.side, depth: avgD, stroke: colors.stroke });
      }
    }
    vis.sort((a, b) => (a.side === "top" ? 1 : 0) - (b.side === "top" ? 1 : 0));
    return vis;
  }

  function makeBox(cx, cy, cz, sx, sy, sz, colors) {
    const c = project(cx, cy, cz);
    const faces = buildBoxFaces(cx, cy, cz, sx, sy, sz, colors);
    return {
      depth: c.depth,
      draw: () => {
        for (const f of faces) {
          polyPath(f.pts);
          ctx.fillStyle = f.col;
          ctx.fill();
          if (f.stroke) {
            ctx.strokeStyle = f.stroke;
            ctx.lineWidth = 0.75;
            ctx.stroke();
          }
        }
      },
    };
  }

  // Architectural detailed facade windows with glass balconies & vertical wood fins
  function drawShowcaseFacade(pts, cols, floorIdx, isPodium, sideIdx) {
    const bl = pts[0], br = pts[1], tr = pts[2], tl = pts[3];
    const lerp2 = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
    const bilerp = (u, v) => lerp2(lerp2(bl, br, u), lerp2(tl, tr, u), v);

    // Subtle stone cornice band at floor bottom
    polyPath([bilerp(0, 0), bilerp(1, 0), bilerp(1, 0.14), bilerp(0, 0.14)]);
    ctx.fillStyle = isPodium ? "rgba(60, 40, 26, 0.42)" : "rgba(180, 165, 145, 0.45)";
    ctx.fill();

    // Vertical warm timber accent fins on edges
    for (const [uA, uB] of [[0.03, 0.085], [0.915, 0.97]]) {
      polyPath([bilerp(uA, 0.06), bilerp(uB, 0.06), bilerp(uB, 0.96), bilerp(uA, 0.96)]);
      ctx.fillStyle = isPodium ? "#5c3d28" : "#9c7856";
      ctx.fill();
    }

    const count = isPodium ? 4 : cols;
    const floorMask = FLOOR_LIGHTS[floorIdx] || FLOOR_LIGHTS[0];
    for (let i = 0; i < count; i++) {
      const u0 = 0.11 + i * (0.78 / count) + 0.015;
      const u1 = 0.11 + (i + 1) * (0.78 / count) - 0.025;
      const v0 = isPodium ? 0.12 : 0.24;
      const v1 = isPodium ? 0.88 : 0.82;
      const wInfo = floorMask[(i + sideIdx * 2) % floorMask.length];
      const isLit = isPodium || wInfo.lit;

      // Window glass pane
      polyPath([bilerp(u0, v0), bilerp(u1, v0), bilerp(u1, v1), bilerp(u0, v1)]);
      ctx.fillStyle = isPodium ? "#fef08a" : isLit ? wInfo.col : "#223354";
      ctx.fill();

      // Subtle window mullion & warm curtain highlight
      if (isLit) {
        polyPath([bilerp(u0, v0), bilerp(u1, v0), bilerp(u1, v0 + (v1 - v0) * 0.35), bilerp(u0, v0 + (v1 - v0) * 0.35)]);
        ctx.fillStyle = "rgba(255, 255, 255, 0.25)";
        ctx.fill();
      } else {
        polyPath([bilerp(u0, v1 - 0.18), bilerp(u1, v1 - 0.18), bilerp(u1, v1), bilerp(u0, v1)]);
        ctx.fillStyle = "rgba(147, 197, 253, 0.16)";
        ctx.fill();
      }

      // Frosted glass balcony railing on residential floors
      if (!isPodium) {
        polyPath([bilerp(u0 - 0.01, 0.12), bilerp(u1 + 0.01, 0.12), bilerp(u1 + 0.01, 0.32), bilerp(u0 - 0.01, 0.32)]);
        ctx.fillStyle = "rgba(186, 230, 253, 0.28)";
        ctx.fill();
        ctx.strokeStyle = "rgba(226, 232, 240, 0.55)";
        ctx.lineWidth = 0.65;
        ctx.stroke();
      }
    }
  }

  function makeCottage(cx, cz, sx, sy, sz, wallCol, roofCol) {
    const center = project(cx, sy * 0.5, cz);
    const bodyFaces = buildBoxFaces(cx, sy / 2, cz, sx, sy, sz, {
      top: roofCol, front: wallCol, back: "#cfc2ad", right: "#cbbda7", left: "#d9ccb6", stroke: "rgba(42,32,24,0.22)",
    });
    const hx = sx * 0.58, hz = sz * 0.58, rBase = sy, rPeak = sy + 14;
    const p0 = project(cx - hx, rBase, cz - hz), p1 = project(cx + hx, rBase, cz - hz);
    const p2 = project(cx + hx, rBase, cz + hz), p3 = project(cx - hx, rBase, cz + hz);
    const ridgeL = project(cx - hx, rPeak, cz), ridgeR = project(cx + hx, rPeak, cz);
    const sh = [
      project(cx - sx * 0.62, 0.8, cz - sz * 0.62), project(cx + sx * 0.66, 0.8, cz - sz * 0.62),
      project(cx + sx * 0.66, 0.8, cz + sz * 0.66), project(cx - sx * 0.62, 0.8, cz + sz * 0.66),
    ];
    return {
      depth: center.depth,
      draw: () => {
        polyPath(sh);
        ctx.fillStyle = "rgba(15, 23, 42, 0.22)";
        ctx.fill();
        for (const f of bodyFaces) {
          polyPath(f.pts);
          ctx.fillStyle = f.col;
          ctx.fill();
          ctx.strokeStyle = f.stroke;
          ctx.lineWidth = 0.7;
          ctx.stroke();
          if (f.side !== "top") {
            const bl = f.pts[0], br = f.pts[1], tr = f.pts[2], tl = f.pts[3];
            const lp = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
            const bi = (u, v) => lp(lp(bl, br, u), lp(tl, tr, u), v);
            for (const [u0, u1] of [[0.18, 0.42], [0.58, 0.82]]) {
              polyPath([bi(u0, 0.3), bi(u1, 0.3), bi(u1, 0.74), bi(u0, 0.74)]);
              ctx.fillStyle = "#fde68a";
              ctx.fill();
            }
          }
        }
        [
          { pts: [p3, p2, ridgeR, ridgeL], col: roofCol, d: (p3.depth + p2.depth + ridgeR.depth) / 3 },
          { pts: [p0, p1, ridgeR, ridgeL], col: "#5a3930", d: (p0.depth + p1.depth + ridgeL.depth) / 3 },
          { pts: [p2, p1, ridgeR], col: "#d8ccb7", d: (p2.depth + p1.depth + ridgeR.depth) / 3 },
          { pts: [p0, p3, ridgeL], col: "#cbbda7", d: (p0.depth + p3.depth + ridgeL.depth) / 3 },
        ].sort((a, b) => a.d - b.d).forEach((sl) => {
          polyPath(sl.pts);
          ctx.fillStyle = sl.col;
          ctx.fill();
          ctx.strokeStyle = "rgba(30,20,15,0.22)";
          ctx.lineWidth = 0.7;
          ctx.stroke();
        });
      },
    };
  }

  function drawTree(tx, tz, sc) {
    const base = project(tx, 0, tz), top = project(tx, 15 * sc, tz), can = project(tx, 24 * sc, tz);
    const r = 13.5 * sc * cam.zoom * (Math.min(width, height) / 740);
    return {
      depth: base.depth,
      draw: () => {
        ctx.fillStyle = "rgba(15, 32, 22, 0.28)";
        ctx.beginPath();
        ctx.ellipse(base.x, base.y + 1, r * 0.9, r * 0.44, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = "#6e4a31";
        ctx.lineWidth = Math.max(2.2, r * 0.24);
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(base.x, base.y);
        ctx.lineTo(top.x, top.y);
        ctx.stroke();
        const g = ctx.createRadialGradient(can.x - r * 0.3, can.y - r * 0.35, r * 0.1, can.x, can.y, r * 1.1);
        g.addColorStop(0, "#86efac");
        g.addColorStop(0.55, "#3d9c5f");
        g.addColorStop(1, "#1f5937");
        ctx.fillStyle = g;
        ctx.beginPath(); ctx.arc(can.x, can.y, r, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.arc(can.x - r * 0.46, can.y + r * 0.2, r * 0.68, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.arc(can.x + r * 0.46, can.y + r * 0.22, r * 0.64, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.arc(can.x, can.y - r * 0.42, r * 0.58, 0, Math.PI * 2); ctx.fill();
      },
    };
  }

  function drawLamp(lx, lz) {
    const base = project(lx, 0, lz), top = project(lx, 17.5, lz);
    const r = 3.2 * cam.zoom * (Math.min(width, height) / 740);
    return {
      depth: base.depth,
      draw: () => {
        // Warm ground glow pool
        const ground = ctx.createRadialGradient(base.x, base.y, 1, base.x, base.y, r * 5.2);
        ground.addColorStop(0, "rgba(254, 240, 138, 0.24)");
        ground.addColorStop(1, "rgba(254, 240, 138, 0)");
        ctx.fillStyle = ground;
        ctx.beginPath();
        ctx.ellipse(base.x, base.y, r * 5.2, r * 2.6, 0, 0, Math.PI * 2);
        ctx.fill();

        ctx.strokeStyle = "#334155";
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(base.x, base.y);
        ctx.lineTo(top.x, top.y);
        ctx.stroke();

        const halo = ctx.createRadialGradient(top.x, top.y, 0.5, top.x, top.y, r * 5.4);
        halo.addColorStop(0, "rgba(254, 249, 195, 0.96)");
        halo.addColorStop(0.42, "rgba(253, 224, 71, 0.34)");
        halo.addColorStop(1, "rgba(253, 224, 71, 0)");
        ctx.fillStyle = halo;
        ctx.beginPath();
        ctx.arc(top.x, top.y, r * 5.4, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = "#fffbeb";
        ctx.beginPath();
        ctx.arc(top.x, top.y, Math.max(1.8, r * 0.85), 0, Math.PI * 2);
        ctx.fill();
      },
    };
  }

  function drawBoat(bx, bz, t, idx) {
    const bob = Math.sin(t * 0.0024 + idx * 2) * 0.8;
    const p = project(bx, 1.5 + bob, bz);
    const s = 11.5 * cam.zoom * (Math.min(width, height) / 740);
    return {
      depth: p.depth,
      draw: () => {
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.fillStyle = "rgba(15, 23, 42, 0.25)";
        ctx.beginPath(); ctx.ellipse(0, 2, s * 1.05, s * 0.45, -0.25, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = "#8b5e3c"; ctx.strokeStyle = "#5a3a22"; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.ellipse(0, 0, s, s * 0.42, -0.25, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
        ctx.fillStyle = "#d6b48c";
        ctx.beginPath(); ctx.ellipse(0, -1, s * 0.65, s * 0.24, -0.25, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      },
    };
  }

  // Enhanced 2-tier illuminated courtyard fountain with animated parabolic spray arcs
  function drawFountain(fx, fz, t) {
    const p = project(fx, 1.6, fz);
    const s = 16 * cam.zoom * (Math.min(width, height) / 740);
    return {
      depth: p.depth,
      draw: () => {
        // Soft turquoise basin glow
        const glow = ctx.createRadialGradient(p.x, p.y, s * 0.2, p.x, p.y, s * 1.8);
        glow.addColorStop(0, "rgba(56, 189, 248, 0.35)");
        glow.addColorStop(1, "rgba(56, 189, 248, 0)");
        ctx.fillStyle = glow;
        ctx.beginPath(); ctx.ellipse(p.x, p.y, s * 1.8, s * 0.95, 0, 0, Math.PI * 2); ctx.fill();

        ctx.fillStyle = "#e2e8f0";
        ctx.beginPath(); ctx.ellipse(p.x, p.y, s, s * 0.52, 0, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = "#38bdf8";
        ctx.beginPath(); ctx.ellipse(p.x, p.y - 1.2, s * 0.8, s * 0.4, 0, 0, Math.PI * 2); ctx.fill();

        // Center tiered pedestal
        ctx.fillStyle = "#cbd5e1";
        ctx.beginPath(); ctx.ellipse(p.x, p.y - s * 0.35, s * 0.34, s * 0.18, 0, 0, Math.PI * 2); ctx.fill();

        // Animated arching water sprays (4 directions)
        const jetH = (12 + Math.sin(t * 0.007) * 2.2) * cam.zoom;
        ctx.strokeStyle = "rgba(224, 242, 254, 0.88)";
        ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(p.x, p.y - 3); ctx.lineTo(p.x, p.y - jetH); ctx.stroke();
        for (const dx of [-1, -0.45, 0.45, 1]) {
          ctx.strokeStyle = "rgba(186, 230, 253, 0.65)";
          ctx.lineWidth = 1.1;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y - jetH * 0.85);
          ctx.quadraticCurveTo(p.x + dx * s * 0.48, p.y - jetH * 1.05, p.x + dx * s * 0.65, p.y - 1);
          ctx.stroke();
        }
        ctx.fillStyle = "rgba(255, 255, 255, 0.92)";
        ctx.beginPath(); ctx.arc(p.x, p.y - jetH, 2.5 * cam.zoom, 0, Math.PI * 2); ctx.fill();
      },
    };
  }

  function drawWalker(w, t) {
    const segs = w.path.length - 1;
    const raw = (t * w.speed + w.offset) % 2;
    const ping = raw > 1 ? 2 - raw : raw;
    const idx = Math.min(segs - 1, Math.floor(ping * segs));
    const localT = ping * segs - idx;
    const a = w.path[idx], b = w.path[idx + 1];
    const wx = a[0] + (b[0] - a[0]) * localT;
    const wz = a[1] + (b[1] - a[1]) * localT;
    const bob = Math.abs(Math.sin(t * 0.012 + w.offset * 10)) * 1.25;
    const p = project(wx, (w.y || 1.5) + bob, wz);
    const s = 4.2 * cam.zoom * (Math.min(width, height) / 740);
    return {
      depth: p.depth,
      draw: () => {
        ctx.fillStyle = "rgba(15, 23, 42, 0.28)";
        ctx.beginPath(); ctx.ellipse(p.x, p.y + s * 1.15, s * 0.72, s * 0.32, 0, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = "#334155"; ctx.lineWidth = Math.max(1.2, s * 0.26);
        const stride = Math.sin(t * 0.012 + w.offset * 10) * s * 0.35;
        ctx.beginPath();
        ctx.moveTo(p.x - s * 0.2, p.y + s * 0.45); ctx.lineTo(p.x - s * 0.2 + stride, p.y + s * 1.05);
        ctx.moveTo(p.x + s * 0.2, p.y + s * 0.45); ctx.lineTo(p.x + s * 0.2 - stride, p.y + s * 1.05);
        ctx.stroke();
        ctx.fillStyle = w.shirt; ctx.beginPath(); ctx.arc(p.x, p.y, s * 0.72, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = "#fde68a"; ctx.beginPath(); ctx.arc(p.x, p.y - s * 0.92, s * 0.62, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = w.hair || "#1e293b"; ctx.beginPath(); ctx.arc(p.x, p.y - s * 1.05, s * 0.62, Math.PI * 1.05, Math.PI * 1.95); ctx.fill();
      },
    };
  }

  function drawPet(pet, t) {
    const segs = pet.path.length - 1;
    const raw = (t * pet.speed + pet.offset) % 2;
    const forward = raw <= 1;
    const ping = forward ? raw : 2 - raw;
    const idx = Math.min(segs - 1, Math.floor(ping * segs));
    const localT = ping * segs - idx;
    const a = pet.path[idx], b = pet.path[idx + 1];
    const px = a[0] + (b[0] - a[0]) * localT;
    const pz = a[1] + (b[1] - a[1]) * localT;
    const hop = pet.type === "dog" ? Math.abs(Math.sin(t * 0.015 + pet.offset * 12)) * 1.35 : Math.abs(Math.sin(t * 0.008 + pet.offset * 10)) * 0.5;
    const p = project(px, (pet.y || 1.2) + hop, pz);
    const pAhead = project(px + (forward ? 4 : -4), (pet.y || 1.2) + hop, pz);
    const dir = pAhead.x >= p.x ? 1 : -1;
    const s = 3.5 * cam.zoom * (Math.min(width, height) / 740);
    const wag = Math.sin(t * (pet.type === "dog" ? 0.022 : 0.009) + pet.offset * 15) * 0.55;
    return {
      depth: p.depth,
      draw: () => {
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.fillStyle = "rgba(15, 23, 42, 0.25)";
        ctx.beginPath(); ctx.ellipse(0, s * 0.85, s * 1.05, s * 0.42, 0, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = pet.body; ctx.lineWidth = Math.max(1.2, s * 0.34); ctx.lineCap = "round";
        ctx.beginPath(); ctx.moveTo(-dir * s * 0.78, 0);
        if (pet.type === "cat") ctx.quadraticCurveTo(-dir * s * 1.35, -s * 0.9, -dir * (s * 1.0 + wag * s * 0.5), -s * 1.45);
        else ctx.lineTo(-dir * s * 1.35, -s * (0.65 + wag * 0.5));
        ctx.stroke();
        ctx.fillStyle = pet.body; ctx.beginPath(); ctx.ellipse(0, 0.2 * s, s * 0.92, s * 0.56, 0, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = pet.accent; ctx.beginPath(); ctx.ellipse(dir * s * 0.45, 0.3 * s, s * 0.36, s * 0.3, 0, 0, Math.PI * 2); ctx.fill();
        const hx = dir * s * 0.78, hy = -s * 0.45;
        ctx.fillStyle = pet.body; ctx.beginPath(); ctx.arc(hx, hy, s * 0.58, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = pet.type === "dog" ? pet.accent : pet.body;
        ctx.beginPath(); ctx.moveTo(hx - dir * s * 0.28, hy - s * 0.35); ctx.lineTo(hx - dir * s * 0.48, hy - s * 1.05); ctx.lineTo(hx + dir * s * 0.05, hy - s * 0.5); ctx.closePath(); ctx.fill();
        ctx.beginPath(); ctx.moveTo(hx + dir * s * 0.12, hy - s * 0.45); ctx.lineTo(hx + dir * s * 0.38, hy - s * 1.05); ctx.lineTo(hx + dir * s * 0.45, hy - s * 0.35); ctx.closePath(); ctx.fill();
        ctx.fillStyle = "#1e293b"; ctx.beginPath(); ctx.arc(hx + dir * s * 0.46, hy + s * 0.04, Math.max(0.9, s * 0.14), 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      },
    };
  }

  function drawSky(t) {
    const sky = ctx.createLinearGradient(0, 0, 0, height);
    if (atmosphere === "night") {
      sky.addColorStop(0, "#070f26");
      sky.addColorStop(0.55, "#142454");
      sky.addColorStop(1, "#0b1430");
    } else {
      sky.addColorStop(0, "#1b1d48");
      sky.addColorStop(0.52, "#46377a");
      sky.addColorStop(1, "#85526f");
    }
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, width, height);

    for (const s of STARS) {
      const a = (atmosphere === "night" ? 0.35 : 0.18) + 0.52 * (0.5 + 0.5 * Math.sin(t * 0.002 + s.phase));
      ctx.fillStyle = "rgba(255, 250, 232, " + a.toFixed(2) + ")";
      ctx.beginPath(); ctx.arc(s.x * width, s.y * height, s.r, 0, Math.PI * 2); ctx.fill();
    }

    // 12 Zodiac Constellations — current month's zodiac glows radiantly
    const zSc = Math.max(0.75, Math.min(1.18, width / 900));
    const px = (cam.yaw + 0.58) * 16;
    const baseA = atmosphere === "night" ? 1 : 0.6;
    const pulse = 0.78 + 0.22 * Math.sin(t * 0.0032);
    for (let i = 0; i < ZODIAC.length; i++) {
      const z = ZODIAC[i];
      const cx = z.cx * width + px, cy = z.cy * height;
      const isCur = z.id === ACTIVE_ZODIAC_ID;

      ctx.save();
      if (isCur) {
        const auraR = 24 * zSc;
        const aura = ctx.createRadialGradient(cx, cy, 2, cx, cy, auraR);
        aura.addColorStop(0, "rgba(254, 240, 138, " + (0.09 * pulse).toFixed(2) + ")");
        aura.addColorStop(0.6, "rgba(165, 180, 252, " + (0.05 * pulse).toFixed(2) + ")");
        aura.addColorStop(1, "rgba(165, 180, 252, 0)");
        ctx.fillStyle = aura;
        ctx.beginPath(); ctx.arc(cx, cy, auraR, 0, Math.PI * 2); ctx.fill();
      }

      ctx.strokeStyle = isCur
        ? "rgba(254, 240, 138, " + (0.42 * pulse).toFixed(2) + ")"
        : "rgba(199, 210, 254, " + (0.12 * baseA).toFixed(2) + ")";
      ctx.lineWidth = isCur ? 1.0 : 0.7;
      ctx.beginPath();
      for (const [a, b] of z.edges) {
        ctx.moveTo(cx + z.stars[a][0] * zSc, cy + z.stars[a][1] * zSc);
        ctx.lineTo(cx + z.stars[b][0] * zSc, cy + z.stars[b][1] * zSc);
      }
      ctx.stroke();

      for (let s = 0; s < z.stars.length; s++) {
        const sx = cx + z.stars[s][0] * zSc;
        const sy = cy + z.stars[s][1] * zSc;
        const tw = 0.7 + 0.3 * Math.sin(t * 0.0025 + i + s);
        const sr = (isCur ? 1.65 : 1.1) * zSc;
        if (isCur) {
          const halo = ctx.createRadialGradient(sx, sy, 0.2, sx, sy, sr * 2.8);
          halo.addColorStop(0, "rgba(254, 240, 138, " + (0.42 * tw).toFixed(2) + ")");
          halo.addColorStop(1, "rgba(199, 210, 254, 0)");
          ctx.fillStyle = halo;
          ctx.beginPath(); ctx.arc(sx, sy, sr * 2.8, 0, Math.PI * 2); ctx.fill();
        }
        ctx.fillStyle = isCur
          ? "rgba(255, 251, 235, " + (0.85 * tw).toFixed(2) + ")"
          : "rgba(226, 232, 255, " + (0.48 * baseA * tw).toFixed(2) + ")";
        ctx.beginPath(); ctx.arc(sx, sy, sr, 0, Math.PI * 2); ctx.fill();
        if (isCur && s === 0) {
          const fLen = 4.2 * zSc * pulse;
          ctx.strokeStyle = "rgba(255, 251, 235, 0.55)";
          ctx.lineWidth = 0.75;
          ctx.beginPath();
          ctx.moveTo(sx - fLen, sy); ctx.lineTo(sx + fLen, sy);
          ctx.moveTo(sx, sy - fLen); ctx.lineTo(sx, sy + fLen);
          ctx.stroke();
        }
      }
      ctx.restore();
    }

    // Detailed Cratered BlueMoon
    const mx = width * 0.17, my = height * 0.17, mr = 25;
    const mg = ctx.createRadialGradient(mx, my, mr * 0.4, mx, my, mr * 4.4);
    mg.addColorStop(0, atmosphere === "night" ? "rgba(224,242,254,0.52)" : "rgba(254,243,199,0.55)");
    mg.addColorStop(0.45, atmosphere === "night" ? "rgba(165,180,252,0.18)" : "rgba(253,186,116,0.2)");
    mg.addColorStop(1, "rgba(224,242,254,0)");
    ctx.fillStyle = mg; ctx.beginPath(); ctx.arc(mx, my, mr * 4.4, 0, Math.PI * 2); ctx.fill();

    ctx.save();
    ctx.beginPath(); ctx.arc(mx, my, mr, 0, Math.PI * 2); ctx.clip();
    const dg = ctx.createRadialGradient(mx - mr * 0.35, my - mr * 0.35, mr * 0.15, mx, my, mr * 1.15);
    if (atmosphere === "night") { dg.addColorStop(0, "#ffffff"); dg.addColorStop(0.55, "#e0f2fe"); dg.addColorStop(1, "#a5b4fc"); }
    else { dg.addColorStop(0, "#fffbeb"); dg.addColorStop(0.6, "#fde68a"); dg.addColorStop(1, "#f59e0b"); }
    ctx.fillStyle = dg; ctx.fillRect(mx - mr, my - mr, mr * 2, mr * 2);
    for (const [cx, cy, cr, al] of [[-7, -5, 6.2, 0.16], [6, -7, 4.4, 0.14], [9, 4, 5.5, 0.17], [-2, 8, 4.8, 0.14], [-11, 6, 3.2, 0.13]]) {
      ctx.fillStyle = atmosphere === "night" ? "rgba(99, 102, 241, " + al + ")" : "rgba(180, 83, 9, " + al + ")";
      ctx.beginPath(); ctx.arc(mx + cx, my + cy, cr, 0, Math.PI * 2); ctx.fill();
    }
    ctx.fillStyle = atmosphere === "night" ? "rgba(30, 41, 82, 0.14)" : "rgba(124, 45, 18, 0.12)";
    ctx.beginPath(); ctx.arc(mx + 11, my + 10, mr * 0.95, 0, Math.PI * 2); ctx.fill();
    ctx.restore();

    // Soft drifting clouds
    for (const cl of CLOUDS) {
      const cx = (((cl.x + t * cl.speed) % 1.32) - 0.16) * width;
      const cy = cl.y * height;
      const sc = cl.scale * (Math.min(width, height) / 600);
      ctx.fillStyle = atmosphere === "night" ? "rgba(199, 210, 254, 0.11)" : "rgba(254, 215, 170, 0.17)";
      for (const [ox, oy, rad] of cl.puffs) {
        ctx.beginPath(); ctx.arc(cx + ox * sc, cy + oy * sc, rad * sc, 0, Math.PI * 2); ctx.fill();
      }
    }

    // Shooting stars
    for (const m of METEORS) {
      const p = (t * 0.00017 + m.offset) % 1;
      if (p < 0.34) {
        const prog = p / 0.34;
        const sx = (m.x - prog * 0.18) * width, sy = (m.y + prog * 0.09) * height;
        const fade = Math.sin(prog * Math.PI);
        const grad = ctx.createLinearGradient(sx, sy, sx + 58, sy - 28);
        grad.addColorStop(0, "rgba(255,251,235," + (fade * 0.92).toFixed(2) + ")");
        grad.addColorStop(1, "rgba(165,180,252,0)");
        ctx.strokeStyle = grad; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx + 58, sy - 28); ctx.stroke();
      }
    }
  }

  function renderFrame(t) {
    if (autoSpin && !dragging) cam.targetYaw += 0.0014;
    cam.yaw += (cam.targetYaw - cam.yaw) * 0.09;
    cam.pitch += (cam.targetPitch - cam.pitch) * 0.09;
    cam.zoom += (cam.targetZoom - cam.zoom) * 0.09;
    cam.panY += (cam.targetPanY - cam.panY) * 0.09;

    drawSky(t);

    // 1. Cutaway Diorama Island Base (460 x 32 x 360)
    const baseFaces = buildBoxFaces(0, -16, 0, 460, 32, 360, {
      top: "#4e8458", front: "#4b4358", back: "#3c3548", right: "#342e40", left: "#40394d", stroke: "rgba(255,255,255,0.14)",
    });
    for (const f of baseFaces) {
      polyPath(f.pts); ctx.fillStyle = f.col; ctx.fill();
      ctx.strokeStyle = f.stroke; ctx.lineWidth = 1; ctx.stroke();
      if (f.side === "top") {
        // Stone embankment
        polyPath([
          project(-226, 0.4, 24), project(-56, 0.4, 2), project(44, 0.4, 48),
          project(226, 0.4, 96), project(226, 0.4, 168), project(10, 0.4, 146),
          project(-68, 0.4, 92), project(-226, 0.4, 118),
        ]);
        ctx.fillStyle = "#c9c1b2"; ctx.fill();

        // Moonlit River with deep specular gradient
        const river = [
          project(-226, 0.7, 36), project(-56, 0.7, 14), project(38, 0.7, 60),
          project(226, 0.7, 108), project(226, 0.7, 154), project(16, 0.7, 134),
          project(-64, 0.7, 78), project(-226, 0.7, 104),
        ];
        polyPath(river);
        const rg = ctx.createLinearGradient(river[0].x, river[0].y, river[3].x, river[3].y);
        rg.addColorStop(0, "#1f4573"); rg.addColorStop(0.45, "#3e7cb5"); rg.addColorStop(0.75, "#5ba2dc"); rg.addColorStop(1, "#1e436d");
        ctx.fillStyle = rg; ctx.fill();

        // Moonlight shimmers across river
        for (let i = 0; i < 13; i++) {
          const rx = -180 + i * 33 + Math.sin(t * 0.0022 + i) * 5;
          const rz = 58 + i * 7.2;
          const p1 = project(rx - 10, 1.0, rz), p2 = project(rx + 11, 1.0, rz);
          ctx.strokeStyle = "rgba(224, 242, 254, 0.65)"; ctx.lineWidth = 1.5;
          ctx.beginPath(); ctx.moveTo(p1.x, p1.y); ctx.lineTo(p2.x, p2.y); ctx.stroke();
        }

        // Koi fish swimming beneath bridges & boats
        for (const fItem of FISH) {
          const segs = fItem.path.length - 1;
          const raw = (t * fItem.speed + fItem.offset) % 2;
          const fwd = raw <= 1;
          const ping = fwd ? raw : 2 - raw;
          const idx = Math.min(segs - 1, Math.floor(ping * segs));
          const lt = ping * segs - idx;
          const a = fItem.path[idx], b = fItem.path[idx + 1];
          const fx = a[0] + (b[0] - a[0]) * lt;
          const fz = a[1] + (b[1] - a[1]) * lt + Math.sin(t * 0.004 + fItem.offset * 10) * 2;
          const fp = project(fx, 0.95, fz);
          const pN = project(fx + (fwd ? b[0] - a[0] : a[0] - b[0]) * 0.08, 0.95, fz + (fwd ? b[1] - a[1] : a[1] - b[1]) * 0.08);
          const ang = Math.atan2(pN.y - fp.y, pN.x - fp.x);
          const fs = 3.8 * cam.zoom * (Math.min(width, height) / 740);
          const wag = Math.sin(t * 0.016 + fItem.offset * 18) * 0.35;
          ctx.save();
          ctx.translate(fp.x, fp.y);
          ctx.rotate(ang);
          ctx.fillStyle = fItem.col;
          ctx.beginPath(); ctx.ellipse(0, 0, fs * 1.05, fs * 0.42, 0, 0, Math.PI * 2); ctx.fill();
          ctx.beginPath(); ctx.moveTo(-fs * 0.85, 0); ctx.lineTo(-fs * 1.65, -fs * (0.48 + wag)); ctx.lineTo(-fs * 1.65, fs * (0.48 - wag)); ctx.closePath(); ctx.fill();
          ctx.restore();
        }

        // Lily pads & lotus blooms
        for (const [lx, lz, bloom] of [[-152, 42, true], [-144, 46, false], [-98, 28, true], [76, 86, true], [86, 92, false], [174, 114, true], [184, 118, false]]) {
          const lp = project(lx, 0.9, lz);
          const lr = 3.9 * cam.zoom * (Math.min(width, height) / 740);
          ctx.fillStyle = "#2f855a";
          ctx.beginPath(); ctx.ellipse(lp.x, lp.y, lr, lr * 0.52, 0, 0.25, Math.PI * 1.9); ctx.fill();
          if (bloom) { ctx.fillStyle = "#fbcfe8"; ctx.beginPath(); ctx.arc(lp.x, lp.y - lr * 0.2, lr * 0.38, 0, Math.PI * 2); ctx.fill(); }
        }

        // Bridge water shadows
        polyPath([project(-74, 0.85, 38), project(-18, 0.85, 38), project(-18, 0.85, 66), project(-74, 0.85, 66)]);
        ctx.fillStyle = "rgba(15, 23, 42, 0.34)"; ctx.fill();
        polyPath([project(116, 0.85, 92), project(140, 0.85, 92), project(140, 0.85, 142), project(116, 0.85, 142)]);
        ctx.fillStyle = "rgba(15, 23, 42, 0.28)"; ctx.fill();

        // Courtyard Plaza, Stepping Stones, Sand & Community Garden Deck
        polyPath([project(-14, 0.6, -94), project(136, 0.6, -94), project(136, 0.6, 42), project(-14, 0.6, 42)]);
        ctx.fillStyle = "#d3cbc0"; ctx.fill();
        ctx.strokeStyle = "rgba(110, 98, 82, 0.32)"; ctx.lineWidth = 1; ctx.stroke();

        for (const [sx, sz] of [[-142, -6], [-126, -8], [-110, -10], [-94, -8], [-78, -4], [-62, 2], [-46, 12], [-28, 16]]) {
          const sp = project(sx, 0.8, sz);
          const sr = 4.2 * cam.zoom * (Math.min(width, height) / 740);
          ctx.fillStyle = "#e2dbd0"; ctx.beginPath(); ctx.ellipse(sp.x, sp.y, sr, sr * 0.55, 0, 0, Math.PI * 2); ctx.fill();
        }

        polyPath([project(142, 0.6, -32), project(202, 0.6, -32), project(202, 0.6, 26), project(142, 0.6, 26)]);
        ctx.fillStyle = "#dfc89f"; ctx.fill();
        polyPath([project(116, 0.6, 44), project(182, 0.6, 44), project(182, 0.6, 86), project(116, 0.6, 86)]);
        ctx.fillStyle = "#b08968"; ctx.fill();

        // Flower beds
        const flowers = [
          [-8, 36, "#f9a8d4"], [4, 38, "#fde68a"], [16, 37, "#ffffff"], [28, 38, "#c4b5fd"],
          [88, 38, "#fde68a"], [98, 39, "#f9a8d4"], [126, 36, "#ffffff"], [136, 34, "#fde68a"],
          [110, 56, "#f9a8d4"], [112, 66, "#fde68a"], [186, 52, "#c4b5fd"], [188, 64, "#fde68a"],
          [-118, 118, "#f9a8d4"], [-104, 124, "#fde68a"], [-84, 122, "#ffffff"],
          [-40, -96, "#fde68a"], [22, -104, "#f9a8d4"], [104, -102, "#ffffff"],
        ];
        for (const [fx, fz, fc] of flowers) {
          const fp = project(fx, 1.2, fz);
          const fr = 2.1 * cam.zoom * (Math.min(width, height) / 740);
          ctx.fillStyle = "#2f855a"; ctx.beginPath(); ctx.arc(fp.x, fp.y + 1, fr * 1.45, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = fc; ctx.beginPath(); ctx.arc(fp.x, fp.y - 0.5, fr, 0, Math.PI * 2); ctx.fill();
        }

        // Tower ground shadow
        polyPath([project(2, 0.8, -64), project(100, 0.8, -64), project(100, 0.8, 16), project(2, 0.8, 16)]);
        ctx.fillStyle = "rgba(15, 23, 42, 0.25)"; ctx.fill();
      }
    }

    // 2. Depth-Sorted 3D Scene Objects
    const objects = [];

    // Arched Stone Bridge + Wooden Footbridge
    objects.push(makeBox(-68, 3.5, 52, 16, 7, 26, { top: "#d8d1c4", front: "#9d9689", back: "#8a8376", right: "#878073", left: "#958e81", stroke: "rgba(50,45,40,0.28)" }));
    objects.push(makeBox(-24, 3.5, 52, 16, 7, 26, { top: "#d8d1c4", front: "#9d9689", back: "#8a8376", right: "#878073", left: "#958e81", stroke: "rgba(50,45,40,0.28)" }));
    objects.push(makeBox(-46, 8.2, 52, 34, 4.6, 26, { top: "#e6e0d4", front: "#b3aca0", back: "#9b9488", right: "#948d81", left: "#a49d91", stroke: "rgba(50,45,40,0.28)" }));
    objects.push(makeBox(-46, 12.2, 64, 58, 3.8, 3, { top: "#ece7dd", front: "#bab3a6", right: "#9b9487", stroke: "rgba(50,45,40,0.2)" }));
    objects.push(makeBox(-46, 12.2, 40, 58, 3.8, 3, { top: "#ece7dd", front: "#bab3a6", right: "#9b9487", stroke: "rgba(50,45,40,0.2)" }));

    objects.push(makeBox(128, 5.2, 117, 22, 3.6, 52, { top: "#b6875c", front: "#855e3d", back: "#735034", right: "#6d4b30", left: "#7d5738", stroke: "rgba(40,24,12,0.28)" }));
    objects.push(makeBox(118, 9, 117, 2.5, 4, 52, { top: "#caa077", front: "#966d4a", right: "#7e5a3b", stroke: "rgba(40,24,12,0.22)" }));
    objects.push(makeBox(138, 9, 117, 2.5, 4, 52, { top: "#caa077", front: "#966d4a", right: "#7e5a3b", stroke: "rgba(40,24,12,0.22)" }));

    // Wooden Pier + Boats
    objects.push(makeBox(26, 3, 92, 42, 4, 24, { top: "#a57a55", front: "#755237", right: "#5e402a", stroke: "rgba(35,20,10,0.25)" }));
    objects.push(drawBoat(64, 108, t, 0));
    objects.push(drawBoat(-10, 96, t, 1));

    // Community Lantern Pergola & Fund Booth
    objects.push(makeBox(146, 7, 62, 26, 14, 18, { top: "#8c5d3c", front: "#d9b99b", right: "#c49f7e", stroke: "rgba(50,30,15,0.28)" }));
    objects.push(makeBox(146, 15.5, 62, 32, 3, 24, { top: "#7c4d3e", front: "#5e382c", right: "#4e2d22", stroke: "rgba(254,240,138,0.45)" }));
    objects.push(makeBox(168, 3.2, 68, 16, 4.5, 10, { top: "#a47148", front: "#7f5539", right: "#6f4518", stroke: "rgba(40,22,10,0.25)" }));

    // Fountain, Benches & Playground
    objects.push(drawFountain(108, 22, t));
    objects.push(makeBox(86, 2.8, 36, 16, 4.5, 6, { top: "#9a6b47", front: "#754e32", right: "#5e3d26", stroke: "rgba(40,25,10,0.25)" }));
    objects.push(makeBox(14, 2.8, 34, 16, 4.5, 6, { top: "#9a6b47", front: "#754e32", right: "#5e3d26", stroke: "rgba(40,25,10,0.25)" }));
    objects.push(makeBox(170, 9, -4, 18, 18, 16, { top: "#b45309", front: "#d97706", right: "#92400e", stroke: "rgba(50,25,10,0.25)" }));
    objects.push(makeBox(172, 2.5, 16, 20, 3, 5, { top: "#f43f5e", front: "#e11d48", right: "#be123c", stroke: "rgba(50,15,25,0.22)" }));

    // Cottages + Chimney Smoke
    objects.push(makeCottage(-158, -98, 40, 26, 32, "#ede2ce", "#7c4d3e"));
    objects.push(makeCottage(-100, -118, 36, 32, 30, "#e6dac5", "#5c4d6e"));
    objects.push(makeCottage(-172, -30, 34, 24, 28, "#f0e6d4", "#8b5a42"));
    objects.push(makeCottage(-138, 134, 36, 24, 28, "#eae0cc", "#6d4c3d"));
    objects.push(makeCottage(188, -104, 36, 26, 30, "#ede2ce", "#5c4d6e"));

    [[-152, 40, -96], [192, 40, -102]].forEach(([sx, sy, sz], sIdx) => {
      const sp = project(sx, sy, sz);
      objects.push({
        depth: sp.depth,
        draw: () => {
          for (let k = 0; k < 3; k++) {
            const prog = (t * 0.00042 + k * 0.33 + sIdx * 0.5) % 1;
            const pt = project(sx + Math.sin(prog * 4) * 3, sy + prog * 18, sz);
            ctx.fillStyle = "rgba(226, 232, 240, " + ((1 - prog) * 0.35).toFixed(2) + ")";
            ctx.beginPath(); ctx.arc(pt.x, pt.y, (2.2 + prog * 4.5) * cam.zoom, 0, Math.PI * 2); ctx.fill();
          }
        },
      });
    });

    // Lush Trees & Warm Streetlamps
    [
      [154, -76, 1.15], [194, -30, 1.0], [198, 56, 1.05], [122, 74, 0.85],
      [-84, -44, 1.0], [-196, 16, 1.05], [-66, 132, 0.95], [76, -132, 1.1], [8, -124, 0.95],
      [-186, -124, 0.95], [202, 12, 0.84], [-152, 148, 0.85],
    ].forEach(([tx, tz, sc]) => objects.push(drawTree(tx, tz, sc)));

    [[0, 36], [104, 38], [134, 8], [-22, 18], [-74, 62], [-18, 58], [132, 62], [-72, 40], [-20, 40], [44, 82]]
      .forEach(([lx, lz]) => objects.push(drawLamp(lx, lz)));

    WALKERS.forEach((w) => objects.push(drawWalker(w, t)));
    PETS.forEach((pet) => objects.push(drawPet(pet, t)));

    // 30-Story Showcase BlueMoon Tower (High Architectural Fidelity)
    const towerX = 48, towerZ = -28, floorH = 6.9;
    const towerAnchorDepth = project(towerX, 0, towerZ).depth;
    const floorDraws = [];
    for (let i = 0; i < 30; i++) {
      const isPodium = i < 2;
      const isPent = i === 29;
      const sx = isPodium ? 88 : isPent ? 68 : 78;
      const sz = isPodium ? 72 : isPent ? 56 : 62;
      const yMid = i * floorH + floorH / 2;
      const colors = isPodium
        ? { top: "#9c7354", front: "#845e42", back: "#6e4c35", right: "#6a4932", left: "#75523a", stroke: "rgba(42,27,16,0.35)" }
        : isPent
          ? { top: "#f8f3e8", front: "#f4ede0", back: "#e0d5c1", right: "#d8ccb6", left: "#e4d9c6", stroke: "rgba(90,70,50,0.28)" }
          : { top: "#f3ebdc", front: "#efe6d6", back: "#dcd1bc", right: "#d4c7b0", left: "#e0d4be", stroke: "rgba(84,65,48,0.22)" };
      const faces = buildBoxFaces(towerX, yMid, towerZ, sx, floorH - 0.25, sz, colors);
      floorDraws.push(() => {
        for (let fi = 0; fi < faces.length; fi++) {
          const f = faces[fi];
          polyPath(f.pts); ctx.fillStyle = f.col; ctx.fill();
          ctx.strokeStyle = f.stroke; ctx.lineWidth = 0.65; ctx.stroke();
          if (f.side !== "top") {
            const cols = f.side === "front" || f.side === "back" ? 4 : 3;
            drawShowcaseFacade(f.pts, cols, i, isPodium, fi);
          }
        }
      });
    }

    const roofY = 30 * floorH;
    const pergFaces = buildBoxFaces(towerX, roofY + 6.5, towerZ, 48, 3, 34, {
      top: "#8c5d3c", front: "#6d472d", back: "#5e3d26", right: "#583722", left: "#66422a", stroke: "rgba(254,240,138,0.5)",
    });

    objects.push({
      depth: towerAnchorDepth,
      draw: () => {
        for (const df of floorDraws) df();

        // Rooftop pergola + glowing fairy bulbs
        for (const [px, pz] of [[-20, -13], [20, -13], [-20, 13], [20, 13]]) {
          const b = project(towerX + px, roofY, towerZ + pz), tp = project(towerX + px, roofY + 6.5, towerZ + pz);
          ctx.strokeStyle = "#6b452d"; ctx.lineWidth = 2;
          ctx.beginPath(); ctx.moveTo(b.x, b.y); ctx.lineTo(tp.x, tp.y); ctx.stroke();
        }
        for (const f of pergFaces) {
          polyPath(f.pts); ctx.fillStyle = f.col; ctx.fill();
          if (f.side === "front") {
            for (let b = 0; b < 6; b++) {
              const t0 = 0.1 + b * 0.16;
              const bx = f.pts[0].x + (f.pts[1].x - f.pts[0].x) * t0;
              const by = f.pts[0].y + (f.pts[1].y - f.pts[0].y) * t0 + 3;
              ctx.fillStyle = "#fef08a"; ctx.beginPath(); ctx.arc(bx, by, 2.3, 0, Math.PI * 2); ctx.fill();
            }
          }
        }

        // Rooftop garden planters & brass telescope
        for (const [gx, gz] of [[-26, -18], [26, -18], [-26, 18], [26, 18]]) {
          const gp = project(towerX + gx, roofY + 2, towerZ + gz);
          ctx.fillStyle = "#2f855a"; ctx.beginPath(); ctx.arc(gp.x, gp.y, 4.4 * cam.zoom, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = "#86efac"; ctx.beginPath(); ctx.arc(gp.x - 1, gp.y - 1.2, 2.3 * cam.zoom, 0, Math.PI * 2); ctx.fill();
        }
        const telBase = project(towerX - 24, roofY, towerZ + 6);
        const telTop = project(towerX - 24, roofY + 6.5, towerZ + 6);
        ctx.strokeStyle = "#cbd5e1"; ctx.lineWidth = 1.4;
        ctx.beginPath(); ctx.moveTo(telBase.x - 3, telBase.y); ctx.lineTo(telTop.x, telTop.y); ctx.lineTo(telBase.x + 3, telBase.y); ctx.stroke();
        ctx.strokeStyle = "#fde68a"; ctx.lineWidth = 2.4;
        ctx.beginPath(); ctx.moveTo(telTop.x + 3, telTop.y + 1.5); ctx.lineTo(telTop.x - 7, telTop.y - 4.5); ctx.stroke();

        // Grand Glass Entrance Canopy & Illuminated BLUEMOON Sign
        const canopy = buildBoxFaces(towerX, 8.4, towerZ + 40, 30, 1.5, 10, {
          top: "rgba(186, 230, 253, 0.74)", front: "rgba(147, 197, 253, 0.88)", right: "rgba(96, 165, 250, 0.82)", stroke: "#fde68a",
        });
        for (const cf of canopy) {
          polyPath(cf.pts); ctx.fillStyle = cf.col; ctx.fill();
          ctx.strokeStyle = cf.stroke; ctx.lineWidth = 0.8; ctx.stroke();
        }
        const signPt = project(towerX, 15.5, towerZ + 40);
        ctx.save();
        ctx.font = "700 10px system-ui, sans-serif";
        const sw = 66, sh = 16;
        ctx.fillStyle = "rgba(18, 28, 62, 0.94)"; ctx.strokeStyle = "#fde68a"; ctx.lineWidth = 1;
        ctx.beginPath();
        if (typeof ctx.roundRect === "function") ctx.roundRect(signPt.x - sw / 2, signPt.y - sh / 2, sw, sh, 4);
        else ctx.rect(signPt.x - sw / 2, signPt.y - sh / 2, sw, sh);
        ctx.fill(); ctx.stroke();
        ctx.fillStyle = "#fef3c7"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText("BLUEMOON", signPt.x, signPt.y + 0.5);
        ctx.restore();
      },
    });

    objects.sort((a, b) => a.depth - b.depth);
    for (const obj of objects) obj.draw();

    // 3. Soft Glowing Fireflies Floating Around the Park
    for (const ff of FIREFLIES) {
      const fx = ff.x + Math.sin(t * 0.0012 + ff.phase) * 8;
      const fy = ff.y + Math.sin(t * 0.002 + ff.phase * 1.3) * 3.5;
      const fz = ff.z + Math.cos(t * 0.0011 + ff.phase) * 7;
      const pt = project(fx, fy, fz);
      const glowA = 0.25 + 0.65 * (0.5 + 0.5 * Math.sin(t * 0.004 + ff.phase));
      ctx.fillStyle = "rgba(254, 240, 138, " + glowA.toFixed(2) + ")";
      ctx.beginPath(); ctx.arc(pt.x, pt.y, 1.8 * cam.zoom, 0, Math.PI * 2); ctx.fill();
    }

    requestAnimationFrame(renderFrame);
  }

  // Minimal smooth showcase interaction (drag to inspect + gentle wheel zoom)
  canvas.addEventListener("pointerdown", (e) => {
    dragging = true;
    lastPtr = { x: e.clientX, y: e.clientY };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastPtr.x;
    const dy = e.clientY - lastPtr.y;
    cam.targetYaw += dx * 0.007;
    cam.targetPitch = Math.max(0.24, Math.min(0.66, cam.targetPitch + dy * 0.005));
    lastPtr = { x: e.clientX, y: e.clientY };
  });
  canvas.addEventListener("pointerup", () => { dragging = false; });
  canvas.addEventListener("pointerleave", () => { dragging = false; });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const d = e.deltaY > 0 ? -0.06 : 0.06;
    cam.targetZoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, cam.targetZoom + d));
  }, { passive: false });

  if (moodBtn) {
    moodBtn.addEventListener("click", () => {
      atmosphere = atmosphere === "night" ? "twilight" : "night";
      moodBtn.innerHTML = atmosphere === "night"
        ? '<i class="bi bi-moon-stars me-1"></i>Đêm trăng'
        : '<i class="bi bi-sunset me-1"></i>Hoàng hôn';
    });
  }
  if (spinBtn) {
    spinBtn.addEventListener("click", () => {
      autoSpin = !autoSpin;
      spinBtn.innerHTML = autoSpin
        ? '<i class="bi bi-pause-circle me-1"></i>Tạm dừng xoay'
        : '<i class="bi bi-play-circle me-1"></i>Xoay tự động';
    });
  }

  if (typeof ResizeObserver !== "undefined" && canvas.parentElement) {
    new ResizeObserver(resize).observe(canvas.parentElement);
  }
  window.addEventListener("resize", resize);
  resize();
  requestAnimationFrame(renderFrame);
})();
