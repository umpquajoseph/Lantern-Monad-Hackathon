"""All-crater scoring: every rim piece in a frame against every mapped crater near it,
with the map's own error carried and corrected (CameraModel.fix_scoring = "all_craters").

A24 sec. III-E2 labels one planned landmark and trusts its mapped position. Here the belief is
the Rao-Blackwellised filter of Montemerlo, Thrun, Koller and Wegbreit (2002), FastSLAM, started
from the orbital map instead of an empty one:

- Each particle holds a position and, for each mapped crater it has matched, a Gaussian over
  (x, y, radius). That Gaussian starts at the orbital map's value with the orbital map's own
  1-sigma errors, so a first look at a crater weighs no more than the map deserves, repeated looks
  at one crater cannot count its map error twice, and several craters average theirs.
- A rim piece (one contour of sim/camera/rims.py) is cut into up to n_pts points along its
  bearings. Each point's residual against a crater is its distance from the crater's centre less the
  radius. The points' errors are the camera's range error: a part per point and a part the whole
  piece shares.
- Each particle weighs a piece against all craters whose near side it could be, plus "none of them"
  (an unmapped crater or a false rim), as a mixture. A piece that fits no mapped crater therefore
  scores the same for every particle and moves nothing.
- Pieces further than piece_max_m are left out: beyond it detections are mostly not crater rims.
"""
from __future__ import annotations

import math

import numba as nb
import numpy as np

from sim.camera.pf import ParticleFilter

NPT = 5


@nb.njit(cache=True)
def _chol_ll(S, z, K):
    """(log N(z; 0, S), L) for the leading K x K block, by Cholesky."""
    L = np.zeros((NPT, NPT))
    ld = 0.0
    for a in range(K):
        for b in range(a + 1):
            s = S[a, b]
            for c in range(b):
                s -= L[a, c] * L[b, c]
            if a == b:
                L[a, a] = math.sqrt(max(s, 1e-12))
                ld += math.log(L[a, a])
            else:
                L[a, b] = s / L[b, b]
    y = np.zeros(NPT)
    q = 0.0
    for a in range(K):
        s = z[a]
        for c in range(a):
            s -= L[a, c] * y[c]
        y[a] = s / L[a, a]
        q += y[a] * y[a]
    return -0.5 * q - ld - 0.5 * K * math.log(2 * math.pi), L


@nb.njit(cache=True)
def _score(b, mu, P, slot, prior_mu, prior_P, pts, K, si, ss, cam, p_none, ll_none, out_ll, out_j):
    """One rim piece for every particle: log mixture likelihood and the best crater (-1: none).
    mu (N, S, 3), P (N, S, 3, 3); slot[c] = -1 for a crater not matched before (its prior is used)."""
    N = b.shape[0]
    C = len(slot)
    for i in range(N):
        S = np.zeros((NPT, NPT))
        z = np.zeros(NPT)
        H = np.zeros((NPT, 3))
        tot = p_none
        best = -1
        best_l = p_none
        for c in range(C):
            s = slot[c]
            if s >= 0:
                m = mu[i, s]
                Pc = P[i, s]
            else:
                m = prior_mu[c]
                Pc = prior_P
            # near side: the piece's middle must lie on the half of the rim facing the camera
            k = K // 2
            px = b[i, 0] + pts[k, 0] - m[0]
            py = b[i, 1] + pts[k, 1] - m[1]
            cx = b[i, 0] + cam[0] - m[0]
            cy = b[i, 1] + cam[1] - m[1]
            if px * cx + py * cy <= 0.0:
                continue
            if abs(math.hypot(px, py) - m[2]) > 15.0:
                continue
            for a in range(K):
                px = b[i, 0] + pts[a, 0] - m[0]
                py = b[i, 1] + pts[a, 1] - m[1]
                r = max(math.hypot(px, py), 1e-6)
                z[a] = r - m[2]
                H[a, 0] = -px / r
                H[a, 1] = -py / r
                H[a, 2] = -1.0
            for a in range(K):
                for e in range(K):
                    v = ss * ss + (si * si if a == e else 0.0)
                    for u in range(3):
                        for w in range(3):
                            v += H[a, u] * Pc[u, w] * H[e, w]
                    S[a, e] = v
            ll, _ = _chol_ll(S, z, K)
            l = (1.0 - p_none) * math.exp(min(ll - ll_none, 50.0))
            tot += l
            if l > best_l:
                best_l = l
                best = c
        out_ll[i] = math.log(tot)
        out_j[i] = best


