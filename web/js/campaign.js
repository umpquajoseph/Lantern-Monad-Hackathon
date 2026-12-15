// Campaign runs in the old run format: the index of batches and summary
// rows, one run's record, and its pose rows. Nothing here draws.
import { Run } from "./data.js";

export const SCOUT_COLOR = { S1: "#5aa7ff", S2: "#f2994a", S3: "#ff6fd8", S4: "#4fd1b5", S5: "#f06a9a" };
export const STATUS_COLOR = { find: "#e0b84a", confirmed: "#c4e45a", unconfirmed: "#8a9099", drilled: "#58c8ff" };
export const STATUS_WORD = { find: "find, not yet checked", confirmed: "confirmed by a second Scout", unconfirmed: "not confirmed", drilled: "drilled" };
// Pose `activity` codes.
export const ACTIVITY = ["descent", "survey", "return", "position check", "reading", "drilling", "searching a find", "docked", "waiting at dock"];
export const TIME_KINDS = [
  ["drive", "driving", "var(--t-drive)"], ["check", "position checks", "var(--t-check)"],
  ["reading", "readings", "var(--t-reading)"], ["drill", "drilling", "var(--t-drill)"], ["wait", "dock queue", "var(--t-wait)"],
];
export const OUTCOME_WORD = { ok: "home with reserve", below_reserve: "home below reserve", fault_return: "turned back on a fault", lost: "lost" };
export const OUTCOME_SHORT = { ok: "", below_reserve: "below reserve", fault_return: "fault", lost: "lost" };


const T_EPS_S = 0.5;   // display only: float32 rounding of pose times, see FleetRun.findsAt

// A searcher gave up before reaching a find (`search_abandoned`, reason
// `unreached`, or `search_unreached`).
export const isUnreached = (e) => e.type === "search_unreached" || (e.type === "search_abandoned" && e.reason === "unreached");

async function fetchOk(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r;
}

export async function loadIndex(base = "campaigns/") {
  return (await (await fetchOk(base + "index.json")).json()).batches || [];
}

// A float32 .npy (the run record's pose rows).
function parseNpy(buf) {
  const u8 = new Uint8Array(buf), dv = new DataView(buf);
  const hlen = u8[6] === 1 ? dv.getUint16(8, true) : dv.getUint32(8, true);
  const off = (u8[6] === 1 ? 10 : 12) + hlen;
  const header = new TextDecoder().decode(u8.slice(off - hlen, off));
  if (!header.includes("<f4")) throw new Error("expected float32 npy: " + header);
  return new Float32Array(buf.slice(off));
}

// The run record's activities (sim/sortie.py) as ACTIVITY codes.
const ACT_OF = { out: 1, survey: 1, fix: 3, home: 2, docked: 7, search: 6, drill: 5 };
const OUTCOME_OF = { home: "ok", lost: "lost" };

