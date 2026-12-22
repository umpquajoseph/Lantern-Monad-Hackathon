"""The published filter, the relocation filter and the all-crater filter on the same images and drift.

Frames cached by bench/camera/perceive_track.py; each replay draws new odometry error by A24 Eqs. 4-6, the
same draw for every filter. The cached maps carry 2 m of error per axis; the error is scaled to the error the
sim's map carries now (Settings, orbital_map.with_map_err). Open loop: the Scout does not steer by the belief.

  python bench/recovery/compare.py <run> <drift> <reps> <case> ...
  case: a24 | reloc | joint, with :field=value,... of CameraModel, or told=<drift rate the filter assumes>
  (default Settings.drift_frac)
"""
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

for _k in ("NUMBA_NUM_THREADS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_k, "4")
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sim.camera.joint import JointFilter  # noqa: E402
from sim.camera.pf import ParticleFilter, front_arcs  # noqa: E402
from sim.camera.relocate import Relocator  # noqa: E402
from sim.orbital_map import landmark_r95_m, landmark_sigma_m, map_sigmas_m, with_map_err  # noqa: E402
from sim.settings import CameraModel, Settings  # noqa: E402
from sim.terrain import DATA  # noqa: E402

S0 = Settings()
W = with_map_err(S0)
SIG, SIG_R = map_sigmas_m(W)


def load(run):
    with np.load(DATA / "camera_bench" / "tracks" / f"paper5-{run}-d1-n1-f108-on-r0.npz") as zz:
        z = {k: zz[k] for k in zz.files}
    z["st"] = np.searchsorted(z["idx"], np.arange(len(z["frames"]) + 1))
    e = z["cmap"] - z["cmap_truth"]
    z["cmap"] = z["cmap_truth"] + e * (np.array([SIG, SIG, 2 * SIG_R]) / 2.0)
    return z


def one(z, kind, cm, drift, seed, told):
    F, pts, comp, M, st, T = (z[k] for k in ("frames", "pts", "comp", "cmap", "st", "track"))
    rng, frng = np.random.default_rng([seed, 5]), np.random.default_rng([seed, 6])
    x0 = T[0, 1:] + rng.normal(0, 2.0, 2)
    tie = 0.0 if kind == "joint" else landmark_r95_m(W)
    if kind == "joint":
        f = JointFilter(told, SIG, SIG_R, cm)
        f.set_map(M)
        f.start(x0, 2.0)
    elif kind == "reloc":
        f = Relocator(cm, told, landmark_sigma_m(W), frng)
        f.start(x0, 2.0, M)
    else:
        f = ParticleFilter(cm.n_particles, cm.neff_thresh, cm.q_eps, told, frng)
        f.start(x0, 2.0)
    ang, k, E, R = rng.uniform(0, 2 * np.pi), 0, [], []
    for i in range(1, len(T)):
        d = T[i, 1:] - T[i - 1, 1:]
        L = float(np.hypot(*d))
        if L > 0:
            m = drift * L * np.array([np.cos(ang), np.sin(ang)])
            f.move(*(d + rng.normal(m, np.sqrt(np.abs(m)))))
        while k < len(F) and F[k, 0] <= T[i, 0] + 1e-6:
            a, b, h = st[k], st[k + 1], F[k, 3]
            if kind == "joint":
                if b > a or cm.missing_rims:
                    f.update_all(pts[a:b], comp[a:b], h)
            elif kind == "reloc":
                f.update(pts[a:b].astype(float), comp[a:b], h)
            elif b > a and F[k, 4] and F[k, 5] >= 0:
                c = M[int(F[k, 5])]
                if np.hypot(*(c[:2] - f.mean())) - c[2] / 2 <= cm.gate_m:
                    f.update(pts[a:b], h, front_arcs(c[None], h))
            k += 1
        if i % 10 == 0 or i == len(T) - 1:
            E.append(float(np.hypot(*(f.mean() - T[i, 1:]))))
            R.append(float(np.hypot(f.r95(), tie)))
    return np.array(E), np.array(R)


def main():
    run, drift, reps = sys.argv[1], float(sys.argv[2]), int(sys.argv[3])
    z = load(run)
    for case in sys.argv[4:]:
        kind, _, kv = case.partition(":")
        cm = CameraModel()
        told = S0.drift_frac
        if "told=" in kv:
            told = float(kv.split("told=")[1].split(",")[0])
            kv = ",".join(x for x in kv.split(",") if not x.startswith("told="))
        cm = replace(cm, **{k: type(getattr(cm, k))(float(v)) for k, v in (x.split("=") for x in kv.split(",") if x)})
        t0 = time.perf_counter()
        res = [one(z, kind, cm, drift, s, told) for s in range(reps)]
        E, R = np.concatenate([e for e, _ in res]), np.concatenate([r for _, r in res])
        print(f"{run} {drift:.0%} {case:24s} end " + " ".join(f"{e[-1]:5.1f}" for e, _ in res)
              + " | worst " + " ".join(f"{e.max():4.0f}" for e, _ in res)
              + f" | p50 {np.median(E):.1f} p95 {np.percentile(E, 95):.1f} | over 10 m {np.mean(E > 10):.0%} | in bound "
              f"{np.mean(E <= R):.0%}, bound p50 {np.median(R):.0f} p95 {np.percentile(R, 95):.0f} | "
              f"{(time.perf_counter() - t0) / reps:.0f} s each", flush=True)


if __name__ == "__main__":
    main()
