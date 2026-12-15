"""Check 4: sightings of unmapped craters against the truth.

Unmapped craters on the dev ground (7.5-20 m; the map holds none under 10 m
and misses a share of the larger ones) are viewed from a random direction at
5-25 m from the near rim. CameraNav.sighting_image runs with the belief
started at the true position (sigma 0.1 m), so the table measures the
partial-rim fit itself; the belief's own error adds to the centre error one
for one and is carried in sigma_xy.

For each frame: is there a sighting whose centre lies within the true
crater's radius (detected), its centre and diameter error, and whether the
truth lies inside the reported 2 sigma. Sightings near no true crater rim are
counted as false.

  python bench/camera/sightings.py [--frames 200]   -> printed table, out/sightings.json, out/sightings.png
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from common import OUT, dev_ground, dev_map, unmapped_rows, craters_near
from sim.camera import CameraNav
from sim.settings import Settings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=200)
    a = ap.parse_args()
    g = dev_ground()
    M, _ = dev_map()
    rng = np.random.default_rng(5)
    nav = CameraNav(g, Settings(), rng)
    um = unmapped_rows()
    rows = []
    for f in range(a.frames):
        k = int(rng.choice(um))
        t = g.craters[k]
        dist = rng.uniform(5, 25)
        th = rng.uniform(0, 2 * np.pi)
        R = t[2] / 2 + dist
        pose = (t[0] + R * np.cos(th), t[1] + R * np.sin(th), th + np.pi)
        i, j = g.ij(*pose[:2])
        if g.interior[i, j]:
            continue
        nav.start(pose[:2], 0.1, M)
        r = nav.sighting_image(pose)
        near = g.craters[craters_near(g, pose[:2], 60.0)]
        best = None
        false = 0
        for sg in r["sightings"]:
            dc = np.hypot(sg["x"] - t[0], sg["y"] - t[1])
            if dc <= t[2] / 2 and (best is None or dc < best[0]):
                best = (dc, sg)
            dn = np.hypot(near[:, 0] - sg["x"], near[:, 1] - sg["y"])
            if not np.any(dn <= near[:, 2] / 2):
                false += 1
        row = dict(k=k, d_true=float(t[2]), dist=float(dist), n_sight=len(r["sightings"]), false=false,
                   rims=r["rims"], detected=best is not None)
        if best:
            sg = best[1]
            row.update(center_err=float(best[0]), d_est=sg["d"], d_err=float(sg["d"] - t[2]),
                       sigma_xy=sg["sigma_xy"], sigma_d=sg["sigma_d"], n_points=sg["n_points"],
                       in2s_xy=bool(best[0] <= 2 * np.sqrt(2) * sg["sigma_xy"]),
                       in2s_d=bool(abs(sg["d"] - t[2]) <= 2 * sg["sigma_d"]))
        rows.append(row)
    (OUT / "sightings.json").write_text(json.dumps(rows))
    report(rows)


def report(rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    print("distance | frames | sighted | centre err median / p90 (m) | diameter err median, |median|, p90 |abs| (m) "
          "| truth in 2 sigma xy / d | false sightings per frame")
    for lo, hi in ((5, 10), (10, 15), (15, 20), (20, 25)):
        R = [r for r in rows if lo <= r["dist"] < hi]
        D = [r for r in R if r["detected"]]
        if not R:
            continue
        ce = np.array([r["center_err"] for r in D]) if D else np.array([np.nan])
        de = np.array([r["d_err"] for r in D]) if D else np.array([np.nan])
        print(f"{lo:>2}-{hi:<2} m  | {len(R):4d}   | {len(D) / len(R):5.0%}  | {np.median(ce):5.2f} / {np.percentile(ce, 90):5.2f}"
              f"            | {np.median(de):+5.2f}, {np.median(np.abs(de)):4.2f}, {np.percentile(np.abs(de), 90):5.2f}"
              f"              | {np.mean([r['in2s_xy'] for r in D]) if D else 0:4.0%} / {np.mean([r['in2s_d'] for r in D]) if D else 0:4.0%}"
              f"          | {np.mean([r['false'] for r in R]):.2f}")
    D = [r for r in rows if r["detected"]]
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    ax[0].scatter([r["d_true"] for r in D], [r["d_est"] for r in D], c=[r["dist"] for r in D], s=12, cmap="viridis")
    ax[0].plot([7, 21], [7, 21], "k--", lw=1)
    ax[0].set(xlabel="true diameter (m)", ylabel="sighting diameter (m)", title="diameter from the partial rim")
    sc = ax[1].scatter([r["dist"] for r in D], [r["center_err"] for r in D], c=[r["d_true"] for r in D], s=12)
    ax[1].set(xlabel="distance to rim (m)", ylabel="centre error (m)", title="centre error")
    plt.colorbar(sc, ax=ax[1], label="true diameter (m)")
    for a_ in ax:
        a_.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(OUT / "sightings.png", dpi=80)


if __name__ == "__main__":
    main()
