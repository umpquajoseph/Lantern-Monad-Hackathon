"""One campaign run with sampled navigation (docs/campaign-spec.md, part 1).

    python -m sim.campaign --seed 42                 # one run, defaults (3 Scouts x 16 sorties)
    python -m sim.campaign --seed 42 --set n_scouts=1 check_policy=p95

A run is (world seed, Settings). It writes, under
data/campaigns/<batch_id>/<run_id>/, `record.json` and `poses.npz`, exactly
as docs/handoffs.md "Campaign simulator" says.

How a run works:

- The world (terrain window, true craters, the Scouts' starting map, hidden
  ice, drift, dock registration error) is drawn from the seed alone, so every
  design choice runs on the same worlds. Until part 3's `campaign_world`
  lands, `standin_world` builds it on the Shoemaker LOLA tile.
- The dock launches Scouts in turn. Each sortie is stepped along its plan in
  `reading_spacing_m` steps: descent corridor, searches and drills, survey
  lanes, return. The plan and the Scout's estimate live in the map frame;
  the true position is the estimate minus the Scout's hidden error.
- Position error is sampled, never computed by a filter (draft 4.2): after a
  fix the error is drawn from C23 Table 2 (trajectory 1 on a wrong match,
  2 and 3 pooled otherwise) and grows by drift_frac per metre driven.
- A sortie's results reach the shared maps when it docks; a lost Scout's
  at the time it is lost, or never (Settings.lost_data_relayed). Sorties
  that are out at the same time plan on the maps as they stood at their
  launch.

Random streams are keyed by (seed, purpose, Scout, sortie number), so the
same Scout's n-th sortie meets the same faults and draws under every design
choice.
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import os
import time
from collections import deque
from dataclasses import asdict, dataclass, fields, replace as dc_replace
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from scipy.stats import norm

from sim.settings import Settings, WorldRanges, sources
from sim.orbital_map import orbital_map   # the Scouts' starting map, shared with every camera run
from sim.footprint import severity, grad_from_slope   # the Scout's slope limits by heading

from sim import crossing as X              # part 2: cross-checks and crater merging

try:
    from sim.terrain import campaign_world  # part 3
except ImportError:
    campaign_world = None

from sim.terrain import DATA, LOLA_PX, LOLA_SHOEMAKER, LOLA_X_LEFT, LOLA_Y_TOP

FORMAT = "campaign-record/1"
CAMPAIGN_DIR = DATA / "campaigns"
ACT = {"descent": 0, "survey": 1, "return": 2, "check": 3, "reading": 4, "drill": 5,
       "search": 6, "docked": 7, "waiting": 8}
# Radial 95th percentile of a 2-D isotropic Gaussian, in units of its 1-sigma:
# sqrt(chi2_2(0.95)) = sqrt(-2 ln 0.05). Mathematics, not a setting.
K95_2D = math.sqrt(-2.0 * math.log(0.05))
POSE_COLS = ["t", "true_x", "true_y", "true_heading", "est_x", "est_y", "bound95", "energy_kwh", "activity"]


def rnd(x, nd=3):
    return None if x is None else round(float(x), nd)


def drill_xy(f):
    """Where a confirmed find is drilled: its confirmed position, the find
    and the matching reading fused by their bounds (crossing.
    judge_search_detail, stored by the dock as confirm_est), or the find's
    own est when there is none. Draft 4.4: a drill is for "a deposit
    already located twice"."""
    return f.get("confirm_est") or f["est"]


def rng_for(seed: int, *key: int) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence([int(seed), *map(int, key)]))


# ======================================================================= world

@dataclass
class World:
    site: str
    file: str
    x0: float               # centre of cell [0, 0], rows run north
    y0: float
    cell: float
    height: np.ndarray      # (H, W) float32
    slope: np.ndarray       # (H, W) degrees
    floor: np.ndarray       # (H, W) bool, PSR floor (stand-in: see standin_world)
    craters: np.ndarray     # (N, 3) true craters [x, y, d], detectable sizes only
    map_start: np.ndarray   # (M, 3) the Scouts' starting map
    dock: tuple             # true dock position
    draws: dict             # every WorldRanges draw, plus dock_reg_err
    ice: list               # hidden deposits [{x, y, radius, peak}]
    standin: str | None = None
    map_index: np.ndarray | None = None   # (M,) row of craters each map_start row stands for
    region: np.ndarray | None = None      # (H, W) bool, the ground a Scout can survey for ice: deposits lie in it, lanes are planned in it

    @property
    def bounds(self):
        h, w = self.height.shape
        c = self.cell
        return [self.x0 - c / 2, self.y0 - c / 2, self.x0 + (w - 0.5) * c, self.y0 + (h - 0.5) * c]


_TIF_CACHE: dict = {}


def _shoemaker_window(row0, col0, n):
    key = (row0, col0, n)
    if key not in _TIF_CACHE:
        import tifffile
        z = tifffile.imread(str(LOLA_SHOEMAKER).format("surf"))[row0:row0 + n, col0:col0 + n]
        sl = tifffile.imread(str(LOLA_SHOEMAKER).format("slp"))[row0:row0 + n, col0:col0 + n]
        # Flip so rows run north (docs/handoffs.md, Step 2).
        _TIF_CACHE[key] = (np.ascontiguousarray(z[::-1]).astype(np.float32),
                           np.ascontiguousarray(sl[::-1]).astype(np.float32))
    return _TIF_CACHE[key]


def draw_world_values(seed: int, ranges: WorldRanges, rng) -> dict:
    """Every WorldRanges draw for this seed, in a fixed order."""
    lo, hi = ranges.crater_n_ge10_per_km2
    d = {
        "crater_n_ge10_per_km2": float(math.exp(rng.uniform(math.log(lo), math.log(hi)))),
        "orbital_map_min_d_m": float(ranges.orbital_map_min_d_m),
        "missing_share_large": float(rng.uniform(*ranges.missing_share_large)),
        "n_deposits": int(rng.integers(ranges.n_deposits[0], ranges.n_deposits[1] + 1)),
        "drift_frac": float(rng.uniform(*ranges.drift_frac)),
        "dock_reg_sigma_m": float(rng.uniform(*ranges.dock_reg_sigma_m)),
    }
    d["dock_reg_err"] = [float(v) for v in rng.normal(0.0, d["dock_reg_sigma_m"], 2)]
    return d


def standin_world(seed: int, s: Settings, ranges: WorldRanges) -> World:
    """Shoemaker LOLA window with seeded craters and ice. Stand-in for part 3.

    The window is not PSR floor. The dock sits 300 m inside the
    west edge; "floor" is every cell at least descent_m from the dock and
    50 m inside the window, so the descent corridor is about descent_m long.
    """
    rng = rng_for(seed, 0)
    row0, col0, n = s.standin_window_px
    z, sl = _shoemaker_window(row0, col0, n)
    cell = LOLA_PX
    x0 = LOLA_X_LEFT + cell * (col0 + 0.5)
    y0 = LOLA_Y_TOP - cell * (row0 + n - 0.5)     # after the flip, row 0 is the south edge
    size = n * cell
    dock = (x0 + 300.0, y0 + size / 2)
    jj, ii = np.meshgrid(np.arange(n), np.arange(n))
    gx, gy = x0 + jj * cell, y0 + ii * cell
    margin = 50.0
    floor = ((np.hypot(gx - dock[0], gy - dock[1]) >= s.descent_m)
             & (gx > x0 + margin) & (gx < x0 + size - margin)
             & (gy > y0 + margin) & (gy < y0 + size - margin))

    draws = draw_world_values(seed, ranges, rng)
    # Craters: truncated power law N(>D) = n10 (D/10)^-b over detectable sizes.
    b, dmin, dmax = s.standin_crater_sfd_b, s.standin_crater_d_min_m, s.standin_crater_d_max_m
    area_km2 = (size / 1000.0) ** 2
    n_tot = draws["crater_n_ge10_per_km2"] * area_km2 * ((dmin / 10) ** -b - (dmax / 10) ** -b)
    nc = int(rng.poisson(n_tot))
    u = rng.random(nc)
    a_, b_ = dmin ** -b, dmax ** -b
    d = (a_ - u * (a_ - b_)) ** (-1.0 / b)
    xy = rng.uniform(0, size, (nc, 2)) + [x0 - cell / 2, y0 - cell / 2]
    craters = np.column_stack([xy, d])
    # sim/orbital_map.py: the one map cut and its orbital position and size error.
    map_start, in_map, _ = orbital_map(craters, rng, ranges, missing_share_large=draws["missing_share_large"])

    # Hidden ice: inside the floor, within survey reach of the descent end:
    # the stand-in's survey region, where its lanes are planned too.
    route = descent_route_cached(z, sl, floor, x0, y0, cell, dock, s.pitch_limit_deg, s.roll_limit_deg)
    ex, ey = route[-1]
    region = floor & (np.hypot(gx - ex, gy - ey) <= s.survey_reach_m)
    ice = []
    tries = 0
    while len(ice) < draws["n_deposits"] and tries < 10000:
        tries += 1
        r, th = s.survey_reach_m * math.sqrt(rng.random()), rng.uniform(0, 2 * math.pi)
        x, y = ex + r * math.cos(th), ey + r * math.sin(th)
        j, i = int(round((x - x0) / cell)), int(round((y - y0) / cell))
        if not (0 <= i < n and 0 <= j < n and floor[i, j]):
            continue
        ice.append({"x": x, "y": y, "radius": float(rng.uniform(*ranges.deposit_radius_m)),
                    "peak": float(rng.uniform(*ranges.deposit_peak_wt))})
    from sim.terrain import clear_dock
    craters, map_start, in_map = clear_dock(craters, map_start, in_map, dock, ranges.dock_clear_m)
    return World(site="shoemaker", file="shoemaker_5m_window.npz", x0=x0, y0=y0, cell=cell,
                 height=z, slope=sl, floor=floor, craters=craters, map_start=map_start, dock=dock,
                 draws=draws, ice=ice, map_index=np.flatnonzero(in_map), region=region,
                 standin="world: Shoemaker LOLA 5 m window, not PSR floor; seeded craters 7.5-20 m "
                         "(sim/campaign.py standin_world, site 'shoemaker')")


def make_world(seed: int, s: Settings, ranges: WorldRanges, site: str | None = None) -> World:
    site = site or s.site
    if site == "shoemaker":
        return standin_world(seed, s, ranges)
    if campaign_world is not None:
        w = campaign_world(site, seed, ranges)
        if not isinstance(w, World):   # part 3's own type: copy the fields we read
            w = World(**{f.name: getattr(w, f.name) for f in fields(World) if hasattr(w, f.name)})
        return w
    raise ValueError(f"site {site!r}: sim.terrain.campaign_world is missing")


_ROUTE_CACHE: dict = {}


def descent_route_cached(z, slope, floor, x0, y0, cell, dock, pitch_deg, roll_deg, blocked=None):
    """Route per (terrain, dock), cached in memory and on disk so batch
    workers load it instead of each building the grid graph (a few hundred
    MB at its peak on a 6 km window). blocked: cells it may not enter
    (crater_block)."""
    import hashlib
    h = hashlib.sha1()
    for arr in (slope, floor, z):
        h.update(np.ascontiguousarray(arr).tobytes())
    h.update(json.dumps(["by_heading", float(x0), float(y0), float(cell), list(map(float, dock)),
                         float(pitch_deg), float(roll_deg)]).encode())
    if blocked is not None:
        h.update(b"blocked")
        h.update(np.packbits(blocked).tobytes())
    key = h.hexdigest()[:16]
    if key in _ROUTE_CACHE:
        return _ROUTE_CACHE[key]
    path = CAMPAIGN_DIR / "_routes" / f"{key}.json"
    if path.exists():
        route = [tuple(p) for p in json.loads(path.read_text(encoding="utf-8"))]
    else:
        route = descent_route(slope, z, floor, x0, y0, cell, dock, pitch_deg, roll_deg, blocked)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(route), encoding="utf-8")
        os.replace(tmp, path)
    _ROUTE_CACHE[key] = route
    return route


def _slope_graph(slope, height, cell, pitch_deg, roll_deg, force=None, blocked=None):
    """8-neighbour grid graph (CSR): an edge joins two cells when both are
    within the Scout's slope limits along it (pitch along the edge, roll
    across it; sim/footprint.py severity). The slope is the product's (LOLA
    5 m), its direction the height grid's. Pitch and roll are the same both
    ways along an edge, so the graph stays undirected. blocked: cells no
    edge enters (crater_block), except force."""
    from scipy.sparse import coo_matrix
    h, w = slope.shape
    gx, gy = grad_from_slope(slope, height, cell)
    tp, tr = math.tan(math.radians(pitch_deg)), math.tan(math.radians(roll_deg))
    idx = np.arange(h * w).reshape(h, w)
    rows, cols, wts = [], [], []
    for oi, oj in ((0, 1), (1, 0), (1, 1), (1, -1)):
        ok = severity(gx, gy, math.atan2(oi, oj), tp, tr) <= 1.0   # rows y, columns x
        if blocked is not None:
            ok &= ~blocked
        if force is not None:
            ok[force] = True
        a = idx[max(0, -oi):h - max(0, oi), max(0, -oj):w - max(0, oj)]
        bb = idx[max(0, oi):h - max(0, -oi) if oi <= 0 else h, max(0, oj):w - max(0, -oj) if oj <= 0 else w]
        a_ok = ok[max(0, -oi):h - max(0, oi), max(0, -oj):w - max(0, oj)]
        b_ok = ok.ravel()[bb.ravel()].reshape(bb.shape)
        m = a_ok & b_ok
        rows.append(a[m]); cols.append(bb[m])
        wts.append(np.full(m.sum(), cell * math.hypot(oi, oj)))
    r = np.concatenate(rows).astype(np.int32); c = np.concatenate(cols).astype(np.int32)
    wt = np.concatenate(wts).astype(np.float32)
    del rows, cols, wts
    return coo_matrix((wt, (r, c)), shape=(h * w, h * w)).tocsr()


