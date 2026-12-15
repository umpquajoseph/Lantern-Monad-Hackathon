"""Rim detection against A24's own detection results (A24 sec. V-B, Figs. 6, 7).

The set is built as A24's crater-matching set (sec. IV-A1): craters 7.5-20 m
across, four viewing directions each (0, 90, 180, 270 deg), the camera every
1 m from 5 to 25 m from the near rim, heading at the crater centre. Craters
are taken from the dev ground where the surroundings are gentle and no other
crater lies within 30 m, so the target is the only rim in view.

Metrics, at the TRUE pose:
- % rim detected: A24 Eq. (7), ground-truth front-arc points that are the
  nearest one to some detection (A24: no distance gate; also printed with a
  1 m gate).
- Q-score: A24 Alg. 1 against the target's front arc.
- rim-point precision: share of detected points within 1 m of any true rim.

  python bench/camera/rim_study.py --calibrate   # threshold grid on set A
  python bench/camera/rim_study.py               # report on set B with CameraModel as set
  python bench/camera/rim_study.py --width 2560  # same, another processing width
  python bench/camera/rim_study.py --fp-reject   # same, with C23 sec. 3A slope rejection on

Calibration: A24 gives no detection thresholds. The grid picks the
combination with the highest F1 of rim points (1 m gate) pooled over set A.
Set B (other craters) is the reported comparison.
"""
from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
import time

import numpy as np

from common import OUT, Frame, craters_near, dev_ground, dist_to_rims, flat_landmarks, front_arc_points, rim_metrics
from sim.camera import rims as rims_mod
from sim.settings import CameraModel

ANGLES = (0, 90, 180, 270)
RANGES = np.arange(5.0, 25.01, 1.0)


def poses_for(c):
    for a in ANGLES:
        t = np.radians(a)
        for r in RANGES:
            rr = c[2] / 2 + r
            yield a, r, (c[0] + rr * np.cos(t), c[1] + rr * np.sin(t), t + np.pi)


def craters_sets():
    g = dev_ground()
    ks = flat_landmarks(g, n=40, seed=3)
    d = g.craters[ks, 2]
    order = np.argsort(d)
    ks = [ks[i] for i in order]
    # spread over 7.5-20 m: alternate into set A and B by size
    sel = [ks[int(i)] for i in np.linspace(0, len(ks) - 1, 8).round()]
    return sel[0::2], sel[1::2]


def run_set(fr: Frame, ks, grid=None, seed=0):
    g = fr.g
    rng = np.random.default_rng(seed)
    rows = []
    for k in ks:
        c = g.craters[k]
        near = g.craters[craters_near(g, c[:2], 80.0)]
        for a, r, pose in poses_for(c):
            out = fr.run(pose, rng)
            gt = front_arc_points(c, pose[2])
            combos = grid or [None]
            for cmb in combos:
                if cmb is None:
                    rs = out["rims"]
                    cm = fr.cm
                else:
                    cm = dataclasses.replace(fr.cm, **cmb)
                    rs = rims_mod.detect(out["disp"], out["range"], fr.K, out["rig"], fr.s, cm)
                w = rims_mod_world(rs, pose)
                pct, q = rim_metrics(w, gt)
                pct1, _ = rim_metrics(w, gt, gate_m=1.0)
                dtrue = dist_to_rims(w, near)
                rows.append(dict(k=int(k), d=float(c[2]), angle=a, dist=float(r), n=int(rs.n),
                                 pct=pct, pct1=pct1, q=q, good=int((dtrue <= 1.0).sum()),
                                 combo=json.dumps(cmb) if cmb else ""))
    return rows


def rims_mod_world(rs, pose):
    from sim.camera.geometry import rover_to_world_xy
    return rover_to_world_xy(rs.rover[:, :2], pose[:2], pose[2]) if rs.n else np.zeros((0, 2))


