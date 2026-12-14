"""Check 5b: seconds per frame through CameraNav, split into render, stereo, rims, filter
and the rest (sightings, thumb), over fix surveys and drive frames on the dev ground.

  python bench/camera/timing.py [--surveys 6]
"""
from __future__ import annotations

import argparse
import time

import numpy as np

from common import dev_ground, dev_map, empty_view_poses, survey_poses
from sim.camera import CameraNav
from sim.settings import CameraModel, Settings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--surveys", type=int, default=6)
    a = ap.parse_args()
    g = dev_ground()
    M, rows = dev_map()
    s, cm = Settings(), CameraModel()
    rng = np.random.default_rng(3)
    nav = CameraNav(g, s, rng)
    nav.start(g.craters[rows[0], :2], 1.0, M)
    nav.fix_image((g.craters[rows[0], 0] + 20, g.craters[rows[0], 1], np.pi))   # warm-up: CUDA and Numba compile
    rec = {"fix": [], "drive": []}
    lm = [i for i in range(len(M)) if 7.5 <= M[i, 2] <= 20]
    for i in rng.choice(lm, a.surveys, replace=False):
        t = g.craters[rows[i]]
        ps = survey_poses(t, rng.uniform(0, 360))
        nav.start(np.array(ps[0][:2]) + rng.normal(0, 1.5, 2), 1.6, M)
        for j, p in enumerate(ps):
            if j:
                nav.move(*(np.array(p[:2]) - np.array(ps[j - 1][:2])))
            t0 = time.perf_counter()
            r = nav.fix_image(p)
            L = nav.last
            tot = time.perf_counter() - t0
            t_pf = r["seconds"] - (L["t_render"] + L["t_stereo"] + L["t_rims"])
            rec["fix"].append((L["t_render"], L["t_stereo"], L["t_rims"], t_pf, tot, r["rims"]))
    for p in empty_view_poses(20, seed=4):
        nav.start(p[:2], 1.0, M)
        r = nav.sighting_image(p)
        L = nav.last
        rec["drive"].append((L["t_render"], L["t_stereo"], L["t_rims"], r["seconds"] - (L["t_render"] + L["t_stereo"] + L["t_rims"]),
                             r["seconds"], r["rims"]))
    print(f"processing {nav.K.w} x {nav.K.h}, supersample {cm.supersample}, SGBM disparities {nav.st.nd}")
    print("frames | n   | render  | stereo  | rims    | filter+sightings+thumb | total s/frame (median, p90)")
    for k, v in rec.items():
        v = np.array(v)
        med = np.median(v, 0)
        print(f"{k:6s} | {len(v):3d} | {med[0]:.3f}   | {med[1]:.3f}   | {med[2]:.3f}   | {med[3]:.3f}"
              f"                  | {med[4]:.3f}, {np.percentile(v[:, 4], 90):.3f}")


if __name__ == "__main__":
    main()