def entry_tree_cached(slope, height, x0, y0, cell, entry, pitch_deg, roll_deg, blocked=None):
    """Driving distance (m) and shortest-path predecessor of every cell from
    the floor entry, within the slope limits by heading, entering no blocked
    cell (crater_block). Cached on disk like the route."""
    import hashlib
    from scipy.sparse.csgraph import dijkstra
    hs = hashlib.sha1(np.ascontiguousarray(slope).tobytes())
    hs.update(np.ascontiguousarray(height).tobytes())
    hs.update(json.dumps(["entry_tree_by_heading", float(x0), float(y0), float(cell), list(map(float, entry)),
                          float(pitch_deg), float(roll_deg)]).encode())
    if blocked is not None:
        hs.update(b"blocked")
        hs.update(np.packbits(blocked).tobytes())
    key = hs.hexdigest()[:16]
    if key in _ROUTE_CACHE:
        return _ROUTE_CACHE[key]
    path = CAMPAIGN_DIR / "_routes" / f"{key}_entry.npz"
    if path.exists():
        d = np.load(path)
        out = (d["dist"], d["pred"])
    else:
        h, w = slope.shape
        ei = min(max(int(round((entry[1] - y0) / cell)), 0), h - 1)
        ej = min(max(int(round((entry[0] - x0) / cell)), 0), w - 1)
        g = _slope_graph(slope, height, cell, pitch_deg, roll_deg, force=(ei, ej), blocked=blocked)
        dist, pred = dijkstra(g, directed=False, indices=ei * w + ej, return_predecessors=True)
        del g
        out = (dist.astype(np.float32).reshape(h, w), pred.astype(np.int32))
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{key}_entry.{os.getpid()}.tmp.npz")
        np.savez(tmp, dist=out[0], pred=out[1])
        os.replace(tmp, path)
    _ROUTE_CACHE[key] = out
    return out


