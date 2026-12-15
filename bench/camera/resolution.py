"""Check 5a: what the processing resolution does to the rims detected.

A24's camera is 5,120 x 3,840 (sec. IV-B). Each width here renders the same
frames as that sensor binned to the width: CameraModel.supersample is set to
5120 / width rays per pixel side, so every width sees the same scene at its
own pixel size (5120: one ray per native pixel). Pixel-count thresholds
(close_px, contour_min_px) scale with the width; the disparity threshold
stays in pixels, as SGBM's matching noise is in pixels.

Frames: the rim-study set B craters, directions 0 and 180 deg, 5 to 25 m from
the rim. Printed per width and distance band: % front rim detected (A24 Eq. 7,
1 m gate), rim-point precision (within 1 m of a true rim), Q-score at the true
pose, and seconds per frame.

  python bench/camera/resolution.py [--widths 640 1280 2560 5120]
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import replace

import numpy as np

from common import OUT, Frame, craters_near, dev_ground, dist_to_rims, front_arc_points, rim_metrics, world_rims
from rim_study import craters_sets
from sim.camera.render import Renderer
from sim.settings import CameraModel, Settings
from sim.terrain_display import build_for_ground

DISTS = (5.0, 9.0, 13.0, 17.0, 21.0, 25.0)
ANGLES = (0, 180)


def cm_for(width: int) -> CameraModel:
    base = CameraModel()
    f = width / base.render_width_px
    return replace(base, render_width_px=width, supersample=max(1, int(round(5120 / width))),
                   close_px=max(1, int(round(base.close_px * f))) | 1,
                   contour_min_px=max(2, int(round(base.contour_min_px * f))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--widths", type=int, nargs="+", default=[640, 1280, 2560, 5120])
    a = ap.parse_args()
    g = dev_ground()
    _, B = craters_sets()
    s = Settings()
    rend = Renderer(g, build_for_ground(g.path), s, CameraModel())
    rows = []
    for w in a.widths:
        cm = cm_for(w)
        fr = Frame(g, width=w, cm=cm, renderer=rend)
        rng = np.random.default_rng(0)
        t_all = []
        for k in B:
            c = g.craters[k]
            near = g.craters[craters_near(g, c[:2], 80.0)]
            for ang in ANGLES:
                t = np.radians(ang)
                for dist in DISTS:
                    R = c[2] / 2 + dist
                    pose = (c[0] + R * np.cos(t), c[1] + R * np.sin(t), t + np.pi)
                    t0 = time.perf_counter()
                    out = fr.run(pose, rng)
                    el = time.perf_counter() - t0
                    t_all.append(el)
                    wpts = world_rims(out, pose)
                    pct1, q = rim_metrics(wpts, front_arc_points(c, pose[2]), gate_m=1.0)
                    good = int((dist_to_rims(wpts, near) <= 1.0).sum())
                    rows.append(dict(width=w, k=int(k), d=float(c[2]), dist=dist, n=int(out["rims"].n), good=good,
                                     pct1=pct1, q=q, sec=el))
        print(f"width {w} (supersample {cm.supersample}, close {cm.close_px}px): {np.median(t_all):.2f} s per frame "
              f"median", flush=True)
    (OUT / "resolution.json").write_text(json.dumps(rows))
    print("\nwidth | dist to rim | % rim detected (1 m gate) | precision | Q-score")
    for w in a.widths:
        for lo, hi in ((5, 10), (10, 15), (15, 20), (20, 26)):
            R = [r for r in rows if r["width"] == w and lo <= r["dist"] < hi]
            prec = sum(r["good"] for r in R) / max(sum(r["n"] for r in R), 1)
            print(f"{w:5d} | {lo:2d}-{min(hi, 25):2d} m     | {np.mean([r['pct1'] for r in R]):6.1f}"
                  f"                    | {prec:5.2f}     | {np.mean([r['q'] for r in R]):4.2f}")


if __name__ == "__main__":
    main()