@nb.njit(cache=True)
def _correct(b, mu, P, slot, which, pts, K, si, ss):
    """Kalman update of each particle's own copy of the crater it matched."""
    for i in range(b.shape[0]):
        c = which[i]
        if c < 0:
            continue
        s = slot[c]
        m = mu[i, s]
        Pc = P[i, s]
        H = np.zeros((NPT, 3))
        z = np.zeros(NPT)
        for a in range(K):
            px = b[i, 0] + pts[a, 0] - m[0]
            py = b[i, 1] + pts[a, 1] - m[1]
            r = max(math.hypot(px, py), 1e-6)
            z[a] = r - m[2]
            H[a, 0] = -px / r
            H[a, 1] = -py / r
            H[a, 2] = -1.0
        PH = np.zeros((3, NPT))
        for u in range(3):
            for a in range(K):
                for w in range(3):
                    PH[u, a] += Pc[u, w] * H[a, w]
        S = np.zeros((NPT, NPT))
        for a in range(K):
            for e in range(K):
                v = ss * ss + (si * si if a == e else 0.0)
                for u in range(3):
                    v += H[a, u] * PH[u, e]
                S[a, e] = v
        _, L = _chol_ll(S, z, K)
        # whitened: Y = L^-1 (PH)^T, y = L^-1 z; gain terms are Y^T y and Y^T Y
        Y = np.zeros((NPT, 3))
        y = np.zeros(NPT)
        for a in range(K):
            v = z[a]
            for e in range(a):
                v -= L[a, e] * y[e]
            y[a] = v / L[a, a]
            for u in range(3):
                v = PH[u, a]
                for e in range(a):
                    v -= L[a, e] * Y[e, u]
                Y[a, u] = v / L[a, a]
        # z is the residual whose expected value is 0 at the true crater: the state moves by -G z
        for u in range(3):
            for a in range(K):
                m[u] -= Y[a, u] * y[a]
            for w in range(3):
                for a in range(K):
                    Pc[u, w] -= Y[a, u] * Y[a, w]


