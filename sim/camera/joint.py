"""All-crater scoring: every rim piece in a frame against every mapped crater near it, with the
map's own error carried and corrected (CameraModel.fix_scoring = "all_craters").

A24 sec. III-E2 labels one planned landmark and trusts its mapped position. Here position and crater
map are estimated together (simultaneous localisation and mapping: Smith, Self and Cheeseman 1990),
started from the orbital map rather than an empty one, and which crater a rim belongs to is kept
open as several hypotheses (Reid 1979, multiple hypothesis tracking):

- State of one hypothesis: a Gaussian over the Scout's position, its odometry drift rate, and
  (x, y, radius) of each crater it has matched. A mapped crater enters at the orbital map's value with
  the orbital map's own 1-sigma errors, so a first look weighs no more than the map deserves, repeated
  looks at one crater do not count its map error twice, and several craters average theirs.
- Motion: position moves by odometry plus drift rate times distance (A24 Eq. 5) plus noise of
  variance drift x distance per axis (Eq. 6, as Sortie.step reads it). The drift rate is forgotten
  over joint_slip_memory_m.
- Measurement: a rim piece (one contour of sim/camera/rims.py) is cut into up to NPT points along its
  bearings. A point's residual is its distance from the crater's centre less the radius; the error is a
  part per point plus a part the whole piece shares (bench/camera/rim_pieces.py). Only the near side
  of a rim can be seen. The update is iterated, since the bearing round the crater changes with it.
- Each piece is, in each hypothesis, one of the craters near it, or a crater the map lacks, or a
  false rim. A mapped crater's weight is the likelihood of the residuals; an unmapped crater's is the
  same likelihood spread over the ground at the density of craters the map is expected to lack; a false
  rim's follows from the odds that a piece like it is real (CameraModel.joint_odds). An unmapped
  crater seen clearly becomes a landmark of its hypothesis. A piece that fits no crater moves nothing.
- The joint_hypotheses heaviest are kept; near-identical ones are merged.
"""
from __future__ import annotations

import math

import numba as nb
import numpy as np

from sim.settings import Settings

NPT = 5
B = 4               # state entries before the craters: x, y, drift rate x, drift rate y
NEW_R = (5.5, 1.6)  # mean and 1-sigma radius, m, of a crater the map lacks: 7.5-20 m across, slope 2 (WorldRanges)
NEW_W = 8.0         # 1-sigma, m, of the first guess of a new crater's centre; cancels in its likelihood


@nb.njit(cache=True)
def _cost(q, lam, M, pts, K, si, ss):
    """Misfit of the piece to a circle q, points and prior together; q = q0 - M lam."""
    e2 = e1 = pr = 0.0
    for a in range(K):
        e = math.hypot(pts[a, 0] - q[0], pts[a, 1] - q[1]) - q[2]
        e2 += e * e
        e1 += e
    for u in range(3):
        for w in range(3):
            pr += lam[u] * M[u, w] * lam[w]
    return (e2 - e1 * e1 * ss * ss / (si * si + K * ss * ss)) / (si * si) + pr


