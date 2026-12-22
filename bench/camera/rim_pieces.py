"""How often is a detected rim piece a real crater rim? Fits the odds CameraNav's all-crater scoring uses.

Over cached frames (perceive_track.py): each contour with median range within 15 m is a real rim
when the median distance of its marks to the nearest true crater's rim circle is under 1.5 m at the
true pose. A logistic model of that on what the Scout itself can measure (range, number of marks,
marks per image column, width) is fitted on world seed 1 and checked on world seed 2.
Also: the residual of real pieces along the view, for the point and piece errors.

  python bench/camera/rim_pieces.py
"""
import sys

import numpy as np

from track_replay import TRACKS


def pieces(run):
    z = np.load(TRACKS / f"paper5-{run}-d1-n1-f108-on-r0.npz")
    F, idx, comp, p, cr = z["frames"], z["idx"], z["comp"], z["pts"], z["craters"]
    st = np.searchsorted(idx, np.arange(len(F) + 1))
    out = []
    for i in range(len(F)):
        a, b = st[i], st[i + 1]
        if a == b:
            continue
        h = F[i, 3]
        R = np.array([[np.cos(h), np.sin(h)], [-np.sin(h), np.cos(h)]])
        pp, cc = p[a:b], comp[a:b]
        C = cr[np.hypot(cr[:, 0] - F[i, 1], cr[:, 1] - F[i, 2]) < 60]
        for k in np.unique(cc):
            q = pp[cc == k]
            n = len(q)
            rg, be = np.hypot(*q.T), np.arctan2(q[:, 1], q[:, 0])
            r = np.median(rg)
            if r > 15 or n < 10 or not len(C):
                continue
            span = be.max() - be.min()
            W = q[::max(1, n // 40)] @ R + F[i, 1:3]
            D = np.hypot(W[:, None, 0] - C[None, :, 0], W[:, None, 1] - C[None, :, 1]) - C[None, :, 2] / 2
            j = np.median(np.abs(D), 0).argmin()
            out.append((r, np.log(n), min(n / max(span / np.radians(60) * 1280, 1), 1.0), np.log(max(span * r, .05)),
                        np.median(np.abs(D[:, j])), np.median(D[:, j]), np.std(D[:, j])))
    return np.array(out)


def fit(X, y):
    A = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(A.shape[1])
    for _ in range(30):
        q = 1 / (1 + np.exp(-A @ w))
        w += np.linalg.solve((A * (q * (1 - q))[:, None]).T @ A + 1e-6 * np.eye(len(w)), A.T @ (y - q))
    return w


if __name__ == "__main__":
    tr = np.concatenate([pieces(r) for r in ("w1-c336", "w1-c1540", "w1-c106")])
    te = np.concatenate([pieces(r) for r in ("w2-c336", "w2-c1540")])
    w = fit(tr[:, :4], tr[:, 4] < 1.5)
    print("logistic weights (1, range m, ln marks, marks per column, ln width m):", np.round(w, 2))
    for nm, S in (("seed 1", tr), ("seed 2 held out", te)):
        q = 1 / (1 + np.exp(-np.column_stack([np.ones(len(S)), S[:, :4]]) @ w))
        t = S[:, 4] < 1.5
        print(nm, " ".join(f"{lo:.1f}-{hi:.1f}: {t[(q >= lo) & (q < hi)].mean():.2f} ({((q >= lo) & (q < hi)).sum()})"
                           for lo, hi in [(0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, .95), (.95, 1.01)]))
        for a, b in ((0, 8), (8, 10), (10, 12), (12, 15)):
            m = (S[:, 4] < 1.5) & (S[:, 0] >= a) & (S[:, 0] < b) & (q > .8)
            print(f"   real pieces {a}-{b} m: along-view offset mean {S[m, 5].mean():+.2f} sd {S[m, 5].std():.2f} m; "
                  f"scatter within a piece {np.median(S[m, 6]):.2f} m")
