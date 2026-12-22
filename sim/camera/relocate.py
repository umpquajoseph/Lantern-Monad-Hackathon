"""Noticing that the filter is lost, and finding the Scout again on its map.

A24 (sec. VI) leaves two things open: knowing that the system was unable to
localize, and recovering from errors over 10 m. A24 Alg. 2 has neither. Its
update subtracts each image's lowest score, so an image that fits its
landmark nowhere still moves and narrows the belief.

Relocator runs beside the ShadowNav filter on the same odometry and images,
and uses only what the Scout knows. It is a second particle set that

- carries each particle's drift rate through resampling as a first-order
  Gauss-Markov process of correlation length reloc_drift_corr_m, plus A24
  Eq. 6's per-step noise. pf.py draws a new rate at every resampling, so with
  a resampling every few images its spread grows with the square root of
  distance while the true drift (A24 Eq. 5) grows with distance;
- scores an image against the front rims of every mapped crater near each
  particle, not one planned landmark, since a lost Scout cannot say which
  crater it sees;
- bounds what one image, or one false rim, can say: a rim piece's
  likelihood is a mixture of a Gaussian about the nearest mapped rim and a
  constant for rims that are no mapped crater's (the beam model's
  random-measurement term, Thrun, Burgard and Fox 2005, sec. 6.3), weighed
  by how likely a piece of that range, width and scatter is a rim at all, and a rim piece counts as
  reloc_image_obs independent points, not one per pixel;
- counts a rim that is missing: a mapped crater close ahead of a particle
  that the image does not show speaks against that particle.

An image that fits nowhere then leaves the set as it was, and the bound
grows with the distance driven until an image does fit.
"""
from __future__ import annotations

import numba as nb
import numpy as np

from sim.camera.pf import arc_distance, front_arcs


@nb.njit(parallel=True, cache=True, fastmath=True)
def _score(b, pts, comp, ncomp, sig2, cr, heading, on_map, obs, reach, see, half, p_miss, sure, peak):
    """Log-likelihood of one image for each particle b.

    Rims seen: each connected rim piece is one crater's or no mapped crater's, so a piece adds
    log(1 - q + q peak exp(-obs/2 mean(d^2 / sig2))), q the piece's on_map (its chance of being a mapped
    crater's rim), peak the height of that Gaussian over a rim equally likely anywhere in the 20 m
    gate, d a point's distance to the nearest front rim
    (A24 sec. III-E2: the half facing the camera heading) of craters cr.
    Rims missing: a mapped crater whose near rim point lies see[0] to see[1] ahead and within `half` of
    the view's axis would show a rim; where no point of a likely rim (chance over 0.6) lies within 2 sigma of its front rim, log(p_miss)."""
    n, m, k = b.shape[0], pts.shape[0], cr.shape[0]
    out = np.empty(n)
    ch, sh = np.cos(heading), np.sin(heading)
    for i in nb.prange(n):
        near = np.empty(k, np.int64)
        seen = np.zeros(k, np.bool_)
        kn = 0
        for j in range(k):
            dx, dy = cr[j, 0] - b[i, 0], cr[j, 1] - b[i, 1]
            r = cr[j, 2] / 2
            if dx * dx + dy * dy <= (reach + r) ** 2:
                near[kn] = j
                kn += 1
        acc = np.zeros(ncomp)
        cnt = np.zeros(ncomp)
        qm = np.zeros(ncomp)
        for q in range(m):
            x, y = b[i, 0] + pts[q, 0], b[i, 1] + pts[q, 1]
            best = 1e4
            for a in range(kn):
                j = near[a]
                dx, dy = x - cr[j, 0], y - cr[j, 1]
                r = cr[j, 2] / 2
                along = dx * ch + dy * sh
                if along <= 0.0:                        # on the half facing the camera
                    e = np.sqrt(dx * dx + dy * dy) - r
                    d2 = e * e
                else:                                   # nearest end of the front arc
                    e = abs(dy * ch - dx * sh) - r
                    d2 = e * e + along * along
                if d2 <= 4.0 * sig2 and on_map[q] >= sure:
                    seen[j] = True
                if d2 < best:
                    best = d2
            acc[comp[q]] += best / sig2
            cnt[comp[q]] += 1.0
            qm[comp[q]] += on_map[q]
        tot = 0.0
        for c in range(ncomp):
            if cnt[c] > 0:
                f = qm[c] / cnt[c]
                tot += np.log(1.0 - f + f * peak * np.exp(-0.5 * obs * acc[c] / cnt[c]))
        for a in range(kn):
            j = near[a]
            if seen[j]:
                continue
            dx, dy = cr[j, 0] - b[i, 0], cr[j, 1] - b[i, 1]
            D = np.sqrt(dx * dx + dy * dy)
            e = D - cr[j, 2] / 2
            if see[0] <= e <= see[1] and dx * ch + dy * sh >= D * np.cos(half):
                tot += np.log(p_miss)
        out[i] = tot
    return out


