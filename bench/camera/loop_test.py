"""One fix survey with the Scout in the loop: it drives and aims by its own belief, which each image moves.

Landmarks are ones paper5 sorties took half circles at, on their real, crowded ground, mapped as the Scout has
them, its errors scaled to Settings.map_err_px. The belief starts e off the truth in a random direction, the cloud with 1-sigma
--sigma per axis (a published sortie's at a fix is 2 to 3.3 m). The Scout drives the half circle of
docs/spec.md step 4 round the landmark by its belief, with true drift --drift, an image every 10 m, through the
same CameraNav calls as a sortie. No lidar: the true path may cross a crater a sortie would go round.

Each case is a list of Settings, NAME=VALUE joined by commas; "base" is the published method.

  python bench/camera/loop_test.py --errs 3 6 10 --n 6 base fix_follow=circle,fix_rims=seen,filter_spread=matched
"""
from __future__ import annotations

import argparse
import math
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

import common  # noqa: F401
from sim.campaign import settings_with
from sim.record import load

RUNS = ("paper5-w1-c336-d1-n1-f108-on-r0", "paper5-w2-c336-d1-n1-f108-on-r0",
        "paper5-w1-c1540-d1-n1-f108-on-r0", "paper5-w2-c1540-d1-n1-f108-on-r0")
EPS = 1e-9


def survey(nav, s, cmap, truth, q, e, sigma, drift, seed):
    """(error after the survey, share of images used, error of the landmark's centre as last seen or nan)."""
    rng = np.random.default_rng([seed, int(q), int(10 * e)])
    c, d = cmap[q, :2], cmap[q, 2]
    r = d / 2 + s.fix_survey_offset_m
    th0, ang, bias = rng.uniform(0, 2 * np.pi, 3)
    b0 = c + r * np.array([math.cos(th0), math.sin(th0)])
    true = b0 - e * np.array([math.cos(ang), math.sin(ang)])
    nav.rng = np.random.default_rng([seed, 1])
    nav.pf.rng = np.random.default_rng([seed, 2])
    nav.start(b0, sigma, cmap)
    nav.scored = None
    est = lambda: np.array(nav.estimate()[:2])  # noqa: E731
    dirn = np.array([math.cos(bias), math.sin(bias)])

    def drive(p):
        nonlocal true
        while True:
            v = p - est()
            L = float(np.hypot(*v))
            if L < 0.05:
                return
            st = v / L * min(L, s.step_m)
            m = drift * float(np.hypot(*st)) * dirn
            true = true + st - rng.normal(m, np.sqrt(np.abs(m)))
            nav.move(*st)

    seen, used, n = None, 0, 0
    if s.fix_follow != "belief":
        b = est()
        seen = nav.seek((*true, math.atan2(*(c - b)[::-1])), q)
    for k in range(int(math.pi * r / s.fix_survey_spacing_m) + 1):
        cc = seen if s.fix_follow == "circle" and seen is not None else c
        th = th0 + k * s.fix_survey_spacing_m / r
        drive(cc + r * np.array([math.cos(th), math.sin(th)]))
        b = est()
        at = seen if seen is not None else c
        res = nav.fix_image((*true, math.atan2(*(at - b)[::-1])), q, **({} if seen is None else {"seen": seen}))
        if res.get("seen") is not None:
            seen = res["seen"]
        elif seen is not None:
            seen = seen + est() - b
        used += res["used"]
        n += 1
    miss = np.nan if seen is None else float(np.hypot(*(seen - est() - (truth[q, :2] - true))))
    return float(np.hypot(*(est() - true))), used / n, miss


def job(a):
    from sim.camera import CameraNav
    from sim.ground import Ground
    run, case, errs, n, sigma, drift, reps = a
    s = settings_with([] if case == "base" else case.split(","))
    rec = load(run)
    cmap, truth = np.asarray(rec["crater_map_start"], float), np.asarray(rec["crater_map_truth"], float)
    cmap = truth + (cmap - truth) * s.map_err_px / rec["settings"].get("map_err_px", 1.0)     # paper5's was 1 px
    ids = list(dict.fromkeys(int(e["map_id"]) for e in rec["events"] if e["type"] == "fix_start"))
    ids = np.random.default_rng(4).permutation(ids)[:n]
    nav = CameraNav(Ground.load(rec["ground"]), s, np.random.default_rng(1))
    return [(case, run, e, *survey(nav, s, cmap, truth, q, e, sigma, drift, k)) for e in errs for q in ids
            for k in range(reps)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="+")
    ap.add_argument("--errs", type=float, nargs="+", default=[3.0, 6.0, 10.0])
    ap.add_argument("--n", type=int, default=6, help="landmarks per ground")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--sigma", type=float, default=2.5)
    ap.add_argument("--drift", type=float, default=0.02)
    ap.add_argument("--procs", type=int, default=3)
    a = ap.parse_args()
    t0 = time.perf_counter()
    jobs = [(r, c, a.errs, a.n, a.sigma, a.drift, a.reps) for c in a.cases for r in RUNS]
    with ProcessPoolExecutor(a.procs) as ex:
        out = [x for o in ex.map(job, jobs) for x in o]
    print(f"{len(out)} surveys, {time.perf_counter() - t0:.0f} s. Error after the survey: median, 90th percentile, "
          "share over 6 m | images used | landmark's seen centre over 3 m off, or never seen")
    for c in a.cases:
        print(c)
        for dens in ("c336", "c1540"):
            for e in a.errs:
                x = np.array([o[3:] for o in out if o[0] == c and dens in o[1] and o[2] == e])
                print(f"  {dens:6s} start {e:4g} m  {np.median(x[:, 0]):5.1f} {np.percentile(x[:, 0], 90):5.1f} "
                      f"{np.mean(x[:, 0] > 6):4.0%} | {np.mean(x[:, 1]):4.0%} | {np.mean(x[:, 2] > 3):4.0%} "
                      f"{np.mean(np.isnan(x[:, 2])):4.0%}", flush=True)


if __name__ == "__main__":
    main()
