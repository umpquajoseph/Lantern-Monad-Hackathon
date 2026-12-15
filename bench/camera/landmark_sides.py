"""Which side of the landmark do a sortie's fix images see?

For each fix image of a recorded sortie, re-rendered at its true pose: the
true distance from the camera to the landmark's nearest rim point, and how
many rim points fall within 1 m of the landmark's near (front) half of the rim,
of its far (back) half, of another crater, or of no crater (false). A24
Alg. 1 scores every point against the front half only (A24 sec. III-E2), so
back-half and false points pull the belief.

  python bench/camera/landmark_sides.py dev-camp-camera-a24 S2-01 S1-01 --fixes 0-12
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from common import Frame, world_rims
from sim.ground import Ground
from sim.terrain import DATA


def sides(pts, c, heading):
    """0 front half, 1 back half (as seen along heading), for points near the rim of crater c."""
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    front = np.arctan2(-np.sin(heading), -np.cos(heading))
    return (np.abs((ang - front + np.pi) % (2 * np.pi) - np.pi) > np.pi / 2).astype(int)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("sorties", nargs="+")
    ap.add_argument("--fixes", default="0-12")
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.fixes.split("-"))
    rec = json.loads((DATA / "runs" / a.run / "record.json").read_text())
    g = Ground.load(rec["ground"])
    fr = Frame(g)
    ctruth = np.array(rec["crater_map_truth"])
    print("sortie fix img | err before m | cam to true rim m | rim pts: front / back / other crater / false")
    for sid in a.sorties:
        ev = [e for e in rec["events"] if e.get("sortie") == sid]
        lm = {e["fix"]: e["map_id"] for e in ev if e["type"] == "fix_start"}
        tot = np.zeros(4)
        for e in ev:
            if e["type"] != "fix_image" or not lo <= e["fix"] <= hi:
                continue
            c = ctruth[lm[e["fix"]]]
            true = np.array(e["true"])
            o = fr.run(tuple(true), np.random.default_rng(e["frame"]))
            near_c = g.craters[np.hypot(*(g.craters[:, :2] - true[:2]).T) < 200]
            n = np.zeros(4, int)
            if o["rims"].n:
                w = world_rims(o, tuple(true))
                d_lm = np.abs(np.hypot(*(w - c[:2]).T) - c[2] / 2)
                d_any = np.abs(np.hypot(w[:, None, 0] - near_c[None, :, 0], w[:, None, 1] - near_c[None, :, 1])
                               - near_c[None, :, 2] / 2).min(1)
                on = d_lm <= 1.0
                sd = sides(w[on], c, true[2])
                n = np.array([(sd == 0).sum(), (sd == 1).sum(), ((~on) & (d_any <= 1.0)).sum(), (d_any > 1.0).sum()])
            tot += n
            rim = np.hypot(*(true[:2] - c[:2])) - c[2] / 2
            err = np.hypot(*(np.array(e["before"][:2]) - true[:2]))
            print(f"{sid} {e['fix']:3d} {e['frame']:4d} | {err:6.1f} | {rim:6.1f} | "
                  f"{n[0]:5d} / {n[1]:5d} / {n[2]:5d} / {n[3]:5d}", flush=True)
        s = tot.sum()
        print(f"{sid} fixes {lo}-{hi}: front {tot[0] / s:.0%}, back {tot[1] / s:.0%}, other crater {tot[2] / s:.0%}, "
              f"false {tot[3] / s:.0%}", flush=True)


if __name__ == "__main__":
    main()
