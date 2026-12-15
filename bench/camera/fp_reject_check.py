"""C23 sec. 3A false-positive rejection: does it separate true rim marks from false ones?

Rim marks are found with the rejection off, on rim-study set A craters 0 and 1
(4 directions, 5 to 25 m from the rim every 4 m). Each mark is labelled true
if it lies within 1 m of a true crater rim. The C23 slope test then runs on
the marks twice: on the stereo disparity, and on the disparity the true depth
gives (geometry alone, no stereo noise). Printed: the share of true and of
false marks it keeps, per slope window.

  python bench/camera/fp_reject_check.py
"""
from __future__ import annotations

import dataclasses

import numpy as np

from common import Frame, craters_near, dev_ground, dist_to_rims
from rim_study import craters_sets, poses_for, rims_mod_world
from sim.camera import rims as R


def main():
    g = dev_ground()
    A, _ = craters_sets()
    fr = Frame(g)
    cm = dataclasses.replace(fr.cm, fp_reject=False)
    fB = fr.K.f * fr.s.stereo_baseline_m
    frames = []
    for k in A[:2]:
        c = g.craters[k]
        near = g.craters[craters_near(g, c[:2], 80)]
        for a, r, pose in poses_for(c):
            if r % 4:
                continue
            o = fr.run(pose, np.random.default_rng(int(r)), cm)
            rs = o["rims"]
            if rs.n:
                frames.append((o, rs, dist_to_rims(rims_mod_world(rs, pose), near) <= 1.0))
    print("window | depth  | true-rim marks kept | false marks kept")
    for win in (1.0, 3.0):
        for src in ("stereo", "truth"):
            kept = {True: [0, 0], False: [0, 0]}
            for o, rs, true in frames:
                mask = np.zeros(o["disp"].shape, np.uint8)
                mask[rs.uv[:, 1], rs.uv[:, 0]] = 1
                d = o["disp"] if src == "stereo" else (fB / o["depth"]).astype(np.float32)
                R._reject(mask, d, float(fB), float(fr.K.f), float(fr.K.cx), float(fr.K.cy),
                          np.ascontiguousarray(o["rig"].R, dtype=np.float64),
                          np.asarray(o["rig"].cam_l - o["rig"].ground_xyz, np.float64),
                          win, cm.fp_band_px, cm.fp_min_pts, cm.fp_min_slope)
                k_ = mask[rs.uv[:, 1], rs.uv[:, 0]] == 1
                for t in (True, False):
                    kept[t][0] += int((k_ & (true == t)).sum())
                    kept[t][1] += int((true == t).sum())
            print(f"{win:4.1f} m | {src:6s} | {kept[True][0] / kept[True][1]:6.0%} of {kept[True][1]:6d}"
                  f"      | {kept[False][0] / kept[False][1]:6.0%} of {kept[False][1]:6d}")


if __name__ == "__main__":
    main()