@nb.njit(cache=True)
def _fit(q0, M, pts, K, si, ss, settled):
    """Match one piece to one crater. q0, M: mean and covariance of (centre - Scout, radius); pts the
    piece's points relative to the Scout. Returns (log-likelihood, q, gain 3xK pieces: W = H^T S^-1 H
    (3x3), g = H^T S^-1 z (3), near side seen). settled: CameraModel.joint_fit_settled."""
    q = q0.copy()
    W = np.zeros((3, 3))
    g = np.zeros(3)
    ll = 0.0
    H = np.zeros((NPT, 3))
    z = np.zeros(NPT)
    L = np.zeros((NPT, NPT))
    Y = np.zeros((NPT, 3))
    y = np.zeros(NPT)
    lam, lt, qt = np.zeros(3), np.zeros(3), np.zeros(3)
    cost = _cost(q, lam, M, pts, K, si, ss) if settled else 0.0
    for _ in range(100 if settled else 4):
        for a in range(K):
            dx = pts[a, 0] - q[0]
            dy = pts[a, 1] - q[1]
            r = max(math.hypot(dx, dy), 1e-6)
            H[a, 0], H[a, 1], H[a, 2] = -dx / r, -dy / r, -1.0
            z[a] = r - q[2]
            for u in range(3):
                z[a] += H[a, u] * (q0[u] - q[u])
        ld = 0.0
        for a in range(K):
            for b in range(a + 1):
                s = ss * ss + (si * si if a == b else 0.0)
                for u in range(3):
                    for w in range(3):
                        s += H[a, u] * M[u, w] * H[b, w]
                for c in range(b):
                    s -= L[a, c] * L[b, c]
                if a == b:
                    L[a, a] = math.sqrt(max(s, 1e-9))
                    ld += math.log(L[a, a])
                else:
                    L[a, b] = s / L[b, b]
            v = z[a]
            for c in range(a):
                v -= L[a, c] * y[c]
            y[a] = v / L[a, a]
            for u in range(3):
                v = H[a, u]
                for c in range(a):
                    v -= L[a, c] * Y[c, u]
                Y[a, u] = v / L[a, a]
        ll = -ld - 0.5 * K * math.log(2 * math.pi)
        for a in range(K):
            ll -= 0.5 * y[a] * y[a]
        for u in range(3):
            g[u] = 0.0
            for a in range(K):
                g[u] += Y[a, u] * y[a]
            for w in range(3):
                W[u, w] = 0.0
                for a in range(K):
                    W[u, w] += Y[a, u] * Y[a, w]
        if settled:
            t, better = 1.0, False
            while t > 1e-4:
                for u in range(3):
                    lt[u] = lam[u] + t * (g[u] - lam[u])
                for u in range(3):
                    qt[u] = q0[u]
                    for w in range(3):
                        qt[u] -= M[u, w] * lt[w]
                ct = _cost(qt, lt, M, pts, K, si, ss)
                if ct <= cost:
                    better = True
                    break
                t *= 0.5
            step = math.sqrt((qt[0] - q[0]) ** 2 + (qt[1] - q[1]) ** 2 + (qt[2] - q[2]) ** 2)
            if better:
                cost = ct
                for u in range(3):
                    q[u], lam[u] = qt[u], lt[u]
            if not better or step < 1e-3:
                ll = -ld - 0.5 * K * math.log(2 * math.pi) - 0.5 * cost
                break
            ll = -ld - 0.5 * K * math.log(2 * math.pi) - 0.5 * cost
            continue
        for u in range(3):
            q[u] = q0[u]
            for w in range(3):
                q[u] -= M[u, w] * g[w]
    k = K // 2
    front = (pts[k, 0] - q[0]) * -q[0] + (pts[k, 1] - q[1]) * -q[1] > 0.0
    return ll, q, W, g, front


@nb.njit(cache=True)
def _rel(X, P, s):
    """Mean and covariance of (centre - Scout, radius) of landmark slot s."""
    o = B + 3 * s
    q = np.array([X[o] - X[0], X[o + 1] - X[1], X[o + 2]])
    M = np.zeros((3, 3))
    for a in range(3):
        for b in range(3):
            v = P[o + a, o + b]
            if a < 2:
                v -= P[a, o + b]
            if b < 2:
                v -= P[o + a, b]
            if a < 2 and b < 2:
                v += P[a, b]
            M[a, b] = v
    return q, M


@nb.njit(cache=True)
def _apply(X, P, n, s, W, g):
    """Kalman update of the whole state from one match of landmark slot s."""
    o = B + 3 * s
    D = B + 3 * n
    C = np.zeros((D, 3))                    # P J^T, J picks (centre - Scout, radius)
    for i in range(D):
        C[i, 0] = P[i, o] - P[i, 0]
        C[i, 1] = P[i, o + 1] - P[i, 1]
        C[i, 2] = P[i, o + 2]
    CW = np.zeros((D, 3))
    for i in range(D):
        for u in range(3):
            X[i] -= C[i, u] * g[u]
            for w in range(3):
                CW[i, u] += C[i, w] * W[w, u]
    for i in range(D):
        for j in range(D):
            P[i, j] -= CW[i, 0] * C[j, 0] + CW[i, 1] * C[j, 1] + CW[i, 2] * C[j, 2]


@nb.njit(cache=True)
def _add(X, P, n, m, S):
    """Append a landmark with mean m and covariance S, independent of the rest."""
    o = B + 3 * n
    P[o:o + 3, :o + 3] = 0.0
    P[:o + 3, o:o + 3] = 0.0
    for a in range(3):
        X[o + a] = m[a]
        for b in range(3):
            P[o + a, o + b] = S[a, b]


