"""A campaign from one dock: Scouts, sorties and the dock's work between them
(docs/spec.md steps 8 and 9).

    python -m sim.campaign --scouts 2 --sorties 2 --id dev-camp
    python -m sim.campaign --scouts 1 --sorties 1 --id dev-one       # one sortie

Each Scout launches as soon as the dock has charged it (Settings.dock_power_kw,
one Scout at a time, in the order they came home). A sortie is computed in
full at its launch, with what the dock knew then, and its results reach the
dock when it comes home. At the dock:

- Map refinement (step 8): each sortie's sightings are grouped (sightings
  within Settings.sighting_tol_m and sighting_size_tol_frac of each other
  are one crater) and pooled with earlier sorties'. A crater joins the shared
  map once Settings.sightings_to_add different sorties have seen it; its
  centre and size are the mean of theirs. Only a Scout that comes home
  brings its sightings. Off with --no-refine. With Settings.corroborate
  (docs/spec.md 'Rules on trial') a launching Scout is handed the craters
  other Scouts reported, and its sightings confirm or reject those it drove
  round (Campaign.corroborate).
- Finds (step 9): each new candidate find is assigned to a different Scout
  (the one with the fewest tasks waiting, then by name). A search left open
  by the battery rule goes back to the same Scout; a drill deferred for the
  battery goes to the Scout that confirmed it.
- Survey blocks are handed out nearest first; a block left part-way resumes
  at the first lane not finished.
"""
from __future__ import annotations

import argparse
import dataclasses
import heapq
import math
import time

import numpy as np

from sim.orbital_map import map_sigmas_m, with_map_err
from sim.settings import Settings
from sim.sortie import Sortie, World


