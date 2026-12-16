"""Replay the images of one recorded camera fix and show where they put the Scout.

For each fix image of the record, the frame is rendered again at its TRUE
pose on the run's ground and its rims detected, as CameraNav does. Printed
per fix:
- the share of rim points within 1 m of the landmark's TRUE front arc
  (A24 sec. III-E2 front half, set by the camera heading);
- the mapped landmark's own error (centre offset, diameter error);
- the summed log Q-score (A24 Alg. 1) against the MAPPED front arc, over a
  grid of constant offsets of the rover from its true position: its peak is
  where the images put the Scout, the map's error included;
- the recorded error and 95% bound before and after the fix.

  python bench/camera/fix_replay.py pass-l-cam-f108 --fix 5 7 9
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from common import Frame, OUT, cm_overrides
from sim.camera.geometry import rover_to_world_xy
from sim.camera.pf import arc_distance, front_arcs
from sim.ground import Ground
from sim.record import RUNS_DIR
from sim.settings import CameraModel, Settings


def fix_images(r, fix):
    imgs, mid = [], None
    for e in r["events"]:
        if e.get("fix") != fix:
            continue
        if e["type"] in ("fix_start", "pass_start"):
            mid = e["map_id"]
        if e["type"] == "fix_image":
            imgs.append(e)
    return mid, imgs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--fix", type=int, nargs="+", required=True)
    ap.add_argument("--cm", nargs="*", default=[], metavar="KEY=VALUE")
    a = ap.parse_args()
    r = json.loads((RUNS_DIR / a.run / "record.json").read_text())
    g = Ground.load(r["ground"])
    F = Frame(g, cm=cm_overrides(CameraModel(), a.cm), s=Settings())
    ms, mt = np.array(r["crater_map_start"]), np.array(r["crater_map_truth"])
    noise = np.random.default_rng(1)
    o = np.arange(-15.0, 15.01, 0.5)
    gx, gy = np.meshgrid(o, o)
    for fix in a.fix:
        mid, imgs = fix_images(r, fix)
        if not imgs:
            print(f"fix {fix}: no images")
            continue
        cm_, ct = ms[mid], mt[mid]
        tot = np.zeros(gx.shape)
        shares = []
        for e in imgs:
            pose = tuple(e["true"])
            fr = F.run(pose, noise)
            rs = fr["rims"]
            if rs.n == 0:
                shares.append(0.0)
                continue
            w = rover_to_world_xy(rs.rover[:, :2], pose[:2], pose[2])
            d_true, _ = arc_distance(w, front_arcs(ct[None, :], pose[2]))
            shares.append(float(np.mean(d_true <= 1.0)))
            arcs = front_arcs(cm_[None, :], pose[2])
            for i in range(gx.shape[0]):
                pts = w[None, :, :] + np.column_stack([gx[i], gy[i]])[:, None, :]
                d, _ = arc_distance(pts, arcs)
                tot[i] += np.log(np.minimum(1.0, rs.n / (1e-6 + d.sum(1))))
        iy, ix = np.unravel_index(np.argmax(tot), tot.shape)
        t0, t1 = np.array(imgs[0]["true"][:2]), np.array(imgs[-1]["true"][:2])
        e0 = np.array(imgs[0]["before"][:2]) - t0
        e1 = np.array(imgs[-1]["after"][:2]) - t1
        print(f"fix {fix}: {len(imgs)} images, landmark map row {mid} d {ct[2]:.1f} m (mapped {cm_[2]:.1f}), "
              f"map centre off truth by ({cm_[0] - ct[0]:+.1f}, {cm_[1] - ct[1]:+.1f}) m")
        print(f"   points within 1 m of the true front arc per image: {' '.join(f'{s:.0%}' for s in shares)}")
        print(f"   summed log Q against the mapped arc peaks at offset ({o[ix]:+.1f}, {o[iy]:+.1f}) m "
              f"= {tot.max():.2f}; at truth {tot[len(o) // 2, len(o) // 2]:.2f}")
        print(f"   recorded: belief off truth ({e0[0]:+.1f}, {e0[1]:+.1f}) r95 {imgs[0]['before'][2]:.1f} -> "
              f"({e1[0]:+.1f}, {e1[1]:+.1f}) r95 {imgs[-1]['after'][2]:.1f}")


if __name__ == "__main__":
    main()
