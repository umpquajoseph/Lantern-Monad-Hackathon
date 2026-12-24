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
  Settings.survey_line_spacing_m apart, east-west or north-south, cell by
  cell (`Knowledge.lanes`); or, with Settings.survey_pattern 'viper',
  tracks in both directions Settings.survey_viper_spacing_m apart
  (`Knowledge.tracks`).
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

from scipy.sparse.csgraph import dijkstra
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

    def stepping_route(self, a_xy, b_xy, leg_m, offset_m, blocked=None, corridor_m=150.0, sides=8, grow=1.25):
        """docs/spec.md 'Rules on trial', stepping stones: the shortest route from a to b that is never more than leg_m
        from passing one mapped crater to passing the next. It goes by viewing points offset_m outside the rims of
        mapped landmark craters (Settings.fix_crater_d_m) within corridor_m of the plain route (assumed; `sides` points
        round each, on open ground), each leg planned as any route. Where the map leaves no such way, leg_m grows by
        `grow` until there is one. Returns (route, the leg it holds) or (plain route, None) when no crater helps."""
        plain = self.route(a_xy, b_xy, blocked=blocked)
        if plain is None:
            return None, None
        blk = self.blocked if blocked is None else blocked
        g = self.geom
        line = densify(plain, 5.0)
        lo, hi = self.s.fix_crater_d_m
        cm = self.crater_map[(self.crater_map[:, 2] >= lo) & (self.crater_map[:, 2] <= hi)]
        cm = cm[cKDTree(line).query(cm[:, :2])[0] <= corridor_m]
        th = np.arange(sides) * 2 * np.pi / sides
        r = cm[:, 2, None] / 2 + offset_m
        pts = np.stack([cm[:, 0, None] + r * np.cos(th), cm[:, 1, None] + r * np.sin(th)], -1).reshape(-1, 2)
        ij = np.rint((pts[:, ::-1] - [g.y0, g.x0]) / g.cell).astype(int)
        ok = ((ij >= 0) & (ij < g.shape)).all(1)
        ok[ok] = ~blk[ij[ok, 0], ij[ok, 1]]
        P = np.vstack([a_xy, b_xy, pts[ok]])
        full = float(polyline_s(plain)[-1])
        driven = {}                     # leg (i, j) -> its planned route and length, planned once
        while leg_m < full:
            D = cKDTree(P).sparse_distance_matrix(cKDTree(P), leg_m, output_type="coo_matrix").tocsr()
            for (i, j), (_, L) in driven.items():
                if D[i, j] > 0:
                    D[i, j] = L if L <= leg_m else 1e9
            while True:
                dist, prev = dijkstra(D, indices=0, return_predecessors=True)
                if dist[1] >= 1e9:
                    break
                path = [1]
                while path[-1] != 0:
                    path.append(int(prev[path[-1]]))
                path = path[::-1]
                new = [q for q in zip(path[:-1], path[1:]) if q not in driven]
                for i, j in new:
                    leg = self.route(P[i], P[j], blocked=blocked, margin_m=30.0)
                    L = np.inf if leg is None else float(polyline_s(leg)[-1])
                    driven[i, j] = leg, L
                    D[i, j] = max(L, 1e-3) if L <= leg_m else 1e9
                if not new:
                    legs = [driven[q][0] for q in zip(path[:-1], path[1:])]
                    return np.vstack([legs[0]] + [q[1:] for q in legs[1:]]), leg_m
            leg_m *= grow
        return plain, None

    def lane_leg(self, a, z, margin_m=30.0):
        """A survey lane from a to z: straight over open ground, and round each
        stretch of no-go ground on it by the shortest way from the open ground
        just before the stretch to just after it, so the lane leaves its line
        only where it must (a route planned from a to z in one piece cuts
        diagonally across the neighbouring lanes)."""
        g = self.geom
        a, z = np.asarray(a, np.float64), np.asarray(z, np.float64)
        n = max(int(math.ceil(float(np.hypot(*(z - a))) / g.cell)), 1)
        pts = a + np.linspace(0.0, 1.0, n + 1)[:, None] * (z - a)
        blk = np.array([self.blocked[g.cell_of(*p)] for p in pts])
        if not blk.any():
            return np.array([a, z])
        idx = np.flatnonzero(blk)
        runs = [[int(r[0]), int(r[-1])] for r in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)]
        pad = 2                         # cells of open ground either side of a stretch
        merged = [runs[0]]
        for r in runs[1:]:
            if r[0] - pad <= merged[-1][1] + pad:
                merged[-1][1] = r[1]
            else:
                merged.append(r)
        out = [a]
        for k0, k1 in merged:
            p0, p1 = pts[max(k0 - pad, 0)], pts[min(k1 + pad, n)]
            det = self.route(p0, p1, margin_m=margin_m)
            if det is None:
                continue                # no way round on the map: the lane stays on its line here
            for q in (p0, *det[1:]):
                if float(np.hypot(*(q - out[-1]))) > 1e-6:
                    out.append(np.asarray(q, np.float64))
        if float(np.hypot(*(z - out[-1]))) > 1e-6:
            out.append(z)
        return np.array(out)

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

    def lanes(self, block, spacing_m, start_xy, min_len_m=10.0):
        """Lane segments [(a, z)] inside one block where the region is open,
        in the order they are driven.

        Lanes run east-west or north-south, whichever joins its lanes with
        less driving between them (fewer turns, less sidestep from one lane's
        end to the next lane's start). Each line's open
        stretches are joined across gaps of 30 m or less (the route skirts a
        crater there). The block is then split into cells: runs of
        neighbouring lines whose stretches overlap one to one (a
        boustrophedon decomposition). Each cell is swept back and forth from
        one corner to the opposite side, so the Scout enters each cell once
        and never drives back over a cell's lanes. Cells are taken nearest
        corner first, starting from start_xy."""
        i0, j0, nb = block["cells"]
        win = (self.region & ~self.blocked)[i0:i0 + nb, j0:j0 + nb]
        best = None
        for axis in (1, 0):             # 1: lines are rows (east-west lanes); 0: columns (north-south)
            out = self._sweep(block, self._lines(win, axis, spacing_m, min_len_m), axis, start_xy)
            between = sum(math.hypot(b[0][0] - a[1][0], b[0][1] - a[1][1]) for a, b in zip(out[:-1], out[1:]))
            if best is None or between < best[0]:
                best = (between, out)
        return best[1]

    def tracks(self, block, spacing_m, start_xy, min_len_m=10.0):
        """VIPER-style survey tracks inside one block, as lanes() gives them:
        east-west tracks and north-south tracks, each set spacing_m apart, so
        the block is read on a grid of spacing_m cells (VIPER PIP sec. 5.1:
        tracks in both x and y, scales of 10-100 m). One set is swept back
        and forth over the whole block (Knowledge._sweep), then the other
        from where the first ends; the order is the one with less driving
        between tracks. A sortie that ends part-way leaves the rest to a later
        one (sec. 5.1: coverage may accumulate over separate visits)."""
        i0, j0, nb = block["cells"]
        win = (self.region & ~self.blocked)[i0:i0 + nb, j0:j0 + nb]
        lines = {axis: self._lines(win, axis, spacing_m, min_len_m) for axis in (1, 0)}
        best = None
        for first, second in ((1, 0), (0, 1)):
            a = self._sweep(block, lines[first], first, start_xy)
            b = self._sweep(block, lines[second], second, a[-1][1] if a else start_xy)
            out = a + b
            between = sum(math.hypot(q[0][0] - p[1][0], q[0][1] - p[1][1]) for p, q in zip(out[:-1], out[1:]))
            if best is None or between < best[0]:
                best = (between, out)
        return best[1]

    def _sweep(self, block, lines, axis, start_xy):
        """The lanes of `lines` (Knowledge._lines) in driving order: cells,
        each swept back and forth, nearest corner first from start_xy."""
        g = self.geom
        i0, j0, _ = block["cells"]
        x0, y0 = g.xy_of(i0, j0)
        o_line, o_along = (y0, x0) if axis == 1 else (x0, y0)
        to_xy = (lambda c, v: (o_along + v, o_line + c)) if axis == 1 else (lambda c, v: (o_line + c, o_along + v))
        # cells: a stretch continues the cell of the one stretch on the line
        # before that it overlaps, when that one overlaps no other stretch of this line
        cells, prev, prev_cell = [], [], []
        over = lambda a, b: min(a[1], b[1]) - max(a[0], b[0]) > 0
        for c, segs in lines:
            cur_cell = []
            for sg in segs:
                below = [k for k, p in enumerate(prev) if over(sg, p)]
                if len(below) == 1 and sum(over(t, prev[below[0]]) for t in segs) == 1:
                    k = prev_cell[below[0]]
                else:
                    k = len(cells)
                    cells.append([])
                cells[k].append((c, sg[0], sg[1]))
                cur_cell.append(k)
            prev, prev_cell = segs, cur_cell
        # sweep the cells, nearest corner first
        out = []
        p = np.asarray(start_xy, np.float64)
        left = list(range(len(cells)))
        while left:
            pick = None
            for k in left:
                for rev in (False, True):
                    c, lo, hi = cells[k][-1 if rev else 0]
                    for hi_end in (False, True):
                        q = to_xy(c, hi if hi_end else lo)
                        d = math.hypot(q[0] - p[0], q[1] - p[1])
                        if pick is None or d < pick[0]:
                            pick = (d, k, rev, hi_end)
            _, k, rev, hi_end = pick
            left.remove(k)
            for c, lo, hi in (cells[k][::-1] if rev else cells[k]):
                ends = (to_xy(c, hi), to_xy(c, lo)) if hi_end else (to_xy(c, lo), to_xy(c, hi))
                out.append(ends)
                hi_end = not hi_end
            p = np.asarray(out[-1][1], np.float64)
        return out

    def _lines(self, win, axis, spacing_m, min_len_m):
        """Survey lines across a block's open-ground window: rows (axis 1) or
        columns (axis 0) every spacing_m, each as (offset of the line, open
        stretches [(start, end)] along it), in metres from the window's corner."""
        cell = self.geom.cell
        step = max(1, int(round(spacing_m / cell)))
        grid = win if axis == 1 else win.T
        lines = []
        for i in range(step // 2, grid.shape[0], step):
            row = grid[i]
            segs = []
            if row.any():
                idx = np.flatnonzero(row)
                runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
                joined = [runs[0]]
                for r in runs[1:]:
                    if r[0] - joined[-1][-1] <= int(30 / cell):
                        joined[-1] = np.concatenate([joined[-1], r])
                    else:
                        joined.append(r)
                segs = [(r[0] * cell, r[-1] * cell) for r in joined if (r[-1] - r[0]) * cell >= min_len_m]
            lines.append((i * cell, segs))
        return lines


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


def half_circle(c, r, entry, step_m=2.0, sign=1):
    """Points on the half circle of centre c and radius r from `entry` to the
    opposite point, counter-clockwise (sign 1) or clockwise (sign -1), about
    step_m apart (ends kept)."""
    th0 = math.atan2(entry[1] - c[1], entry[0] - c[0])
    n = max(int(math.ceil(math.pi * r / step_m)), 2)
    th = th0 + sign * np.linspace(0.0, math.pi, n + 1)
    return np.column_stack([c[0] + r * np.cos(th), c[1] + r * np.sin(th)])


def sharp_turns(route, s_cum, angle=math.pi / 4):
    """Arc lengths of the route's vertices where it turns by more than `angle`."""
    v = np.diff(np.asarray(route, np.float64), axis=0)
    n = np.hypot(*v.T)
    ok = n > 1e-9
    h = np.arctan2(v[:, 1], v[:, 0])
    k = np.flatnonzero(ok[:-1] & ok[1:])
    turn = np.abs((h[k + 1] - h[k] + math.pi) % (2 * math.pi) - math.pi)
    return s_cum[k[turn > angle] + 1]


def route_headings(route):
    """Heading of each segment of the route, unwrapped along it (radians); a
    zero-length segment takes the heading before it."""
    v = np.diff(np.asarray(route, np.float64), axis=0)
    h = np.arctan2(v[:, 1], v[:, 0])
    ok = np.hypot(*v.T) > 1e-9
    if not ok.any():
        return np.zeros(len(v))
    idx = np.where(ok, np.arange(len(v)), 0)
    np.maximum.accumulate(idx, out=idx)
    idx[:np.argmax(ok)] = np.argmax(ok)
    return np.unwrap(h[idx])


def due_candidates(route, s_cum, s, p, crater_map, ok, offset_m, spacing_m, back_window_m=10.0):
    """The landmarks a Scout at p, at arc length s of the route, may take when
    a fix falls due with no pass (docs/spec.md step 4): mapped craters
    (indexes `ok` into crater_map) that lie ahead on the route, whose way back
    from here (centre distance plus circle radius) is under spacing_m.

    A landmark lies ahead when the route, followed on from s, still closes on
    its centre; s_p is where it stops closing (the route's first closest
    approach beyond s, searched 3 spacings on). The half circle is estimated
    from the circle point nearest p round to the opposite point; the Scout
    returns to the route at the point nearest that end, no earlier than s_p
    and at most 2r + back_window_m beyond it.

    Returns a list of {k, D, r, gap, s_p, s_back, back, cost}: k the crater_map
    index, D the centre distance from p, r = d/2 + offset_m, gap = |D - r|
    (the way out to the circle), s_back the arc length rejoined, back the way
    back to it, cost = gap + pi r + back."""
    ok = np.asarray(ok, np.int64)
    if route is None or len(route) < 2 or not len(ok) or s >= s_cum[-1] - 1.0:
        return []
    cm = np.asarray(crater_map, np.float64)
    p = np.asarray(p, np.float64)
    D = np.hypot(cm[ok, 0] - p[0], cm[ok, 1] - p[1])
    r = cm[ok, 2] / 2 + offset_m
    keep = D + r < spacing_m
    if not keep.any():
        return []
    ok, D, r = ok[keep], D[keep], r[keep]
    s_end = min(float(s_cum[-1]), s + 3.0 * spacing_m)
    sv = np.linspace(s, s_end, max(int(math.ceil(s_end - s)), 1) + 1)     # about 1 m apart
    pts = np.array([point_at(route, s_cum, v) for v in sv])
    dist = np.hypot(pts[:, None, 0] - cm[ok, 0][None], pts[:, None, 1] - cm[ok, 1][None])   # (points, craters)
    out = []
    for n in range(len(ok)):
        d = dist[:, n]
        if len(d) < 2 or d[1] >= d[0] - 1e-6:
            continue                    # the route ahead does not close on it: behind or abeam
        rise = np.flatnonzero(d[2:] >= d[1:-1])
        q = int(rise[0]) + 1 if len(rise) else len(d) - 1
        s_p = float(sv[q])
        c = cm[ok[n], :2]
        u = (p - c) / max(float(D[n]), 1e-9)
        end = c - r[n] * u              # opposite the entry nearest p
        k_lo = max(int(np.searchsorted(s_cum, s_p, side="right")) - 1, 0)
        k_hi = int(np.searchsorted(s_cum, s_p + 2 * r[n] + back_window_m)) + 1
        s_back, back = project(route, s_cum, end, k_lo, k_hi)
        if s_back < s_p:
            s_back, back = s_p, float(np.hypot(*(point_at(route, s_cum, s_p) - end)))
        gap = abs(float(D[n]) - float(r[n]))
        out.append({"k": int(ok[n]), "D": float(D[n]), "r": float(r[n]), "gap": gap, "s_p": s_p,
                    "s_back": float(s_back), "back": float(back), "cost": gap + math.pi * float(r[n]) + float(back)})
    return out


def leave_point(route, s_cum, s, since, spacing_m, crater_map, ok, offset_m, detour=1.0, p=None, behind_ok=True, step_m=2.0):
    """Where a Scout at arc length s of the route, `since` metres after its last
    fix, leaves it for a half circle so that the first image comes by
    spacing_m (docs/spec.md step 4, Settings.fix_due_at 'image').

    The first image comes at the circle's nearest point: `since`, plus the
    route driven to the leaving point times `detour`, plus the straight way
    out to the circle. Leaving points are tried every step_m up to where
    spacing_m is driven. Landmarks (`ok`, indexes into crater_map) are those
    whose way back (centre distance plus circle radius) is under spacing_m;
    ahead are those the route still closes on (as due_candidates). Taken, in
    order: the last point with a landmark ahead reached in time; with one
    behind reached in time (behind_ok); the point where the first image comes
    soonest, ahead, then behind. p: the Scout's position if it is off the
    route at s.

    Returns (arc length, behind, distance since the last fix at the first
    image), or None if no landmark is in reach up to there."""
    ok = np.asarray(ok, np.int64)
    if route is None or len(route) < 2 or not len(ok):
        return None
    cm = np.asarray(crater_map, np.float64)
    due = min(s + max(spacing_m - since, 0.0) / max(detour, 1e-6), float(s_cum[-1]))
    sv = np.linspace(s, due, max(int(math.ceil((due - s) / step_m)), 0) + 1)
    at = np.array([point_at(route, s_cum, v) for v in sv])
    on = np.array([point_at(route, s_cum, min(v + 1.0, float(s_cum[-1]))) for v in sv])
    ok = ok[np.hypot(cm[ok, 0] - at[0, 0], cm[ok, 1] - at[0, 1]) < 2 * spacing_m + (due - s)]
    if not len(ok):
        return None
    r = cm[ok, 2] / 2 + offset_m
    dist = lambda q: np.hypot(q[:, None, 0] - cm[ok, 0][None], q[:, None, 1] - cm[ok, 1][None])
    D0 = dist(at)
    ahead = dist(on) < D0 - 1e-6
    if p is not None:
        at[0] = p
    D = dist(at)
    total = since + detour * (sv - s)[:, None] + np.abs(D - r)
    total[D + r >= spacing_m] = np.inf
    a = np.where(ahead, total, np.inf).min(axis=1)
    b = np.where(ahead, np.inf, total).min(axis=1) if behind_ok else np.full(len(sv), np.inf)
    for t, behind in ((a, False), (b, True)):
        q = np.flatnonzero(t <= spacing_m)
        if len(q):
            return float(sv[q[-1]]), behind, float(t[q[-1]])
    for t, behind in ((a, False), (b, True)):
        if np.isfinite(t).any():
            q = int(np.flatnonzero(t <= t.min() + 1.0)[-1])
            return float(sv[q]), behind, float(t[q])
    return None


def pass_marks(route, crater_map, d_range, offset_m, band_m, min_arc_deg, entries=False):
    """Arc lengths along a route where a landmark pass would count as a fix
    (docs/spec.md step 4, as Sortie.pass_step judges it): each stretch within
    band_m of offset_m outside a mapped landmark's rim, at the metre where its
    points span min_arc_deg round the landmark. Sorted. entries: each as
    (where it enters the band, where it counts, map id) instead."""
    if route is None or len(route) < 2 or not len(crater_map):
        return []
    route = np.asarray(route, np.float64)
    s_cum = polyline_s(route)
    pts = densify(route, 1.0)
    s_pts = np.linspace(0.0, s_cum[-1], len(pts))
    cm = np.asarray(crater_map, np.float64)
    lo, hi = d_range
    ok = np.flatnonzero((cm[:, 2] >= lo) & (cm[:, 2] <= hi))
    if not len(ok):
        return []
    tree = cKDTree(pts)
    need = math.radians(min_arc_deg)
    marks = []
    for k, idx in zip(ok, tree.query_ball_point(cm[ok, :2], cm[ok, 2] / 2 + offset_m + band_m)):
        if not idx:
            continue
        x, y, d = cm[k]
        idx = np.sort(np.asarray(idx))
        dist = np.hypot(pts[idx, 0] - x, pts[idx, 1] - y)
        inb = idx[np.abs(dist - (d / 2 + offset_m)) <= band_m]
        for run in np.split(inb, np.flatnonzero(np.diff(inb) > 1) + 1):
            if len(run) < 2:
                continue
            th = np.unwrap(np.arctan2(pts[run, 1] - y, pts[run, 0] - x))
            span = np.maximum.accumulate(th) - np.minimum.accumulate(th)
            q = np.flatnonzero(span >= need)
            if len(q):
                m = float(s_pts[run[q[0]]])
                marks.append((float(s_pts[run[0]]), m, int(k)) if entries else m)
    return sorted(marks)


def due_detours(route, crater_map, d_since_fix, spacing_m, d_range, offset_m, band_m, min_arc_deg, detour=1.0,
                check_m=2.0, exclude=(), in_time=False):
    """The half circles a Scout would drive along a route under docs/spec.md
    step 4: wherever the distance since the last fix reaches spacing_m before
    the next pass (pass_marks), it leaves the route for the landmark ahead on
    it whose circle is nearest, and returns to the route where it passes that
    landmark (due_candidates, as Sortie.due_landmark chooses); with none
    ahead, for the nearest behind, returning where it left, at most once per
    spacing_m of route. Distance along
    the route is scaled by `detour` (lidar detours). Returns [{s, map_id,
    cost}], cost the metres out to the circle, round the half circle and
    back. The way back counts toward the next fix, as the Scout's odometer
    counts it; the last half circle's landmark is not taken again, and past
    due the next half circle comes check_m on at the soonest (the Scout's due
    check). exclude: map ids not taken for a half circle (Sortie.blocked_circles).
    in_time: the Scout leaves the route in time for the first image to come by
    spacing_m (leave_point), and keeps on for a pass whose band it enters by then."""
    if route is None or len(route) < 2:
        return []
    route = np.asarray(route, np.float64)
    s_cum = polyline_s(route)
    entry = pass_marks(route, crater_map, d_range, offset_m, band_m, min_arc_deg, entries=True)
    entry.sort(key=lambda e: e[1])
    marks = [e[1] for e in entry]
    enters = [e[0] for e in entry] if in_time else marks
    cm = np.asarray(crater_map, np.float64)
    lo, hi = d_range
    ok = np.flatnonzero((cm[:, 2] >= lo) & (cm[:, 2] <= hi))
    ok = np.array([k for k in ok if int(k) not in exclude], np.int64)
    out = []
    s, since, m = 0.0, float(d_since_fix), 0
    last, min_due, last_back = None, 0.0, -math.inf
    while True:
        due = max(s + max(spacing_m - since, 0.0) / max(detour, 1e-6), min_due)
        while m < len(marks) and marks[m] < s:
            m += 1
        if m < len(marks) and enters[m] <= due:
            s, since = marks[m], 0.0
            m += 1
            continue
        if due >= s_cum[-1] or not len(ok):
            return out
        ahead = True
        if in_time:
            lv = leave_point(route, s_cum, s, since, spacing_m, cm, ok[ok != last] if last is not None else ok, offset_m, detour,
                             behind_ok=due - last_back >= spacing_m)
            if lv is not None:
                due, ahead = max(lv[0], min_due), not lv[1]
                if due >= s_cum[-1]:
                    return out
        p = point_at(route, s_cum, due)
        # the Scout never takes the last half circle's landmark again
        cands = [c for c in due_candidates(route, s_cum, due, p, cm, ok, offset_m, spacing_m) if c["k"] != last] if ahead else []
        if not cands and due - last_back >= spacing_m:
            # none ahead: one behind, returning where it left, at most once per
            # spacing of route progress (Sortie.due_landmark)
            D = np.hypot(cm[ok, 0] - p[0], cm[ok, 1] - p[1])
            r = cm[ok, 2] / 2 + offset_m
            gap = np.abs(D - r)
            gap[ok == last] = np.inf
            gap[D + r >= spacing_m] = np.inf
            if np.isfinite(gap).any():
                j = int(np.argmin(gap))
                out.append({"s": float(due), "map_id": int(ok[j]), "cost": float(gap[j] + math.pi * r[j] + D[j] + r[j])})
                last, last_back = int(ok[j]), due
                s, since = due, float(D[j] + r[j])
                min_due = s + check_m
                continue
        if not cands:
            # no landmark ahead in reach here: the Scout drives on and fixes late at the first one
            since += (min(due + check_m, float(s_cum[-1])) - s) * detour
            s = min_due = min(due + check_m, float(s_cum[-1]))
            if s >= s_cum[-1]:
                return out
            continue
        c = min(cands, key=lambda c: c["gap"])
        out.append({"s": float(due), "map_id": c["k"], "cost": c["cost"]})
        last = c["k"]
        # the way back to the route counts toward the next fix; the route
        # resumes where it is rejoined, and past due the Scout checks every
        # check_m along it
        s, since = c["s_back"], c["back"]
        min_due = s + check_m


def thread_landmarks(route, crater_map, d_since_fix, spacing_m, d_range, offset_m, max_off_m, exclude=(), rejoin_m=0.0,
                     detour=1.0, cover_m=2.5, blocked=None, geom=None, covered=None, used=(), reuse_slack_m=0.0,
                     arc_deg=None, free_marks=(), no_circle=(), in_time=False):
    """Plan a route through its fix landmarks (docs/spec.md step 4: the
    landmark is chosen when the route is planned, and the route passes it).

    route: (n, 2) believed xy, planned on the orbital map. A candidate is a
    mapped crater with d in d_range, at one pass of the route by it: a run
    of route points within r + max(spacing_m/2, max_off_m) of its centre,
    so a route that passes a crater several times (survey lanes) offers it
    once per pass. Its circle, radius r = d/2 + offset_m, is driven as the
    half circle between two opposite points on the diameter along the
    stretch of route it replaces (below): the entry behind, the exit ahead. The half circle and two straight legs, from the route to the
    entry and from the exit back, replace the 2r of route centred on that
    nearest point, shortened to stop at the route's sharp turns, so the
    route is left and rejoined on the pass itself and no lane is skipped. A
    pass at a sharp turn (a landmark beyond the lanes' ends) replaces the
    turn: the legs leave one lane's end and rejoin at the next lane's start.

    A fix is placed only where one falls due (docs/spec.md step 4): while
    the distance since the last fix plus the route left exceeds spacing_m.
    That distance runs from the last exit, or for the first fix from
    d_since_fix plus rejoin_m (from here to the route's start). Distance
    still to drive is planned route length times `detour`, the sortie's
    measured driving per metre of route (lidar detours). Among the
    candidates whose entry comes before the fix falls due, those within
    r + max_off_m of the route are preferred, and of them the one that
    wastes least driving, in metres: its two legs; the ground of the half
    circle and legs within cover_m of ground covered elsewhere: the route
    outside the stretch replaced (ground it surveys anyway, before or after),
    `covered` (the believed track driven so far), and the fixes chosen
    before it on this route; its half circle on `blocked` ground
    (geom's grid), which the Scout drives round; and how early it comes,
    spacing_m less the distance at the entry, since every later fix comes
    that much sooner. Each candidate is driven round the side that wastes
    less. A candidate further from the route than r + max_off_m is used
    only when none nearer comes before the fix falls due, so survey lanes
    are left only when no lane passes a landmark in time. Among candidates
    whose waste is within reuse_slack_m of the least, one whose crater is not
    in `used` (map ids fixed on this sortie) nor chosen earlier on this route
    is taken. If none at all comes before the fix falls due, the one with
    the least waste, counting the distance past due in place of how early,
    near the route or not; logged as late. The crater
    of the fix before is never taken again next. `exclude`: map ids not to use.
    `no_circle`: map ids not taken for a half circle (Sortie.blocked_circles),
    though a planned arc may still pass them. in_time: the Scout leaves the
    route for a half circle in time for its first image to come by spacing_m
    (leave_point).

    arc_deg: instead of a half circle, the route bends onto an arc of this
    many degrees of the circle on the route's side, centred on the pass, for
    a fix taken on the pass (docs/spec.md step 4: routes are planned to pass
    landmarks); the stretch replaced is the arc's chord. An arc with a point
    on `blocked` ground is not planned: the Scout would drive round it, out of
    the band a pass is counted in (Sortie.pass_step). free_marks: arc
    lengths where the route already passes a landmark well enough to count
    (pass_marks); the distance since the last fix restarts there. With
    arc_deg no arc is planned past due, nor one whose waste is no less than
    the half circle from the due point to the landmark whose circle is
    nearest it (out, round and back): the Scout drives that half circle
    there instead, and the plan goes on from that point.

    Returns (route with the half circles in it, landmarks): each landmark is
    {map_id, x, y, d, r, s, s_exit, late, legs, sign, rejoin, waste_m,
    unused_id, unused_waste_m}, s and s_exit the arc lengths of its entry
    and exit on the returned route, legs the planned leg lengths, sign 1 for
    counter-clockwise, rejoin the arc length on the given route where the leg
    back rejoins it, waste_m the score it was chosen by (metres), unused_id and unused_waste_m the cheapest candidate in
    the same choice not used before (-1 and None if there was none).
    """
    if route is None or len(route) < 2 or not len(crater_map):
        return route, []
    route = np.asarray(route, np.float64)
    s_cum = polyline_s(route)
    pts = densify(route, 1.0)
    s_pts = np.linspace(0.0, s_cum[-1], len(pts))    # route arc length of each point (evenly spaced along it)
    tree = cKDTree(pts)
    lo, hi = d_range
    cm = np.asarray(crater_map, np.float64)
    ok = np.flatnonzero((cm[:, 2] >= lo) & (cm[:, 2] <= hi))
    ok = np.array([m for m in ok if m not in exclude], np.int64)
    if not len(ok):
        return route, []
    reach = cm[ok, 2] / 2 + offset_m + max(spacing_m / 2, max_off_m)
    near = tree.query_ball_point(cm[ok, :2], reach)
    passes = []
    for mid, idx in zip(ok, near):
        if not idx:
            continue
        idx = np.sort(np.asarray(idx))
        dk = np.hypot(pts[idx, 0] - cm[mid, 0], pts[idx, 1] - cm[mid, 1])
        for run in np.split(np.arange(len(idx)), np.flatnonzero(np.diff(idx) > 3) + 1):
            # one pass per closest approach: survey lanes joined by turns inside
            # the reach stay in one run, each lane with its own nearest point
            v = dk[run]
            w = 3
            for q in range(len(run)):
                if v[q] <= v[max(q - w, 0):q + w + 1].min() and (q == 0 or v[q] < v[q - 1]):
                    passes.append((int(mid), float(v[q]), int(idx[run[q]])))

    def line(a, b):
        n = max(int(math.ceil(float(np.hypot(*(b - a))))), 1)
        return a + np.linspace(0.0, 1.0, n + 1)[:, None] * (b - a)

    cov_tree = cKDTree(covered) if covered is not None and len(covered) else None

    def waste_of(path, s_a, s_b):
        """Metres of path (1 m points) over ground covered elsewhere (the route
        outside [s_a, s_b], or `covered`), and metres on blocked ground."""
        over = blk = 0
        near_cov = cov_tree.query_ball_point(path, cover_m) if cov_tree is not None else [[]] * len(path)
        for p, nb, nc in zip(path, tree.query_ball_point(path, cover_m), near_cov):
            if nc or (nb and ((s_pts[nb] < s_a - cover_m) | (s_pts[nb] > s_b + cover_m)).any()):
                over += 1
            elif blocked is not None and blocked[geom.cell_of(*p)]:
                blk += 1
        return float(over), float(blk)

    cand = []
    turns = sharp_turns(route, s_cum)
    for mid, dd, k in passes:
        if arc_deg is None and mid in no_circle:
            continue                    # its circle crosses no-go ground: no half circle round it
        x, y, d = cm[mid]
        c = np.array([x, y])
        r = d / 2.0 + offset_m
        s_c = float(s_pts[k])
        # the stretch replaced: 2r centred on the pass, kept short of the route's
        # sharp turns so no lane is skipped; a pass at a turn (a landmark beyond
        # the lanes' ends) replaces the turn itself, from one lane's end to the
        # next lane's start
        at = turns[np.abs(turns - s_c) <= 8.0]
        if len(at) and float(np.min(np.abs(at - s_c))) <= 3.0:
            s_a, s_b = float(at.min()), max(float(at.max()), float(at.min()) + 1.0)
        else:
            lo_t, hi_t = turns[turns < s_c], turns[turns > s_c]
            h0 = r if arc_deg is None else r * math.sin(math.radians(arc_deg) / 2)
            h = min(h0, s_c - float(lo_t.max()) if len(lo_t) else h0, float(hi_t.min()) - s_c if len(hi_t) else h0)
            s_a, s_b = s_c - h, s_c + h
        if s_a < 1.0 or s_b > s_cum[-1] or s_b - s_a < 1.0:
            continue                    # at the route's ends
        pa, pb = point_at(route, s_cum, s_a), point_at(route, s_cum, s_b)
        u = pb - pa
        nu = float(np.hypot(*u))
        if nu < 1e-6:
            continue
        u /= nu
        sides = {}
        if arc_deg is None:
            entry, exit_ = c - r * u, c + r * u
            legs = np.vstack([line(pa, entry), line(exit_, pb)])
            for sg in (1, -1):
                arc = half_circle(c, r, entry, 1.0, sg)
                path = np.vstack([legs, arc])
                over, blk = waste_of(path, s_a, s_b)
                sides[sg] = (path, over, blk, arc)
        else:
            # an arc of the circle on the route's side, centred on the pass,
            # driven the way the route runs
            q = point_at(route, s_cum, s_c) - c
            phi0 = math.atan2(q[1], q[0]) if float(np.hypot(*q)) > 1e-6 else math.atan2(u[0], -u[1])
            sg = 1 if -math.sin(phi0) * u[0] + math.cos(phi0) * u[1] >= 0 else -1
            half = math.radians(arc_deg) / 2
            n = max(int(math.ceil(2 * half * r)), 2)
            th = phi0 + sg * np.linspace(-half, half, n + 1)
            arc = np.column_stack([c[0] + r * np.cos(th), c[1] + r * np.sin(th)])
            if blocked is not None and any(blocked[geom.cell_of(*p)] for p in arc):
                continue                # driven round no-go ground, the arc leaves the pass band: no pass
            entry, exit_ = arc[0], arc[-1]
            legs = np.vstack([line(pa, entry), line(exit_, pb)])
            path = np.vstack([legs, arc])
            over, blk = waste_of(path, s_a, s_b)
            sides[sg] = (path, over, blk, arc)
        cand.append({"s_a": s_a, "s_b": s_b, "legs": (float(np.hypot(*(entry - pa))), float(np.hypot(*(exit_ - pb)))),
                     "mid": int(mid), "x": float(x), "y": float(y), "d": float(d), "r": r, "entry": entry,
                     "near": bool(dd <= r + max_off_m), "sides": sides})
    cand.sort(key=lambda c: c["s_a"])
    chosen = []
    chosen_tree = None                  # ground of the fixes chosen so far on this route

    def side_waste(c):
        """(waste, sign, metres over covered ground) of c's cheaper side."""
        best = None
        for sg, (path, over, blk, _) in c["sides"].items():
            if chosen_tree is not None:
                over += sum(1 for nb in chosen_tree.query_ball_point(path, cover_m) if nb)
            w = (over + blk, sg, over)
            best = w if best is None or w < best else best
        return best

    circles = np.array([k for k in ok if int(k) not in no_circle], np.int64)

    def leave_s(cur, carry, due_s):
        """Where the Scout leaves the route for a half circle, back on it at cur
        with `carry` driven since the last fix; due_s with in_time off."""
        if not in_time:
            return due_s
        lv = leave_point(route, s_cum, cur, carry, spacing_m, cm, circles, offset_m, detour, behind_ok=False)
        return due_s if lv is None else lv[0]

    def due_choice(s_due):
        """The half circle the Scout drives when the fix falls due at s_due
        with no pass (due_candidates: the landmark ahead whose circle is
        nearest), or None if no landmark ahead is in reach there."""
        s_due = min(s_due, float(s_cum[-1]))
        cands = due_candidates(route, s_cum, s_due, point_at(route, s_cum, s_due), cm,
                               circles, offset_m, spacing_m)
        return min(cands, key=lambda c: c["gap"]) if cands else None

    def due_resume(s_due):
        """(cur, carry, prev) after the half circle due at s_due: the plan goes
        on from where the Scout rejoins the route, its way back counted; with
        no landmark ahead in reach, from s_due (the Scout drives on, late)."""
        dc = due_choice(s_due)
        if dc is None:
            return s_due, 0.0, None
        return dc["s_back"], detour * dc["back"], dc["k"]

    prev = None
    used_now = set(int(m) for m in used)    # craters fixed this sortie, and those chosen on this route
    cur = 0.0                           # route arc length the Scout is back on
    carry = d_since_fix + detour * rejoin_m     # driven since the last fix when it is back on the route
    marks = sorted(free_marks)
    while True:
        due_s = cur + max(spacing_m - carry, 0.0) / max(detour, 1e-6)
        free = [m for m in marks if cur < m <= due_s]
        if free:
            cur, carry = free[0], 0.0
            continue
        ahead = [c for c in cand if c["s_a"] > cur and c["mid"] != prev]
        if not ahead or carry + detour * (s_cum[-1] - cur) <= spacing_m:
            break                       # none left, or the route ends before a fix falls due
        cost = [carry + detour * ((c["s_a"] - cur) + c["legs"][0]) for c in ahead]
        # docs/spec.md step 4: the route is planned through a landmark before the
        # fix falls due; one off the route (beyond r + max_off_m) only when no
        # landmark near it comes in time, its legs then counted as waste
        fit = [(c, v, side_waste(c)) for c, v in zip(ahead, cost) if v <= spacing_m]
        late = not fit
        if late and arc_deg is not None:
            # no pass before due: the Scout drives a half circle off the route
            # there (docs/spec.md step 4); plan on from where it rejoins
            back = due_resume(leave_s(cur, carry, due_s))
            cur, carry, prev = back if back[2] is not None else due_resume(due_s)
            continue
        if fit:
            pool = [row for row in fit if row[0]["near"]] or fit
            scored = [(sum(row[0]["legs"]) + row[2][0] + (spacing_m - row[1]), row[0], row[2]) for row in pool]
        else:
            # none before due: the least extra driving, scored as for one in
            # time, with the metres past due in place of the metres early
            scored = [(sum(c["legs"]) + sw[0] + (v - spacing_m), c, sw)
                      for c, v, sw in ((c, v, side_waste(c)) for c, v in zip(ahead, cost))]
        scored.sort(key=lambda row: (row[0], row[2][0]))
        unused = [row for row in scored if row[1]["mid"] not in used_now]
        best = scored[0]
        if unused and unused[0][0] <= best[0] + reuse_slack_m:
            best = unused[0]
        w, c, sw = best
        if arc_deg is not None and not late:
            # an arc is planned only where it costs less than the half circle the
            # Scout would drive when the fix falls due (docs/spec.md step 4: routes
            # pass landmarks where that costs little)
            at_s = leave_s(cur, carry, due_s)
            dc = due_choice(at_s)
            if dc is not None and w >= dc["cost"]:
                cur, carry, prev = due_resume(at_s)
                continue
        un = unused[0] if unused else None
        chosen.append((c, late, sw[1], w, int(un[1]["mid"]) if un else -1, float(un[0]) if un else None))
        used_now.add(c["mid"])
        pts_ch = np.vstack([ch[0]["sides"][ch[2]][0] for ch in chosen])
        chosen_tree = cKDTree(pts_ch)
        prev = c["mid"]
        cur = c["s_b"]
        carry = detour * c["legs"][1]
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
    for c, late, sign, w, un_id, un_w in chosen:
        stretch(s_from, c["s_a"])
        arc = c["sides"][sign][3]
        add(arc[0])
        s_entry = L
        for p in arc[1:]:
            add(p)
        lms.append({"map_id": c["mid"], "x": c["x"], "y": c["y"], "d": c["d"], "r": c["r"], "s": s_entry,
                    "s_exit": L, "late": late, "legs": list(c["legs"]), "sign": int(sign),
                    "rejoin": float(c["s_b"]), "waste_m": float(w), "unused_id": un_id,
                    "unused_waste_m": un_w, "pass": arc_deg is not None})
        add(point_at(route, s_cum, c["s_b"]))
        s_from = c["s_b"]
    stretch(s_from, s_cum[-1])
    return np.array(out), lms
