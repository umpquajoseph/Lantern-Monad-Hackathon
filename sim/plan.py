"""What a Scout plans with, and how it plans (docs/spec.md steps 2 and 4).

Everything here is in the believed world frame: the Scout plans on what it
knows, never on the truth.

- Orbital knowledge (`Knowledge`): ground over 15 deg on the LOLA 5 m slope,
  the interiors of the craters on the map it carries, and the survey region
  (PSR floor under the slope limit within reach of the dock), all on the run
  ground's 1 m grid. Planning on the orbital slope and checking at the
  Scout's own scale while driving is VIPER's practice (docs/terrain/position.md
  row 10).
- Survey blocks and lanes: square blocks over the region, ordered by
  driving distance from the dock, each swept by east-west lanes
  Settings.survey_line_spacing_m apart.
- Routes: A* on the 1 m grid, shortened to straight segments (docs/spec.md:
  straight segments at top speed).
- Fix landmarks (`thread_landmarks`): for each fix, a mapped crater 7.5 to
  20 m across reached before the fix falls due; the route is planned through
  it, its half circle replacing a stretch of route (docs/spec.md step 4,
  chosen when the route is planned).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from scipy.spatial import cKDTree

from sim.grid_plan import astar, distance_field, nearest_free, shorten


@dataclass
class GridGeom:
    """The run ground's grid: cell [i, j] centre at (x0 + j*cell, y0 + i*cell)."""
    x0: float
    y0: float
    cell: float
    shape: tuple

    def cell_of(self, x, y):
        i = int(round((y - self.y0) / self.cell))
        j = int(round((x - self.x0) / self.cell))
        return (min(max(i, 0), self.shape[0] - 1), min(max(j, 0), self.shape[1] - 1))

    def xy_of(self, i, j):
        return (self.x0 + j * self.cell, self.y0 + i * self.cell)

    def cells_to_xy(self, cells):
        c = np.asarray(cells, np.float64)
        return np.column_stack([self.x0 + c[:, 1] * self.cell, self.y0 + c[:, 0] * self.cell])


def disk_mask(geom: GridGeom, craters, extra_m: float) -> np.ndarray:
    """Cells within d/2 + extra_m of any crater centre."""
    m = np.zeros(geom.shape, bool)
    c = geom.cell
    H, W = geom.shape
    for x, y, d in craters:
        r = d / 2.0 + extra_m
        i0 = max(int(math.floor((y - r - geom.y0) / c)), 0)
        i1 = min(int(math.ceil((y + r - geom.y0) / c)), H - 1)
        j0 = max(int(math.floor((x - r - geom.x0) / c)), 0)
        j1 = min(int(math.ceil((x + r - geom.x0) / c)), W - 1)
        if i1 < i0 or j1 < j0:
            continue
        yy = geom.y0 + np.arange(i0, i1 + 1) * c - y
        xx = geom.x0 + np.arange(j0, j1 + 1) * c - x
        m[i0:i1 + 1, j0:j1 + 1] |= (xx[None, :] ** 2 + yy[:, None] ** 2) <= r * r
    return m


def sample_site(geom: GridGeom, site_arr, sx0, sy0, scell):
    """Nearest-neighbour sample of a 5 m site grid onto the run grid."""
    H, W = geom.shape
    x = geom.x0 + np.arange(W) * geom.cell
    y = geom.y0 + np.arange(H) * geom.cell
    j = np.clip(np.rint((x - sx0) / scell).astype(np.int64), 0, site_arr.shape[1] - 1)
    i = np.clip(np.rint((y - sy0) / scell).astype(np.int64), 0, site_arr.shape[0] - 1)
    return site_arr[np.ix_(i, j)]


