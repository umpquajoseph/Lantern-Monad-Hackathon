"""Where a sortie's sightings lie: range from the camera, and the nearest true crater.

A sighting is taken as true when its centre lies inside the rim of a true
crater; else it is false. Printed: counts, the range spread of each kind, and
the centre and diameter error of the true ones.

  python bench/camera/sortie_sightings.py data/runs/dev-camera-3
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

import common  # noqa: F401  (puts the repo on sys.path)
from sim.ground import Ground


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    a = ap.parse_args()
    r = json.loads((Path(a.run) / "record.json").read_text())
    g = Ground.load(r["ground"])
    c = g.craters
    rows = []
    for e in r["events"]:
        if e["type"] != "sighting":
            continue
        b = np.asarray(e["believed"], float)
        tp = np.asarray(e["true_pose"], float)
        dc = np.hypot(c[:, 0] - b[0], c[:, 1] - b[1])
        j = int(np.argmin(dc))
        rows.append(dict(range=float(np.hypot(*(b[:2] - tp[:2]))), true=bool(dc[j] <= c[j, 2] / 2),
                         centre_err=float(dc[j]), d_err=float(b[2] - c[j, 2]), sigma_xy=e["sigma_xy"],
                         in_fix=e["in_fix"]))
    n = len(rows)
    T = [x for x in rows if x["true"]]
    F = [x for x in rows if not x["true"]]
    print(f"{a.run}: {n} sightings, {len(T)} with the centre inside a true crater's rim, {len(F)} not")
    for name, R in (("true", T), ("false", F)):
        if R:
            rg = np.array([x["range"] for x in R])
            print(f"  {name}: range from camera median {np.median(rg):.1f} m (p10 {np.percentile(rg, 10):.1f}, "
                  f"p90 {np.percentile(rg, 90):.1f})")
    if T:
        ce = np.array([x["centre_err"] for x in T])
        de = np.array([x["d_err"] for x in T])
        print(f"  true: centre error median {np.median(ce):.2f} m, diameter error median {np.median(de):+.2f} m")


if __name__ == "__main__":
    main()