def calibrate():
    A, _ = craters_sets()
    fr = Frame(dev_ground())
    grid_keys = dict(close_px=(5, 7, 9, 11, 13), disc_disparity_px=(1.0, 1.5, 2.0), disc_range_m=(1.0, 2.0, 3.0),
                     contour_min_m=(0.5, 1.0, 2.0, 3.0))
    grid = [dict(zip(grid_keys, v)) for v in itertools.product(*grid_keys.values())]
    t = time.time()
    rows = run_set(fr, A, grid)
    print(f"set A craters {A} diameters {[round(float(fr.g.craters[k, 2]), 1) for k in A]}, "
          f"{len(rows) // len(grid)} frames, {time.time() - t:.0f} s")
    res = []
    for cmb in grid:
        key = json.dumps(cmb)
        R = [r for r in rows if r["combo"] == key]
        n = sum(r["n"] for r in R)
        good = sum(r["good"] for r in R)
        prec = good / max(n, 1)
        rec = np.mean([r["pct1"] for r in R]) / 100
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        res.append((f1, prec, rec, cmb))
    res.sort(key=lambda z: -z[0])
    print("F1     precision  recall(1 m)  combo")
    for f1, p, r, cmb in res:
        print(f"{f1:.3f}  {p:.3f}      {r:.3f}        {cmb}")
    (OUT / "rim_calibration.json").write_text(json.dumps(
        dict(set_a=A, results=[dict(f1=f, precision=p, recall=r, combo=c) for f, p, r, c in res]), indent=1))


def report(width=None, tag="", cm=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _, B = craters_sets()
    fr = Frame(dev_ground(), width=width, cm=cm)
    t = time.time()
    rows = run_set(fr, B)
    el = time.time() - t
    print(f"set B craters {B} diameters {[round(float(fr.g.craters[k, 2]), 1) for k in B]}, "
          f"width {fr.K.w}, {len(rows)} frames, {el:.0f} s")
    (OUT / f"rim_study{tag}.json").write_text(json.dumps(rows))
    print("dist to rim | % rim det (A24, no gate) | % rim det (1 m gate) | Q-score | precision")
    for lo, hi in ((5, 10), (10, 15), (15, 20), (20, 25.01)):
        R = [r for r in rows if lo <= r["dist"] < hi]
        prec = sum(r["good"] for r in R) / max(sum(r["n"] for r in R), 1)
        print(f"{lo:>4}-{hi:<5.0f}  {np.mean([r['pct'] for r in R]):6.1f}   {np.mean([r['pct1'] for r in R]):6.1f}"
              f"   {np.mean([r['q'] for r in R]):5.2f}   {prec:5.2f}")
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    ds = sorted({r["d"] for r in rows})
    cmap = plt.get_cmap("viridis")
    for i, d in enumerate(ds):
        R = [r for r in rows if r["d"] == d]
        xs = RANGES
        q = [np.mean([r["q"] for r in R if r["dist"] == x]) for x in xs]
        p = [np.mean([r["pct"] for r in R if r["dist"] == x]) for x in xs]
        col = cmap(i / max(1, len(ds) - 1))
        ax[0].plot(xs, q, "o-", ms=3, color=col, label=f"{d:.1f} m")
        ax[1].plot(xs, p, "o-", ms=3, color=col, label=f"{d:.1f} m")
    ax[0].set(xlabel="distance to rim (m)", ylabel="Q-score", ylim=(0, 1.05), title="Q-score (A24 Fig. 6a style)")
    ax[1].set(xlabel="distance to rim (m)", ylabel="% GT front rim detected", ylim=(0, 105),
              title="% rim detected, A24 Eq. 7 (Fig. 6b style)")
    ax[1].legend(title="crater diam.", fontsize=8)
    for a in ax:
        a.grid(alpha=.3)
    fig.suptitle(f"Rim detection, dev ground, mean of 4 directions, processing width {fr.K.w} px")
    fig.tight_layout()
    fig.savefig(OUT / f"rim_study{tag}.png", dpi=80)
    print("wrote", OUT / f"rim_study{tag}.png")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--width", type=int)
    ap.add_argument("--fp-reject", action="store_true", help="with C23 sec. 3A slope rejection on")
    a = ap.parse_args()
    if a.calibrate:
        calibrate()
    else:
        cm = dataclasses.replace(CameraModel(), fp_reject=True) if a.fp_reject else None
        report(a.width, (f"_w{a.width}" if a.width else "") + ("_fp" if a.fp_reject else ""), cm)
