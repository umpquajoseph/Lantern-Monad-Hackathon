"""Noticing that the filter is lost, and finding the Scout again on its map.

A24 (sec. VI) leaves two things open: knowing that the system was unable to
localize, and recovering from errors over 10 m. A24 Alg. 2 has neither. Its
update subtracts each image's lowest score, so an image that fits its
landmark nowhere still moves and narrows the belief.

Relocator runs beside the ShadowNav filter on the same odometry and images,
and uses only what the Scout knows. It is a second particle set that

- moves by the same motion model (pf.py), drift rates redrawn at each
  resampling: the Scout does not learn its drift, since a drift constant
  over a sortie is A24's test model, not a property of wheels;
- scores an image against the front rims of every mapped crater near each
  particle, not one planned landmark, since a lost Scout cannot say which
  crater it sees;
- bounds what one image, or one false rim, can say: a rim point's
  likelihood is a mixture of a Gaussian about the nearest mapped rim and a
  constant floor for points that belong to no mapped rim (the beam model's
  random-measurement term, Thrun, Burgard and Fox 2005, sec. 6.3), and an
  image counts as reloc_image_obs independent points, not one per pixel.

An image that fits nowhere then leaves the set as it was, and the bound
grows with the distance driven until an image does fit.
"""
from __future__ import annotations

import numba as nb
import numpy as np


@nb.njit(parallel=True, cache=True, fastmath=True)
def _score(b, pts, sig2, cr, heading, floor, reach):
    """Mean over rim points of log(floor + (1 - floor) exp(-d^2 / 2 sig2)), d the distance to the
    nearest front rim (A24 sec. III-E2: the half facing the camera heading) of craters cr."""
    n, m, k = b.shape[0], pts.shape[0], cr.shape[0]
    out = np.empty(n)
    ch, sh = np.cos(heading), np.sin(heading)
    for i in nb.prange(n):
        near = np.empty(k, np.int64)
        kn = 0
        for j in range(k):
            dx, dy = cr[j, 0] - b[i, 0], cr[j, 1] - b[i, 1]
            r = cr[j, 2] / 2
            if dx * dx + dy * dy <= (reach + r) ** 2:
                near[kn] = j
                kn += 1
        tot = 0.0
        for q in range(m):
            x, y = b[i, 0] + pts[q, 0], b[i, 1] + pts[q, 1]
            best = 1e18
            for a in range(kn):
                j = near[a]
                dx, dy = x - cr[j, 0], y - cr[j, 1]
                r = cr[j, 2] / 2
                if dx * ch + dy * sh <= 0.0:            # on the half facing the camera
                    e = np.sqrt(dx * dx + dy * dy) - r
                    d2 = e * e
                else:                                   # nearest end of the front arc
                    t = -dx * sh + dy * ch
                    s = dx * ch + dy * sh
                    d2 = (abs(t) - r) ** 2 + s * s
                if d2 < best:
                    best = d2
            tot += np.log(floor + (1.0 - floor) * np.exp(-0.5 * best / sig2[q]))
        out[i] = tot / m
    return out


class Relocator:
    def __init__(self, cm, drift_frac: float, rng: np.random.Generator):
        self.cm, self.drift, self.rng = cm, drift_frac, rng
        self.n = cm.reloc_particles
        self.b = np.zeros((self.n, 2))
        self.v = np.zeros((self.n, 2))
        self.logw = np.zeros(self.n)
        self.map = np.zeros((0, 3))

    def start(self, mean, sigma, crater_map):
        self.map = np.asarray(crater_map, float).reshape(-1, 3)
        self.b = np.asarray(mean, float) + self.rng.normal(0.0, sigma, (self.n, 2))
        self.v = self.rng.normal(0.0, self.drift, (self.n, 2))
        self.logw = np.zeros(self.n)

    def move(self, dx, dy):
        self.b += np.array([dx, dy]) + self.v * float(np.hypot(dx, dy))

    def weights(self):
        w = np.exp(self.logw - self.logw.max())
        return w / w.sum()

    def mean(self):
        return self.weights() @ self.b

    def r95(self):
        w = self.weights()
        r = np.hypot(*(self.b - w @ self.b).T)
        o = np.argsort(r)
        return float(r[o][min(np.searchsorted(np.cumsum(w[o]), 0.95), self.n - 1)])

    def update(self, rim_xy, heading) -> bool:
        """One image: rim points in the level rover frame. False: too few points to say anything."""
        cm = self.cm
        rho = np.hypot(rim_xy[:, 0], rim_xy[:, 1])
        p = rim_xy[rho <= cm.gate_m]
        if len(p) < cm.sight_min_px:
            return False
        p = p[np.linspace(0, len(p) - 1, min(len(p), cm.reloc_points)).astype(int)]
        rng_m, rms = np.array(cm.range_rms_m).T
        sig2 = cm.reloc_map_sigma_m ** 2 + np.interp(np.hypot(p[:, 0], p[:, 1]), rng_m, rms) ** 2
        c, s = np.cos(heading), np.sin(heading)
        pts = p @ np.array([[c, s], [-s, c]])
        reach = cm.gate_m + 10.0
        m = self.mean()
        far = float(np.hypot(*(self.b - m).T).max()) + reach
        near = np.hypot(*(self.map[:, :2] - m).T) <= far + self.map[:, 2] / 2
        if not near.any():
            return False
        self.logw += cm.reloc_image_obs * _score(self.b, pts, sig2, self.map[near], float(heading), cm.reloc_floor, reach)
        w = self.weights()
        if 1.0 / np.sum(w * w) < self.n / 2:
            self.resample(w)
        return True

    def resample(self, w):
        """Systematic resampling (A24 Alg. 3), then a jitter so that copies differ: a Gaussian of a
        fixed small width."""
        cum = np.cumsum(w)
        cum[-1] = 1.0
        idx = np.searchsorted(cum, self.rng.uniform(0.0, 1.0 / self.n) + np.arange(self.n) / self.n)
        self.b = self.b[idx] + self.rng.normal(0.0, self.cm.reloc_jitter_m, (self.n, 2))
        self.v = self.rng.normal(0.0, self.drift, (self.n, 2))
        self.logw = np.zeros(self.n)
