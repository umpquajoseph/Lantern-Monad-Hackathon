"""Replay a recorded sortie's cached frames through the position filter, without driving.

  python bench/recovery/replay.py stats            how well rims fit the map at the truth and off it
  python bench/recovery/replay.py run <mode> ...   filter error along each cached sortie

The path is the recorded one (open loop): the filter does not steer, so this
measures what the images hold, not whether a Scout gets home.
"""
from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

for _k in ("NUMBA_NUM_THREADS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_k, "2")
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sim.camera.pf import ParticleFilter, arc_distance, front_arcs  # noqa: E402
from sim.camera.relocate import Relocator  # noqa: E402
from sim.orbital_map import landmark_r95_m, landmark_sigma_m  # noqa: E402
from sim.record import RUNS_DIR  # noqa: E402
from sim.settings import CameraModel  # noqa: E402

RUNS = [f"paper5-w{s}-c{c}-d2-n1-f108-on-r0" for s in (1, 2) for c in (336, 1540)]
MAP_SIGMA = landmark_sigma_m()       # the cached sorties are of paper5, whose map error was 2 m per axis
F = {k: i for i, k in enumerate(["odo", "x", "y", "h", "dx", "dy", "fix", "lm", "bx", "by", "r95", "n"])}


def cached(run):
    z = np.load(RUNS_DIR / "recover-cache" / f"{run}.npz")
    fr = z["frames"]
    cut = np.concatenate([[0], np.cumsum(fr[:, F["n"]]).astype(int)])
    allp = z["pts"]         # an npz member is unpacked again at every access
    return fr, [allp[a:b] for a, b in zip(cut[:-1], cut[1:])], z["map"], z["truth"], z["dock"]


def world(p, h):
    c, s = np.cos(h), np.sin(h)
    return p[:, :2] @ np.array([[c, s], [-s, c]])


def stats():
    rng = np.random.default_rng(0)
    for run in RUNS:
        try:
            fr, pts, M, T, _ = cached(run)
        except FileNotFoundError:
            continue
        print(run)
        for kind in (0, 1):
            for rmax in (10.0, 20.0):
                res = {0: [], 10: [], 30: []}
                npt = []
                for f, p in zip(fr, pts):
                    if int(f[F["fix"]]) != kind:
                        continue
                    p = p[np.hypot(p[:, 0], p[:, 1]) <= rmax]
                    npt.append(len(p))
                    if len(p) < 20:
                        continue
                    p = p[rng.choice(len(p), min(len(p), 80), replace=False)]
                    w = world(p, f[F["h"]])
                    for off in res:
                        a = rng.uniform(0, 2 * np.pi)
                        c = f[1:3] + off * np.array([np.cos(a), np.sin(a)])
                        near = M[np.hypot(*(M[:, :2] - c).T) < 45]
                        if not len(near):
                            continue
                        d, _ = arc_distance(w + c, front_arcs(near, f[F["h"]]))
                        res[off].append(np.mean(d < 3.0))
                npt = np.array(npt)
                print(f"  {'fix  ' if kind else 'drive'} rmax {rmax:.0f}: frames {len(npt)}, with 20+ points {np.mean(npt >= 20):.0%}; "
                      "share of points within 3 m of a mapped front rim, mean, and frames over half: "
                      + "; ".join(f"{o} m off {np.mean(v):.2f} {np.mean(np.array(v) > .5):.0%}" for o, v in res.items()))


class A24:
    """CameraNav's use of the filter (nav.py fix_image), recovery setting as given."""

    def __init__(self, cm, rng, M, dock, recovery="none"):
        self.pf = ParticleFilter(cm.n_particles, cm.neff_thresh, cm.q_eps, 0.02, rng, recovery,
                                 cm.amcl_alpha_slow, cm.amcl_alpha_fast)
        self.M, self.cm = M, cm
        self.pf.start(dock, 2.0)
        self.move = self.pf.move

    def image(self, p, h, fix, lm):
        if not fix or not len(p) or lm < 0:
            return
        m, c = self.pf.mean(), self.M[lm]
        v = c[:2] - m
        D = np.hypot(*v)
        brg = abs((np.arctan2(v[1], v[0]) - h + np.pi) % (2 * np.pi) - np.pi)
        if D - c[2] / 2 <= self.cm.gate_m and D > c[2] / 2 and brg <= np.pi / 6 + np.arcsin(min(c[2] / 2 / D, 1)):
            self.pf.update(p[:, :2].astype(float), h, front_arcs(c[None], h))

    def est(self):
        return self.pf.mean(), float(np.hypot(self.pf.r95(), landmark_r95_m()))


class Reloc:
    def __init__(self, cm, rng, M, dock, drive=True):
        self.r = Relocator(cm, 0.02, MAP_SIGMA, rng)
        self.r.start(dock, 2.0, M)
        self.move, self.drive = self.r.move, drive

    def image(self, p, h, fix, lm):
        if fix or self.drive:
            self.r.update(p[:, :2].astype(float), p[:, 2], h)

    def est(self):
        return self.r.mean(), float(np.hypot(self.r.r95(), landmark_r95_m()))


def run(modes, kv):
    """One process per sortie, two threads each (NUMBA_NUM_THREADS), so four sorties replay at once."""
    with ProcessPoolExecutor(int(os.environ.get("PROCS", 1))) as ex:
        for out in ex.map(run_one, RUNS, [modes] * 4, [kv] * 4):
            print(out, flush=True)


def run_one(name, modes, kv):
    seeds = int(kv.pop("seeds", 3))
    lines = []
    fr, pts, M, T, dock = cached(name)
    for spec in modes:           # mode, or mode:name=value,name=value for CameraModel fields
        mode, _, over = spec.partition(":")
        over = {**kv, **dict(x.split("=") for x in over.split(",") if x)}
        cm = replace(CameraModel(), **{k: tuple(map(float, v.split("_"))) if "_" in v else type(getattr(CameraModel(), k))(float(v)) for k, v in over.items()})
        E, R = [], []
        t0 = time.perf_counter()
        for sd in range(seeds):
            rng = np.random.default_rng(sd)
            f = {"a24": lambda: A24(cm, rng, M, dock), "amcl": lambda: A24(cm, rng, M, dock, "augmented_mcl"),
                 "reloc": lambda: Reloc(cm, rng, M, dock), "relocfix": lambda: Reloc(cm, rng, M, dock, False)}[mode]()
            e, r = [], []
            for g, p in zip(fr, pts):
                f.move(g[F["dx"]], g[F["dy"]])
                f.image(p, g[F["h"]], g[F["fix"]] > 0, int(g[F["lm"]]))
                m, b = f.est()
                e.append(np.hypot(*(m - g[1:3])))
                r.append(b)
            E.append(e)
            R.append(r)
        E, R = np.array(E), np.array(R)
        km = [int(np.searchsorted(fr[:, 0], k * 1000)) for k in range(1, 8) if k * 1000 < fr[-1, 0]] + [len(fr) - 1]
        lines.append(f"{name[7:15]} {spec:34s} km " + " ".join(f"{np.median(E[:, k]):4.0f}" for k in km)
              + " | end " + " ".join(f"{x:4.0f}" for x in E[:, -1]) + f" | err p50 {np.median(E):.1f} p95 {np.percentile(E, 95):.1f}"
              + f" | in bound {np.mean(E <= R):.0%}, bound p50 {np.median(R):.0f} p95 {np.percentile(R, 95):.0f} | {time.perf_counter() - t0:.0f} s")
    return "\n".join(lines)


if __name__ == "__main__":
    if sys.argv[1] == "stats":
        stats()
    else:
        run([a for a in sys.argv[2:] if "=" not in a or ":" in a], dict(a.split("=") for a in sys.argv[2:] if "=" in a and ":" not in a))
