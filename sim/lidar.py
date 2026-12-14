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
record never needs rewriting.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.ndimage import binary_dilation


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

    def record(self, ti, tj, haz, err_xy, corr_xy):
        """Write a scan into the dead-reckoning record. err_xy: believed - true
        position of the Scout now; corr_xy: sum of fix corrections."""
        g = self.g
        sh_j = int(round((err_xy[0] - corr_xy[0]) / g.cell))
        sh_i = int(round((err_xy[1] - corr_xy[1]) / g.cell))
        ri = ti + sh_i
        rj = tj + sh_j
        ok = (ri >= 0) & (rj >= 0) & (ri < g.shape[0]) & (rj < g.shape[1])
        self.seen[ri[ok], rj[ok]] = np.where(haz[ok], 2, 1)

    def blocked_window(self, win, corr_xy):
        """Lidar hazards in the believed frame over window (i0, j0, i1, j1)."""
        g = self.g
        sh_j = int(round(corr_xy[0] / g.cell))
        sh_i = int(round(corr_xy[1] / g.cell))
        i0, j0, i1, j1 = win
        out = np.zeros((i1 - i0, j1 - j0), bool)
        a0, b0 = i0 - sh_i, j0 - sh_j
        a1, b1 = i1 - sh_i, j1 - sh_j
        ca0, cb0 = max(a0, 0), max(b0, 0)
        ca1, cb1 = min(a1, g.shape[0]), min(b1, g.shape[1])
        if ca1 > ca0 and cb1 > cb0:
            out[ca0 - a0:ca1 - a0, cb0 - b0:cb1 - b0] = self.seen[ca0:ca1, cb0:cb1] == 2
        return out