@nb.njit(cache=True)
def _drop(X, P, lid, n, s):
    """Remove landmark slot s (its marginal) by moving the last one into its place."""
    l = n - 1
    if s != l:
        o, e = B + 3 * s, B + 3 * l
        D = B + 3 * n
        for a in range(3):
            X[o + a] = X[e + a]
        for a in range(3):
            for i in range(D):
                P[o + a, i] = P[e + a, i]
        for a in range(3):
            for i in range(D):
                P[i, o + a] = P[i, e + a]
        lid[s] = lid[l]
    lid[l] = -1


@nb.njit(cache=True)
def _move(X, P, n, H, dx, dy, d, a, qv, qp):
    """Motion for H hypotheses: x += u + v d, v *= a."""
    for h in range(H):
        D = B + 3 * n[h]
        Xh, Ph = X[h], P[h]
        for k in range(2):
            Xh[k] += (dx if k == 0 else dy) + Xh[2 + k] * d
            for i in range(D):
                Ph[k, i] += d * Ph[2 + k, i]
                Ph[2 + k, i] *= a
        for k in range(2):
            for i in range(D):
                Ph[i, k] += d * Ph[i, 2 + k]
                Ph[i, 2 + k] *= a
            Ph[k, k] += qp
            Ph[2 + k, 2 + k] += qv
            Xh[2 + k] *= a


@nb.njit(cache=True)
def _children(X, P, lid, n, H, near, nm, SM, pts, K, si, ss, mid, lam_new, e_false, out_h, out_c, out_l, reach, settled):
    """Score one piece in every hypothesis. A child is (parent, choice): choice >= 0 a landmark slot,
    -1 a false rim, -2 a new crater, <= -10 mapped crater -(choice + 10) not yet held."""
    k = 0
    rm = math.hypot(mid[0], mid[1])
    q_new = np.array([mid[0] * (1 + NEW_R[0] / rm), mid[1] * (1 + NEW_R[0] / rm), NEW_R[0]])
    M_new = np.diag(np.array([NEW_W ** 2, NEW_W ** 2, NEW_R[1] ** 2]))
    ln, _, _, _, _ = _fit(q_new, M_new, pts, K, si, ss, settled)
    ln += math.log(lam_new * 2 * math.pi * NEW_W ** 2)
    M = np.zeros((3, 3))
    for h in range(H):
        out_h[k], out_c[k], out_l[k] = h, -1, ln + math.log(e_false)
        k += 1
        out_h[k], out_c[k], out_l[k] = h, -2, ln
        k += 1
        for s in range(n[h]):
            q, Mr = _rel(X[h], P[h], s)
            if math.hypot(q[0], q[1]) > reach:
                continue
            sd = math.sqrt(max(Mr[0, 0], Mr[1, 1]))
            if abs(math.hypot(mid[0] - q[0], mid[1] - q[1]) - q[2]) > 4 * sd + 3.0:
                continue
            ll, _, _, _, front = _fit(q, Mr, pts, K, si, ss, settled)
            if front and ll > ln - 8.0 and k < len(out_h):
                out_h[k], out_c[k], out_l[k] = h, s, ll
                k += 1
        for c in range(len(near)):
            held = False
            for s in range(n[h]):
                if lid[h, s] == near[c]:
                    held = True
                    break
            if held:
                continue
            q = np.array([nm[c, 0] - X[h, 0], nm[c, 1] - X[h, 1], nm[c, 2]])
            for a in range(3):
                for b in range(3):
                    M[a, b] = SM[a, b] + (P[h, a, b] if a < 2 and b < 2 else 0.0)
            sd = math.sqrt(max(M[0, 0], M[1, 1]))
            if abs(math.hypot(mid[0] - q[0], mid[1] - q[1]) - q[2]) > 4 * sd + 3.0:
                continue
            ll, _, _, _, front = _fit(q, M, pts, K, si, ss, settled)
            if front and ll > ln - 8.0 and k < len(out_h):
                out_h[k], out_c[k], out_l[k] = h, -10 - near[c], ll
                k += 1
    return k


