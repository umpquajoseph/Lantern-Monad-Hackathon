"""The most map refinement (docs/spec.md step 8) could do for a later sortie: single sorties on a map
that already holds, near their true places, the craters earlier sorties drove past.

Every crater the orbital map lacks whose near rim came within NEAR_M of the true track of any other
home sortie of --prior on the same world joins the map, with the orbital map's own error drawn anew
(Settings.map_err_px). No dock could do better: it needs two sightings, it misses some, and it adds
false ones. The harness reads the true craters to build this map; the Scout only gets the map.
--none runs the same sortie on the orbital map.

    python -m bench.refine.ceiling --prior paper6-all --name ceil6 --workers 2 --density 106 \\
        --drift 2 3 --spacing 80 108 348 --seeds 1 2 3
"""
from __future__ import annotations

import argparse
import itertools
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy.spatial import cKDTree

from sim import record
from sim.campaign import Campaign, settings_with

NEAR_M = 12.0       # assumed: about the range within which half the rims found are real (bench/camera/rim_pieces.py)


def passed(prior, w, c, skip, unmapped):
    ok = np.zeros(len(unmapped), bool)
    for d, f in itertools.product((1, 2, 3, 4), (80, 108, 348)):
        k = f"{prior}-w{w}-c{c}-d{d}-n1-f{f}-on-r0"
        if (d, f) == skip or not (record.RUNS_DIR / k / "record.json").exists():
            continue
        r = record.load(k)
        if r["sorties"][0]["outcome"] != "home":
            continue
        P = r["poses"]["S1-01"][::5].astype(float)
        ok |= cKDTree(P[:, 1:3]).query(unmapped[:, :2])[0] - unmapped[:, 2] / 2 < NEAR_M
    return ok


def one(a):
    w, c, d, f = a.seeds[0], a.density[0], a.drift[0], a.spacing[0]
    s = settings_with(["fix_scoring=all_craters", f"fix_spacing_m={f}", f"true_drift_frac={d / 100}"])
    C = Campaign(f"dev-s89_134e-w{w:05d}-c{c}", w, s, "camera", f"{a.name}-w{w}-c{c}-d{d}-f{f}-r{a.rng}", 1, 1,
                 rng_seed=a.rng)
    W = C.W
    if not a.none:
        T = W.ground.craters
        T = T[cKDTree(W.crater_map_truth[:, :2]).query(T[:, :2])[0] > 1e-3]
        T = T[passed(a.prior, w, c, (d, f), T)]
        g = np.random.default_rng([w, 11])
        e = s.map_err_px * 2.0      # m: WorldRanges.orbital_dem_px_m
        W.crater_map = np.vstack([W.crater_map, T + np.c_[g.normal(0, e, (len(T), 2)), g.normal(0, e, len(T))]])
        W.crater_map_truth = np.vstack([W.crater_map_truth, T])
        W.know.set_map(W.crater_map)
        W.home = W.know.home_field(W.dock_map)
        W.rec.meta.update(crater_map_start=W.crater_map, crater_map_truth=W.crater_map_truth, craters_given=len(T))
        print("craters given", len(T))
    C.run()
    W.rec.write()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prior", default="paper6-all")
    ap.add_argument("--name", required=True)
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--density", type=int, nargs="+", default=[106])
    ap.add_argument("--drift", type=int, nargs="+", default=[2, 3])
    ap.add_argument("--spacing", type=int, nargs="+", default=[80, 108, 348])
    ap.add_argument("--rng", type=int, default=0, help="the camera noise draw (sim.campaign --rng)")
    ap.add_argument("--none", action="store_true")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--one", action="store_true")
    a = ap.parse_args()
    if a.one:
        return one(a)

    def go(x):
        w, c, d, f = x
        rid = f"{a.name}-w{w}-c{c}-d{d}-f{f}-r{a.rng}"
        if (record.RUNS_DIR / rid / "record.json").exists():
            return rid, "exists"
        cmd = [sys.executable, "-W", "ignore", "-u", "-m", "bench.refine.ceiling", "--one", "--prior", a.prior, "--name",
               a.name, "--seeds", str(w), "--density", str(c), "--drift", str(d), "--spacing", str(f), "--rng", str(a.rng)] + ["--none"] * a.none
        p = subprocess.run(cmd, capture_output=True, text=True)
        return rid, (p.stdout if p.returncode == 0 else p.stdout + p.stderr[-800:]).strip().replace("\n", " | ")

    with ThreadPoolExecutor(a.workers) as ex:
        for rid, t in ex.map(go, itertools.product(a.seeds, a.density, a.drift, a.spacing)):
            print(rid, t, flush=True)


if __name__ == "__main__":
    main()
