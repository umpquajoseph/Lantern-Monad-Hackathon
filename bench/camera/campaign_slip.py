"""Run sim.campaign with the world's odometry slip set to a given value, leaving the campaign code untouched.

A diagnostic: the same world, ground, seeds and filter, with only the truth's
slip (WorldRanges.drift_frac, drawn per world from the draft's 1-4%) replaced.

  python bench/camera/campaign_slip.py 0.02 --nav camera --scouts 2 --sorties 2 --id dev-camp-camera-slip020

The first argument is the slip; the rest go to sim.campaign unchanged.
"""
from __future__ import annotations

import sys

import common  # noqa: F401  (puts the repo on sys.path)
import sim.sortie as sortie

if __name__ == "__main__":
    slip = float(sys.argv[1])
    init = sortie.World.__init__

    def patched(self, *a, **k):
        init(self, *a, **k)
        print(f"world drift_frac {self.w.draws['drift_frac']:.4f} -> {slip:.4f}", flush=True)
        self.w.draws["drift_frac"] = slip

    sortie.World.__init__ = patched
    sys.argv = ["sim.campaign"] + sys.argv[2:]
    import runpy
    runpy.run_module("sim.campaign", run_name="__main__")