@nb.njit(cache=True)
def _r95(X, P, w, H, m, u, v):
    """95th-percentile distance from m of the mixture, on fixed standard-normal draws (u, v)."""
    N = len(u)
    r = np.zeros(H * N)
    g = np.zeros(H * N)
    for h in range(H):
        a = math.sqrt(max(P[h, 0, 0], 1e-12))
        b = P[h, 0, 1] / a
        c = math.sqrt(max(P[h, 1, 1] - b * b, 1e-12))
        for i in range(N):
            r[h * N + i] = math.hypot(X[h, 0] + a * u[i] - m[0], X[h, 1] + b * u[i] + c * v[i] - m[1])
            g[h * N + i] = w[h] / N
    o = np.argsort(r)
    t = 0.0
    for i in o:
        t += g[i]
        if t >= 0.95:
            return r[i]
    return r[o[-1]]


class JointFilter:
    """The belief behind CameraNav when fix_scoring is "all_craters"; stands where ParticleFilter does."""

    def __init__(self, drift_frac, pos_sigma, rad_sigma, cm):
        self.cm, self.drift = cm, drift_frac
        self.H, self.L = cm.joint_hypotheses, cm.joint_landmarks
        self.prior_P = np.diag([pos_sigma ** 2, pos_sigma ** 2, rad_sigma ** 2])
        self.px_rad = math.radians(Settings().hfov_deg) / cm.render_width_px     # radians per image column
        D = B + 3 * self.L
        self.X, self.P = np.zeros((self.H, D)), np.zeros((self.H, D, D))
        self.lid, self.n = np.full((self.H, self.L), -1), np.zeros(self.H, np.int64)
        self.w, self.h = np.ones(1), 1
        g = np.random.default_rng(0).normal(size=(2, 100))
        self._u, self._v = g[0], g[1]
        self._est = None

    def set_map(self, crater_map):
        self.map = np.asarray(crater_map, float).reshape(-1, 3)
        self.mu0 = self.map * [1.0, 1.0, 0.5]

    def start(self, mean, sigma):
        self.X[0], self.P[0], self.lid[0], self.n[0] = 0.0, 0.0, -1, 0
        self.X[0, :2] = mean
        self.P[0, [0, 1, 2, 3], [0, 1, 2, 3]] = [sigma ** 2, sigma ** 2, self.drift ** 2, self.drift ** 2]
        self.w, self.h, self._est = np.ones(1), 1, None
        self._uid, self._looks, self._kept, self._left = 0, {}, {}, set()

    def move(self, dx, dy):
        d = math.hypot(dx, dy)
        mem = self.cm.joint_slip_memory_m
        a = math.exp(-d / mem)
        _move(self.X, self.P, self.n, self.h, float(dx), float(dy), d, a, (1 - a * a) * self.drift ** 2, self.drift * d)
        self._est = None

    def _estimate(self):
        if self._est is None:
            m = self.w @ self.X[:self.h, :2]
            self._est = m, float(_r95(self.X, self.P, self.w, self.h, m, self._u, self._v))
        return self._est

    def mean(self):
        return self._estimate()[0].copy()

    def r95(self):
        return self._estimate()[1]

    def pieces(self, rover_xy, comp):
        """Each contour within joint_piece_max_m as up to NPT points along its bearings (medians of equal-count
        bins), with its median range and the odds that it is a real crater rim; the unlikely ones left out."""
        out = []
        rg = np.hypot(rover_xy[:, 0], rover_xy[:, 1])
        be = np.arctan2(rover_xy[:, 1], rover_xy[:, 0])
        for c in np.unique(comp):
            q = np.flatnonzero(comp == c)
            r_med, n = float(np.median(rg[q])), len(q)
            if r_med > self.cm.joint_piece_max_m:
                continue
            span = float(be[q].max() - be[q].min())
            fill = min(n / max(span / self.px_rad, 1.0), 1.0)
            x = (1.0, r_med, math.log(n), fill, math.log(max(span * r_med, 0.05)))
            odds = 1.0 / (1.0 + math.exp(-float(np.dot(self.cm.joint_odds, x))))
            if odds < self.cm.joint_min_odds:
                continue
            q = q[np.argsort(be[q])]
            K = max(min(NPT, n // self.cm.sgbm_block), 1)
            pts = np.zeros((NPT, 2))
            for a, part in enumerate(np.array_split(q, K)):
                r, t = np.median(rg[part]), np.median(be[part])
                pts[a] = r * math.cos(t), r * math.sin(t)
            out.append((pts, K, r_med, odds, float(np.interp(r_med, *zip(*self.cm.joint_point_rms_m))),
                        float(np.interp(r_med, *zip(*self.cm.joint_piece_rms_m))), self.cm.joint_piece_max_m))
        return out

    def lidar_pieces(self, rover_xy, comp, feats):
        """As pieces(), for the rim pieces of a lidar scan (sim/camera/lidar_rims.py), with the lidar's own odds,
        bias and errors."""
        cm, out = self.cm, []
        for c, f in enumerate(feats):
            r_med = float(f[0])
            odds = 1.0 / (1.0 + math.exp(-float(np.dot(cm.lidar_odds, (1.0, *f)))))
            if odds < cm.lidar_min_odds:
                continue
            q = np.flatnonzero(comp == c)
            be = np.arctan2(rover_xy[q, 1], rover_xy[q, 0])
            rg = np.hypot(rover_xy[q, 0], rover_xy[q, 1]) + float(np.interp(r_med, *zip(*cm.lidar_bias_m)))
            o = np.argsort(be)
            pts = np.zeros((NPT, 2))
            for a, part in enumerate(np.array_split(o, NPT)):
                r, t = np.median(rg[part]), np.median(be[part])
                pts[a] = r * math.cos(t), r * math.sin(t)
            out.append((pts, NPT, r_med, odds, float(np.interp(r_med, *zip(*cm.lidar_point_rms_m))),
                        float(np.interp(r_med, *zip(*cm.lidar_piece_rms_m))), cm.lidar_piece_max_m))
        return out

    def _make_room(self, X, P, lid, n):
        """Forget the held crater furthest from the Scout when all joint_landmarks places are taken."""
        while n >= self.L:
            o = B + 3 * np.arange(n)
            s = int(np.argmax(np.hypot(X[o] - X[0], X[o + 1] - X[1])))
            if lid[s] <= -2:
                self._left.add(int(lid[s]))
            _drop(X, P, lid, n, s)
            n -= 1
        return n

    def _keep(self):
        """Note where the heaviest hypothesis puts each crater the map lacks, and the weight of all that hold it."""
        h = int(np.argmax(self.w))
        for s in range(self.n[h]):
            u = int(self.lid[h, s])
            if u <= -2:
                o = B + 3 * s
                P = self.P[h]
                held = float(self.w @ np.any(self.lid[:self.h] == u, axis=1))
                self._kept[u] = (*self.X[h, o:o + 3], P[o:o + 2, o:o + 2].copy(), float(P[o + 2, o + 2]), held)

    def unmapped(self) -> list:
        """The craters the map lacks that this drive has placed: every one the heaviest hypothesis still holds, and
        every one forgotten for room while hypotheses of more than half the weight held it. Position (believed
        world frame), diameter, their 1-sigma errors (position: the widest axis) and the rim pieces matched."""
        self._keep()
        h = int(np.argmax(self.w))
        now = {int(u) for u in self.lid[h, :self.n[h]]}
        out = []
        for u, (x, y, r, C, vr, held) in self._kept.items():
            if held > 0.5 and (u in now or u in self._left):
                out.append(dict(x=float(x), y=float(y), d=2 * float(r), sigma_xy=math.sqrt(max(np.linalg.eigvalsh(C)[-1], 0.0)),
                                sigma_d=2 * math.sqrt(max(vr, 0.0)), looks=float(self._looks.get(u, 0.0))))
        return out

    def update_all(self, rover_xy, comp, heading) -> dict:
        return self.update_pieces(self.pieces(rover_xy, comp), heading)

    def update_pieces(self, pieces, heading) -> dict:
        cm = self.cm
        c, s = math.cos(heading), math.sin(heading)
        rot = np.array([[c, s], [-s, c]])
        n_piece = 0
        matched = {}
        for pts, K, r, odds, si, ss, r_max in pieces:
            reach = r_max + 12.0
            self._uid += 1                  # names the crater this piece may add, the same in every hypothesis
            w = pts @ rot
            mid = w[K // 2]
            m, r95 = self._estimate()
            dist = np.hypot(self.map[:, 0] - m[0], self.map[:, 1] - m[1])
            near = np.flatnonzero(dist < reach + 1.5 * r95 + 5.0)
            # craters the map lacks per m2, from the density of those it holds round here
            lam = max(np.count_nonzero(dist < 200.0), 1) / (math.pi * 200.0 ** 2)
            lam_new = lam * (1.0 / cm.joint_mapped_share - 1.0)
            e_false = (1.0 - odds) / odds / (1.0 - cm.joint_mapped_share)
            cap = self.h * (len(near) + self.L + 2)
            oh, oc, ol = np.zeros(cap, np.int64), np.zeros(cap, np.int64), np.zeros(cap)
            k = _children(self.X, self.P, self.lid, self.n, self.h, near, self.mu0[near], self.prior_P, w, K, si, ss,
                          mid, lam_new, max(e_false, 1e-9), oh, oc, ol, reach, bool(cm.joint_fit_settled))
            lw = np.log(self.w[oh[:k]]) + ol[:k]
            lw -= lw.max()
            order = np.argsort(-lw)
            order = order[lw[order] > math.log(cm.joint_prune)][:3 * self.H]
            kids, xy = [], []
            for i in order:
                h, ch = oh[i], oc[i]
                X, P, lid, n = self.X[h].copy(), None, None, self.n[h]
                if ch != -1 or not any(q[4] == h for q in kids):
                    P, lid = self.P[h].copy(), self.lid[h].copy()
                if P is None:
                    P, lid = self.P[h].copy(), self.lid[h].copy()
                if ch != -1:
                    if ch < 0:
                        n = self._make_room(X, P, lid, n)
                        if ch == -2:
                            f = 1 + NEW_R[0] / r
                            _add(X, P, n, np.array([X[0] + mid[0] * f, X[1] + mid[1] * f, NEW_R[0]]),
                                 np.diag([NEW_W ** 2, NEW_W ** 2, NEW_R[1] ** 2]))
                            # the guess is made from the Scout's own position, so it shares its error
                            o = B + 3 * n
                            D = o + 3
                            P[o:o + 2, :o] = P[:2, :o]
                            P[:o, o:o + 2] = P[:o, :2]
                            P[o:o + 2, o:o + 2] += P[:2, :2]
                        else:
                            _add(X, P, n, self.mu0[-10 - ch], self.prior_P)
                        lid[n] = -10 - ch if ch <= -10 else -1 - self._uid
                        ch = n
                        n += 1
                    q, M = _rel(X, P, ch)
                    _, _, W, g, _ = _fit(q, M, w, K, si, ss, bool(cm.joint_fit_settled))
                    _apply(X, P, n, ch, W, g)
                    # what the piece was matched to; for merging, all craters the map lacks count as one kind
                    who = int(lid[ch])
                    mk = max(who, -2)
                else:
                    who = mk = -1
                # merge into a heavier hypothesis that holds the same belief
                dup = False
                for q in kids:
                    dP = abs(q[1][0, 0] - P[0, 0]) + abs(q[1][1, 1] - P[1, 1])
                    if (np.hypot(*(q[0][:2] - X[:2])) < cm.joint_merge_m and dP < 0.2 * (P[0, 0] + P[1, 1]) + 0.01
                            and (q[6] == mk or not cm.joint_merge_any)):
                        q[5] += math.exp(lw[i])
                        dup = True
                        break
                if not dup:
                    kids.append([X, P, lid, n, h, math.exp(lw[i]), mk, who])
                    if len(kids) >= self.H:
                        break
            self.h = len(kids)
            wt = np.array([q[5] for q in kids])
            self.w = wt / wt.sum()
            for i, q in enumerate(kids):
                self.X[i], self.P[i], self.lid[i], self.n[i] = q[0], q[1], q[2], q[3]
                if q[6] >= 0:
                    matched[q[6]] = matched.get(q[6], 0.0) + self.w[i]
                elif q[7] <= -2:
                    self._looks[q[7]] = self._looks.get(q[7], 0.0) + self.w[i]
            self._est = None
            n_piece += 1
        if n_piece:
            self._keep()
        return dict(pieces=n_piece, hypotheses=self.h, matched=sorted(k for k, v in matched.items() if v > 0.5))
