"""How likely a rim piece is a true crater rim, from its shape and range alone.

Each connected rim piece of every cached frame gives three features: its
median range, its width across the view, and its scatter in range about a
quadratic in bearing. A logistic fit gives the chance that the piece lies on
a true crater's front rim (median distance under 1.5 m; harness only: true
position, true craters). Fitted on world seed 1, checked on world seed 2.

  python bench/recovery/piece_reliability.py
"""
import numpy as np
from replay import F, RUNS, cached, world
from sim.camera.pf import arc_distance, front_arcs
from sim.camera.relocate import piece_features
from sim.ground import Ground


def pieces(name):
    fr, pts, M, *_ = cached(name)
    C = Ground.load(f"dev-s89_134e-w0000{name[8]}-c" + name.split("-c")[1].split("-")[0]).craters
    X, y, mapped = [], [], []
    for f, p in zip(fr, pts):
        near = C[np.hypot(*(C[:, :2] - f[1:3]).T) < 45]
        for k in np.unique(p[:, 2]):
            q = p[p[:, 2] == k]
            if len(q) < 10 or not len(near):
                continue
            X.append(piece_features(q[:, :2]))
            q = q[np.linspace(0, len(q) - 1, min(len(q), 40)).astype(int)]
            d, _ = arc_distance(world(q, f[F["h"]]) + f[1:3], front_arcs(near, f[F["h"]]))
            y.append(np.median(d) < 1.5)
    return np.array(X), np.array(y, float)


def design(X):
    r, w, s = X.T
    return np.column_stack([np.ones(len(X)), r, np.log(w), np.log(s)])


if __name__ == "__main__":
    D = {n: pieces(n) for n in RUNS}
    X = np.concatenate([D[n][0] for n in RUNS[:2]])
    y = np.concatenate([D[n][1] for n in RUNS[:2]])
    A, b = design(X), np.zeros(4)
    for _ in range(50):         # Newton steps of the logistic fit
        m = 1 / (1 + np.exp(-A @ b))
        b += np.linalg.solve((A.T * (m * (1 - m))) @ A + 1e-6 * np.eye(4), A.T @ (y - m))
    print("coefficients (1, range m, ln width m, ln scatter m):", np.round(b, 3))
    for tag, ns in (("fitted on seed 1", RUNS[:2]), ("checked on seed 2", RUNS[2:])):
        X = np.concatenate([D[n][0] for n in ns])
        y = np.concatenate([D[n][1] for n in ns])
        m = 1 / (1 + np.exp(-design(X) @ b))
        print(tag, len(y), "pieces,", f"{y.mean():.0%} true;", "; ".join(
            f"said {lo:.1f}-{lo + .2:.1f}: {y[(m >= lo) & (m < lo + .2)].mean():.0%} of {((m >= lo) & (m < lo + .2)).sum()}"
            for lo in (0, .2, .4, .6, .8)))
        for lo, hi in ((0, 10), (10, 13), (13, 16), (16, 20)):
            q = (X[:, 0] >= lo) & (X[:, 0] < hi) & (m > .6)
            print(f"   range {lo}-{hi} m: {((X[:, 0] >= lo) & (X[:, 0] < hi)).sum()} pieces, said over 0.6: {q.sum()}, true {y[q].mean():.0%}")
