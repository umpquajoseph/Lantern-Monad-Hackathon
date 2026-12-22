"""The run record: what a run did, written for the harness (sim/look.py,
sim/rules.py) and Mission Control. Layout in docs/handoffs.md.

    DATA/runs/<run_id>/record.json
    DATA/runs/<run_id>/poses_<sortie_id>.npy       float32, POSE_COLUMNS
    DATA/runs/<run_id>/readings_<sortie_id>.npy    float32, READING_COLUMNS
    DATA/runs/<run_id>/frames/<sortie_id>/<k>.jpg  fix image thumbs

Event types (every event has t, type, and scout and sortie when it has one):

    sortie_start   battery_wh, believed [x, y], true [x, y], block
    route          kind (out | survey | home | search), xy [[x, y], ...] believed, with each
                   fix's half circle in it
    landmarks      list of {map_id, x, y, d, r, s, s_exit, late}, since_fix; s and s_exit the
                   route arc lengths of the half circle's ends
    fix_start      fix, map_id, centre [x, y], d, r, odo, since_fix, bound (95%), spacing (Sortie.spacing),
                   late, behind (a half circle off the route to a landmark the Scout had passed)
    fix_image      fix, frame, true [x, y, h], before [x, y, r95], after [x, y, r95],
                   rims, used, matched, seconds
    drive_image    a drive frame that corrected the belief (Settings.fix_scoring all_craters): true, before,
                   after, rims, used (a mapped crater matched), matched, seconds
    fix_end        fix, result (fixed | circled | missed | aborted), images, used, odo_spent
    sighting       believed [x, y, d], sigma_xy, sigma_d, true_id (nearest true crater, harness only),
                   in_fix; with Settings.sighting_source filter also looks (rim pieces matched), all at the
                   end of the drive
    divert         lidar hazard on the local path; replanned
    find           find, believed [x, y], r95, value, true [x, y], true_wt
    turn_home      reason (sortie length | battery), energy_wh, reserve_wh; battery: needed_wh,
                   home_m, route_m, fixes; sortie length: odo, sortie_out_m
    search_start   find, radius_m, r95_find, r95_self, centre [x, y]
    search_end     find, result (confirmed | rejected | open), believed [x, y], value, true [x, y],
                   true_wt, searched_m
    drill          find, believed [x, y], true [x, y], r95, true_err_m, true_wt
    drill_deferred find, reason
    dock           campaign events (sortie = the one just home):
    crater_added   x, y, d, sorties, true_id, true [x, y, d]
    find_assigned  find, to, kind (check | drill)
    home           true_err_m, energy_wh, outcome (home | lost | flat), reached_believed_dock
    look_around    no path from here: believed, scans (all-round lidar scans), found, forgot (held
                   hazards the scans did not see were dropped to plan)
    stuck          reason
    flat           battery empty where the Scout stopped: believed, true, energy_wh, true_err_m
                   (from the true dock), returning
    edge           the true Scout at the run ground's edge: believed, true, energy_wh, true_err_m, returning
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from sim.terrain import DATA

RUNS_DIR = DATA / "runs"

POSE_COLUMNS = ["t", "x", "y", "bx", "by", "heading", "r95", "energy_wh", "activity", "odo", "since_fix", "fix"]
READING_COLUMNS = ["t", "odo", "x", "y", "bx", "by", "r95", "value", "true_wt"]
ACTIVITIES = ["out", "survey", "fix", "home", "docked", "search", "drill"]


def fix_counts(events):
    """(half circles, counted passes) among events that took at least one image: a half
    circle whose fix_end has images > 0, and every pass_fix (a pass counts only on its
    images). A half circle aborted or abandoned before its first image is no fix."""
    imaged = {e["fix"] for e in events if e["type"] == "fix_end" and e.get("images", 0) > 0}
    circles = sum(1 for e in events if e["type"] == "fix_start" and e["fix"] in imaged)
    passes = sum(1 for e in events if e["type"] == "pass_fix")
    return circles, passes


class Recorder:
    def __init__(self, run_id: str, meta: dict):
        self.run_id = run_id
        self.dir = RUNS_DIR / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.meta = meta
        self.events = []
        self.sorties = []
        self.poses = {}
        self.readings = {}
        self.extra = {}

    def event(self, **e):
        self.events.append(_plain(e))

    def frame(self, sortie_id: str, k: int, thumb):
        if thumb is None:
            return
        d = self.dir / "frames" / sortie_id
        d.mkdir(parents=True, exist_ok=True)
        img = thumb if thumb.ndim == 2 else thumb[:, :, ::-1]
        cv2.imwrite(str(d / f"{k:04d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 85])

    def write(self):
        for sid, rows in self.poses.items():
            np.save(self.dir / f"poses_{sid}.npy", np.asarray(rows, np.float32).reshape(-1, len(POSE_COLUMNS)))
        for sid, rows in self.readings.items():
            np.save(self.dir / f"readings_{sid}.npy", np.asarray(rows, np.float32).reshape(-1, len(READING_COLUMNS)))
        rec = dict(self.meta, run_id=self.run_id, pose_columns=POSE_COLUMNS, reading_columns=READING_COLUMNS,
                   activities=ACTIVITIES, sorties=self.sorties, events=self.events, **self.extra)
        # written whole under another name, then renamed: a run stopped here leaves no record.json
        tmp = self.dir / "record.json.part"
        tmp.write_text(json.dumps(_plain(rec)))
        tmp.replace(self.dir / "record.json")
        return self.dir


def _plain(o):
    if isinstance(o, dict):
        return {k: _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    if isinstance(o, np.ndarray):
        return _plain(o.tolist())
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o


def load(run_id_or_dir):
    d = Path(run_id_or_dir)
    if not d.is_dir():
        d = RUNS_DIR / str(run_id_or_dir)
    rec = json.loads((d / "record.json").read_text())
    rec["dir"] = str(d)
    rec["poses"] = {s["sortie_id"]: np.load(d / f"poses_{s['sortie_id']}.npy") for s in rec["sorties"]}
    rec["readings"] = {s["sortie_id"]: np.load(d / f"readings_{s['sortie_id']}.npy") for s in rec["sorties"]
                       if (d / f"readings_{s['sortie_id']}.npy").exists()}
    return rec
