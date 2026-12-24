"""How often is a rim piece in a lidar scan a real crater rim, and how well does it place it?

Scans every 10 m along sorties already driven, from the true pose. A piece is real when the median
distance of its marks to the nearest true crater's rim circle is under 1.5 m, as in rim_pieces.py. The
odds (a logistic model of what the Scout measures) and the errors are fitted on world seed 1 and checked on seeds 2
and 3. Also: how often a true crater near the Scout is found, by its near rim's range.

  python bench/camera/lidar_pieces.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dataclasses import replace

from rim_pieces import fit
from sim import record
from sim.camera.lidar_rims import LidarRims
from sim.ground import Ground
from sim.settings import CameraModel, Settings
from sim.terrain_display import build_for_ground


def run(name, s, cm, step=10.0, seed=0):
    r = record.load(name)
    g = Ground.load(r["ground"])
    L = LidarRims(g, build_for_ground(g.path), s, cm)
    P = r["poses"]["S1-01"].astype(float)
    k = np.unique(np.searchsorted(P[:, 9], np.arange(5.0, P[-1, 9], step)))
    rng = np.random.default_rng(seed)
    T = g.craters
    pcs, seen = [], []
    for i in k[k < len(P)]:
        x, y, h = P[i, 1], P[i, 2], P[i, 5]
        near = T[np.hypot(T[:, 0] - x, T[:, 1] - y) < 45]
        pts, comp, F = L.detect((x, y, h), rng)
        hit = np.zeros(len(near), bool)
        if len(pts) and len(near):
            c, q = np.cos(h), np.sin(h)
            W = pts @ np.array([[c, q], [-q, c]]) + [x, y]
            for m in range(len(F)):
                w = W[comp == m]
                D = np.hypot(w[:, None, 0] - near[None, :, 0], w[:, None, 1] - near[None, :, 1]) - near[None, :, 2] / 2
                j = np.median(np.abs(D), 0).argmin()
                pcs.append((*F[m], np.median(np.abs(D[:, j])), np.median(D[:, j]), np.std(D[:, j])))
                hit[j] |= np.median(np.abs(D[:, j])) < 1.5
        for j, t in enumerate(near):
            d = np.hypot(t[0] - x, t[1] - y)
            b = abs((np.arctan2(t[1] - y, t[0] - x) - h + np.pi) % (2 * np.pi) - np.pi)
            if d > t[2] / 2 and b < np.radians(s.lidar_nav_hfov_deg / 2 - 5):
                seen.append((d - t[2] / 2, t[2], hit[j]))
    return np.array(pcs).reshape(-1, 8), np.array(seen)


if __name__ == "__main__":
    s, cm = Settings(), CameraModel()
    if len(sys.argv) > 1:               # python bench/camera/lidar_pieces.py ROCKS: the fitted odds on ground with rocks
        s = replace(s, lidar_nav_rocks=float(sys.argv[1]))
    R = {}
    for w in (1, 2, 3):
        a = [run(f"paper6-all-w{w}-c{c}-d1-n1-f108-on-r0", s, cm) for c in (336, 1540)]
        R[w] = np.concatenate([q[0] for q in a]), np.concatenate([q[1] for q in a])
    tr = R[1][0]
    w = np.array(cm.lidar_odds) if s.lidar_nav_rocks else fit(tr[:, :5], tr[:, 5] < 1.5)
    print("weights (1, range, ln marks, fill, ln width, ln jump):", np.round(w, 2).tolist())
    for k, (S, V) in R.items():
        q = 1 / (1 + np.exp(-np.column_stack([np.ones(len(S)), S[:, :5]]) @ w))
        t = S[:, 5] < 1.5
        print(f"field {k}: {len(S)} pieces, {t.mean():.2f} real;", " ".join(
            f"{lo}-{hi}: {t[(q >= lo) & (q < hi)].mean():.2f} ({((q >= lo) & (q < hi)).sum()})"
            for lo, hi in [(0, .2), (.2, .5), (.5, .8), (.8, .95), (.95, 1.01)] if ((q >= lo) & (q < hi)).any()))
        for a, b in ((0, 6), (6, 9), (9, 12), (12, 16), (16, 20)):
            m = t & (S[:, 0] >= a) & (S[:, 0] < b) & (q > .8)
            v = V[(V[:, 0] >= a) & (V[:, 0] < b)]
            if m.sum() > 3:
                print(f"   {a}-{b} m: offset mean {S[m, 6].mean():+.2f} sd {S[m, 6].std():.2f}, scatter {np.median(S[m, 7]):.2f} m, n {m.sum()}; "
                      f"craters found in one scan {v[:, 2].mean():.2f}, of 10 m and up {v[v[:, 1] >= 10, 2].mean():.2f}")
