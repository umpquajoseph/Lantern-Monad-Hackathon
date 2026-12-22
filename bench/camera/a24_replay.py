"""A24's own localization test rebuilt with Lantern's camera filter: is ours as good as theirs?

A24 sec. V-C1 (Table 2, Fig. 11) and V-C2 (Table 3, Fig. 12) replay a fixed
true trajectory many times, each time adding odometry error by the motion
model (Eqs. 4-6, one bias direction per replay) and running the particle
filter on the same images. Rebuilt here:

- "traverse": A24 Table 2 "half survey": about 620 m past two landmark
  craters, a half survey of each (images 7-13 m outside the rim, 180 deg
  round it; here 10 m out, an image every 10 m, draft 4.1), straight legs
  between with no images. 100 m before the first and after the last.
- "loop": A24 Table 3 "south vA 5loop": five times round two landmarks
  about 400 m apart, 4.4 km and ten half surveys; legs carry no images
  ("connected via artificial points ... no image data at the locations
  but the error grows with the distance").
- 30 replays per case (A24 sec. V-C1: "Monte Carlo runs of 30 different
  tests"), drift 1, 2 and 3% (Fig. 11, 13).
- The true path is fixed, so each survey image is rendered once and reused
  by every replay, as A24 reuses its images.
- Filter: Lantern's CameraNav (sim/camera/), landmark-only scoring (A24
  sec. III-E2), 100 particles and Neff 50 (C23 sec. 6B). The belief starts
  at the true start with sigma0 3 m (C23 sec. 6B; A24 gives no value).
- Odometry: each 1 m true step plus A24's bias r ~ N(p d d-hat, diag(p d |d-hat|)),
  as Sortie.step.
- Map: "exact" places the landmarks at their true centres and sizes, as
  A24's simulation labels them. "lantern" adds the orbital map's error
  (sim/orbital_map.py: 2 m per axis on the centre, 2 m on the diameter,
  1-sigma, assumed), drawn per replay.

Run from the repo root:
  python bench/camera/a24_replay.py --ground dev-s89_134e-w00001-c106
Out: out/a24_replay<tag>.json and a printed table beside A24's numbers.
"""
from __future__ import annotations

import argparse
import json
import math
import time

import numpy as np

from common import OUT, flat_landmarks, survey_poses
from sim.camera import CameraNav
from sim.ground import Ground
from sim.orbital_map import map_sigmas_m
from sim.settings import CameraModel, Settings, WorldRanges

SIGMA0 = 3.0        # C23 sec. 6B
RUNS = 30           # A24 sec. V-C1
LEAD_M = 100.0      # assumed: straight drive before the first survey and after the last
# A24 Table 2 "half survey" rows (distance m, landmarks, mean, sd, max, share > 5 m) and Table 3 "south vA 5loop"
A24 = {"traverse": "Table 2 half survey, 2% drift: mean 2.1-3.8 m, sd 1.0-1.3, max 4.2-5.6, >5 m in 0-13%; "
                   "Fig. 11: 1 and 2% under 5 m in nearly all, 3% seven of 30 over 10 m",
       "loop": "Table 3 south vA 5loop, 2%: mean 13.0 m, sd 15.0, max 57.0, >5 m in 40%; "
               "Fig. 12c, 1%: never diverges"}


def pick_pair(g, lo, hi, seed=0):
    ks = flat_landmarks(g, n=60, seed=seed)
    c = g.craters
    best = None
    for i, a in enumerate(ks):
        for b in ks[i + 1:]:
            d = float(np.hypot(*(c[a, :2] - c[b, :2])))
            if lo <= d <= hi and (best is None or abs(d - (lo + hi) / 2) < best[0]):
                best = (abs(d - (lo + hi) / 2), a, b)
    if best is None:
        raise SystemExit(f"no two flat landmarks {lo}-{hi} m apart")
    return best[1], best[2]


def plan(g, a, b, kind, loops):
    """The true path: a list of ("drive", xy) waypoints and ("survey", landmark row, poses)."""
    c = g.craters
    ca, cb = c[a], c[b]
    u = (cb[:2] - ca[:2]) / np.hypot(*(cb[:2] - ca[:2]))
    ang = math.degrees(math.atan2(u[1], u[0]))
    # half survey round a: from the side facing back along the line to the side facing b
    sa = survey_poses(ca, ang + 180.0)
    sb = survey_poses(cb, ang + 180.0)
    steps = []
    if kind == "traverse":
        p0 = np.array(sa[0][:2]) - LEAD_M * u
        steps += [("start", p0), ("drive", np.array(sa[0][:2])), ("survey", 0, sa), ("drive", np.array(sb[0][:2])),
                  ("survey", 1, sb), ("drive", np.array(sb[-1][:2]) + LEAD_M * u)]
    else:
        steps.append(("start", np.array(sa[0][:2])))
        for _ in range(loops):
            steps += [("survey", 0, sa), ("drive", np.array(sb[0][:2])), ("survey", 1, sb), ("drive", np.array(sa[0][:2]))]
    return steps


