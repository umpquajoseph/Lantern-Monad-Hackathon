"""What the map error does to one fix, with the Scout steering and aiming by its own belief.

    python -u bench/maperr/survey_maperr.py --ground dev-s89_134e-w00001-c106

One half circle (docs/spec.md step 4) round flat, lone landmarks. The belief
starts e off the truth in a random direction, with the filter's cloud at
sigma per axis (2.5 m: what paper5's Scouts carry into a fix). The Scout
plans the half circle round the MAPPED crater, drives it by its belief and
aims at the mapped centre; the filter scores against the mapped crater.
Odometry is exact. Every map error uses the same landmarks, starting errors
and unit map draws, scaled.
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "bench" / "camera")]
from common import flat_landmarks, survey_poses
from sim.camera import CameraNav
from sim.camera.pf import ParticleFilter, front_arcs
from sim.ground import Ground
from sim.settings import CameraModel, Settings

ap = argparse.ArgumentParser()
ap.add_argument("--ground", default="dev-s89_134e-w00001-c106")
ap.add_argument("--errs", type=float, nargs="+", default=[2.0, 4.0, 6.0])
ap.add_argument("--maps", type=float, nargs="+", default=[0.0, 1.0, 1.3, 2.0], help="map error, m, 1-sigma")
ap.add_argument("--n", type=int, default=10, help="landmarks")
ap.add_argument("--sigma", type=float, default=2.5)
ap.add_argument("--reps", type=int, default=8, help="filter seeds per survey")
a = ap.parse_args()
g, cm, s = Ground.load(a.ground), CameraModel(), Settings()
nav = CameraNav(g, s, np.random.default_rng(1), cm)
rng = np.random.default_rng(3)
t0, n_img = time.perf_counter(), 0
res = {}
for q in flat_landmarks(g, n=a.n):
    c = g.craters[q]
    for e in a.errs:
        t, start, u = rng.uniform(0, 2 * np.pi), rng.uniform(0, 360), rng.normal(size=3)
        off = e * np.array([np.cos(t), np.sin(t)])      # belief minus truth
        for m in a.maps:
            cm_ = c[:3] + m * u                         # the mapped crater
            imgs = []
            for x, y, h in survey_poses(cm_, start):    # believed poses, aimed at the mapped centre
                p = np.array([x, y]) - off              # where the Scout truly is
                imgs.append((p, h, nav._perceive((p[0], p[1], h))["rims"].rover[:, :2].astype(float)))
                n_img += 1
            for k in range(a.reps):
                f = ParticleFilter(cm.n_particles, cm.neff_thresh, cm.q_eps, s.drift_frac, np.random.default_rng([k, 9]))
                f.start(imgs[0][0] + off, a.sigma)
                prev = imgs[0][0]
                for p, h, r in imgs:
                    f.move(*(p - prev))
                    prev = p
                    if len(r) and np.hypot(*(cm_[:2] - f.mean())) - cm_[2] / 2 <= cm.gate_m:
                        f.update(r, h, front_arcs(cm_[None], h))
                res.setdefault((e, m), []).append(float(np.hypot(*(f.mean() - prev))))
print(f"{a.ground}: {a.n} landmarks, {n_img} images, {time.perf_counter() - t0:.0f} s")
print("start error | map error: median error after the half circle, m (share left with more error than at the start)")
for e in a.errs:
    print(f"{e:4g} m | " + "; ".join(f"{m:g} m: {np.median(res[e, m]):.1f} ({np.mean(np.array(res[e, m]) > e):.0%})" for m in a.maps), flush=True)
