/**
 * BlueMoon v1.0 — Interactive 30-Floor 3D Architectural Diorama Box Engine
 * Pure Vanilla JS Canvas 3D renderer wired directly to live SQLite floor data (#bmDioramaData).
 */
(function () {
  "use strict";

  const root = document.getElementById("bmDioramaRoot");
  const dataEl = document.getElementById("bmDioramaData");
  const canvas = document.getElementById("bmDioramaCanvas");
  if (!root || !dataEl || !canvas) return;

  const ctx = canvas.getContext("2d");
  const railEl = document.getElementById("bmElevatorRail");
  const tooltipEl = document.getElementById("bmDioramaTooltip");
  const panelEl = document.getElementById("bmFloorPanel");
  const fpScrollEl = document.getElementById("bmFloorPanelBody");
  const fpTitleEl = document.getElementById("bmFpTitle");
  const fpSubEl = document.getElementById("bmFpSub");
  const fpCloseBtn = document.getElementById("bmFpClose");
  const fpPrevBtn = document.getElementById("bmFpPrev");
  const fpNextBtn = document.getElementById("bmFpNext");
  const autoSpinBtn = document.getElementById("bmCamAutoSpin");
  const resetCamBtn = document.getElementById("bmCamReset");
  const zoomInBtn = document.getElementById("bmCamZoomIn");
  const zoomOutBtn = document.getElementById("bmCamZoomOut");

  const IMG_EXTERIOR = root.dataset.imgExterior || "";
  const IMG_COURTYARD = root.dataset.imgCourtyard || "";
  const IMG_STARLIT = root.dataset.imgStarlit || "";
  const IMG_LIVING = root.dataset.imgLiving || "";
  const IMG_COMMUNITY = root.dataset.imgCommunity || "";
  const HOUSEHOLDS_URL = root.dataset.householdsUrl || "/residents/households";
  const RECONCILE_URL = root.dataset.reconcileUrl || "/payments/reconcile/mandatory";

  let rawFloors = {};
  try {
    rawFloors = JSON.parse(dataEl.textContent || "{}");
  } catch (e) {
    rawFloors = {};
  }

  function formatVND(v) {
    const n = Math.round(Number(v) || 0);
    return n.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function floorLabel(num) {
    return num === 13 ? "12A" : String(num);
  }

  // Build 30 floors (1..30) merged with live SQLite apartments
  const FLOORS_30 = [];
  for (let num = 1; num <= 30; num++) {
    const apts = Array.isArray(rawFloors[String(num)]) ? rawFloors[String(num)] : [];
    FLOORS_30.push({
      num: num,
      label: floorLabel(num),
      isPodium: num <= 2,
      isPenthouse: num === 30,
      apts: apts,
    });
  }

  let activeLens = "debt"; // 'debt' | 'residents' | 'funds'
  let hoveredFloor = null;
  let selectedFloor = null;
  let selectedAptCode = null;
  let autoSpin = false;
  let dragging = false;
  let movedDuringDrag = false;
  let lastPointer = { x: 0, y: 0 };
  let floorHitBoxes = [];
  let width = 800;
  let height = 590;

  const MIN_ZOOM = 0.95;
  const MAX_ZOOM = 1.32;
  const DEFAULT_CAM = { yaw: -0.62, pitch: 0.42, zoom: 1.0, panY: 0 };
  const cam = {
    yaw: DEFAULT_CAM.yaw,
    pitch: DEFAULT_CAM.pitch,
    zoom: DEFAULT_CAM.zoom,
    panY: DEFAULT_CAM.panY,
    targetYaw: DEFAULT_CAM.yaw,
    targetPitch: DEFAULT_CAM.pitch,
    targetZoom: DEFAULT_CAM.zoom,
    targetPanY: DEFAULT_CAM.panY,
  };

  const STARS = Array.from({ length: 48 }, (_, i) => ({
    x: ((i * 73) % 97) / 100,
    y: ((i * 41) % 52) / 100,
    r: 0.8 + (i % 3) * 0.45,
    phase: i * 1.1,
  }));

  const METEORS = [
    { x: 0.78, y: 0.14, offset: 0.0 },
    { x: 0.48, y: 0.1, offset: 0.45 },
    { x: 0.92, y: 0.22, offset: 0.78 },
  ];

  // Restrained status color (Green / Indigo / Red / Muted Gray)
  function getFloorColor(fl) {
    if (!fl.apts.length) return "#94a3b8";
    if (activeLens === "debt") {
      if (fl.apts.some((a) => a.status === "UNPAID" || a.status === "PARTIAL")) return "#e11d48";
      if (fl.apts.some((a) => a.status === "PENDING")) return "#4f5de8";
      if (fl.apts.some((a) => a.status === "PAID")) return "#16a34a";
      return "#94a3b8";
    }
    if (activeLens === "residents") {
      if (fl.apts.some((a) => a.res_alert)) return "#4f5de8";
      if (fl.apts.some((a) => a.occupied)) return "#16a34a";
      return "#94a3b8";
    }
    // funds
    if (fl.apts.some((a) => Number(a.fund_vnd || 0) > 0)) return "#16a34a";
    return "#4f5de8";
  }

  function getAptTone(apt) {
    if (activeLens === "debt") {
      if (apt.status === "PAID") return { dot: "#16a34a", bg: "#ECFDF5", fg: "#15803D", text: "Hoàn thành" };
      if (apt.status === "PENDING") return { dot: "#4f5de8", bg: "#EEF0FF", fg: "#4F5DE8", text: "Chờ đối soát" };
      if (apt.status === "PARTIAL") return { dot: "#be123c", bg: "#FFF1F2", fg: "#BE123C", text: "Đóng 1 phần" };
      if (apt.status === "UNPAID") return { dot: "#be123c", bg: "#FFF1F2", fg: "#BE123C", text: "Chưa đóng" };
      return { dot: "#9ca3af", bg: "#F3F4F6", fg: "#4B5563", text: apt.occupied ? "Chưa lập kỳ" : "Căn trống" };
    }
    if (activeLens === "residents") {
      if (!apt.occupied) return { dot: "#9ca3af", bg: "#F3F4F6", fg: "#4B5563", text: "Căn trống" };
      if (apt.res_alert) return { dot: "#4f5de8", bg: "#EEF0FF", fg: "#4F5DE8", text: apt.res_alert };
      return { dot: "#16a34a", bg: "#ECFDF5", fg: "#15803D", text: (apt.members_count || 0) + " nhân khẩu" };
    }
    const fv = Number(apt.fund_vnd || 0);
    if (fv > 0) return { dot: "#16a34a", bg: "#ECFDF5", fg: "#15803D", text: formatVND(fv) + " đ" };
    return { dot: "#9ca3af", bg: "#F3F4F6", fg: "#4B5563", text: "Chưa đóng góp" };
  }

  function resize() {
    const wrap = canvas.parentElement;
    if (!wrap) return;
    const rect = wrap.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = Math.max(300, rect.width);
    height = Math.max(320, rect.height);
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

    const persp = 1250 / (1250 - camZ * 0.48);
    const scale = Math.min(width, height) * 0.00205 * cam.zoom * persp;
    const centerX = width * 0.52;
    const centerY = height * 0.72 + cam.panY * cam.zoom;

    return {
      x: centerX + rx * scale,
      y: centerY - ry * scale,
      depth: camZ,
    };
  }

  function isFaceVisible(nx, ny, nz) {
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const rnz = nx * sy + nz * cy;
    const camNz = ny * sp + rnz * cp;
    return camNz > 0.001;
  }

  function polyPath(pts) {
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
    ctx.closePath();
  }

  function pointInPoly(px, py, pts) {
    let inside = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      const xi = pts[i].x, yi = pts[i].y, xj = pts[j].x, yj = pts[j].y;
      const intersect = ((yi > py) !== (yj > py)) && (px < (xj - xi) * (py - yi) / (yj - yi + 1e-6) + xi);
      if (intersect) inside = !inside;
    }
    return inside;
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

    const faceDefs = [
      { idx: [3, 2, 6, 7], n: [0, 1, 0], col: colors.top, side: "top" },
      { idx: [4, 5, 6, 7], n: [0, 0, 1], col: colors.front, side: "front" },
      { idx: [1, 0, 3, 2], n: [0, 0, -1], col: colors.back || colors.front, side: "back" },
      { idx: [5, 1, 2, 6], n: [1, 0, 0], col: colors.right, side: "right" },
      { idx: [0, 4, 7, 3], n: [-1, 0, 0], col: colors.left || colors.right, side: "left" },
    ];

    const visible = [];
    for (const fd of faceDefs) {
      if (isFaceVisible(fd.n[0], fd.n[1], fd.n[2])) {
        const pts = fd.idx.map((i) => v[i]);
        const avgDepth = pts.reduce((s, p) => s + p.depth, 0) / 4;
        visible.push({ pts, col: fd.col, side: fd.side, depth: avgDepth, stroke: colors.stroke });
      }
    }
    visible.sort((a, b) => (a.side === "top" ? 1 : 0) - (b.side === "top" ? 1 : 0));
    return visible;
  }

  function drawFaceWindows(pts, cols, isLit, isPodium, accentStripe) {
    const bl = pts[0], br = pts[1], tr = pts[2], tl = pts[3];
    const lerp2 = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
    const bilerp = (u, v) => lerp2(lerp2(bl, br, u), lerp2(tl, tr, u), v);

    const l1 = bilerp(0.02, 0.14), l2 = bilerp(0.98, 0.14);
    ctx.strokeStyle = "rgba(90, 62, 42, 0.45)";
    ctx.lineWidth = 0.9;
    ctx.beginPath();
    ctx.moveTo(l1.x, l1.y);
    ctx.lineTo(l2.x, l2.y);
    ctx.stroke();

    const count = isPodium ? 3 : cols;
    for (let i = 0; i < count; i++) {
      const u0 = 0.13 + i * (0.74 / count) + 0.02;
      const u1 = 0.13 + (i + 1) * (0.74 / count) - 0.04;
      const v0 = isPodium ? 0.12 : 0.24;
      const v1 = isPodium ? 0.80 : 0.78;
      const wp = [bilerp(u0, v0), bilerp(u1, v0), bilerp(u1, v1), bilerp(u0, v1)];
      polyPath(wp);
      ctx.fillStyle = isPodium ? "#fde68a" : (isLit ? "#fde68a" : "#314063");
      ctx.fill();
    }

    if (accentStripe) {
      const sPts = [bilerp(0.0, 0.0), bilerp(0.075, 0.0), bilerp(0.075, 1.0), bilerp(0.0, 1.0)];
      polyPath(sPts);
      ctx.fillStyle = accentStripe;
      ctx.fill();
    }
  }

  function makeCuboidDrawable(cx, cy, cz, sx, sy, sz, colors) {
    const center = project(cx, cy, cz);
    const faces = buildBoxFaces(cx, cy, cz, sx, sy, sz, colors);
    return {
      depth: center.depth,
      draw: () => {
        for (const f of faces) {
          polyPath(f.pts);
          ctx.fillStyle = f.col;
          ctx.fill();
          if (f.stroke) {
            ctx.strokeStyle = f.stroke;
            ctx.lineWidth = 0.8;
            ctx.stroke();
          }
        }
      },
    };
  }

  function makeCottageDrawable(cx, cz, sx, sy, sz, wallCol, roofCol) {
    const center = project(cx, sy * 0.5, cz);
    const bodyFaces = buildBoxFaces(cx, sy / 2, cz, sx, sy, sz, {
      top: roofCol, front: wallCol, back: "#cfc2ad", right: "#cbbda7", left: "#d9ccb6", stroke: "rgba(42,32,24,0.22)",
    });
    const hx = sx * 0.56, hz = sz * 0.56, rBase = sy, rPeak = sy + 13;
    const p0 = project(cx - hx, rBase, cz - hz);
    const p1 = project(cx + hx, rBase, cz - hz);
    const p2 = project(cx + hx, rBase, cz + hz);
    const p3 = project(cx - hx, rBase, cz + hz);
    const ridgeL = project(cx - hx, rPeak, cz);
    const ridgeR = project(cx + hx, rPeak, cz);
    const sh = [
      project(cx - sx * 0.6, 0.8, cz - sz * 0.6), project(cx + sx * 0.65, 0.8, cz - sz * 0.6),
      project(cx + sx * 0.65, 0.8, cz + sz * 0.65), project(cx - sx * 0.6, 0.8, cz + sz * 0.65),
    ];

    return {
      depth: center.depth,
      draw: () => {
        polyPath(sh);
        ctx.fillStyle = "rgba(15, 23, 42, 0.24)";
        ctx.fill();
        for (const f of bodyFaces) {
          polyPath(f.pts);
          ctx.fillStyle = f.col;
          ctx.fill();
          ctx.strokeStyle = f.stroke;
          ctx.lineWidth = 0.7;
          ctx.stroke();
          if (f.side !== "top") drawFaceWindows(f.pts, 2, true, false, null);
        }
        const slopes = [
          { pts: [p3, p2, ridgeR, ridgeL], col: roofCol, d: (p3.depth + p2.depth + ridgeR.depth) / 3 },
          { pts: [p0, p1, ridgeR, ridgeL], col: "#5a3930", d: (p0.depth + p1.depth + ridgeL.depth) / 3 },
          { pts: [p2, p1, ridgeR], col: "#d8ccb7", d: (p2.depth + p1.depth + ridgeR.depth) / 3 },
          { pts: [p0, p3, ridgeL], col: "#cbbda7", d: (p0.depth + p3.depth + ridgeL.depth) / 3 },
        ].sort((a, b) => a.d - b.d);
        for (const sl of slopes) {
          polyPath(sl.pts);
          ctx.fillStyle = sl.col;
          ctx.fill();
          ctx.strokeStyle = "rgba(30,20,15,0.22)";
          ctx.lineWidth = 0.7;
          ctx.stroke();
        }
      },
    };
  }

  function drawTree3D(tx, ty, tz, scale) {
    const base = project(tx, ty, tz);
    const top = project(tx, ty + 15 * scale, tz);
    const canopy = project(tx, ty + 23 * scale, tz);
    const r = 13.5 * scale * cam.zoom * (Math.min(width, height) / 760);
    return {
      depth: base.depth,
      draw: () => {
        ctx.fillStyle = "rgba(15, 32, 22, 0.28)";
        ctx.beginPath();
        ctx.ellipse(base.x, base.y + 1, r * 0.85, r * 0.42, 0, 0, Math.PI * 2);
        ctx.fill();

        ctx.strokeStyle = "#714d34";
        ctx.lineWidth = Math.max(2.2, r * 0.24);
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(base.x, base.y);
        ctx.lineTo(top.x, top.y);
        ctx.stroke();

        const g = ctx.createRadialGradient(canopy.x - r * 0.28, canopy.y - r * 0.32, r * 0.1, canopy.x, canopy.y, r);
        g.addColorStop(0, "#7be48b");
        g.addColorStop(0.6, "#409c5f");
        g.addColorStop(1, "#266840");
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(canopy.x, canopy.y, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(canopy.x - r * 0.42, canopy.y + r * 0.18, r * 0.65, 0, Math.PI * 2);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(canopy.x + r * 0.42, canopy.y + r * 0.2, r * 0.62, 0, Math.PI * 2);
        ctx.fill();
      },
    };
  }

  function drawLamp3D(lx, ly, lz) {
    const base = project(lx, ly, lz);
    const top = project(lx, ly + 17, lz);
    const r = 3.2 * cam.zoom * (Math.min(width, height) / 760);
    return {
      depth: base.depth,
      draw: () => {
        ctx.strokeStyle = "#334155";
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(base.x, base.y);
        ctx.lineTo(top.x, top.y);
        ctx.stroke();

        const halo = ctx.createRadialGradient(top.x, top.y, 0.5, top.x, top.y, r * 4.8);
        halo.addColorStop(0, "rgba(254, 240, 138, 0.95)");
        halo.addColorStop(0.4, "rgba(253, 224, 71, 0.32)");
        halo.addColorStop(1, "rgba(253, 224, 71, 0)");
        ctx.fillStyle = halo;
        ctx.beginPath();
        ctx.arc(top.x, top.y, r * 4.8, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = "#fffbeb";
        ctx.beginPath();
        ctx.arc(top.x, top.y, Math.max(1.8, r * 0.85), 0, Math.PI * 2);
        ctx.fill();
      },
    };
  }

  function drawBoat3D(bx, bz, t, idx) {
    const bob = Math.sin(t * 0.0025 + idx * 2) * 0.8;
    const p = project(bx, 1.5 + bob, bz);
    const s = 11 * cam.zoom * (Math.min(width, height) / 760);
    return {
      depth: p.depth,
      draw: () => {
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.fillStyle = "#8b5e3c";
        ctx.strokeStyle = "#5a3a22";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.ellipse(0, 0, s, s * 0.42, -0.25, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#d6b48c";
        ctx.beginPath();
        ctx.ellipse(0, -1, s * 0.65, s * 0.24, -0.25, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      },
    };
  }

  function renderFrame(t) {
    if (autoSpin && !dragging) cam.targetYaw += 0.0026;
    cam.yaw += (cam.targetYaw - cam.yaw) * 0.12;
    cam.pitch += (cam.targetPitch - cam.pitch) * 0.12;
    cam.zoom += (cam.targetZoom - cam.zoom) * 0.12;
    cam.panY += (cam.targetPanY - cam.panY) * 0.12;

    // 1. Night sky
    const sky = ctx.createLinearGradient(0, 0, 0, height);
    sky.addColorStop(0, "#0a122c");
    sky.addColorStop(0.55, "#162758");
    sky.addColorStop(1, "#0d1633");
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, width, height);

    for (const s of STARS) {
      const alpha = 0.35 + 0.55 * (0.5 + 0.5 * Math.sin(t * 0.002 + s.phase));
      ctx.fillStyle = "rgba(255, 250, 230, " + alpha.toFixed(2) + ")";
      ctx.beginPath();
      ctx.arc(s.x * width, s.y * height, s.r, 0, Math.PI * 2);
      ctx.fill();
    }

    const moonX = width * 0.18, moonY = height * 0.18;
    const moonGlow = ctx.createRadialGradient(moonX, moonY, 12, moonX, moonY, 84);
    moonGlow.addColorStop(0, "rgba(224, 242, 254, 0.45)");
    moonGlow.addColorStop(1, "rgba(224, 242, 254, 0)");
    ctx.fillStyle = moonGlow;
    ctx.beginPath();
    ctx.arc(moonX, moonY, 84, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#eff6ff";
    ctx.beginPath();
    ctx.arc(moonX, moonY, 21, 0, Math.PI * 2);
    ctx.fill();

    for (const m of METEORS) {
      const p = (t * 0.00018 + m.offset) % 1;
      if (p < 0.35) {
        const prog = p / 0.35;
        const sx = (m.x - prog * 0.18) * width;
        const sy = (m.y + prog * 0.09) * height;
        const fade = Math.sin(prog * Math.PI);
        const grad = ctx.createLinearGradient(sx, sy, sx + 55, sy - 26);
        grad.addColorStop(0, "rgba(255,251,235," + (fade * 0.9).toFixed(2) + ")");
        grad.addColorStop(1, "rgba(165,180,252,0)");
        ctx.strokeStyle = grad;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        ctx.lineTo(sx + 55, sy - 26);
        ctx.stroke();
      }
    }

    // 2. LAYER 0: Solid Architectural Diorama Slab
    const baseFaces = buildBoxFaces(0, -14, 0, 390, 28, 310, {
      top: "#4e8458",
      front: "#494256",
      back: "#3b3547",
      right: "#352f40",
      left: "#3e384b",
      stroke: "rgba(255, 255, 255, 0.12)",
    });

    for (const f of baseFaces) {
      polyPath(f.pts);
      ctx.fillStyle = f.col;
      ctx.fill();
      ctx.strokeStyle = f.stroke;
      ctx.lineWidth = 1;
      ctx.stroke();

      if (f.side === "top") {
        const parkPath = [
          project(-192, 0.4, 24), project(-48, 0.4, 4), project(40, 0.4, 46),
          project(192, 0.4, 88), project(192, 0.4, 152), project(8, 0.4, 136),
          project(-62, 0.4, 88), project(-192, 0.4, 108),
        ];
        polyPath(parkPath);
        ctx.fillStyle = "#c9c1b2";
        ctx.fill();

        const river = [
          project(-192, 0.7, 36), project(-48, 0.7, 16), project(34, 0.7, 58),
          project(192, 0.7, 100), project(192, 0.7, 142), project(14, 0.7, 124),
          project(-58, 0.7, 74), project(-192, 0.7, 96),
        ];
        polyPath(river);
        const rg = ctx.createLinearGradient(river[0].x, river[0].y, river[3].x, river[3].y);
        rg.addColorStop(0, "#275485");
        rg.addColorStop(0.45, "#4684bc");
        rg.addColorStop(0.75, "#599cd6");
        rg.addColorStop(1, "#26507d");
        ctx.fillStyle = rg;
        ctx.fill();

        for (let i = 0; i < 9; i++) {
          const rx = -140 + i * 38 + Math.sin(t * 0.0022 + i) * 5;
          const rz = 56 + i * 9;
          const p1 = project(rx - 9, 1.0, rz), p2 = project(rx + 10, 1.0, rz);
          ctx.strokeStyle = "rgba(224, 242, 254, 0.65)";
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.moveTo(p1.x, p1.y);
          ctx.lineTo(p2.x, p2.y);
          ctx.stroke();
        }

        const plaza = [
          project(-12, 0.6, -86), project(122, 0.6, -86),
          project(122, 0.6, 36), project(-12, 0.6, 36),
        ];
        polyPath(plaza);
        ctx.fillStyle = "#d3cbc0";
        ctx.fill();
        ctx.strokeStyle = "rgba(110, 98, 82, 0.35)";
        ctx.lineWidth = 1;
        ctx.stroke();

        const sand = [
          project(126, 0.6, -24), project(176, 0.6, -24),
          project(176, 0.6, 32), project(126, 0.6, 32),
        ];
        polyPath(sand);
        ctx.fillStyle = "#dfc89f";
        ctx.fill();

        const tSh = [
          project(4, 0.8, -62), project(98, 0.8, -62),
          project(98, 0.8, 16), project(4, 0.8, 16),
        ];
        polyPath(tSh);
        ctx.fillStyle = "rgba(15, 23, 42, 0.25)";
        ctx.fill();

        const flowers = [
          [132, 54, "#fde68a"], [140, 58, "#f9a8d4"], [152, 48, "#ffffff"],
          [-148, 128, "#fde68a"], [-136, 134, "#f9a8d4"], [-28, -110, "#ffffff"],
          [105, -112, "#fde68a"], [166, -62, "#f9a8d4"],
        ];
        for (const [fx, fz, fc] of flowers) {
          const fp = project(fx, 1.2, fz);
          ctx.fillStyle = fc;
          ctx.beginPath();
          ctx.arc(fp.x, fp.y, 2.2 * cam.zoom, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    // 3. LAYER 1: 3D Props & 30-Story BlueMoon Tower (Sorted strictly Far -> Near)
    const objects = [];
    floorHitBoxes = [];

    objects.push(makeCuboidDrawable(-34, 4.5, 48, 52, 7, 24, {
      top: "#ded8cc", front: "#a7a093", back: "#928b7e", right: "#8f887b", left: "#9e978a", stroke: "rgba(50,45,40,0.28)",
    }));
    objects.push(makeCuboidDrawable(-34, 10, 59, 52, 4, 3, {
      top: "#ece7dd", front: "#bab3a6", right: "#9b9487", stroke: "rgba(50,45,40,0.22)",
    }));
    objects.push(makeCuboidDrawable(-34, 10, 37, 52, 4, 3, {
      top: "#ece7dd", front: "#bab3a6", right: "#9b9487", stroke: "rgba(50,45,40,0.22)",
    }));

    objects.push(makeCuboidDrawable(26, 2.8, 80, 38, 4, 22, {
      top: "#a57a55", front: "#755237", right: "#5e402a", stroke: "rgba(35,20,10,0.25)",
    }));
    objects.push(drawBoat3D(58, 96, t, 0));
    objects.push(drawBoat3D(-6, 86, t, 1));

    objects.push(makeCuboidDrawable(152, 8, 2, 16, 16, 14, {
      top: "#b45309", front: "#d97706", right: "#92400e", stroke: "rgba(50,25,10,0.25)",
    }));
    objects.push(makeCuboidDrawable(148, 3, 46, 18, 5, 7, {
      top: "#9a6b47", front: "#754e32", right: "#5e3d26", stroke: "rgba(40,25,10,0.25)",
    }));

    objects.push(makeCottageDrawable(-132, -88, 38, 24, 30, "#ede2ce", "#7c4d3e"));
    objects.push(makeCottageDrawable(-82, -104, 34, 30, 28, "#e6dac5", "#5c4d6e"));
    objects.push(makeCottageDrawable(-144, -28, 32, 22, 28, "#f0e6d4", "#8b5a42"));
    objects.push(makeCottageDrawable(-118, 122, 34, 22, 28, "#eae0cc", "#6d4c3d"));

    const trees = [
      [146, -68, 1.15], [168, -26, 0.95], [164, 52, 1.05], [118, 58, 0.85],
      [-72, -38, 0.95], [-164, 16, 1.0], [-56, 118, 0.9], [72, -118, 1.05], [12, -112, 0.9],
    ];
    trees.forEach(([tx, tz, sc]) => objects.push(drawTree3D(tx, 0, tz, sc)));

    const lamps = [[2, 34], [96, 36], [122, 6], [-18, 18], [-64, 60], [-14, 52]];
    lamps.forEach(([lx, lz]) => objects.push(drawLamp3D(lx, 0, lz)));

    const towerX = 48, towerZ = -26;
    const floorH = 6.9;
    const towerAnchorDepth = project(towerX, 0, towerZ).depth;

    const towerFloorsRender = [];
    for (let i = 0; i < FLOORS_30.length; i++) {
      const fl = FLOORS_30[i];
      const yMid = i * floorH + floorH / 2;
      const isHov = hoveredFloor === fl.num;
      const isSel = selectedFloor === fl.num;
      const hasData = fl.apts.length > 0;
      const heat = getFloorColor(fl);

      const sx = fl.isPodium ? 84 : fl.isPenthouse ? 66 : 76;
      const sz = fl.isPodium ? 68 : fl.isPenthouse ? 54 : 60;
      const popOffset = isSel ? 7 : isHov ? 3 : 0;

      let colors;
      if (fl.isPodium) {
        colors = { top: "#9c7354", front: "#845e42", back: "#6e4c35", right: "#6a4932", left: "#75523a", stroke: "rgba(42,27,16,0.35)" };
      } else if (isSel) {
        colors = { top: "#ffffff", front: "#ffffff", back: "#eef2ff", right: "#e0e7ff", left: "#eef2ff", stroke: "#4f5de8" };
      } else if (isHov) {
        colors = { top: "#fef9e7", front: "#faf5e8", back: "#ece4d0", right: "#e6decb", left: "#eee6d4", stroke: "#4f5de8" };
      } else if (hasData) {
        colors = { top: "#f3ebdc", front: "#efe5d3", back: "#dcd0ba", right: "#d5c8b0", left: "#e0d4be", stroke: "rgba(84,65,48,0.26)" };
      } else {
        colors = { top: "#e4dccd", front: "#ded5c4", back: "#cbc0ad", right: "#c4b9a6", left: "#cfc4b1", stroke: "rgba(84,65,48,0.18)" };
      }

      const faces = buildBoxFaces(towerX + popOffset, yMid, towerZ + popOffset * 0.5, sx, floorH - 0.35, sz, colors);
      const avgD = faces.reduce((s, f) => s + f.depth, 0) / Math.max(1, faces.length);
      floorHitBoxes.push({ num: fl.num, polys: faces.map((f) => f.pts), depth: avgD });

      towerFloorsRender.push(() => {
        for (const f of faces) {
          polyPath(f.pts);
          ctx.fillStyle = f.col;
          ctx.fill();
          ctx.strokeStyle = isSel ? "#4f5de8" : isHov ? "#818cf8" : f.stroke;
          ctx.lineWidth = (isSel || isHov) ? 1.8 : 0.7;
          ctx.stroke();

          if (f.side !== "top") {
            const lit = fl.isPodium || hasData || (fl.num % 3 === 0);
            const stripe = hasData ? heat : null;
            drawFaceWindows(f.pts, (f.side === "front" || f.side === "back") ? 4 : 3, lit, fl.isPodium, stripe);
          }
        }
      });
    }

    const roofY = 30 * floorH;
    const pergFaces = buildBoxFaces(towerX, roofY + 6, towerZ, 44, 3, 30, {
      top: "#8c5d3c", front: "#6d472d", back: "#5e3d26", right: "#583722", left: "#66422a", stroke: "rgba(254,240,138,0.45)",
    });

    objects.push({
      depth: towerAnchorDepth,
      draw: () => {
        for (const drawFloor of towerFloorsRender) drawFloor();

        for (const [px, pz] of [[-18, -11], [18, -11], [-18, 11], [18, 11]]) {
          const b = project(towerX + px, roofY, towerZ + pz);
          const tp = project(towerX + px, roofY + 6, towerZ + pz);
          ctx.strokeStyle = "#6b452d";
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(b.x, b.y);
          ctx.lineTo(tp.x, tp.y);
          ctx.stroke();
        }
        for (const f of pergFaces) {
          polyPath(f.pts);
          ctx.fillStyle = f.col;
          ctx.fill();
          if (f.side === "front") {
            for (let b = 0; b < 4; b++) {
              const t0 = 0.15 + b * 0.23;
              const bx = f.pts[0].x + (f.pts[1].x - f.pts[0].x) * t0;
              const by = f.pts[0].y + (f.pts[1].y - f.pts[0].y) * t0 + 3;
              ctx.fillStyle = "#fef08a";
              ctx.beginPath();
              ctx.arc(bx, by, 2.2, 0, Math.PI * 2);
              ctx.fill();
            }
          }
        }

        const signPt = project(towerX, 15, towerZ + 37);
        ctx.save();
        ctx.font = "700 10px system-ui, sans-serif";
        const sw = 64, sh = 16;
        ctx.fillStyle = "rgba(20, 31, 68, 0.94)";
        ctx.strokeStyle = "#fde68a";
        ctx.lineWidth = 1;
        ctx.beginPath();
        if (typeof ctx.roundRect === "function") {
          ctx.roundRect(signPt.x - sw / 2, signPt.y - sh / 2, sw, sh, 4);
        } else {
          ctx.rect(signPt.x - sw / 2, signPt.y - sh / 2, sw, sh);
        }
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = "#fef3c7";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("BLUEMOON", signPt.x, signPt.y + 0.5);
        ctx.restore();
      },
    });

    objects.sort((a, b) => a.depth - b.depth);
    for (const obj of objects) obj.draw();

    requestAnimationFrame(renderFrame);
  }

  function pickFloorAt(mx, my) {
    const sorted = [...floorHitBoxes].sort((a, b) => b.depth - a.depth || b.num - a.num);
    for (const box of sorted) {
      for (const poly of box.polys) {
        if (pointInPoly(mx, my, poly)) return box.num;
      }
    }
    return null;
  }

  // ==================== ELEVATOR RAIL ====================
  function renderElevatorRail() {
    if (!railEl) return;
    const html = [];
    for (let i = FLOORS_30.length - 1; i >= 0; i--) {
      const fl = FLOORS_30[i];
      const dotCol = fl.apts.length ? getFloorColor(fl) : "rgba(148,163,184,0.35)";
      const isAct = selectedFloor === fl.num;
      html.push(
        '<button type="button" class="bm-elev-btn' + (isAct ? " is-active" : "") + '" data-floor="' + fl.num + '" title="Tầng ' + fl.label + '">' +
        '<span>' + fl.label + "</span>" +
        '<span class="bm-elev-dot" style="background:' + dotCol + '"></span>' +
        "</button>"
      );
    }
    railEl.innerHTML = html.join("");
  }

  // ==================== STAGE 2 FLOOR INTERIOR PANEL ====================
  function getFloorBanner(fl) {
    if (activeLens === "funds") return IMG_COMMUNITY || IMG_LIVING;
    if (fl.isPenthouse) return IMG_STARLIT || IMG_EXTERIOR;
    if (fl.num <= 8) return IMG_COURTYARD || IMG_EXTERIOR;
    return IMG_LIVING || IMG_EXTERIOR;
  }

  function renderFloorPanel() {
    if (!panelEl || !fpScrollEl) return;
    if (!selectedFloor) {
      panelEl.classList.remove("is-open");
      return;
    }
    const fl = FLOORS_30[selectedFloor - 1];
    if (!fl) return;
    panelEl.classList.add("is-open");

    const titleSuffix = fl.isPodium ? " — Sảnh & Tiện ích" : fl.isPenthouse ? " — Penthouse & Sky Terrace" : "";
    if (fpTitleEl) fpTitleEl.textContent = "Tầng " + fl.label + titleSuffix;
    if (fpSubEl) fpSubEl.textContent = fl.apts.length ? (fl.apts.length + " căn hộ trong CSDL") : "Chưa có căn hộ được cấu hình";

    const bannerImg = getFloorBanner(fl);
    const lensTitle = activeLens === "debt" ? "Công nợ & Thu phí" : activeLens === "residents" ? "Dân cư & Nhân khẩu" : "Quỹ cộng đồng";

    let bodyHtml =
      '<div class="bm-fp-banner">' +
        (bannerImg ? '<img src="' + escapeHtml(bannerImg) + '" alt="Tầng ' + fl.label + '">' : "") +
        '<div class="bm-fp-banner-overlay">' +
          '<div class="small" style="opacity:0.85;">Ống kính: ' + lensTitle + "</div>" +
          '<div class="fw-bold">Mặt bằng Tầng ' + fl.label + "</div>" +
        "</div>" +
      "</div>";

    if (!fl.apts.length) {
      bodyHtml +=
        '<div class="text-center py-4 px-3 rounded-3 bg-light border">' +
          '<i class="bi bi-building text-muted fs-2 d-block mb-2"></i>' +
          '<div class="fw-semibold text-dark small mb-1">Chưa có căn hộ ở Tầng ' + fl.label + "</div>" +
          '<p class="text-muted small mb-3">Bạn có thể thêm căn hộ mới hoặc chuyển tới các tầng đang có dữ liệu (6, 8, 12A, 15, 20, 30).</p>' +
          '<a href="' + escapeHtml(HOUSEHOLDS_URL) + '" class="btn btn-primary btn-sm">' +
            '<i class="bi bi-plus-circle me-1"></i>Quản lý Hộ gia đình &amp; Căn hộ' +
          "</a>" +
        "</div>";
      fpScrollEl.innerHTML = bodyHtml;
      return;
    }

    if (!selectedAptCode || !fl.apts.some((a) => a.code === selectedAptCode)) {
      selectedAptCode = fl.apts[0].code;
    }

    // 2D Floorplan Grid
    bodyHtml += '<div class="bm-fp-plan"><div class="small fw-semibold text-muted mb-2">Sơ đồ căn hộ tầng ' + fl.label + "</div>";
    bodyHtml += '<div class="bm-fp-grid">';
    fl.apts.forEach((apt) => {
      const tone = getAptTone(apt);
      const isSel = apt.code === selectedAptCode;
      bodyHtml +=
        '<button type="button" class="bm-fp-apt' + (isSel ? " is-selected" : "") + '" data-apt="' + escapeHtml(apt.code) + '">' +
          '<div class="d-flex align-items-center justify-content-between gap-1 mb-1">' +
            '<span class="fw-bold text-dark small">' + escapeHtml(apt.code) + "</span>" +
            '<span class="rounded-circle" style="width:8px;height:8px;background:' + tone.dot + ';"></span>' +
          "</div>" +
          '<div class="text-muted text-truncate" style="font-size:0.72rem;">' + escapeHtml(apt.owner || "Căn trống") + "</div>" +
          '<span class="badge rounded-pill mt-1 fw-medium" style="font-size:0.66rem;background:' + tone.bg + ";color:" + tone.fg + ';">' + escapeHtml(tone.text) + "</span>" +
        "</button>";
    });
    bodyHtml += "</div>";
    bodyHtml += '<div class="bm-fp-corridor">Hành lang &bull; Thang máy trục chính</div>';
    bodyHtml += "</div>";

    // Selected Apartment Detail Card
    const apt = fl.apts.find((a) => a.code === selectedAptCode) || fl.apts[0];
    const tone = getAptTone(apt);
    bodyHtml +=
      '<div class="bm-fp-detail">' +
        '<div class="d-flex align-items-start justify-content-between gap-2 mb-2">' +
          "<div>" +
            '<div class="fw-bold text-dark">Căn hộ ' + escapeHtml(apt.code) + "</div>" +
            '<div class="small text-muted">' + escapeHtml(apt.owner || "Chưa có hộ cư trú") + (apt.area ? " &bull; " + apt.area + " m²" : "") + "</div>" +
          "</div>" +
          '<span class="badge rounded-pill px-2 py-1 fw-medium" style="background:' + tone.bg + ";color:" + tone.fg + ';">' + escapeHtml(tone.text) + "</span>" +
        "</div>" +
        '<div class="row g-2 small mb-3">' +
          '<div class="col-6"><div class="p-2 rounded bg-light border"><div class="text-muted" style="font-size:0.7rem;">Nhân khẩu</div><div class="fw-bold text-dark bm-tabular">' + (apt.members_count || 0) + " người</div></div></div>" +
          '<div class="col-6"><div class="p-2 rounded bg-light border"><div class="text-muted" style="font-size:0.7rem;">Còn nợ kỳ mới</div><div class="fw-bold bm-tabular" style="color:' + (apt.debt_vnd > 0 ? "#BE123C" : "#15803D") + ';">' + formatVND(apt.debt_vnd) + " đ</div></div></div>" +
          '<div class="col-6"><div class="p-2 rounded bg-light border"><div class="text-muted" style="font-size:0.7rem;">Đã thu kỳ mới</div><div class="fw-bold text-dark bm-tabular">' + formatVND(apt.paid_vnd) + " đ</div></div></div>" +
          '<div class="col-6"><div class="p-2 rounded bg-light border"><div class="text-muted" style="font-size:0.7rem;">Đóng góp quỹ</div><div class="fw-bold text-dark bm-tabular">' + formatVND(apt.fund_vnd) + " đ</div></div></div>" +
        "</div>" +
        '<div class="d-grid gap-2">' +
          '<a href="' + escapeHtml(apt.reconcile_url || RECONCILE_URL) + '" class="btn btn-primary btn-sm fw-semibold"><i class="bi bi-cash-coin me-1"></i>Thu &amp; Đối soát phí</a>' +
          '<div class="d-flex gap-2">' +
            '<a href="' + escapeHtml(apt.household_url || HOUSEHOLDS_URL) + '" class="btn btn-outline-secondary btn-sm flex-fill">Hộ gia đình</a>' +
            '<a href="' + escapeHtml(apt.members_url || "/residents/members") + '" class="btn btn-outline-secondary btn-sm flex-fill">Nhân khẩu</a>' +
            '<a href="' + escapeHtml(apt.status_url || "/reports/household-status") + '" class="btn btn-outline-secondary btn-sm flex-fill">Công nợ</a>' +
          "</div>" +
        "</div>" +
      "</div>";

    fpScrollEl.innerHTML = bodyHtml;

    fpScrollEl.querySelectorAll("[data-apt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedAptCode = btn.getAttribute("data-apt");
        renderFloorPanel();
      });
    });
  }

  function selectFloor(num) {
    selectedFloor = num;
    selectedAptCode = null;
    cam.targetZoom = 1.08;
    cam.targetPanY = (num - 15) * 2.8;
    renderElevatorRail();
    renderFloorPanel();
    setTimeout(resize, 300);
  }

  function closeFloorPanel() {
    selectedFloor = null;
    selectedAptCode = null;
    cam.targetZoom = DEFAULT_CAM.zoom;
    cam.targetPanY = DEFAULT_CAM.panY;
    renderElevatorRail();
    renderFloorPanel();
    setTimeout(resize, 300);
  }

  // ==================== EVENTS ====================
  canvas.addEventListener("pointerdown", (e) => {
    dragging = true;
    movedDuringDrag = false;
    lastPointer = { x: e.clientX, y: e.clientY };
    canvas.setPointerCapture(e.pointerId);
  });

  canvas.addEventListener("pointermove", (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    if (dragging) {
      const dx = e.clientX - lastPointer.x;
      const dy = e.clientY - lastPointer.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) movedDuringDrag = true;
      cam.targetYaw += dx * 0.008;
      cam.targetPitch = Math.max(0.22, Math.min(0.66, cam.targetPitch + dy * 0.006));
      lastPointer = { x: e.clientX, y: e.clientY };
      if (tooltipEl) tooltipEl.style.display = "none";
      return;
    }

    const hit = pickFloorAt(mx, my);
    hoveredFloor = hit;
    if (hit && tooltipEl) {
      const fl = FLOORS_30[hit - 1];
      tooltipEl.innerHTML =
        "<strong>Tầng " + fl.label + "</strong>" +
        (fl.apts.length ? " &bull; " + fl.apts.length + " căn hộ (Bấm để xem)" : " &bull; Chưa có căn hộ");
      tooltipEl.style.display = "block";
      tooltipEl.style.left = Math.min(width - 210, Math.max(76, mx + 14)) + "px";
      tooltipEl.style.top = Math.max(12, my - 18) + "px";
      canvas.style.cursor = "pointer";
    } else if (tooltipEl) {
      tooltipEl.style.display = "none";
      canvas.style.cursor = "grab";
    }
  });

  canvas.addEventListener("pointerup", (e) => {
    const wasMoved = movedDuringDrag;
    dragging = false;
    if (!wasMoved) {
      const rect = canvas.getBoundingClientRect();
      const hit = pickFloorAt(e.clientX - rect.left, e.clientY - rect.top);
      if (hit) selectFloor(hit);
    }
  });

  canvas.addEventListener("pointerleave", () => {
    dragging = false;
    hoveredFloor = null;
    if (tooltipEl) tooltipEl.style.display = "none";
  });

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const delta = e.deltaY > 0 ? -0.07 : 0.07;
    cam.targetZoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, cam.targetZoom + delta));
  }, { passive: false });

  if (railEl) {
    railEl.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-floor]");
      if (!btn) return;
      const num = parseInt(btn.getAttribute("data-floor"), 10);
      if (num >= 1 && num <= 30) selectFloor(num);
    });
  }

  root.querySelectorAll("[data-lens]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeLens = btn.getAttribute("data-lens") || "debt";
      root.querySelectorAll("[data-lens]").forEach((b) => b.classList.toggle("is-active", b === btn));
      renderElevatorRail();
      if (selectedFloor) renderFloorPanel();
    });
  });

  if (fpCloseBtn) fpCloseBtn.addEventListener("click", closeFloorPanel);
  if (fpPrevBtn) fpPrevBtn.addEventListener("click", () => {
    if (selectedFloor && selectedFloor > 1) selectFloor(selectedFloor - 1);
  });
  if (fpNextBtn) fpNextBtn.addEventListener("click", () => {
    if (selectedFloor && selectedFloor < 30) selectFloor(selectedFloor + 1);
  });
  if (autoSpinBtn) autoSpinBtn.addEventListener("click", () => {
    autoSpin = !autoSpin;
    autoSpinBtn.classList.toggle("is-active", autoSpin);
  });
  if (resetCamBtn) resetCamBtn.addEventListener("click", () => {
    cam.targetYaw = DEFAULT_CAM.yaw;
    cam.targetPitch = DEFAULT_CAM.pitch;
    cam.targetZoom = DEFAULT_CAM.zoom;
    cam.targetPanY = DEFAULT_CAM.panY;
  });
  if (zoomInBtn) zoomInBtn.addEventListener("click", () => {
    cam.targetZoom = Math.min(MAX_ZOOM, cam.targetZoom + 0.1);
  });
  if (zoomOutBtn) zoomOutBtn.addEventListener("click", () => {
    cam.targetZoom = Math.max(MIN_ZOOM, cam.targetZoom - 0.1);
  });

  window.addEventListener("resize", resize);
  resize();
  renderElevatorRail();
  requestAnimationFrame(renderFrame);
})();
