"""How often a detected rim point lies on a true crater rim, by its range from the Scout.

Over every cached frame of the four sorties: the share of rim points (150 a
frame) within 1.5 m of a true crater's front rim, mapped or not. Harness
only: it reads the true position and the true craters.

  python bench/recovery/rim_reliability.py
"""
import numpy as np
from replay import F, RUNS, cached, world
from sim.camera.pf import arc_distance, front_arcs
from sim.ground import Ground

BINS = [0, 6, 8, 9, 10, 11, 12, 14, 17, 20]

if __name__ == "__main__":
    tot = np.zeros((2, len(BINS) - 1))
    nf = 0
    for name in RUNS:
        fr, pts, *_ = cached(name)
        C = Ground.load(f"dev-s89_134e-w0000{name[8]}-c" + name.split("-c")[1].split("-")[0]).craters
        nf += len(fr)
        for f, p in zip(fr, pts):
            c = f[1:3]
            X = C[np.hypot(*(C[:, :2] - c).T) < 40]
            if not len(p) or not len(X):
                continue
            q = p[np.random.default_rng(0).choice(len(p), min(len(p), 150), replace=False)]
            d, _ = arc_distance(world(q, f[F["h"]]) + c, front_arcs(X, f[F["h"]]))
            b = np.digitize(np.hypot(q[:, 0], q[:, 1]), BINS) - 1
            ok = (b >= 0) & (b < len(BINS) - 1)
            tot[0] += np.bincount(b[ok], minlength=len(BINS) - 1)
            tot[1] += np.bincount(b[ok & (d < 1.5)], minlength=len(BINS) - 1)
    print(f"{nf} frames")
    for a, z, n, k in zip(BINS[:-1], BINS[1:], *tot):
        print(f"  {a:2d}-{z:2d} m: {k / n:.0%} on a true rim ({n / nf:.1f} points a frame)")
