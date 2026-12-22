"""A24's repeated-replay test at the sortie's length and fix spacing, for three map errors.

    python -u bench/maperr/replay7km.py --drift 0.02

bench/camera/a24_replay.py's "loop" (A24 Table 3) with two landmarks about
108 m apart instead of 400 m, driven round until 7 km. The true path is
fixed, so the camera is always aimed at its landmark: the difference from a
sortie is what steering by a wrong belief adds. 30 replays a case; each
replay uses the same drift and map draws at every map error.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "bench" / "camera")]
from a24_replay import RUNS, pick_pair, plan, replay
from sim.camera import CameraNav
from sim.ground import Ground
from sim.settings import CameraModel, Settings, WorldRanges

ap = argparse.ArgumentParser()
ap.add_argument("--ground", default="dev-s89_134e-w00001-c336")
ap.add_argument("--drift", type=float, default=0.02)
ap.add_argument("--errs", type=float, nargs="+", default=[0.0, 0.5, 1.0])
ap.add_argument("--gap", type=float, nargs=2, default=[95.0, 121.0])
ap.add_argument("--length", type=float, default=7000.0)
a = ap.parse_args()

g = Ground.load(a.ground)
nav = CameraNav(g, Settings(), np.random.default_rng(1), CameraModel())
cache, real = {}, CameraNav._perceive


def perceive(pose):
    k = tuple(np.round(pose, 6))
    if k not in cache:
        cache[k] = real(nav, pose)
    return cache[k]


nav._perceive = perceive
ia, ib = pick_pair(g, *a.gap)
truth = g.craters[[ia, ib]].copy()


def length(steps):
    p, L = np.array(steps[0][1]), 0.0
    for st in steps[1:]:
        for q in ([st[1]] if st[0] == "drive" else [x[:2] for x in st[2]]):
            L += float(np.hypot(*(np.asarray(q) - p)))
            p = np.asarray(q)
    return L


one = length(plan(g, ia, ib, "loop", 1))
loops = int(round(a.length / one))
steps = plan(g, ia, ib, "loop", loops)
print(f"landmarks {truth[0, 2]:.1f} and {truth[1, 2]:.1f} m across, {np.hypot(*(truth[0, :2] - truth[1, :2])):.0f} m apart; "
      f"{loops} loops of {one:.0f} m", flush=True)
px = WorldRanges().orbital_dem_px_m
out = []
for e in a.errs:
    t0 = time.perf_counter()
    rows = []
    for k in range(RUNS):
        rng = np.random.default_rng([k, int(a.drift * 1000), 7])
        nav.pf.rng = np.random.default_rng([k, int(a.drift * 1000), 8])
        cmap = truth.copy()
        cmap[:, :2] += rng.normal(0.0, e * px, (2, 2))
        cmap[:, 2] = np.maximum(px, cmap[:, 2] + rng.normal(0.0, e * px, 2))
        fe, r95, sv, dist = replay(nav, steps, cmap, a.drift, rng)
        after = np.array([s[1] for s in sv])
        rows.append(dict(final=fe, dist=dist, after=after.tolist(),
                         first20=(int(np.argmax(after > 20)) / len(after) * dist if (after > 20).any() else None)))
    fe = np.array([r["final"] for r in rows])
    lost = [r["first20"] for r in rows if r["first20"] is not None]
    print(f"drift {a.drift:.0%}, map error {e * px:.0f} m: {rows[0]['dist']:.0f} m, final error median {np.median(fe):.1f}, "
          f"mean {fe.mean():.1f}, max {fe.max():.1f} m; over 20 m at the end {np.mean(fe > 20):.0%}; ever past 20 m after a fix "
          f"{len(lost)} of {len(rows)}; after-fix error median {np.median([r['after'] for r in rows]):.1f} m "
          f"({time.perf_counter() - t0:.0f} s)", flush=True)
    out.append(dict(err_px=e, drift=a.drift, rows=rows))
d = Path(__file__).parent / "out"
d.mkdir(exist_ok=True)
(d / f"replay7km-d{a.drift * 100:g}-{a.ground[-10:]}.json").write_text(json.dumps(out))