class JointFilter(ParticleFilter):
    """ParticleFilter's belief and motion, with all-crater scoring and per-particle crater corrections."""

    def __init__(self, n, neff_thresh, drift_frac, rng, pos_sigma, rad_sigma, cm):
        super().__init__(n, neff_thresh, cm.q_eps, drift_frac, rng)
        self.prior_P = np.diag([pos_sigma ** 2, pos_sigma ** 2, rad_sigma ** 2])
        self.cm = cm
        self.slip_memory = cm.joint_slip_memory_m

    def set_map(self, crater_map):
        self.map = np.asarray(crater_map, float).reshape(-1, 3)
        self.prior_mu = self.map * [1.0, 1.0, 0.5]
        self.slot = np.full(len(self.map), -1)
        self.mu = np.zeros((self.n, 0, 3))
        self.P = np.zeros((self.n, 0, 3, 3))

    def move(self, dx, dy):
        super().move(dx, dy)
        # A24 Eq. 6, as Sortie.step reads it: zero-mean noise of variance drift x distance per axis
        self.b += self.rng.normal(0.0, math.sqrt(self.drift * math.hypot(dx, dy)), self.b.shape)
        if self.slip_memory > 0:
            # a drift rate that is forgotten over slip_memory_m of driving: first-order Gauss-Markov
            a = math.exp(-math.hypot(dx, dy) / self.slip_memory)
            self.v = a * self.v + math.sqrt(1 - a * a) * self.rng.normal(0.0, self.drift, self.v.shape)

    def resample(self):
        w = self.weights()
        cum = np.cumsum(w)
        cum[-1] = 1.0
        u = self.rng.uniform(0.0, 1.0 / self.n) + np.arange(self.n) / self.n
        idx = np.searchsorted(cum, u)
        self.b = self.b[idx].copy()
        self.mu = self.mu[idx].copy()
        self.P = self.P[idx].copy()
        if self.slip_memory > 0:
            self.v = self.v[idx].copy()
        else:
            self.v = self.rng.normal(0.0, self.drift, (self.n, 2))
        self.logw = np.zeros(self.n)
        self.n_resample += 1

    def pieces(self, rover_xy, comp):
        """Each contour as up to NPT points along its bearings (median range in equal-count bins)."""
        out = []
        rg = np.hypot(rover_xy[:, 0], rover_xy[:, 1])
        be = np.arctan2(rover_xy[:, 1], rover_xy[:, 0])
        for c in np.unique(comp):
            q = np.flatnonzero(comp == c)
            r_med = float(np.median(rg[q]))
            if r_med > self.cm.joint_piece_max_m:
                continue
            q = q[np.argsort(be[q])]
            K = min(NPT, len(q) // self.cm.sgbm_block)
            if K < 1:
                continue
            pts = np.zeros((NPT, 2))
            for a, part in enumerate(np.array_split(q, K)):
                r, t = np.median(rg[part]), np.median(be[part])
                pts[a] = r * math.cos(t), r * math.sin(t)
            out.append((pts, K, r_med))
        return out

    def update_all(self, rover_xy, comp, heading, cam_rover) -> dict:
        cm = self.cm
        c, s = math.cos(heading), math.sin(heading)
        rot = np.array([[c, s], [-s, c]])
        mean, r95 = self.mean(), self.r95()
        near = np.flatnonzero(np.hypot(self.map[:, 0] - mean[0], self.map[:, 1] - mean[1])
                              < cm.joint_piece_max_m + 25.0 + r95)
        matched, n_piece, info = set(), 0, 0.0
        if len(near):
            cam = np.asarray(cam_rover, float) @ rot
            for pts, K, r in self.pieces(rover_xy, comp):
                w = pts @ rot
                si = float(np.interp(r, *zip(*cm.joint_point_rms_m)))
                ss = float(np.interp(r, *zip(*cm.joint_piece_rms_m)))
                p_none = float(np.interp(r, *zip(*cm.joint_none_share)))
                # a piece of no mapped crater: anywhere within none_spread_m of a rim, shape free to 1 m more
                Cn = np.full((K, K), cm.joint_none_spread_m ** 2 + ss ** 2) + np.eye(K) * (si ** 2 + 1.0)
                ll_none = -0.5 * (np.linalg.slogdet(2 * np.pi * Cn)[1] + K)
                ll, j = np.zeros(self.n), np.zeros(self.n, np.int64)
                _score(self.b, self.mu, self.P, self.slot[near], self.prior_mu[near], self.prior_P, w, K,
                       si, ss, cam, p_none, ll_none, ll, j)
                n_piece += 1
                info += float(ll.max() - ll.min())
                self.logw += ll
                used = np.unique(j[j >= 0])
                for u in used:
                    if self.slot[near[u]] < 0:
                        self.slot[near[u]] = self.mu.shape[1]
                        self.mu = np.concatenate([self.mu, np.broadcast_to(self.prior_mu[near[u]], (self.n, 1, 3))], 1)
                        self.P = np.concatenate([self.P, np.broadcast_to(self.prior_P, (self.n, 1, 3, 3))], 1)
                if len(used):
                    _correct(self.b, self.mu, self.P, self.slot[near], j, w, K, si, ss)
                    wt = self.weights()
                    for u in used:
                        if wt[j == u].sum() > 0.5:
                            matched.add(int(near[u]))
        ne = self.neff()
        res = ne < self.neff_thresh
        if res:
            self.resample()
        return dict(neff=ne, resampled=res, pieces=n_piece, info=info, matched=sorted(matched))
