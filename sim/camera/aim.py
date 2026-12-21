"""Which rim in the picture is the landmark, and where its centre lies (Settings.fix_follow, fix_rims).

A24 aims its camera at the landmark from the planned pose. A Scout off its believed position aims beside
it. This finds the landmark in the picture instead, from what the Scout knows: its mapped size, its mapped
place, the belief's spread and the rim pieces the detector returns.

Each rim piece (one contour of rims.py) is fitted with a circle, minimising over centre and radius

    n_obs mean((|p - c| - rho)^2 / s_p^2)  +  (rho - r)^2 / s_r^2  +  |c - c0|^2 / s_c^2

p the piece's points in the believed world frame, r the mapped radius with the map's own error s_r, c0
where the landmark is expected with error s_c per axis, and s_p the scatter of a rim piece's marks. The
centre must lie beyond the piece, since the detector marks the edge facing the camera (A24 sec. III-D).
A piece that covers more of the width the landmark should show is better evidence, so the piece taken is
the one with the lowest cost less cover_gain times that share. None is taken when the best cost is over
max_cost: the landmark is then not seen.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import least_squares

N_OBS = 5           # assumed: independent marks one piece is worth; neighbours share their stereo error
POINT_RMS_M = 0.5   # assumed: scatter of a piece's marks about the rim, at the 10 m stand-off of a fix
COVER_GAIN = 6.0    # assumed: cost a piece as wide as the landmark may carry over one that is a speck
MAX_COST = 9.0      # chi-square, 95% point for 4 degrees of freedom (N_OBS + 3 terms less 3 fitted, rounded)
MIN_POINTS = 10     # CameraModel.contour_min_px
TIE_M = 1.0         # A24 Alg. 1: a mean distance up to 1 m scores 1


def fit_piece(p, cam_xy, c0, r, s_c, s_r):
    """(cost, centre, radius, share of the landmark's width covered) of one piece as the landmark, or None."""
    m = p.mean(0)
    look = m - cam_xy
    dist = float(np.hypot(*look))
    if dist < 1e-6:
        return None
    k = np.sqrt(N_OBS / len(p)) / POINT_RMS_M

    def res(q):
        return np.concatenate([k * (np.hypot(p[:, 0] - q[0], p[:, 1] - q[1]) - q[2]),
                               [(q[2] - r) / s_r, (q[0] - c0[0]) / s_c, (q[1] - c0[1]) / s_c]])

    sol = least_squares(res, [*(m + look / dist * r), r], method="lm")
    c, rho = sol.x[:2], float(sol.x[2])
    if (c - m) @ look <= 0 or rho <= 0:
        return None
    a = np.arctan2(p[:, 1] - cam_xy[1], p[:, 0] - cam_xy[0]) - np.arctan2(look[1], look[0])
    a = (a + np.pi) % (2 * np.pi) - np.pi
    wide = 2 * np.arcsin(min(rho / max(float(np.hypot(*(c - cam_xy))), rho), 1.0))
    return 2 * float(sol.cost), c, rho, min(float(np.ptp(a)) / wide, 1.0)


def find(pieces, cam_xy, c0, r, s_c, s_r):
    """The landmark among rim pieces, a list of (N, 2) believed-frame points: dict(c, rho, cost, cover,
    ties), ties marking the pieces that lie on the circle found; or None if it is not seen."""
    best = None
    for p in pieces:
        f = fit_piece(p, cam_xy, c0, r, s_c, s_r) if len(p) >= MIN_POINTS else None
        if f is None or f[0] > MAX_COST:
            continue
        s = f[0] - COVER_GAIN * f[3]
        if best is None or s < best[0]:
            best = (s, f)
    if best is None:
        return None
    cost, c, rho, cover = best[1]
    ties = [bool(np.mean(np.abs(np.hypot(*(p - c).T) - rho)) <= TIE_M and (c - p.mean(0)) @ (p.mean(0) - cam_xy) > 0)
            for p in pieces]
    return dict(c=c, rho=rho, cost=cost, cover=cover, ties=ties)
