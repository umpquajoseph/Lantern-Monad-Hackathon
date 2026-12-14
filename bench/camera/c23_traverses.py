"""C23's three simulated traverses rebuilt, and CameraNav's final error beside C23 Table 2.

What C23 gives and what is rebuilt (C23 sec. 4, 6B; Fig. 5, Table 1):
- Ground: C23 rendered an LROC DEM scaled to 0.25 m with fractal texture.
  The DEM itself is not published, so the ground here is level at 0.25 m
  with Lantern's roughness (0.035 m rms below 10 m, docs/terrain/position.md
  row 3) and C23's craters stamped with sim/terrain.py's crater shape.
- Craters: the ten of C23 Table 1 (diameter, depth), placed where Fig. 5
  draws them, plus craters Fig. 5 shows: one circled without a number (in the
  map), and visible craters it does not circle (missing from the map). Fig. 5
  positions were read off the figure at 8.6 px per metre (crater circles
  scaled to Table 1's diameters); see CRATERS below.
- Traverses: the three polylines of Fig. 5, read off the figure, 87, 126 and
  127 m. An image every 1 m (C23 sec. 4C), camera facing along the track.
- Filter: Ns = 100, Neff,thresh = 50, systematic resampling, sigma0 = 3 m,
  2% odometry, 25 seeds per traverse (C23 sec. 6B).
- Odometry error as A24 Eqs. 4-6: a bias of fixed random direction, 2% of
  each step, plus zero-mean noise of 2% of each step per axis.
- Map: "C23 map" = the circled craters only; "full map" = every crater.

Run:  python bench/camera/c23_traverses.py [--runs 25]
Out:  out/c23_traverses.json, out/c23_traverses.png (final-error histograms), printed table.
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import replace

import numpy as np

from common import OUT
from sim.camera.nav import CameraNav
from sim.camera.render import Renderer
from sim.ground import Ground
from sim.settings import CameraModel, Settings, TerrainParams
from sim.terrain import DATA, _fractal_noise, save_terrain, stamp_craters
from sim.terrain_display import build_for_ground

PX_PER_M = 8.6          # Fig. 5 at 800 px: crater circles match Table 1 diameters at this scale
FIG_PX = 800.0
# name, Fig. 5 pixel (x, y) at 800 px, diameter m, depth m, in C23's map
CRATERS = [
    ("1", 127, 700, 9.2, 1.00, True), ("2", 225, 148, 9.1, 0.75, True), ("3", 585, 210, 11.3, 0.84, True),
    ("4", 72, 68, 4.4, 0.55, True), ("5", 80, 428, 3.7, 0.40, True), ("6", 152, 412, 8.3, 0.27, True),
    ("7", 140, 230, 11.9, 0.44, True), ("8", 475, 148, 3.9, 0.48, True), ("9", 735, 590, 4.1, 0.49, True),
    ("10", 378, 514, 2.3, 0.25, True),
    # circled in Fig. 5 without a number; depth at C23 Table 1's median depth/diameter 0.108
    ("c", 488, 730, 12.6, 1.36, True),
    # visible in Fig. 5, not circled: missing from C23's map; size read off the figure, depth/diameter 0.108
    ("u1", 355, 233, 3.5, 0.38, False), ("u2", 640, 205, 2.0, 0.22, False), ("u3", 640, 380, 1.2, 0.13, False),
    ("u4", 563, 372, 1.2, 0.13, False), ("u5", 470, 385, 1.0, 0.11, False), ("u6", 365, 637, 1.2, 0.13, False),
    ("u7", 290, 580, 1.0, 0.11, False), ("u8", 185, 570, 1.0, 0.11, False),
]
TRAVERSES = {
    1: [(655, 118), (705, 185), (713, 222), (620, 320), (625, 435), (637, 470), (615, 510), (555, 555),
        (510, 620), (482, 662), (393, 680)],
    2: [(145, 757), (620, 165), (400, 402)],
    3: [(242, 707), (403, 700), (412, 632), (605, 640), (567, 685), (665, 635), (652, 530), (688, 440), (630, 152)],
}
C23_TABLE2 = {1: (3.84, 2.78), 2: (1.75, 0.78), 3: (1.68, 0.70)}   # final error mean, s.d. (m)
MARGIN = 130.0          # ground beyond the figure, so the camera's 120 m reach stays on the grid
CELL = 0.25             # C23 sec. 4A


def fig_to_m(px, py):
    return np.array([px / PX_PER_M, (FIG_PX - py) / PX_PER_M])


def build_ground() -> Ground:
    path = DATA / "camera_bench" / "c23_ground.npz"
    if not path.exists():
        side = FIG_PX / PX_PER_M + 2 * MARGIN
        n = int(round(side / CELL))
        rng = np.random.default_rng(2023)
        p = replace(TerrainParams(), cell=CELL)
        rough = Settings().ground_rough_rms_m
        h = _fractal_noise(n, CELL, p.rough_beta, rng, k_lo=1.0 / p.rough_cutoff_m) * rough
        cr = np.array([[*(fig_to_m(x, y) + MARGIN), d] for _, x, y, d, _, _ in CRATERS])
        dep = np.array([c[4] for c in CRATERS])
        h = stamp_craters(h, cr, dep, p)
        meta = dict(name="c23_ground", source="c23-fig5", roughness_rms_m=rough, roughness_cutoff_m=p.rough_cutoff_m,
                    note="level ground, Lantern roughness, C23 Table 1 craters at Fig. 5 positions")
        world = cr.copy()
        world[:, :2] -= MARGIN          # stamp_craters takes grid-local coordinates; the file holds world ones
        save_terrain(path, h.astype(np.float32), world, -MARGIN + CELL / 2, -MARGIN + CELL / 2, CELL,
                     crater_depth=dep.astype(np.float32), meta=np.array(json.dumps(meta)))
    return Ground.load(path)


def track(tid):
    """Poses every 1 m along a traverse: (N, 3) x, y, heading."""
    pts = np.array([fig_to_m(*p) for p in TRAVERSES[tid]])
    out = []
    carry = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        seg = b - a
        L = np.hypot(*seg)
        h = np.arctan2(seg[1], seg[0])
        s = carry
        while s <= L:
            q = a + seg * (s / L)
            out.append((q[0], q[1], h))
            s += 1.0
        carry = s - L
    return np.array(out)


def run_one(g, rend, tid, full_map, seed, s, cm):
    rng = np.random.default_rng([tid, int(full_map), seed])
    poses = track(tid)
    cr = g.craters if full_map else g.craters[np.array([c[5] for c in CRATERS])]
    nav = CameraNav(g, s, rng, cm=cm, renderer=rend)
    start_est = poses[0, :2] + rng.normal(0, 3.0, 2)
    nav.start(start_est, 3.0, cr)
    dhat = rng.normal(size=2)
    dhat /= np.linalg.norm(dhat)
    p = s.drift_frac
    used = 0
    errs = []
    for k in range(len(poses)):
        if k:
            step = poses[k, :2] - poses[k - 1, :2]
            L = np.hypot(*step)
            meas = step + dhat * p * L + rng.normal(0, p * L, 2)
            nav.move(*meas)
        r = nav.fix_image(poses[k])
        used += r["used"]
        x, y, _ = nav.estimate()
        errs.append(float(np.hypot(x - poses[k, 0], y - poses[k, 1])))
    cov = nav.pf.cov()
    unc = float(np.sqrt(np.linalg.eigvalsh(cov).max()))
    mu = nav.pf.mean()
    e = mu - poses[-1, :2]
    maha = float(np.sqrt(e @ np.linalg.solve(cov + 1e-9 * np.eye(2), e)))
    return dict(tid=tid, full_map=full_map, seed=seed, final_err=errs[-1], start_err=errs[0], uncertainty=unc,
                mahalanobis=maha, used=used, frames=len(poses), err_track=errs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=25)
    a = ap.parse_args()
    g = build_ground()
    s = replace(Settings(), drift_frac=0.02)
    cm = CameraModel()
    rend = Renderer(g, build_for_ground(g.path), s, cm)
    for tid in TRAVERSES:
        print(f"traverse {tid}: {len(track(tid))} images, {np.sum(np.hypot(*np.diff(track(tid)[:, :2], axis=0).T)):.0f} m")
    rows = []
    t0 = time.time()
    for full_map in (False, True):
        for tid in TRAVERSES:
            for sd in range(a.runs):
                rows.append(run_one(g, rend, tid, full_map, sd, s, cm))
            R = [r for r in rows if r["tid"] == tid and r["full_map"] == full_map]
            print(f"  traverse {tid} {'full map' if full_map else 'C23 map '}: final error "
                  f"{np.mean([r['final_err'] for r in R]):.2f} +/- {np.std([r['final_err'] for r in R]):.2f} m "
                  f"({time.time() - t0:.0f} s)", flush=True)
    (OUT / "c23_traverses.json").write_text(json.dumps(rows))
    report(rows)


def report(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    print("\nTraverse | C23 Table 2 final error | Lantern, C23 map | Lantern, full map | start error | "
          "uncertainty (C23 map)")
    for tid in TRAVERSES:
        a = [r for r in rows if r["tid"] == tid and not r["full_map"]]
        b = [r for r in rows if r["tid"] == tid and r["full_map"]]
        f = lambda R, k: f"{np.mean([r[k] for r in R]):.2f} +/- {np.std([r[k] for r in R]):.2f}"
        print(f"   {tid}     | {C23_TABLE2[tid][0]:.2f} +/- {C23_TABLE2[tid][1]:.2f}         | {f(a, 'final_err')}"
              f"     | {f(b, 'final_err')}      | {f(a, 'start_err')} | {f(a, 'uncertainty')}")
    fig, ax = plt.subplots(2, 3, figsize=(12, 6), sharex=True)
    for j, tid in enumerate(TRAVERSES):
        for i, fm in enumerate((False, True)):
            R = [r for r in rows if r["tid"] == tid and r["full_map"] == fm]
            ax[i, j].hist([r["final_err"] for r in R], bins=np.arange(0, 12.5, 0.5), color="C0" if not fm else "C2")
            ax[i, j].axvline(C23_TABLE2[tid][0], color="k", ls="--", label="C23 mean")
            ax[i, j].set_title(f"traverse {tid}, {'full map' if fm else 'C23 map'}", fontsize=9)
            ax[i, j].legend(fontsize=7)
    for a_ in ax[1]:
        a_.set_xlabel("final error (m)")
    fig.suptitle("Final error over 25 runs per traverse (C23 Fig. 13 style)")
    fig.tight_layout()
    fig.savefig(OUT / "c23_traverses.png", dpi=80)


if __name__ == "__main__":
    main()