// A run record (data/runs/<id>, served at /runs/<id>/ by web/serve.py) in the
// shape CampaignRun reads: the same poses, events, finds and crater map.
async function fromRecord(runId) {
  const dir = `/runs/${encodeURIComponent(runId)}/`;
  const r = await (await fetchOk(dir + "record.json")).json();
  const pc = Object.fromEntries(r.pose_columns.map((c, i) => [c, i]));
  const columns = ["t", "true_x", "true_y", "true_heading", "est_x", "est_y", "bound95", "activity", "energy_kwh"];
  const sorties = {}, parts = [];
  let row = 0;
  for (const s of r.sorties) {
    const a = parseNpy(await (await fetchOk(`${dir}poses_${encodeURIComponent(s.sortie_id)}.npy`)).arrayBuffer());
    const n = a.length / r.pose_columns.length, out = new Float32Array(n * columns.length);
    for (let k = 0; k < n; k++) {
      const p = a.subarray(k * r.pose_columns.length), o = k * columns.length;
      out.set([p[pc.t], p[pc.x], p[pc.y], p[pc.heading], p[pc.bx], p[pc.by], p[pc.r95],
        ACT_OF[r.activities[p[pc.activity]]] ?? 1, p[pc.energy_wh] / 1000], o);
    }
    sorties[s.sortie_id] = [row, n];
    row += n;
    parts.push(out);
  }
  const flat = new Float32Array(row * columns.length);
  let o = 0;
  for (const p of parts) { flat.set(p, o); o += p.length; }
  // Events: the record's own, with the sortie and find under the names the views read.
  // Craters the dock added: ids after the starting map's, in the order added.
  let cid = (r.crater_map_start || []).length;
  const added = [];
  const events = r.events.map((e) => {
    const x = { ...e, sortie_id: e.sortie, find_id: e.find };
    if (e.type === "crater_added") {
      x.crater_id = cid++;
      added.push({ crater_id: x.crater_id, x: e.x, y: e.y, d: e.d, after_sortie: e.sortie });
    }
    if (e.type === "find") Object.assign(x, { est: e.believed, bound95: e.r95, reading_wt: e.value, x: e.true[0], y: e.true[1] });
    if (e.type === "search_end" && e.result === "confirmed") x.confirm_est = e.believed;
    if (e.type === "fix_end") Object.assign(x, { type: "check", fixed: e.result === "fixed" });
    return x;
  });
  const [gx0, gx1, gy0, gy1] = r.ground_box;
  const rec = {
    run_id: r.run_id, nav: r.nav, seed: r.seed, ground_name: r.ground,
    settings: { ...r.settings, n_scouts: r.n_scouts, sorties_per_scout: r.sorties_per_scout },
    scouts: [...new Set(r.sorties.map((s) => s.scout))].sort(),
    sorties: r.sorties.map((s) => ({ ...s, outcome: OUTCOME_OF[s.outcome] || s.outcome,
      n: Number(s.sortie_id.split("-")[1]), distance_m: s.odo_m, checks: s.fixes })),
    dock: { x: r.dock_true[0], y: r.dock_true[1] },
    terrain: { site: r.site, bounds: [gx0, gy0, gx1, gy1] },
    crater_map: { start: r.crater_map_start, added },
    truth: { ice: r.ice || [], craters_missing: [] },
    finds: (r.finds || []).map((f) => ({ ...f, find_id: f.find, est: [f.x, f.y], bound95: f.r95, reading_wt: f.value })),
    events,
    standin: r.nav === "standin" ? "Navigation is the stand-in (sim/nav_standin.py), not the camera pipeline." : null,
  };
  const run = new CampaignRun(null, rec, { columns, sorties }, flat);
  run.dir = dir;
  return run;
}

export class CampaignRun {
  static fromRecord = fromRecord;

  static async load(batch, runId, base = "campaigns/") {
    const dir = `${base}${encodeURIComponent(batch)}/${encodeURIComponent(runId)}/`;
    const [rec, idx, buf] = await Promise.all([
      fetchOk(dir + "record.json").then((r) => r.json()),
      fetchOk(dir + "poses.json").then((r) => r.json()),
      fetchOk(dir + "poses.bin").then((r) => r.arrayBuffer()),
    ]);
    const run = new CampaignRun(batch, rec, idx, new Float32Array(buf));
    run.dir = dir;
    return run;
  }

  constructor(batch, rec, idx, flat) {
    this.batch = batch;
    this.rec = rec;
    this.ncol = idx.columns.length;
    this.col = Object.fromEntries(idx.columns.map((c, i) => [c, i]));
    this.poses = {};
    for (const [sid, [row, n]] of Object.entries(idx.sorties)) {
      this.poses[sid] = flat.subarray(row * this.ncol, (row + n) * this.ncol);
    }
    // Sorties in the order they end: the slider steps through them.
    this.sorties = rec.sorties.slice().sort((a, b) => a.t_end - b.t_end || a.sortie_id.localeCompare(b.sortie_id));
    this.sortieById = Object.fromEntries(rec.sorties.map((s) => [s.sortie_id, s]));
    this.events = rec.events.slice().sort((a, b) => a.t - b.t);
    // The ice map's events only: a record can hold tens of thousands of sightings and checks.
    this.iceEvents = this.events.filter((e) => e.type === "find" || e.type === "find_absorbed" || e.type === "find_restored" || e.type === "search_end" || e.type === "drill" || e.type === "search_start" || e.type === "search_abandoned" || e.type === "search_unreached");
    // The dock's final find (rec.finds): a search's centre. Older records
    // moved a find within its own sortie, so every search sees the final one.
    this.finalFind = new Map((rec.finds || []).map((f) => [f.find_id, f]));
    this.addedBy = {};
    for (const c of rec.crater_map.added || []) (this.addedBy[c.after_sortie] ||= []).push(c);
  }

  rows(sid) {
    const a = this.poses[sid], n = this.ncol, out = [];
    if (!a) return out;
    for (let i = 0; i < a.length; i += n) out.push(a.subarray(i, i + n));
    return out;
  }

