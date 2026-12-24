"""How often does a frame show no rim where a mapped crater should be? Sets CameraModel.joint_seen_p and joint_seen_share.

Over cached frames (perceive_track.py --turn 50) at the true pose, every mapped crater joint._empty can judge, placed
as the Scout's map has it: seen (a credible rim piece where its near rim should be) or open ground. joint_seen_p is the share seen
by range among craters seen at least once; joint_seen_share the share of craters judged MIN_LOOKS times or more that
were ever seen. Fitted on world seed 1, printed beside seeds 2 and 3.
Last line of each seed: the same test with the Scout OFF m away from its true place, which should fail far more often.

  python bench/camera/empty_ground.py
"""
import sys

import numpy as np

from track_replay import TRACKS
import common  # noqa: F401
from sim.camera.joint import JointFilter, _empty
from sim.orbital_map import map_sigmas_m, with_map_err
from sim.settings import CameraModel, Settings

MIN_LOOKS, OFF = 4, 8.0
DENS = (336, 1540)
EDGES = (3, 5, 7, 9, 11, 13, 15, 18, 22)


def looks(run, off=0.0, step=1):
    z = np.load(TRACKS / f"{run}-turn50.npz")
    F, idx, p, comp, cmap = z["frames"], z["idx"], z["pts"], z["comp"], z["cmap"]
    ps, rs = map_sigmas_m(with_map_err(Settings()))
    f = JointFilter(0.02, ps, rs, CameraModel())
    f.set_map(cmap)
    st = np.searchsorted(idx, np.arange(len(F) + 1))
    rng = np.random.default_rng(1)
    out = []
    for i in range(0, len(F), step):
        a = rng.uniform(0, 2 * np.pi)
        xy = F[i, 1:3] + off * np.array([np.cos(a), np.sin(a)])
        a, b = st[i], st[i + 1]
        marks, half = f.marks(p[a:b])
        good, _ = f.marks(p[a:b][f.credible(p[a:b], comp[a:b])])
        for c in np.flatnonzero(np.hypot(cmap[:, 0] - xy[0], cmap[:, 1] - xy[1]) < 45):
            q = np.array([*(f.mu0[c, :2] - xy), f.mu0[c, 2]])
            s, r = _empty(q, f.prior_P, F[i, 3], marks, good, half)
            if s >= 0:
                out.append((c, r, s == 0, 2 * f.mu0[c, 2]))
    return np.array(out, float)


if __name__ == "__main__":
    pat = "paper6-all-w{}-c{}-d2-n1-f108-on-r0"
    for w in sys.argv[1:] or ("1", "2", "3"):
        for off in (0.0, OFF):
            A = []
            for c in DENS:
                L = looks(pat.format(w, c), off)
                L[:, 0] += 1e6 * c
                A.append(L)
            for nm, L in (("c336", A[0]), ("c1540", A[1]), ("both", np.concatenate(A))):
                ids, inv = np.unique(L[:, 0], return_inverse=True)
                near = L[:, 1] < 13
                n = np.bincount(inv[near], minlength=len(ids))
                k = np.bincount(inv[near], weights=L[near, 2], minlength=len(ids))
                ever = (k > 0)[inv]
                m = n >= MIN_LOOKS
                print(f"seed {w} {nm} off {off:g} m: {len(L)} looks, craters judged {MIN_LOOKS}+ times {m.sum()}, ever seen "
                      f"{(k[m] > 0).mean():.2f} | seen by range, all / ever-seen: "
                      + " ".join(f"{a}-{b}: {L[q, 2].mean():.2f}/{L[q & ever, 2].mean():.2f} ({q.sum()})"
                                 for a, b in zip(EDGES[:-1], EDGES[1:]) if (q := (L[:, 1] >= a) & (L[:, 1] < b)).any()))
