"""What a stretch of images says about position, with no filter: the summed image score over a grid of
offsets from the true path, per window of driving. Also what the near rim points truly are.

  python bench/recovery/peaks.py [name=value ...]      CameraModel fields
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

from replay import F, MAP_SIGMA, RUNS, cached, world  # noqa: I001  (sets the thread limits first)
import numpy as np
from sim.camera.pf import arc_distance, front_arcs
from sim.camera.relocate import Relocator
from sim.ground import Ground
from sim.settings import CameraModel

g = np.arange(-30, 30.1, 1.5)
GX, GY = np.meshgrid(g, g)
G = np.column_stack([GX.ravel(), GY.ravel()])


def one(name, kv):
    cm = replace(CameraModel(), **{k: type(getattr(CameraModel(), k))(float(v)) for k, v in kv.items()})
    fr, pts, M, T, _ = cached(name)
    C = Ground.load("dev-s89_134e-w0000" + name[8] + "-c" + name.split("-c")[1].split("-")[0]).craters
    rel = Relocator(cm, 0.02, MAP_SIGMA, np.random.default_rng(0))
    rel.start((0, 0), 1.0, M)
    out = [name[7:15]]
    cls = []
    S = []
    for f, p in zip(fr, pts):
        L = rel.log_likelihood(p[:, :2].astype(float), p[:, 2], f[F["h"]], f[1:3] + G)
        S.append(L if L is not None and np.ptp(L) > 1e-9 else None)
        p = p[np.hypot(p[:, 0], p[:, 1]) <= cm.reloc_range_m]
        if len(p) < cm.sight_min_px:
            continue
        p = p[np.linspace(0, len(p) - 1, min(len(p), cm.reloc_points)).astype(int)]
        w = world(p, f[F["h"]])
        c = f[1:3]

        def fr_(X):
            X = X[np.hypot(*(X[:, :2] - c).T) < 45]
            return arc_distance(w + c, front_arcs(X, f[F["h"]]))[0] if len(X) else np.full(len(w), 1e9)
        dm = fr_(M)
        ds = fr_(C[C[:, 2] >= 7.5])
        da = fr_(C)
        cls.append([np.mean(dm < 2.5), np.mean((dm >= 2.5) & (ds < 1.5)), np.mean((dm >= 2.5) & (ds >= 1.5) & (da < 1.5)),
                    np.mean((dm >= 2.5) & (da >= 1.5))])
    cls = np.array(cls)
    out.append(f"  {len(cls)} of {len(fr)} images have near rims; points on a mapped rim {cls[:, 0].mean():.0%}, unmapped crater 7.5 m+ "
               f"{cls[:, 1].mean():.0%}, smaller crater {cls[:, 2].mean():.0%}, no crater {cls[:, 3].mean():.0%}")
    for win in (100, 300):
        r, gap, n = [], [], []
        for a in np.arange(0, fr[-1, 0] - win, win):
            q = [s for s, o in zip(S, fr[:, 0]) if s is not None and a <= o < a + win]
            n.append(len(q))
            if len(q) < 2:
                continue
            t = sum(q)
            k = int(t.argmax())
            r.append(np.hypot(*G[k]))
            gap.append(t[k] - t[len(G) // 2])
        r = np.array(r)
        out.append(f"  {win} m windows {len(n)}, with 2+ near images {np.mean(np.array(n) >= 2):.0%}; best offset from the truth: median "
                   f"{np.median(r):.0f} m, within 5 m {np.mean(r <= 5):.0%}, within 8 m {np.mean(r <= 8):.0%}; score gap to truth median {np.median(gap):.1f}")
    return "\n".join(out)


if __name__ == "__main__":
    kv = dict(a.split("=") for a in sys.argv[1:])
    with ProcessPoolExecutor(1) as ex:
        for o in ex.map(one, RUNS, [kv] * 4):
            print(o, flush=True)
