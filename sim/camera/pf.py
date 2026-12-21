"""ShadowNav's particle filter (C23 sec. 3B; A24 sec. III-E, Algorithms 1-3).

Belief: Ns particles b = (x, y), world frame, with log-domain weights.

- Motion (A24 Eq. 3): each particle moves by the odometry displacement plus
  noise. The noise is a per-particle drift rate, drawn N(0, drift_frac^2) per
  axis when the particle is drawn or resampled, times the distance moved, so
  the cloud spreads by drift_frac per metre (docs/handoffs.md nav.move).
  A24 Eqs. 4-6 simulate odometry error as a bias of fixed direction per run;
  a per-particle rate is that bias, one hypothesis per particle. With
  step_noise (Settings.filter_spread "matched") each particle also takes
  Eq. 6's zero-mean noise, variance drift_frac times the distance per axis,
  which the rate alone leaves out.
- Q-score (Alg. 1): each rim point, placed in the world from the particle,
  is paired with the nearest point of a reference arc; Q = min(1, m / (eps +
  sum of distances)), so every belief within 1 m on average scores 1.
- Update (Alg. 2): w_i += log Q_i - min_j log Q_j. If Neff < Neff,thresh,
  systematic resampling (Alg. 3) and equal weights.
- Recovery (CameraModel.filter_recovery, off by default): Augmented MCL,
  Thrun, Burgard and Fox (2005), Probabilistic Robotics, Table 8.3. Each
  image's average likelihood, w_avg = sum_i w_i Q_i over the normalised
  prior weights (Q is absolute, before Alg. 2 subtracts its minimum), feeds
  a long-term average w_slow (rate alpha_slow) and a short-term one w_fast
  (rate alpha_fast). When w_fast < w_slow the images have stopped matching:
  the set is resampled (Table 8.3 resamples every step) and each particle is
  replaced, with probability 1 - w_fast / w_slow, by a fresh one. Fresh
  particles come only from what the Scout knows: uniform in a disc around
  its dead-reckoned position (the belief mean at its last image that
  matched, w_fast >= w_slow, plus odometry since), of radius that image's
  r95 plus drift_frac (the draft's 2%) of the distance driven since. Images
  that match follow Alg. 2 unchanged.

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
    def __init__(self, n: int, neff_thresh: float, q_eps: float, drift_frac: float, rng: np.random.Generator,
                 recovery: str = "none", alpha_slow: float = 0.02, alpha_fast: float = 0.5,
                 step_noise: bool = False):
        self.step_noise = step_noise
        self.n, self.neff_thresh, self.q_eps, self.drift = n, neff_thresh, q_eps, drift_frac
        self.recovery, self.a_slow, self.a_fast = recovery, alpha_slow, alpha_fast
        self.w_slow = self.w_fast = None
        self.anchor = np.zeros(2)       # dead-reckoned position: belief mean at the last matching image + odometry
        self.anchor_r = 0.0
        self.since = 0.0
        self.n_injected = 0
        self.rng = rng
        self.b = np.zeros((n, 2))
        self.v = np.zeros((n, 2))
        self.logw = np.zeros(n)
        self.n_resample = 0

    def start(self, mean, sigma):
        self.b = np.asarray(mean, float)[None, :] + self.rng.normal(0.0, sigma, (self.n, 2))
        self.v = self.rng.normal(0.0, self.drift, (self.n, 2))
        self.logw = np.zeros(self.n)
        self.anchor = np.asarray(mean, float).copy()
        self.anchor_r = 2.45 * float(sigma)
        self.since = 0.0
        self.w_slow = self.w_fast = None

    def move(self, dx, dy):
        dist = float(np.hypot(dx, dy))
        self.b += np.array([dx, dy]) + self.v * dist
        if self.step_noise:
            self.b += self.rng.normal(0.0, np.sqrt(self.drift * dist), self.b.shape)
        self.anchor = self.anchor + np.array([dx, dy])
        self.since += dist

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
        inject = 0.0
        if self.recovery == "augmented_mcl":
            w_avg = float(self.weights() @ np.exp(q))
            if self.w_slow is None:
                self.w_slow = self.w_fast = w_avg
            self.w_slow += self.a_slow * (w_avg - self.w_slow)
            self.w_fast += self.a_fast * (w_avg - self.w_fast)
            inject = max(0.0, 1.0 - self.w_fast / self.w_slow)
        self.logw += q - q.min()
        ne = self.neff()
        res = False
        if inject > 0.0:
            self.resample()
            k = self.rng.random(self.n) < inject
            if k.any():
                rad = self.anchor_r + self.drift * self.since
                ang = self.rng.uniform(0.0, 2 * np.pi, k.sum())
                rr = rad * np.sqrt(self.rng.random(k.sum()))
                self.b[k] = self.anchor + np.column_stack([rr * np.cos(ang), rr * np.sin(ang)])
                self.n_injected += int(k.sum())
            res = True
        else:
            if ne < self.neff_thresh:
                self.resample()
                res = True
            if self.recovery == "augmented_mcl":
                self.anchor = self.mean()
                self.anchor_r = self.r95()
                self.since = 0.0
        return dict(neff=ne, resampled=res, q_max=float(np.exp(q.max())), q_min=float(np.exp(q.min())),
                    inject=inject)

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
