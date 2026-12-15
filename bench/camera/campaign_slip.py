"""Run sim.campaign with the world's odometry slip and/or the filter's assumed drift replaced, leaving the
campaign code untouched.

A diagnostic: the same world, ground, seeds and filter update, with only
- the truth's slip (WorldRanges.drift_frac, drawn per world from the draft's 1-4%), and/or
- the drift rate CameraNav's particle filter spreads by (Settings.drift_frac, 2%)
replaced.

  python bench/camera/campaign_slip.py 0.02 default --nav camera --scouts 2 --sorties 2 --id dev-camp-camera-slip020
  python bench/camera/campaign_slip.py world 0.0385 --nav camera --scouts 2 --sorties 2 --id dev-camp-camera-pf0385

The first argument is the world's slip ("world": keep the draw), the second the
filter's drift ("default": Settings.drift_frac); the rest go to sim.campaign unchanged.
"""
from __future__ import annotations

import sys

import common  # noqa: F401  (puts the repo on sys.path)
import sim.camera.nav as nav
import sim.sortie as sortie

if __name__ == "__main__":
    slip, pf_drift = sys.argv[1], sys.argv[2]
    if slip != "world":
        init = sortie.World.__init__

        def patched(self, *a, **k):
            init(self, *a, **k)
            print(f"world drift_frac {self.w.draws['drift_frac']:.4f} -> {float(slip):.4f}", flush=True)
            self.w.draws["drift_frac"] = float(slip)

        sortie.World.__init__ = patched
    if pf_drift != "default":
        PF = nav.ParticleFilter

        class FilterDrift(PF):
            def __init__(self, n, neff_thresh, q_eps, drift_frac, rng, *a, **k):
                super().__init__(n, neff_thresh, q_eps, float(pf_drift), rng, *a, **k)

        nav.ParticleFilter = FilterDrift
        print(f"filter drift_frac -> {float(pf_drift):.4f}", flush=True)
    sys.argv = ["sim.campaign"] + sys.argv[3:]
    import runpy
    runpy.run_module("sim.campaign", run_name="__main__")
