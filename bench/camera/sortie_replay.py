"""Rerun one sortie of a recorded camera campaign, alone, at its own seed.

The campaign state the sortie started from is rebuilt from the record: every
earlier sortie's survey-block progress (its summary's `blocks`), the Scout's
sortie count (which seeds its rng, sim/campaign.py Campaign.run) and its start
time. The sortie is refused if an earlier dock changed the crater map or
handed it tasks, since those are not rebuilt.

Options change one thing each, for diagnosis:
  --ground NAME   another run ground of the same world (e.g. another roughness)
  --slip X        the world's odometry slip (WorldRanges.drift_frac draw)
  --pf-drift X    the drift the particle filter spreads by (Settings.drift_frac)
  --texture-gain X  CameraModel.texture_gain, the camera texture's relief in the render
  --set NAME=VALUE  a Settings field (booleans take true/false), e.g. --set fix_offset_adds_r95=true

  python bench/camera/sortie_replay.py dev-camp-camera-a24 S2-01 --id replay-S2-01
"""
from __future__ import annotations

import argparse
import dataclasses
import json

import numpy as np

import common  # noqa: F401  (puts the repo on sys.path)
import sim.camera.nav as nav_mod
import sim.sortie as sortie_mod
from sim.campaign import Campaign
from sim.settings import Settings
from sim.terrain import DATA


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("sortie")
    ap.add_argument("--ground")
    ap.add_argument("--slip", type=float)
    ap.add_argument("--pf-drift", type=float)
    ap.add_argument("--texture-gain", type=float)
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--id", required=True)
    a = ap.parse_args()
    rec = json.loads((DATA / "runs" / a.run / "record.json").read_text())
    order = [s["sortie_id"] for s in rec["sorties"]]
    k = order.index(a.sortie)
    before = rec["sorties"][:k]
    docks = {e["sortie"]: e for e in rec["events"] if e["type"] == "dock"}
    for s in before:
        assert docks[s["sortie_id"]]["craters_added"] == 0, "an earlier dock changed the map"
        assert docks[s["sortie_id"]]["finds"] == 0, "an earlier dock handed out finds"

    if a.slip is not None:
        init = sortie_mod.World.__init__

        def patched(self, *x, **kw):
            init(self, *x, **kw)
            print(f"world slip {self.w.draws['drift_frac']:.4f} -> {a.slip:.4f}", flush=True)
            self.w.draws["drift_frac"] = a.slip

        sortie_mod.World.__init__ = patched
    if a.pf_drift is not None:
        PF = nav_mod.ParticleFilter

        class FilterDrift(PF):
            def __init__(self, n, neff_thresh, q_eps, drift_frac, rng, *x, **kw):
                super().__init__(n, neff_thresh, q_eps, a.pf_drift, rng, *x, **kw)

        nav_mod.ParticleFilter = FilterDrift
        print(f"filter drift {Settings().drift_frac:.4f} -> {a.pf_drift:.4f}", flush=True)

    if a.texture_gain is not None:
        import functools
        from sim.settings import CameraModel
        nav_mod.CameraModel = functools.partial(CameraModel, texture_gain=a.texture_gain)
        print(f"texture_gain -> {a.texture_gain}", flush=True)

    st = Settings()
    for p in a.set:
        name, v = p.split("=", 1)
        cur = getattr(st, name)
        v = v.lower() in ("1", "true", "on") if isinstance(cur, bool) else type(cur)(float(v))
        st = dataclasses.replace(st, **{name: v})
        print(f"{name} -> {v}", flush=True)
    C = Campaign(a.ground or rec["ground"], rec["seed"], st, rec["nav"], a.id, rec["n_scouts"],
                 rec["sorties_per_scout"], rec["refine"], 0)
    for s in before:
        C.scouts[s["scout"]]["n"] += 1
        for bu in s["blocks"]:
            b = C.blocks[bu["id"]]
            b["lane"] = bu["lane_end"]
            b["done"] = bu["lane_end"] >= bu["lanes"]
    tgt = rec["sorties"][k]
    name = tgt["scout"]
    sc = C.scouts[name]
    sc["n"] += 1
    assert f"{name}-{sc['n']:02d}" == a.sortie
    rng = np.random.default_rng(np.random.SeedSequence([C.W.seed, C.rng_seed, int(name[1:]), sc["n"]]))
    start_wh = [e for e in rec["events"] if e["type"] == "sortie_start" and e["sortie"] == a.sortie][0]["battery_wh"]
    so = sortie_mod.Sortie(C.W, name, a.sortie, tgt["t_start"], start_wh, rng)
    summ = so.run(C.taker(a.sortie), [])
    C.W.rec.write()
    print(f"{a.sortie}: {summ['outcome']}, {summ['odo_m'] / 1000:.2f} km, {summ['fixes']} fixes, "
          f"{summ['wall_s']:.0f} s; recorded {tgt['outcome']}, {tgt['odo_m'] / 1000:.2f} km, {tgt['fixes']} fixes",
          flush=True)


if __name__ == "__main__":
    main()
