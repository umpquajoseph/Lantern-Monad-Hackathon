// Mission Control run viewer: plays a run record (data/runs/<id>, written by
// sim.sortie or sim.campaign and prepared by sim.webprep) on a top-down map.
// URL: run.html?run=<id>&sortie=<sortie id | all>

const $ = (id) => document.getElementById(id);
const FIX_COLOR = { fixed: "#3ddc84", circled: "#ffb300", missed: "#ff4d4d", aborted: "#9aa0a8" };
const ACT_COLOR = { out: "#7f9cff", survey: "#e6e6e6", fix: "#3ddc84", home: "#ff9f5a", docked: "#555555",
                    search: "#ff4dff", drill: "#00e5ff" };
const SCOUT_COLOR = ["#ffd400", "#ff7ac8", "#7df0a0", "#9fb4ff", "#ffa45c"];
const SHOWN = new Set(["sortie_start", "fix_end", "find", "find_assigned", "search_start", "search_end", "drill",
  "drill_deferred", "turn_home", "home", "stuck", "goal_dropped", "replan", "pocket_escape", "crater_added", "dock"]);

const st = {
  run: null, rec: null, view: null, img: null, sorties: [], sel: "all", t: 0, t0: 0, t1: 1, playing: false,
  cx: 0, cy: 0, scale: 0.3, layers: {}, follow: true, mouse: null,
};

// ---------------------------------------------------------------- loading
function parseNpy(buf) {
  const u8 = new Uint8Array(buf);
  const major = u8[6];
  const dv = new DataView(buf);
  const hlen = major === 1 ? dv.getUint16(8, true) : dv.getUint32(8, true);
  const off = (major === 1 ? 10 : 12) + hlen;
  const header = new TextDecoder().decode(u8.slice(off - hlen, off));
  const shape = header.match(/'shape':\s*\(([^)]*)\)/)[1].split(",").map((s) => s.trim()).filter(Boolean).map(Number);
  if (!header.includes("<f4")) throw new Error("expected float32 npy: " + header);
  return { data: new Float32Array(buf.slice(off)), rows: shape[0], cols: shape[1] ?? 1 };
}

async function getJSON(url) { const r = await fetch(url); if (!r.ok) throw new Error(url + " " + r.status); return r.json(); }

async function loadRun(id) {
  $("msg").textContent = "Loading " + id;
  $("msg").hidden = false;
  const base = `/runs/${encodeURIComponent(id)}/`;
  const rec = await getJSON(base + "record.json");
  let view;
  try { view = await getJSON(base + "view/view.json"); }
  catch { $("msg").textContent = `This run is not prepared for viewing. Run:  python -m sim.webprep ${id}`; return; }
  const C = Object.fromEntries(rec.pose_columns.map((k, i) => [k, i]));
  const sorties = [];
  for (const [k, s] of rec.sorties.entries()) {
    const p = parseNpy(await (await fetch(base + `poses_${s.sortie_id}.npy`)).arrayBuffer());
    const ev = rec.events.filter((e) => e.sortie === s.sortie_id);
    const scoutN = parseInt((s.scout || "S1").slice(1), 10) - 1;
    sorties.push({ ...s, k, p, C, ev, color: SCOUT_COLOR[scoutN % SCOUT_COLOR.length], fixlist: buildFixes(ev) });
  }
  const img = new Image();
  img.src = base + "view/ground.jpg";
  await img.decode().catch(() => {});
  Object.assign(st, { run: id, base, rec, view, img, sorties });
  st.t0 = Math.min(...sorties.map((s) => s.t_start));
  st.t1 = Math.max(...sorties.map((s) => s.t_end));
  st.added = rec.events.filter((e) => e.type === "crater_added");
  $("msg").hidden = true;
  buildSortieButtons();
  const want = new URLSearchParams(location.search).get("sortie");
  selectSortie(want && sorties.some((s) => s.sortie_id === want) ? want : "all");
  const [x0, x1, y0, y1] = view.extent;
  if (!st.follow) { st.cx = (x0 + x1) / 2; st.cy = (y0 + y1) / 2; }
}