def piece_features(p):
    """A rim piece's median range, its width across the view and its RMS scatter in range about a quadratic in
    bearing, metres. p: (n, 2) level rover-frame points."""
    r = np.hypot(p[:, 0], p[:, 1])
    a = np.arctan2(p[:, 1], p[:, 0])
    m = float(np.median(r))
    x = (a - a.mean()) * m
    c = np.polyfit(x, r, 2) if len(p) >= 10 and np.ptp(x) > 0.1 else [r.mean()]
    return m, max(float(np.ptp(x)), 0.05), max(float(np.sqrt(np.mean((r - np.polyval(c, x)) ** 2))), 0.02)


class Relocator:
    def __init__(self, cm, drift_frac: float, map_sigma_m: float, rng: np.random.Generator):
        # map_sigma_m: 1-sigma per axis of a mapped rim about its true place (orbital_map.landmark_sigma_m)
        self.map_sigma = float(map_sigma_m)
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
        d = float(np.hypot(dx, dy))
        if d <= 0.0:
            return
        a = np.exp(-d / self.cm.reloc_drift_corr_m)
        self.b += np.array([dx, dy]) + self.v * d + self.rng.normal(0.0, np.sqrt(self.drift * d), (self.n, 2))
        self.v = a * self.v + self.rng.normal(0.0, self.drift * np.sqrt(1.0 - a * a), (self.n, 2))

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

    def _pieces(self, rim_xy, comp):
        """The rim pieces worth scoring: points, piece number of each, and each point's chance that its piece is a
        true crater rim (bench/recovery/piece_reliability.py), from the piece's range, width and scatter.
        Pieces under reloc_min_rim are left out."""
        cm = self.cm
        comp = np.asarray(comp).astype(np.int64)
        P, K, Q = [], [], []
        for k in np.unique(comp):
            p = rim_xy[comp == k]
            if len(p) < cm.contour_min_px:
                continue
            r, w, sc = piece_features(p)
            a = cm.reloc_rim_fit
            q = 1.0 / (1.0 + np.exp(-(a[0] + a[1] * r + a[2] * np.log(w) + a[3] * np.log(sc))))
            if r <= cm.gate_m and q >= cm.reloc_min_rim:
                p = p[np.linspace(0, len(p) - 1, min(len(p), cm.reloc_points)).astype(int)]
                P.append(p)
                Q.append(np.full(len(p), q))
                K.append(np.full(len(p), len(K)))
        if not P:
            return np.zeros((0, 2)), np.zeros(0, np.int64), np.zeros(0)
        return np.concatenate(P), np.concatenate(K).astype(np.int64), np.concatenate(Q)

    def fits(self, rim_xy, comp, heading) -> list:
        """Map rows that a rim piece of the image fits from the believed position: the piece's median distance
        from the crater's front rim is within 2 sigma of the map's error."""
        p, inv, q_rim = self._pieces(rim_xy, comp)
        p, inv = p[q_rim >= 0.5], inv[q_rim >= 0.5]
        m = self.mean()
        near = np.flatnonzero(np.hypot(*(self.map[:, :2] - m).T) <= self.cm.gate_m + self.map[:, 2] / 2)
        out = set()
        if len(p) and len(near):
            c, s = np.cos(heading), np.sin(heading)
            w = m + p @ np.array([[c, s], [-s, c]])
            arcs = front_arcs(self.map[near], heading)
            for q in np.unique(inv):
                D = [np.median(arc_distance(w[inv == q], a[None])[0]) for a in arcs]
                if min(D) <= 2.0 * self.map_sigma:
                    out.add(int(near[int(np.argmin(D))]))
        return sorted(out)

    def log_likelihood(self, rim_xy, comp, heading, at) -> np.ndarray | None:
        """One image's log-likelihood at positions `at` (N, 2). rim_xy, comp: rim points in the level
        rover frame and the rim piece each belongs to. None: no mapped crater anywhere near."""
        cm = self.cm
        p, inv, q_rim = self._pieces(rim_xy, comp)
        npc = int(inv.max()) + 1 if len(inv) else 0
        sig2 = self.map_sigma ** 2 + cm.reloc_point_sigma_m ** 2
        on_map = cm.reloc_mapped_share * q_rim
        c, s = np.cos(heading), np.sin(heading)
        pts = p @ np.array([[c, s], [-s, c]])
        reach = cm.gate_m + 5.0
        m = at.mean(0)
        far = float(np.hypot(*(at - m).T).max()) + reach
        near = np.hypot(*(self.map[:, :2] - m).T) <= far + self.map[:, 2] / 2
        if not near.any():
            return None
        return _score(at, np.ascontiguousarray(pts), inv, npc, sig2, self.map[near], float(heading),
                      on_map, cm.reloc_image_obs, reach, np.array(cm.reloc_see_m),
                      np.radians(cm.reloc_see_deg), cm.reloc_p_miss,
                      0.6 * cm.reloc_mapped_share, cm.gate_m / np.sqrt(2 * np.pi * sig2))

    def update(self, rim_xy, comp, heading) -> bool:
        """Weigh the particles by one image; False when it says nothing."""
        ll = self.log_likelihood(rim_xy, comp, heading, self.b)
        if ll is None or np.ptp(ll) < 1e-9:
            return False
        self.logw += ll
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
        self.v = self.v[idx].copy()
        self.logw = np.zeros(self.n)
