/**
 * BlueMoon v1.0 — Interactive 30-Floor 3D Architectural Diorama V2 Engine
 * Expanded island landscape, animated fountain & residents, camera presets,
 * Night/Twilight atmosphere, exploded floor slice, island hotspots & apartment search,
 * wired directly to live SQLite floor data (#bmDioramaData).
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
  const explodeBtn = document.getElementById("bmCamExplode");
  const atmosphereBtn = document.getElementById("bmCamAtmosphere");
  const searchInput = document.getElementById("bmDioramaSearch");
  const legendEl = root.querySelector(".bm-diorama-legend");

  const IMG_EXTERIOR = root.dataset.imgExterior || "";
  const IMG_COURTYARD = root.dataset.imgCourtyard || "";
  const IMG_STARLIT = root.dataset.imgStarlit || "";
  const IMG_LIVING = root.dataset.imgLiving || "";
  const IMG_COMMUNITY = root.dataset.imgCommunity || "";
  const HOUSEHOLDS_URL = root.dataset.householdsUrl || "/residents/households";
  const MEMBERS_URL = root.dataset.membersUrl || "/residents/members";
  const RECONCILE_URL = root.dataset.reconcileUrl || "/payments/reconcile/mandatory";
  const VOLUNTARY_URL = root.dataset.voluntaryUrl || "/payments/reconcile/voluntary";
  const VOLUNTARY_STATS_URL = root.dataset.voluntaryStatsUrl || "/reports/voluntary-stats";
  const PENDING_COUNT = parseInt(root.dataset.pendingCount || "0", 10) || 0;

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

  // Interactive Island Hotspots wired to real Flask routes
  const HOTSPOTS = [
    {
      id: "booth",
      x: 146,
      y: 12,
      z: 62,
      label: "Quầy Quỹ Cư Dân",
      badge: "Đóng góp cộng đồng",
      desc: "Tiếp nhận và đối soát các khoản đóng góp thiện nguyện, quỹ khuyến học và hoạt động cộng đồng cư dân BlueMoon.",
      img: IMG_COMMUNITY || IMG_COURTYARD,
      ctaLabel: "Đối soát quỹ tự nguyện",
      ctaUrl: VOLUNTARY_URL,
      subLabel: "Thống kê quỹ",
      subUrl: VOLUNTARY_STATS_URL,
    },
    {
      id: "lobby",
      x: 52,
      y: 16,
      z: 16,
      label: "Sảnh Lễ tân & Văn phòng BQL",
      badge: PENDING_COUNT > 0 ? "Chờ duyệt: " + PENDING_COUNT + " GD" : "Tầng 1 · Sảnh A",
      desc: "Tiếp cư dân 08:00–17:30, hỗ trợ thủ tục nhân khẩu, thu phí trực tiếp và đối soát giao dịch VietQR.",
      img: IMG_EXTERIOR || IMG_COURTYARD,
      ctaLabel: "Thu & Đối soát phí bắt buộc",
      ctaUrl: RECONCILE_URL,
      subLabel: "Hộ gia đình",
      subUrl: HOUSEHOLDS_URL,
    },
    {
      id: "fountain",
      x: 108,
      y: 9,
      z: 22,
      label: "Quảng trường Đài phun nước",
      badge: "Tiện ích nội khu",
      desc: "Không gian sinh hoạt chung trước sảnh tòa nhà, nơi cư dân và các gia đình giao lưu mỗi buổi tối.",
      img: IMG_COURTYARD || IMG_EXTERIOR,
      ctaLabel: "Danh sách nhân khẩu",
      ctaUrl: MEMBERS_URL,
      subLabel: "Hộ gia đình",
      subUrl: HOUSEHOLDS_URL,
    },
    {
      id: "bridge",
      x: -46,
      y: 14,
      z: 54,
      label: "Cầu đá Ánh Trăng",
      badge: "Cảnh quan ven sông",
      desc: "Lối dạo bộ nối công viên nội khu BlueMoon qua khu phố ven sông và bến thuyền cảnh quan.",
      img: IMG_EXTERIOR || IMG_COURTYARD,
      ctaLabel: "Quản lý Hộ & Căn hộ",
      ctaUrl: HOUSEHOLDS_URL,
      subLabel: "Nhân khẩu",
      subUrl: MEMBERS_URL,
    },
  ];

  const PRESETS = {
    overview: { yaw: -0.62, pitch: 0.42, zoom: 0.98, panY: 0 },
    plaza: { yaw: -0.35, pitch: 0.36, zoom: 1.3, panY: -54 },
    tower: { yaw: -0.78, pitch: 0.3, zoom: 1.04, panY: 16 },
    rooftop: { yaw: -0.52, pitch: 0.46, zoom: 1.32, panY: 82 },
  };

  let activeLens = "debt"; // 'debt' | 'residents' | 'funds'
  let atmosphere = "night"; // 'night' | 'twilight'
  let explodeMode = true;
  let hoveredFloor = null;
  let hoveredHotspot = null;
  let hoveredZodiac = null;
  let selectedFloor = null;
  let selectedAptCode = null;
  let selectedHotspot = null;
  let autoSpin = false;
  let dragging = false;
  let movedDuringDrag = false;
  let lastPointer = { x: 0, y: 0 };
  let floorHitBoxes = [];
  let hotspotHitBoxes = [];
  let zodiacHitBoxes = [];
  let width = 800;
  let height = 590;

  const MIN_ZOOM = 0.92;
  const MAX_ZOOM = 1.42;
  const cam = {
    yaw: PRESETS.overview.yaw,
    pitch: PRESETS.overview.pitch,
    zoom: PRESETS.overview.zoom,
    panY: PRESETS.overview.panY,
    targetYaw: PRESETS.overview.yaw,
    targetPitch: PRESETS.overview.pitch,
    targetZoom: PRESETS.overview.zoom,
    targetPanY: PRESETS.overview.panY,
  };

  const STARS = Array.from({ length: 62 }, (_, i) => ({
    x: ((i * 73) % 97) / 100,
    y: ((i * 41) % 52) / 100,
    r: 0.7 + (i % 3) * 0.45,
    phase: i * 1.15,
  }));

  const METEORS = [
    { x: 0.8, y: 0.13, offset: 0.0 },
    { x: 0.46, y: 0.09, offset: 0.42 },
    { x: 0.92, y: 0.21, offset: 0.76 },
  ];

  // 12 Zodiac Constellations mapped across the celestial sky
  const ZODIAC_CONSTELLATIONS = [
    { id: "aries", sym: "♈", vi: "Bạch Dương", en: "Aries", cx: 0.29, cy: 0.10, stars: [[-16, -4], [-4, -2], [8, 2], [14, 9]], edges: [[0, 1], [1, 2], [2, 3]] },
    { id: "taurus", sym: "♉", vi: "Kim Ngưu", en: "Taurus", cx: 0.40, cy: 0.09, stars: [[-16, -10], [-4, -2], [6, 3], [-14, 8], [-2, 4], [15, 10]], edges: [[0, 1], [1, 2], [3, 4], [4, 2], [2, 5]] },
    { id: "gemini", sym: "♊", vi: "Song Tử", en: "Gemini", cx: 0.52, cy: 0.09, stars: [[-10, -12], [6, -12], [-8, 0], [8, 0], [-12, 12], [4, 12], [14, 10]], edges: [[0, 1], [0, 2], [2, 4], [1, 3], [3, 5], [3, 6], [2, 3]] },
    { id: "cancer", sym: "♋", vi: "Cự Giải", en: "Cancer", cx: 0.64, cy: 0.09, stars: [[0, -13], [0, -1], [-12, 10], [12, 9], [10, -8]], edges: [[0, 1], [1, 2], [1, 3], [1, 4]] },
    { id: "leo", sym: "♌", vi: "Sư Tử", en: "Leo", cx: 0.76, cy: 0.10, stars: [[-14, -10], [-7, -14], [-3, -6], [-10, 0], [-2, 6], [10, 2], [16, 10]], edges: [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 6], [4, 6]] },
    { id: "virgo", sym: "♍", vi: "Xử Nữ", en: "Virgo", cx: 0.89, cy: 0.11, stars: [[-14, -8], [-4, -2], [8, -10], [6, 2], [-6, 10], [15, 10]], edges: [[0, 1], [1, 2], [1, 3], [3, 2], [1, 4], [3, 5]] },
    { id: "libra", sym: "♎", vi: "Thiên Bình", en: "Libra", cx: 0.13, cy: 0.30, stars: [[0, -12], [-12, -2], [12, -2], [-8, 10], [8, 10]], edges: [[0, 1], [0, 2], [1, 2], [1, 3], [2, 4]] },
    { id: "scorpius", sym: "♏", vi: "Bọ Cạp", en: "Scorpius", cx: 0.25, cy: 0.33, stars: [[-14, -10], [-8, -6], [-12, 0], [-2, -2], [4, 4], [8, 11], [15, 11], [16, 4]], edges: [[0, 1], [2, 1], [1, 3], [3, 4], [4, 5], [5, 6], [6, 7]] },
    { id: "sagittarius", sym: "♐", vi: "Nhân Mã", en: "Sagittarius", cx: 0.38, cy: 0.24, stars: [[-12, -6], [0, -12], [10, -4], [-8, 6], [6, 8], [16, 2], [-16, 2]], edges: [[0, 1], [1, 2], [0, 3], [3, 4], [4, 2], [2, 5], [0, 6]] },
    { id: "capricornus", sym: "♑", vi: "Ma Kết", en: "Capricornus", cx: 0.72, cy: 0.24, stars: [[-15, -8], [-2, -2], [14, -10], [8, 4], [-4, 10], [-12, 2]], edges: [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 0]] },
    { id: "aquarius", sym: "♒", vi: "Bảo Bình", en: "Aquarius", cx: 0.84, cy: 0.27, stars: [[-14, -8], [-4, -10], [2, -2], [12, -6], [8, 8], [-6, 10]], edges: [[0, 1], [1, 2], [2, 3], [2, 4], [4, 5]] },
    { id: "pisces", sym: "♓", vi: "Song Ngư", en: "Pisces", cx: 0.92, cy: 0.36, stars: [[-14, -10], [-8, -2], [0, 10], [10, 0], [14, -8], [6, -10]], edges: [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 3]] },
  ];

  // Drifting stylized clouds in the sky
  const CLOUDS = [
    { x: 0.12, y: 0.14, scale: 1.05, speed: 0.000008, puffs: [[-26, 4, 18], [0, -4, 24], [28, 3, 19], [46, 7, 13]] },
    { x: 0.56, y: 0.10, scale: 0.92, speed: 0.000006, puffs: [[-24, 4, 16], [2, -5, 22], [26, 2, 17], [-42, 7, 12]] },
    { x: 0.84, y: 0.22, scale: 1.15, speed: 0.000007, puffs: [[-30, 5, 19], [-4, -4, 25], [24, 2, 20], [44, 6, 14]] },
    { x: 0.34, y: 0.26, scale: 0.78, speed: 0.000010, puffs: [[-20, 3, 14], [0, -3, 19], [20, 3, 15]] },
    { x: 0.72, y: 0.32, scale: 0.85, speed: 0.000009, puffs: [[-22, 4, 15], [4, -4, 20], [26, 4, 15]] },
  ];

  // Koi & goldfish swimming along the moonlit river
  const FISH = [
    { path: [[-188, 72], [-126, 60], [-78, 50]], speed: 0.00012, offset: 0.05, col: "#fb923c" },
    { path: [[-174, 84], [-104, 70], [-62, 60]], speed: 0.00009, offset: 0.48, col: "#facc15" },
    { path: [[-18, 74], [38, 96], [96, 114]], speed: 0.00011, offset: 0.22, col: "#f87171" },
    { path: [[12, 96], [68, 114], [130, 128]], speed: 0.00010, offset: 0.68, col: "#fef08a" },
    { path: [[82, 118], [148, 130], [202, 138]], speed: 0.00013, offset: 0.34, col: "#fb923c" },
    { path: [[112, 108], [166, 122], [206, 126]], speed: 0.00008, offset: 0.82, col: "#e0f2fe" },
  ];

  // Mini residents strictly on dry plaza, park paths, and bridge decks (never in the river!)
  const WALKERS = [
    { path: [[-10, 24], [48, 28], [108, 32]], y: 1.5, speed: 0.00008, offset: 0.1, shirt: "#f472b6", hair: "#312e81" },
    { path: [[124, 14], [156, 36], [134, 68]], y: 1.5, speed: 0.00009, offset: 0.35, shirt: "#60a5fa", hair: "#451a03" },
    { path: [[-148, -6], [-104, -10], [-68, -4]], y: 1.5, speed: 0.00008, offset: 0.62, shirt: "#fbbf24", hair: "#1e293b" },
    { path: [[-66, 52], [-26, 52]], y: 10.8, speed: 0.00012, offset: 0.8, shirt: "#a78bfa", hair: "#4c1d95" },
    { path: [[128, 96], [128, 138]], y: 7.2, speed: 0.00011, offset: 0.25, shirt: "#34d399", hair: "#1e293b" },
  ];

  // Cute dogs & cats strictly on dry plaza, garden deck, pier deck & south lawn
  const PETS = [
    { type: "dog", path: [[122, 50], [152, 70], [126, 72]], y: 1.2, speed: 0.00013, offset: 0.15, body: "#f59e0b", accent: "#fef3c7" },
    { type: "dog", path: [[10, 26], [62, 30], [92, 24]], y: 1.2, speed: 0.00011, offset: 0.58, body: "#f8fafc", accent: "#a16207" },
    { type: "cat", path: [[92, 16], [122, 18]], y: 1.2, speed: 0.00007, offset: 0.25, body: "#fb923c", accent: "#ffedd5" },
    { type: "cat", path: [[14, 86], [36, 94]], y: 5.2, speed: 0.00006, offset: 0.72, body: "#64748b", accent: "#f8fafc" },
    { type: "cat", path: [[152, 8], [182, 14]], y: 1.2, speed: 0.00008, offset: 0.44, body: "#fde68a", accent: "#d97706" },
    { type: "dog", path: [[-102, 114], [-66, 118]], y: 1.2, speed: 0.00010, offset: 0.88, body: "#d97706", accent: "#fffbeb" },
  ];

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

    const persp = 1350 / (1350 - camZ * 0.46);
    const scale = Math.min(width, height) * 0.00188 * cam.zoom * persp;
    return {
      x: width * 0.52 + rx * scale,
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

  function pointInPoly(px, py, pts) {
    let inside = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      const xi = pts[i].x, yi = pts[i].y, xj = pts[j].x, yj = pts[j].y;
      const intersect = (yi > py) !== (yj > py) && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-6) + xi;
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

  function drawFaceWindows(pts, cols, litCount, isPodium, accentStripe) {
    const bl = pts[0], br = pts[1], tr = pts[2], tl = pts[3];
    const lerp2 = (a, b, t) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
    const bilerp = (u, v) => lerp2(lerp2(bl, br, u), lerp2(tl, tr, u), v);

    const l1 = bilerp(0.02, 0.16), l2 = bilerp(0.98, 0.16);
    ctx.strokeStyle = "rgba(80, 56, 38, 0.45)";
    ctx.lineWidth = 0.9;
    ctx.beginPath();
    ctx.moveTo(l1.x, l1.y);
    ctx.lineTo(l2.x, l2.y);
    ctx.stroke();

    const count = isPodium ? 3 : cols;
    const activeWindows = isPodium ? count : Math.max(0, Math.min(count, Number(litCount) || 0));
    for (let i = 0; i < count; i++) {
      const u0 = 0.12 + i * (0.76 / count) + 0.02;
      const u1 = 0.12 + (i + 1) * (0.76 / count) - 0.035;
      const v0 = isPodium ? 0.12 : 0.25;
      const v1 = isPodium ? 0.82 : 0.78;
      const isWinLit = i < activeWindows;
      polyPath([bilerp(u0, v0), bilerp(u1, v0), bilerp(u1, v1), bilerp(u0, v1)]);
      ctx.fillStyle = isPodium ? "#fde68a" : isWinLit ? "#fde68a" : "#22304d";
      ctx.fill();
      if (isWinLit && !isPodium) {
        ctx.strokeStyle = "rgba(255, 251, 235, 0.55)";
        ctx.lineWidth = 0.5;
        ctx.stroke();
      }
    }

    if (accentStripe) {
      polyPath([bilerp(0, 0), bilerp(0.075, 0), bilerp(0.075, 1), bilerp(0, 1)]);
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
      top: roofCol,
      front: wallCol,
      back: "#cfc2ad",
      right: "#cbbda7",
      left: "#d9ccb6",
      stroke: "rgba(42,32,24,0.22)",
    });
    const hx = sx * 0.56, hz = sz * 0.56, rBase = sy, rPeak = sy + 13;
    const p0 = project(cx - hx, rBase, cz - hz);
    const p1 = project(cx + hx, rBase, cz - hz);
    const p2 = project(cx + hx, rBase, cz + hz);
    const p3 = project(cx - hx, rBase, cz + hz);
    const ridgeL = project(cx - hx, rPeak, cz);
    const ridgeR = project(cx + hx, rPeak, cz);
    const sh = [
      project(cx - sx * 0.6, 0.8, cz - sz * 0.6),
      project(cx + sx * 0.65, 0.8, cz - sz * 0.6),
      project(cx + sx * 0.65, 0.8, cz + sz * 0.65),
      project(cx - sx * 0.6, 0.8, cz + sz * 0.65),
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
          if (f.side !== "top") drawFaceWindows(f.pts, 2, 2, false, null);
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

  function drawTree3D(tx, tz, sc) {
    const base = project(tx, 0, tz);
    const top = project(tx, 15 * sc, tz);
    const canopy = project(tx, 23 * sc, tz);
    const r = 13 * sc * cam.zoom * (Math.min(width, height) / 760);
    return {
      depth: base.depth,
      draw: () => {
        ctx.fillStyle = "rgba(15, 32, 22, 0.28)";
        ctx.beginPath();
        ctx.ellipse(base.x, base.y + 1, r * 0.85, r * 0.42, 0, 0, Math.PI * 2);
        ctx.fill();

        ctx.strokeStyle = "#714d34";
        ctx.lineWidth = Math.max(2, r * 0.24);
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

  function drawLamp3D(lx, lz) {
    const base = project(lx, 0, lz);
    const top = project(lx, 17, lz);
    const r = 3.1 * cam.zoom * (Math.min(width, height) / 760);
    return {
      depth: base.depth,
      draw: () => {
        ctx.strokeStyle = "#334155";
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(base.x, base.y);
        ctx.lineTo(top.x, top.y);
        ctx.stroke();

        const halo = ctx.createRadialGradient(top.x, top.y, 0.5, top.x, top.y, r * 5);
        halo.addColorStop(0, "rgba(254, 240, 138, 0.95)");
        halo.addColorStop(0.45, "rgba(253, 224, 71, 0.30)");
        halo.addColorStop(1, "rgba(253, 224, 71, 0)");
        ctx.fillStyle = halo;
        ctx.beginPath();
        ctx.arc(top.x, top.y, r * 5, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle = "#fffbeb";
        ctx.beginPath();
        ctx.arc(top.x, top.y, Math.max(1.8, r * 0.8), 0, Math.PI * 2);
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

  function drawFountain3D(fx, fz, t) {
    const p = project(fx, 1.5, fz);
    const s = 14 * cam.zoom * (Math.min(width, height) / 760);
    return {
      depth: p.depth,
      draw: () => {
        ctx.fillStyle = "#cbd5e1";
        ctx.beginPath();
        ctx.ellipse(p.x, p.y, s, s * 0.52, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "#38bdf8";
        ctx.beginPath();
        ctx.ellipse(p.x, p.y - 1, s * 0.78, s * 0.38, 0, 0, Math.PI * 2);
        ctx.fill();
        const jetH = (10 + Math.sin(t * 0.008) * 2.5) * cam.zoom;
        ctx.strokeStyle = "rgba(224, 242, 254, 0.9)";
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.moveTo(p.x, p.y - 2);
        ctx.lineTo(p.x, p.y - jetH);
        ctx.stroke();
        ctx.fillStyle = "rgba(255, 255, 255, 0.85)";
        ctx.beginPath();
        ctx.arc(p.x, p.y - jetH, 2.5 * cam.zoom, 0, Math.PI * 2);
        ctx.fill();
      },
    };
  }

  function drawWalker3D(w, t) {
    const segs = w.path.length - 1;
    const raw = (t * w.speed + w.offset) % 2;
    const ping = raw > 1 ? 2 - raw : raw;
    const idx = Math.min(segs - 1, Math.floor(ping * segs));
    const localT = ping * segs - idx;
    const a = w.path[idx], b = w.path[idx + 1];
    const wx = a[0] + (b[0] - a[0]) * localT;
    const wz = a[1] + (b[1] - a[1]) * localT;
    const baseY = w.y || 1.5;
    const bob = Math.abs(Math.sin(t * 0.012 + w.offset * 10)) * 1.3;
    const p = project(wx, baseY + bob, wz);
    const s = 4.2 * cam.zoom * (Math.min(width, height) / 760);
    return {
      depth: p.depth,
      draw: () => {
        ctx.fillStyle = "rgba(15, 23, 42, 0.28)";
        ctx.beginPath();
        ctx.ellipse(p.x, p.y + s * 1.15, s * 0.72, s * 0.32, 0, 0, Math.PI * 2);
        ctx.fill();
        // Tiny legs
        ctx.strokeStyle = "#334155";
        ctx.lineWidth = Math.max(1.2, s * 0.26);
        const stride = Math.sin(t * 0.012 + w.offset * 10) * s * 0.35;
        ctx.beginPath();
        ctx.moveTo(p.x - s * 0.2, p.y + s * 0.45);
        ctx.lineTo(p.x - s * 0.2 + stride, p.y + s * 1.05);
        ctx.moveTo(p.x + s * 0.2, p.y + s * 0.45);
        ctx.lineTo(p.x + s * 0.2 - stride, p.y + s * 1.05);
        ctx.stroke();
        // Torso
        ctx.fillStyle = w.shirt;
        ctx.beginPath();
        ctx.arc(p.x, p.y, s * 0.72, 0, Math.PI * 2);
        ctx.fill();
        // Head + hair cap
        ctx.fillStyle = "#fde68a";
        ctx.beginPath();
        ctx.arc(p.x, p.y - s * 0.92, s * 0.62, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = w.hair || "#1e293b";
        ctx.beginPath();
        ctx.arc(p.x, p.y - s * 1.05, s * 0.62, Math.PI * 1.05, Math.PI * 1.95);
        ctx.fill();
      },
    };
  }

  function drawPet3D(pet, t) {
    const segs = pet.path.length - 1;
    const raw = (t * pet.speed + pet.offset) % 2;
    const forward = raw <= 1;
    const ping = forward ? raw : 2 - raw;
    const idx = Math.min(segs - 1, Math.floor(ping * segs));
    const localT = ping * segs - idx;
    const a = pet.path[idx], b = pet.path[idx + 1];
    const px = a[0] + (b[0] - a[0]) * localT;
    const pz = a[1] + (b[1] - a[1]) * localT;
    const baseY = pet.y || 1.2;
    const hop = pet.type === "dog" ? Math.abs(Math.sin(t * 0.015 + pet.offset * 12)) * 1.4 : Math.abs(Math.sin(t * 0.008 + pet.offset * 10)) * 0.55;
    const p = project(px, baseY + hop, pz);
    const pAhead = project(px + (forward ? 4 : -4), baseY + hop, pz);
    const dir = pAhead.x >= p.x ? 1 : -1;
    const s = 3.5 * cam.zoom * (Math.min(width, height) / 760);
    const wag = Math.sin(t * (pet.type === "dog" ? 0.022 : 0.009) + pet.offset * 15) * 0.55;

    return {
      depth: p.depth,
      draw: () => {
        ctx.save();
        ctx.translate(p.x, p.y);
        // Shadow
        ctx.fillStyle = "rgba(15, 23, 42, 0.25)";
        ctx.beginPath();
        ctx.ellipse(0, s * 0.85, s * 1.05, s * 0.42, 0, 0, Math.PI * 2);
        ctx.fill();

        // Tail
        ctx.strokeStyle = pet.body;
        ctx.lineWidth = Math.max(1.2, s * 0.34);
        ctx.lineCap = "round";
        ctx.beginPath();
        ctx.moveTo(-dir * s * 0.78, 0);
        if (pet.type === "cat") {
          ctx.quadraticCurveTo(-dir * s * 1.35, -s * 0.9, -dir * (s * 1.0 + wag * s * 0.5), -s * 1.45);
        } else {
          ctx.lineTo(-dir * s * 1.35, -s * (0.65 + wag * 0.5));
        }
        ctx.stroke();

        // Body
        ctx.fillStyle = pet.body;
        ctx.beginPath();
        ctx.ellipse(0, 0.2 * s, s * 0.92, s * 0.56, 0, 0, Math.PI * 2);
        ctx.fill();

        // Chest accent
        ctx.fillStyle = pet.accent;
        ctx.beginPath();
        ctx.ellipse(dir * s * 0.45, 0.3 * s, s * 0.36, s * 0.3, 0, 0, Math.PI * 2);
        ctx.fill();

        // Head
        const hx = dir * s * 0.78, hy = -s * 0.45;
        ctx.fillStyle = pet.body;
        ctx.beginPath();
        ctx.arc(hx, hy, s * 0.58, 0, Math.PI * 2);
        ctx.fill();

        // Ears (pointy triangles for cats & Shiba dogs)
        ctx.fillStyle = pet.type === "dog" ? pet.accent : pet.body;
        ctx.beginPath();
        ctx.moveTo(hx - dir * s * 0.28, hy - s * 0.35);
        ctx.lineTo(hx - dir * s * 0.48, hy - s * 1.05);
        ctx.lineTo(hx + dir * s * 0.05, hy - s * 0.5);
        ctx.closePath();
        ctx.fill();

        ctx.beginPath();
        ctx.moveTo(hx + dir * s * 0.12, hy - s * 0.45);
        ctx.lineTo(hx + dir * s * 0.38, hy - s * 1.05);
        ctx.lineTo(hx + dir * s * 0.45, hy - s * 0.35);
        ctx.closePath();
        ctx.fill();

        // Tiny nose dot
        ctx.fillStyle = "#1e293b";
        ctx.beginPath();
        ctx.arc(hx + dir * s * 0.46, hy + s * 0.04, Math.max(0.9, s * 0.14), 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      },
    };
  }

  function drawDetailedMoon(moonX, moonY) {
    const r = 24;
    // Outer atmospheric glow
    const moonGlow = ctx.createRadialGradient(moonX, moonY, r * 0.5, moonX, moonY, r * 4.2);
    moonGlow.addColorStop(0, atmosphere === "night" ? "rgba(224,242,254,0.48)" : "rgba(254,243,199,0.52)");
    moonGlow.addColorStop(0.45, atmosphere === "night" ? "rgba(165,180,252,0.16)" : "rgba(253,186,116,0.18)");
    moonGlow.addColorStop(1, "rgba(224,242,254,0)");
    ctx.fillStyle = moonGlow;
    ctx.beginPath();
    ctx.arc(moonX, moonY, r * 4.2, 0, Math.PI * 2);
    ctx.fill();

    // Subtle moonlight ring
    ctx.strokeStyle = atmosphere === "night" ? "rgba(224,242,254,0.16)" : "rgba(254,243,199,0.18)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(moonX, moonY, r * 1.55, 0, Math.PI * 2);
    ctx.stroke();

    // Clipped lunar surface with gradient shading & craters
    ctx.save();
    ctx.beginPath();
    ctx.arc(moonX, moonY, r, 0, Math.PI * 2);
    ctx.clip();

    const discGrad = ctx.createRadialGradient(moonX - r * 0.35, moonY - r * 0.35, r * 0.15, moonX, moonY, r * 1.15);
    if (atmosphere === "night") {
      discGrad.addColorStop(0, "#ffffff");
      discGrad.addColorStop(0.55, "#e0f2fe");
      discGrad.addColorStop(1, "#a5b4fc");
    } else {
      discGrad.addColorStop(0, "#fffbeb");
      discGrad.addColorStop(0.6, "#fde68a");
      discGrad.addColorStop(1, "#f59e0b");
    }
    ctx.fillStyle = discGrad;
    ctx.fillRect(moonX - r, moonY - r, r * 2, r * 2);

    // Lunar maria & subtle craters
    const craters = [
      [-7, -5, 6.2, 0.16],
      [6, -7, 4.4, 0.14],
      [9, 4, 5.5, 0.17],
      [-2, 8, 4.8, 0.14],
      [-11, 6, 3.2, 0.13],
      [2, -1, 2.7, 0.12],
      [12, -2, 2.4, 0.12],
    ];
    for (const [cx, cy, cr, alpha] of craters) {
      ctx.fillStyle = atmosphere === "night" ? "rgba(99, 102, 241, " + alpha + ")" : "rgba(180, 83, 9, " + alpha + ")";
      ctx.beginPath();
      ctx.arc(moonX + cx, moonY + cy, cr, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "rgba(255, 255, 255, 0.25)";
      ctx.lineWidth = 0.6;
      ctx.beginPath();
      ctx.arc(moonX + cx - 0.5, moonY + cy - 0.5, cr * 0.85, Math.PI * 0.85, Math.PI * 1.75);
      ctx.stroke();
    }

    // Subtle crescent shadow on bottom-right edge for 3D depth
    ctx.fillStyle = atmosphere === "night" ? "rgba(30, 41, 82, 0.14)" : "rgba(124, 45, 18, 0.12)";
    ctx.beginPath();
    ctx.arc(moonX + 11, moonY + 10, r * 0.95, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    // Crisp rim highlight
    ctx.strokeStyle = "rgba(255, 255, 255, 0.65)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(moonX, moonY, r, Math.PI * 0.9, Math.PI * 1.85);
    ctx.stroke();
  }

  function drawSkyClouds(t) {
    for (const cl of CLOUDS) {
      const cx = (((cl.x + t * cl.speed) % 1.32) - 0.16) * width;
      const cy = cl.y * height;
      const sc = cl.scale * (Math.min(width, height) / 600);
      ctx.save();
      ctx.fillStyle = atmosphere === "night" ? "rgba(199, 210, 254, 0.11)" : "rgba(254, 215, 170, 0.16)";
      for (const [ox, oy, rad] of cl.puffs) {
        ctx.beginPath();
        ctx.arc(cx + ox * sc, cy + oy * sc, rad * sc, 0, Math.PI * 2);
        ctx.fill();
      }
      // Subtle moonlit top highlight
      ctx.fillStyle = atmosphere === "night" ? "rgba(224, 242, 254, 0.08)" : "rgba(255, 247, 237, 0.12)";
      for (const [ox, oy, rad] of cl.puffs) {
        ctx.beginPath();
        ctx.arc(cx + ox * sc, cy + (oy - 3) * sc, rad * sc * 0.72, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }
  }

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

  function drawZodiacConstellations(t) {
    zodiacHitBoxes = [];
    const sc = Math.max(0.72, Math.min(1.18, width / 880));
    const parallaxX = (cam.yaw - PRESETS.overview.yaw) * 18;

    for (let idx = 0; idx < ZODIAC_CONSTELLATIONS.length; idx++) {
      const z = ZODIAC_CONSTELLATIONS[idx];
      const cx = z.cx * width + parallaxX;
      const cy = z.cy * height;
      const isCurrent = z.id === ACTIVE_ZODIAC_ID;
      const isHov = hoveredZodiac === z.id;
      const isGlow = isCurrent || isHov;
      const baseAlpha = atmosphere === "night" ? 1 : 0.65;
      const pulse = 0.78 + 0.22 * Math.sin(t * 0.0032);

      ctx.save();
      // Subtle celestial aura behind the current month's zodiac sign
      if (isCurrent) {
        const auraR = 24 * sc;
        const aura = ctx.createRadialGradient(cx, cy, 2, cx, cy, auraR);
        aura.addColorStop(0, "rgba(254, 240, 138, " + (0.09 * pulse).toFixed(2) + ")");
        aura.addColorStop(0.6, "rgba(165, 180, 252, " + (0.05 * pulse).toFixed(2) + ")");
        aura.addColorStop(1, "rgba(165, 180, 252, 0)");
        ctx.fillStyle = aura;
        ctx.beginPath();
        ctx.arc(cx, cy, auraR, 0, Math.PI * 2);
        ctx.fill();
      }

      // Constellation connecting lines
      ctx.strokeStyle = isGlow
        ? "rgba(254, 240, 138, " + (isCurrent ? 0.42 * pulse : 0.48).toFixed(2) + ")"
        : "rgba(199, 210, 254, " + (0.12 * baseAlpha).toFixed(2) + ")";
      ctx.lineWidth = isGlow ? 1.0 : 0.7;
      ctx.beginPath();
      for (const [a, b] of z.edges) {
        const sa = z.stars[a], sb = z.stars[b];
        ctx.moveTo(cx + sa[0] * sc, cy + sa[1] * sc);
        ctx.lineTo(cx + sb[0] * sc, cy + sb[1] * sc);
      }
      ctx.stroke();

      // Constellation stars with gentle twinkle
      for (let sIdx = 0; sIdx < z.stars.length; sIdx++) {
        const [ox, oy] = z.stars[sIdx];
        const sx = cx + ox * sc;
        const sy = cy + oy * sc;
        const tw = 0.7 + 0.3 * Math.sin(t * 0.0028 + idx * 1.3 + sIdx * 0.9);
        const r = (isCurrent ? 1.65 : isHov ? 1.6 : 1.1) * sc;

        if (isGlow) {
          const halo = ctx.createRadialGradient(sx, sy, 0.2, sx, sy, r * 2.8);
          halo.addColorStop(0, "rgba(254, 240, 138, " + (0.42 * tw).toFixed(2) + ")");
          halo.addColorStop(1, "rgba(199, 210, 254, 0)");
          ctx.fillStyle = halo;
          ctx.beginPath();
          ctx.arc(sx, sy, r * 2.8, 0, Math.PI * 2);
          ctx.fill();
        }

        ctx.fillStyle = isGlow
          ? "rgba(255, 251, 235, " + (0.85 * tw).toFixed(2) + ")"
          : "rgba(226, 232, 255, " + (0.48 * baseAlpha * tw).toFixed(2) + ")";
        ctx.beginPath();
        ctx.arc(sx, sy, r, 0, Math.PI * 2);
        ctx.fill();

        if (isCurrent && sIdx === 0) {
          const fLen = 4.2 * sc * pulse;
          ctx.strokeStyle = "rgba(255, 251, 235, 0.55)";
          ctx.lineWidth = 0.75;
          ctx.beginPath();
          ctx.moveTo(sx - fLen, sy); ctx.lineTo(sx + fLen, sy);
          ctx.moveTo(sx, sy - fLen); ctx.lineTo(sx, sy + fLen);
          ctx.stroke();
        }
      }
      ctx.restore();

      zodiacHitBoxes.push({ id: z.id, x: cx, y: cy, r: 22 * sc, z: z, isCurrent: isCurrent });
    }
  }

  function drawFishInRiver(t) {
    for (const f of FISH) {
      const segs = f.path.length - 1;
      const raw = (t * f.speed + f.offset) % 2;
      const forward = raw <= 1;
      const ping = forward ? raw : 2 - raw;
      const idx = Math.min(segs - 1, Math.floor(ping * segs));
      const localT = ping * segs - idx;
      const a = f.path[idx], b = f.path[idx + 1];
      const fx = a[0] + (b[0] - a[0]) * localT;
      const fz = a[1] + (b[1] - a[1]) * localT + Math.sin(t * 0.004 + f.offset * 10) * 2.2;
      const p = project(fx, 0.95, fz);
      const nx = forward ? b[0] - a[0] : a[0] - b[0];
      const nz = forward ? b[1] - a[1] : a[1] - b[1];
      const pNext = project(fx + nx * 0.08, 0.95, fz + nz * 0.08);
      const ang = Math.atan2(pNext.y - p.y, pNext.x - p.x);
      const s = 3.8 * cam.zoom * (Math.min(width, height) / 760);
      const wag = Math.sin(t * 0.016 + f.offset * 18) * 0.35;

      ctx.save();
      ctx.translate(p.x, p.y);
      // Soft water ripple around fish
      const rip = 1 + ((t * 0.001 + f.offset * 5) % 1) * 1.4;
      ctx.strokeStyle = "rgba(224, 242, 254, " + Math.max(0, 0.36 - rip * 0.14).toFixed(2) + ")";
      ctx.lineWidth = 0.8;
      ctx.beginPath();
      ctx.ellipse(0, 0, s * 1.2 * rip, s * 0.55 * rip, 0, 0, Math.PI * 2);
      ctx.stroke();

      ctx.rotate(ang);
      // Fish body
      ctx.fillStyle = f.col;
      ctx.beginPath();
      ctx.ellipse(0, 0, s * 1.05, s * 0.42, 0, 0, Math.PI * 2);
      ctx.fill();
      // Wiggling tail fin
      ctx.beginPath();
      ctx.moveTo(-s * 0.85, 0);
      ctx.lineTo(-s * 1.65, -s * (0.48 + wag));
      ctx.lineTo(-s * 1.65, s * (0.48 - wag));
      ctx.closePath();
      ctx.fill();
      ctx.restore();
    }
  }

  function renderFrame(t) {
    if (autoSpin && !dragging) cam.targetYaw += 0.0024;
    cam.yaw += (cam.targetYaw - cam.yaw) * 0.11;
    cam.pitch += (cam.targetPitch - cam.pitch) * 0.11;
    cam.zoom += (cam.targetZoom - cam.zoom) * 0.11;
    cam.panY += (cam.targetPanY - cam.panY) * 0.11;

    // 1. Sky Backdrop (Night Moon vs Twilight Dusk)
    const sky = ctx.createLinearGradient(0, 0, 0, height);
    if (atmosphere === "night") {
      sky.addColorStop(0, "#081028");
      sky.addColorStop(0.55, "#152658");
      sky.addColorStop(1, "#0c1532");
    } else {
      sky.addColorStop(0, "#1c1f4a");
      sky.addColorStop(0.52, "#433878");
      sky.addColorStop(1, "#7c4f6d");
    }
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, width, height);

    for (const s of STARS) {
      const alpha = (atmosphere === "night" ? 0.35 : 0.18) + 0.52 * (0.5 + 0.5 * Math.sin(t * 0.002 + s.phase));
      ctx.fillStyle = "rgba(255, 250, 230, " + alpha.toFixed(2) + ")";
      ctx.beginPath();
      ctx.arc(s.x * width, s.y * height, s.r, 0, Math.PI * 2);
      ctx.fill();
    }

    drawZodiacConstellations(t);
    drawDetailedMoon(width * 0.18, height * 0.17);
    drawSkyClouds(t);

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

    // 2. LAYER 0: Expanded Island Tabletop (460 x 30 x 360)
    const baseFaces = buildBoxFaces(0, -15, 0, 460, 30, 360, {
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
        // Stone embankment
        polyPath([
          project(-226, 0.4, 24), project(-56, 0.4, 2), project(44, 0.4, 48),
          project(226, 0.4, 96), project(226, 0.4, 168), project(10, 0.4, 146),
          project(-68, 0.4, 92), project(-226, 0.4, 118),
        ]);
        ctx.fillStyle = "#c9c1b2";
        ctx.fill();

        // Moonlit River
        const river = [
          project(-226, 0.7, 36), project(-56, 0.7, 14), project(38, 0.7, 60),
          project(226, 0.7, 108), project(226, 0.7, 154), project(16, 0.7, 134),
          project(-64, 0.7, 78), project(-226, 0.7, 104),
        ];
        polyPath(river);
        const rg = ctx.createLinearGradient(river[0].x, river[0].y, river[3].x, river[3].y);
        rg.addColorStop(0, "#244f80");
        rg.addColorStop(0.5, "#4684bc");
        rg.addColorStop(0.8, "#599cd6");
        rg.addColorStop(1, "#224a75");
        ctx.fillStyle = rg;
        ctx.fill();

        // Water moonlight shimmer
        for (let i = 0; i < 11; i++) {
          const rx = -170 + i * 38 + Math.sin(t * 0.0022 + i) * 5;
          const rz = 60 + i * 8.5;
          const p1 = project(rx - 9, 1.0, rz), p2 = project(rx + 10, 1.0, rz);
          ctx.strokeStyle = "rgba(224, 242, 254, 0.65)";
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.moveTo(p1.x, p1.y);
          ctx.lineTo(p2.x, p2.y);
          ctx.stroke();
        }

        // Fish swimming in the river beneath bridges & boats
        drawFishInRiver(t);

        // Floating lily pads & lotus blooms along calm river edges
        const lilies = [
          [-152, 42, true], [-144, 46, false], [-98, 28, true],
          [76, 86, true], [86, 92, false], [174, 114, true], [184, 118, false],
        ];
        for (const [lx, lz, hasBloom] of lilies) {
          const lp = project(lx, 0.9, lz);
          const lr = 3.8 * cam.zoom * (Math.min(width, height) / 760);
          ctx.fillStyle = "#2f855a";
          ctx.beginPath();
          ctx.ellipse(lp.x, lp.y, lr, lr * 0.52, 0, 0.25, Math.PI * 1.9);
          ctx.fill();
          if (hasBloom) {
            ctx.fillStyle = "#fbcfe8";
            ctx.beginPath();
            ctx.arc(lp.x, lp.y - lr * 0.2, lr * 0.36, 0, Math.PI * 2);
            ctx.fill();
          }
        }

        // Bridge water shadows
        polyPath([
          project(-74, 0.85, 38), project(-18, 0.85, 38),
          project(-18, 0.85, 66), project(-74, 0.85, 66),
        ]);
        ctx.fillStyle = "rgba(15, 23, 42, 0.34)";
        ctx.fill();

        polyPath([
          project(116, 0.85, 92), project(140, 0.85, 92),
          project(140, 0.85, 142), project(116, 0.85, 142),
        ]);
        ctx.fillStyle = "rgba(15, 23, 42, 0.28)";
        ctx.fill();

        // Courtyard Plaza + Decorative Paving Border
        polyPath([
          project(-14, 0.6, -94), project(136, 0.6, -94),
          project(136, 0.6, 42), project(-14, 0.6, 42),
        ]);
        ctx.fillStyle = "#d3cbc0";
        ctx.fill();
        ctx.strokeStyle = "rgba(110, 98, 82, 0.32)";
        ctx.lineWidth = 1;
        ctx.stroke();

        // Stepping Stones Path from West Cottages to Plaza & Bridge
        const stones = [
          [-142, -6], [-126, -8], [-110, -10], [-94, -8], [-78, -4], [-62, 2], [-46, 12], [-28, 16],
        ];
        for (const [sx, sz] of stones) {
          const sp = project(sx, 0.8, sz);
          const sr = 4.2 * cam.zoom * (Math.min(width, height) / 760);
          ctx.fillStyle = "#e2dbd0";
          ctx.beginPath();
          ctx.ellipse(sp.x, sp.y, sr, sr * 0.55, 0, 0, Math.PI * 2);
          ctx.fill();
        }

        // Playground Sand
        polyPath([
          project(142, 0.6, -32), project(202, 0.6, -32),
          project(202, 0.6, 26), project(142, 0.6, 26),
        ]);
        ctx.fillStyle = "#dfc89f";
        ctx.fill();

        // Community Garden Deck
        polyPath([
          project(116, 0.6, 44), project(182, 0.6, 44),
          project(182, 0.6, 86), project(116, 0.6, 86),
        ]);
        ctx.fillStyle = "#b08968";
        ctx.fill();

        // Colorful Flower Beds around Plaza, Fountain & Garden
        const flowerBeds = [
          [-8, 36, "#f9a8d4"], [4, 38, "#fde68a"], [16, 37, "#ffffff"], [28, 38, "#c4b5fd"],
          [88, 38, "#fde68a"], [98, 39, "#f9a8d4"], [126, 36, "#ffffff"], [136, 34, "#fde68a"],
          [110, 56, "#f9a8d4"], [112, 66, "#fde68a"], [186, 52, "#c4b5fd"], [188, 64, "#fde68a"],
          [-118, 118, "#f9a8d4"], [-104, 124, "#fde68a"], [-84, 122, "#ffffff"],
          [-40, -96, "#fde68a"], [22, -104, "#f9a8d4"], [104, -102, "#ffffff"],
        ];
        for (const [fx, fz, fc] of flowerBeds) {
          const fp = project(fx, 1.2, fz);
          const fr = 2.1 * cam.zoom * (Math.min(width, height) / 760);
          ctx.fillStyle = "#2f855a";
          ctx.beginPath();
          ctx.arc(fp.x, fp.y + 1, fr * 1.45, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = fc;
          ctx.beginPath();
          ctx.arc(fp.x, fp.y - 0.5, fr, 0, Math.PI * 2);
          ctx.fill();
        }

        // Tower Ground Shadow
        polyPath([
          project(2, 0.8, -64), project(100, 0.8, -64),
          project(100, 0.8, 16), project(2, 0.8, 16),
        ]);
        ctx.fillStyle = "rgba(15, 23, 42, 0.24)";
        ctx.fill();
      }
    }

    // 3. LAYER 1: 3D Props, Walkers, Booth, Fountain, Bridge & 30-Story Tower
    const objects = [];
    floorHitBoxes = [];
    hotspotHitBoxes = [];

    // Arched Stone Bridge (stepped arch deck + stone piers + twin railings)
    objects.push(makeCuboidDrawable(-68, 3.5, 52, 16, 7, 26, {
      top: "#d8d1c4", front: "#9d9689", back: "#8a8376", right: "#878073", left: "#958e81", stroke: "rgba(50,45,40,0.28)",
    }));
    objects.push(makeCuboidDrawable(-24, 3.5, 52, 16, 7, 26, {
      top: "#d8d1c4", front: "#9d9689", back: "#8a8376", right: "#878073", left: "#958e81", stroke: "rgba(50,45,40,0.28)",
    }));
    objects.push(makeCuboidDrawable(-46, 8.2, 52, 34, 4.6, 26, {
      top: "#e6e0d4", front: "#b3aca0", back: "#9b9488", right: "#948d81", left: "#a49d91", stroke: "rgba(50,45,40,0.28)",
    }));
    objects.push(makeCuboidDrawable(-46, 12.2, 64, 58, 3.8, 3, {
      top: "#ece7dd", front: "#bab3a6", right: "#9b9487", stroke: "rgba(50,45,40,0.2)",
    }));
    objects.push(makeCuboidDrawable(-46, 12.2, 40, 58, 3.8, 3, {
      top: "#ece7dd", front: "#bab3a6", right: "#9b9487", stroke: "rgba(50,45,40,0.2)",
    }));

    // Secondary Wooden Footbridge across the Eastern River Bend
    objects.push(makeCuboidDrawable(128, 5.2, 117, 22, 3.6, 52, {
      top: "#b6875c", front: "#855e3d", back: "#735034", right: "#6d4b30", left: "#7d5738", stroke: "rgba(40,24,12,0.28)",
    }));
    objects.push(makeCuboidDrawable(118, 9, 117, 2.5, 4, 52, {
      top: "#caa077", front: "#966d4a", right: "#7e5a3b", stroke: "rgba(40,24,12,0.22)",
    }));
    objects.push(makeCuboidDrawable(138, 9, 117, 2.5, 4, 52, {
      top: "#caa077", front: "#966d4a", right: "#7e5a3b", stroke: "rgba(40,24,12,0.22)",
    }));

    // Wooden Boat Pier + 2 Boats
    objects.push(makeCuboidDrawable(26, 3, 92, 42, 4, 24, {
      top: "#a57a55", front: "#755237", right: "#5e402a", stroke: "rgba(35,20,10,0.25)",
    }));
    objects.push(drawBoat3D(64, 108, t, 0));
    objects.push(drawBoat3D(-10, 96, t, 1));

    // Community Fund Booth ("Quầy Quỹ Cư Dân") + Picnic Table
    objects.push(makeCuboidDrawable(146, 7, 62, 26, 14, 18, {
      top: "#8c5d3c", front: "#d9b99b", right: "#c49f7e", stroke: "rgba(50,30,15,0.28)",
    }));
    objects.push(makeCuboidDrawable(146, 15.5, 62, 30, 3, 22, {
      top: "#7c4d3e", front: "#5e382c", right: "#4e2d22", stroke: "rgba(254,240,138,0.4)",
    }));
    objects.push(makeCuboidDrawable(168, 3.2, 68, 16, 4.5, 10, {
      top: "#a47148", front: "#7f5539", right: "#6f4518", stroke: "rgba(40,22,10,0.25)",
    }));

    // Courtyard Fountain + 2 Park Benches facing the plaza
    objects.push(drawFountain3D(108, 22, t));
    objects.push(makeCuboidDrawable(86, 2.8, 36, 16, 4.5, 6, {
      top: "#9a6b47", front: "#754e32", right: "#5e3d26", stroke: "rgba(40,25,10,0.25)",
    }));
    objects.push(makeCuboidDrawable(14, 2.8, 34, 16, 4.5, 6, {
      top: "#9a6b47", front: "#754e32", right: "#5e3d26", stroke: "rgba(40,25,10,0.25)",
    }));

    // Playground Slide, Seesaw & Bench
    objects.push(makeCuboidDrawable(170, 9, -4, 18, 18, 16, {
      top: "#b45309", front: "#d97706", right: "#92400e", stroke: "rgba(50,25,10,0.25)",
    }));
    objects.push(makeCuboidDrawable(172, 2.5, 16, 20, 3, 5, {
      top: "#f43f5e", front: "#e11d48", right: "#be123c", stroke: "rgba(50,15,25,0.22)",
    }));
    objects.push(makeCuboidDrawable(160, 3, 36, 18, 5, 7, {
      top: "#9a6b47", front: "#754e32", right: "#5e3d26", stroke: "rgba(40,25,10,0.25)",
    }));

    // Neighborhood Cottages + Gentle Chimney Smoke
    objects.push(makeCottageDrawable(-158, -98, 40, 26, 32, "#ede2ce", "#7c4d3e"));
    objects.push(makeCottageDrawable(-100, -118, 36, 32, 30, "#e6dac5", "#5c4d6e"));
    objects.push(makeCottageDrawable(-172, -30, 34, 24, 28, "#f0e6d4", "#8b5a42"));
    objects.push(makeCottageDrawable(-138, 134, 36, 24, 28, "#eae0cc", "#6d4c3d"));
    objects.push(makeCottageDrawable(188, -104, 36, 26, 30, "#ede2ce", "#5c4d6e"));

    [[-152, 40, -96], [192, 40, -102]].forEach(([sx, sy, sz], sIdx) => {
      const sp = project(sx, sy, sz);
      objects.push({
        depth: sp.depth,
        draw: () => {
          for (let k = 0; k < 3; k++) {
            const prog = (t * 0.00045 + k * 0.33 + sIdx * 0.5) % 1;
            const pt = project(sx + Math.sin(prog * 4) * 3, sy + prog * 18, sz);
            ctx.fillStyle = "rgba(226, 232, 240, " + ((1 - prog) * 0.35).toFixed(2) + ")";
            ctx.beginPath();
            ctx.arc(pt.x, pt.y, (2.2 + prog * 4.5) * cam.zoom, 0, Math.PI * 2);
            ctx.fill();
          }
        },
      });
    });

    // Trees & Bridge/Park Lamps
    [
      [154, -76, 1.15], [194, -30, 1.0], [198, 56, 1.05], [122, 74, 0.85],
      [-84, -44, 1.0], [-196, 16, 1.05], [-66, 132, 0.95], [76, -132, 1.1], [8, -124, 0.95],
      [-186, -124, 0.92], [202, 12, 0.82],
    ].forEach(([tx, tz, sc]) => objects.push(drawTree3D(tx, tz, sc)));

    [
      [0, 36], [104, 38], [134, 8], [-22, 18], [-74, 62], [-18, 58], [132, 62],
      [-72, 40], [-20, 40], [44, 82],
    ].forEach(([lx, lz]) => objects.push(drawLamp3D(lx, lz)));

    // Strolling Mini Residents & Cute Dogs/Cats
    WALKERS.forEach((w) => objects.push(drawWalker3D(w, t)));
    PETS.forEach((pet) => objects.push(drawPet3D(pet, t)));

    // 30-Story BlueMoon Tower with Exploded Floor Slice & Drawer Pull-out
    const towerX = 48, towerZ = -28, floorH = 6.9;
    const towerAnchorDepth = project(towerX, 0, towerZ).depth;
    const floorDraws = [];

    for (let i = 0; i < FLOORS_30.length; i++) {
      const fl = FLOORS_30[i];
      const isHov = hoveredFloor === fl.num;
      const isSel = selectedFloor === fl.num;
      const aboveSel = selectedFloor && explodeMode && fl.num > selectedFloor;
      const extraY = aboveSel ? 14 : 0;
      const yMid = i * floorH + floorH / 2 + extraY;
      const hasData = fl.apts.length > 0;
      const heat = getFloorColor(fl);

      const sx = fl.isPodium ? 86 : fl.isPenthouse ? 68 : 78;
      const sz = fl.isPodium ? 70 : fl.isPenthouse ? 56 : 62;
      const popOffset = isSel ? 14 : isHov ? 4 : 0;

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

      const faces = buildBoxFaces(towerX + popOffset, yMid, towerZ + popOffset * 0.55, sx, floorH - 0.35, sz, colors);
      const avgD = faces.reduce((s, f) => s + f.depth, 0) / Math.max(1, faces.length);
      floorHitBoxes.push({ num: fl.num, polys: faces.map((f) => f.pts), depth: avgD });

      floorDraws.push(() => {
        ctx.save();
        if (aboveSel) ctx.globalAlpha = 0.72;
        for (const f of faces) {
          polyPath(f.pts);
          ctx.fillStyle = f.col;
          ctx.fill();
          ctx.strokeStyle = isSel ? "#4f5de8" : isHov ? "#818cf8" : f.stroke;
          ctx.lineWidth = isSel || isHov ? 2 : 0.7;
          ctx.stroke();
          if (f.side !== "top") {
            const cols = f.side === "front" || f.side === "back" ? 4 : 3;
            const occupiedCount = fl.apts.filter((a) => a.occupied).length;
            const litCount = fl.isPodium
              ? cols
              : occupiedCount > 0
                ? Math.max(1, Math.round((occupiedCount / Math.max(1, fl.apts.length)) * cols))
                : 0;
            drawFaceWindows(f.pts, cols, litCount, fl.isPodium, hasData ? heat : null);
          }
        }
        ctx.restore();
      });
    }

    const roofY = 30 * floorH + (selectedFloor && explodeMode && selectedFloor < 30 ? 14 : 0);
    const pergFaces = buildBoxFaces(towerX, roofY + 6, towerZ, 46, 3, 32, {
      top: "#8c5d3c", front: "#6d472d", back: "#5e3d26", right: "#583722", left: "#66422a", stroke: "rgba(254,240,138,0.45)",
    });

    objects.push({
      depth: towerAnchorDepth,
      draw: () => {
        for (const df of floorDraws) df();
        for (const [px, pz] of [[-19, -12], [19, -12], [-19, 12], [19, 12]]) {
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
            for (let b = 0; b < 5; b++) {
              const t0 = 0.12 + b * 0.19;
              const bx = f.pts[0].x + (f.pts[1].x - f.pts[0].x) * t0;
              const by = f.pts[0].y + (f.pts[1].y - f.pts[0].y) * t0 + 3;
              ctx.fillStyle = "#fef08a";
              ctx.beginPath();
              ctx.arc(bx, by, 2.2, 0, Math.PI * 2);
              ctx.fill();
            }
          }
        }
        // Rooftop corner greenery planters & brass telescope aiming at the moon
        for (const [gx, gz] of [[-26, -18], [26, -18], [-26, 18], [26, 18]]) {
          const gp = project(towerX + gx, roofY + 2, towerZ + gz);
          ctx.fillStyle = "#2f855a";
          ctx.beginPath();
          ctx.arc(gp.x, gp.y, 4.2 * cam.zoom, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = "#68d391";
          ctx.beginPath();
          ctx.arc(gp.x - 1, gp.y - 1.2, 2.2 * cam.zoom, 0, Math.PI * 2);
          ctx.fill();
        }
        const telBase = project(towerX - 24, roofY, towerZ + 6);
        const telTop = project(towerX - 24, roofY + 6, towerZ + 6);
        ctx.strokeStyle = "#cbd5e1";
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(telBase.x - 3, telBase.y);
        ctx.lineTo(telTop.x, telTop.y);
        ctx.lineTo(telBase.x + 3, telBase.y);
        ctx.stroke();
        ctx.strokeStyle = "#fde68a";
        ctx.lineWidth = 2.4;
        ctx.beginPath();
        ctx.moveTo(telTop.x + 3, telTop.y + 1.5);
        ctx.lineTo(telTop.x - 7, telTop.y - 4.5);
        ctx.stroke();

        // Glass Entrance Canopy above Floor 1 Lobby
        const canopyFaces = buildBoxFaces(towerX, 8.2, towerZ + 38, 28, 1.4, 9, {
          top: "rgba(186, 230, 253, 0.72)", front: "rgba(147, 197, 253, 0.85)", right: "rgba(96, 165, 250, 0.8)", stroke: "#fde68a",
        });
        for (const cf of canopyFaces) {
          polyPath(cf.pts);
          ctx.fillStyle = cf.col;
          ctx.fill();
          ctx.strokeStyle = cf.stroke;
          ctx.lineWidth = 0.8;
          ctx.stroke();
        }

        const signPt = project(towerX, 15, towerZ + 38);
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

    // 4. Interactive Island Hotspot Pins
    for (const hs of HOTSPOTS) {
      const pt = project(hs.x, hs.y + 10, hs.z);
      const isHov = hoveredHotspot === hs.id || selectedHotspot === hs.id;
      const pulse = 8 + Math.sin(t * 0.005) * 2.5;
      ctx.save();
      ctx.fillStyle = isHov ? "rgba(254, 240, 138, 0.36)" : "rgba(79, 93, 232, 0.28)";
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, pulse, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = isHov ? "#fef08a" : "#4f5de8";
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 5.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();
      hotspotHitBoxes.push({ id: hs.id, x: pt.x, y: pt.y, r: 12, hs });
    }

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

  function renderLegend() {
    if (!legendEl) return;
    const dot = (c, label) =>
      '<span class="d-inline-flex align-items-center gap-1"><span class="rounded-circle" style="width:7px;height:7px;background:' +
      c + ';"></span>' + label + "</span>";
    if (activeLens === "debt") {
      legendEl.innerHTML = dot("#16a34a", "Xong") + dot("#4f5de8", "Chờ duyệt") + dot("#e11d48", "Còn nợ") + dot("#94a3b8", "Trống");
    } else if (activeLens === "residents") {
      legendEl.innerHTML = dot("#16a34a", "Đang cư trú") + dot("#4f5de8", "Có tạm trú/vắng") + dot("#94a3b8", "Trống");
    } else {
      legendEl.innerHTML = dot("#16a34a", "Đã ủng hộ quỹ") + dot("#4f5de8", "Chưa ủng hộ") + dot("#94a3b8", "Trống");
    }
  }

  function renderElevatorRail() {
    if (!railEl) return;
    const html = [];
    for (let i = FLOORS_30.length - 1; i >= 0; i--) {
      const fl = FLOORS_30[i];
      const dotCol = fl.apts.length ? getFloorColor(fl) : "rgba(148,163,184,0.35)";
      const isAct = selectedFloor === fl.num;
      html.push(
        '<button type="button" class="bm-elev-btn' + (isAct ? " is-active" : "") + '" data-floor="' + fl.num + '" title="Tầng ' + fl.label + '">' +
        "<span>" + fl.label + "</span>" +
        '<span class="bm-elev-dot" style="background:' + dotCol + '"></span>' +
        "</button>"
      );
    }
    railEl.innerHTML = html.join("");
  }

  function getFloorBanner(fl) {
    if (activeLens === "funds") return IMG_COMMUNITY || IMG_LIVING;
    if (fl.isPenthouse) return IMG_STARLIT || IMG_EXTERIOR;
    if (fl.num <= 8) return IMG_COURTYARD || IMG_EXTERIOR;
    return IMG_LIVING || IMG_EXTERIOR;
  }

  function renderFloorPanel() {
    if (!panelEl || !fpScrollEl) return;

    if (selectedHotspot) {
      const hs = HOTSPOTS.find((h) => h.id === selectedHotspot);
      if (!hs) return;
      panelEl.classList.add("is-open");
      if (fpTitleEl) fpTitleEl.textContent = hs.label;
      if (fpSubEl) fpSubEl.textContent = hs.badge;
      fpScrollEl.innerHTML =
        '<div class="bm-fp-banner">' +
          (hs.img ? '<img src="' + escapeHtml(hs.img) + '" alt="' + escapeHtml(hs.label) + '">' : "") +
          '<div class="bm-fp-banner-overlay">' +
            '<div class="small" style="opacity:0.85;">Điểm tương tác không gian đảo</div>' +
            '<div class="fw-bold">' + escapeHtml(hs.label) + "</div>" +
          "</div>" +
        "</div>" +
        '<div class="bm-fp-detail">' +
          '<div class="badge rounded-pill mb-2 fw-medium" style="background:#EEF0FF;color:#4F5DE8;">' + escapeHtml(hs.badge) + "</div>" +
          '<p class="small text-muted mb-3" style="line-height:1.6;">' + escapeHtml(hs.desc) + "</p>" +
          '<div class="d-grid gap-2">' +
            '<a href="' + escapeHtml(hs.ctaUrl) + '" class="btn btn-primary btn-sm fw-semibold">' + escapeHtml(hs.ctaLabel) + " &rarr;</a>" +
            '<a href="' + escapeHtml(hs.subUrl) + '" class="btn btn-outline-secondary btn-sm">' + escapeHtml(hs.subLabel) + "</a>" +
          "</div>" +
        "</div>";
      return;
    }

    if (!selectedFloor) {
      panelEl.classList.remove("is-open");
      return;
    }

    const fl = FLOORS_30[selectedFloor - 1];
    if (!fl) return;
    panelEl.classList.add("is-open");

    const titleSuffix = fl.isPodium ? " — Sảnh & Tiện ích" : fl.isPenthouse ? " — Penthouse & Sky Terrace" : "";
    if (fpTitleEl) fpTitleEl.textContent = "Tầng " + fl.label + titleSuffix;
    if (fpSubEl) fpSubEl.textContent = fl.apts.length ? fl.apts.length + " căn hộ trong CSDL" : "Chưa có căn hộ được cấu hình";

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
      const populated = FLOORS_30.filter((f) => f.apts.length > 0);
      const jumpHtml = populated
        .map((f) => '<button type="button" class="btn btn-outline-secondary btn-sm py-0 px-2 rounded-pill" data-jump-floor="' + f.num + '">T' + f.label + "</button>")
        .join(" ");
      bodyHtml +=
        '<div class="text-center py-4 px-3 rounded-3 bg-light border">' +
          '<i class="bi bi-building text-muted fs-2 d-block mb-2"></i>' +
          '<div class="fw-semibold text-dark small mb-1">Chưa có căn hộ ở Tầng ' + fl.label + "</div>" +
          (populated.length ? '<div class="text-muted small mb-2">Chuyển nhanh tới tầng có dữ liệu:</div><div class="d-flex flex-wrap justify-content-center gap-1 mb-3">' + jumpHtml + "</div>" : "") +
          '<a href="' + escapeHtml(HOUSEHOLDS_URL) + '" class="btn btn-primary btn-sm rounded-pill px-3">' +
            '<i class="bi bi-plus-circle me-1"></i>Quản lý Hộ gia đình &amp; Căn hộ' +
          "</a>" +
        "</div>";
      fpScrollEl.innerHTML = bodyHtml;
      fpScrollEl.querySelectorAll("[data-jump-floor]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const targetNum = parseInt(btn.getAttribute("data-jump-floor"), 10);
          if (targetNum >= 1 && targetNum <= 30) selectFloor(targetNum);
        });
      });
      return;
    }

    if (!selectedAptCode || !fl.apts.some((a) => a.code === selectedAptCode)) {
      selectedAptCode = fl.apts[0].code;
    }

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
            '<a href="' + escapeHtml(apt.members_url || MEMBERS_URL) + '" class="btn btn-outline-secondary btn-sm flex-fill">Nhân khẩu</a>' +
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

  function selectFloor(num, aptCode) {
    selectedHotspot = null;
    selectedFloor = num;
    selectedAptCode = aptCode || null;
    cam.targetZoom = 1.12;
    cam.targetPanY = (num - 15) * 3.1;
    renderElevatorRail();
    renderFloorPanel();
    setTimeout(resize, 300);
  }

  function closeFloorPanel() {
    selectedFloor = null;
    selectedAptCode = null;
    selectedHotspot = null;
    cam.targetZoom = PRESETS.overview.zoom;
    cam.targetPanY = PRESETS.overview.panY;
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
      cam.targetPitch = Math.max(0.22, Math.min(0.68, cam.targetPitch + dy * 0.006));
      lastPointer = { x: e.clientX, y: e.clientY };
      if (tooltipEl) tooltipEl.style.display = "none";
      return;
    }

    const hitHs = hotspotHitBoxes.find((h) => Math.hypot(mx - h.x, my - h.y) <= h.r);
    if (hitHs) {
      hoveredHotspot = hitHs.id;
      hoveredFloor = null;
      if (tooltipEl) {
        tooltipEl.innerHTML = "<strong>" + escapeHtml(hitHs.hs.label) + "</strong> &middot; " + escapeHtml(hitHs.hs.badge);
        tooltipEl.style.display = "block";
        tooltipEl.style.left = Math.min(width - 230, Math.max(76, mx + 14)) + "px";
        tooltipEl.style.top = Math.max(12, my - 18) + "px";
      }
      canvas.style.cursor = "pointer";
      return;
    }
    hoveredHotspot = null;

    const hit = pickFloorAt(mx, my);
    hoveredFloor = hit;
    if (hit && tooltipEl) {
      hoveredZodiac = null;
      const fl = FLOORS_30[hit - 1];
      tooltipEl.innerHTML =
        "<strong>Tầng " + fl.label + "</strong>" +
        (fl.apts.length ? " &bull; " + fl.apts.length + " căn hộ (Bấm để xem)" : " &bull; Chưa có căn hộ");
      tooltipEl.style.display = "block";
      tooltipEl.style.left = Math.min(width - 210, Math.max(76, mx + 14)) + "px";
      tooltipEl.style.top = Math.max(12, my - 18) + "px";
      canvas.style.cursor = "pointer";
      return;
    }

    const hitZod = zodiacHitBoxes.find((zb) => Math.hypot(mx - zb.x, my - zb.y) <= zb.r);
    hoveredZodiac = hitZod ? hitZod.id : null;
    if (hitZod && tooltipEl) {
      tooltipEl.innerHTML =
        "<strong>" + hitZod.z.sym + " " + hitZod.z.vi + "</strong> (" + hitZod.z.en + ")" +
        (hitZod.isCurrent ? " &middot; <span style='color:#fde68a;'>Đang chiếu sáng tháng này</span>" : " &middot; Chòm sao Hoàng Đạo");
      tooltipEl.style.display = "block";
      tooltipEl.style.left = Math.min(width - 240, Math.max(76, mx + 14)) + "px";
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
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const hitHs = hotspotHitBoxes.find((h) => Math.hypot(mx - h.x, my - h.y) <= h.r);
      if (hitHs) {
        selectedHotspot = hitHs.id;
        selectedFloor = null;
        renderElevatorRail();
        renderFloorPanel();
        setTimeout(resize, 300);
        return;
      }
      const hit = pickFloorAt(mx, my);
      if (hit) selectFloor(hit);
    }
  });

  canvas.addEventListener("pointerleave", () => {
    dragging = false;
    hoveredFloor = null;
    hoveredHotspot = null;
    hoveredZodiac = null;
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
      renderLegend();
      renderElevatorRail();
      if (selectedFloor) renderFloorPanel();
    });
  });

  root.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const presetKey = btn.getAttribute("data-preset");
      const p = PRESETS[presetKey];
      if (!p) return;
      autoSpin = false;
      if (autoSpinBtn) autoSpinBtn.classList.remove("is-active");
      cam.targetYaw = p.yaw;
      cam.targetPitch = p.pitch;
      cam.targetZoom = p.zoom;
      cam.targetPanY = p.panY;
      root.querySelectorAll("[data-preset]").forEach((x) => x.classList.toggle("is-active", x === btn));
    });
  });

  if (atmosphereBtn) {
    atmosphereBtn.addEventListener("click", () => {
      atmosphere = atmosphere === "night" ? "twilight" : "night";
      atmosphereBtn.classList.toggle("is-active", atmosphere === "twilight");
      atmosphereBtn.innerHTML =
        atmosphere === "night"
          ? '<i class="bi bi-moon-stars me-1"></i>Đêm trăng'
          : '<i class="bi bi-sunset me-1"></i>Hoàng hôn';
    });
  }

  if (explodeBtn) {
    explodeBtn.addEventListener("click", () => {
      explodeMode = !explodeMode;
      explodeBtn.classList.toggle("is-active", explodeMode);
      const sp = explodeBtn.querySelector("span");
      if (sp) sp.textContent = explodeMode ? "Tách tầng: Bật" : "Tách tầng: Tắt";
    });
  }

  if (searchInput) {
    searchInput.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      const q = searchInput.value.trim().toUpperCase();
      if (!q) return;
      for (const fl of FLOORS_30) {
        const found = fl.apts.find(
          (a) =>
            String(a.code || "").toUpperCase().includes(q) ||
            String(a.owner || "").toUpperCase().includes(q)
        );
        if (found) {
          searchInput.classList.remove("is-not-found");
          selectFloor(fl.num, found.code);
          return;
        }
      }
      searchInput.classList.add("is-not-found");
      setTimeout(() => searchInput.classList.remove("is-not-found"), 900);
    });
  }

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
    autoSpin = false;
    if (autoSpinBtn) autoSpinBtn.classList.remove("is-active");
    selectedFloor = null;
    selectedHotspot = null;
    selectedAptCode = null;
    const p = PRESETS.overview;
    cam.targetYaw = p.yaw;
    cam.targetPitch = p.pitch;
    cam.targetZoom = p.zoom;
    cam.targetPanY = p.panY;
    root.querySelectorAll("[data-preset]").forEach((x) => x.classList.toggle("is-active", x.getAttribute("data-preset") === "overview"));
    renderElevatorRail();
    renderFloorPanel();
    setTimeout(resize, 300);
  });

  if (typeof ResizeObserver !== "undefined" && canvas.parentElement) {
    const ro = new ResizeObserver(() => resize());
    ro.observe(canvas.parentElement);
  }
  window.addEventListener("resize", resize);
  resize();
  renderLegend();
  renderElevatorRail();
  requestAnimationFrame(renderFrame);
})();
