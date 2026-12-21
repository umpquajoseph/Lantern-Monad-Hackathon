"""The map-error test: paper5's sorties flown again with the map's errors scaled.

    python -u bench/maperr/run_queue.py            # two sorties at once; finished runs are skipped

Each run is a paper5 sortie (108 m spacing, drill limit 5 m, one Scout, one
sortie, camera) with Settings.map_err_px set. The worlds, the drift and the
map's random draws are paper5's; only the size of the map's errors changes.
A file DATA/runs/maperr.stop keeps new runs from starting.
Ids: maperr-e<error, tenths of a pixel>-w<seed>-c<density>-d<drift %>.
"""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sim.record import RUNS_DIR

# (map error px, seed, density, drift %), in the order they start
JOBS = [(e, s, c, 2) for e in (0.0, 0.5) for s in (1, 2) for c in (336, 1540)]
JOBS += [(e, 3, c, 2) for e in (0.0, 0.5) for c in (336, 1540)]
JOBS += [(0.5, s, c, 1) for s in (1, 2, 3) for c in (336, 1540)]
JOBS += [(0.0, s, c, 1) for s in (1, 2, 3) for c in (336, 1540)]


def rid(e, s, c, d):
    return f"maperr-e{round(e * 10):02d}-w{s}-c{c}-d{d}"


def go(job):
    e, s, c, d = job
    name = rid(*job)
    if (RUNS_DIR / name / "record.json").exists() or (RUNS_DIR / "maperr.stop").exists():
        return
    logs = RUNS_DIR / "maperr_logs"
    logs.mkdir(exist_ok=True)
    cmd = [sys.executable, "-u", "-m", "sim.campaign", "--id", name, "--nav", "camera",
           "--ground", f"dev-s89_134e-w0000{s}-c{c}", "--seed", str(s), "--scouts", "1", "--sorties", "1", "--rng", "0",
           "--set", "fix_spacing_m=108", "--set", "drill_limit_m=5", "--set", f"true_drift_frac={d / 100}",
           "--set", f"map_err_px={e}"]
    t0 = time.perf_counter()
    with open(logs / f"{name}.log", "w") as f:
        code = subprocess.call(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
    print(f"{name}: exit {code}, {time.perf_counter() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(go, JOBS))
