"""Replay camera filters over the cached frames of recorded sorties (perceive_track.py).

The true track and its images are fixed; each replay draws new odometry error by A24's motion
model (Eqs. 4-6: bias of --drift times the distance in one direction per replay, plus noise), as
Sortie.step. Open loop: the Scout does not steer by the belief, so the camera sees what a Scout
on that track sees.

  python bench/camera/track_replay.py --runs w1-c336 w2-c336 --drift 0.02 --reps 10 \\
      --case base --case all:fix_scoring=all_craters [--wander 200]
"""
from __future__ import annotations

import argparse
import dataclasses
import os
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np

import common  # noqa: F401
from common import cm_overrides
from sim.camera.joint import JointFilter
from sim.camera.pf import ParticleFilter, front_arcs
from sim.orbital_map import map_sigmas_m, with_map_err
from sim.settings import CameraModel, Settings
from sim.terrain import DATA

TRACKS = DATA / "camera_bench" / "tracks"


def views_of(F, views):
    """Which cached frames the Scout takes. ahead: the frame ahead only; fix: turned frames at fix images
    (Settings.fix_wide_deg); all: turned frames at every spot."""
    if F.shape[1] < 7:
        return np.ones(len(F), bool)
    return (F[:, 6] == 0) | ((views == "all") | ((views == "fix") & (F[:, 4] > 0)))


def one(z, cm, drift, seed, wander, trace=False, views="ahead"):
    s = Settings(map_err_px=float(z.get("map_err_px", 1.0)))      # tracks cached before the setting carried 1 px
    pos_sigma, rad_sigma = map_sigmas_m(with_map_err(s))
    F, pts, comp, cmap = z["frames"], z["pts"], z["comp"], z["cmap"]
    st = z["st"]
    rng = np.random.default_rng([seed, 5])
    joint = cm.fix_scoring == "all_craters"
    if joint:
        f = JointFilter(s.drift_frac, pos_sigma, rad_sigma, cm)
        f.set_map(cmap)
    else:
        f = ParticleFilter(cm.n_particles, cm.neff_thresh, cm.q_eps, s.drift_frac, np.random.default_rng([seed, 6]))
    T = z["track"]
    f.start(T[0, 1:] + rng.normal(0, 2.0, 2), 2.0)
    ang = rng.uniform(0, 2 * np.pi)
    use = views_of(F, views)
    k, err, inside, lost = 0, [], [], None
    ns = 0
    for i in range(1, len(T)):
        d = T[i, 1:] - T[i - 1, 1:]
        L = float(np.hypot(*d))
        if L > 0:
            if wander:
                ang += rng.normal(0, np.sqrt(2 * L / wander))
            m = drift * L * np.array([np.cos(ang), np.sin(ang)])
            f.move(*(d + rng.normal(m, np.sqrt(np.abs(m)))))
        while k < len(F) and F[k, 0] <= T[i, 0] + 1e-6:
            a, b = st[k], st[k + 1]
            h = F[k, 3]
            if use[k] and (b > a or cm.joint_empty):
                if joint:
                    f.update_all(pts[a:b], comp[a:b], h)
                    ns += 1
                elif F[k, 4] and F[k, 5] >= 0:
                    c = cmap[int(F[k, 5])]
                    v = c[:2] - f.mean()
                    if np.hypot(*v) - c[2] / 2 <= cm.gate_m:
                        f.update(pts[a:b], h, front_arcs(c[None], h))
                        ns += 1
            k += 1
        if i % 10 == 0 or i == len(T) - 1:
            e = float(np.hypot(*(f.mean() - T[i, 1:])))
            err.append((T[i, 0], e))
            inside.append(e <= np.hypot(f.r95(), 0 if joint else 5.47))
            if lost is None and e > 20:
                lost = T[i, 0]
    E = np.array(err)
    return dict(final=E[-1, 1], med=np.median(E[:, 1]), p95=np.percentile(E[:, 1], 95), inside=np.mean(inside),
                lost=lost, n=ns, trace=E)


@lru_cache(2)
def track(run, pattern):
    with np.load(TRACKS / f"{pattern.format(run)}.npz") as zz:
        z = {k: zz[k] for k in zz.files}
    z["st"] = np.searchsorted(z["idx"], np.arange(len(z["frames"]) + 1))
    return z


def _job(x):
    run, pattern, cm, p, k, wander, views = x
    return one(track(run, pattern), cm, p, k, wander, views=views)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", default=["w1-c336"])
    ap.add_argument("--pattern", default="paper5-{}-d1-n1-f108-on-r0")
    ap.add_argument("--drift", type=float, nargs="+", default=[0.02])
    ap.add_argument("--reps", type=int, default=6)
    ap.add_argument("--wander", type=float, default=0.0, help="m; the bias direction random-walks with this correlation "
                    "distance (0: fixed for the replay, A24)")
    ap.add_argument("--case", action="append", default=[], help="name[@ahead|fix|all][:field=value,...] of CameraModel; "
                    "@: which cached frames the Scout takes (views_of)")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    pool = ProcessPoolExecutor(a.workers)
    for run in a.runs:
        for case in a.case:
            name, _, kv = case.partition(":")
            label, _, views = name.partition("@")
            cm = cm_overrides(CameraModel(), [])
            if kv:
                kw = {}
                for it in kv.split(","):
                    k, v = it.split("=")
                    cur = getattr(cm, k)
                    kw[k] = v if isinstance(cur, str) else v in ("1", "true") if isinstance(cur, bool) else type(cur)(float(v))
                cm = dataclasses.replace(cm, **kw)
            for p in a.drift:
                t0 = time.perf_counter()
                R = list(pool.map(_job, [(run, a.pattern, cm, p, k, a.wander, views or "ahead") for k in range(a.reps)]))
                g = lambda k: np.array([x[k] for x in R], float)
                L = [x["lost"] for x in R]
                print(f"{run:9s} {p:.0%} {name:14s} final med {np.median(g('final')):6.1f} max {g('final').max():6.1f} | "
                      f"track med {np.median(g('med')):5.1f} p95 {np.median(g('p95')):6.1f} | past 20 m "
                      f"{sum(x is not None for x in L)}/{a.reps} | in bound {g('inside').mean():.0%} | "
                      f"{(time.perf_counter() - t0) / a.reps:.1f} s", flush=True)


if __name__ == "__main__":
    main()