class Campaign:
    def __init__(self, ground, seed, settings: Settings, nav, run_id, n_scouts, sorties_per_scout, refine=True,
                 rng_seed=0):
        self.s = settings
        self.W = World(ground, seed, settings, nav, run_id)
        self.refine = refine
        self.n_sorties = sorties_per_scout
        self.rng_seed = rng_seed
        self.scouts = {f"S{k + 1}": {"energy": settings.battery_kwh * 1000.0, "n": 0, "tasks": []}
                       for k in range(n_scouts)}
        self.blocks = {b["id"]: {"block": b, "lane": 0, "done": False, "taken": None} for b in self.W.blocks}
        self.pool = []              # pending crater sightings: {x, y, d, sorties, members}
        self.lead_no = 0            # craters reported so far (Settings.corroborate)
        self.finds = {}             # find id -> find dict with status
        self.dock_free = 0.0
        self.W.rec.meta.update(n_scouts=n_scouts, sorties_per_scout=sorties_per_scout, refine=refine)

    # ------------------------------------------------------------ blocks
    def taker(self, sortie_id):
        def take():
            for bid in sorted(self.blocks, key=lambda k: self.blocks[k]["block"]["dist_m"]):
                b = self.blocks[bid]
                if b["done"] or b["taken"] is not None:
                    continue
                b["taken"] = sortie_id
                return b["block"], b["lane"]
            return None
        return take

    # ------------------------------------------------------------ dock
    def ev(self, type_, t, sortie=None, **kw):
        self.W.rec.event(t=t, type=type_, sortie=sortie, **kw)

    def merge(self, t, sid, sightings):
        """Step 8, for one sortie's sightings."""
        tol, ftol = self.s.sighting_tol_m, self.s.sighting_size_tol_frac
        agree = lambda a, b: (math.hypot(a["x"] - b["x"], a["y"] - b["y"]) <= tol
                              and abs(a["d"] - b["d"]) <= ftol * max(a["d"], b["d"]))
        # one per crater per sortie
        mine = []
        for sg in sightings:
            for m in mine:
                if agree(m, sg):
                    m["members"].append(sg)
                    k = len(m["members"])
                    m["x"] += (sg["x"] - m["x"]) / k
                    m["y"] += (sg["y"] - m["y"]) / k
                    m["d"] += (sg["d"] - m["d"]) / k
                    break
            else:
                mine.append({"x": sg["x"], "y": sg["y"], "d": sg["d"], "members": [sg]})
        cmap = self.W.crater_map
        added = 0
        for m in mine:
            if len(cmap) and np.any((np.hypot(cmap[:, 0] - m["x"], cmap[:, 1] - m["y"]) <= tol)
                                    & (np.abs(cmap[:, 2] - m["d"]) <= ftol * np.maximum(cmap[:, 2], m["d"]))):
                continue        # the map already holds it
            for p in self.pool:
                if sid not in p["sorties"] and agree(p, m):
                    p["sorties"].append(sid)
                    p["means"].append(m)
                    k = len(p["means"])
                    p["x"] = float(np.mean([q["x"] for q in p["means"]]))
                    p["y"] = float(np.mean([q["y"] for q in p["means"]]))
                    p["d"] = float(np.mean([q["d"] for q in p["means"]]))
                    break
            else:
                self.pool.append({"x": m["x"], "y": m["y"], "d": m["d"], "sorties": [sid], "means": [m]})
        if not self.refine:
            return 0
        keep = []
        for p in self.pool:
            if len(p["sorties"]) >= self.s.sightings_to_add:
                tid = int(np.argmin(np.hypot(self.W.ground.craters[:, 0] - p["x"], self.W.ground.craters[:, 1] - p["y"])
                                    + 0.5 * np.abs(self.W.ground.craters[:, 2] - p["d"])))
                self.W.crater_map = np.vstack([self.W.crater_map, [p["x"], p["y"], p["d"]]])
                self.W.crater_map_truth = np.vstack([self.W.crater_map_truth, self.W.ground.craters[tid]])
                self.ev("crater_added", t, sid, x=p["x"], y=p["y"], d=p["d"], sorties=p["sorties"], true_id=tid,
                        true=self.W.ground.craters[tid])
                added += 1
            else:
                keep.append(p)
        self.pool = keep
        if added:
            self.W.know.set_map(self.W.crater_map)
            self.W.home = self.W.know.home_field(self.W.dock_map)
        return added

    def corroborate(self, t, scout, sid, sightings, done):
        """Step 8 with Settings.corroborate. A crater a Scout reports that the
        map lacks is a lead. It joins the map when a different Scout's
        sighting agrees: centres within their combined 95% bounds (2.45 sigma)
        or sighting_tol_m, sizes within sighting_size_tol_frac, and the mean
        of the two, weighted by their variances, known to sighting_tol_m at
        95%. A lead whose second Scout drove round it (`done`) and did not see
        it is dropped. A report within the combined bound of a crater the map
        holds is taken for that crater."""
        tol, ftol = self.s.sighting_tol_m, self.s.sighting_size_tol_frac
        map_sigma = map_sigmas_m(with_map_err(self.s))[0]
        near = lambda dx, dy, s1, s2: math.hypot(dx, dy) <= max(tol, 2.45 * math.hypot(s1, s2))
        added, keep, agreed = 0, [], set()
        cmap = self.W.crater_map
        for sg in sorted(sightings, key=lambda q: q["sigma_xy"]):
            sx = max(sg["sigma_xy"], 1e-3)
            if len(cmap) and np.any(np.hypot(cmap[:, 0] - sg["x"], cmap[:, 1] - sg["y"])
                                    <= max(tol, 2.45 * math.hypot(sx, map_sigma))):
                continue
            for p in self.pool:
                if not (near(p["x"] - sg["x"], p["y"] - sg["y"], p["sigma"], sx)
                        and abs(p["d"] - sg["d"]) <= ftol * max(p["d"], sg["d"])):
                    continue
                if scout not in p["scouts"]:
                    w0, w1 = p["sigma"] ** -2, sx ** -2
                    for q in ("x", "y", "d"):
                        p[q] = float((w0 * p[q] + w1 * sg[q]) / (w0 + w1))
                    p["sigma"] = float((w0 + w1) ** -0.5)
                    p["scouts"].append(scout)
                    p["sorties"].append(sid)
                    agreed.add(p["id"])
                elif len(p["scouts"]) == 1 and sx < p["sigma"]:
                    p.update(x=sg["x"], y=sg["y"], d=sg["d"], sigma=sx)     # its own better look
                break
            else:
                self.lead_no += 1
                self.pool.append({"id": self.lead_no, "x": sg["x"], "y": sg["y"], "d": sg["d"], "sigma": sx,
                                  "scouts": [scout], "sorties": [sid], "taken": None})
                self.ev("lead", t, sid, lead=self.lead_no, believed=[sg["x"], sg["y"], sg["d"]], sigma_xy=sx)
        tc = self.W.ground.craters
        for p in self.pool:
            if p["taken"] == sid:
                p["taken"] = None
            if len(p["scouts"]) >= self.s.sightings_to_add and 2.45 * p["sigma"] <= tol:
                tid = int(np.argmin(np.hypot(tc[:, 0] - p["x"], tc[:, 1] - p["y"]) + 0.5 * np.abs(tc[:, 2] - p["d"])))
                self.W.crater_map = np.vstack([self.W.crater_map, [p["x"], p["y"], p["d"]]])
                self.W.crater_map_truth = np.vstack([self.W.crater_map_truth, tc[tid]])
                self.ev("crater_added", t, sid, x=p["x"], y=p["y"], d=p["d"], sorties=p["sorties"], true_id=tid,
                        true=tc[tid], lead=p["id"])
                added += 1
            elif p["id"] in done and p["id"] not in agreed:
                self.ev("lead_rejected", t, sid, lead=p["id"])
            else:
                keep.append(p)
        self.pool = keep
        if added:
            self.W.know.set_map(self.W.crater_map)
            self.W.home = self.W.know.home_field(self.W.dock_map)
        return added

    def assign(self, t, sid, f, kind, to=None):
        if to is None:
            others = [k for k in self.scouts if k != f["scout"]]
            if not others:
                f["status"] = "unchecked (one Scout)"
                return
            to = min(others, key=lambda k: (len(self.scouts[k]["tasks"]), k))
        self.scouts[to]["tasks"].append({"kind": kind, "find": f})
        f["status"] = f"assigned {kind} to {to}"
        self.ev("find_assigned", t, sid, find=f["find"], to=to, kind=kind)

    def dock(self, t, scout, so, summary):
        sid = so.id
        # a Scout that never came home brings the dock no sightings
        brought = so.sightings if summary["outcome"] == "home" else []
        if self.s.corroborate and self.refine:
            added = self.corroborate(t, scout, sid, brought, so.leads_seen if summary["outcome"] == "home" else [])
        else:
            added = self.merge(t, sid, brought)
        for bu in summary["blocks"]:
            b = self.blocks[bu["id"]]
            b["taken"] = None
            b["lane"] = bu["lane_end"]
            b["done"] = bu["lane_end"] >= bu["lanes"]
        for r in so.task_results:
            f = self.finds[r["find"]]
            if r["kind"] == "check":
                if r["result"] == "open":
                    f["status"] = "open"
                    self.assign(t, sid, f, "check", to=scout)
                else:
                    f["status"] = r["result"]
                    f["check"] = r
                    if r["result"] == "confirmed":
                        f["confirmed_at"] = r["believed"]
            elif r["result"] == "deferred":
                self.assign(t, sid, f, "drill", to=scout)
            else:
                f["status"] = "drilled"
                f["drill"] = r
        for f in so.new_finds:
            dup = [g for g in self.finds.values()
                   if math.hypot(g["x"] - f["x"], g["y"] - f["y"]) <= self.s.find_merge_m]
            if dup:
                continue
            self.finds[f["find"]] = f
            self.assign(t, sid, f, "check")
        self.W.finds = list(self.finds.values())     # what the next sorties know of
        self.ev("dock", t, sid, scout=scout, craters_added=added, map_size=len(self.W.crater_map),
                pool=len(self.pool), finds=len(self.finds))

    # ------------------------------------------------------------ the campaign
    def run(self):
        """Launches and docks in sim time order. A sortie is simulated whole
        at its launch; its dock (finds reported, map merged, survey lanes,
        checks assigned) is applied at its end time, so a sortie launched
        earlier sees none of it (docs/spec.md steps 8-9: at the dock)."""
        q = [(0.0, 1, k, name) for k, name in enumerate(self.scouts)]       # (t, 0 dock / 1 launch, ...)
        heapq.heapify(q)
        held = {}
        out = []
        while q:
            t, kind, k, name = heapq.heappop(q)
            sc = self.scouts[name]
            if kind == 0:
                so, summ = held.pop(name)
                self.dock(summ["t_end"], name, so, summ)
                sc["energy"] = so.energy
                if summ["outcome"] != "home":           # lost, stuck, flat or edge: flies no later sortie
                    continue
                if sc["n"] < self.n_sorties:
                    start = max(summ["t_end"], self.dock_free)
                    need = self.s.battery_kwh * 1000.0 - sc["energy"]
                    ready = start + need / (self.s.dock_power_kw * 1000.0) * 3600.0
                    self.dock_free = ready
                    sc["energy"] = self.s.battery_kwh * 1000.0
                    heapq.heappush(q, (ready, 1, k, name))
                continue
            sc["n"] += 1
            sid = f"{name}-{sc['n']:02d}"
            rng = np.random.default_rng(np.random.SeedSequence([self.W.seed, self.rng_seed, int(name[1:]), sc["n"]]))
            so = Sortie(self.W, name, sid, t, sc["energy"], rng)
            tasks, sc["tasks"] = sc["tasks"], []
            if self.s.corroborate and self.refine:
                # craters another Scout reported, none that a Scout now out is checking
                so.leads = [dict(p) for p in self.pool if name not in p["scouts"] and p["taken"] is None]
            summ = so.run(self.taker(sid), tasks)
            for p in self.pool:
                if p.get("id") in so.leads_done:
                    p["taken"] = sid
            out.append(summ)
            print(f"  {sid}: {summ['outcome']}, {summ['odo_m'] / 1000:.2f} km, {summ['fixes']} fixes, "
                  f"{len(summ['finds'])} finds, {summ['sightings']} sightings, tasks {len(tasks)}, "
                  f"{summ['wall_s']:.0f} s", flush=True)
            held[name] = (so, summ)
            heapq.heappush(q, (summ["t_end"], 0, k, name))
        self.W.rec.extra["finds"] = list(self.finds.values())
        self.W.rec.extra["crater_map_end"] = self.W.crater_map
        # what each block has had over the campaign: tracks driven and share of its open ground read
        self.W.rec.extra["blocks_end"] = [
            {"id": bid, "lane": b["lane"], "done": b["done"],
             "lanes": len(b["block"]["lane_plan"]) if "lane_plan" in b["block"] else None,
             "read_share": self.W.block_share[bid]}
            for bid, b in self.blocks.items() if bid in self.W.block_share]
        self.W.rec.extra["pool_end"] = [{k: p[k] for k in ("x", "y", "d", "sorties")} for p in self.pool]
        return out


