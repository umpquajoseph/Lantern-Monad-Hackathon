"""A crater's centre and diameter from a partial rim (docs/spec.md step 5; draft 4.2).

ShadowNav never sizes a crater from a partial rim (draft 4.2), so this step
is Lantern's own. The detected leading edge is the near rim crest
(sim/terrain.py crater_profile: crest at r = D/2), so its points lie on a
circle of the crater's radius. Fit:

1. Algebraic circle fit (Kasa 1976) for a start.
2. Geometric fit (Gauss-Newton on the point-to-circle distances).
3. Covariance of (cx, cy, r) = s^2 (J^T J)^-1, s the residual rms with a
   floor of the stereo range spread of the points. A short arc leaves r and
   the centre's along-view position poorly fixed; the covariance says so.
4. The centre must lie beyond the arc as seen from the camera (the leading
   edge faces the camera); a fit with the centre on the camera's side is
   discarded.

Reported in the believed world frame: sigma_xy adds the belief's own 1-sigma
(radial r95 / 2.45, a 2D Gaussian's 95th-percentile radius) to the fit's.
"""
from __future__ import annotations

import numpy as np


def kasa(p: np.ndarray):
    x, y = p[:, 0], p[:, 1]
    A = np.column_stack([x, y, np.ones(len(p))])
    b = x * x + y * y
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = sol[0] / 2, sol[1] / 2
    r = np.sqrt(max(sol[2] + cx * cx + cy * cy, 1e-9))
    return cx, cy, r


def fit_circle(p: np.ndarray, iters: int = 30):
    """(cx, cy, r, cov 3x3, residual rms) for points (N, 2), geometric least squares."""
    cx, cy, r = kasa(p)
    for _ in range(iters):
        dx, dy = p[:, 0] - cx, p[:, 1] - cy
        rho = np.maximum(np.hypot(dx, dy), 1e-9)
        res = rho - r
        J = np.column_stack([-dx / rho, -dy / rho, -np.ones(len(p))])
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        cx, cy, r = cx + step[0], cy + step[1], r + step[2]
        if np.abs(step).max() < 1e-6:
            break
    dx, dy = p[:, 0] - cx, p[:, 1] - cy
    rho = np.maximum(np.hypot(dx, dy), 1e-9)
    res = rho - r
    J = np.column_stack([-dx / rho, -dy / rho, -np.ones(len(p))])
    s2 = float(np.mean(res ** 2))
    try:
        cov = np.linalg.inv(J.T @ J)
    except np.linalg.LinAlgError:
        cov = np.full((3, 3), np.inf)
    return cx, cy, abs(r), cov, np.sqrt(s2)


def sighting(pts_world: np.ndarray, cam_xy, range_sd: float, belief_sigma: float, d_bounds):
    """One sighting dict from a rim's world points, or None if the fit is unusable."""
    n = len(pts_world)
    if n < 5:
        return None
    cx, cy, r, cov, s = fit_circle(pts_world)
    if not np.all(np.isfinite(cov)) or not np.isfinite(r):
        return None
    d = 2 * r
    if not (d_bounds[0] <= d <= d_bounds[1]):
        return None
    m = pts_world.mean(0)
    to_c = np.array([cx, cy]) - m
    look = m - np.asarray(cam_xy, float)
    if to_c @ look <= 0:
        return None
    s_eff = max(s, range_sd)
    cv = cov * s_eff ** 2
    sig_fit = float(np.sqrt(max(cv[0, 0] + cv[1, 1], 0) / 2))
    return dict(x=float(cx), y=float(cy), d=float(d),
                sigma_xy=float(np.hypot(sig_fit, belief_sigma)),
                sigma_d=float(2 * np.sqrt(max(cv[2, 2], 0))), n_points=int(n))
