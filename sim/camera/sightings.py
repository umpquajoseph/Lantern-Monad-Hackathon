"""A crater's centre and diameter from a partial rim (docs/spec.md step 5; draft 4.2).

ShadowNav never sizes a crater from a partial rim (draft 4.2), so this step
is Lantern's own. The detected leading edge is the near rim crest
(sim/terrain.py crater_profile: crest at r = D/2), so its points lie on a
circle of the crater's radius.

Measurement model: a rim point's bearing from the camera is fixed to a pixel,
its range is not. Stereo range error grows with range squared (A24 Table 1:
RMS 0.3 m at 0-10 m, 1-1.5 m at 10-40 m), so each point's error runs along
its own view ray. A least-squares fit of point-to-circle distance treats that
error as if it were radial and, on a short arc, shrinks the circle: with
0.6 m range noise over a 90 deg arc of a 10 m crater it returns a diameter
about 2 m small. The fit here instead minimises, for each point, its range
minus the range at which its ray meets the circle (the near intersection);
a ray that misses the circle scores its range to the ray's closest approach,
plus the gap from that approach to the circle.

1. Start: algebraic circle fit (Kasa 1976), then the ray fit from that
   circle and from circles 2x and 4x as large, centres pushed away from the
   camera; the lowest cost wins (on a short noisy arc the fit has a spurious
   minimum at small circles).
2. Covariance of (cx, cy, r) = s^2 (J^T J)^-1, s^2 the residual variance.
   SGBM aggregates matching cost over a block of pixels (CameraModel
   .sgbm_block), so neighbouring rim points' range errors are not
   independent; the covariance is multiplied by the block width, the number
   of adjacent points that share one block's error.
3. Refused when more than a tenth of the rays miss the fitted circle, when
   the centre lies on the camera's side of the arc (a leading edge faces the
   camera), or when the diameter is outside the reported bounds.

Reported in the believed world frame: sigma_xy adds the belief's own 1-sigma
(radial r95 / 2.45, a 2D Gaussian's 95th-percentile radius) to the fit's.
"""
from __future__ import annotations

import numpy as np
from scipy.optimize import least_squares

MAX_MISS = 0.1          # assumed: share of rays allowed to miss the fitted circle


def kasa(p: np.ndarray):
    x, y = p[:, 0], p[:, 1]
    A = np.column_stack([x, y, np.ones(len(p))])
    b = x * x + y * y
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = sol[0] / 2, sol[1] / 2
    r = np.sqrt(max(sol[2] + cx * cx + cy * cy, 1e-9))
    return cx, cy, r


def _residuals(q, o, u, t_obs):
    c, r = q[:2], q[2]
    oc = c - o
    b = u @ oc
    perp2 = np.maximum(oc @ oc - b * b, 0.0)
    disc = r * r - perp2
    hit = disc >= 0
    t_hit = b - np.sqrt(np.where(hit, disc, 0.0))
    along = np.where(hit, t_obs - t_hit, t_obs - b)
    miss = np.where(hit, 0.0, np.sqrt(perp2) - r)
    return np.concatenate([along, miss])


def fit_circle_rays(p: np.ndarray, cam_xy, corr_px: int = 1):
    """(cx, cy, r, cov 3x3, residual rms, share of rays missing) for points (N, 2) seen from cam_xy,
    or None if no fit."""
    o = np.asarray(cam_xy, float)
    v = p - o
    t_obs = np.linalg.norm(v, axis=1)
    u = v / t_obs[:, None]
    kx, ky, kr = kasa(p)
    c0 = np.array([kx, ky])
    away = c0 - o
    away /= max(np.linalg.norm(away), 1e-9)
    kr = max(kr, 1.0)
    best = None
    for k in (1.0, 2.0, 4.0):
        c = c0 + away * kr * (k - 1.0)
        try:
            sol = least_squares(_residuals, [c[0], c[1], kr * k], args=(o, u, t_obs), method="lm")
        except (ValueError, np.linalg.LinAlgError):
            continue
        if best is None or sol.cost < best.cost:
            best = sol
    if best is None:
        return None
    cx, cy, r = best.x
    oc = np.array([cx, cy]) - o
    b = u @ oc
    miss = float(np.mean(oc @ oc - b * b > r * r))
    n = len(p)
    res = best.fun[:n]
    s2 = float(np.sum(best.fun ** 2) / max(n - 3, 1))
    J = best.jac
    try:
        cov = np.linalg.inv(J.T @ J) * s2 * corr_px
    except np.linalg.LinAlgError:
        cov = np.full((3, 3), np.inf)
    return cx, cy, abs(r), cov, float(np.sqrt(np.mean(res ** 2))), miss


def sighting(pts_world: np.ndarray, cam_xy, belief_sigma: float, d_bounds, corr_px: int):
    """One sighting dict from a rim's world points, or None if the fit is unusable."""
    n = len(pts_world)
    if n < 5:
        return None
    f = fit_circle_rays(pts_world, cam_xy, corr_px)
    if f is None:
        return None
    cx, cy, r, cov, s, miss = f
    if not np.all(np.isfinite(cov)) or not np.isfinite(r) or miss > MAX_MISS:
        return None
    d = 2 * r
    if not (d_bounds[0] <= d <= d_bounds[1]):
        return None
    m = pts_world.mean(0)
    to_c = np.array([cx, cy]) - m
    look = m - np.asarray(cam_xy, float)
    if to_c @ look <= 0:
        return None
    sig_fit = float(np.sqrt(max(cov[0, 0] + cov[1, 1], 0) / 2))
    return dict(x=float(cx), y=float(cy), d=float(d),
                sigma_xy=float(np.hypot(sig_fit, belief_sigma)),
                sigma_d=float(2 * np.sqrt(max(cov[2, 2], 0))), n_points=int(n))