  // What the dock knows after the first k sorties have ended (k = 0: nothing
  // flown). An event counts once its sortie is home; dock events (crater
  // added) carry the sortie just ended. Campaign-wide events go by time.
  doneSet(k) { return new Set(this.sorties.slice(0, k).map((s) => s.sortie_id)); }
  timeAfter(k) { return k > 0 ? this.sorties[k - 1].t_end : 0; }
  eventsKnown(k, events = this.events) {
    const done = this.doneSet(k), T = this.timeAfter(k);
    return events.filter((e) => (e.sortie_id ? done.has(e.sortie_id) : e.t <= T));
  }

  // The ice map: every find with its status, from find / search_end / drill.
  findsFrom(events) {
    const m = new Map(), gone = new Map();
    for (const e of events) {
      if (e.type === "find") m.set(e.find_id, { ...e, status: "find", searches: [], unreached: [], dropped: [], drill: null });
      // The dock took the find as a reading of one it already held (find_sep_m): no second find.
      if (e.type === "find_absorbed") { if (m.has(e.find_id)) gone.set(e.find_id, m.get(e.find_id)); m.delete(e.find_id); continue; }
      // Offered again: the find it was absorbed into came back unconfirmed.
      if (e.type === "find_restored") { if (gone.has(e.find_id)) m.set(e.find_id, gone.get(e.find_id)); continue; }
      const f = m.get(e.find_id);
      if (!f) continue;
      if (e.type === "search_end") { f.status = e.result; f.searches.push(e); if (e.confirm_est) f.confirm_est = e.confirm_est; }
      // A searcher that could not reach the find: no search, status unchanged.
      if (isUnreached(e)) f.unreached.push(e);
      // A search assigned and given up before it began, for another reason.
      else if (e.type === "search_abandoned" && e.started === false) f.dropped.push(e);
      if (e.type === "drill") { f.status = "drilled"; f.drill = e; }
    }
    return [...m.values()];
  }

  // The find as it stood at time t, with est and bound95 from the dock's final find.
  findAt(id, t) {
    const f = this.findsFrom(this.iceEvents.filter((e) => e.find_id === id && e.t <= t))[0];
    if (!f) return null;
    const g = this.finalFind.get(id);
    if (g) return { ...f, est: g.est, bound95: g.bound95, reading_wt: g.reading_wt };
    return f;
  }

  // Craters in the shared map after k sorties.
  addedAfter(k) {
    const done = this.doneSet(k);
    return (this.rec.crater_map.added || []).filter((c) => done.has(c.after_sortie));
  }

  bounds() {
    const b = this.rec.terrain && this.rec.terrain.bounds;
    if (b && b.length === 4) return b;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const { true_x, true_y } = this.col;
    for (const a of Object.values(this.poses)) for (let i = 0; i < a.length; i += this.ncol) {
      x0 = Math.min(x0, a[i + true_x]); x1 = Math.max(x1, a[i + true_x]);
      y0 = Math.min(y0, a[i + true_y]); y1 = Math.max(y1, a[i + true_y]);
    }
    return [x0, y0, x1, y1];
  }
}

// ---------------------------------------------------------------- formatting
export function fmtNum(v, d = 1) {
  if (v === null || v === undefined || v === "") return "–";
  if (typeof v === "boolean") return v ? "on" : "off";
  if (typeof v !== "number") return String(v);
  if (!Number.isFinite(v)) return "NaN";   // kv() rows drop it; never shown as a number
  return Number.isInteger(v) && d <= 1 ? String(v) : v.toFixed(d);
}

// Why a search ended (search_end reason), in words. bound_over_limit flags a
// combined bound over settings.confirm_bound_max_m, shown after the reason.
const SEARCH_REASON = { match: "a matching reading inside the search area", no_readings: "no readings in the search area",
  no_match: "no reading matched", bound_too_large: "the combined position bound was too large to judge" };
export function searchWhy(e, settings) {
  const why = SEARCH_REASON[e.reason] || "";
  if (!e.bound_over_limit) return why;
  const b = e.match_combined_bound95 ?? e.combined_bound95, lim = settings?.confirm_bound_max_m;
  const over = `the two Scouts' combined position bound${b != null ? `, ${fmtNum(b, 1)} m,` : ""} is over the ${lim != null ? `${fmtNum(lim, 1)} m ` : ""}limit`;
  return `${why}; ${over}${e.result === "confirmed" ? ", so the reading may come from another deposit" : ""}`;
}

