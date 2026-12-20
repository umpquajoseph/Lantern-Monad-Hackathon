"""One drive with no position fix, to show the true wheel drift alone.

    python bench/drift/nofix.py --id driftfix-nofix-after --ground dev-s89_134e-w00001-c336 --seed 1 \
        --drift 0.02 --out 1500

The Scout (stand-in navigation) drives a route on its map from the dock to
the farthest survey block within --out metres and back to the believed
dock, with Sortie.follow and goto as a sortie drives. Every fix is out of
reach: the stand-in's images correct nothing (StandinNav.fix_image returns
used False), and fix_spacing_m is set beyond the drive so none falls due.
The belief is then pure dead reckoning and its distance from the truth is
the drift. The battery rule is off (the Scout counts as returning), as it
would only end the drive. Writes a run record; plot with
bench/drift/plot_nofix.py.
"""
import argparse
import dataclasses
import time

import numpy as np

from sim.nav_standin import StandinNav
from sim.settings import Settings
from sim.sortie import HOME, OUT, World, Sortie


def no_fix(self, pose_true, landmark=None):
    t0 = time.perf_counter()
    seen = self._in_view(pose_true)
    return {"rims": int(len(seen)), "used": False, "matched": [], "sightings": self._sightings(pose_true, seen),
            "thumb": None, "seconds": time.perf_counter() - t0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", required=True)
    ap.add_argument("--ground", default="dev-s89_134e-w00001-c336")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--drift", type=float, default=0.02)
    ap.add_argument("--out", type=float, default=1500.0, help="farthest block distance from the dock, m")
    a = ap.parse_args()
    StandinNav.fix_image = no_fix
    s = Settings()
    kw = {"fix_spacing_m": 1e6}
    if any(f.name == "true_drift_frac" for f in dataclasses.fields(s)):
        kw["true_drift_frac"] = a.drift
    s = dataclasses.replace(s, **kw)
    W = World(a.ground, a.seed, s, "standin", a.id)
    rng = np.random.default_rng(np.random.SeedSequence([a.seed, 0, 1]))
    so = Sortie(W, "S1", "S1-01", 0.0, s.battery_kwh * 1000.0, rng)
    so.returning = True
    blk = max((b for b in W.blocks if b["dist_m"] <= a.out), key=lambda b: b["dist_m"])
    goal = np.array(W.know.lanes(blk, s.survey_line_spacing_m, so.believed())[0][0])
    so.ev("sortie_start", battery_wh=so.energy, believed=so.believed(), true=so.true, tasks=[])
    so.pose_row()
    so.activity = OUT
    so.follow(so.plan_route(so.believed(), goal), "out")
    so.activity = HOME
    so.follow(so.plan_route(so.believed(), W.dock_map), "home")
    so.goto(W.dock_map, tol=1.0, max_m=200.0)
    err = float(np.hypot(*(so.true - W.dock_true)))
    so.ev("home", true_err_m=err, energy_wh=so.energy, outcome="lost" if err > s.dock_find_m else "home",
          reserve_used_wh=0.0)
    so.pose_row()
    W.rec.poses[so.id] = so.poses
    W.rec.readings[so.id] = so.readings
    summ = {"sortie_id": so.id, "scout": "S1", "outcome": "lost" if err > s.dock_find_m else "home",
            "odo_m": so.odo, "slip": so.slip, "fixes": so.fix_no}
    if hasattr(so, "drift_dir"):
        summ.update(drift_dir_deg=W.drift_dirs[so.id], drift_sum_m=so.drift_sum.tolist())
    W.rec.sorties.append(summ)
    print(summ, f"end error {err:.1f} m", W.rec.write())


if __name__ == "__main__":
    main()
