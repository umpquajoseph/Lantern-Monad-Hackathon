"""What steering and aiming by a wrong belief does to one fix survey.

A half survey (docs/spec.md step 4: 10 m outside the rim, an image every 10 m) round flat, lone landmarks,
mapped exactly, odometry exact, so only the starting error e is to be removed. The belief starts e off the
truth in a random direction. Four ways of taking the images:

  fixed     true path and aim are the ideal ones whatever the belief (A24 sec. V-C replays fixed trajectories)
  aim       true path ideal, camera turned to where the belief puts the landmark
  path      true path shifted by the error, camera turned to the true landmark
  sortie    both, as a Scout does it

and two sets of rim points: all the detector's, and only those within 1 m of the landmark's true front rim
("clean"). The cloud starts at --sigma per axis (a sortie's is about 2 to 3 m at a fix).

  python bench/camera/aim_test.py --errs 3 6 10 --n 6
"""
from __future__ import annotations

import argparse
import time

import numpy as np

import common  # noqa: F401
from common import flat_landmarks, survey_poses
from sim.camera import CameraNav
from sim.camera.geometry import rover_to_world_xy
from sim.camera.pf import ParticleFilter, arc_distance, front_arcs
from sim.ground import Ground
from sim.settings import CameraModel, Settings

WAYS = ("fixed", "aim", "path", "sortie")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ground", default="dev-s89_134e-w00001-c106")
    ap.add_argument("--errs", type=float, nargs="+", default=[3.0, 6.0, 10.0])
    ap.add_argument("--n", type=int, default=6, help="landmarks")
    ap.add_argument("--sigma", type=float, nargs="+", default=[2.5, 5.0])
    ap.add_argument("--reps", type=int, default=8, help="filter seeds per survey")
    a = ap.parse_args()
    g, cm, s = Ground.load(a.ground), CameraModel(), Settings()
    nav = CameraNav(g, s, np.random.default_rng(1), cm)
    rng = np.random.default_rng(3)
    cache = {}
    t0 = time.perf_counter()

    def rims(pose):
        k = tuple(np.round(pose, 6))
        if k not in cache:
            cache[k] = nav._perceive(pose)["rims"].rover[:, :2].astype(float)
        return cache[k]

    res = {}
    for q in flat_landmarks(g, n=a.n):
        c = g.craters[q]
        poses = survey_poses(c, rng.uniform(0, 360))
        for e in a.errs:
            t = rng.uniform(0, 2 * np.pi)
            off = e * np.array([np.cos(t), np.sin(t)])          # belief minus truth
            for way in WAYS:
                imgs = []
                for x, y, h in poses:
                    p = np.array([x, y]) - (off if way in ("path", "sortie") else 0.0)      # true position
                    look = c[:2] - (p + off) if way in ("aim", "sortie") else c[:2] - p
                    hd = float(np.arctan2(look[1], look[0]))
                    r = rims((p[0], p[1], hd))
                    w = rover_to_world_xy(r, p, hd) if len(r) else np.zeros((0, 2))
                    near = arc_distance(w, front_arcs(c[None], hd))[0] <= 1.0 if len(r) else np.zeros(0, bool)
                    imgs.append((p, hd, r, near))
                for clean in (False, True):
                    for sg in a.sigma:
                        for k in range(a.reps):
                            f = ParticleFilter(cm.n_particles, cm.neff_thresh, cm.q_eps, s.drift_frac,
                                               np.random.default_rng([k, 9]))
                            f.start(imgs[0][0] + off, sg)
                            prev = imgs[0][0]
                            for p, hd, r, near in imgs:
                                f.move(*(p - prev))
                                prev = p
                                r = r[near] if clean else r
                                if len(r) and np.hypot(*(c[:2] - f.mean())) - c[2] / 2 <= cm.gate_m:
                                    f.update(r, hd, front_arcs(c[None], hd))
                            res.setdefault((e, way, clean, sg), []).append(float(np.hypot(*(f.mean() - prev))))
                res.setdefault(("near", e, way), []).append(np.mean([n.mean() if len(n) else 0.0 for *_, n in imgs]))
    print(f"{a.n} landmarks, {len(cache)} images, {time.perf_counter() - t0:.0f} s. Median error after the survey, m")
    print("start err  way      " + "".join(f"all points, spread {x:g} m   " for x in a.sigma)
          + "".join(f"clean, spread {x:g} m   " for x in a.sigma) + "points on the landmark's rim")
    for e in a.errs:
        for way in WAYS:
            print(f"{e:6g} m   {way:8s} " + "".join(f"{np.median(res[e, way, cl, sg]):18.1f}      "
                                                    for cl in (False, True) for sg in a.sigma)
                  + f"{np.mean(res['near', e, way]):8.0%}")


if __name__ == "__main__":
    main()
