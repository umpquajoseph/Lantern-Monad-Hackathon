"""Crater rims in a lidar scan.

The forward lidar that keeps the Scout off hazards (sim/lidar.py) scans the
ground round it, in the dark and without the lamp. A crater's near rim hides
the ground behind it, so along one bearing the range jumps from the rim to
the far wall: the cue ShadowNav takes from stereo (A24 sec. III-D, the
leading edge) and that JPL's lidar detector scores as the part of a crater
that "should see no LIDAR returns due to occlusions" (Matthies 2022, arXiv
2203.10073, sec. V).

Scan. One beam per ring and bearing, Settings.lidar_nav_res_deg apart in
both, from Settings.lidar_nav_height_m up the mast, the ring fan tilted with
the Scout's body. Each bearing's profile of the true ground (the 1 m grid,
Catmull-Rom, plus the camera texture's relief, sim/terrain_display.py) is
walked outward, and a beam lands on the first ground at or above its angle,
so hidden ground gives no return. Range noise is Gaussian,
Settings.lidar_nav_noise_m.

Detection. On level ground neighbouring rings land a known distance apart.
Where the next return is more than Settings.lidar_nav_jump_m beyond that,
the near return is marked. Marks on neighbouring bearings at like range make
one rim piece. How far a piece can be trusted is CameraModel's
lidar_odds and lidar_*_rms_m, fitted by bench/camera/lidar_pieces.py.
"""
from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path

import numba as nb
import numpy as np

from sim.settings import CameraModel, DisplayParams, Settings
from sim.terrain_display import build_rocks


@nb.njit(cache=True)
def _cr(Z, fx, fy):
    """Catmull-Rom height at fractional grid indices (column fx, row fy)."""
    h, w = Z.shape
    j, i = int(math.floor(fx)), int(math.floor(fy))
    tx, ty = fx - j, fy - i
    out = 0.0
    wx = (0.5 * (-tx ** 3 + 2 * tx ** 2 - tx), 0.5 * (3 * tx ** 3 - 5 * tx ** 2 + 2),
          0.5 * (-3 * tx ** 3 + 4 * tx ** 2 + tx), 0.5 * (tx ** 3 - tx ** 2))
    wy = (0.5 * (-ty ** 3 + 2 * ty ** 2 - ty), 0.5 * (3 * ty ** 3 - 5 * ty ** 2 + 2),
          0.5 * (-3 * ty ** 3 + 4 * ty ** 2 + ty), 0.5 * (ty ** 3 - ty ** 2))
    for a in range(4):
        ii = min(max(i - 1 + a, 0), h - 1)
        r = 0.0
        for b in range(4):
            r += wx[b] * Z[ii, min(max(j - 1 + b, 0), w - 1)]
        out += wy[a] * r
    return out


@nb.njit(cache=True)
def _tile(T, u, v):
    n = T.shape[0]
    fu, fv = math.floor(u), math.floor(v)
    j, i = int(fu) % n, int(fv) % n
    a, b = u - fu, v - fv
    j1, i1 = (j + 1) % n, (i + 1) % n
    return (1 - b) * ((1 - a) * T[i, j] + a * T[i, j1]) + b * ((1 - a) * T[i1, j] + a * T[i1, j1])


@nb.njit(cache=True, parallel=True)
def _scan(Z, x0, y0, cell, T, texel, tk, x, y, zs, bear, tilt_x, tilt_y, el, rmax, ds, rk):
    """Horizontal range and height of each beam's return, (bearings, rings), NaN without one.
    tilt_x, tilt_y: the ground plane's gradient under the Scout, which tilts the ring fan. rk: rocks (N, 4) as
    x, y, radius, height above ground, each a dome."""
    nb_, ne = len(bear), len(el)
    G = np.full((nb_, ne), np.nan)
    H = np.full((nb_, ne), np.nan)
    ns = int(rmax / ds)
    for k in nb.prange(nb_):
        c, s = math.cos(bear[k]), math.sin(bear[k])
        off = math.atan(tilt_x * c + tilt_y * s)
        e = 0
        top, tprev = -1e9, -1e9
        hit = []                        # rocks this bearing crosses: distance along it, offset from it, rock
        for a in range(len(rk)):
            dx, dy = rk[a, 0] - x, rk[a, 1] - y
            u, v = dx * c + dy * s, dy * c - dx * s
            if u > 0.0 and abs(v) < rk[a, 2]:
                hit.append((u, v, a))
        for m in range(1, ns + 1):
            r = 0.3 + m * ds
            px, py = x + r * c, y + r * s
            z = _cr(Z, (px - x0) / cell, (py - y0) / cell) + tk * _tile(T, px / texel, py / texel)
            for u, v, a in hit:
                q2 = ((r - u) ** 2 + v * v) / rk[a, 2] ** 2
                if q2 < 1.0:
                    z += rk[a, 3] * math.sqrt(1.0 - q2)
            t = (z - zs) / r
            if t > top:
                while e < ne:
                    q = math.tan(el[e] + off)
                    if q > t:
                        break
                    if m > 1:           # the beam lands between the last ground seen and this one, on this rise
                        f = (q - tprev) / (t - tprev) if t > tprev and q > tprev else 0.0
                        G[k, e] = r - ds + f * ds
                        H[k, e] = zs + q * G[k, e]
                    e += 1
                top = t
                if e >= ne:
                    break
            tprev = t
    return G, H