// Campaign time as "day 3, 14:05" from the first launch.
export function fmtDay(t) {
  t = Math.max(0, t);
  const d = Math.floor(t / 86400), h = Math.floor((t % 86400) / 3600), m = Math.floor((t % 3600) / 60);
  return `day ${d + 1}, ${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

export function fmtHM(s) {
  s = Math.max(0, Math.round(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return `${h} h ${String(m).padStart(2, "0")} m`;
}

export function timeBar(time_s, scale, big = false) {
  const total = Object.values(time_s || {}).reduce((a, b) => a + b, 0);
  const segs = TIME_KINDS.map(([k, word, c]) => {
    const v = (time_s && time_s[k]) || 0;
    return v > 0 ? `<i style="width:${(100 * v) / total}%;background:${c}" title="${word}: ${fmtHM(v)}"></i>` : "";
  }).join("");
  return `<div class="tbar${big ? " big" : ""}" style="width:${Math.min(100, (100 * total) / scale)}%" title="${fmtHM(total)} in all">${segs}</div>`;
}

export function timeLegend(time_s) {
  return `<div class="tlegend">${TIME_KINDS.map(([k, word, c]) =>
    `<span><i class="sw sq" style="--c:${c}"></i>${word} <b>${(((time_s && time_s[k]) || 0) / 3600).toFixed(1)} h</b></span>`).join("")}</div>`;
}

// What a record says is not real yet: this site's stand-in sentence and the
// record's `standins` list, in one line.
export function standinOf(rec) {
  const parts = [];
  if (rec.standin) parts.push(String(rec.standin));
  const si = rec.standins;
  if (Array.isArray(si)) parts.push(...si.map(String));
  else if (si && typeof si === "object") parts.push(...Object.entries(si).map(([k, v]) => `${k}: ${v}`));
  return parts.join(" ") || null;
}

// The 3D and map assets for a run's terrain site: assets/terrain/<site>/ when
// web/build_assets.py --site built them, else the Shoemaker drive area's.
export async function assetsBase(rec) {
  // A run record's ground: built by sim/webprep.py, served by web/serve.py at /grounds/<ground>/.
  if (rec.ground_name && /^[A-Za-z0-9_-]+$/.test(rec.ground_name)) return `/grounds/${rec.ground_name}/`;
  // A camera run's own ground (record `ground`, built by web/build_assets.py
  // --run-ground): what its cameras and lidar saw. Else the site's grid.
  const rid = rec.ground && rec.ground.file && rec.run_id;
  if (rid && /^[A-Za-z0-9_-]+$/.test(rid)) {
    try { if ((await fetch(`assets/terrain/runs/${rid}/meta.json`)).ok) return `assets/terrain/runs/${rid}/`; } catch { /* fall back */ }
  }
  const site = rec.terrain && rec.terrain.site;
  if (site && /^[A-Za-z0-9_-]+$/.test(site) && site !== "shoemaker") {
    try { if ((await fetch(`assets/terrain/${site}/meta.json`)).ok) return `assets/terrain/${site}/`; } catch { /* fall back */ }
  }
  return "assets/terrain/";
}

// The 5 m terrain window under a run, if windows.json lists one.
export async function windowFor(rec, base = "assets/terrain/") {
  try {
    const list = await (await fetch(base + "windows.json")).json();
    const [x0, y0, x1, y1] = rec.terrain.bounds;
    return list.find((w) => w.x0 - w.cell <= x0 && w.y0 - w.cell <= y0 &&
      w.x0 + w.cols * w.cell >= x1 && w.y0 + w.rows * w.cell >= y1) || null;
  } catch { return null; }
}

export function standinBanner(text, tag = "Stand-in") {
  if (!text) return "";
  const esc = String(text).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]);
  return `<div class="standin" role="note"><b>${tag}</b>${esc}</div>`;
}

// A full-height page (#page) fills the window below the header and banners, without scrolling.
export function fitPage() {
  const set = () => {
    const top = document.getElementById("page").getBoundingClientRect().top + scrollY;
    document.documentElement.style.setProperty("--page-top", `${Math.ceil(top)}px`);
  };
  set();
  addEventListener("resize", set);
}

// Every banner a record needs: what is a stand-in or a sensitivity case.
export function bannersOf(rec) {
  return standinBanner(standinOf(rec)) + standinBanner(sensitivityOf(rec.settings), "Sensitivity");
}

// Settings.ground_roughness false: the labelled
// sensitivity case, run ground without its roughness layer. `s` is a record's
// settings or a summary row; an absent column means roughness on.
export const NO_ROUGH_NOTE = "sensitivity case: the run ground has no roughness layer (ground_roughness off), not the default world";
export function sensitivityOf(s) {
  const v = s && s.ground_roughness;
  return v === false || v === "False" || v === "false" ? NO_ROUGH_NOTE : null;
}

export function esc(s) {
  return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}

// ------------------------------------------------------------ sortie window
export const DOCKED = 7;            // pose activity: docked
const PARK_M = 4;                   // display only: Scouts at the dock are drawn this far apart, beside the pad

function lerpPose(a, b, f) {
  let dh = b[2] - a[2];
  dh = Math.atan2(Math.sin(dh), Math.cos(dh));
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + dh * f];
}

// One sortie's time window as a Run (data.js):
// every Scout out during it, sampled on one shared timeline, one rover per
// Scout, so world.js and map.js replay it unchanged. Between its own sorties
// a Scout is parked at the dock. Nothing is re-simulated.
//
// believed: draw each Scout at the pose it believed (the sortie replay page,
// truth behind a reveal); otherwise at its true pose with the estimate drawn
// beside it.
// pipes: {sortie_id: pipeline doc} from loadPipeline. Each pipeline step's
// time becomes a step here, and that step's rover carries what the Scout's
// pipeline produced: rims ([[x_fwd, y_left]], at that step's true pose),
// rimInfo ([[map_row | null, wrong]] per point), particles ([[x, y, w]]), plan
// ([[x, y]]), lidar (the hazard grid string, HAZ_GRID) and range (the logged
// range image, cm). See loadPipeline.
export class FleetRun extends Run {
  constructor(cr, s, { believed = false, pipes = {} } = {}) {
    const T0 = s.t_start, T1 = s.t_end, c = cr.col, d = cr.rec.dock;
    const over = cr.rec.sorties.filter((x) => x.t_start < T1 && x.t_end > T0);
    const scouts = [s.scout, ...[...new Set(over.map((x) => x.scout))].filter((a) => a !== s.scout).sort()];
    const rowsOf = Object.fromEntries(over.map((x) => [x.sortie_id, cr.rows(x.sortie_id)]));
    const tset = new Set([T0, T1]);
    for (const rows of Object.values(rowsOf)) for (const r of rows) if (r[c.t] >= T0 && r[c.t] <= T1) tset.add(r[c.t]);
    // Pipeline steps, per Scout, in time order; each one's time is a step.
    const pipe = {};
    for (const x of over) {
      const doc = pipes[x.sortie_id];
      if (!doc) continue;
      for (const st of doc.steps) {
        (pipe[x.scout] ||= []).push(st);
        if (st.t >= T0 && st.t <= T1) tset.add(st.t);
      }
    }
    for (const a in pipe) pipe[a].sort((p, q) => p.t - q.t);
    const times = [...tset].sort((a, b) => a - b);
    const park = (i) => [d.x - PARK_M * (i + 1), d.y - PARK_M, 0];

    const sample = (a, i, t) => {
      const so = over.find((x) => x.scout === a && x.t_start <= t && t <= x.t_end);
      const rows = so && rowsOf[so.sortie_id];
      if (!rows || !rows.length) {
        const p = park(i);
        return { tru: p, est: p, b: 0.3, act: DOCKED, energy: null, sortie: null };
      }
      let lo = 0, hi = rows.length - 1;
      if (t <= rows[0][c.t]) hi = 0;
      else while (lo < hi) { const m = (lo + hi + 1) >> 1; if (rows[m][c.t] <= t) lo = m; else hi = m - 1; }
      const r0 = rows[lo], r1 = rows[Math.min(lo + 1, rows.length - 1)];
      const span = r1[c.t] - r0[c.t], f = span > 0 ? Math.min(1, Math.max(0, (t - r0[c.t]) / span)) : 0;
      const tru = lerpPose([r0[c.true_x], r0[c.true_y], r0[c.true_heading]], [r1[c.true_x], r1[c.true_y], r1[c.true_heading]], f);
      const est = lerpPose([r0[c.est_x], r0[c.est_y], r0[c.true_heading]], [r1[c.est_x], r1[c.est_y], r1[c.true_heading]], f);
      return { tru, est, b: r0[c.bound95] + (r1[c.bound95] - r0[c.bound95]) * f, act: r1[c.activity],
        energy: r0[c.energy_kwh] + (r1[c.energy_kwh] - r0[c.energy_kwh]) * f, sortie: so };
    };
    // The latest pipeline step at or before t, inside the Scout's own sortie.
    const pipeAt = (a, t, so) => {
      const L = pipe[a];
      if (!L || !so) return null;
      let lo = 0, hi = L.length - 1, k = -1;
      while (lo <= hi) { const m = (lo + hi) >> 1; if (L[m].t <= t) { k = m; lo = m + 1; } else hi = m - 1; }
      return k >= 0 && L[k].t >= so.t_start ? L[k] : null;
    };

    const poses = { truth: {}, believed: {} };
    for (const a of scouts) { poses.truth[a] = []; poses.believed[a] = []; }
    const steps = times.map((t) => {
      const rovers = {}, info = {};
      scouts.forEach((a, i) => {
        const q = sample(a, i, t);
        const ps = pipeAt(a, t, q.sortie);
        const rims = ps ? ps.rims : [];
        rovers[a] = { true_pose: q.tru, estimate: q.est.slice(0, 2), odom_pose: q.est, sigma: q.b, nav_on: true,
          rims: rims.map((p) => [p[0], p[1]]), rimInfo: rims.map((p) => [p[2], p[3]]),
          particles: ps ? ps.particles : [], plan: ps ? ps.plan : null, lidar: ps ? ps.lidar : null, range: ps ? ps.range : null, pipeT: ps ? ps.t : null,
          mapAt: ps ? ps.mapAt : null, steep: ps ? ps.steep : null };
        info[a] = { act: q.act, energy: q.energy, sortie: q.sortie };
        poses.truth[a].push(q.tru);
        poses.believed[a].push(q.est);
      });
      return { t, rovers, info };
    });
    super({ run_id: `${cr.rec.run_id}:${s.sortie_id}`, steps, truth: { ice: cr.rec.truth.ice } }, "");
    this.agencies = scouts;
    this.tracks = {};
    for (const a of scouts) this.tracks[a] = { truth: poses.truth[a].map((p) => p.slice(0, 2)),
      est: poses.believed[a].map((p) => p.slice(0, 2)), odom: poses.believed[a].map((p) => p.slice(0, 2)) };
    this.poses = poses;
    this.cr = cr;
    this.sortie = s;
    this.over = over;
    this.hasPipeline = Object.keys(pipe).length > 0;
    this.hasParticles = this.hasPipeline;
    const doc = Object.values(pipes)[0];
    this.lidarGrid = doc ? doc.lidar_grid : null;
    this.pipelineNote = doc ? doc.standin || doc.note || null : null;
    this.pipelineStandin = !!(doc && doc.standin);
    this.showTruth(!believed);
    this._finds = new Map();
  }

  showTruth(on) {
    const P = on ? this.poses.truth : this.poses.believed;
    for (const a of this.agencies) this.steps.forEach((st, k) => { st.rovers[a].true_pose = P[a][k]; });
  }

  // The ice map as the Scouts had logged it by step k, every Scout's finds
  // with their status. world.js draws each with its 95% bound.
  findsAt(k) {
    if (this._finds.has(k)) return this._finds.get(k);
    // Pose times are float32 (poses.bin): at campaign times near 3e5 s a step
    // lands up to ~0.06 s before the float64 event it was logged at, so an
    // event counts from the step whose time is within T_EPS_S of it.
    const T = this.times[k] + T_EPS_S;
    const list = this.cr.findsFrom(this.cr.iceEvents.filter((e) => e.t <= T)).map((f) => ({
      find_id: f.find_id, agency: f.scout, x: f.est[0], y: f.est[1], sigma: f.bound95, status: f.status, checks: [],
      reading: f.reading_wt, sortie_id: f.sortie_id, searches: f.searches, drill: f.drill, tx: f.x, ty: f.y,
      target: f.confirm_est || null,   // where a drill aims (search_end confirm_est)
    }));
    this._finds.set(k, list);
    return list;
  }
}

// Per-step pipeline data for some sorties, served as steps/<sortie_id>.bin
// + .json. Returns {sortie_id: doc}, doc =
// {steps: [{t, rims: [[fwd, left, map_row | null, wrong]], particles: [[x, y, w]],
// plan: [[x, y]], haz: [[fwd, left, kind]], range: Uint16Array (rows x cols, cm),
// lidar: hazard grid string (see HAZ_GRID)}], lidar_grid, standin}. A sortie
// without data is left out.
// HAZ_GRID: the lidar's hazard cells (0.5 m, 2-25 m ahead, 15 m each side)
// as one char per cell, row-major (i forward, j left):
// 0 not seen, 1 seen by the lidar with no hazard, 2 crater floor, 3 slope no
// heading may cross or rock, 4 slope some heading may cross (merged map only).
export const HAZ_GRID = { cell_m: 0.5, fwd0_m: 2, half_width_m: 15, nx: 46, ny: 60 };
const HAZ_KIND_CELL = { 0: 2, 1: 3, 2: 3 };   // steps.npz haz_kind: 0 crater, 1 slope, 2 rock
// steps.npz map_v: 1 crater, 2 rock, 3 slope no heading may cross, 4 slope some heading may cross.
const MAP_VERDICT_CELL = { 1: 2, 2: 3, 3: 3, 4: 4 };
// steep_why codes.
export const STEEP_WHY = ["never_in_band", "shadow", "too_sparse", "under_read", "judged", "orbital", "lidar_steep", "lidar_crater"];
// One number per merged-map cell [i, j] (world cell floor(x / c), floor(y / c)).
export const mapKey = (i, j) => (i + 1048576) * 2097152 + (j + 1048576);
export const mapCell = (key) => [Math.floor(key / 2097152) - 1048576, (key % 2097152) - 1048576];
const TYPED = { float32: Float32Array, int32: Int32Array, uint16: Uint16Array, uint8: Uint8Array };
export async function loadPipeline(cr, sortieIds) {
  let index;
  try {
    const r = await fetch(`${cr.dir}steps/index.json`);
    if (!r.ok) return {};
    index = await r.json();
  } catch { return {}; }
  const el = index.lidar_el_deg.map((d) => (d * Math.PI) / 180), az = index.lidar_az_deg.map((d) => (d * Math.PI) / 180);
  const g = { ...HAZ_GRID, el_deg: index.lidar_el_deg, az_deg: index.lidar_az_deg };
  const tol = (cr.rec.settings && cr.rec.settings.cam_match_tol_m) ?? 1.0;   // settings.cam_match_tol_m
  const out = {};
  await Promise.all(sortieIds.filter((sid) => index.sorties.includes(sid)).map(async (sid) => {
    const [mr, br] = await Promise.all([fetch(`${cr.dir}steps/${encodeURIComponent(sid)}.json`), fetch(`${cr.dir}steps/${encodeURIComponent(sid)}.bin`)]);
    if (!mr.ok || !br.ok) return;
    const meta = await mr.json(), buf = await br.arrayBuffer();
    const A = {};
    for (const [name, [dtype, shape, off]] of Object.entries(meta)) {
      A[name] = { a: new TYPED[dtype](buf, off, shape.reduce((p, q) => p * q, 1)), shape };
    }
    const K = A.step.shape[0], NP = A.particles.shape[1], [LR, LC] = A.lidar.shape.slice(1);
    // The lidar's merged map, what the Scout plans on, rebuilt by replaying
    // its per-step verdict changes (map_*). Without them, cells show each
    // scan's own verdicts.
    const merged = !!A.map_o, mc = index.map_cell_m ?? 0.5;
    const apply = (m, k) => {
      for (let q = A.map_o.a[k]; q < A.map_o.a[k + 1]; q++) {
        const key = mapKey(A.map_ij.a[2 * q], A.map_ij.a[2 * q + 1]), v = A.map_v.a[q];
        if (v) m.set(key, v); else m.delete(key);
      }
    };
    const live = new Map();                   // the map as the loop below reaches each step
    const view = { k: -1, m: new Map() };     // mapAt's own replay, for the satellite map
    const mapAt = (k) => {
      if (k < view.k) { view.k = -1; view.m = new Map(); }
      for (let kk = view.k + 1; kk <= k; kk++) apply(view.m, kk);
      view.k = k;
      return view.m;
    };
    // Steps onto ground truly over 15 deg, with why.
    const steep = [];
    if (A.steep) for (let i = 0; i < A.steep.shape[0]; i++) {
      const o = 5 * i, k = A.steep.a[o];
      steep.push({ k, t: A.step.a[k * 12], x: A.steep.a[o + 1], y: A.steep.a[o + 2], deg: A.steep.a[o + 3], lola: A.steep.a[o + 4],
        why: STEEP_WHY[A.steep_why.a[i]] });
    }
    const steps = [];
    for (let k = 0; k < K; k++) {
      const S = A.step.a.subarray(k * 12, k * 12 + 12);
      const ex = S[4], ey = S[5];
      const particles = [];
      for (let i = 0; i < NP; i++) { const o = (k * NP + i) * 3; particles.push([ex + A.particles.a[o], ey + A.particles.a[o + 1], A.particles.a[o + 2]]); }
      const rims = [];
      for (let i = A.rim_o.a[k]; i < A.rim_o.a[k + 1]; i++) {
        // The filter pairs every rim with its nearest map crater (rim_map). A rim
        // counts as on a map crater when that edge is within cam_match_tol_m (rim_map_m).
        const m = A.rim_map.a[i], on = m >= 0 && (!A.rim_map_m || A.rim_map_m.a[i] <= tol);
        rims.push([A.rims.a[2 * i], A.rims.a[2 * i + 1], on ? m : null, A.rim_wrong.a[i] === 1]);
      }
      const plan = [];
      for (let i = A.plan_o.a[k]; i < A.plan_o.a[k + 1]; i++) plan.push([A.plan.a[2 * i], A.plan.a[2 * i + 1]]);
      const range = A.lidar.a.subarray(k * LR * LC, (k + 1) * LR * LC);
      // The grid: cells a return fell in are seen; hazard cells take their kind.
      const cells = new Uint8Array(g.nx * g.ny);
      const cell = (f, l) => { const i = Math.floor((f - g.fwd0_m) / g.cell_m), j = Math.floor((l + g.half_width_m) / g.cell_m); return i >= 0 && i < g.nx && j >= 0 && j < g.ny ? i * g.ny + j : -1; };
      for (let r = 0; r < LR; r++) for (let c = 0; c < LC; c++) {
        const cm = range[r * LC + c];
        if (!cm) continue;
        const d = (cm / 100) * Math.cos(el[r]), q = cell(d * Math.cos(az[c]), d * Math.sin(az[c]));
        if (q >= 0 && !cells[q]) cells[q] = 1;
      }
      const haz = [];
      for (let i = A.haz_o.a[k]; i < A.haz_o.a[k + 1]; i++) {
        const f = A.haz.a[2 * i], l = A.haz.a[2 * i + 1], kind = A.haz_kind.a[i];
        haz.push([f, l, kind]);
        const q = cell(f, l);
        if (!merged && q >= 0) cells[q] = Math.max(cells[q], HAZ_KIND_CELL[kind]);
      }
      if (merged) {
        // Each grid cell takes the merged map's verdict at its centre, placed from the
        // step's true pose as the drawing places it.
        apply(live, k);
        const x = S[1], y = S[2], c = Math.cos(S[3]), s = Math.sin(S[3]);
        for (let i = 0; i < g.nx; i++) for (let j = 0; j < g.ny; j++) {
          const f = g.fwd0_m + (i + 0.5) * g.cell_m, l = -g.half_width_m + (j + 0.5) * g.cell_m;
          const v = live.get(mapKey(Math.floor((x + f * c - l * s) / mc), Math.floor((y + f * s + l * c) / mc)));
          if (v) cells[i * g.ny + j] = MAP_VERDICT_CELL[v];
        }
      }
      steps.push({ t: S[0], est_heading: S[6], goal: [S[10], S[11]], rims, particles, plan, haz, range, lidar: String.fromCharCode(...cells.map((v) => 48 + v)),
        mapAt: merged ? () => mapAt(k) : null, steep });
    }
    out[sid] = { steps, lidar_grid: { ...g, rows: LR, cols: LC, merged, map_cell_m: mc }, standin: index.standin || null, steep };
  }));
  return out;
}

// A sortie runs kilometres past the 1 km drive area. Outside it, heights come
// from the real LOLA backdrops, lowered exactly as world.js draws them
// (buildBackdrop: 0.5 m plus r^2 / 2R), so the Scouts sit on the drawn ground.
// Call before World is built: a 5 m window outside the near backdrop takes
// the near backdrop's place (world.js buildBackdrop draws it).
export async function groundEverywhere(terrain, rec) {
  const m = terrain.meta;
  const win = await windowFor(rec);
  if (win) {
    const n = m.backdrop_near;
    const inside = n && win.x0 >= n.x0 && win.y0 >= n.y0 && win.x0 + win.cols * win.cell <= n.x0 + n.cols * n.cell &&
      win.y0 + win.rows * win.cell <= n.y0 + n.rows * n.cell;
    if (!inside) m.backdrop_near = win;
  }
  const near = await terrain.loadBackdrop("backdrop_near"), far = await terrain.loadBackdrop("backdrop");
  const ox = m.x0 + 0.5 * (m.cols - 1) * m.cell, oy = m.y0 + 0.5 * (m.rows - 1) * m.cell;
  const R = (m.display && m.display.moon_radius_m) || 1737400;
  const x1 = m.x0 + (m.cols - 1) * m.cell, y1 = m.y0 + (m.rows - 1) * m.cell;
  const inner = terrain.heightAt.bind(terrain);
  terrain.heightAt = (x, y) => {
    if (x >= m.x0 && x <= x1 && y >= m.y0 && y <= y1) return inner(x, y);
    const drop = 0.5 + ((x - ox) ** 2 + (y - oy) ** 2) / (2 * R);
    if (near && near.contains(x, y)) return near.at(x, y) - drop;
    if (far && far.contains(x, y)) return far.at(x, y) - drop;
    return inner(x, y);
  };
  return { near, far };
}
