"""Is the filter's 95% bound honest? Per sortie of a run record:

- the share of logged poses whose true error lies inside the believed r95
  (about 95% if the bound is calibrated);
- the true error and r95 at each kilometre driven;
- per fix image, whether the error went from inside to outside r95 or back,
  the mean change in true error, and the median change in r95.

  python bench/camera/r95_coverage.py data/runs/dev-camp-camera-2
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    a = ap.parse_args()
    d = Path(a.run)
    if not d.is_absolute() and not d.exists():
        d = Path(__file__).resolve().parents[2] / a.run
    r = json.loads((d / "record.json").read_text())
    c = {k: i for i, k in enumerate(r["pose_columns"])}
    for s in r["sorties"]:
        sid = s["sortie_id"]
        P = np.load(d / f"poses_{sid}.npy")
        err = np.hypot(P[:, c["x"]] - P[:, c["bx"]], P[:, c["y"]] - P[:, c["by"]])
        r95 = P[:, c["r95"]]
        odo = P[:, c["odo"]]
        fi = [e for e in r["events"] if e["type"] == "fix_image" and e["sortie"] == sid]
        eb = np.array([np.hypot(*(np.asarray(e["before"][:2]) - e["true"][:2])) for e in fi])
        ea = np.array([np.hypot(*(np.asarray(e["after"][:2]) - e["true"][:2])) for e in fi])
        rb = np.array([e["before"][2] for e in fi])
        ra = np.array([e["after"][2] for e in fi])
        print(f"{sid} {s['outcome']}, {s['odo_m'] / 1000:.1f} km: error inside r95 at {np.mean(err <= r95):.0%} of poses; "
              f"final error {err[-1]:.1f} m, r95 {r95[-1]:.1f} m")
        if len(fi):
            print(f"  fix images {len(fi)}: in->out {np.sum((eb <= rb) & (ea > ra))}, out->in {np.sum((eb > rb) & (ea <= ra))}, "
                  f"mean error change {np.mean(ea - eb):+.3f} m, median r95 after/before {np.median(ra / rb):.2f}")
        km = np.arange(1000, odo[-1], 1000)
        idx = np.searchsorted(odo, km)
        print("  per km: error " + ", ".join(f"{err[i]:.1f}" for i in idx) + " m")
        print("  per km: r95   " + ", ".join(f"{r95[i]:.1f}" for i in idx) + " m")


if __name__ == "__main__":
    main()
