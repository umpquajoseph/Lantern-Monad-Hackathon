"""How often a mapped crater close ahead shows no rim, from the true pose and from wrong ones.

The all-crater filter's missing-rim evidence (CameraModel.joint_p_miss) weighs a hypothesis by this share. At the
true pose it is the chance of a miss; at a wrong pose, the chance that a crater expected there is not shown.
Their log ratio is what one missing rim says. Frames: bench/camera/perceive_track.py. A frame counts a crater by
the rule of sim/camera/joint.py _missing, with the Scout's position known, at the map error of compare.py.

  python bench/recovery/miss_rate.py <run> ...
"""
import sys

import numpy as np

from compare import S0, SIG, SIG_R, load
from sim.camera.joint import JointFilter
from sim.settings import CameraModel


def main():
    cm = CameraModel()
    f = JointFilter(S0.drift_frac, SIG, SIG_R, cm)
    lo, hi = cm.reloc_see_m
    ch = np.cos(np.radians(cm.reloc_see_deg))
    sd = np.hypot(SIG, SIG_R)
    tol = max(2 * np.hypot(sd, cm.joint_piece_rms_m[-1][1]), 2.0)
    rng = np.random.default_rng(0)
    for run in sys.argv[1:]:
        z = load(run)
        F, st, M = z["frames"], z["st"], z["cmap"]
        N = {}
        for k in range(len(F)):
            a, b, h = st[k], st[k + 1], F[k, 3]
            pc = f.pieces(z["pts"][a:b], z["comp"][a:b]) if b > a else []
            c, s = np.cos(h), np.sin(h)
            P = np.concatenate([p[:K] for p, K, _, _ in pc]) @ np.array([[c, s], [-s, c]]) if pc else np.zeros((0, 2))
            for off in (0, 5, 10, 20, 40):
                t = rng.uniform(0, 2 * np.pi)
                x = F[k, 1:3] + off * np.array([np.cos(t), np.sin(t)])
                q = M[:, :2] - x
                D = np.hypot(*q.T)
                e = D - M[:, 2] / 2
                for j in np.flatnonzero((e - sd >= lo) & (e + sd <= hi) & (q @ [c, s] >= D * ch)):
                    shown = len(P) and np.abs(np.hypot(*(P - q[j]).T) - M[j, 2] / 2).min() <= tol
                    kind = "fix" if F[k, 4] else "drive"
                    n = N.setdefault((off, kind), [0, 0, {}])
                    n[0] += 1
                    n[1] += not shown
                    n[2].setdefault(j, []).append(not shown)
        for (off, kind), (n, m, by) in sorted(N.items()):
            v = [x for x in by.values() if len(x) > 1]
            same = np.mean([np.mean(x) for x in v if x[0]]) if any(x[0] for x in v) else np.nan
            print(f"{run} {off:2d} m off {kind:5s}: {n:5d} craters expected, not shown {m / n:.0%}; "
                  f"after a first miss the same crater is missed {same:.0%} of its looks", flush=True)


if __name__ == "__main__":
    main()