function buildFixes(ev) {
  const out = [];
  let cur = null;
  for (const e of ev) {
    if (e.type === "fix_start") cur = { t: e.t, c: e.centre, r: e.r, d: e.d, result: null };
    else if (e.type === "fix_end" && cur) { cur.result = e.result; cur.t_end = e.t; out.push(cur); cur = null; }
  }
  return out;
}

// ---------------------------------------------------------------- time
function rowAt(s, t) {  // last pose row with time <= t
  const { data, rows, cols } = s.p;
  const ct = s.C.t;
  let lo = 0, hi = rows - 1;
  if (t < data[ct]) return -1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (data[m * cols + ct] <= t) lo = m; else hi = m - 1; }
  return lo;
}
const shown = () => st.sel === "all" ? st.sorties : st.sorties.filter((s) => s.sortie_id === st.sel);

function selectSortie(id) {
  st.sel = id;
  const ss = shown();
  st.t0 = Math.min(...ss.map((s) => s.t_start));
  st.t1 = Math.max(...ss.map((s) => s.t_end));
  st.t = st.t1;
  for (const b of $("sorties").children) b.classList.toggle("on", b.dataset.id === id);
  const u = new URL(location); u.searchParams.set("run", st.run); u.searchParams.set("sortie", id); history.replaceState(null, "", u);
  const a3 = document.getElementById("view3d");
  if (a3) a3.href = `index.html?${new URLSearchParams({ run: st.run, sortie: id })}`;
  if (!st.follow || id === "all") fitAll();
  loadRules();
  drawTimeline();
}

function fitAll() {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const s of shown()) {
    const { data, rows, cols } = s.p;
    for (let i = 0; i < rows; i += 8) {
      const x = data[i * cols + s.C.x], y = data[i * cols + s.C.y];
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
  }
  const cv = $("map");
  st.cx = (x0 + x1) / 2; st.cy = (y0 + y1) / 2;
  st.scale = 0.9 * Math.min(cv.clientWidth / Math.max(x1 - x0, 50), cv.clientHeight / Math.max(y1 - y0, 50));
}

// ---------------------------------------------------------------- map
const sx = (x, W) => (x - st.cx) * st.scale + W / 2;
const sy = (y, H) => H / 2 - (y - st.cy) * st.scale;

