"""The forward lidar, kept simple (docs/spec.md "Kept simple"): a slope and
crater check on the true ground ahead.

Each scan covers the true ground within Settings.lidar_range_m and
Settings.lidar_hfov_deg of the heading. A cell is a hazard when the tilt of
the Scout's footprint plane there exceeds the slope limit
(docs/terrain/position.md row 9, sim/footprint.py) or when it lies inside a
true crater's rim, widened by one cell for the Scout's half width. Rocks are
not modelled (draft item 23). The Scout widens every hazard by
Settings.hazard_pad_cells, since its position drifts between seeing a spot
and passing it.

The Scout records what the lidar saw where it believes it is: a hazard
measured relative to the Scout is placed at the believed position of that
spot. The record is kept in the dead-reckoning frame (believed minus every
fix correction so far), so a later fix carries old hazards with it and the
record never needs rewriting. Odometry drifts within that frame, so a
hazard is held only while the drift since it was seen stays inside its
padding: hazard_pad_cells of ground cell over Settings.drift_frac metres of
driving (1 m / 0.02 = 50 m). Beyond that a core hazard (or a refused step)
is held widened by one more cell for each further 50 m of drift, until a
route could have been given up for want of headway (Settings.stall_m),
then dropped and seen again when the Scout comes back in range, as rover
hazard maps drop data away from the rover (GESTALT, Goldberg 2002 Table 1,
grid-dist-timeout). Held so, a Scout that turns back from a gap it saw
closed is not sent into it again once it is out of range. Held hazards age
with driving, so a Scout they shut in would never drop them: when it finds no
path even after scanning all round, it drops every hazard and refused step it
has not seen from where it stands (forget_unseen). The record keeps
a hazard's core (the slope and crater test itself) apart from its padding. Where the
record holds a recent view, it decides: the crater map blocks only ground
the lidar has not seen in that time (docs/spec.md step 2: routes are planned
on the map, the lidar keeps the Scout off slopes and out of craters). Every cell
under the Scout's body (Footprint.side_m square) as it drives is clear of
padding for as long: the Scout was there, so a later scan whose padding
shifts onto it by a cell of drift does not shut the way it came. A core
hazard stays blocked whatever the Scout drove over.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.ndimage import binary_dilation

from .settings import Footprint


class Lidar:
    def __init__(self, ground, settings):
        self.g = ground
        self.range_m = settings.lidar_range_m
        self.half_fov = math.radians(settings.lidar_hfov_deg) / 2
        interior = binary_dilation(ground.interior, iterations=1)
        core = (ground.tilt > settings.pitch_limit_deg) | interior
        haz = binary_dilation(core, iterations=settings.hazard_pad_cells) if settings.hazard_pad_cells else core
        self.hazard_core = core
        self.recent_scans = []             # this spot's scans: (true xy, ti, tj, code), for the step check
        self.hazard_true = haz
        c = ground.cell
        n = int(math.ceil(self.range_m / c))
        di, dj = np.mgrid[-n:n + 1, -n:n + 1]
        r = np.hypot(di, dj) * c
        keep = (r <= self.range_m) & (r > 0)
        self.off_i = di[keep]
        self.off_j = dj[keep]
        self.off_ang = np.arctan2(di[keep], dj[keep])
        # hazards seen, in the dead-reckoning frame on the ground's grid: 0 unseen, 1 clear,
        # 2 padding, 3 core hazard
        self.seen = np.zeros(ground.shape, np.uint8)
        self.seen_odo = np.zeros(ground.shape, np.float32)     # odometer when each cell was last seen
        self.driven_odo = np.full(ground.shape, -np.inf, np.float32)   # odometer when the Scout's centre was there
        self.refused_odo = np.full(ground.shape, -np.inf, np.float32)  # odometer when a step across it was refused
        self.odo = 0.0
        self.memory_m = settings.hazard_pad_cells * ground.cell / settings.drift_frac
        # core hazards and refusals older than memory_m are held, widened by a cell for
        # each further memory_m of drift, for as long as a route may run without headway
        # before it is given up (Settings.stall_m), so the replan that follows sees them
        self.aged_steps = max(int(math.ceil(settings.stall_m / self.memory_m)) - 1, 0)

    def scan(self, true_xy, heading, belief_minus_dr):
        """One scan from the true pose. belief_minus_dr: (bx - x_dr, by - y_dr),
        the sum of fix corrections, so dr = believed - belief_minus_dr.
        Returns the cells seen (ti, tj) and each one's code: 0 clear, 1
        padding, 2 core hazard."""
        g = self.g
        i0, j0 = g.ij(*true_xy)
        # each cell's bearing from the Scout's true position, not its cell's centre
        cx, cy = g.xy(i0, j0)
        fx, fy = (true_xy[0] - cx) / g.cell, (true_xy[1] - cy) / g.cell
        ang = np.arctan2(self.off_i - fy, self.off_j - fx)
        a = (ang - heading + math.pi) % (2 * math.pi) - math.pi
        m = np.abs(a) <= self.half_fov
        ti = i0 + self.off_i[m]
        tj = j0 + self.off_j[m]
        ok = (ti >= 0) & (tj >= 0) & (ti < g.shape[0]) & (tj < g.shape[1])
        ti, tj = ti[ok], tj[ok]
        haz = self.hazard_true[ti, tj].astype(np.uint8) + self.hazard_core[ti, tj]
        here = tuple(np.round(true_xy, 6))
        self.recent_scans = [sc for sc in self.recent_scans if sc[0] == here] + [(here, ti, tj, haz)]
        return ti, tj, haz

    def shift(self, true_xy, believed_xy, corr_xy):
        """Cell offset from the ground's grid to the record: the Scout's
        believed cell less its true cell, less the fix corrections. A hazard
        keeps its whole-cell offset from the Scout's own cell, so the record
        and the Scout's believed cell agree."""
        ti, tj = self.g.ij(*true_xy)
        bi, bj = self.g.ij(*believed_xy)
        return (int(bi - ti) - int(round(corr_xy[1] / self.g.cell)),
                int(bj - tj) - int(round(corr_xy[0] / self.g.cell)))

    def record(self, ti, tj, haz, true_xy, believed_xy, corr_xy, odo):
        """Write a scan into the dead-reckoning record. corr_xy: sum of fix
        corrections; odo: the Scout's odometer."""
        g = self.g
        sh_i, sh_j = self.shift(true_xy, believed_xy, corr_xy)
        ri = ti + sh_i
        rj = tj + sh_j
        ok = (ri >= 0) & (rj >= 0) & (ri < g.shape[0]) & (rj < g.shape[1])
        self.seen[ri[ok], rj[ok]] = haz[ok] + 1
        self.seen_odo[ri[ok], rj[ok]] = odo
        self.odo = odo

    def drove(self, true_xy, believed_xy, corr_xy, odo):
        """The Scout's centre is at true_xy: the cells under its body, placed in
        the record as record() places a scan."""
        g = self.g
        h = Footprint().side_m / 2
        i0, j0 = g.ij(true_xy[0] - h, true_xy[1] - h)
        i1, j1 = g.ij(true_xy[0] + h, true_xy[1] + h)
        di, dj = self.shift(true_xy, believed_xy, corr_xy)
        a0, a1 = sorted((int(i0) + di, int(i1) + di))
        b0, b1 = sorted((int(j0) + dj, int(j1) + dj))
        a0, b0 = max(a0, 0), max(b0, 0)
        a1, b1 = min(a1 + 1, g.shape[0]), min(b1 + 1, g.shape[1])
        if a1 > a0 and b1 > b0:
            self.driven_odo[a0:a1, b0:b1] = odo

    def ahead(self, true_xy, move_xy):
        """What this spot's scans saw of the ground along one commanded move
        (move_xy) from the Scout: "core" (a core hazard on any cell the move
        crosses), "clear" (padding or clear) or "unseen" (a crossed cell not
        in a scan from here; self.unseen_bearing is then the bearing of the
        first such cell). Every cell on the way is tested. Sortie.step passes
        the true move (the odometry step less the wheel drift). The lidar measures
        relative to the Scout, so no frame enters."""
        i0, j0 = self.g.ij(*true_xy)
        n = max(int(math.ceil(4 * math.hypot(*move_xy) / self.g.cell)), 1)
        cells = []
        for f in np.linspace(1.0 / n, 1.0, n):
            ij = tuple(int(v) for v in self.g.ij(true_xy[0] + f * move_xy[0], true_xy[1] + f * move_xy[1]))
            if ij != (i0, j0) and ij not in cells:
                cells.append(ij)
        if not cells:
            return "clear"
        here = tuple(np.round(true_xy, 6))
        codes = [None] * len(cells)
        for pos, ti, tj, haz in self.recent_scans:
            if pos != here:
                continue
            for c, (i, j) in enumerate(cells):
                k = np.flatnonzero((ti == i) & (tj == j))
                if len(k):
                    codes[c] = max(codes[c] or 0, int(haz[k[0]]))
        if any(c == 2 for c in codes):
            return "core"
        if any(c is None for c in codes):
            i, j = cells[codes.index(None)]
            cx, cy = self.g.xy(i, j)
            self.unseen_bearing = math.atan2(cy - true_xy[1], cx - true_xy[0])
            return "unseen"
        return "clear"

    def refused(self, believed_xy, move_xy, corr_xy, odo):
        """A move ahead() found a core hazard on: the cells it crosses, from
        the believed position, are held as hazards in the record (apart from
        the scans, which do not clear them), so the planner, which works in
        the believed frame, routes round the hazard where the lidar saw it
        relative to the Scout."""
        g = self.g
        b0 = tuple(int(v) for v in g.ij(*believed_xy))
        sh_j = int(round(corr_xy[0] / g.cell))
        sh_i = int(round(corr_xy[1] / g.cell))
        n = max(int(math.ceil(4 * math.hypot(*move_xy) / g.cell)), 1)
        for f in np.linspace(1.0 / n, 1.0, n):
            i, j = (int(v) for v in g.ij(believed_xy[0] + f * move_xy[0], believed_xy[1] + f * move_xy[1]))
            ri, rj = i - sh_i, j - sh_j
            if (i, j) != b0 and 0 <= ri < g.shape[0] and 0 <= rj < g.shape[1]:
                self.refused_odo[ri, rj] = odo

    def forget_unseen(self):
        """Drop every hazard and refused step the scans from this spot did not
        see (last seen at an earlier odometer reading). Called after an all-round scan, which
        sees again whatever still stands within range. True if any was dropped."""
        old = (self.seen >= 2) & (self.seen_odo != np.float32(self.odo))
        held = np.isfinite(self.refused_odo)
        self.seen[old] = 0
        self.refused_odo[held] = -np.inf
        return bool(old.any() or held.any())

    def window(self, win, corr_xy):
        """The record in the believed frame over window (i0, j0, i1, j1), as
        (hazard, clear): cells seen within the last memory_m of driving as a
        hazard or as clear. A cell the Scout drove over in that time is clear
        unless it was seen as a core hazard."""
        g = self.g
        sh_j = int(round(corr_xy[0] / g.cell))
        sh_i = int(round(corr_xy[1] / g.cell))
        K = self.aged_steps
        if K:
            # widen the window by the largest aged widening, then crop
            i0, j0, i1, j1 = win
            haz, clr = self._window((i0 - K, j0 - K, i1 + K, j1 + K), sh_i, sh_j, K)
            return haz[K:-K, K:-K], clr[K:-K, K:-K]
        return self._window(win, sh_i, sh_j, 0)

    def _window(self, win, sh_i, sh_j, K):
        """window() over win with the record shifted by (sh_i, sh_j) cells. A
        core hazard or refusal last seen k memory_m ago (1 <= k <= K) is held
        widened by k cells, the drift since, except on cells the Scout drove
        over or a scan saw clear within memory_m."""
        g = self.g
        i0, j0, i1, j1 = win
        haz = np.zeros((i1 - i0, j1 - j0), bool)
        clr = np.zeros((i1 - i0, j1 - j0), bool)
        a0, b0 = i0 - sh_i, j0 - sh_j
        a1, b1 = i1 - sh_i, j1 - sh_j
        ca0, cb0 = max(a0, 0), max(b0, 0)
        ca1, cb1 = min(a1, g.shape[0]), min(b1, g.shape[1])
        if ca1 > ca0 and cb1 > cb0:
            seen = self.seen[ca0:ca1, cb0:cb1]
            recent = self.odo - self.seen_odo[ca0:ca1, cb0:cb1] <= self.memory_m
            driven = self.odo - self.driven_odo[ca0:ca1, cb0:cb1] <= self.memory_m
            out = (slice(ca0 - a0, ca1 - a0), slice(cb0 - b0, cb1 - b0))
            age_s = self.odo - self.seen_odo[ca0:ca1, cb0:cb1]
            age_r = self.odo - self.refused_odo[ca0:ca1, cb0:cb1]
            core = ((seen == 3) & recent) | (age_r <= self.memory_m)
            haz[out] = core | ((seen == 2) & recent & ~driven)
            clr[out] = ((seen == 1) & recent) | (driven & ~core)
            if K:
                aged = np.zeros_like(core)
                for k in range(1, K + 1):
                    lo, hi = k * self.memory_m, (k + 1) * self.memory_m
                    band = ((seen == 3) & (age_s > lo) & (age_s <= hi)) | ((age_r > lo) & (age_r <= hi))
                    if band.any():
                        aged |= binary_dilation(band, iterations=k)
                haz[out] |= aged & ~clr[out]
        return haz, clr
