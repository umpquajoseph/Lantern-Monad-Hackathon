"""See what a change does, in minutes: a fixed set of short sorties, judged against the truth.

    python -m sim.harness --name before          # on the code as it is
    ...change the sim...
    python -m sim.harness --name after --against before

Runs the cells of CELLS (crater density, true wheel drift, fix spacing; one
Scout, one sortie, camera navigation, world seed 1), two at a time, each as
its own `sim.campaign` process. Each sortie is the whole workflow (leave
the dock, drive out, survey, fixes, turn home, dock) on a small battery,
so it is a few km long and takes about two minutes, not twelve.

Prints one row per cell from sim/truth.py: outcome, distance, where the
position error first passed 10 m and the lost limit, error at the end, the
share of fix images with the landmark truly in reach, the share of time
the truth lay inside the 95% bound, and any BUG. With --against it prints
the earlier set's value beside each number. Exit code 1 if any run has a
bug or failed.

The set is saved as DATA/runs/harness/<name>.json. Its runs are
DATA/runs/h-<name>-c<density>-d<drift>-f<spacing>, so the path pictures,
camera frames and Mission Control work on them. Running a name again
reuses its finished runs; use a new name after changing the sim.

A harness sortie is short, so it does not give the paper's numbers. It
shows whether fixes hold the position over the first few km, which is
where every sortie of the 108-sortie batches was won or lost.
"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from sim.batch import TABLE1_SPACINGS, ground_for, run_one
from sim.record import RUNS_DIR
from sim.truth import run_truth

# (craters >= 10 m per km2, true wheel drift %, fix spacing m): the approved density range
# (docs/terrain/position.md row 4), the draft's drift range (4.6) and Table 1 spacings, six cells
CELLS = [(336, 1, 108), (336, 2, 108), (336, 4, 348), (106, 2, 80), (1540, 2, 348), (1540, 4, 80)]
BATTERY_KWH = 1.6     # harness only: a sortie of about 3 km at the Scout's draw (the mission battery is 7.9 kWh)

COLS = [("outcome", "outcome", "{}"), ("km", "odo_m", "{:.2f}"), (">10 m at km", "first_over_10_m", "{:.2f}"),
        (">lost at km", "first_over_lost_m", "{:.2f}"), ("end err m", "err_end_m", "{:.1f}"),
        ("p95 err m", "err_p95_m", "{:.1f}"), ("lm in reach %", "reach_pct", "{:.0f}"),
        ("in bound %", "bound_pct", "{:.0f}"), ("s", "wall_s", "{:.0f}")]


def cell_id(name, c, d, f):
    return f"h-{name}-c{c:g}-d{d:g}-f{f:g}"


def row_of(t):
    """One sortie's truth, with the table's derived columns."""
    r = dict(t)
    for k in ("odo_m", "first_over_10_m", "first_over_lost_m"):
        r[k] = None if t[k] is None else t[k] / 1000.0
    r["reach_pct"] = 100.0 * t["images_landmark_in_reach"] / max(t["images"], 1)
    r["bound_pct"] = 100.0 * t["in_bound_share"]
    return r


def show(v, fmt):
    return "never" if v is None else fmt.format(v)


def table(rows, old=None):
    head = ["cell"] + [c[0] for c in COLS]
    out = [head]
    for key, r in rows.items():
        line = [key]
        o = (old or {}).get(key)
        for _, k, fmt in COLS:
            if r is None:
                line.append("FAILED" if k == "outcome" else "")
                continue
            cell = show(r[k], fmt)
            if o is not None and k != "wall_s":
                was = show(o[k], fmt)
                if was != cell:
                    cell = f"{was} -> {cell}"
            line.append(cell)
        out.append(line)
    w = [max(len(r[i]) for r in out) for i in range(len(head))]
    return "\n".join("  ".join(c.ljust(w[i]) for i, c in enumerate(r)).rstrip() for r in out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--name", required=True, help="a label for this state of the code")
    ap.add_argument("--against", help="an earlier set to print beside this one")
    ap.add_argument("--ground", default="dev-s89_134e-w00001")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--nav", default="camera", choices=["standin", "camera"])
    ap.add_argument("--battery-kwh", type=float, default=BATTERY_KWH)
    ap.add_argument("--cells", type=int, nargs="+", help="run only these cells, numbered from 1 in CELLS order")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="a Settings override for every run")
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    out_dir = RUNS_DIR / "harness"
    log_dir = out_dir / f"{a.name}_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    cells = [CELLS[k - 1] for k in a.cells] if a.cells else CELLS
    jobs = {}
    for c, d, f in cells:
        key = f"c{c:g} d{d:g}% f{f:g}"
        jobs[key] = {"id": cell_id(a.name, c, d, f), "nav": a.nav, "ground": ground_for(a.ground, a.seed, float(c)),
                     "seed": a.seed, "density": c, "drift": d, "scouts": 1, "spacing": float(f),
                     "limit": TABLE1_SPACINGS.get(float(f)), "refine": True, "rep": 0, "sorties": 1,
                     "set": [f"battery_kwh={a.battery_kwh}"] + a.set}
    t0 = time.perf_counter()
    rows, bugs, failed = {k: None for k in jobs}, [], []
    with ThreadPoolExecutor(a.workers) as ex:
        futs = {ex.submit(run_one, j, log_dir): k for k, j in jobs.items()}
        for fu in as_completed(futs):
            key = futs[fu]
            rid, wall, status = fu.result()
            if not (RUNS_DIR / rid / "record.json").exists():
                failed.append(f"{key}: {status}, see {log_dir / (rid + '.log')}")
                print(f"  {key}: FAILED ({status})", flush=True)
                continue
            t = run_truth(rid)[0]
            rows[key] = row_of(t)
            bugs += [f"{key}: {b}" for b in t["bugs"]]
            print(f"  {key}: {t['outcome']}, {t['odo_m'] / 1000:.2f} km, error at the end {t['err_end_m']:.1f} m"
                  + (f", {len(t['bugs'])} BUG" if t["bugs"] else "") + f"  ({time.perf_counter() - t0:.0f} s in)", flush=True)
    path = out_dir / f"{a.name}.json"
    path.write_text(json.dumps({"name": a.name, "args": vars(a), "rows": rows, "bugs": bugs, "failed": failed}, indent=1))
    old = None
    if a.against:
        old = json.loads((out_dir / f"{a.against}.json").read_text())["rows"]
        print(f"\n{a.against} -> {a.name}")
    print("\n" + table(rows, old))
    done = [r for r in rows.values() if r is not None]
    home = sum(r["outcome"] == "home" for r in done)
    print(f"\n{home} of {len(done)} home" + (f" (was {sum(r is not None and r['outcome'] == 'home' for r in old.values())}"
                                             f" of {sum(r is not None for r in old.values())})" if old else "")
          + f"; {len(bugs)} bugs; {len(failed)} failed; {time.perf_counter() - t0:.0f} s")
    for b in bugs:
        print(f"BUG   {b}")
    for f_ in failed:
        print(f"FAILED {f_}")
    print(f"saved: {path}\npictures: python -m sim.pathcheck {cell_id(a.name, *cells[0])}  (one per run; frames and "
          f"path picture are in each run's folder)")
    raise SystemExit(1 if bugs or failed else 0)


if __name__ == "__main__":
    main()
