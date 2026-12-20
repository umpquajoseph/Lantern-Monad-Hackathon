"""One sortie with no position fix, to show the true wheel drift alone.

    python bench/drift/nofix.py --id driftfix-nofix-after --ground dev-s89_134e-w00001-c336 --seed 1 \
        --set true_drift_frac=0.02 --set fix_spacing_m=1000000

Runs sim.campaign (one Scout, one sortie, stand-in navigation) with every
fix out of reach: the stand-in's images correct nothing (StandinNav.fix_image
returns used False), so neither half circles nor passes move the belief, and
with fix_spacing_m set far beyond a sortie no fix falls due. The belief is
then pure dead reckoning and its distance from the truth is the drift.
The other arguments go to sim.campaign unchanged. Plot with
bench/drift/plot_nofix.py.
"""
import sys
import time

from sim import campaign
from sim.nav_standin import StandinNav


def no_fix(self, pose_true, landmark=None):
    t0 = time.perf_counter()
    seen = self._in_view(pose_true)
    return {"rims": int(len(seen)), "used": False, "matched": [], "sightings": self._sightings(pose_true, seen),
            "thumb": None, "seconds": time.perf_counter() - t0}


StandinNav.fix_image = no_fix
sys.argv = [sys.argv[0], "--nav", "standin", "--scouts", "1", "--sorties", "1", *sys.argv[1:]]
campaign.main()