def replay(nav, steps, cmap, p, rng):
    """One replay: returns final error, per-survey (error before, after), distance."""
    d_hat = np.array([math.cos(t := rng.uniform(0, 2 * math.pi)), math.sin(t)])
    true = np.array(steps[0][1], float)
    nav.start(true + rng.normal(0.0, SIGMA0, 2), SIGMA0, cmap)
    dist = 0.0
    surveys = []

    def go(to):
        nonlocal true, dist
        v = np.asarray(to, float) - true
        L = float(np.hypot(*v))
        n = max(int(math.ceil(L)), 1)
        for k in range(n):
            s = v / n
            d = float(np.hypot(*s))
            mu = p * d * d_hat
            r = rng.normal(mu, np.sqrt(np.abs(mu)))
            nav.move(*(s + r))          # odometry = true step + bias (A24 Eq. 4)
            true = true + s
            dist += d

    for st in steps[1:]:
        if st[0] == "drive":
            go(st[1])
        else:
            _, row, poses = st
            e0 = float(np.hypot(*(np.array(nav.estimate()[:2]) - true)))
            used = 0
            for q in poses:
                go(q[:2])
                used += int(nav.fix_image(q, landmark=row)["used"])
            surveys.append((e0, float(np.hypot(*(np.array(nav.estimate()[:2]) - true))), used, len(poses)))
    est = nav.estimate()
    return float(np.hypot(*(np.array(est[:2]) - true))), float(est[2]), surveys, dist


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ground", default="dev-s89_134e-w00001-c106")
    ap.add_argument("--runs", type=int, default=RUNS)
    ap.add_argument("--drift", type=float, nargs="+", default=[0.01, 0.02, 0.03])
    ap.add_argument("--kinds", nargs="+", default=["traverse", "loop"])
    ap.add_argument("--maps", nargs="+", default=["exact", "lantern"])
    ap.add_argument("--tag", default="")
    ap.add_argument("--recovery", default="none", help="Settings.filter_recovery")
    ap.add_argument("--scoring", default="landmark", choices=["landmark", "all_craters"],
                    help="Settings.fix_scoring; all_craters is told the map error of the case: none for exact")
    a = ap.parse_args()
    g = Ground.load(a.ground)
    s = Settings(filter_recovery=a.recovery, fix_scoring=a.scoring)
    cm = CameraModel()
    nav = CameraNav(g, s, np.random.default_rng(1), cm)
    cache = {}
    real = CameraNav._perceive

    def perceive(pose):
        k = tuple(np.round(pose, 6))
        if k not in cache:
            cache[k] = real(nav, pose)
        return cache[k]
    nav._perceive = perceive
    out = {"ground": a.ground, "cases": []}
    for kind in a.kinds:
        lo, hi = (330, 380) if kind == "traverse" else (380, 440)
        ia, ib = pick_pair(g, lo, hi)
        truth = g.craters[[ia, ib]].copy()
        steps = plan(g, ia, ib, kind, 5)
        print(f"{kind}: landmarks {ia} ({truth[0, 2]:.1f} m) and {ib} ({truth[1, 2]:.1f} m), "
              f"{np.hypot(*(truth[0, :2] - truth[1, :2])):.0f} m apart", flush=True)
        for mp in a.maps:
            if a.scoring == "all_craters":
                sp, sr = map_sigmas_m() if mp == "lantern" else (0.01, 0.01)
                nav.pf.prior_P = np.diag([sp ** 2, sp ** 2, sr ** 2])
            for p in a.drift:
                t0 = time.perf_counter()
                rows = []
                for k in range(a.runs):
                    rng = np.random.default_rng([k, int(p * 1000), 7])
                    nav.pf.rng = np.random.default_rng([k, int(p * 1000), 8])
                    if nav.rel is not None:
                        nav.rel.rng = nav.pf.rng
                    cmap = truth.copy()
                    if mp == "lantern":
                        r = WorldRanges()
                        px = r.orbital_dem_px_m
                        cmap[:, :2] += rng.normal(0.0, r.orbital_pos_err_px * px, (2, 2))
                        cmap[:, 2] = np.maximum(px, cmap[:, 2] + rng.normal(0.0, r.orbital_diam_err_px * px, 2))
                    fe, r95, sv, dist = replay(nav, steps, cmap, p, rng)
                    rows.append(dict(final=fe, r95=r95, surveys=sv, dist=dist))
                fe = np.array([x["final"] for x in rows])
                pull = [(e1 - e0) / max(n, 1) for x in rows for e0, e1, u, n in x["surveys"]]
                before = np.array([e0 for x in rows for e0, e1, u, n in x["surveys"]])
                after = np.array([e1 for x in rows for e0, e1, u, n in x["surveys"]])
                print(f"  {kind:8s} map {mp:7s} drift {p:.0%}: {rows[0]['dist']:.0f} m, final error mean {fe.mean():.2f} "
                      f"sd {fe.std():.2f} max {fe.max():.2f} m, >5 m {np.mean(fe > 5):.0%}, >10 m {np.mean(fe > 10):.0%}; "
                      f"per survey error {np.median(before):.1f} -> {np.median(after):.1f} m (median), "
                      f"{np.median(pull):+.2f} m per image; inside r95 {np.mean(fe <= [x['r95'] for x in rows]):.0%} "
                      f"({time.perf_counter() - t0:.0f} s)", flush=True)
                out["cases"].append(dict(kind=kind, map=mp, drift=p, rows=rows))
        print(f"  A24: {A24[kind]}", flush=True)
    (OUT / f"a24_replay{a.tag}.json").write_text(json.dumps(out))


if __name__ == "__main__":
    main()
