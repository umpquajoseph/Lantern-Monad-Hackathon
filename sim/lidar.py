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
driving (1 m / 0.02 = 50 m). Older hazards are dropped and seen again when
the Scout comes back in range, as rover hazard maps drop data away from the
rover (GESTALT, Goldberg 2002 Table 1, grid-dist-timeout). Where the
record holds a recent view, it decides: the crater map blocks only ground
the lidar has not seen in that time (docs/spec.md step 2: routes are planned
on the map, the lidar keeps the Scout off slopes and out of craters). Every cell
under the Scout's body (Footprint.side_m square) as it drives is clear for
as long: the Scout was there, so a later scan whose padding shifts onto it
by a cell of drift does not shut the way it came.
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
        haz = (ground.tilt > settings.pitch_limit_deg) | interior
        if settings.hazard_pad_cells:
            haz = binary_dilation(haz, iterations=settings.hazard_pad_cells)
        self.hazard_true = haz
        c = ground.cell
        n = int(math.ceil(self.range_m / c))
        di, dj = np.mgrid[-n:n + 1, -n:n + 1]
        r = np.hypot(di, dj) * c
        keep = (r <= self.range_m) & (r > 0)
        self.off_i = di[keep]
        self.off_j = dj[keep]
        self.off_ang = np.arctan2(di[keep], dj[keep])
        # hazards seen, in the dead-reckoning frame on the ground's grid: 0 unseen, 1 clear, 2 hazard
        self.seen = np.zeros(ground.shape, np.uint8)
        self.seen_odo = np.zeros(ground.shape, np.float32)     # odometer when each cell was last seen
        self.driven_odo = np.full(ground.shape, -np.inf, np.float32)   # odometer when the Scout's centre was there
        self.odo = 0.0
        self.memory_m = settings.hazard_pad_cells * ground.cell / settings.drift_frac

    def scan(self, true_xy, heading, belief_minus_dr):
        """One scan from the true pose. belief_minus_dr: (bx - x_dr, by - y_dr),
        the sum of fix corrections, so dr = believed - belief_minus_dr.
        Returns the number of hazard cells seen and their true xy."""
        g = self.g
        a = (self.off_ang - heading + math.pi) % (2 * math.pi) - math.pi
        m = np.abs(a) <= self.half_fov
        i0, j0 = g.ij(*true_xy)
        ti = i0 + self.off_i[m]
        tj = j0 + self.off_j[m]
        ok = (ti >= 0) & (tj >= 0) & (ti < g.shape[0]) & (tj < g.shape[1])
        ti, tj = ti[ok], tj[ok]
        haz = self.hazard_true[ti, tj]
        return ti, tj, haz

    def record(self, ti, tj, haz, err_xy, corr_xy, odo):
        """Write a scan into the dead-reckoning record. err_xy: believed - true
        position of the Scout now; corr_xy: sum of fix corrections; odo: the
        Scout's odometer."""
        g = self.g
        sh_j = int(round((err_xy[0] - corr_xy[0]) / g.cell))
        sh_i = int(round((err_xy[1] - corr_xy[1]) / g.cell))
        ri = ti + sh_i
        rj = tj + sh_j
        ok = (ri >= 0) & (rj >= 0) & (ri < g.shape[0]) & (rj < g.shape[1])
        self.seen[ri[ok], rj[ok]] = np.where(haz[ok], 2, 1)
        self.seen_odo[ri[ok], rj[ok]] = odo
        self.odo = odo

    def drove(self, true_xy, err_xy, corr_xy, odo):
        """The Scout's centre is at true_xy: the cells under its body, placed in
        the record as record() places a scan (err_xy, corr_xy as there)."""
        g = self.g
        h = Footprint().side_m / 2
        i0, j0 = g.ij(true_xy[0] - h, true_xy[1] - h)
        i1, j1 = g.ij(true_xy[0] + h, true_xy[1] + h)
        di = int(round((err_xy[1] - corr_xy[1]) / g.cell))
        dj = int(round((err_xy[0] - corr_xy[0]) / g.cell))
        a0, a1 = sorted((i0 + di, i1 + di))
        b0, b1 = sorted((j0 + dj, j1 + dj))
        a0, b0 = max(a0, 0), max(b0, 0)
        a1, b1 = min(a1 + 1, g.shape[0]), min(b1 + 1, g.shape[1])
        if a1 > a0 and b1 > b0:
            self.driven_odo[a0:a1, b0:b1] = odo

    def window(self, win, corr_xy):
        """The record in the believed frame over window (i0, j0, i1, j1), as
        (hazard, clear): cells seen within the last memory_m of driving as a
        hazard or as clear. A cell the Scout drove over in that time is clear."""
        g = self.g
        sh_j = int(round(corr_xy[0] / g.cell))
        sh_i = int(round(corr_xy[1] / g.cell))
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
            haz[out] = (seen == 2) & recent & ~driven
            clr[out] = ((seen == 1) & recent) | driven
        return haz, clr