def settings_with(pairs):
    """Settings with NAME=VALUE overrides, each cast to the field's own type."""
    s = Settings()
    kw = {}
    for p in pairs:
        k, v = p.split("=", 1)
        cur = getattr(s, k)            # unknown names fail here
        if isinstance(cur, bool):
            if v.lower() not in ("true", "false"):
                raise ValueError(f"{k} takes true or false, not {v!r}")
            kw[k] = v.lower() == "true"
        elif isinstance(cur, (int, float)):
            kw[k] = type(cur)(float(v))
        else:
            kw[k] = v
    return dataclasses.replace(s, **kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ground", default="dev-s89_134e-w00001")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--nav", default="standin", choices=["standin", "camera"])
    ap.add_argument("--scouts", type=int, default=2)
    ap.add_argument("--sorties", type=int, default=2, help="sorties per Scout")
    ap.add_argument("--no-refine", action="store_true")
    ap.add_argument("--rng", type=int, default=0)
    ap.add_argument("--id")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="override a Settings field for this run, e.g. --set fix_spacing_m=44.3")
    a = ap.parse_args()
    run_id = a.id or f"camp-{a.nav}-w{a.seed:05d}-n{a.scouts}x{a.sorties}-r{a.rng}"
    t0 = time.perf_counter()
    C = Campaign(a.ground, a.seed, settings_with(a.set), a.nav, run_id, a.scouts, a.sorties, not a.no_refine, a.rng)
    print(f"world ready in {time.perf_counter() - t0:.0f} s")
    C.run()
    d = C.W.rec.write()
    from sim.webprep import prep
    prep(run_id)
    # sim/rules.py on every sortie: a FAIL line for each rule broken
    from sim.rules import Check, Look
    L = Look(run_id)
    for so in L.r["sorties"]:
        sid = so["sortie_id"]
        lines = Check(L, sid).run()
        (L.out / f"{sid}_rules.txt").write_text("\n".join(lines))
        fails = [ln for ln in lines if ln.startswith("FAIL")]
        print(f"  {sid} rules: {len(lines) - len(fails)} pass, {len(fails)} fail")
        for ln in fails:
            print(f"  {sid} {ln}")
    # sim/pathcheck.py on every sortie: a FLAG line for each wasteful pattern, and a picture
    from sim.pathcheck import check as path_check
    from sim.look import Look as PathLook
    PL = PathLook(run_id)
    for so in PL.r["sorties"]:
        flags, lines, png = path_check(PL, so["sortie_id"])
        print(f"  {so['sortie_id']} path: {'FLAG ' + ', '.join(flags) if flags else 'no flags'}  ({png})")
        for ln in lines:
            if ln.startswith("FLAG"):
                print(f"  {so['sortie_id']} {ln}")
    print(f"record: {d}  ({time.perf_counter() - t0:.0f} s); view it at http://localhost:8071/run.html?run={run_id}")


if __name__ == "__main__":
    main()
