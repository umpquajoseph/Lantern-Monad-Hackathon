"""Judge a run against the truth, from its record alone.

    python -m sim.truth RUN_ID [RUN_ID ...]
    python -m sim.truth --batch NAME

sim/rules.py checks that the Scout did what the workflow says, measured on
what the Scout believes. This checks what truly happened. It prints, for
each sortie:

BUG lines: the sim did something impossible, or the record contradicts
itself. Any BUG line means the run's numbers are not to be used.
  - the true Scout left the simulated ground (sim/ground.py returns the
    nearest edge cell out there, so the lidar and camera see made-up ground)
  - the outcome does not fit its definition in docs/handoffs.md

TRUTH lines: numbers the Scout cannot see, for judging a change.
  - where the position error first passed 10 m and the `dock_find_m` limit
  - fix images taken with the landmark truly in reach, and how many of the
    rest still moved the belief
  - how often the true position lay inside the filter's 95% bound
"""
from __future__ import annotations

import argparse
import json

import numpy as np

from sim.record import POSE_COLUMNS, RUNS_DIR, load

C = {k: i for i, k in enumerate(POSE_COLUMNS)}

ARRIVED_M = 2.0     # the drive home ends within 1 m of the believed dock (Sortie.run, goto tol); this allows a step more


def sortie_truth(r, sid) -> dict:
    """Truth-side numbers and bugs of one sortie of a loaded record."""
    P = r["poses"][sid]
    so = next(s for s in r["sorties"] if s["sortie_id"] == sid)
    ev = [e for e in r["events"] if e.get("sortie") == sid]
    x, y, bx, by, odo, r95 = (P[:, C[k]] for k in ("x", "y", "bx", "by", "odo", "r95"))
    err = np.hypot(x - bx, y - by)
    x0, x1, y0, y1 = r["ground_box"]
    lost_m = r["settings"]["dock_find_m"]

    def first_over(limit):
        k = int(np.argmax(err > limit))
        return float(odo[k]) if err[k] > limit else None

    off = (x < x0) | (x > x1) | (y < y0) | (y > y1)
    off_m = float(np.diff(odo)[off[1:]].sum()) if len(P) > 1 else 0.0
    beyond = float(max(0.0, (x0 - x).max(), (x - x1).max(), (y0 - y).max(), (y - y1).max()))

    # fix images against the true landmark: crater_map_truth holds the true crater of each map row
    truth = np.asarray(r["crater_map_truth"], float).reshape(-1, 3)
    gate = r["settings"].get("fix_gate_m", 20.0)   # A24 "Orbital Crater Ground Truth": the filter runs within 20 m of the rim
    target = {}
    n_img = n_reach = n_far = n_far_moved = n_off_img = 0
    for e in ev:
        if e["type"] in ("pass_start", "fix_start"):
            target[e["fix"]] = e.get("map_id")
        elif e["type"] == "fix_image":
            n_img += 1
            tx, ty = e["true"][:2]
            if tx < x0 or tx > x1 or ty < y0 or ty > y1:
                n_off_img += 1
            mid = target.get(e["fix"])
            if mid is None:
                continue
            to_rim = abs(float(np.hypot(tx - truth[mid, 0], ty - truth[mid, 1])) - truth[mid, 2] / 2)
            if to_rim <= gate:
                n_reach += 1
            else:
                n_far += 1
                n_far_moved += int(bool(e["used"]))

    end_true = float(np.hypot(x[-1] - r["dock_true"][0], y[-1] - r["dock_true"][1]))
    end_believed = float(np.hypot(bx[-1] - r["dock_map"][0], by[-1] - r["dock_map"][1]))
    bugs = []
    if off.any():
        bugs.append(f"off the ground: the true Scout drove {off_m:.0f} m outside the simulated ground, up to "
                    f"{beyond:.0f} m beyond its edge; {n_off_img} fix images taken out there")
    out = so["outcome"]
    if out in ("home", "lost") and end_believed > ARRIVED_M:
        bugs.append(f"outcome '{out}' but the Scout stopped {end_believed:.0f} m from where it believes the dock is "
                    f"(docs/handoffs.md: home and lost are both back at the believed dock)")
    if out == "home" and end_true > lost_m:
        bugs.append(f"outcome 'home' but the Scout ended {end_true:.0f} m from the true dock (limit {lost_m:g} m)")
    if out == "lost" and end_true <= lost_m:
        bugs.append(f"outcome 'lost' but the Scout ended {end_true:.1f} m from the true dock (limit {lost_m:g} m)")
    if out not in ("home", "lost", "stuck", "flat", "off_ground"):
        bugs.append(f"outcome {out!r} is not one docs/handoffs.md names")

    return {"sortie": sid, "outcome": out, "odo_m": float(odo[-1]), "wall_s": float(so.get("wall_s", 0.0)),
            "drift_pct": 100.0 * float(so.get("slip", 0.0)),
            "err_end_m": float(err[-1]), "err_p95_m": float(np.percentile(err, 95)), "err_max_m": float(err.max()),
            "first_over_10_m": first_over(10.0), "first_over_lost_m": first_over(lost_m),
            "end_true_dock_m": end_true, "end_believed_dock_m": end_believed,
            "in_bound_share": float((err <= r95).mean()),
            "images": n_img, "images_landmark_in_reach": n_reach, "images_landmark_out_of_reach": n_far,
            "out_of_reach_moved_belief": n_far_moved,
            "off_ground_m": off_m, "bugs": bugs}


