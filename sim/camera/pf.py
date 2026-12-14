"""ShadowNav's particle filter (C23 sec. 3B; A24 sec. III-E, Algorithms 1-3).

Belief: Ns particles b = (x, y), world frame, with log-domain weights.

- Motion (A24 Eq. 3): each particle moves by the odometry displacement plus
  noise. The noise is a per-particle drift rate, drawn N(0, drift_frac^2) per
  axis when the particle is drawn or resampled, times the distance moved, so
  the cloud spreads by drift_frac per metre (docs/handoffs.md nav.move).
  A24 Eqs. 4-6 simulate odometry error as a bias of fixed direction per run;
  a per-particle rate is that bias, one hypothesis per particle.
- Q-score (Alg. 1): each rim point, placed in the world from the particle,
  is paired with the nearest point of a reference arc; Q = min(1, m / (eps +
  sum of distances)), so every belief within 1 m on average scores 1.
- Update (Alg. 2): w_i += log Q_i - min_j log Q_j. If Neff < Neff,thresh,
  systematic resampling (Alg. 3) and equal weights.

Reference arcs: the front half (seen along the camera heading) of each mapped
crater rim in view of the believed pose (A24 sec. III-E2: front half set by
the heading; only mapped craters are labelled, so a rim of a crater the map
lacks is still paired with the nearest mapped arc: a false match).
"""
from __future__ import annotations

import numpy as np


def arc_distance(pts: np.ndarray, arcs: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Distance from points (..., 2) to the nearest arc, and that arc's index.
    arcs (K, 5): cx, cy, r, mid angle, half width (rad)."""
    dx = pts[..., None, 0] - arcs[:, 0]
    dy = pts[..., None, 1] - arcs[:, 1]
    rho = np.hypot(dx, dy)
    phi = np.arctan2(dy, dx)
    dphi = np.abs((phi - arcs[:, 3] + np.pi) % (2 * np.pi) - np.pi)
    on = dphi <= arcs[:, 4]
    d_on = np.abs(rho - arcs[:, 2])
    # nearest arc end
    a1 = arcs[:, 3] + arcs[:, 4]
    a0 = arcs[:, 3] - arcs[:, 4]
    e = []
    for a in (a0, a1):
        ex = arcs[:, 0] + arcs[:, 2] * np.cos(a)
        ey = arcs[:, 1] + arcs[:, 2] * np.sin(a)
        e.append(np.hypot(pts[..., None, 0] - ex, pts[..., None, 1] - ey))
    d = np.where(on, d_on, np.minimum(e[0], e[1]))
    k = d.argmin(-1)
    return np.take_along_axis(d, k[..., None], -1)[..., 0], k


def front_arcs(craters: np.ndarray, heading: float) -> np.ndarray:
    """(K, 5) front-half arcs of craters (K, 3) for a camera heading."""
    mid = np.arctan2(-np.sin(heading), -np.cos(heading))
    k = len(craters)
    return np.column_stack([craters[:, 0], craters[:, 1], craters[:, 2] / 2,
                            np.full(k, mid), np.full(k, np.pi / 2)])


class ParticleFilter:
    def __init__(self, n: int, neff_thresh: float, q_eps: float, drift_frac: float, rng: np.random.Generator):
        self.n, self.neff_thresh, self.q_eps, self.drift = n, neff_thresh, q_eps, drift_frac
        self.rng = rng
        self.b = np.zeros((n, 2))
        self.v = np.zeros((n, 2))
        self.logw = np.zeros(n)
        self.n_resample = 0

    def start(self, mean, sigma):
        self.b = np.asarray(mean, float)[None, :] + self.rng.normal(0.0, sigma, (self.n, 2))
        self.v = self.rng.normal(0.0, self.drift, (self.n, 2))
        self.logw = np.zeros(self.n)

    def move(self, dx, dy):
        dist = float(np.hypot(dx, dy))
        self.b += np.array([dx, dy]) + self.v * dist

    def weights(self) -> np.ndarray:
        w = np.exp(self.logw - self.logw.max())
        return w / w.sum()

    def mean(self) -> np.ndarray:
        return self.weights() @ self.b

    def cov(self) -> np.ndarray:
        w = self.weights()
        d = self.b - w @ self.b
        return (w[:, None] * d).T @ d

    def r95(self) -> float:
        w = self.weights()
        r = np.hypot(*(self.b - w @ self.b).T)
        o = np.argsort(r)
        c = np.cumsum(w[o])
        return float(r[o][min(np.searchsorted(c, 0.95), self.n - 1)])

    def neff(self) -> float:
        w = self.weights()
        return float(1.0 / np.sum(w * w))

    def log_q(self, rim_rover_xy: np.ndarray, heading: float, arcs: np.ndarray) -> np.ndarray:
        """Alg. 1 for every particle: log Q-score (N,)."""
        c, s = np.cos(heading), np.sin(heading)
        rot = rim_rover_xy @ np.array([[c, s], [-s, c]])          # rover -> world offsets
        pts = self.b[:, None, :] + rot[None, :, :]                 # (N, m, 2)
        d, _ = arc_distance(pts, arcs)
        m = rim_rover_xy.shape[0]
        q = np.minimum(1.0, m / (self.q_eps + d.sum(1)))
        return np.log(q)

    def update(self, rim_rover_xy: np.ndarray, heading: float, arcs: np.ndarray) -> dict:
        q = self.log_q(rim_rover_xy, heading, arcs)
        self.logw += q - q.min()
        ne = self.neff()
        res = False
        if ne < self.neff_thresh:
            self.resample()
            res = True
        return dict(neff=ne, resampled=res, q_max=float(np.exp(q.max())), q_min=float(np.exp(q.min())))

    def resample(self):
        """Alg. 3, systematic resampling."""
        w = self.weights()
        cum = np.cumsum(w)
        cum[-1] = 1.0
        u = self.rng.uniform(0.0, 1.0 / self.n) + np.arange(self.n) / self.n
        idx = np.searchsorted(cum, u)
        self.b = self.b[idx].copy()
        self.v = self.rng.normal(0.0, self.drift, (self.n, 2))
        self.logw = np.zeros(self.n)
        self.n_resample += 1