@nb.njit(cache=True)
def _marks(G, H, el, off, h, jump):
    """(bearing, ring, near range, near height, jump beyond level ground, far height) of each leading edge."""
    out = []
    for k in range(G.shape[0]):
        p = -1
        for e in range(G.shape[1]):
            if not math.isfinite(G[k, e]):
                continue
            if p >= 0:
                # what neighbouring beams would span on a level plane through the near return
                drop = math.tan(el[p] + off[k])
                nxt = math.tan(el[e] + off[k])
                lev = G[k, p] * (drop / nxt - 1.0) if nxt < -1e-3 else 1e9
                x = G[k, e] - G[k, p] - lev
                if x > jump:
                    out.append((k, p, G[k, p] + 0.5 * min(max(lev, 0.0), 1.5), H[k, p], x, H[k, e]))
            p = e
    return out


class LidarRims:
    """Scans one ground and finds rim pieces in the level rover frame."""

    def __init__(self, ground, display_dir, s: Settings, cm: CameraModel):
        self.g, self.s, self.cm = ground, s, cm
        d = Path(display_dir)
        dp = DisplayParams(**json.loads((d / "display.json").read_text())["params"])
        self.T = np.load(d / "detail_height.npy").astype(np.float64)
        self.texel = dp.tile_period_m / self.T.shape[0]
        self.tk = dp.strength * cm.texture_gain
        res = math.radians(s.lidar_nav_res_deg)
        lo = math.radians(-s.lidar_nav_down_deg - s.lidar_nav_vfov_deg / 2)
        self.el = np.arange(lo, lo + math.radians(s.lidar_nav_vfov_deg), res)
        n = int(round(math.radians(s.lidar_nav_hfov_deg) / res))
        self.az = (np.arange(n) - (n - 1) / 2) * res
        self.res = res
        self.Z = ground.height.astype(np.float64)
        self.rocks = np.zeros((0, 4))
        if s.lidar_nav_rocks > 0:
            p = DisplayParams()
            p = replace(p, rock_n_ge10cm_per_m2=p.rock_n_ge10cm_per_m2 * s.lidar_nav_rocks,
                        rim_rocks_per_m_diam=p.rim_rocks_per_m_diam * s.lidar_nav_rocks)
            k = build_rocks(ground.craters, ground.x0, ground.y0, self.Z.shape[0] * ground.cell, p, np.random.default_rng(p.seed))
            self.rocks = np.column_stack([k[:, 0], k[:, 1], (k[:, 2] + k[:, 3]) / 4, k[:, 4] * (1 - p.rock_sink_frac)]).astype(float)

    def scan(self, pose_true, rng):
        x, y, h = (float(v) for v in pose_true)
        i, j = self.g.ij(x, y)
        gx, gy = float(self.g.gx[i, j]), float(self.g.gy[i, j])
        zs = float(self.g.z(x, y)) + self.s.lidar_nav_height_m
        R = self.rocks
        R = R[(np.abs(R[:, 0] - x) < self.s.lidar_nav_range_m) & (np.abs(R[:, 1] - y) < self.s.lidar_nav_range_m)]
        G, H = _scan(self.Z, self.g.x0, self.g.y0, self.g.cell, self.T, self.texel, self.tk, x, y, zs, self.az + h, gx, gy,
                     self.el, self.s.lidar_nav_range_m, 0.1, R)
        if rng is not None:
            G = G + rng.normal(0.0, self.s.lidar_nav_noise_m, G.shape)
        off = np.arctan(gx * np.cos(self.az + h) + gy * np.sin(self.az + h))
        return G, H - zs, off

    def detect(self, pose_true, rng):
        """(points (N, 2) in the rover frame, piece index (N,), features of each piece (M, 5)): median range,
        ln marks, marks per bearing spanned, ln width, ln median jump."""
        G, H, off = self.scan(pose_true, rng)
        M = np.array(_marks(G, H, self.el, off, self.s.lidar_nav_height_m, self.s.lidar_nav_jump_m)).reshape(-1, 6)
        M = M[M[:, 2] <= self.cm.lidar_piece_max_m]
        if not len(M):
            return np.zeros((0, 2)), np.zeros(0, int), np.zeros((0, 5))
        M = M[np.lexsort((M[:, 2], M[:, 0]))]
        lab, ends = np.full(len(M), -1), []        # ends: (label, bearing, range) of each open piece's last mark
        n = 0
        for a in range(len(M)):
            k, r = M[a, 0], M[a, 2]
            if a and k != M[a - 1, 0]:
                ends = [q for q in ends if k - q[1] <= self.cm.lidar_link_beams]
            best = None
            for q in ends:
                if 0 < k - q[1] <= self.cm.lidar_link_beams and abs(r - q[2]) <= self.cm.lidar_link_m:
                    if best is None or abs(r - q[2]) < abs(r - best[2]):
                        best = q
            if best is None:
                ends.append([n, k, r])
                lab[a] = n
                n += 1
            else:
                lab[a] = best[0]
                best[1], best[2] = k, r
        keep, feats, m = np.zeros(len(M), bool), [], 0
        out = lab.copy()
        for c in range(n):
            q = lab == c
            if q.sum() < self.cm.lidar_min_marks:
                continue
            span = (M[q, 0].max() - M[q, 0].min() + 1)
            r = float(np.median(M[q, 2]))
            feats.append((r, math.log(q.sum()), q.sum() / span, math.log(span * self.res * r), math.log(np.median(M[q, 4]))))
            keep |= q
            out[q] = m
            m += 1
        a = self.az[M[keep, 0].astype(int)]
        return np.column_stack([M[keep, 2] * np.cos(a), M[keep, 2] * np.sin(a)]), out[keep], np.array(feats).reshape(-1, 5)
