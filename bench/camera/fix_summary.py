"""One sortie of a run record, fix by fix.

Per sortie: outcome, final true error, true error at each kilometre driven,
and the share of logged poses whose true error lies inside the believed r95.
Per fix: its landmark (crater_map row), result, images used, the closest the
true path came to the landmark's TRUE rim during the fix (true crater from
crater_map_truth), and the true error at the fix's start and end.

  python bench/camera/fix_summary.py replay-lmonly-S2-01-off S2-01
"""
from __future__ import annotations

import argparse
import json

import numpy as np

import common  # noqa: F401  (puts the repo on sys.path)
from sim.terrain import DATA


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("sorties", nargs="+")
    a = ap.parse_args()
    d = DATA / "runs" / a.run
    rec = json.loads((d / "record.json").read_text())
    c = {k: i for i, k in enumerate(rec["pose_columns"])}
    ctruth = np.array(rec["crater_map_truth"])
    for sid in a.sorties:
        P = np.load(d / f"poses_{sid}.npy")
        xy, bxy, odo, r95 = P[:, [c["x"], c["y"]]], P[:, [c["bx"], c["by"]]], P[:, c["odo"]], P[:, c["r95"]]
        err = np.hypot(*(xy - bxy).T)
        ev = [e for e in rec["events"] if e.get("sortie") == sid]
        home = [e for e in ev if e["type"] == "home"]
        summ = [s for s in rec["sorties"] if s["sortie_id"] == sid][0]
        km = [err[np.searchsorted(odo, k * 1000.0)] for k in range(1, int(odo[-1] // 1000) + 1)]
        print(f"{sid}: {summ['outcome']}, {odo[-1] / 1000:.2f} km, final true error "
              f"{home[0]['true_err_m'] if home else err[-1]:.1f} m, inside r95 at {np.mean(err <= r95):.0%} of poses")
        print("  error at each km, m: " + ", ".join(f"{x:.0f}" for x in km))
        starts = {e["fix"]: e for e in ev if e["type"] == "fix_start"}
        print("  fix map_id result      img/used | closest true dist to true rim m | err start / end m")
        for e in ev:
            if e["type"] != "fix_end":
                continue
            s = starts[e["fix"]]
            t = ctruth[s["map_id"]]
            w = (odo >= s["odo"]) & (odo <= s["odo"] + e["odo_spent"])
            if not w.any():
                continue
            rim = np.hypot(*(xy[w] - t[:2]).T) - t[2] / 2
            ew = err[w]
            print(f"  {e['fix']:3d} {s['map_id']:6d} {e['result']:8s} {e['images']:4d}/{e['used']:<4d} | "
                  f"{rim.min():6.1f} (d {t[2]:.0f} m) | {ew[0]:5.1f} / {ew[-1]:5.1f}", flush=True)


if __name__ == "__main__":
    main()