function drawMap() {
  const cv = $("map"), dpr = devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  if (cv.width !== W * dpr || cv.height !== H * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.fillStyle = "#000"; g.fillRect(0, 0, W, H);
  if (!st.rec) return;
  const L = st.layers;
  if (st.follow && st.sel !== "all") {
    const s = shown()[0], i = Math.max(rowAt(s, st.t), 0);
    st.cx = s.p.data[i * s.p.cols + s.C.x]; st.cy = s.p.data[i * s.p.cols + s.C.y];
  }
  const [x0, x1, y0, y1] = st.view.extent;
  g.imageSmoothingEnabled = st.scale < 2;
  if (st.img.complete) g.drawImage(st.img, sx(x0, W), sy(y1, H), (x1 - x0) * st.scale, (y1 - y0) * st.scale);
  const vis = (x, y, r = 0) => { const X = sx(x, W), Y = sy(y, H), R = r * st.scale; return X > -R - 20 && X < W + R + 20 && Y > -R - 20 && Y < H + R + 20; };
  const circle = (x, y, r, stroke, dash = [], lw = 1) => {
    if (!vis(x, y, r) || r * st.scale < 0.6) return;
    g.beginPath(); g.setLineDash(dash); g.lineWidth = lw; g.strokeStyle = stroke;
    g.arc(sx(x, W), sy(y, H), r * st.scale, 0, 2 * Math.PI); g.stroke(); g.setLineDash([]);
  };
  if (L.hidden) {
    for (const [x, y, d] of st.view.true_craters) circle(x, y, d / 2, "rgba(200,200,200,.55)");
    for (const dep of st.view.ice) circle(dep.x, dep.y, dep.radius, "#ff4dff", [2, 3], 1.5);
  }
  if (L.map) {
    if (st.scale > 0.4) for (const [x, y, d] of st.view.crater_map_start) circle(x, y, d / 2, "rgba(77,163,255,.8)", [3, 3]);
    for (const e of st.added) if (e.t <= st.t) circle(e.x, e.y, e.d / 2 + 0.5, "#3ddc84", [], 1.6);
  }
  for (const s of shown()) drawSortie(g, s, W, H, circle);
  // docks
  const [dx, dy] = st.view.dock_true;
  g.strokeStyle = "#fff"; g.lineWidth = 1.5; g.strokeRect(sx(dx, W) - 6, sy(dy, H) - 6, 12, 12);
}

function drawSortie(g, s, W, H, circle) {
  const L = st.layers, { data, cols } = s.p, C = s.C;
  const k = rowAt(s, st.t);
  if (k < 0) return;
  const step = Math.max(1, Math.floor(0.7 / st.scale));
  const line = (cx, cy, color, dash, lw) => {
    g.beginPath(); g.setLineDash(dash); g.strokeStyle = color; g.lineWidth = lw;
    for (let i = 0; i <= k; i += step) {
      const X = sx(data[i * cols + cx], W), Y = sy(data[i * cols + cy], H);
      if (i === 0) g.moveTo(X, Y); else g.lineTo(X, Y);
    }
    g.lineTo(sx(data[k * cols + cx], W), sy(data[k * cols + cy], H));
    g.stroke(); g.setLineDash([]);
  };
  if (L.fixes) for (const f of s.fixlist) if (f.t <= st.t) circle(f.c[0], f.c[1], f.r, FIX_COLOR[f.result] || "#3ddc84", [], 1.2);
  if (L.belief) line(C.bx, C.by, "#33e0ff", [5, 4], 1.2);
  if (L.truth) line(C.x, C.y, st.sel === "all" ? s.color : "#ffd400", [], 1.6);
  for (const e of s.ev) {
    if (e.t > st.t) break;
    if (L.sightings && e.type === "sighting") {
      const X = sx(e.believed[0], W), Y = sy(e.believed[1], H);
      g.strokeStyle = "#ff9f5a"; g.lineWidth = 1.2; g.beginPath();
      g.moveTo(X - 3, Y - 3); g.lineTo(X + 3, Y + 3); g.moveTo(X + 3, Y - 3); g.lineTo(X - 3, Y + 3); g.stroke();
    }
    if (L.finds && e.type === "find") circle(e.believed[0], e.believed[1], Math.max(e.r95, 2), "#ff4dff", [], 2);
    if (L.finds && e.type === "search_start") circle(e.centre[0], e.centre[1], e.radius_m, "#ff4dff", [4, 3], 1.5);
    if (L.finds && e.type === "drill") {
      const X = sx(e.believed[0], W), Y = sy(e.believed[1], H);
      g.fillStyle = "#00e5ff"; g.beginPath(); g.moveTo(X, Y - 7); g.lineTo(X + 6, Y + 5); g.lineTo(X - 6, Y + 5); g.fill();
    }
  }
  // the Scout: true position (filled) and believed (ring), heading tick
  const x = data[k * cols + C.x], y = data[k * cols + C.y], h = data[k * cols + C.heading];
  const X = sx(x, W), Y = sy(y, H);
  g.strokeStyle = "#33e0ff"; g.lineWidth = 1.5; g.beginPath();
  g.arc(sx(data[k * cols + C.bx], W), sy(data[k * cols + C.by], H), 6, 0, 2 * Math.PI); g.stroke();
  g.fillStyle = st.sel === "all" ? s.color : "#ffd400"; g.beginPath(); g.arc(X, Y, 4.5, 0, 2 * Math.PI); g.fill();
  g.strokeStyle = "#000"; g.lineWidth = 1; g.stroke();
  g.strokeStyle = "#fff"; g.lineWidth = 2; g.beginPath(); g.moveTo(X, Y); g.lineTo(X + 12 * Math.cos(h), Y - 12 * Math.sin(h)); g.stroke();
  const r95 = data[k * cols + C.r95];
  if (r95 * st.scale > 3) circle(data[k * cols + C.bx], data[k * cols + C.by], r95, "rgba(51,224,255,.45)", [2, 3]);
}

// ---------------------------------------------------------------- timeline
function drawTimeline() {
  const cv = $("tl"), dpr = devicePixelRatio || 1;
  const W = cv.clientWidth, H = cv.clientHeight;
  if (cv.width !== W * dpr || cv.height !== H * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  if (!st.rec) return;
  const pad = 46, tx = (t) => pad + (t - st.t0) / (st.t1 - st.t0) * (W - pad - 10);
  const ss = shown();
  const one = ss.length === 1 ? ss[0] : null;
  // activity bands, one row per sortie shown
  const bandH = Math.min(10, 40 / ss.length);
  ss.forEach((s, r) => {
    const { data, rows, cols } = s.p, C = s.C;
    const y = 6 + r * (bandH + 2);
    let a0 = 0;
    for (let i = 1; i <= rows; i++) {
      if (i === rows || data[i * cols + C.activity] !== data[a0 * cols + C.activity]) {
        g.fillStyle = ACT_COLOR[st.rec.activities[data[a0 * cols + C.activity]]] || "#666";
        g.fillRect(tx(data[a0 * cols + C.t]), y, Math.max(tx(data[(i - 1) * cols + C.t]) - tx(data[a0 * cols + C.t]), 0.6), bandH);
        a0 = i;
      }
    }
    g.fillStyle = "#8a93a0"; g.font = "10px system-ui"; g.fillText(s.sortie_id, 2, y + bandH - 1);
  });
  // error, 95% bound and battery for one sortie
  const top = 6 + ss.length * (bandH + 2) + 6, bot = H - 14;
  if (one) {
    const { data, rows, cols } = one.p, C = one.C;
    let emax = 5;
    for (let i = 0; i < rows; i += 4) emax = Math.max(emax, data[i * cols + C.r95]);
    const ey = (v) => bot - Math.min(v / emax, 1) * (bot - top);
    const eb = (v) => bot - v / (st.rec.settings.battery_kwh * 1000) * (bot - top);
    const plot = (f, yf, color, dash = []) => {
      g.beginPath(); g.setLineDash(dash); g.strokeStyle = color; g.lineWidth = 1.2;
      for (let i = 0; i < rows; i += 2) { const X = tx(data[i * cols + C.t]), Y = yf(f(i)); i ? g.lineTo(X, Y) : g.moveTo(X, Y); }
      g.stroke(); g.setLineDash([]);
    };
    plot((i) => data[i * cols + C.r95], ey, "rgba(51,224,255,.7)", [3, 3]);
    plot((i) => Math.hypot(data[i * cols + C.x] - data[i * cols + C.bx], data[i * cols + C.y] - data[i * cols + C.by]), ey, "#ffd400");
    plot((i) => data[i * cols + C.energy_wh], eb, "#7df0a0");
    g.strokeStyle = "rgba(255,90,90,.6)"; g.setLineDash([2, 4]); g.beginPath();
    const ry = eb(st.rec.settings.battery_kwh * 1000 * st.rec.settings.reserve_frac);
    g.moveTo(pad, ry); g.lineTo(W - 10, ry); g.stroke(); g.setLineDash([]);
    g.fillStyle = "#8a93a0"; g.font = "10px system-ui";
    g.fillText(`${emax.toFixed(0)} m`, 2, top + 8);
    g.fillText("0", 2, bot);
    g.fillStyle = "#ffd400"; g.fillText("position error", pad + 4, top + 8);
    g.fillStyle = "#33e0ff"; g.fillText("95% bound", pad + 90, top + 8);
    g.fillStyle = "#7df0a0"; g.fillText("battery", pad + 160, top + 8);
    g.fillStyle = "#ff6b6b"; g.fillText("reserve", pad + 210, top + 8);
  } else {
    g.fillStyle = "#8a93a0"; g.font = "11px system-ui"; g.fillText("Pick one sortie for its error and battery curves.", pad, top + 14);
  }
  // hour ticks
  g.fillStyle = "#8a93a0"; g.font = "10px system-ui";
  const hours = (st.t1 - st.t0) / 3600, every = [1, 2, 6, 12, 24, 48].find((h) => hours / h < 12) || 96;
  for (let h = 0; h <= hours; h += every) g.fillText(`${h} h`, tx(st.t0 + h * 3600) - 6, H - 2);
  const X = tx(st.t);
  g.strokeStyle = "#fff"; g.lineWidth = 1.5; g.beginPath(); g.moveTo(X, 0); g.lineTo(X, H); g.stroke();
  st.tlx = { pad, W };
}

// ---------------------------------------------------------------- panel
const fmtT = (t) => { const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60); return `${h}h${String(m).padStart(2, "0")}`; };

function describe(e) {
  const r = (v, n = 0) => (typeof v === "number" ? v.toFixed(n) : v);
  switch (e.type) {
    case "sortie_start": return `launch, ${r(e.battery_wh)} Wh` + (e.tasks?.length ? `, tasks: ${e.tasks.map((t) => t.join(" ")).join(", ")}` : "");
    case "fix_end": return `fix ${e.result}: ${e.used}/${e.images} images used, ${r(e.odo_spent)} m`;
    case "find": return `find ${e.find}: ${r(e.value, 2)} wt% (true ${r(e.true_wt, 2)})`;
    case "find_assigned": return `dock: ${e.kind} of ${e.find} to ${e.to}`;
    case "search_start": return `search for ${e.find} out to ${r(e.radius_m, 1)} m`;
    case "search_end": return `search ${e.find}: ${e.result} after ${r(e.searched_m)} m`;
    case "drill": return `drill ${e.find}: ${r(e.true_err_m, 1)} m from the believed spot, ${r(e.true_wt, 2)} wt%`;
    case "drill_deferred": return `drill ${e.find} deferred (${e.reason})`;
    case "turn_home": return `turn home: ${r(e.energy_wh)} Wh, need ${r(e.needed_wh)} + reserve ${r(e.reserve_wh)}`;
    case "home": return `home ${e.outcome}, ${r(e.energy_wh)} Wh, ${r(e.true_err_m, 1)} m from the dock`;
    case "stuck": return `stuck: ${e.reason}`;
    case "goal_dropped": return `dropped ${e.goal}: ${e.reason}`;
    case "replan": return `replan ${e.kind} (${e.why})${e.ok ? "" : " failed"}`;
    case "pocket_escape": return `stepped out of a sealed pocket, ${r(e.through_m, 1)} m`;
    case "crater_added": return `dock: crater added, ${r(e.d, 1)} m, seen on ${e.sorties.join(" & ")}`;
    case "dock": return `dock: map ${e.map_size} craters (+${e.craters_added}), ${e.finds} finds known`;
    default: return e.type;
  }
}

function updatePanel() {
  if (!st.rec) return;
  const ss = shown(), s = ss.length === 1 ? ss[0] : null;
  $("clock").textContent = `t = ${fmtT(st.t - st.t0)} of ${fmtT(st.t1 - st.t0)}`;
  const now = $("now");
  if (s) {
    const k = Math.max(rowAt(s, st.t), 0), d = s.p.data, c = s.p.cols, C = s.C;
    const v = (n) => d[k * c + C[n]];
    const err = Math.hypot(v("x") - v("bx"), v("y") - v("by"));
    now.innerHTML = [
      ["Sortie", `${s.sortie_id} · ${s.outcome}`], ["Doing", st.rec.activities[v("activity")]],
      ["Driven", `${(v("odo") / 1000).toFixed(2)} km`], ["Battery", `${v("energy_wh").toFixed(0)} Wh`],
      ["Position error", `${err.toFixed(1)} m (95% bound ${v("r95").toFixed(1)} m)`],
      ["Since last fix", `${v("since_fix").toFixed(0)} m`],
    ].map(([a, b]) => `<dt>${a}</dt><dd>${b}</dd>`).join("");
  } else {
    now.innerHTML = ss.map((q) => { const k = rowAt(q, st.t); const a = k < 0 ? "waiting" : st.rec.activities[q.p.data[k * q.p.cols + q.C.activity]];
      return `<dt style="color:${q.color}">${q.sortie_id}</dt><dd>${a}</dd>`; }).join("");
  }
  // events
  const evs = (s ? s.ev : st.rec.events.filter((e) => ss.some((q) => q.sortie_id === e.sortie))).filter((e) => SHOWN.has(e.type));
  let cur = -1;
  evs.forEach((e, i) => { if (e.t <= st.t) cur = i; });
  const ul = $("events");
  ul.innerHTML = evs.map((e, i) => `<li data-t="${e.t}" class="${i < cur ? "past" : i === cur ? "cur" : ""}"><span class="t">${fmtT(e.t - st.t0)}</span><span>${s ? "" : e.sortie + " "}${describe(e)}</span></li>`).join("");
  const li = ul.children[cur];
  if (li && st.playing) li.scrollIntoView({ block: "nearest" });
  // camera frame
  const fr = s ? [...s.ev].reverse().find((e) => e.type === "fix_image" && e.has_thumb && e.t <= st.t) : null;
  $("frame").hidden = !fr;
  if (fr) {
    const src = `${st.base}frames/${s.sortie_id}/${String(fr.frame).padStart(4, "0")}.jpg`;
    const img = $("frame").querySelector("img");
    if (!img.src.endsWith(src)) img.src = src;
    $("frame").querySelector(".cap").textContent = `fix ${fr.fix}, frame ${fr.frame}: ${fr.rims} rim points, ${fr.used ? "used" : "not used"}`;
  }
}

async function loadRules() {
  const pre = $("rules");
  const ids = shown().map((s) => s.sortie_id);
  const parts = [];
  for (const id of ids) {
    const r = await fetch(`${st.base}look/${id}_rules.txt`);
    parts.push(r.ok ? await r.text() : `${id}: not checked yet. Run  python -m sim.rules ${st.run}\n`);
  }
  pre.innerHTML = parts.join("\n").split("\n").map((l) =>
    `<span class="${l.startsWith("FAIL") ? "fail" : l.startsWith("PASS") ? "pass" : "info"}">${l.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</span>`).join("\n");
}

function buildSortieButtons() {
  const box = $("sorties");
  box.innerHTML = "";
  const mk = (id, label, title) => { const b = document.createElement("button"); b.dataset.id = id; b.textContent = label; b.title = title; b.onclick = () => selectSortie(id); box.appendChild(b); };
  if (st.sorties.length > 1) mk("all", "All", "Every Scout at once");
  for (const s of st.sorties) mk(s.sortie_id, s.sortie_id, `${s.outcome}, ${(s.odo_m / 1000).toFixed(1)} km, ${s.fixes} fixes`);
}

// ---------------------------------------------------------------- input
function hookInput() {
  const cv = $("map");
  let drag = null;
  cv.addEventListener("mousedown", (e) => { drag = { x: e.clientX, y: e.clientY, cx: st.cx, cy: st.cy }; cv.classList.add("drag"); st.follow = false; $("follow").checked = false; });
  addEventListener("mouseup", () => { drag = null; cv.classList.remove("drag"); });
  cv.addEventListener("mousemove", (e) => {
    const r = cv.getBoundingClientRect();
    const wx = st.cx + (e.clientX - r.left - r.width / 2) / st.scale, wy = st.cy - (e.clientY - r.top - r.height / 2) / st.scale;
    $("cursor").textContent = `x ${wx.toFixed(1)}  y ${wy.toFixed(1)}`;
    if (drag) { st.cx = drag.cx - (e.clientX - drag.x) / st.scale; st.cy = drag.cy + (e.clientY - drag.y) / st.scale; }
  });
  cv.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = cv.getBoundingClientRect(), mx = e.clientX - r.left - r.width / 2, my = e.clientY - r.top - r.height / 2;
    const wx = st.cx + mx / st.scale, wy = st.cy - my / st.scale;
    st.scale = Math.min(Math.max(st.scale * Math.exp(-e.deltaY * 0.0015), 0.02), 40);
    if (!st.follow) { st.cx = wx - mx / st.scale; st.cy = wy + my / st.scale; }
  }, { passive: false });
  const tl = $("tl");
  const scrub = (e) => { const r = tl.getBoundingClientRect(); const f = (e.clientX - r.left - st.tlx.pad) / (st.tlx.W - st.tlx.pad - 10);
    st.t = st.t0 + Math.min(Math.max(f, 0), 1) * (st.t1 - st.t0); };
  let tdrag = false;
  tl.addEventListener("mousedown", (e) => { tdrag = true; scrub(e); });
  addEventListener("mousemove", (e) => { if (tdrag) scrub(e); });
  addEventListener("mouseup", () => { tdrag = false; });
  $("events").addEventListener("click", (e) => { const li = e.target.closest("li"); if (li) st.t = +li.dataset.t; });
  $("play").onclick = () => { if (!st.playing && st.t >= st.t1) st.t = st.t0; st.playing = !st.playing; };
  addEventListener("keydown", (e) => { if (e.code === "Space" && e.target.tagName !== "SELECT") { e.preventDefault(); $("play").click(); } });
  $("follow").onchange = (e) => { st.follow = e.target.checked; if (!st.follow) fitAll(); };
  for (const cb of document.querySelectorAll("#legend input")) { st.layers[cb.dataset.l] = cb.checked; cb.onchange = () => { st.layers[cb.dataset.l] = cb.checked; }; }
  $("run").onchange = (e) => { const u = new URL(location); u.searchParams.set("run", e.target.value); u.searchParams.delete("sortie"); location = u; };
  addEventListener("resize", drawTimeline);
}

