"""Run a seeded batch of campaigns side by side and summarise them.

    python -m sim.batch --name sweep1 --nav camera --scouts 1 3 5 \\
        --density 106 336 1540 --refine on off --reps 3 --sorties 4 --workers 3

Each combination of crater density x Scouts x fix spacing x map refinement
x repetition is one campaign (`python -m sim.campaign`), run as its own
process with its own random draws (--rng = repetition). --workers
campaigns run at once. Run ids are
<name>-c<density>-n<scouts>-f<spacing>-<on|off>-r<rep>. A campaign whose
record already exists is skipped, so a stopped batch resumes.

Fix spacings default to the five of the draft's Table 1 (TABLE1_SPACINGS);
each run's drill_limit_m is the limit of the column its spacing comes from.
A crater density is a run ground of its own: --ground built again at that
density over the same box (sim/site_ground.py --density), named
<ground>-c<density>, built once and reused. Without --density the runs use
--ground as it is, at its seed's drawn density.

Writes DATA/runs/batches/<name>.json: every run's parameters and, per
run, the share of sorties home with the reserve, fixes per sortie, the
share of distance driven in fixes, the 95th-percentile position error
over all poses, and wall time. sim/figures.py draws the paper's figures
from it.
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

# Draft Table 1 (docs/paper/build_area3.py, "# Table 1"): maximum spacing
# between fixes, metres, and the drill-site limit of its column.
TABLE1_SPACINGS = {
    108.0: 5.0,     # traverse 3 (best), 5 m limit
    98.0: 5.0,      # traverse 2, 5 m limit
    358.0: 10.0,    # traverse 3 (best), 10 m limit
    348.0: 10.0,    # traverse 2, 10 m limit
    80.0: 10.0,     # traverse 1 (false matches), 10 m limit; "not achievable" at 5 m
}


def ground_at_density(base, density):
    """The run ground `base` built again at a set crater density (craters
    >= 10 m per km2), over the same box; built on first use."""
    if density is None:
        return base
    from sim.ground import ground_path
    name = f"{base}-c{density:g}"
    if ground_path(name).exists():
        return name
    from sim.site_ground import build_ground
    with np.load(ground_path(base)) as f:
        meta = json.loads(str(f["meta"]))
    build_ground(meta["site"], int(meta["seed"]), *meta["box"], name=name, density=density,
                 rough_rms_m=meta["roughness_rms_m"])
    return name


def free_commit_gb():
    """Commit headroom, GB: memory the system can still commit, RAM and page file
    (Windows GlobalMemoryStatusEx ullAvailPageFile, as Win32_OperatingSystem
    FreeVirtualMemory); None elsewhere."""
    import ctypes

    class MemStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    try:
        m = MemStatus()
        m.dwLength = ctypes.sizeof(MemStatus)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullAvailPageFile / 2 ** 30
    except AttributeError:
        return None


_launch = __import__("threading").Lock()


def run_one(job, log_dir, min_free_gb=0.0):
    rid = job["id"]
    if (RUNS_DIR / rid / "record.json").exists():
        return rid, 0.0, "exists"
    # launch only with min_free_gb of commit headroom; one launch checks at a time
    with _launch:
        waited = False
        while (free := free_commit_gb()) is not None and free < min_free_gb:
            if not waited:
                print(f"  {rid}: waiting for {min_free_gb:g} GB commit headroom (now {free:.1f})", flush=True)
                waited = True
            time.sleep(30)
    cmd = [sys.executable, "-u", "-m", "sim.campaign", "--id", rid, "--nav", job["nav"], "--ground", job["ground"],
           "--seed", str(job["seed"]), "--scouts", str(job["scouts"]), "--sorties", str(job["sorties"]),
           "--rng", str(job["rep"]), "--set", f"fix_spacing_m={job['spacing']}"]
    if job.get("limit") is not None:
        cmd += ["--set", f"drill_limit_m={job['limit']}"]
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
    fix_m = sum(e["odo_spent"] for e in r["events"] if e["type"] == "fix_end")
    odo_m = sum(s["odo_m"] for s in so)
    errs = np.concatenate([np.hypot(P[:, C["x"]] - P[:, C["bx"]], P[:, C["y"]] - P[:, C["by"]])
                           for P in r["poses"].values()]) if r["poses"] else np.zeros(1)
    return {"sorties": len(so), "home": ok, "home_with_reserve": with_reserve,
            "outcomes": [s["outcome"] for s in so],
            "fixes_per_sortie": float(np.mean([s["fixes"] for s in so])) if so else 0.0,
            "odo_per_sortie_m": odo_m / len(so) if so else 0.0,
            "fix_share": fix_m / odo_m if odo_m else 0.0,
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
    ap.add_argument("--spacing", type=float, nargs="+", default=list(TABLE1_SPACINGS),
                    help="fix spacings, m; default the five of draft Table 1")
    ap.add_argument("--density", type=float, nargs="+", default=None,
                    help="crater densities, craters >= 10 m per km2 (approved range 106-1540, 336 central: "
                         "docs/terrain/position.md row 4); default the ground's own")
    ap.add_argument("--refine", nargs="+", default=["on"], choices=["on", "off"])
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--sorties", type=int, default=2, help="sorties per Scout")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--min-free-gb", type=float, default=4.0,
                    help="launch a campaign only when the system can commit this much more memory")
    a = ap.parse_args()
    jobs = []
    densities = a.density or [None]
    grounds = {c: ground_at_density(a.ground, c) for c in densities}
    for c, n, f, rf, rep in itertools.product(densities, a.scouts, a.spacing, a.refine, range(a.reps)):
        tag = "" if c is None else f"-c{c:g}"
        jobs.append({"id": f"{a.name}{tag}-n{n}-f{f:g}-{rf}-r{rep}", "nav": a.nav, "ground": grounds[c],
                     "seed": a.seed, "density": c, "scouts": n, "spacing": f, "limit": TABLE1_SPACINGS.get(f),
                     "refine": rf == "on", "rep": rep, "sorties": a.sorties})
    out_dir = RUNS_DIR / "batches"
    log_dir = out_dir / f"{a.name}_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    print(f"{len(jobs)} campaigns, {a.workers} at once", flush=True)
    t0 = time.perf_counter()
    done = {}
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(run_one, j, log_dir, a.min_free_gb): j for j in jobs}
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
                  f"{row['fixes_per_sortie']:.0f} fixes/sortie, {100 * row['fix_share']:.0f}% of driving in fixes, error p95 {row['err_p95_m']:.1f} m, "
                  f"{row['craters_added']} craters added")
    print(f"batch: {path}  ({time.perf_counter() - t0:.0f} s)")


if __name__ == "__main__":
    main()