def descent_route(slope, height, floor, x0, y0, cell, dock, pitch_deg, roll_deg, blocked=None):
    """Shortest path on the 5 m grid from the dock to the nearest floor cell,
    within the slope limits by heading (8-neighbour Dijkstra, _slope_graph).
    Returns the waypoints [(x, y), ...], about every 25 m, dock first, floor
    entry last."""
    from scipy.sparse.csgraph import dijkstra
    h, w = slope.shape
    di, dj = int(round((dock[1] - y0) / cell)), int(round((dock[0] - x0) / cell))
    idx = np.arange(h * w).reshape(h, w)
    g = _slope_graph(slope, height, cell, pitch_deg, roll_deg, force=(di, dj), blocked=blocked)
    dist, pred = dijkstra(g, directed=False, indices=idx[di, dj], return_predecessors=True)
    del g
    dist_f = np.where(floor.ravel() & np.isfinite(dist), dist, np.inf)
    end = int(np.argmin(dist_f))
    if not np.isfinite(dist_f[end]):
        raise RuntimeError("no slope-feasible route from the dock to the floor")
    path = [end]
    while path[-1] != idx[di, dj]:
        path.append(int(pred[path[-1]]))
    path = path[::-1]
    pts = [(x0 + (p % w) * cell, y0 + (p // w) * cell) for p in path]
    keep = pts[::5]
    if keep[-1] != pts[-1]:
        keep.append(pts[-1])
    keep[0] = (float(dock[0]), float(dock[1]))
    return [(float(x), float(y)) for x, y in keep]


def crater_keepout_m(s: Settings, ranges: WorldRanges) -> float:
    """How far outside a mapped crater's rim routes stay: crater_keepout_sigma
    1-sigma map position errors plus half the Scout's width (sim/settings.py
    DriveModel.crater_keepout_sigma)."""
    from sim.settings import DriveModel
    d = DriveModel()
    return (d.crater_keepout_sigma * ranges.orbital_pos_err_px * ranges.orbital_dem_px_m
            + s.track_m / 2 + d.wheel_width_m / 2)


def crater_block(rows, xc, yc, margin):
    """Bool grid over cell centres xc (columns, ascending) x yc (rows,
    ascending): within a mapped crater's radius plus margin of its centre.
    rows: (N, 3) x, y, diameter."""
    xc, yc = np.asarray(xc, float), np.asarray(yc, float)
    out = np.zeros((len(yc), len(xc)), bool)
    for x, y, d in np.asarray(rows, float).reshape(-1, 3):
        r = d / 2 + margin
        j0, j1 = np.searchsorted(xc, x - r, side="left"), np.searchsorted(xc, x + r, side="right")
        i0, i1 = np.searchsorted(yc, y - r, side="left"), np.searchsorted(yc, y + r, side="right")
        if j1 <= j0 or i1 <= i0:
            continue
        out[i0:i1, j0:j1] |= np.hypot(xc[None, j0:j1] - x, yc[i0:i1, None] - y) <= r
    return out


# =================================================================== the model

def e95_rows(rows, z):
    """Draft 4.2: 95th percentile of a row = mean + z * s.d."""
    return [m + z * sd for m, sd in rows]


@lru_cache(maxsize=4096)
def _e95_mix_cached(p_milli: int, good: tuple, wrong: tuple) -> float:
    p = p_milli / 1000.0

    def cdf(x):
        g = sum(norm.cdf((x - m) / sd) for m, sd in good) / len(good)
        return (1 - p) * g + p * norm.cdf((x - wrong[0]) / wrong[1])

    lo, hi = 0.0, 100.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if cdf(mid) < 0.95:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def e95_mix(p: float, s: Settings) -> float:
    """95th percentile of the error just after a fix, if a share p of fixes are
    wrong matches: normal mixture of the C23 rows (draft 4.2's normal reading)."""
    return _e95_mix_cached(int(round(min(max(p, 0.0), 1.0) * 1000)), tuple(s.fix_err_good),
                           tuple(s.fix_err_wrong_match))


def fixed_spacing(s: Settings) -> float:
    """'fixed' policy: one spacing for the whole campaign (spacing_status)."""
    return spacing_status(s)["spacing_m"]


def spacing_status(s: Settings) -> dict:
    """The 'fixed' spacing, by draft 4.2's rule e(d) = e_fix + drift_frac * d
    against drill_limit_m, and how it was reached. Settings.fixed_row picks
    e_fix (or, for 'a24_growth', the growth allowed between fixes). Below
    check_min_spacing_m the spacing is that floor (spacing_floored); when
    e_fix is at or above drill_limit_m no spacing keeps the limit
    (no_achievable_spacing) and the run goes on at the floor."""
    if s.fixed_row == "a24_growth":
        sp, e95 = s.a24_growth_m / s.drift_frac, None
    else:
        e95 = _fixed_e_fix(s)
        sp = (s.drill_limit_m - e95) / s.drift_frac
    floored = not sp > s.check_min_spacing_m
    return {"fixed_row": s.fixed_row, "e_fix_m": rnd(e95, 3), "e_fix_stored_m": rnd(stored_e_fix(s), 3),
            "rule_spacing_m": rnd(sp, 2),
            "spacing_m": s.check_min_spacing_m if floored else sp, "spacing_floored": bool(floored),
            "no_achievable_spacing": bool(e95 is not None and e95 >= s.drill_limit_m)}


def e_fix_own(s: Settings) -> float:
    """The site's own 95th-pct error just after a fix (Settings.fix_e95_own_m).
    No default: a site without a calibrated value raises."""
    v = dict(s.fix_e95_own_m).get(s.site)
    if v is None:
        raise ValueError(f"no fix_e95_own_m for site {s.site!r}: calibrate it (python -m sim.fix_e95 on that "
                         f"site's camera runs) before a 'fixed' run with fixed_row 'own'")
    return float(v)


def stored_e_fix(s: Settings) -> float:
    """e_fix of the stored bound e(d) just after a fix (draft 4.2): the e_fix
    of the run's own fixed_row. 'a24_growth' names no e_fix, so it stores the
    C23 false-match row's (the draft's e_fix at its 79 m spacing; assumed)."""
    if s.fixed_row == "a24_growth":
        return e95_rows([s.fix_err_wrong_match], s.fix_z95)[0]
    return _fixed_e_fix(s)


def _fixed_e_fix(s: Settings) -> float:
    if s.fixed_row == "own":
        e95 = e_fix_own(s)
    elif s.fixed_row == "best":
        e95 = min(e95_rows(s.fix_err_good, s.fix_z95))
    elif s.fixed_row == "false_match":
        e95 = e95_rows([s.fix_err_wrong_match], s.fix_z95)[0]
    else:
        raise ValueError(f"fixed_row {s.fixed_row!r}: one of own, false_match, best, a24_growth")
    return e95


def energy_model(s: Settings) -> dict:
    """Per-activity draws, scaled once so the baseline sortie averages avg_load_w.

    Baseline (brief p.6): descent_m down, survey_m, descent_m back at top
    speed, drill_sites_max drills of drill_h, the rest of sortie_h stopped,
    each at its default (Settings()). avg_load_w is that sortie's average
    (dock 1.5 kW x 3 h / 22 h), so the scale comes from it alone: a run that
    changes top speed, sortie length or distances keeps the same draws and
    its own average follows from what it drives.
    """
    b = Settings()
    base_km = (2 * b.descent_m + b.survey_m) / 1000.0
    drive_h = base_km * 1000.0 / b.top_speed_mps / 3600.0
    drill_h = b.drill_sites_max * b.drill_h
    e_raw = s.hotel_w * b.sortie_h + s.drive_w * drive_h + s.drill_w * drill_h
    k = s.avg_load_w * b.sortie_h / e_raw
    return {"scale": k, "baseline_km": base_km, "baseline_drive_h": drive_h,
            "baseline_avg_w": s.avg_load_w,
            "p_drive_w": k * (s.drive_w + s.hotel_w), "p_stop_w": k * s.hotel_w,
            "p_drill_w": k * (s.drill_w + s.hotel_w),
            "note": "drive_w, hotel_w, drill_w are assumed; all are scaled by `scale` so the "
                    "baseline sortie (Settings defaults) averages avg_load_w; the scale does not "
                    "change with the run's top speed, sortie length or distances"}


def concentration(x, y, ice, threshold) -> float:
    """Each deposit is peak * (threshold/peak)^(r^2/R^2),
    equal to the threshold at its radius R. The shape is assumed
    (Settings WorldRanges.deposit_radius_m). The same field crossing.deposit_at
    scores against."""
    c = 0.0
    for d in ice:
        r2 = ((x - d["x"]) ** 2 + (y - d["y"]) ** 2) / d["radius"] ** 2
        c += d["peak"] * (threshold / d["peak"]) ** r2
    return c


def footprint(s):
    """The ice sensor footprint: equal-area points over its disc (crossing.footprint_points)."""
    return X.footprint_points(s)


# ===================================================================== sortie

class Sortie:
    """One sortie, stepped from launch to dock. Reads the campaign's shared
    state as it stood at launch; returns what the dock applies on arrival."""

    def __init__(self, camp: "Campaign", scout: str, n: int, t0: float):
        self.c, self.s, self.w = camp, camp.s, camp.world
        s = self.s
        self.scout, self.n = scout, n
        self.sid = f"{scout}-{n:02d}"
        si = camp.scouts.index(scout)
        self.rng = rng_for(camp.seed, 1, si, n)           # navigation draws
        self.rng_ice = rng_for(camp.seed, 3, si, n)       # reading noise
        rf = rng_for(camp.seed, 2, si, n)                 # faults
        planned = 2 * camp.corridor_len + s.survey_m
        self.fault_at = {}
        for mod, p in (("camera", s.p_fail_camera), ("lamp", s.p_fail_lamp), ("neutron", s.p_fail_neutron)):
            hit, at = rf.random() < p, rf.uniform(0, planned)
            if hit:
                self.fault_at[mod] = at
        self.t = t0
        self.energy = s.battery_kwh
        self.em = camp.energy
        self.v = s.top_speed_mps
        self.drift_true = camp.world.draws["drift_frac"]
        # Estimate starts at the dock's registered position; truth at the dock.
        reg = camp.world.draws["dock_reg_err"]
        self.errx, self.erry = float(reg[0]), float(reg[1])
        self.ex, self.ey = camp.dock_reg
        self.heading = 0.0
        self.b_fix = s.dock_reg_bound95_m
        self.d_fix = self.d_chk = self.d_total = self.d_log = self.d_read = 0.0
        self.t_fix = t0
        self._new_drift_dir()
        self.hdg_err, self.hsign = 0.0, (1.0 if self.rng.random() < 0.5 else -1.0)
        self.anchor = "dock"
        self.n_checks = self.n_fixes = self.n_wrong = 0
        self.rims = deque(camp.rim_window, maxlen=s.p_est_window_rims)
        self.nav_ok = True
        self.neutron_ok = True
        self.faults = []
        self.returning = False
        self.turn_reason = None
        self.corridor_k = 0           # last descent-corridor waypoint reached (len - 1: on the floor)
        self.lost = False
        self.survey_used = 0.0
        self.transit = False
        self.transit_m = 0.0
        self.time = {"drive": 0.0, "check": 0.0, "reading": 0.0, "drill": 0.0, "wait": 0.0}
        self.rows: list = []
        self.events: list = []
        self.sightings: list = []
        self.new_finds: list = []
        self._search_log = None       # (readings, true positions, find_id) while a search's grid is driven
        self.grid_leg = None          # the search grid's points while it is driven (a leg for the camera fix planner)
        self.search_results: list = []     # (find_id, result, detail)
        self.drilled: list = []            # find ids
        self.lanes_done: list = []      # lanes driven end to end
        self.lanes_part: list = []      # lanes driven with an end given up unreached (Sortie.lane)
        self.survey_end = None             # how the lane plan ended (run, _completion)
        self.drills_left = s.drill_sites_max
        self.act = ACT["descent"]
        self.true_find_xy = camp.true_find_xy  # engine-side truth, never in a Scout field
        self.spacing_nominal = self._nominal_spacing()

    # ------------------------------------------------------------ state
    @property
    def tx(self):
        return self.ex - self.errx

    @property
    def ty(self):
        return self.ey - self.erry

    @property
    def bound(self):
        s = self.s
        b = self.b_fix + s.drift_frac * self.d_fix
        if not s.star_tracker:
            b += 0.5 * s.heading_drift_rad_per_m * self.d_fix ** 2
        return b

    @property
    def bound_stored(self):
        """The 95th-pct position bound stored with readings and finds and used for
        search radii (draft 4.4): the draft's e(d) (draft 4.2)."""
        return Sortie.bound.fget(self)

    @property
    def bound_filter(self):
        """The particle filter's own 95th-pct spread, where there is a filter."""
        return None

    def p_est(self):
        share = (sum(self.rims) / len(self.rims)) if self.rims else self.s.missing_share_prior
        return min(max(self.s.p_wrong_base + self.s.p_wrong_per_missing * share, 0.0), 1.0)

    def belief_e95(self):
        """The 95th-pct error a Scout believes it has just after a fix.
        'mixture': the C23 rows mixed at its own estimated wrong-match rate;
        'good_rows': as if every fix were good (C23 trajectories 2 and 3)."""
        return e95_mix(self.p_est() if self.s.bound_model == "mixture" else 0.0, self.s)

    def _nominal_spacing(self):
        s = self.s
        if s.check_policy == "fixed":
            return fixed_spacing(s)
        if s.check_policy == "fixed_time":
            return max(s.check_interval_h * 3600 * self.v, s.check_min_spacing_m)
        if s.check_policy == "before_work":
            sp = (s.nav_limit_m - self.belief_e95()) / s.drift_frac
        else:
            sp = (s.drill_limit_m - self.belief_e95()) / s.drift_frac
        return max(sp, s.check_min_spacing_m)

    def _new_drift_dir(self):
        a = self.rng.uniform(0, 2 * math.pi)
        self.dux, self.duy = math.cos(a), math.sin(a)
        self.dsign = 1.0 if self.rng.random() < 0.5 else -1.0

    # ------------------------------------------------------------ logging
    def row(self, act=None):
        self.rows.append([self.t, self.tx, self.ty, self.heading, self.ex, self.ey, self.bound,
                          self.energy, self.act if act is None else act])

    def event(self, typ, **kw):
        e = {"t": rnd(self.t, 1), "sortie_id": self.sid, "scout": self.scout, "type": typ,
             "x": rnd(self.tx, 2), "y": rnd(self.ty, 2)}
        e.update(kw)
        self.events.append(e)
        self.row()
        return e

    # ------------------------------------------------------------ motion
    def stop(self, seconds, kind, power_w, act):
        self.t += seconds
        self.energy -= power_w * seconds / 3.6e6
        self.time[kind] += seconds
        if seconds > 0:
            self.row(act)

    def drive_to(self, gx, gy, act) -> bool:
        """Drive the estimate to (gx, gy). False if the sortie must stop early."""
        self.act = act
        step = self.s.reading_spacing_m
        while True:
            if self.lost or (self.returning and act not in (ACT["return"],)):
                return False
            dx, dy = gx - self.ex, gy - self.ey
            dist = math.hypot(dx, dy)
            if dist < 1e-6:
                return True
            ds = min(step, dist)
            self._advance(ds, dx / dist, dy / dist)

    def _advance(self, ds, ux, uy):
        s = self.s
        self.ex += ds * ux
        self.ey += ds * uy
        if s.drift_mode == "along_track":
            self.errx += self.drift_true * ds * ux * self.dsign
            self.erry += self.drift_true * ds * uy * self.dsign
        else:
            self.errx += self.drift_true * ds * self.dux
            self.erry += self.drift_true * ds * self.duy
        if not s.star_tracker:
            self.hdg_err += s.heading_drift_rad_per_m * ds * self.hsign
            self.errx += -uy * self.hdg_err * ds
            self.erry += ux * self.hdg_err * ds
        self.heading = math.atan2(uy, ux)
        self._after_move(ds, ds / self.v)

    def _after_move(self, ds, dt, checks=True):
        """Everything a move of ds metres taking dt seconds does to the
        sortie's books: distance, time, energy, logging, faults, readings,
        scheduled checks (sampled navigation only) and the turn-back rule.
        Shared by the sampled step above and the camera step
        (sim/campaign_camera.py)."""
        s = self.s
        self.d_fix += ds; self.d_chk += ds; self.d_total += ds; self.d_log += ds; self.d_read += ds
        self.t += dt
        self.energy -= self.em["p_drive_w"] * dt / 3.6e6
        self.time["drive"] += dt
        if self.act in (ACT["survey"], ACT["search"]) and not self.transit:
            self.survey_used += ds
        elif self.transit:
            self.transit_m += ds
        if self.d_log >= s.log_spacing_m:
            self.d_log = 0.0
            self.row()
        for mod, at in list(self.fault_at.items()):
            if self.d_total >= at:
                del self.fault_at[mod]
                self._fault(mod)
        if self.energy <= 0:
            self.lost = True
            self.event("lost", energy_kwh=0.0, **self._flat_reason())
            return
        # Readings on all driving: each Scout "stores every neutron
        # spectrometer and radar reading with its estimated position" (draft
        # 4.4), and VIPER's NSS makes "near continuous observations" while
        # roving (VIPER PIP sec. 4.3.2.1).
        if self.d_read >= s.reading_spacing_m:
            self.d_read = 0.0
            self.reading()
        if checks and self.nav_ok and self._check_due() and self._map_predicts():
            self.check("schedule")
        why = None if self.returning else self._must_turn_back()
        if why:
            self._turn_home(why)

    def _fault(self, mod):
        self.faults.append(mod)
        self.event("fault", module=mod)
        if mod in ("camera", "lamp"):
            self.nav_ok = False
            if not self.returning:
                self.returning = True
                self.turn_reason = "fault"
                self.event("turn_back", reason="fault", **self._turn_back_forecast())
        else:
            self.neutron_ok = False

    def _on_floor(self):
        return self.corridor_k >= len(self.c.corridor) - 1

    def _return_to_corridor(self):
        """The return's waypoints up to the corridor: from the floor, the route
        to the floor entry; still on the descent, none (it turns round where it is)."""
        return self.c.route((self.ex, self.ey), self.c.entry) if self._on_floor() else []

    def _corridor_home(self):
        """The corridor's waypoints back to the dock, from the last one reached."""
        k = self.corridor_k
        return self.c.corridor[k - 1::-1] if self._on_floor() else self.c.corridor[k::-1]

    def _return_dist(self):
        """Driving distance home: to the floor entry and up the corridor, or,
        still on the descent, back along the corridor from where it is."""
        c = self.c
        if not self._on_floor():
            pts = [(self.ex, self.ey)] + [tuple(p) for p in self._corridor_home()]
            return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        d = c.drive_dist(self.ex, self.ey)
        if not math.isfinite(d):
            d = math.hypot(self.ex - c.entry[0], self.ey - c.entry[1])
        return d + c.corridor_len

    def _return_energy(self):
        d = self._return_dist()
        e = d / self.v * self.em["p_drive_w"] / 3.6e6
        if self.nav_ok:
            e += d / self.spacing_nominal * self.s.check_stop_s * self.em["p_stop_w"] / 3.6e6
        return e

    def _return_time_s(self, d):
        """Forecast seconds to drive d metres home: top speed, plus the check
        stops on the way."""
        return d / self.v + (d / self.spacing_nominal * self.s.check_stop_s if self.nav_ok else 0.0)

    def overhead(self):
        """Drive time per straight-line drive time the forecast uses: 1 here."""
        return 1.0

    def _must_turn_back(self, stop_s=0.0, stop_kwh=0.0):
        """'energy' or 'time' when the Scout must head home, else None.
        stop_s, stop_kwh: a stop about to begin (a drill), weighed as if
        already made: the sortie limits (brief p.6: 22 h, 25% reserve) are
        what the Scout plans against."""
        s = self.s
        if self.energy - stop_kwh - s.reserve_frac * s.battery_kwh <= self._return_energy():
            return "energy"
        if self.t - self.t_launch + stop_s + self._return_time_s(self._return_dist()) >= s.sortie_h * 3600:
            return "time"
        return None

    def _turn_home(self, why, **forecast):
        """Head home now: the turn_back event with what the rule weighed."""
        self.returning = True
        self.turn_reason = why
        self.event("turn_back", reason=why, **self._turn_back_forecast(**forecast))

    def _turn_back_forecast(self, stop_s=0.0, stop_kwh=0.0, stop=None):
        """What _must_turn_back weighs at this moment, for the turn_back event:
        the return distance, the overhead used, the forecast hours and
        energy, and the limits they are held to. stop: the stop that was
        about to begin (its hours and energy are in the forecast)."""
        s = self.s
        d = self._return_dist()
        t_back = self._return_time_s(d)
        out = dict(return_m=round(d, 1), overhead=round(float(self.overhead()), 4),
                   return_h=round(t_back / 3600, 3), elapsed_h=round((self.t - self.t_launch) / 3600, 3),
                   forecast_h=round((self.t - self.t_launch + stop_s + t_back) / 3600, 3), limit_h=s.sortie_h,
                   return_kwh=round(self._return_energy(), 4), energy_kwh=round(self.energy, 4),
                   reserve_kwh=round(s.reserve_frac * s.battery_kwh, 4))
        if stop:
            out.update(stop=stop, stop_h=round(stop_s / 3600, 3), stop_kwh=round(stop_kwh, 4))
        return out

    # ------------------------------------------------------------ checks
    def _check_due(self):
        s = self.s
        if self.d_chk < s.check_min_spacing_m:
            return False
        pol = s.check_policy
        if pol == "fixed":
            return self.d_fix >= self.spacing_nominal
        if pol == "fixed_time":
            return self.t - self.t_fix >= s.check_interval_h * 3600
        if pol == "before_work":
            return self.bound >= s.nav_limit_m
        return self.bound >= s.drill_limit_m      # 'p95' and 'filter'

    def _map_predicts(self):
        """The Scout stops to check only where its own map shows enough craters."""
        return len(self.c.map_tree.query_ball_point((self.ex, self.ey), self.s.fix_range_m)) >= self.s.fix_min_craters \
            if self.c.map_tree is not None else False

    def check(self, why):
        s, c = self.s, self.c
        self.stop(s.check_stop_s, "check", self.em["p_stop_w"], ACT["check"])
        self.n_checks += 1
        self.d_chk = 0.0
        tx, ty = self.tx, self.ty
        err_before = math.hypot(self.errx, self.erry)
        reach = s.fix_range_m + s.rim_detect_d_max_m / 2 + s.map_match_tol_m   # crater_view's own box
        ti = c.true_tree.query_ball_point((tx, ty), reach) if c.true_tree is not None else []
        mi = c.map_tree.query_ball_point((tx, ty), reach) if c.map_tree is not None else []
        ti, mi = sorted(ti), sorted(mi)
        tc, mc = c.world.craters[ti], c.map_arr[mi]
        view = X.crater_view((tx, ty), tc, mc, s)
        # What the Scout itself observes: rims it saw and could not match, and
        # mapped craters it expected and did not see.
        miss = set(view["missing"])
        for k in view["in_view"]:
            self.rims.append(1 if k in miss else 0)
        for _ in view["misplaced"]:
            self.rims.append(1)
        n_view = len(view["in_view"])
        n_match = len(view["matched"])
        fixed = n_match >= s.fix_min_craters
        wrong, cause = False, None
        if fixed:
            p = min(max(s.p_wrong_base + s.p_wrong_per_missing * view["share_bad"], 0.0), 1.0)
            wrong = bool(self.rng.random() < p)
            if wrong:
                cause = X.wrong_match_cause(view, s, self.rng)
                if cause.startswith("misplaced:"):
                    # crossing names a row of the local map cut; name the crater instead.
                    row = mi[int(cause.split(":")[1])]
                    n0 = len(c.world.map_start)
                    cause = "misplaced:" + (c.added[row - n0]["crater_id"] if row >= n0 else str(row))
                m, sd = s.fix_err_wrong_match
                sm, ssd = s.fix_sigma_wrong_match
            else:
                k = int(self.rng.integers(len(s.fix_err_good)))
                m, sd = s.fix_err_good[k]
                sm, ssd = s.fix_sigma_good[k]
            mag = abs(self.rng.normal(m, sd))
            sig = abs(self.rng.normal(sm, ssd))
            a = self.rng.uniform(0, 2 * math.pi)
            ox, oy = mag * math.cos(a), mag * math.sin(a)
            # Added craters carry the error of the Scouts that saw them (draft
            # 4.3): crossing.crater_view gives the matched craters' mean offset.
            ox += float(view["fix_bias"][0]); oy += float(view["fix_bias"][1])
            self.errx, self.erry = ox, oy
            self.ex, self.ey = tx + ox, ty + oy
            self.b_fix = K95_2D * sig if s.check_policy == "filter" else self.belief_e95()
            self.d_fix = 0.0
            self.t_fix = self.t
            self.hdg_err = 0.0 if s.star_tracker else self.hdg_err
            self._new_drift_dir()
            self.n_fixes += 1
            self.n_wrong += int(wrong)
            self.anchor = f"{self.sid}#{self.n_fixes}"
            if s.check_policy in ("p95", "before_work"):
                self.spacing_nominal = self._nominal_spacing()
        self.event("check", est=[rnd(self.ex, 2), rnd(self.ey, 2)], bound95=rnd(self.bound, 2),
                   wrong_match=wrong, wrong_match_cause=cause, craters_detected=n_view, matched=n_match, fixed=fixed,
                   reason=why, true_err_before_m=rnd(err_before, 3), true_err_m=rnd(math.hypot(self.errx, self.erry), 3))
        for k in view["missing"]:
            sg = X.make_sighting(tc[k], (tx, ty), (self.errx, self.erry), self.bound, self.anchor, self.rng, s)
            ev = self.event("sighting", est=[rnd(v, 2) for v in sg["est"]], d_est=rnd(sg["d_est"], 2),
                            bound95=rnd(sg["bound95"], 2), anchor=sg["anchor"])
            self.sightings.append(ev)

    def work_check(self, why, force=False, work_m=0.0, site=None):
        """'before_work' fixes before a find is logged, a search and a drill;
        `force` asks for one under any policy. work_m: the driving the work
        ahead holds (a search's grid), for engines that weigh it. site: the
        map point the work is at (the find a search is centred on, the drill
        target), for engines whose fix drives away and back."""
        if (force or self.s.check_policy == "before_work") and self.nav_ok and self._map_predicts() \
                and self.d_chk >= self.s.check_min_spacing_m:
            self.check(why)

    # ------------------------------------------------------------ ice
    def read_here(self):
        x, y = self.tx, self.ty
        foot = self.c.foot
        c = sum(concentration(x + ox, y + oy, self.w.ice, self.s.find_threshold_wt) for ox, oy in foot) / len(foot)
        wt = max(0.0, c + self.s.background_weh_wt + self.rng_ice.normal(0.0, self.s.sensor_noise_wt))
        if self.s.reading_stop_s:
            self.stop(self.s.reading_stop_s, "reading", self.em["p_stop_w"], ACT["reading"])
        return wt

    def reading(self):
        """One reading on the move. Inside a search it is the searcher's
        reading of the area, for the verdict (draft 4.4: "confirmed if a
        matching reading is recorded there"), never a new find. Elsewhere one
        over the threshold is a find, unless a known find holds it
        (_nearest_find). A sortie's own find takes a stronger reading in its
        place only when that reading's bound is no larger, so a pass on the
        way home cannot widen the search the other Scout makes; a
        find_update event records the move."""
        if not self.neutron_ok:
            return
        s = self.s
        wt = self.read_here()
        if self._search_log is not None:
            self._search_log[0].append((self.ex, self.ey, self.bound_stored, wt, self.anchor))
            self._search_log[1].append((self.tx, self.ty))
        if wt < s.find_threshold_wt:
            return
        self.event("reading", reading_wt=rnd(wt, 3), est=[rnd(self.ex, 2), rnd(self.ey, 2)],
                   bound95=rnd(self.bound_stored, 2), pf_bound95=rnd(self.bound_filter, 2), anchor=self.anchor,
                   search_find_id=self._search_log[2] if self._search_log is not None else None)
        if self._search_log is not None:
            return
        near = self._nearest_find(self.ex, self.ey)
        if near is not None:
            if near in self.new_finds and wt > near["reading_wt"] and self.bound_stored <= near["bound95"]:
                near.update(est=[rnd(self.ex, 2), rnd(self.ey, 2)], bound95=rnd(self.bound_stored, 2),
                            pf_bound95=rnd(self.bound_filter, 2), reading_wt=rnd(wt, 3), anchor=self.anchor)
                self.true_find_xy[near["find_id"]] = (self.tx, self.ty)
                self.event("find_update", find_id=near["find_id"], est=near["est"], bound95=near["bound95"],
                           pf_bound95=near["pf_bound95"], reading_wt=near["reading_wt"], anchor=self.anchor)
            return
        self.work_check("find")
        fid = self.c.next_find_id()
        f = {"find_id": fid, "scout": self.scout, "sortie_id": self.sid,
             "est": [rnd(self.ex, 2), rnd(self.ey, 2)], "bound95": rnd(self.bound_stored, 2),
             "pf_bound95": rnd(self.bound_filter, 2),
             "reading_wt": rnd(wt, 3), "status": "find", "anchor": self.anchor}
        self.true_find_xy[fid] = (self.tx, self.ty)
        self.new_finds.append(f)
        self.event("find", find_id=fid, est=f["est"], bound95=f["bound95"], pf_bound95=f["pf_bound95"],
                   reading_wt=f["reading_wt"],
                   anchor=self.anchor)

    def _nearest_find(self, x, y):
        """The known find within find_sep_m that a reading there adds to, or
        None. A find the other Scout's search left unconfirmed holds no
        reading: a new reading there is new evidence, a new find to check."""
        best, bd = None, self.s.find_sep_m
        for f in self.c.finds_at_launch + self.new_finds:
            if f.get("status") == "unconfirmed":
                continue
            d = math.hypot(f["est"][0] - x, f["est"][1] - y)
            if d <= bd:
                best, bd = f, d
        return best

    # ------------------------------------------------------------ work items
    def _stop_reason(self):
        """Why the sortie stopped its work: 'lost', or the turn-back reason."""
        return "lost" if self.lost else (self.turn_reason or "turn_back")

    def search_dropped(self, f, reason):
        """An assigned search the Scout gives up before its grid begins
        (no search_start): a search_abandoned event with started false and
        no points. reason: 'neutron' (spectrometer failed), 'budget' (survey_m
        spent), or why the sortie stopped (_stop_reason)."""
        self.event("search_abandoned", find_id=f["find_id"], reason=reason, started=False,
                   dist_m=rnd(math.hypot(f["est"][0] - self.ex, f["est"][1] - self.ey), 2),
                   radius_m=None, points_done=0, points_planned=0, partial=None, combined_bound95=None)

    def _not_at_work(self, xy):
        """Why the Scout may not work at xy now, or None: 'lost' or the
        turn-back reason (a Scout that must head home heads home; one lost
        does nothing), or 'unreached' (its estimate farther than cam_arrive_m
        from xy: a site given up on the way, or a fix survey's far end)."""
        if self.lost or self.returning or not self.nav_ok:
            return self._stop_reason() if (self.lost or self.returning) else "fault"
        if math.hypot(xy[0] - self.ex, xy[1] - self.ey) > self.s.cam_arrive_m:
            return "unreached"
        return None

    def drill_abandoned(self, f, tgt, reason, started=False):
        """An assigned drill not made: the find stays confirmed, open for a
        later sortie's drill. reason: as _not_at_work, or 'no_drill_left'
        (drill_sites_max used). A spent survey_m does not stop a drill
        (Sortie.run).
        started: the Scout had reached the site (given up during or after
        its pre-drill fix)."""
        self.event("drill_abandoned", find_id=f["find_id"], reason=reason, started=started,
                   target=[rnd(v, 2) for v in tgt],
                   dist_m=rnd(math.hypot(tgt[0] - self.ex, tgt[1] - self.ey), 2), bound95=rnd(self.bound_stored, 2))

    def search(self, f) -> bool:
        s = self.s
        if not self.neutron_ok:
            self.search_dropped(f, "neutron")
            return False
        # The drive to a find is transit, as the route there is (run): only
        # the search's own grid counts against survey_m.
        if not self.transit_to([tuple(f["est"])]):
            self.search_dropped(f, self._stop_reason())
            return False
        if not self.neutron_ok:
            self.search_dropped(f, "neutron")
            return False
        # A camera Scout gives up on a waypoint it cannot reach (event
        # waypoint_skipped) and drive_to still returns. Searching from there
        # would centre the grid on a spot the Scout never reached. By its own
        # estimate, outside the search circle is not at the find: log it and
        # leave the find open for another sortie.
        gap = math.hypot(f["est"][0] - self.ex, f["est"][1] - self.ey)
        reach = X.search_area(f, self.bound_stored, s)
        if gap > reach:
            self.event("search_abandoned", find_id=f["find_id"], reason="unreached", started=False, dist_m=rnd(gap, 2),
                       radius_m=rnd(reach, 2), points_done=0, points_planned=0, partial=None,
                       combined_bound95=rnd(math.hypot(f["bound95"], self.bound_stored), 2))
            return False
        pts0 = X.search_points(f, reach, s)      # the grid as planned from here (the drive it holds)
        grid_m = sum(math.dist(p, q) for p, q in zip([(self.ex, self.ey)] + [tuple(v) for v in pts0], pts0))
        self.work_check("search", work_m=grid_m, site=f["est"])
        if self.anchor == "dock":
            # crossing brief: a search is fix-anchored, never on the dock's error alone.
            self.work_check("search", force=True, site=f["est"])
        # A fix before the work can end with the Scout lost, turned for home
        # or away from the find: then no search.
        why = self._not_at_work(f["est"])
        if why == "unreached":
            gap = math.hypot(f["est"][0] - self.ex, f["est"][1] - self.ey)
            reach = X.search_area(f, self.bound_stored, s)
            if gap > reach:
                self.event("search_abandoned", find_id=f["find_id"], reason="unreached", started=False,
                           dist_m=rnd(gap, 2), radius_m=rnd(reach, 2), points_done=0, points_planned=0, partial=None,
                           combined_bound95=rnd(math.hypot(f["bound95"], self.bound_stored), 2))
                return False
        elif why:
            self.search_dropped(f, why)
            return False
        if not self.neutron_ok:
            self.search_dropped(f, "neutron")
            return False
        # The radius from the searcher's bound at the find; the search, its
        # event and its readings begin at the grid's first point.
        radius = X.search_area(f, self.bound_stored, s)
        pts = X.search_points(f, radius, s)
        self.grid_leg = [(float(px), float(py)) for px, py in pts]
        try:
            if not self.drive_to(float(pts[0][0]), float(pts[0][1]), ACT["search"]):
                self.search_dropped(f, self._stop_reason())
                return False
            if not self.neutron_ok:
                self.search_dropped(f, "neutron")
                return False
            comb = math.hypot(f["bound95"], self.bound_stored)
            self.event("search_start", find_id=f["find_id"], radius_m=rnd(radius, 2),
                       find_bound95=f["bound95"], searcher_bound95=rnd(self.bound_stored, 2),
                       combined_bound95=rnd(comb, 2))
            return self._search_grid(f, pts, radius, comb, [], [], 0)
        finally:
            self.grid_leg = None

    def _search_grid(self, f, pts, radius, comb, readings, true_xy, n_pts) -> bool:
        """Drive a search's grid from its first point, read at each point,
        and judge it (search). n_pts: grid points reached and read;
        readings also holds those on the move. A grid point the camera
        Scout gives up unreached (CameraSortie._skip: crater, off the
        ground) is neither read nor counted: the Scout is not there, and its
        readings on the way are the search's already."""
        s = self.s
        missed = getattr(self, "missed", None)       # CameraSortie: waypoints given up unreached
        for px, py in pts:
            stop = None
            n_missed = len(missed) if missed is not None else 0
            # Readings on the move between grid points are the search's too (reading).
            self._search_log = (readings, true_xy, f["find_id"])
            try:
                ok = self.drive_to(float(px), float(py), ACT["search"])
            finally:
                self._search_log = None
            if not ok:
                stop = self._stop_reason()
            elif not self.neutron_ok:
                stop = "neutron"
            if stop:
                # Cut short. The readings so far still count: a match inside
                # the rule confirms as a full search would. Otherwise the
                # search is logged as abandoned, with what the partial
                # readings said, and the find stays open for another sortie.
                det = X.judge_search_detail(f, readings, s)
                if det["result"] == "confirmed" and not self.lost:
                    break
                self.event("search_abandoned", find_id=f["find_id"], reason=stop, started=True,
                           dist_m=rnd(math.hypot(f["est"][0] - self.ex, f["est"][1] - self.ey), 2),
                           radius_m=rnd(radius, 2), points_done=n_pts, points_planned=len(pts),
                           readings=len(readings), partial=det["reason"], combined_bound95=rnd(comb, 2))
                return False
            if missed is not None and len(missed) > n_missed:
                continue
            n_pts += 1
            wt = self.read_here()
            readings.append((self.ex, self.ey, self.bound_stored, wt, self.anchor))
            true_xy.append((self.tx, self.ty))
            if wt >= s.find_threshold_wt:
                self.event("reading", reading_wt=rnd(wt, 3), est=[rnd(self.ex, 2), rnd(self.ey, 2)],
                           bound95=rnd(self.bound_stored, 2), pf_bound95=rnd(self.bound_filter, 2),
                           anchor=self.anchor, search_find_id=f["find_id"])
        det = X.judge_search_detail(f, readings, s)
        match_xy = true_xy[det["match"]] if det.get("match") is not None else None
        sc = X.score_search(self.true_find_xy[f["find_id"]], det["result"], self.w.ice, s, match_xy)
        # The flag is the draft 4.4 caveat on the verdict: the matched reading's
        # combined bound, or with no match the search's, over the confirm limit.
        over = det["bound_over_limit"] if det.get("match") is not None else comb > s.confirm_bound_max_m
        self.event("search_end", find_id=f["find_id"], radius_m=rnd(radius, 2), result=det["result"],
                   reason=det.get("reason"), combined_bound95=rnd(comb, 2),
                   match_combined_bound95=det.get("combined_bound95"), bound_over_limit=bool(over),
                   confirm_est=([rnd(v, 2) for v in det["est"]] if det["result"] == "confirmed"
                                and det.get("est") is not None else None),
                   truth_has_deposit=bool(sc["truth_has_deposit"]), find_deposits=sc["find_deposits"],
                   match_deposits=sc["match_deposits"],
                   false_confirmed=bool(sc["false_confirmed"]), missed=bool(sc["missed"]))
        self.search_results.append((f["find_id"], det["result"], det))
        if det["result"] == "confirmed" and self.drills_left > 0 and not self.returning:
            tgt = det.get("est") or f["est"]
            self.drill(f, tgt)
        return True

    def drill(self, f, tgt) -> bool:
        """Drill at tgt, only when the Scout is there and still allowed to
        work (_not_at_work), before the pre-drill fix and after it; else
        drill_abandoned."""
        if not self.transit_to([tuple(tgt)]):
            self.drill_abandoned(f, tgt, self._stop_reason())
            return False
        why = self._not_at_work(tgt)
        if why:
            self.drill_abandoned(f, tgt, why)
            return False
        self.work_check("drill", site=tgt)
        why = self._not_at_work(tgt)
        if why:
            self.drill_abandoned(f, tgt, why, started=True)
            return False
        s = self.s
        # The turn-back rule runs while driving; a drill is an hour stopped.
        # Test it with the drill added before starting (draft 4.2 counts
        # drilling in the stop budget). Fix and reading stops are not tested
        # this way: a fix's stops are at most fix_batch_stop_s and the fix
        # is what the way home navigates by; readings are taken on the move
        # (reading_stop_s 0); the rule runs again on the next step.
        stop_s = s.drill_h * 3600
        stop_kwh = self.em["p_drill_w"] * stop_s / 3.6e6
        why = self._must_turn_back(stop_s, stop_kwh)
        if why:
            self._turn_home(why, stop_s=stop_s, stop_kwh=stop_kwh, stop="drill")
            self.drill_abandoned(f, tgt, why, started=True)
            return False
        self.stop(s.drill_h * 3600, "drill", self.em["p_drill_w"], ACT["drill"])
        # The deposit the drill was aimed at: the one the find's reading was
        # on (crossing.deposits_under at the finder's true position, as
        # search_end's find_deposits), the nearest if several; none for a
        # find on no deposit. miss_m: from where it drilled to that deposit's
        # true centre.
        ice = self.w.ice
        deps = X.deposits_under(self.true_find_xy[f["find_id"]], ice, s)
        dep = min(deps, key=lambda k: math.hypot(self.tx - ice[k]["x"], self.ty - ice[k]["y"])) if deps else None
        self.event("drill", find_id=f["find_id"], est=[rnd(self.ex, 2), rnd(self.ey, 2)],
                   target=[rnd(v, 2) for v in tgt], bound95=rnd(self.bound_stored, 2),
                   pf_bound95=rnd(self.bound_filter, 2), true_err_m=rnd(math.hypot(self.errx, self.erry), 3),
                   deposit=dep, miss_m=(rnd(math.hypot(self.tx - ice[dep]["x"], self.ty - ice[dep]["y"]), 3)
                                        if dep is not None else None),
                   hit=X.deposit_at((self.tx, self.ty), ice, s) is not None)
        self.drills_left -= 1
        self.drilled.append(f["find_id"])
        return True

    def transit_to(self, pts) -> bool:
        """Drive waypoints as transit: survey mode, not counted in survey_m."""
        self.transit = True
        try:
            for x, y in pts:
                if not self.drive_to(x, y, ACT["survey"]):
                    return False
            return True
        finally:
            self.transit = False

    def lane(self, ln) -> bool:
        (ax, ay), (bx, by) = ln["a"], ln["b"]
        if math.hypot(bx - self.ex, by - self.ey) < math.hypot(ax - self.ex, ay - self.ey):
            (ax, ay), (bx, by) = (bx, by), (ax, ay)
        # A camera Scout can give a waypoint up unreached (a crater or hazard
        # at it, or no way through: sim/campaign_camera.py _skip, listed in
        # `missed`); a lane with an end given up is part-driven, not done.
        missed = getattr(self, "missed", [])
        m0 = len(missed)
        if not self.drive_to(ax, ay, ACT["survey"]):
            return False
        if not self.drive_to(bx, by, ACT["survey"]):
            return False
        part = any(math.dist(p, q) < 1e-6 for p in missed[m0:] for q in ((ax, ay), (bx, by)))
        (self.lanes_part if part else self.lanes_done).append(ln["id"])
        return True

    def _before_dock(self):
        """Hook: the last thing a sortie does before closing on the dock."""

    def _can_home(self, d_home):
        """Whether the Scout, its route driven, can close the last d_home
        metres (true) to the dock. The sampled engine drives its route
        exactly, so d_home is its navigation error and it always can."""
        return True

    def _flat_reason(self):
        """The lost event's reason when the battery runs flat on the way:
        "battery". A camera Scout may instead have been "stuck"
        (sim/campaign_camera.py CameraSortie._flat_reason)."""
        return {"reason": "battery"}

    # ------------------------------------------------------------ the sortie
    def run(self, searches, drills, lanes):
        s, c = self.s, self.c
        self.t_launch = self.t
        self.row(ACT["descent"])
        self.event("launch", energy_kwh=rnd(self.energy, 4))
        for k, (wx, wy) in enumerate(c.corridor[1:], 1):
            if not self.drive_to(wx, wy, ACT["descent"]):
                break
            self.corridor_k = k
        # Work items and where each is: a search at the find, a drill at
        # the confirmed position (drill_xy).
        items = [("search", f, f["est"]) for f in searches] + [("drill", f, drill_xy(f)) for f in drills]
        # Visit work items nearest-first, then the lanes reserved at launch.
        # Every assigned search and drill ends in an event: search_end or
        # search_abandoned (search_dropped here for those never begun), drill
        # or drill_abandoned.
        while items:
            if self.returning or self.lost:
                why = self._stop_reason()
                break
            if self.survey_used >= s.survey_m:
                # survey_m budgets the survey's driving, and a search grid is
                # survey. A drill is a stop at a site reached in transit: the
                # brief's typical outing (p.6) and draft 4.1 give the 4 km
                # survey and the two drill sites as separate items. So a spent
                # budget drops the searches left and the drills go ahead.
                for kind, f, xy in items:
                    if kind == "search":
                        self.search_dropped(f, "budget")
                items = [it for it in items if it[0] != "search"]
                if not items:
                    break
            k = min(range(len(items)), key=lambda i: math.hypot(items[i][2][0] - self.ex, items[i][2][1] - self.ey))
            kind, f, xy = items.pop(k)
            if kind == "search" and not self.neutron_ok:
                # A Scout that cannot read does not drive to a search. A
                # drill needs the drill, not the spectrometer.
                self.search_dropped(f, "neutron")
                continue
            if not self.transit_to(c.route((self.ex, self.ey), xy)):
                items.append((kind, f, xy))
                why = self._stop_reason()
                break
            if kind == "search":
                self.search(f)
            elif self.drills_left > 0:
                self.drill(f, xy)
            else:
                self.drill_abandoned(f, xy, "no_drill_left")
        for kind, f, xy in items:
            if kind == "search":
                self.search_dropped(f, why)
            else:
                self.drill_abandoned(f, xy, why)
        ex, ey = c.entry
        # How the lane plan ends: "lanes" (every lane given was driven, end
        # to end or part-driven),
        # "budget" (the next lane and the drive to it would pass survey_m,
        # the rule _reserve_lanes reserved them by), "turned_back" or "lost".
        # drive_to is False only when the sortie must stop, so a skipped
        # waypoint still ends its lane.
        self.survey_end = "lanes"
        for i, ln in enumerate(lanes):
            if self.returning or self.lost:
                break
            (ax, ay), (bx, by) = ln["a"], ln["b"]
            da, db = math.hypot(ax - self.ex, ay - self.ey), math.hypot(bx - self.ex, by - self.ey)
            fx, fy = (bx, by) if da <= db else (ax, ay)
            if i and self.survey_used + min(da, db) + s.lane_segment_m > s.survey_m:
                self.survey_end = "budget"
                break
            if i == 0:
                # Transit to the first lane: driven, not counted as survey.
                sx, sy = (ax, ay) if da <= db else (bx, by)
                if not self.transit_to(c.route((self.ex, self.ey), (sx, sy))):
                    break
            self.lane(ln)
        if self.lost or self.returning:
            self.survey_end = "lost" if self.lost else "turned_back"
        self.survey_back = math.hypot(self.ex - ex, self.ey - ey)
        if not self.lost:
            self.returning = True
            for wx, wy in self._return_to_corridor():
                if not self.drive_to(wx, wy, ACT["return"]):
                    break
        for wx, wy in self._corridor_home():
            if self.lost:
                break
            self.drive_to(wx, wy, ACT["return"])
        self._before_dock()
        if not self.lost:
            # Home on the dock itself: drive the true remaining distance.
            d_home = math.hypot(self.tx - self.w.dock[0], self.ty - self.w.dock[1])
            if not self._can_home(d_home):
                self.lost = True
                self.event("lost", energy_kwh=rnd(self.energy, 4), reason="stranded", dist_m=rnd(d_home, 1))
            elif d_home > 0:
                self.act = ACT["return"]
                dt = d_home / self.v
                self.t += dt
                self.energy -= self.em["p_drive_w"] * dt / 3.6e6
                self.time["drive"] += dt
                self.d_total += d_home
            self.ex, self.ey = self.w.dock
            self.errx = self.erry = 0.0
            if self.energy <= 0:
                self.lost = True
                self.event("lost", energy_kwh=0.0, reason="battery")
        if self.lost:
            outcome = "lost"
        else:
            self.act = ACT["docked"]
            self.event("dock_arrive", energy_kwh=rnd(self.energy, 4))
            if self.turn_reason == "fault":
                outcome = "fault_return"
            elif self.energy < s.reserve_frac * s.battery_kwh - 1e-9:
                outcome = "below_reserve"
            else:
                outcome = "ok"
        self.outcome = outcome
        return self


# =================================================================== campaign

def single_run_ranges(s: Settings) -> WorldRanges:
    """A single run's world ranges: odometer drift, crater density and the
    starting-map cut pinned to their Settings values, so each is in the run
    id; every other range as WorldRanges. Drawn batches pass their own."""
    base = WorldRanges()
    return dc_replace(base, drift_frac=(s.drift_frac, s.drift_frac),
                      crater_n_ge10_per_km2=(s.crater_n_ge10_per_km2, s.crater_n_ge10_per_km2),
                      orbital_resolve_px=s.orbital_map_cut_m / base.orbital_dem_px_m)


class Campaign:
    def __init__(self, seed: int, s: Settings, ranges: WorldRanges | None = None, site: str | None = None):
        self.seed, self.s = int(seed), s
        self.ranges = ranges or single_run_ranges(s)
        self.world = make_world(seed, s, self.ranges, site)
        w = self.world
        self.energy = energy_model(s)
        self.scouts = [f"S{i + 1}" for i in range(s.n_scouts)]
        self.dock_reg = (w.dock[0] + w.draws["dock_reg_err"][0], w.dock[1] + w.draws["dock_reg_err"][1])
        # Routes keep out of the starting map's craters (the map the Scouts
        # localize with). Craters missing from it are the lidar's job.
        self.keepout_m = crater_keepout_m(s, self.ranges)
        hh, ww = w.slope.shape
        self.crater_block = crater_block(w.map_start, w.x0 + np.arange(ww) * w.cell,
                                         w.y0 + np.arange(hh) * w.cell, self.keepout_m)
        route = descent_route_cached(w.height, w.slope, w.floor, w.x0, w.y0, w.cell, w.dock,
                                     s.pitch_limit_deg, s.roll_limit_deg, self.crater_block)
        off = np.array(self.dock_reg) - np.array(w.dock)
        # The dock plans in the map frame from its registered position.
        self.corridor = [(float(x + off[0] * (1 - i / max(len(route) - 1, 1))),
                          float(y + off[1] * (1 - i / max(len(route) - 1, 1))))
                         for i, (x, y) in enumerate(route)]
        self.entry = self.corridor[-1]
        self.corridor_len = float(sum(math.hypot(b[0] - a[0], b[1] - a[1])
                                      for a, b in zip(self.corridor, self.corridor[1:])))
        self.entry_dist, self.entry_pred = entry_tree_cached(w.slope, w.height, w.x0, w.y0, w.cell, self.entry,
                                                             s.pitch_limit_deg, s.roll_limit_deg, self.crater_block)
        # The orbital slope's gradient, for straight legs judged by heading (straight_ok).
        self._grad = grad_from_slope(w.slope, w.height, w.cell)
        self._tan_lim = (math.tan(math.radians(s.pitch_limit_deg)), math.tan(math.radians(s.roll_limit_deg)))
        self.true_tree = cKDTree(w.craters[:, :2]) if len(w.craters) else None
        # True craters absent from the starting map: missing_mask over
        # w.craters, craters_missing those rows in order (crossing.score_added).
        if w.map_index is not None:
            # Map rows carry orbital error, so membership comes from the cut's own index.
            miss = np.ones(len(w.craters), bool)
            miss[w.map_index] = False
        elif len(w.craters) and len(w.map_start):
            dm, _ = cKDTree(w.map_start[:, :2]).query(w.craters[:, :2])
            miss = dm > 1e-6
        else:
            miss = np.ones(len(w.craters), bool)
        self.missing_mask = miss
        self.craters_missing = w.craters[miss]
        self.foot = footprint(s)
        self.map_rows = [list(map(float, r)) for r in w.map_start]
        self._rebuild_map()
        self.added: list = []
        self.pool: list = []
        self.finds: list = []
        self.true_find_xy: dict = {}
        self._fid = 0
        self.rim_window = deque(maxlen=s.p_est_window_rims)
        self.lanes = self._plan_lanes()
        self.lane_state = {ln["id"]: "pending" for ln in self.lanes}
        self.lane_owner: dict = {}      # lane id -> the sortie it was last reserved for
        self.sorties: list = []
        self.events: list = []
        self.poses: dict = {}
        self.added_by_sortie: dict = {}
        self.rig = None                 # camera navigation (sim/campaign_camera.py), built in run()
        self.step_arrays: dict = {}     # steps.npz, per sortie
        self.sortie_extra: dict = {}

    # ------------------------------------------------------------ helpers
    def _rebuild_map(self):
        self.map_arr = np.array(self.map_rows, float).reshape(-1, 3)
        self.map_tree = cKDTree(self.map_arr[:, :2]) if len(self.map_arr) else None

    def next_find_id(self):
        self._fid += 1
        return self._fid

    # ------------------------------------------------------------ routing
    def _cell(self, x, y):
        w = self.world
        h, wd = w.floor.shape
        i = min(max(int(round((y - w.y0) / w.cell)), 0), h - 1)
        j = min(max(int(round((x - w.x0) / w.cell)), 0), wd - 1)
        return i, j

    def drive_dist(self, x, y) -> float:
        """Driving distance from the floor entry under the slope limit (inf if
        none), from the nearest cell on the entry tree (_tree_cell: a point
        inside a mapped crater's keep-out is reached from beside it)."""
        return float(self.entry_dist[self._tree_cell((x, y))])

    def straight_ok(self, a, b) -> bool:
        """The line a-b stays under the slope limit and out of mapped craters
        (crater_block; the cells of a and b themselves excepted)."""
        w = self.world
        n = max(int(math.hypot(b[0] - a[0], b[1] - a[1]) / w.cell), 1)
        cells = [self._cell(a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])) for f in np.linspace(0.0, 1.0, n + 1)]
        ii = [c[0] for c in cells]
        jj = [c[1] for c in cells]
        hd = math.atan2(b[1] - a[1], b[0] - a[0])
        ends = {cells[0], cells[-1]}
        if any(self.crater_block[c] for c in cells if c not in ends):
            return False
        return bool((severity(self._grad[0][ii, jj], self._grad[1][ii, jj], hd, *self._tan_lim) <= 1.0).all())

    def _tree_cell(self, p):
        """The cell of p, or when that cell is off the entry tree (inside a
        mapped crater's keep-out) the nearest tree cell within 3 cells."""
        i, j = self._cell(*p)
        if np.isfinite(self.entry_dist[i, j]):
            return i, j
        w = self.world
        h, wd = self.entry_dist.shape
        best = None
        for a in range(max(i - 3, 0), min(i + 4, h)):
            for b in range(max(j - 3, 0), min(j + 4, wd)):
                if np.isfinite(self.entry_dist[a, b]):
                    dd = math.hypot(w.x0 + b * w.cell - p[0], w.y0 + a * w.cell - p[1])
                    if best is None or dd < best[0]:
                        best = (dd, (a, b))
        return best[1] if best else (i, j)

    def route(self, a, b):
        """Waypoints from a to b: straight if that line stays under the slope
        limit and out of mapped craters (straight_ok), else along the shortest-path tree from the floor entry (up
        from a to the first shared node, down to b). Ends at b."""
        b = (float(b[0]), float(b[1]))
        if self.straight_ok(a, b):
            return [b]
        w = self.world
        wd = w.floor.shape[1]
        ia, ib = self._tree_cell(a), self._tree_cell(b)
        if not (np.isfinite(self.entry_dist[ia]) and np.isfinite(self.entry_dist[ib])):
            return [b]

        def up(node):
            out = [node]
            while self.entry_pred[out[-1]] >= 0:
                out.append(int(self.entry_pred[out[-1]]))
            return out
        pa, pb = up(ia[0] * wd + ia[1]), up(ib[0] * wd + ib[1])
        sb = {n: k for k, n in enumerate(pb)}
        ka = next(k for k, n in enumerate(pa) if n in sb)
        nodes = pa[:ka + 1] + pb[:sb[pa[ka]]][::-1]
        pts = [(float(w.x0 + (n % wd) * w.cell), float(w.y0 + (n // wd) * w.cell)) for n in nodes[::5]]
        return pts[1:] + [b]

    def _plan_lanes(self):
        """Survey lanes: lane_segment_m pieces along x, survey_line_spacing_m
        apart, on the world's survey region (World.region, where the hidden
        ice lies: one region for both), drivable along the lane and reached
        from the floor entry."""
        s, w = self.s, self.world
        ex, ey = self.entry
        sp, L = s.survey_line_spacing_m, s.lane_segment_m
        h, wd = w.floor.shape
        # Lanes run along x (heading 0 or 180 deg: the same pitch and roll).
        drivable = severity(self._grad[0], self._grad[1], 0.0, *self._tan_lim) <= 1.0
        region = w.floor if w.region is None else w.region
        good = w.floor & region & drivable
        ri, rj = np.nonzero(region)
        if not len(ri):
            return []
        # The lane grid stays aligned on the floor entry; it spans the region.
        reach = float(np.hypot(w.x0 + rj * w.cell - ex, w.y0 + ri * w.cell - ey).max()) + L

        lanes = []
        ks = range(-int(reach // sp), int(reach // sp) + 1)
        for k in ks:
            y = ey + (k + 0.5) * sp
            for m in range(-int(reach // L) - 1, int(reach // L) + 1):
                xa, xb = ex + m * L, ex + (m + 1) * L
                xm = (xa + xb) / 2
                xs = np.arange(xa, xb + 1e-9, w.cell)
                jj = np.round((xs - w.x0) / w.cell).astype(int)
                ii = int(round((y - w.y0) / w.cell))
                if ii < 0 or ii >= h or jj.min() < 0 or jj.max() >= wd or not good[ii, jj].all():
                    continue
                if not math.isfinite(self.drive_dist(xm, y)):
                    continue
                lanes.append({"id": len(lanes), "a": (xa, y), "b": (xb, y),
                              "dist_entry": math.hypot(xm - ex, y - ey)})
        return lanes

    def _reserve_lanes(self, start_xy, budget, state=None):
        """Greedy chain of pending lanes, nearest first. survey_m counts the
        lanes and the drives between them; the approach from the descent end
        to the first lane and the drive back are transit, charged to energy
        and time but not to the survey, so once the floor near the descent
        end is surveyed, sorties drive farther to keep surveying survey_m."""
        state = self.lane_state if state is None else state
        out, used = [], 0.0
        x, y = start_xy
        ex, ey = self.entry
        pending = [ln for ln in self.lanes if state[ln["id"]] == "pending"]
        while pending:
            k = min(range(len(pending)), key=lambda i: min(math.hypot(pending[i]["a"][0] - x, pending[i]["a"][1] - y),
                                                           math.hypot(pending[i]["b"][0] - x, pending[i]["b"][1] - y)))
            ln = pending[k]
            da = math.hypot(ln["a"][0] - x, ln["a"][1] - y)
            db = math.hypot(ln["b"][0] - x, ln["b"][1] - y)
            nx, ny = ln["a"] if da > db else ln["b"]
            step = (min(da, db) if out else 0.0) + self.s.lane_segment_m
            if out and used + step > budget:
                break
            pending.pop(k)
            used += step
            x, y = nx, ny
            out.append(ln)
            state[ln["id"]] = "reserved"
        return out

    # ------------------------------------------------------------ the loop
    def run(self):
        s = self.s
        t_wall = time.perf_counter()
        if s.nav == "camera" and self.rig is None:
            from sim.campaign_camera import CameraRig
            self.rig = CameraRig(self)
        elif s.nav not in ("camera", "sampled"):
            raise ValueError(f"Settings.nav must be 'camera' or 'sampled', not {s.nav!r}")
        heap = []
        seq = 0
        # First launches one dock charge apart (assumed: the brief gives no
        # launch order, and every Scout starts full; spacing them by one
        # charge, brief p.6 '~3 h at the 1.5 kW dock', puts them in the turn
        # the one dock serves them in once the cycle runs).
        for i, sc in enumerate(self.scouts):
            heapq.heappush(heap, (i * s.dock_charge_h * 3600.0, 1, seq, "launch", sc, None)); seq += 1
        count = {sc: 0 for sc in self.scouts}
        alive = set(self.scouts)
        dock_free = 0.0
        while heap:
            t, _pri, _, kind, sc, payload = heapq.heappop(heap)
            if kind == "launch":
                if sc not in alive or count[sc] >= s.sorties_per_scout:
                    continue
                count[sc] += 1
                so = self._launch(sc, count[sc], t)
                if so.outcome == "lost":
                    alive.discard(sc)
                    heapq.heappush(heap, (self._loss_known_t(so), 0, seq, "lost", sc, so)); seq += 1
                else:
                    heapq.heappush(heap, (so.t, 0, seq, "arrive", sc, so)); seq += 1
                    t_due = so.t_launch + s.sortie_h * 3600.0
                    if not s.lost_data_relayed and so.t > t_due:
                        # No relay: at launch + sortie_h the dock cannot tell
                        # a late Scout from a lost one, and treats both alike.
                        heapq.heappush(heap, (t_due, 0, seq, "overdue", sc, so)); seq += 1
            elif kind == "overdue":
                self._release(payload)
            elif kind == "lost":
                self._apply(payload, t_arr=t, data=s.lost_data_relayed)
                self._sortie_record(payload)
            else:
                so = payload
                self._apply(so, t_arr=t)
                start = max(t, dock_free)
                wait = start - t
                used = s.battery_kwh - so.energy
                charge = used / s.dock_power_kw * 3600.0
                dock_free = start + charge
                so.time["wait"] = wait
                rows = self.poses[so.sid]
                last = list(rows[-1])
                if wait > 0:
                    rows.append([t] + last[1:8] + [ACT["waiting"]])
                    rows.append([start] + last[1:8] + [ACT["waiting"]])
                rows.append([start] + last[1:8] + [ACT["docked"]])
                rows.append([dock_free, *last[1:7], s.battery_kwh, ACT["docked"]])
                down = s.turnaround_h * 3600.0
                for mod in so.faults:
                    self.events.append({"t": rnd(t, 1), "sortie_id": so.sid, "scout": sc, "type": "swap",
                                        "x": rnd(self.world.dock[0], 2), "y": rnd(self.world.dock[1], 2),
                                        "module": mod, "downtime_h": s.swap_downtime_h})
                if so.faults:
                    down = max(down, s.swap_downtime_h * 3600.0)
                rec = self._sortie_record(so)
                rec["time_s"]["wait"] = rnd(wait, 1)
                heapq.heappush(heap, (dock_free + down, 1, seq, "launch", sc, None)); seq += 1
        self.t_end = max(r["t_end"] for r in self.sorties) if self.sorties else 0.0
        self._contact_gaps()
        self.events.sort(key=lambda e: (e["t"], e["sortie_id"] or "", e["type"]))
        self.wall_s = time.perf_counter() - t_wall
        return self

    def _launch(self, sc, n, t):
        s = self.s
        self.finds_at_launch = list(self.finds)
        if s.nav == "camera":
            from sim.campaign_camera import CameraSortie
            so = CameraSortie(self, sc, n, t)
        else:
            so = Sortie(self, sc, n, t)
        searches = []
        for f in sorted(self.finds, key=lambda f: math.hypot(f["est"][0] - self.entry[0], f["est"][1] - self.entry[1])):
            if len(searches) >= s.searches_per_sortie_max:
                break
            if f.get("_busy") is None and X.pick_searcher(f, [sc]) == sc:
                searches.append(f)
                f["_busy"] = so.sid
        drills = []
        for f in sorted(self.finds, key=lambda f: math.hypot(drill_xy(f)[0] - self.entry[0], drill_xy(f)[1] - self.entry[1])):
            if len(drills) >= s.drill_sites_max:
                break
            if f["status"] == "confirmed" and f.get("_busy") is None:
                drills.append(f)
                f["_busy"] = so.sid
        # Work items eat into survey_m as they are driven; reserved lanes left
        # undriven go back to the pool on arrival.
        lanes = self._reserve_lanes(self.entry, s.survey_m)
        so.planned_lanes = [ln["id"] for ln in lanes]
        for lid in so.planned_lanes:
            self.lane_owner[lid] = so.sid
        so.planned_drills = len(drills)
        so.run(searches, drills, lanes)
        self.poses[so.sid] = so.rows
        if s.nav == "camera":
            so.release()
            self.step_arrays.update(so.arrays)
            self.sortie_extra[so.sid] = {"steps": int(len(so.arrays[f"{so.sid}.step"])),
                                         "point_turns": so.point_turns, "waypoints_skipped": so.skipped,
                                         "checks_unreached": so.checks_unreached,
                                         "pingpong_blocks": so.rover.pingpong_blocks,
                                         "reversals": so.rover.reversals,
                                         "retraces": so.rover.retraces,
                                         "retrace_steps": so.rover.retrace_steps,
                                         "stuck_events": so.stuck_events,
                                         "drive_overhead": rnd(so.overhead(), 3),
                                         "rim_points": so.n_rim_pts, "rim_matched": so.n_rim_matched,
                                         "rim_wrong": so.n_rim_wrong, "rim_unpaired": so.n_rim_unpaired,
                                         **getattr(so, "extra", {})}
        return so

    def _loss_known_t(self, so: Sortie) -> float:
        """When the dock learns what a lost sortie did: the time of its lost
        event if its data is relayed (Settings.lost_data_relayed), else when
        it is overdue, launch + sortie_h: with no relay the dock cannot know
        when the loss came, and its results never reach it."""
        if self.s.lost_data_relayed:
            return next((float(e["t"]) for e in so.events if e["type"] == "lost"), so.t)
        return so.t_launch + self.s.sortie_h * 3600.0

    def _release(self, so: Sortie):
        """Give an absent sortie's work back to the pool: the lanes still
        reserved for it, and the finds it was sent to search or drill."""
        for lid in so.planned_lanes:
            if self.lane_state[lid] == "reserved" and self.lane_owner.get(lid) == so.sid:
                self.lane_state[lid] = "pending"
        for f in self.finds:
            if f.get("_busy") == so.sid:
                f["_busy"] = None

    def _take_find(self, f, so, t_arr, restored_from=None):
        """A find reaching the dock. find_sep_m holds at the dock too: a find
        within it of one the dock already holds (any status but
        unconfirmed, as Sortie._nearest_find) is a reading of that find,
        logged in passing by a Scout out at the same time, not a second find
        (draft 4.4: the check is the other Scout's deliberate search on a
        later sortie). It is absorbed (find_absorbed) and changes nothing:
        the held find keeps its own reading, so its searcher's check stays
        independent of the finder's. If the held find later comes back
        unconfirmed, its absorbed finds are offered again (_apply,
        find_restored), as a Scout takes a reading near an unconfirmed find
        as new evidence. restored_from: the find it was absorbed into."""
        s = self.s
        held = [g for g in self.finds if g.get("status") != "unconfirmed"
                and math.hypot(g["est"][0] - f["est"][0], g["est"][1] - f["est"][1]) <= s.find_sep_m]
        if held:
            g = min(held, key=lambda g: math.hypot(g["est"][0] - f["est"][0], g["est"][1] - f["est"][1]))
            g.setdefault("absorbed", []).append(f["find_id"])
            g.setdefault("_absorbed_finds", []).append(f)
            self.events.append({"t": rnd(t_arr, 1), "sortie_id": so.sid, "scout": so.scout, "type": "find_absorbed",
                                "x": rnd(self.world.dock[0], 2), "y": rnd(self.world.dock[1], 2),
                                "find_id": f["find_id"], "into": g["find_id"],
                                "dist_m": rnd(math.hypot(g["est"][0] - f["est"][0], g["est"][1] - f["est"][1]), 2)})
            return
        if restored_from is None:
            f["history"] = [[so.sid, "find"]]
        else:
            f.setdefault("history", [[f["sortie_id"], "find"]]).append([so.sid, f"restored from {restored_from}"])
            self.events.append({"t": rnd(t_arr, 1), "sortie_id": so.sid, "scout": so.scout, "type": "find_restored",
                                "x": rnd(self.world.dock[0], 2), "y": rnd(self.world.dock[1], 2),
                                "find_id": f["find_id"], "from": restored_from})
        f["_busy"] = None
        self.finds.append(f)

    def _apply(self, so: Sortie, t_arr, data=True):
        """What the dock does when a sortie's results reach it at t_arr (its
        arrival, or a lost Scout's _loss_known_t): maps, finds, lanes, merge.
        data False: a lost Scout whose data never reaches the dock. Its
        lanes and the finds it was given go back to the pool; nothing else
        changes. Its events stay in the record, which logs what happened."""
        s = self.s
        self.events.extend(so.events)
        for f in self.finds:
            if f.get("_busy") == so.sid:
                f["_busy"] = None
        if not data:
            self._release(so)
            self.added_by_sortie[so.sid] = 0
            self.map_size_after = len(self.map_rows)
            return
        # A part-driven lane is not given out again: its end was given up
        # unreached, and a later sortie would give it up the same way. An
        # undriven lane goes back to the pool unless the dock already gave
        # it to another sortie (_release, an overdue Scout).
        for lid in so.planned_lanes:
            if lid in so.lanes_done or lid in so.lanes_part:
                self.lane_state[lid] = "done" if lid in so.lanes_done else "part"
            elif self.lane_state[lid] == "reserved" and self.lane_owner.get(lid) == so.sid:
                self.lane_state[lid] = "pending"
        by_id = {f["find_id"]: f for f in self.finds}
        for fid, result, det in so.search_results:
            f = by_id[fid]
            f["status"] = result
            f.setdefault("history", []).append([so.sid, result])
            if det.get("est") is not None:
                f["confirm_est"] = [rnd(v, 2) for v in det["est"]]
            if result == "unconfirmed":
                for g in f.pop("_absorbed_finds", []):
                    self._take_find(g, so, t_arr, restored_from=fid)
        for f in so.new_finds:
            self._take_find(f, so, t_arr)
        by_id = {f["find_id"]: f for f in self.finds}
        for fid in so.drilled:
            by_id[fid]["status"] = "drilled"
            by_id[fid]["history"].append([so.sid, "drilled"])
        self.rim_window.extend(so.rims)
        self.pool.extend(so.sightings)
        self.added_by_sortie[so.sid] = 0
        if s.map_refinement and self.pool:
            added = X.merge_sightings(self.pool, self.map_arr, s, len(self.added) + 1)
            if added:
                drop = set()
                for a in added:
                    drop.update(a["members"])
                    drop.update(a.get("support", []))
                    # true_crater indexes self.craters_missing here; record()
                    # re-indexes it into the record's truth.craters_missing.
                    sc = X.score_added(a, self.world.craters, self.missing_mask, s)
                    rec = {"crater_id": a["crater_id"], "x": rnd(a["x"], 2), "y": rnd(a["y"], 2),
                           "d": rnd(a["d"], 2), "after_sortie": so.sid, "sightings": a["sightings"],
                           "support": len(a.get("support", [])),
                           "bound95": rnd(a.get("bound95"), 2), "stands_for": sc["stands_for"],
                           "true_crater": sc["true_crater"],
                           "true_offset_m": sc["true_offset_m"], "misplaced": sc["misplaced"],
                           "scouts": a.get("scouts"), "sorties": a.get("sorties")}
                    self.added.append(rec)
                    self.map_rows.append([a["x"], a["y"], a["d"]])
                    self.events.append({"t": rnd(t_arr, 1), "sortie_id": so.sid, "scout": so.scout,
                                        "type": "crater_added", "x": rnd(a["x"], 2), "y": rnd(a["y"], 2),
                                        "crater_id": a["crater_id"]})
                self.pool = [p for i, p in enumerate(self.pool) if i not in drop]
                self.added_by_sortie[so.sid] = len(added)
                self._rebuild_map()
        self.map_size_after = len(self.map_rows)

    def _sortie_record(self, so: Sortie):
        rec = {"sortie_id": so.sid, "scout": so.scout, "n": so.n, "t_start": rnd(so.rows[0][0], 1),
               "t_end": rnd(so.t, 1), "outcome": so.outcome, "faults": so.faults,
               "time_s": {k: rnd(v, 1) for k, v in so.time.items()},
               "energy_end_kwh": rnd(so.energy, 4), "distance_m": rnd(so.d_total, 1),
               "checks": so.n_checks, "fixes": so.n_fixes, "wrong_matches": so.n_wrong,
               "survey_m": rnd(so.survey_used, 1), "transit_m": rnd(so.transit_m + so.survey_back, 1), "map_craters": len(self.map_rows),
               "turn_back": so.turn_reason, "lanes_done": len(so.lanes_done), "lanes_part": len(so.lanes_part)}
        rec.update(self.sortie_extra.get(so.sid, {}))
        rec.update(self._completion(so))
        self.sorties.append(rec)
        so.rec = rec
        return rec

    def _completion(self, so: Sortie) -> dict:
        """Did the sortie do its planned work (draft 4.1-4.2)?

        Planned work is survey_m of survey and drill_sites_max drill sites
        (brief p.6). `completed` means: home with the reserve; the survey is
        done (its lane plan ran to the end: every lane it was given driven,
        or the next lane would not fit in survey_m, the same rule the lanes
        were reserved and driven by; not turned back or lost); every drill it
        was given is done; and the sortie, plus the drill time of any of its
        drill_sites_max sites it did not drill, fits in sortie_h and in the
        energy above the reserve. A sortie with nothing to drill is charged
        for the drill slots, so fixes that eat the stop budget show up even
        before any find is confirmed.
        """
        s = self.s
        survey_done = so.survey_end in ("lanes", "budget")
        n_drill = len(so.drilled)
        slots = max(s.drill_sites_max - n_drill, 0)
        dur_h = (so.t - so.rows[0][0]) / 3600.0
        fits_time = dur_h + slots * s.drill_h <= s.sortie_h
        e_left = so.energy - slots * s.drill_h * self.energy["p_drill_w"] / 1000.0
        fits_energy = e_left >= s.reserve_frac * s.battery_kwh
        completed = (so.outcome == "ok" and survey_done and n_drill >= getattr(so, "planned_drills", 0)
                     and fits_time and fits_energy)
        return {"completed": bool(completed), "survey_done": bool(survey_done), "survey_end": so.survey_end,
                "drills": n_drill,
                "drills_planned": getattr(so, "planned_drills", 0), "duration_h": rnd(dur_h, 3),
                "fits_time": bool(fits_time), "fits_energy": bool(fits_energy)}

    def _contact_gaps(self):
        s = self.s
        rng = rng_for(self.seed, 4)
        days = max(self.t_end, 1.0) / 86400.0
        n = int(rng.poisson(s.contact_gaps_per_month * days / 30.0))
        for _ in range(n):
            t0 = rng.uniform(0, self.t_end)
            dur = rng.uniform(0, s.contact_gap_max_days) * 86400.0
            for typ, tt in (("contact_lost", t0), ("contact_regained", min(t0 + dur, self.t_end))):
                self.events.append({"t": rnd(tt, 1), "sortie_id": None, "scout": None, "type": typ})

    # ------------------------------------------------------------ outputs
    def unrelayed_sorties(self) -> set:
        """Lost sorties whose data never reached the dock (lost_data_relayed
        false): their finds, searches, drills and coverage are left out of
        the summary and drills.csv, which take the dock's view."""
        if self.s.lost_data_relayed:
            return set()
        return {r["sortie_id"] for r in self.sorties if r["outcome"] == "lost"}

    def summary(self) -> dict:
        s = self.s
        sr = self.sorties
        skip = self.unrelayed_sorties()
        ev = [e for e in self.events if e.get("sortie_id") not in skip]
        lost_finds = {e["find_id"] for e in self.events if e["type"] == "find" and e.get("sortie_id") in skip}
        drills = [e for e in ev if e["type"] == "drill"]
        ends = [e for e in ev if e["type"] == "search_end"]
        fixes = sum(r["fixes"] for r in sr)
        wrong = sum(r["wrong_matches"] for r in sr)
        # Deposits a find's reading was on (footprint overlap at the finder's true position).
        hit = set()
        for fid, xy in self.true_find_xy.items():
            if fid not in lost_finds:
                hit.update(X.deposits_under(xy, self.world.ice, s))
        covered = self._covered_cells(skip)
        cov_set = set(map(tuple, covered.tolist())) if len(covered) else set()
        cell = self.world.cell
        in_area = [k for k, d in enumerate(self.world.ice)
                   if (int(round((d["x"] - self.world.x0) / cell)), int(round((d["y"] - self.world.y0) / cell))) in cov_set]
        row = {"run_id": self.run_id, "seed": self.seed, **summary_settings(s)}
        for k, v in self.world.draws.items():
            if k == "dock_reg_err":
                row["dock_reg_err_m"] = rnd(math.hypot(*v), 3)
            else:
                row[k] = rnd(v, 6) if isinstance(v, float) else v
        row.update({
            "sorties": len(sr),
            "sorties_ok": sum(r["outcome"] == "ok" for r in sr),
            "sorties_completed": sum(bool(r.get("completed")) for r in sr),
            "sorties_below_reserve": sum(r["outcome"] == "below_reserve" for r in sr),
            # Home with the reserve (draft 4.6): docked, any reason, energy at or above it.
            "sorties_home_reserve": sum(r["outcome"] in ("ok", "fault_return") and r["energy_end_kwh"] is not None
                                        and r["energy_end_kwh"] >= s.reserve_frac * s.battery_kwh - 1e-4 for r in sr),
            "sorties_fault_return": sum(r["outcome"] == "fault_return" for r in sr),
            "scouts_lost": sum(r["outcome"] == "lost" for r in sr),
            "drill_err_p95_m": rnd(np.percentile([e["true_err_m"] for e in drills], 95), 3) if drills else None,
            "checks_per_sortie": rnd(np.mean([r["checks"] for r in sr]), 3) if sr else None,
            "wrong_match_rate": rnd(wrong / fixes, 4) if fixes else None,
            "finds": len(self.finds),
            "confirmed": sum(e["result"] == "confirmed" for e in ends),
            "false_confirmed": sum(bool(e.get("false_confirmed")) for e in ends),
            "deposits_missed": sum(bool(e.get("missed")) for e in ends),
            "area_km2": rnd(len(cov_set) * cell * cell / 1e6, 4),
            "h_drive": rnd(sum(r["time_s"]["drive"] for r in sr) / 3600, 2),
            # Stopped time at checks only; the driving round a check's survey is in h_drive.
            "h_check": rnd(sum(r["time_s"]["check"] for r in sr) / 3600, 2),
            "h_reading": rnd(sum(r["time_s"]["reading"] for r in sr) / 3600, 2),
            "h_drill": rnd(sum(r["time_s"]["drill"] for r in sr) / 3600, 2),
            "h_wait": rnd(sum(r["time_s"]["wait"] or 0 for r in sr) / 3600, 2),
            # Additive (not in the handoffs list yet).
            "fixes": fixes,
            "searches": len(ends),
            # Begun and not finished (records without `started` logged only begun searches).
            "searches_abandoned": sum(e["type"] == "search_abandoned" and e.get("started") is not False for e in ev),
            "searches_dropped": sum(e["type"] == "search_abandoned" and e.get("started") is False for e in ev),
            "confirm_rate": rnd(sum(e["result"] == "confirmed" for e in ends) / len(ends), 3) if ends else None,
            "search_bound_over_limit": sum(bool(e.get("bound_over_limit")) for e in ends),
            "search_no_match": sum(e.get("reason") == "no_match" for e in ends),
            "search_no_readings": sum(e.get("reason") == "no_readings" for e in ends),
            "search_combined_bound_med_m": rnd(np.median([e["combined_bound95"] for e in ends]), 3) if ends else None,
            "sortie_h_mean": rnd(np.mean([r["duration_h"] for r in sr]), 3) if sr else None,
            "drills": len(drills),
            "drill_hit_rate": rnd(np.mean([e["hit"] for e in drills]), 3) if drills else None,
            "survey_err_p95_m": self._survey_err_p95(),
            "deposits_in_area": len(in_area),
            "deposits_unfound": sum(1 for k in in_area if k not in hit),
            "added_misplaced": sum(bool(a.get("misplaced")) for a in self.added),
            "added_duplicate": sum(a.get("stands_for") == "mapped" for a in self.added),
            "craters_added": len(self.added),
            "campaign_days": rnd(self.t_end / 86400, 2),
        })
        if s.nav == "camera":
            ex = self.sortie_extra.values()
            pts = sum(e["rim_points"] for e in ex)
            row.update({
                "steps": sum(e["steps"] for e in ex),
                "s_per_step": rnd(self.wall_s / max(self.rig.steps, 1), 3) if getattr(self, "wall_s", None) else None,
                "rim_points": pts,
                # The false-match rate the paper quotes (docs/handoffs.md; draft 4.2): of rim
                # points the filter paired with a mapped crater, the share paired with the wrong one.
                "false_match_rate": rnd(sum(e["rim_wrong"] for e in ex) / pts, 4) if pts else None,
                "unpaired_share": rnd(sum(e["rim_unpaired"] for e in ex) / (pts + sum(e["rim_unpaired"] for e in ex)), 4)
                if pts else None,
                "waypoints_skipped": sum(e["waypoints_skipped"] for e in ex),
                "h_check_with_drive": check_with_drive_h(self.events),   # every sortie, as the other h_* fields
            })
        return row

    def by_sortie(self) -> list:
        out = []
        for n in range(1, self.s.sorties_per_scout + 1):
            rs = [r for r in self.sorties if r["n"] == n]
            if not rs:
                continue
            row = {"run_id": self.run_id, "sortie_n": n,
                   "checks": sum(r["checks"] for r in rs), "wrong_matches": sum(r["wrong_matches"] for r in rs),
                   "map_craters": max(r["map_craters"] for r in rs),
                   "fixes": sum(r["fixes"] for r in rs), "sorties": len(rs)}
            if self.s.nav == "camera":
                pts = sum(r.get("rim_points", 0) for r in rs)
                row.update(rim_points=pts, false_match_rate=rnd(sum(r.get("rim_wrong", 0) for r in rs) / pts, 4)
                           if pts else None)
            out.append(row)
        return out

    def _survey_err_p95(self):
        """95th percentile of the true position error over pose rows logged
        while surveying or searching: the error finds and drills inherit."""
        errs = []
        for rows in self.poses.values():
            a = np.asarray(rows, float)
            a = a[np.isin(a[:, 8], (ACT["survey"], ACT["search"]))]
            if len(a):
                errs.append(np.hypot(a[:, 1] - a[:, 4], a[:, 2] - a[:, 5]))
        return rnd(np.percentile(np.concatenate(errs), 95), 3) if errs else None

    def _covered_cells(self, skip=frozenset()):
        """5 m cells within half a lane spacing of the true path driven with
        the neutron spectrometer reading: all driving (Sortie._after_move
        reads on every drive), up to the sortie's spectrometer fault.
        skip: sortie ids left out (unrelayed_sorties)."""
        dead = {}
        for e in self.events:
            if e["type"] == "fault" and e.get("module") == "neutron":
                dead.setdefault(e["sortie_id"], e["t"])
        pts = []
        for sid, rows in self.poses.items():
            if sid in skip:
                continue
            a = np.asarray(rows, float)
            if sid in dead:
                a = a[a[:, 0] <= dead[sid]]
            if len(a):
                pts.append(a[:, 1:3])
        if not pts:
            return np.zeros((0, 2), int)
        p = np.concatenate(pts)
        cell = self.world.cell
        half = self.s.survey_line_spacing_m / 2
        r = int(math.ceil(half / cell))
        oi, oj = np.meshgrid(np.arange(-r, r + 1), np.arange(-r, r + 1))
        m = np.hypot(oi, oj) * cell <= half
        oi, oj = oi[m], oj[m]
        cj = np.round((p[:, 0] - self.world.x0) / cell).astype(int)
        ci = np.round((p[:, 1] - self.world.y0) / cell).astype(int)
        cells = np.stack([(cj[:, None] + oj[None, :]).ravel(), (ci[:, None] + oi[None, :]).ravel()], 1)
        return np.unique(cells, axis=0)

    @property
    def run_id(self):
        return f"w{self.seed:05d}-{self.s.key()}"

    def record(self) -> dict:
        s, w = self.s, self.world
        # Crater lists cut to what the Scouts could have seen: within
        # fix_range_m + 10 m of any logged true position.
        allp = np.concatenate([np.asarray(r, float)[:, 1:3] for r in self.poses.values()]) \
            if self.poses else np.zeros((0, 2))
        near = s.fix_range_m + 10.0
        ptree = cKDTree(allp) if len(allp) else None

        def cut(arr):
            if ptree is None or not len(arr):
                return []
            d, _ = ptree.query(arr[:, :2], distance_upper_bound=near)
            return [[rnd(x, 2), rnd(y, 2), rnd(dd, 2)] for x, y, dd in arr[np.isfinite(d)]]

        # truth.craters_missing: cut to the driven neighbourhood, always keeping
        # every crater an added one points at; true_crater is re-indexed into it.
        cm = self.craters_missing
        keep = np.zeros(len(cm), bool)
        if ptree is not None and len(cm):
            d, _ = ptree.query(cm[:, :2], distance_upper_bound=near)
            keep = np.isfinite(d)
        for a in self.added:
            if a["true_crater"] is not None:
                keep[a["true_crater"]] = True
        new_idx = -np.ones(len(cm), int)
        new_idx[keep] = np.arange(int(keep.sum()))
        added = [dict(a, true_crater=(int(new_idx[a["true_crater"]]) if a["true_crater"] is not None else None))
                 for a in self.added]
        missing_rec = [[rnd(x, 2), rnd(y, 2), rnd(dd, 2)] for x, y, dd in cm[keep]]
        standins = [w.standin] if w.standin else []
        finds = []
        for f in self.finds:
            g = {k: v for k, v in f.items() if not k.startswith("_")}
            finds.append(g)
        return {
            "format": FORMAT,
            "run_id": self.run_id, "seed": self.seed,
            "made_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "nav": s.nav,
            **({"fix_spacing": spacing_status(s)} if s.check_policy == "fixed" else {}),
            **({"pipeline": self.rig.pipeline, "ground": self.rig.ground,
                "timing": {"wall_s": rnd(getattr(self, "wall_s", 0.0), 1), "setup_s": rnd(self.rig.t_setup, 1),
                           "scout_steps": self.rig.steps, "s_per_step": self.rig.s_per_step(),
                           "frames": dict(self.rig.frames),
                           "note": "wall seconds; s_per_step splits each Scout-step's pipeline time; "
                                   "frames: steps rendered, and skipped by the render gate "
                                   "(sim/campaign_camera.py GATE_*) or a camera fault"}}
               if self.rig is not None else {}),
            "settings": json.loads(json.dumps(asdict(s), default=list)),
            "world": {k: (rnd(v, 6) if isinstance(v, float) else v) for k, v in w.draws.items()},
            "world_ranges": json.loads(json.dumps(asdict(self.ranges), default=list)),
            "terrain": {"site": w.site, "file": w.file, "x0": w.x0, "y0": w.y0, "cell": w.cell,
                        "bounds": [rnd(b, 2) for b in w.bounds]},
            "dock": {"x": rnd(w.dock[0], 2), "y": rnd(w.dock[1], 2)},
            "corridor": [[rnd(x, 2), rnd(y, 2)] for x, y in self.corridor],
            "energy": {k: (rnd(v, 4) if isinstance(v, float) else v) for k, v in self.energy.items()},
            "scouts": self.scouts,
            "standins": standins,
            "crater_map": {"start": cut(w.map_start), "added": added,
                           "scope": f"start and truth.craters_missing list only craters within {near:g} m of a "
                                    f"driven path; the world holds {len(w.craters)} detectable craters"},
            "finds": finds,
            "sorties": sorted(self.sorties, key=lambda r: (r["t_start"], r["scout"])),
            "events": self.events,
            "truth": {"label": "hidden truth",
                      "ice": [{k: rnd(v, 3) for k, v in d.items()} for d in w.ice],
                      "craters_missing": missing_rec,
                      "ice_profile": "peak * (threshold/peak)^(r^2/R^2), summed over deposits"},
            "summary": self.summary(),
        }

    def save(self, batch_id: str, out_root: Path | None = None) -> Path:
        root = Path(out_root or CAMPAIGN_DIR) / batch_id / self.run_id
        root.mkdir(parents=True, exist_ok=True)
        rec = self.record()
        (root / "record.json").write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8")
        arrs = {sid: np.asarray(rows, np.float32).reshape(-1, len(POSE_COLS)) for sid, rows in self.poses.items()}
        np.savez_compressed(root / "poses.npz", **arrs)
        if self.rig is not None:
            rig = self.rig
            extra = {"map_craters": np.asarray(rig.map_tab, np.float32).reshape(-1, 3),
                     "true_craters": np.asarray(rig.true_tab, np.float32).reshape(-1, 3),
                     "lidar_el_deg": rig.lidar_el, "lidar_az_deg": rig.lidar_az}
            np.savez_compressed(root / "steps.npz", **self.step_arrays, **extra)
        return root


# Design choices swept on purpose; every one goes in summary.csv, as does
# every other Settings field a run holds off its default (summary_settings).
SWEPT = ["site", "nav", "n_scouts", "check_policy", "fixed_row", "map_refinement", "top_speed_mps", "check_stop_s",
         "drill_limit_m", "avg_load_w", "sightings_to_add", "drift_mode", "star_tracker",
         # the ground and the filter (docs/terrain/position.md; A24 eqs. 3-6), main case and test cases
         "ground_roughness", "ground_rough_rms_m", "slope_test", "cam_display", "crater_n_ge10_per_km2",
         "orbital_map_cut_m", "pf_scale_walk",
         # assumed inputs swept for sensitivity
         "p_wrong_per_missing", "confirm_bound_max_m", "bound_model"]


def summary_settings(s: Settings, spacing_m=None) -> dict:
    """A summary row's settings: the SWEPT fields, fix_spacing_m (the 'fixed'
    policy's spacing, spacing_status; spacing_m when given, else computed;
    None under other policies), then every other Settings field off its
    default, which is all --set and --sweep can change."""
    row = {k: getattr(s, k) for k in SWEPT}
    if s.check_policy == "fixed":
        row["fix_spacing_m"] = rnd(spacing_m if spacing_m is not None else spacing_status(s)["spacing_m"], 3)
    else:
        row["fix_spacing_m"] = None
    d = Settings()
    row.update({f.name: getattr(s, f.name) for f in fields(Settings)
                if f.name not in row and getattr(s, f.name) != getattr(d, f.name)})
    return row


def summary_table(rows) -> list:
    """summary.csv's rows. A Settings field one row carries and another does
    not is at its default in the other (summary_settings), so it is filled
    with the default there."""
    names = {f.name for f in fields(Settings)}
    d = Settings()
    keys = [k for k in dict.fromkeys(k for r in rows for k in r) if k in names]
    return [{**r, **{k: getattr(d, k) for k in keys if k not in r}} for r in rows]


def check_with_drive_h(events):
    """Hours of whole checks: each check event's fix_h, from the start of the
    drive to its survey to the fix (driving and photo stops); None when no
    check carries fix_h (sampled runs, whose checks are a stop only)."""
    fh = [e["fix_h"] for e in events if e["type"] == "check" and e.get("fix_h") is not None]
    return rnd(sum(fh), 2) if fh else None


def parse_value(field_type, text):
    if field_type in (bool, "bool"):
        return text.lower() in ("1", "true", "yes", "on")
    if field_type in (int, "int"):
        return int(text)
    if field_type in (float, "float"):
        return float(text)
    return text


def settings_from(pairs) -> Settings:
    types = {f.name: f.type for f in fields(Settings)}
    kw = {}
    for p in pairs or []:
        k, v = p.split("=", 1)
        if k not in types:
            raise SystemExit(f"unknown setting {k}")
        kw[k] = parse_value(types[k], v)
    return Settings(**kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--set", nargs="*", default=[], help="Settings overrides, name=value")
    ap.add_argument("--batch-id", default="single")
    ap.add_argument("--world-ranges", action="store_true",
                    help="draw drift from WorldRanges as a batch does (default: Settings.drift_frac)")
    a = ap.parse_args()
    s = settings_from(a.set)
    t0 = time.perf_counter()
    c = Campaign(a.seed, s, WorldRanges() if a.world_ranges else None).run()
    t_sim = time.perf_counter() - t0
    root = c.save(a.batch_id)
    t_all = time.perf_counter() - t0
    sm = c.summary()
    print(f"{c.run_id}: {len(c.sorties)} sorties, simulated in {t_sim:.1f} s ({t_all:.1f} s with writing) -> {root}")
    for k, v in sm.items():
        print(f"  {k:24} {v}")


if __name__ == "__main__":
    main()
