"""Run sim.campaign with CameraNav's filter recovery set, leaving the campaign code untouched.

  python bench/camera/campaign_recovery.py augmented_mcl --nav camera --scouts 2 --sorties 2 --id dev-camp-camera-amcl
  python bench/camera/campaign_recovery.py none          --nav camera --scouts 2 --sorties 2 --id dev-camp-camera-a24

The first argument sets CameraModel.filter_recovery for every CameraNav the
campaign builds; the rest go to sim.campaign unchanged.
"""
from __future__ import annotations

import functools
import sys

import common  # noqa: F401  (puts the repo on sys.path)
import sim.camera.nav as nav
from sim.settings import CameraModel

if __name__ == "__main__":
    mode = sys.argv[1]
    assert mode in ("none", "augmented_mcl"), mode
    nav.CameraModel = functools.partial(CameraModel, filter_recovery=mode)
    print(f"CameraModel.filter_recovery = {nav.CameraModel().filter_recovery}", flush=True)
    sys.argv = ["sim.campaign"] + sys.argv[2:]
    import runpy
    runpy.run_module("sim.campaign", run_name="__main__")
