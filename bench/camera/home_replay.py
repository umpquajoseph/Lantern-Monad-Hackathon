"""Is it the filter or the driving? The published filter over the fix images of sorties that got home.

The true track and its images are fixed (a recorded sortie that got home at 1% drift, so its camera was
aimed at its landmarks throughout), and each replay draws new odometry error at --drift by A24 Eqs. 4-6.
A filter that fails here fails on well-aimed images; one that holds here and fails in a sortie is lost
through the driving, which steers and aims by the belief.

Each case changes the things its name lists (join with +):
  base       ParticleFilter as the sortie runs it
  exactmap   landmarks mapped at their true centre and size
  nonoise    the drift bias only (A24 Eq. 5), without the per-step noise of Eq. 6
  keepv      a particle keeps its drift rate through resampling; pf.py draws a new one
  nopass     images on passes dropped, half circles only
  passonly   images on half circles dropped
  many       1000 particles

  python bench/camera/home_replay.py cache RUN...      render the fix images (about 0.3 s each)
  python bench/camera/home_replay.py run --drift 0.02 --reps 10 base exactmap keepv
Cache: DATA/runs/pin-evidence/<run>.npz
"""
from __future__ import annotations

import argparse
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import common  # noqa: F401  (puts the repo on sys.path)
from sim.camera.pf import ParticleFilter, front_arcs
from sim.record import POSE_COLUMNS, RUNS_DIR, load
from sim.settings import CameraModel, Settings

CACHE = RUNS_DIR / "pin-evidence"
KM = (500, 1000, 2000, 3000, 4000, 5000, 6000)


class KeepV(ParticleFilter):
    """Resampled particles keep their drift rate; a jitter (1-sigma per axis, assumed) keeps the rates distinct."""
    jit = 0.002

    def resample(self):
        w = self.weights()
        cum = np.cumsum(w)
        cum[-1] = 1.0
        u = self.rng.uniform(0.0, 1.0 / self.n) + np.arange(self.n) / self.n
        idx = np.searchsorted(cum, u)
        self.b = self.b[idx].copy()
        self.v = self.v[idx] + self.rng.normal(0.0, self.jit, (self.n, 2))
        self.logw = np.zeros(self.n)
        self.n_resample += 1


def cache(run):
    from sim.camera import CameraNav
    from sim.ground import Ground
    c = {k: i for i, k in enumerate(POSE_COLUMNS)}
    r = load(run)
    P = next(iter(r["poses"].values())).astype(float)
    t0 = time.perf_counter()
    nav = CameraNav(Ground.load(r["ground"]), Settings(), np.random.default_rng(1))
    start = {e["fix"]: e for e in r["events"] if e["type"] in ("fix_start", "pass_start")}
    fr, pts = [], []
    for e in r["events"]:
        if e["type"] != "fix_image" or e["fix"] not in start:
            continue
        rs = nav._perceive(tuple(e["true"]))["rims"]
        s = start[e["fix"]]
        odo = P[min(np.searchsorted(P[:, c["t"]], e["t"]), len(P) - 1), c["odo"]]
        fr.append([odo, *e["true"], s["map_id"], s["type"] == "fix_start", e["fix"], rs.n])
        pts.append(rs.rover[:, :2])
    CACHE.mkdir(exist_ok=True)
    np.savez_compressed(CACHE / f"{run}.npz", frames=np.array(fr, float), pts=np.concatenate(pts).astype(np.float32),
                        track=P[:, [c["odo"], c["x"], c["y"]]], cmap=np.asarray(r["crater_map_start"]),
                        truth=np.asarray(r["crater_map_truth"]))
    print(run, len(fr), "images", f"{time.perf_counter() - t0:.0f} s", flush=True)


def one(a):
    run, case, drift, seed = a
    case = case.split("+")
    z = np.load(CACHE / f"{run}.npz")
    F, T, pts = z["frames"], z["track"], z["pts"]
    cut = np.r_[0, np.cumsum(F[:, 7]).astype(int)]
    M = z["truth"] if "exactmap" in case else z["cmap"]
    cm, s = CameraModel(), Settings()
    rng = np.random.default_rng([seed, 5])
    n = 1000 if "many" in case else cm.n_particles
    f = (KeepV if "keepv" in case else ParticleFilter)(n, cm.neff_thresh * n / cm.n_particles, cm.q_eps, s.drift_frac,
                                                       np.random.default_rng([seed, 6]))
    f.start(T[0, 1:] + rng.normal(0, s.dock_reg_sigma_m, 2), s.dock_reg_sigma_m)
    a0 = rng.uniform(0, 2 * np.pi)
    d_hat = np.array([np.cos(a0), np.sin(a0)])
    k = 0
    at = set(np.minimum(np.searchsorted(T[:, 0], KM), len(T) - 1).tolist())
    E, S = [], []
    for i in range(1, len(T)):
        d = T[i, 1:] - T[i - 1, 1:]
        L = float(np.hypot(*d))
        if L > 0:
            m = drift * L * d_hat
            f.move(*(d + (m if "nonoise" in case else rng.normal(m, np.sqrt(np.abs(m))))))
        while k < len(F) and F[k, 0] <= T[i, 0] + 1e-6:
            half = F[k, 5] > 0
            if F[k, 7] > 0 and not ("nopass" in case and not half) and not ("passonly" in case and half):
                c, h = M[int(F[k, 4])], F[k, 3]
                if np.hypot(*(c[:2] - f.mean())) - c[2] / 2 <= cm.gate_m:
                    f.update(pts[cut[k]:cut[k + 1]].astype(float), h, front_arcs(c[None], h))
            k += 1
        if i in at:
            E.append(np.hypot(*(f.mean() - T[i, 1:])))
            S.append(f.r95() / 2.45)
    return np.array(E), np.array(S)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cache")
    c.add_argument("runs", nargs="+")
    r = sub.add_parser("run")
    r.add_argument("cases", nargs="+")
    r.add_argument("--drift", type=float, default=0.02)
    r.add_argument("--reps", type=int, default=10)
    a = ap.parse_args()
    if a.cmd == "cache":
        for x in a.runs:
            cache(x)
        return
    runs = sorted(p.stem for p in CACHE.glob("paper5-*.npz"))
    jobs = [(x, k, a.drift, s) for k in a.cases for x in runs for s in range(a.reps)]
    with ProcessPoolExecutor(6) as ex:
        out = list(ex.map(one, jobs, chunksize=2))
    print(f"{len(runs)} tracks x {a.reps} replays, true drift {a.drift:.0%}: median error, m, at 0.5 1 2 3 4 5 6 km | "
          "over 20 m at 6 km | filter's own spread, 1-sigma per axis, m, at the same places")
    for k in a.cases:
        E = np.array([o[0] for j, o in zip(jobs, out) if j[1] == k])
        S = np.array([o[1] for j, o in zip(jobs, out) if j[1] == k])
        print(f"{k:24s}", " ".join(f"{x:6.1f}" for x in np.median(E, 0)), f"| {np.mean(E[:, -1] > 20):4.0%} |",
              " ".join(f"{x:4.1f}" for x in np.median(S, 0)), flush=True)


if __name__ == "__main__":
    main()
