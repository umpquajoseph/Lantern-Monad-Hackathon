"""Run a seeded batch of campaigns side by side and summarise them.

    python -m sim.batch --name sweep1 --nav camera --scouts 1 3 5 \\
        --spacing 79.3 44.3 --refine on off --reps 3 --sorties 4 --workers 3

Each combination of Scouts x fix spacing x map refinement x repetition is
one campaign (`python -m sim.campaign`), run as its own process with its
own random draws (--rng = repetition). --workers campaigns run at once.
Run ids are <name>-n<scouts>-f<spacing>-<on|off>-r<rep>. A campaign whose
record already exists is skipped, so a stopped batch resumes.

Writes DATA/runs/batches/<name>.json: every run's parameters and, per
run, the share of sorties home with the reserve, fixes per sortie, the
95th-percentile position error over all poses, and wall time.
"""
from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from sim.record import POSE_COLUMNS, RUNS_DIR, load

C = {k: i for i, k in enumerate(POSE_COLUMNS)}
ROOT = Path(__file__).resolve().parents[1]


def run_one(job, log_dir):
    rid = job["id"]
    if (RUNS_DIR / rid / "record.json").exists():
        return rid, 0.0, "exists"
    cmd = [sys.executable, "-u", "-m", "sim.campaign", "--id", rid, "--nav", job["nav"], "--ground", job["ground"],
           "--seed", str(job["seed"]), "--scouts", str(job["scouts"]), "--sorties", str(job["sorties"]),
           "--rng", str(job["rep"]), "--set", f"fix_spacing_m={job['spacing']}"]
    if not job["refine"]:
        cmd.append("--no-refine")
    t0 = time.perf_counter()
    with open(log_dir / f"{rid}.log", "w") as f:
        code = subprocess.call(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
    return rid, time.perf_counter() - t0, "ok" if code == 0 else f"exit {code}"


def summarise(rid):
    r = load(rid)
    so = r["sorties"]
    reserve = r["settings"]["battery_kwh"] * 1000 * r["settings"]["reserve_frac"]
    homes = {e["sortie"]: e for e in r["events"] if e["type"] == "home"}
    ok = sum(1 for s in so if s["sortie_id"] in homes and homes[s["sortie_id"]]["outcome"] == "home"
             and homes[s["sortie_id"]]["energy_wh"] >= 0.0)
    with_reserve = sum(1 for s in so if s["sortie_id"] in homes and homes[s["sortie_id"]]["outcome"] == "home"
                       and homes[s["sortie_id"]]["energy_wh"] >= reserve)
    errs = np.concatenate([np.hypot(P[:, C["x"]] - P[:, C["bx"]], P[:, C["y"]] - P[:, C["by"]])
                           for P in r["poses"].values()]) if r["poses"] else np.zeros(1)
    return {"sorties": len(so), "home": ok, "home_with_reserve": with_reserve,
            "outcomes": [s["outcome"] for s in so],
            "fixes_per_sortie": float(np.mean([s["fixes"] for s in so])) if so else 0.0,
            "err_p95_m": float(np.percentile(errs, 95)), "craters_added": sum(
                1 for e in r["events"] if e["type"] == "crater_added"),
            "sim_wall_s": float(sum(s["wall_s"] for s in so))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", required=True)
    ap.add_argument("--nav", default="camera", choices=["standin", "camera"])
    ap.add_argument("--ground", default="dev-s89_134e-w00001")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--scouts", type=int, nargs="+", default=[1])
    ap.add_argument("--spacing", type=float, nargs="+", default=[79.3])
    ap.add_argument("--refine", nargs="+", default=["on"], choices=["on", "off"])
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--sorties", type=int, default=2, help="sorties per Scout")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    jobs = []
    for n, f, rf, rep in itertools.product(a.scouts, a.spacing, a.refine, range(a.reps)):
        jobs.append({"id": f"{a.name}-n{n}-f{f:g}-{rf}-r{rep}", "nav": a.nav, "ground": a.ground, "seed": a.seed,
                     "scouts": n, "spacing": f, "refine": rf == "on", "rep": rep, "sorties": a.sorties})
    out_dir = RUNS_DIR / "batches"
    log_dir = out_dir / f"{a.name}_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    print(f"{len(jobs)} campaigns, {a.workers} at once", flush=True)
    t0 = time.perf_counter()
    done = {}
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(run_one, j, log_dir): j for j in jobs}
        for fu in as_completed(futs):
            rid, wall, status = fu.result()
            done[rid] = (wall, status)
            print(f"  {rid}: {status}, {wall:.0f} s  ({len(done)}/{len(jobs)}, {time.perf_counter() - t0:.0f} s in)",
                  flush=True)
    rows = []
    for j in jobs:
        row = dict(j, wall_s=done[j["id"]][0], status=done[j["id"]][1])
        if (RUNS_DIR / j["id"] / "record.json").exists():
            row.update(summarise(j["id"]))
        rows.append(row)
    path = out_dir / f"{a.name}.json"
    path.write_text(json.dumps({"args": vars(a), "batch_wall_s": time.perf_counter() - t0, "runs": rows}, indent=1))
    for row in rows:
        if "sorties" in row:
            print(f"{row['id']}: {row['home_with_reserve']}/{row['sorties']} home with reserve, "
                  f"{row['fixes_per_sortie']:.0f} fixes/sortie, error p95 {row['err_p95_m']:.1f} m, "
                  f"{row['craters_added']} craters added")
    print(f"batch: {path}  ({time.perf_counter() - t0:.0f} s)")


if __name__ == "__main__":
    main()