class Knowledge:
    """The orbital map a Scout plans on, at the run ground's 1 m cells."""

    def __init__(self, geom: GridGeom, world, settings, half_width_m: float, edge_margin_m: float):
        self.geom = geom
        self.s = settings
        self.half_width_m = half_width_m
        slope = sample_site(geom, world.slope, world.x0, world.y0, world.cell)
        self.steep = np.nan_to_num(slope, nan=90.0) > settings.pitch_limit_deg
        self.region = sample_site(geom, world.region, world.x0, world.y0, world.cell).astype(bool)
        e = int(math.ceil(edge_margin_m / geom.cell))
        self.edge = np.ones(geom.shape, bool)
        self.edge[e:-e, e:-e] = False
        self.crater_map = np.zeros((0, 3))
        self.craters_blocked = np.zeros(geom.shape, bool)
        self.blocked = self.steep | self.edge

    def set_map(self, crater_map):
        """The crater map the Scout carries: its interiors, widened by the
        Scout's half width, are no-go."""
        self.crater_map = np.asarray(crater_map, np.float64)
        self.craters_blocked = disk_mask(self.geom, self.crater_map, self.half_width_m)
        self.blocked = self.steep | self.edge | self.craters_blocked

    # ------------------------------------------------------------ routes
    def route(self, a_xy, b_xy, blocked=None, margin_m=200.0):
        """Straight-segment route (n, 2) believed xy from a to b, or None.
        Searches a window round the two ends, widening it if needed."""
        blocked = self.blocked if blocked is None else blocked
        g = self.geom
        a = nearest_free(blocked, g.cell_of(*a_xy))
        b = nearest_free(blocked, g.cell_of(*b_xy))
        if a is None or b is None:
            return None
        for m in (margin_m, margin_m * 4, None):
            if m is None:
                win = None
            else:
                mc = int(m / g.cell)
                win = (min(a[0], b[0]) - mc, min(a[1], b[1]) - mc, max(a[0], b[0]) + mc + 1, max(a[1], b[1]) + mc + 1)
            p = astar(blocked, a, b, win)
            if p is not None:
                p = shorten(blocked, p)
                xy = g.cells_to_xy(p)
                xy[0] = a_xy if not blocked[g.cell_of(*a_xy)] else xy[0]
                return xy
        return None

    def home_field(self, dock_xy):
        """Driving distance (m) to the believed dock from every cell, on the
        orbital map alone."""
        d = nearest_free(self.blocked, self.geom.cell_of(*dock_xy))
        return distance_field(self.blocked, d[0], d[1]) * self.geom.cell

    # ------------------------------------------------------------ survey
    def blocks(self, home, block_m):
        """Survey blocks: squares of block_m tiling the region, each with its
        lanes. Ordered by driving distance from the dock (home field)."""
        g = self.geom
        ii, jj = np.nonzero(self.region & ~self.blocked)
        if not len(ii):
            return []
        nb = int(round(block_m / g.cell))
        out = []
        keys = np.stack([ii // nb, jj // nb], 1)
        uniq = np.unique(keys, axis=0)
        for bi, bj in uniq:
            i0, j0 = bi * nb, bj * nb
            sub = (self.region & ~self.blocked)[i0:i0 + nb, j0:j0 + nb]
            if sub.sum() < 0.1 * nb * nb:
                continue
            reach = home[i0:i0 + nb, j0:j0 + nb][sub]
            reach = reach[np.isfinite(reach)]
            if not len(reach):
                continue
            out.append({"block": (int(bi), int(bj)), "cells": (int(i0), int(j0), int(nb)),
                        "dist_m": float(np.median(reach)), "free_share": float(sub.mean())})
        out.sort(key=lambda b: b["dist_m"])
        for k, b in enumerate(out):
            b["id"] = k
        return out

    def lanes(self, block, spacing_m, min_len_m=10.0):
        """East-west lane segments [(x_a, y), (x_b, y)] inside one block, where
        the region is open, in boustrophedon order from the south."""
        g = self.geom
        i0, j0, nb = block["cells"]
        step = max(1, int(round(spacing_m / g.cell)))
        ok = self.region & ~self.blocked
        segs = []
        for k, i in enumerate(range(i0 + step // 2, min(i0 + nb, g.shape[0]), step)):
            row = ok[i, j0:j0 + nb]
            if not row.any():
                continue
            # runs of open cells, joined across short gaps the local planner can skirt
            idx = np.flatnonzero(row)
            runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
            joined = [runs[0]]
            for r in runs[1:]:
                if r[0] - joined[-1][-1] <= int(30 / g.cell):
                    joined[-1] = np.concatenate([joined[-1], r])
                else:
                    joined.append(r)
            row_segs = [(g.xy_of(i, j0 + r[0]), g.xy_of(i, j0 + r[-1])) for r in joined
                        if (r[-1] - r[0]) * g.cell >= min_len_m]
            if k % 2:
                row_segs = [(b, a) for a, b in row_segs[::-1]]
            segs.extend(row_segs)
        return segs


def polyline_s(xy):
    d = np.hypot(*np.diff(xy, axis=0).T)
    return np.concatenate([[0.0], np.cumsum(d)])


def point_at(xy, s_cum, s):
    """Point at arc length s along a polyline."""
    s = min(max(s, 0.0), s_cum[-1])
    k = int(np.searchsorted(s_cum, s, side="right") - 1)
    k = min(k, len(xy) - 2)
    seg = s_cum[k + 1] - s_cum[k]
    t = 0.0 if seg <= 0 else (s - s_cum[k]) / seg
    return xy[k] + t * (xy[k + 1] - xy[k])


def project(xy, s_cum, p, k_lo=0, k_hi=None):
    """(s, distance) of the nearest point to p on segments k_lo..k_hi."""
    k_hi = len(xy) - 1 if k_hi is None else min(k_hi, len(xy) - 1)
    a = xy[k_lo:k_hi]
    b = xy[k_lo + 1:k_hi + 1]
    if not len(a):
        return s_cum[-1], float(np.hypot(*(xy[-1] - p)))
    ab = b - a
    L2 = np.maximum((ab ** 2).sum(1), 1e-12)
    t = np.clip(((p - a) * ab).sum(1) / L2, 0, 1)
    q = a + t[:, None] * ab
    d = np.hypot(*(q - p).T)
    k = int(np.argmin(d))
    return float(s_cum[k_lo + k] + t[k] * np.sqrt(L2[k])), float(d[k])


def densify(xy, step):
    """Points every `step` metres along a polyline (ends kept)."""
    s = polyline_s(xy)
    n = max(int(math.ceil(s[-1] / step)), 1)
    return np.array([point_at(xy, s, v) for v in np.linspace(0, s[-1], n + 1)])


def half_circle(c, r, entry, step_m=2.0):
    """Points on the half circle of centre c and radius r from `entry`
    counter-clockwise to the opposite point, about step_m apart (ends kept).
    Counter-clockwise is the way Sortie.fix drives it."""
    th0 = math.atan2(entry[1] - c[1], entry[0] - c[0])
    n = max(int(math.ceil(math.pi * r / step_m)), 2)
    th = th0 + np.linspace(0.0, math.pi, n + 1)
    return np.column_stack([c[0] + r * np.cos(th), c[1] + r * np.sin(th)])


def thread_landmarks(route, crater_map, d_since_fix, spacing_m, d_range, offset_m, max_off_m, exclude=(), rejoin_m=0.0,
                     pick="nearest", detour=1.0):
    """Plan a route through its fix landmarks (docs/spec.md step 4: the
    landmark is chosen when the route is planned, and the route passes it).

    route: (n, 2) believed xy, planned on the orbital map. A candidate is a
    mapped crater with d in d_range. Its circle, radius r = d/2 + offset_m,
    is driven as the half circle between two opposite points on the
    diameter along the route's direction there: the entry behind, the exit
    ahead. The route leaves its line where the entry projects onto it, runs
    to the entry, drives the half circle, and goes from the exit to where the
    exit projects onto the line; the half circle and these two legs replace
    the stretch of route between. A route that passes through the circle has
    short legs; one that passes off to the side bends out to it.

    A candidate is one pass of the route by a crater whose centre lies
    within r + spacing_m/2 of it: a route that passes a crater several times
    (survey lanes) offers it once per pass. A fix is
    placed only where one falls due (docs/spec.md step 4): while the
    distance since the last fix plus the route left exceeds spacing_m. That
    distance runs from the last exit, or for the first fix from d_since_fix
    plus rejoin_m (from here to the route's start). Distance still to drive
    is planned route length times `detour`, the sortie's measured driving
    per metre of route (lidar detours). Among the candidates
    whose entry comes before the fix falls due, those within r + max_off_m
    of the line are preferred, and of them the one nearest the line
    (shortest two legs); if none is that close, the nearest reached in time
    beyond it. pick="furthest" takes the one that advances furthest net of
    its legs instead. If none comes before, the one reached first, logged as
    late. The crater of the fix before is never taken again next.
    `exclude`: map ids not to use.

    Returns (route with the half circles in it, landmarks): each landmark is
    {map_id, x, y, d, r, s, s_exit, late, legs}, s and s_exit the arc
    lengths of its entry and exit on the returned route, legs the planned
    distances from the line to the entry and from the exit back to it.
    """
    if route is None or len(route) < 2 or not len(crater_map):
        return route, []
    route = np.asarray(route, np.float64)
    s_cum = polyline_s(route)
    pts = densify(route, 1.0)
    s_pts = polyline_s(pts)
    lo, hi = d_range
    cm = np.asarray(crater_map, np.float64)
    ok = np.flatnonzero((cm[:, 2] >= lo) & (cm[:, 2] <= hi))
    ok = np.array([m for m in ok if m not in exclude], np.int64)
    if not len(ok):
        return route, []
    # candidates within reach of the line: the legs out and back fit one spacing;
    # one per pass of the route by the crater (a run of route points within reach)
    reach = cm[ok, 2] / 2 + offset_m + max(spacing_m / 2, max_off_m)
    near = cKDTree(pts).query_ball_point(cm[ok, :2], reach)
    passes = []
    for mid, idx in zip(ok, near):
        if not idx:
            continue
        idx = np.sort(np.asarray(idx))
        dk = np.hypot(pts[idx, 0] - cm[mid, 0], pts[idx, 1] - cm[mid, 1])
        for run in np.split(np.arange(len(idx)), np.flatnonzero(np.diff(idx) > 3) + 1):
            j = run[int(np.argmin(dk[run]))]
            passes.append((int(mid), float(dk[j]), int(idx[j])))
    cand = []
    for mid, dd, k in passes:
        x, y, d = cm[mid]
        c = np.array([x, y])
        r = d / 2.0 + offset_m
        s_c = float(s_pts[k])
        u = point_at(route, s_cum, s_c + 5.0) - point_at(route, s_cum, s_c - 5.0)
        nu = float(np.hypot(*u))
        if nu < 1e-6:
            continue
        u /= nu
        entry, exit_ = c - r * u, c + r * u
        # project the ends onto the route near the landmark
        k_lo = max(int(np.searchsorted(s_cum, s_c - 2 * r - dd, side="right")) - 1, 0)
        k_hi = int(np.searchsorted(s_cum, s_c + 2 * r + dd)) + 1
        s_a, leg_a = project(route, s_cum, entry, k_lo, k_hi)
        s_b, leg_b = project(route, s_cum, exit_, k_lo, k_hi)
        if s_a < 1.0 or s_b <= s_a:
            continue                    # at the route's start, or not ahead
        cand.append((s_a, s_b, leg_a, leg_b, int(mid), float(x), float(y), float(d), r, entry, exit_,
                     bool(dd <= r + max_off_m)))
    cand.sort(key=lambda c: c[0])
    chosen = []
    prev = None
    cur = 0.0                           # route arc length the Scout is back on
    carry = d_since_fix + detour * rejoin_m     # driven since the last fix when it is back on the route
    while True:
        ahead = [c for c in cand if c[0] > cur and c[4] != prev]
        if not ahead or carry + detour * (s_cum[-1] - cur) <= spacing_m:
            break                       # none left, or the route ends before a fix falls due
        cost = [carry + detour * ((c[0] - cur) + c[2]) for c in ahead]
        fit = [c for c, v in zip(ahead, cost) if v <= spacing_m]
        late = not fit
        if fit and pick == "nearest":
            near = [c for c in fit if c[11]] or fit
            c = min(near, key=lambda c: c[2] + c[3])
        elif fit:
            c = max(fit, key=lambda c: c[1] - c[2] - c[3])
        else:
            c = ahead[int(np.argmin(cost))]
        chosen.append((c, late))
        prev = c[4]
        cur = c[1]
        carry = detour * c[3]
    # build the route: the line up to each leg out, the half circle, the leg back
    out = [route[0]]
    L = 0.0
    lms = []

    def add(p):
        nonlocal L
        p = np.asarray(p, np.float64)
        step = float(np.hypot(*(p - out[-1])))
        if step > 1e-6:
            L += step
            out.append(p)

    def stretch(a, b):
        """Route vertices strictly between arc lengths a and b, then the point at b."""
        for k in np.flatnonzero((s_cum > a) & (s_cum < b)):
            add(route[k])
        add(point_at(route, s_cum, b))

    s_from = 0.0
    for (s_a, s_b, leg_a, leg_b, mid, x, y, d, r, entry, exit_, _), late in chosen:
        stretch(s_from, s_a)
        arc = half_circle(np.array([x, y]), r, entry)
        add(arc[0])
        s_entry = L
        for p in arc[1:]:
            add(p)
        lms.append({"map_id": mid, "x": x, "y": y, "d": d, "r": r, "s": s_entry, "s_exit": L, "late": late,
                    "legs": [float(leg_a), float(leg_b)]})
        add(point_at(route, s_cum, s_b))
        s_from = s_b
    stretch(s_from, s_cum[-1])
    return np.array(out), lms