def lines(t) -> list[str]:
    """The printed lines of one sortie's truth."""
    km = lambda v: "never" if v is None else f"{v / 1000:.2f} km"
    out = [f"BUG   {b}" for b in t["bugs"]]
    out.append(f"TRUTH position: error at the end {t['err_end_m']:.1f} m, 95th pct {t['err_p95_m']:.1f} m, largest "
               f"{t['err_max_m']:.1f} m; first over 10 m at {km(t['first_over_10_m'])}, first over the lost limit at "
               f"{km(t['first_over_lost_m'])}, of {t['odo_m'] / 1000:.2f} km driven")
    n = max(t["images"], 1)
    out.append(f"TRUTH fix images: {t['images']} taken, {t['images_landmark_in_reach']} "
               f"({100 * t['images_landmark_in_reach'] / n:.0f}%) with the landmark truly in reach; "
               f"{t['images_landmark_out_of_reach']} without, of which {t['out_of_reach_moved_belief']} still moved "
               f"the belief")
    out.append(f"TRUTH bound: the true position was inside the 95% bound {100 * t['in_bound_share']:.0f}% of the time")
    out.append(f"TRUTH end: outcome {t['outcome']}, {t['end_true_dock_m']:.1f} m from the true dock, "
               f"{t['end_believed_dock_m']:.1f} m from the believed dock")
    return out


def run_truth(run_id, write=True) -> list[dict]:
    """Truth of every sortie of a run; writes look/<sortie>_truth.txt and truth.json beside the record."""
    r = load(run_id)
    out = [sortie_truth(r, s["sortie_id"]) for s in r["sorties"]]
    if write:
        from pathlib import Path
        d = Path(r["dir"])
        (d / "look").mkdir(exist_ok=True)
        for t in out:
            (d / "look" / f"{t['sortie']}_truth.txt").write_text("\n".join(lines(t)))
        (d / "truth.json").write_text(json.dumps(out, indent=1))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", nargs="*")
    ap.add_argument("--batch", help="every run of DATA/runs/batches/<name>.json, one line each and totals")
    a = ap.parse_args()
    for rid in a.runs:
        for t in run_truth(rid):
            print(f"{rid} {t['sortie']}")
            for ln in lines(t):
                print("  " + ln)
    if a.batch:
        b = json.loads((RUNS_DIR / "batches" / f"{a.batch}.json").read_text())
        n = buggy = 0
        kinds = {}
        for row in b["runs"]:
            if not (RUNS_DIR / row["id"] / "record.json").exists():
                continue
            for t in run_truth(row["id"], write=False):
                n += 1
                buggy += bool(t["bugs"])
                for bug in t["bugs"]:
                    k = bug.split(":")[0].split(" but ")[0]
                    kinds[k] = kinds.get(k, 0) + 1
                if t["bugs"]:
                    print(f"{row['id']} {t['sortie']}: " + " | ".join(t["bugs"]))
        print(f"{a.batch}: {buggy} of {n} sorties have a bug")
        for k, v in sorted(kinds.items(), key=lambda kv: -kv[1]):
            print(f"  {v:4d}  {k}")


if __name__ == "__main__":
    main()