// ---------------------------------------------------------------- main
let last = performance.now(), lastPanel = 0, lastT = null;
function frame(now) {
  const dt = (now - last) / 1000; last = now;
  if (st.playing) { st.t += dt * +$("speed").value; if (st.t >= st.t1) { st.t = st.t1; st.playing = false; } }
  $("play").textContent = st.playing ? "❚❚" : "▶";
  drawMap();
  if (st.t !== lastT) { drawTimeline(); lastT = st.t; }
  if (now - lastPanel > 200) { updatePanel(); lastPanel = now; }
  requestAnimationFrame(frame);
}

async function main() {
  hookInput();
  const sel = $("run");
  const asked = new URLSearchParams(location.search).get("run");
  if (asked) {            // a run named in the address plays at once; the menu of all runs fills in behind it
    sel.innerHTML = `<option value="${asked}">${asked}</option>`;
    await loadRun(asked);
    requestAnimationFrame(frame);
  }
  const runs = await getJSON("/runs/index.json");
  sel.innerHTML = runs.map((r) => `<option value="${r.id}">${r.id} · ${r.nav} · ${r.sorties.length} sortie${r.sorties.length === 1 ? "" : "s"}${r.prepared ? "" : " (not prepared)"}</option>`).join("");
  const want = asked || runs.find((r) => r.prepared)?.id || runs[0]?.id;
  if (!want) { $("msg").textContent = "No runs yet. Run  python -m sim.campaign  then  python -m sim.webprep <id>"; return; }
  sel.value = want;
  if (asked) return;
  await loadRun(want);
  requestAnimationFrame(frame);
}
main().catch((e) => { $("msg").hidden = false; $("msg").textContent = "Error: " + e.message; console.error(e); });
