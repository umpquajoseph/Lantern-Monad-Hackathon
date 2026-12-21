"""Run a seeded batch of campaigns side by side and summarise them.

    python -m sim.batch --name sweep1 --nav camera --seeds 1 2 3 --scouts 1 3 5 \\
        --density 106 336 1540 --refine on off --reps 3 --sorties 4 --workers 3

Each combination of world seed x crater density x Scouts x fix spacing x
map refinement x repetition is one campaign (`python -m sim.campaign`),
run as its own process with its own random draws (--rng = repetition).
A world seed draws the world's values (WorldRanges: odometry slip, map
completeness, ice, dock registration) and its craters. --workers
campaigns run at once. Run ids are
<name>-w<seed>-c<density>-d<drift %>-n<scouts>-f<spacing>-<on|off>-r<rep>.
--drift sets the world's true wheel drift (Settings.true_drift_frac) in place
of the seed's draw, so the seed varies only the ground.

Stopping and resuming. A campaign writes its record only when it has
finished, and a campaign whose record exists is skipped: run the same
command again and the batch carries on from the campaigns still missing,
including any that were stopped part-way or failed. To pause, create the
file DATA/runs/batches/<name>.stop: campaigns under way finish, no new one
starts. Delete the file before resuming. The batch file is rewritten after
every campaign, so it always holds every finished run.

A bug stops the batch. After each campaign sim/truth.py judges it against
the truth; a run with a bug (the impossible, or a record that contradicts
itself) writes the stop file with the cause, and the outcome tally so far
is printed after every run. --keep-going turns the stop off.

Fix spacings default to the five of the draft's Table 1 (TABLE1_SPACINGS);
each run's drill_limit_m is the limit of the column its spacing comes from.
A run ground belongs to one world seed. Each seed and crater density is a
run ground of its own: --ground built again for that seed at that density
over the same box (sim/site_ground.py --density), named
<ground>-c<density> with --ground's w<seed> tag set to the seed, built
once and reused. Without --density a seed's ground has its seed's drawn
density.

Writes DATA/runs/batches/<name>.json: every run's parameters and, per
run, the share of sorties home with the reserve, fixes per sortie (half
circles plus counted passes), the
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


def ground_for(base, seed, density):
    """The run ground `base` built again for world seed `seed` at a set crater
    density (craters >= 10 m per km2, None: the seed's drawn density), over
    the same box; built on first use."""
    from sim.ground import ground_path
    with np.load(ground_path(base)) as f:
        meta = json.loads(str(f["meta"]))
    b_seed = int(meta["seed"])
    if seed == b_seed:
        name = base
    elif f"w{b_seed:05d}" in base:
        name = base.replace(f"w{b_seed:05d}", f"w{seed:05d}")
    else:
        name = f"{base}-w{seed:05d}"
    if density is not None:
        name = f"{name}-c{density:g}"
    if ground_path(name).exists():
        return name
    from sim.site_ground import build_ground
    build_ground(meta["site"], seed, *meta["box"], name=name, density=density,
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


def run_one(job, log_dir, min_free_gb=0.0, stop_file=None):
    rid = job["id"]
    if (RUNS_DIR / rid / "record.json").exists():
        return rid, 0.0, "exists"
    if stop_file is not None and stop_file.exists():
        return rid, 0.0, "not started (stop file)"
    # launch only with min_free_gb of commit headroom; one launch checks at a time
    with _launch:
        waited = False
        while (free := free_commit_gb()) is not None and free < min_free_gb:
            if not waited:
                print(f"  {rid}: waiting for {min_free_gb:g} GB commit headroom (now {free:.1f})", flush=True)
                waited = True
            time.sleep(30)
            if stop_file is not None and stop_file.exists():
                return rid, 0.0, "not started (stop file)"
    cmd = [sys.executable, "-u", "-m", "sim.campaign", "--id", rid, "--nav", job["nav"], "--ground", job["ground"],
           "--seed", str(job["seed"]), "--scouts", str(job["scouts"]), "--sorties", str(job["sorties"]),
           "--rng", str(job["rep"]), "--set", f"fix_spacing_m={job['spacing']}"]
    if job.get("limit") is not None:
        cmd += ["--set", f"drill_limit_m={job['limit']}"]
    if job.get("drift") is not None:
        cmd += ["--set", f"true_drift_frac={job['drift'] / 100}"]
    for pair in job.get("set", ()):
        cmd += ["--set", pair]
    if not job["refine"]:
        cmd.append("--no-refine")
    t0 = time.perf_counter()
    with open(log_dir / f"{rid}.log", "w") as f:
        code = subprocess.call(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
    return rid, time.perf_counter() - t0, "ok" if code == 0 else f"exit {code}"


def summarise(rid):
    r = load(rid)
    so = r["sorties"]
    from sim.truth import sortie_truth
    truth = [sortie_truth(r, s["sortie_id"]) for s in so]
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
    return {"slip": r["world_draws"]["drift_frac"], "sorties": len(so), "home": ok,
            "home_with_reserve": with_reserve,
            "outcomes": [s["outcome"] for s in so],
            # half circles plus counted passes; the sortie summary's "fixes" numbers every pass started
            "fixes_per_sortie": (sum(1 for e in r["events"] if e["type"] in ("fix_start", "pass_fix")) / len(so)
                                 if so else 0.0),
            "half_circles_per_sortie": sum(1 for e in r["events"] if e["type"] == "fix_start") / len(so) if so else 0.0,
            "passes_counted_per_sortie": sum(1 for e in r["events"] if e["type"] == "pass_fix") / len(so) if so else 0.0,
            "odo_per_sortie_m": odo_m / len(so) if so else 0.0,
            "fix_share": fix_m / odo_m if odo_m else 0.0,
            "err_p95_m": float(np.percentile(errs, 95)), "craters_added": sum(
                1 for e in r["events"] if e["type"] == "crater_added"),
            "sim_wall_s": float(sum(s["wall_s"] for s in so)),
            # sim/truth.py: what truly happened; a run with a bug is not to be used
            "bugs": [f"{t['sortie']}: {b}" for t in truth for b in t["bugs"]],
            "images_landmark_in_reach_share": (sum(t["images_landmark_in_reach"] for t in truth)
                                               / max(sum(t["images"] for t in truth), 1)),
            "in_bound_share": float(np.mean([t["in_bound_share"] for t in truth])) if truth else 0.0,
            "first_over_lost_m": [t["first_over_lost_m"] for t in truth]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", required=True)
    ap.add_argument("--nav", default="camera", choices=["standin", "camera"])
    ap.add_argument("--ground", default="dev-s89_134e-w00001")
    ap.add_argument("--seeds", type=int, nargs="+", default=[1], help="world seeds (WorldRanges draws)")
    ap.add_argument("--scouts", type=int, nargs="+", default=[1])
    ap.add_argument("--spacing", type=float, nargs="+", default=list(TABLE1_SPACINGS),
                    help="fix spacings, m; default the five of draft Table 1")
    ap.add_argument("--density", type=float, nargs="+", default=None,
                    help="crater densities, craters >= 10 m per km2 (approved range 106-1540, 336 central: "
                         "docs/terrain/position.md row 4); default the ground's own")
    ap.add_argument("--drift", type=float, nargs="+", default=None,
                    help="true wheel drift, percent of distance driven (draft 4.6: 1 to 4); default each "
                         "seed's own draw")
    ap.add_argument("--refine", nargs="+", default=["on"], choices=["on", "off"])
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--sorties", type=int, default=2, help="sorties per Scout")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--min-free-gb", type=float, default=4.0,
                    help="launch a campaign only when the system can commit this much more memory")
    ap.add_argument("--keep-going", action="store_true",
                    help="do not stop the batch when a run has a bug (sim/truth.py)")
    a = ap.parse_args()
    jobs = []
    densities = a.density or [None]
    grounds = {(w, c): ground_for(a.ground, w, c) for w in a.seeds for c in densities}
    for w, c, dr, n, f, rf, rep in itertools.product(a.seeds, densities, a.drift or [None], a.scouts, a.spacing,
                                                     a.refine, range(a.reps)):
        tag = ("" if c is None else f"-c{c:g}") + ("" if dr is None else f"-d{dr:g}")
        jobs.append({"id": f"{a.name}-w{w}{tag}-n{n}-f{f:g}-{rf}-r{rep}", "nav": a.nav, "ground": grounds[w, c],
                     "seed": w, "density": c, "drift": dr, "scouts": n, "spacing": f,
                     "limit": TABLE1_SPACINGS.get(f), "refine": rf == "on", "rep": rep, "sorties": a.sorties})
    out_dir = RUNS_DIR / "batches"
    log_dir = out_dir / f"{a.name}_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{a.name}.json"
    stop_file = out_dir / f"{a.name}.stop"
    t0 = time.perf_counter()
    rows = {}

    def save(job, wall, status):
        """Add one campaign's row and rewrite the batch file whole, by rename."""
        row = dict(job, wall_s=wall, status=status)
        if (RUNS_DIR / job["id"] / "record.json").exists():
            try:
                row.update(summarise(job["id"]))
            except Exception as e:      # a record that cannot be read is reported, and the batch goes on
                row["status"] = f"{status}; summary failed: {e!r}"
        rows[job["id"]] = row
        tmp = path.with_suffix(".json.part")
        tmp.write_text(json.dumps({"args": vars(a), "batch_wall_s": time.perf_counter() - t0, "campaigns": len(jobs),
                                   "runs": [rows[j["id"]] for j in jobs if j["id"] in rows]}, indent=1))
        tmp.replace(path)

    todo = []
    for j in jobs:
        if (RUNS_DIR / j["id"] / "record.json").exists():
            save(j, 0.0, "exists")
        else:
            todo.append(j)
    print(f"{len(jobs)} campaigns: {len(jobs) - len(todo)} already finished, {len(todo)} to run, "
          f"{a.workers} at once. To pause, create {stop_file}", flush=True)
    n_done = 0
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(run_one, j, log_dir, a.min_free_gb, stop_file): j for j in todo}
        for fu in as_completed(futs):
            rid, wall, status = fu.result()
            n_done += 1
            if not status.startswith("not started"):
                save(futs[fu], wall, status)
                row = rows[rid]
                # a bug in any run stops the batch: no new campaign starts, and the cause is printed
                if row.get("bugs") and not a.keep_going and not stop_file.exists():
                    stop_file.write_text("\n".join([rid] + row["bugs"]))
                    print(f"  BATCH STOPPED by a bug in {rid} (sim/truth.py). Campaigns under way finish; no new one "
                          f"starts. Fix it, delete {stop_file}, run the same command again.", flush=True)
                for b in row.get("bugs", ()):
                    print(f"  {rid} BUG {b}", flush=True)
                done_rows = [r for r in rows.values() if "outcomes" in r]
                tally = {}
                for r in done_rows:
                    for o in r["outcomes"]:
                        tally[o] = tally.get(o, 0) + 1
                print("  so far: " + ", ".join(f"{v} {k}" for k, v in sorted(tally.items()))
                      + f"; {sum(1 for r in done_rows if r.get('bugs'))} runs with a bug", flush=True)
            print(f"  {rid}: {status}, {wall:.0f} s  ({n_done}/{len(todo)}, {time.perf_counter() - t0:.0f} s in)",
                  flush=True)
    rows = [rows[j["id"]] for j in jobs if j["id"] in rows]
    left = len(jobs) - sum(1 for r in rows if "sorties" in r)
    if left:
        print(f"{left} of {len(jobs)} campaigns not finished; run the same command again to carry on")
    for row in rows:
        if "sorties" in row:
            print(f"{row['id']}: world seed {row['seed']}, slip {100 * row['slip']:.2f}%, "
                  f"{row['home_with_reserve']}/{row['sorties']} home with reserve, "
                  f"{row['fixes_per_sortie']:.0f} fixes/sortie, {100 * row['fix_share']:.0f}% of driving in fixes, error p95 {row['err_p95_m']:.1f} m, "
                  f"{row['craters_added']} craters added")
    print(f"batch: {path}  ({time.perf_counter() - t0:.0f} s)")


if __name__ == "__main__":
    main()
