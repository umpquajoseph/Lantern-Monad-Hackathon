"""Prepare a run for Mission Control's run viewer (web/run.html).

    python -m sim.webprep RUN          # one run
    python -m sim.webprep --all        # every run under data/runs

Writes into the run's folder:
  view/ground.jpg   hillshade of the run ground, 1 px per cell, north up,
                    ground steeper than the pitch limit tinted red
  view/view.json    ground extent, true craters (for the hidden-truth
                    layer), the crater map at the start, ice deposits, dock
The ground image is cached per ground beside the run ground file.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from sim.ground import RUN_GROUND_DIR, Ground
from sim.look import hillshade
from sim.record import RUNS_DIR, load


def ground_png(name: str, g: Ground, pitch_limit_deg: float) -> Path:
    out = RUN_GROUND_DIR / f"{name}_shade.jpg"
    if out.exists():
        return out
    hs = hillshade(g.height, g.cell)
    v = np.clip(hs / 1.2, 0, 1) * 235 + 10
    rgb = np.repeat(v[:, :, None], 3, axis=2)
    steep = g.tilt > pitch_limit_deg
    rgb[steep] = rgb[steep] * np.array([0.55, 0.30, 0.25]) + np.array([110, 20, 10])
    Image.fromarray(np.flipud(np.clip(rgb, 0, 255).astype(np.uint8))).save(out, quality=88)
    return out


def prep(run_id: str) -> Path:
    r = load(run_id)
    g = Ground.load(r["ground"])
    d = Path(r["dir"]) / "view"
    d.mkdir(exist_ok=True)
    src = ground_png(r["ground"], g, r["settings"]["pitch_limit_deg"])
    (d / "ground.jpg").write_bytes(src.read_bytes())
    H, W = g.height.shape
    view = {
        "extent": [g.x0 - g.cell / 2, g.x0 + (W - 0.5) * g.cell, g.y0 - g.cell / 2, g.y0 + (H - 0.5) * g.cell],
        "cell": g.cell,
        "true_craters": np.round(g.craters[:, :3], 2).tolist(),
        "crater_map_start": np.round(np.asarray(r["crater_map_start"]).reshape(-1, 3), 2).tolist(),
        "ice": r.get("ice", []),
        "dock_true": r["dock_true"],
        "dock_map": r["dock_map"],
    }
    (d / "view.json").write_text(json.dumps(view))
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run", nargs="?")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    runs = [p.name for p in sorted(RUNS_DIR.iterdir()) if (p / "record.json").exists()] if a.all else [a.run]
    if not runs or runs == [None]:
        ap.error("give a run id or --all")
    for run in runs:
        print(prep(run), flush=True)


if __name__ == "__main__":
    sys.exit(main())
