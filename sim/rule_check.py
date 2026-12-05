"""Rule check: test every recorded step and event of a camera batch against the
rules the Scout claims to follow, from the records alone (no sim).

    python -m sim.rule_check <batch> [more batches]

<batch> is a folder name under DATA/campaigns or a path. Prints one table per
batch, rules down the side, most broken first: obeyed, a stated exception,
broken, and the worst broken case. The paper batch gets this check before any
of its numbers is used.

Each rule is judged as the Scout must judge it: the map read where it believed
it was when it chose the step (est - true at the row before the move), the
lidar map as it stood before the step (steps.npz map_* replayed from empty),
the arc actually driven, sampled as Rover._feasible_many samples it. The record
keeps positions in float32, so where that rounding could put a point on either
side of a cell edge, or the held offset on either side of a half cell, the
step gets the reading that excuses it most (_leaves). A retrace step
(Rover._retrace_step) backs along the track ignoring the map, so the map rules
count it a stated exception; records before steps.npz `retrace` do not mark
them, and there a backed step in a sortie with retraces that breaks a map rule
is unsettled. Not tested, because the record lacks what they need: lidar slope
cells some heading may cross (no gradient recorded), the time and energy
forecasts' inputs and the neutron reading spacing (readings under the
threshold are not recorded).

Record conventions used here (docs/handoffs.md): steps.npz `<sid>.step` columns
t, true_x, true_y, true_heading, est_x, est_y, est_heading, bound95, energy,
activity, goal_x, goal_y. A row's t is the time before that step's own
duration, so step k's duration is t[k + 1] - t[k] and its move is row k-1 to
row k. Lidar map cells are 0.5 m (LidarModel.haz_cell_m), index i along x and j
along y, centre ((i + 0.5) c, (j + 0.5) c), verdict 1 crater, 2 rock, 3 slope
no heading may cross, 4 slope some heading may cross (older records: 3 for
every slope cell).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import fields
from pathlib import Path

import numpy as np

from sim.campaign import crater_block, crater_keepout_m, make_world
from sim.lidar import HAZ_CELL_M
from sim.rover import ROVER_HALF_WIDTH_M, STEP_M, SlopeMap, arc_points
from sim.settings import DriveModel, Settings, WorldRanges
from sim.terrain import DATA

ACT_RETURN, ACT_SURVEY, ACT_CHECK, ACT_DRILL, ACT_SEARCH = 2, 1, 3, 5, 6
PLAN_CELL_M = 2.0   # SlopeMap.b on the run grounds: the 2 m planning cell
# The slope rule samples a turning step so the heading changes by at most
# this much between samples: the step check's own bound (sim/settings.py
# DriveModel.turn_sample_deg, numerics), so a peak between samples is seen.
SLOPE_TURN_SAMPLE_DEG = DriveModel().turn_sample_deg


def _wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


def _settings(r) -> Settings:
    names = {f.name for f in fields(Settings)}
    return Settings(**{k: v for k, v in r["settings"].items() if k in names})


def _ranges(r) -> WorldRanges:
    names = {f.name for f in fields(WorldRanges)}
    return WorldRanges(**{k: (tuple(v) if isinstance(v, list) else v)
                          for k, v in r.get("world_ranges", {}).items() if k in names})


def _step_d(chord, dh):
    """Arc length of a step from its chord and body turn; STEP_M when a float32
    position puts it a hair over (the sample count depends on it)."""
    d = chord * ((abs(dh) / 2) / math.sin(abs(dh) / 2) if abs(dh) > 1e-6 else 1.0)
    return STEP_M if abs(d - STEP_M) < 0.01 else d


class Tally:
    def __init__(self):
        self.rows = {}
        self.sorties = []   # reported, not judged: hours, hours past sortie_h, the turn-back forecast

    def add(self, rule, kind, case=None, val=0.0):
        c = self.rows.setdefault(rule, {"obeyed": 0, "exception": 0, "broken": 0, "worst": None})
        c[kind] += 1
        if kind == "broken" and (c["worst"] is None or val > c["worst"][0]):
            c["worst"] = (float(val), case)

    def note(self, rule, kind, n):
        c = self.rows.setdefault(rule, {"obeyed": 0, "exception": 0, "broken": 0, "worst": None})
        c[kind] += n


# ------------------------------------------------------------------ per sortie rules
def motion_rules(T, s, st, case):
    """Step length, top speed, turning radius (Settings.min_turn_radius_m), turn-in-place rate."""
    R = s.min_turn_radius_m()
    rate = math.radians(s.cam_turn_rate_deg_s)
    for k in range(1, len(st) - 1):
        dt = st[k + 1, 0] - st[k, 0]
        c = math.hypot(st[k, 1] - st[k - 1, 1], st[k, 2] - st[k - 1, 2])
        dh = float(_wrap(st[k, 3] - st[k - 1, 3]))
        where = f"{case} step {k - 1}"
        if c < 1e-3:
            if abs(dh) > 1e-6:
                need = abs(dh) / rate
                T.add("turn in place no faster than cam_turn_rate_deg_s",
                      "obeyed" if dt >= need - 0.05 else "broken", where, need - dt)
            continue
        d = _step_d(c, dh)
        T.add("step no longer than STEP_M", "obeyed" if d <= STEP_M + 0.01 else "broken", where, d)
        T.add("no faster than top_speed_mps", "obeyed" if d <= s.top_speed_mps * dt * 1.001 + 0.01 else "broken",
              where, d / max(dt, 1e-9))
        lim = min(math.pi, d / R)
        T.add("turn no tighter than the turning radius", "obeyed" if abs(dh) <= lim + 0.005 else "broken",
              where, math.degrees(abs(dh) - lim))


def sortie_rules(T, s, so, es, st, case, all_events=()):
    """22 h, the reserve at the dock, turn-back, fix spacing, photo stops, drills.
    all_events: every sortie's events, for confirmations made on another sortie."""
    la = next(e for e in es if e["type"] == "launch")
    da = next((e for e in es if e["type"] == "dock_arrive"), None)
    if da is not None:
        # sortie_h is the brief's planned sortie length (p. 6), not a hard
        # limit: hours past it and the turn-back forecast's miss are reported
        # (Tally.sorties, print_sorties), not judged.
        hrs = (da["t"] - la["t"]) / 3600
        tb = next((e for e in es if e["type"] == "turn_back"), None)
        T.sorties.append({"case": case, "hours": hrs, "past_h": max(0.0, hrs - s.sortie_h),
                          "turn_back": tb["reason"] if tb else None,
                          "return_fc_h": tb.get("return_h") if tb else None,
                          "return_h": (da["t"] - tb["t"]) / 3600 if tb else None,
                          "forecast_h": tb.get("forecast_h") if tb else None})
        res = s.reserve_frac * s.battery_kwh
        T.add("home with reserve_frac of the battery",
              "obeyed" if da["energy_kwh"] >= res - 1e-6 else
              ("exception" if so["outcome"] in ("below_reserve", "fault_return") else "broken"),
              case, res - da["energy_kwh"])
    tb = next((e for e in es if e["type"] == "turn_back"), None)
    if tb:
        new = [e for e in es if e["t"] > tb["t"] and e["type"] in ("find", "search_start", "drill")]
        act = st[st[:, 0] > tb["t"] + 1, 9]
        bad = len(new) + int(np.isin(act, [ACT_SURVEY, ACT_SEARCH, ACT_DRILL]).sum())
        T.add("after turn-back, only the return", "broken" if bad else "obeyed", case, bad)
    for e in es:
        if e["type"] == "check" and e.get("d_since_fix_m") is not None:
            # Judged where the survey leaves the route (d_since_fix_m, at the
            # fix's start). Stated exceptions: the plan chose a late landmark
            # (late), or the plan left in time (depart_at_m <= due_at_m along
            # its route) and the drive there ran longer than the route. A
            # retry after a fix that gave none is due no sooner than
            # check_min_spacing_m after it (retry_floor_m, campaign_camera
            # _plan_leg_fix), so its due_at_m may lie past the spacing: the
            # floor set the due point when due_at_m equals retry_floor_m.
            over = e["d_since_fix_m"] - e["due_m"]
            ran_over = (not e.get("late") and e.get("depart_at_m") is not None and e.get("due_at_m") is not None
                        and e["depart_at_m"] <= e["due_at_m"] + 0.15)
            T.add("a fix by the spacing (late: stated exception)",
                  "obeyed" if over <= 0.15 else ("exception" if e.get("late") or ran_over else "broken"),
                  f"{case} check t {e['t']:.0f}", over)
            if over > 0.15 and ran_over:
                T.note("a fix by the spacing: a retry after a fix that gave none, check_min_spacing_m on"
                       if (e.get("retry_floor_m") or 0) > 0 and abs(e["due_at_m"] - e["retry_floor_m"]) <= 0.15 else
                       "a fix by the spacing: planned in time, the drive to the survey ran longer", "exception", 1)
            if s.fix_stop_model == "exposure":
                T.add("fix_exposure_stop_s at each photo point",
                      "obeyed" if abs(e["stop_s"] - e["stops"] * s.fix_exposure_stop_s) < 0.5 else "broken",
                      f"{case} check t {e['t']:.0f}", abs(e["stop_s"] - e["stops"] * s.fix_exposure_stop_s))
    drills = [e for e in es if e["type"] == "drill"]
    # Draft 4.4: a drill is for a confirmed deposit, whichever sortie
    # confirmed it, before the drill.
    conf = {}
    for e in list(all_events) or es:
        if e["type"] == "search_end" and e["result"] == "confirmed":
            conf[e["find_id"]] = min(conf.get(e["find_id"], math.inf), e["t"])
    for e in drills:
        T.add("drill only a confirmed find", "obeyed" if conf.get(e["find_id"], math.inf) <= e["t"] else "broken",
              case, 1)
    T.add("at most drill_sites_max drills", "obeyed" if len(drills) <= s.drill_sites_max else "broken",
          case, len(drills))


RETRACE_UNSETTLED = "map rules: unsettled (a backed step in a sortie with retraces, retrace steps not marked)"


def _backed(st, k):
    """Whether the move from row k-1 to row k was driven backwards: the chord
    points behind the body (the chord heading less half the turn)."""
    dh = float(_wrap(st[k, 3] - st[k - 1, 3]))
    return abs(_wrap(math.atan2(st[k, 2] - st[k - 1, 2], st[k, 1] - st[k - 1, 1]) - dh / 2 - st[k - 1, 3])) > math.pi / 2


def _retrace_rows(z, sid, so, st):
    """Per row: 1 when the move to it was a retrace step (steps.npz retrace), 0
    when not, -1 unknown (a record without the mark: a backed move in a sortie
    with retraces)."""
    if f"{sid}.retrace" in z.files:
        return z[f"{sid}.retrace"].astype(np.int8)
    out = np.zeros(len(st), np.int8)
    if so.get("retraces", 0):
        for k in range(1, len(st)):
            if math.hypot(st[k, 1] - st[k - 1, 1], st[k, 2] - st[k - 1, 2]) >= 1e-3 and _backed(st, k):
                out[k] = -1
    return out


def _add_map(T, rule, verdict, rt, where, val):
    """A map rule's verdict on one step. A retrace step ignores the map
    (Rover._retrace_step): broken there is a stated exception; unmarked, it
    is unsettled (RETRACE_UNSETTLED)."""
    if verdict == "broken" and rt == 1:
        verdict = "exception"
    elif verdict == "broken" and rt == -1:
        T.add(RETRACE_UNSETTLED, "broken", f"{where} ({rule})", val)
        return
    T.add(rule, verdict, where, val)


def _step_arc(st, k, c, turn_deg=None):
    """The move from row k-1 to row k as Rover._feasible_many samples it: the
    arc driven (sim/rover.py arc_points), every half cell from where it stands.
    Returns (px, py, phi, held offset (ox, oy), body heading at the start), or
    None for a turn in place. The offset is the estimate minus the truth at row
    k-1: what the Scout held when it chose the step."""
    xa, ya, ha = st[k - 1, 1:4]
    xb, yb = st[k, 1], st[k, 2]
    cl = math.hypot(xb - xa, yb - ya)
    if cl < 1e-3:
        return None
    dh = float(_wrap(st[k, 3] - ha))
    d = _step_d(cl, dh)
    n = max(1, int(math.ceil(d / (0.5 * c) - 1e-6)))
    if turn_deg is not None:
        # Finer than the code's half cell on a turning step: the heading
        # changes by at most turn_deg between samples.
        n = max(n, int(math.ceil(abs(math.degrees(dh)) / turn_deg - 1e-6)))
    f = np.arange(0, n + 1) / n
    # Direction of travel at the start: the body heading, plus pi when backed
    # (the chord points behind the body). Taken from the heading, not the float32
    # chord, so the first sample is judged at the heading it stands at, as in the code.
    phi0 = ha + (math.pi if _backed(st, k) else 0.0)
    px, py, phi = arc_points(xa, ya, phi0, d, dh, f)
    return px, py, phi, (st[k - 1, 4] - xa, st[k - 1, 5] - ya), ha


def _leaves(mask, may=None):
    """_feasible_many's rule for a step that starts on closed ground: it may cross
    closed samples only in one run from where it stands and must end clear.
    mask: the samples closed on every reading the record allows; may: those
    closed on some reading (default mask). The reading that excuses the step
    most: it stands on closed ground if it may (as slope_rule reads where it
    stands at its most severe), the run off it goes on over samples that may be
    closed, and only a sample closed on every reading breaks the rule.
    'obeyed' (never surely on closed ground), 'exception' (stepped off), 'broken'."""
    may = mask if may is None else may
    if not mask.any():
        return "obeyed"
    if may[0]:
        lead = np.logical_and.accumulate(may)
        return "broken" if ((mask & ~lead).any() or mask[-1]) else "exception"
    return "broken"


def keepout_rule(T, keep2m, keep, x0, y0, rows, st, c, eps, rt, case):
    """Mapped-crater keep-out (SlopeMap.block_craters on the start map,
    crater_keepout_m): no sample of the arc driven lies in a closed 2 m cell,
    the map read where the Scout believed it was when it chose the step
    (base_ok_at: true cell [i, j] takes map cell [i + di, j + dj], (di, dj) the
    held offset rounded to whole cells, SlopeMap.map_shift). The Scout cannot
    know the estimate after the step, so that one is not used. Exceptions
    (_feasible_many): stepping off a keep-out it stands in, in one run, ending
    clear; the goal's own cell is open; a retrace step (_add_map). Also: the
    believed position never inside a mapped rim."""
    b = PLAN_CELL_M
    box = [(sx * eps, sy * eps) for sx in (-1, 1) for sy in (-1, 1)]
    rank = {"obeyed": 0, "exception": 1, "broken": 2}
    for k in range(1, len(st)):
        a = _step_arc(st, k, c)
        if a is None:
            continue
        px, py, _, (ox, oy), _ = a
        where = f"{case} step {k - 1} act {int(st[k, 9])}"
        ti, tj = np.floor((py - y0) / b).astype(int), np.floor((px - x0) / b).astype(int)
        # The goal's own cell, true frame; within the record's rounding, any
        # cell the goal may lie in.
        gx, gy = st[k, 10] - ox, st[k, 11] - oy
        goal = np.zeros(len(px), bool)
        for ex_, ey_ in box:
            goal |= (ti == math.floor((gy + ey_ - y0) / b)) & (tj == math.floor((gx + ex_ - x0) / b))
        # The held offset within the record's rounding of a half cell rounds
        # either way (map_shift): each shift it may have taken is read.
        shifts = {(int(round((oy + ey_) / b)), int(round((ox + ex_) / b))) for ex_, ey_ in box + [(0.0, 0.0)]}
        verdict = None
        for di, dj in sorted(shifts):
            # A sample within the record's float32 rounding (eps) of a cell
            # edge: closed on every reading (kept) or on some (kept_any).
            kept = np.ones(len(px), bool)
            kept_any = np.zeros(len(px), bool)
            for ex_, ey_ in box:
                ki = np.floor((py + ey_ - y0) / b).astype(int) + di
                kj = np.floor((px + ex_ - x0) / b).astype(int) + dj
                ins = (ki >= 0) & (ki < keep2m.shape[0]) & (kj >= 0) & (kj < keep2m.shape[1])
                cell = np.zeros(len(px), bool)
                cell[ins] = keep2m[ki[ins], kj[ins]]
                kept &= cell
                kept_any |= cell
            v = _leaves(kept & ~goal, kept_any & ~goal)
            if v == "obeyed" and (kept & goal).any():
                v = "exception"
            if verdict is None or rank[v] < rank[verdict]:
                verdict = v
        depth = 0.0
        if verdict == "broken" and len(rows):
            bx, by = px + ox, py + oy
            depth = float(max(r[2] / 2 + keep - np.hypot(bx - r[0], by - r[1]).min() for r in rows))
        _add_map(T, "no step crosses a mapped crater's keep-out (offset held when chosen)", verdict, rt[k], where, depth)
        ex, ey = st[k, 4], st[k, 5]
        rim = bool(len(rows)) and bool((np.hypot(rows[:, 0] - ex, rows[:, 1] - ey) < rows[:, 2] / 2).any())
        T.add("never inside a mapped crater's rim (believed)", "broken" if rim else "obeyed", where, 1)


def lidar_rule(T, z, sid, st, x0, y0, c, eps, rt, case):
    """Lidar no-go cells on the arc driven, the map as it stood before the step
    (steps.npz map_* replayed), marked on the SlopeMap grid as Rover.add_hazards
    marks them: crater and rock within ceil(ROVER_HALF_WIDTH_M / cell) cells;
    slope cells no heading may cross (map_v 3) their own cell only. Slope cells
    some heading may cross (map_v 4) are judged by heading on a gradient the
    record does not keep: a step that crosses one is not judged on it, and one
    that breaks the other marks but would not if those it may stand on or step
    off over were over the limits at its heading is unsettled
    (_feasible_many's on_haz and run off it count them then). Records before
    map_v 4 call every slope cell 3: there every slope cell is treated as 4.
    Standing on a mark, a step may leave it in one run and must end clear. A
    retrace step: _add_map."""
    rr = int(math.ceil(ROVER_HALF_WIDTH_M / c))
    mo, mij, mv = z[f"{sid}.map_o"], z[f"{sid}.map_ij"], z[f"{sid}.map_v"]
    nogo3 = 3 if bool((mv == 4).any()) else -1
    blocks = {}
    for k in range(len(st)):
        if k >= 1:
            a = _step_arc(st, k, c)
            if a is not None:
                px, py = a[0], a[1]
                cen = []
                i0, j0 = int(px.min() // HAZ_CELL_M) - 6, int(py.min() // HAZ_CELL_M) - 6
                i1, j1 = int(px.max() // HAZ_CELL_M) + 6, int(py.max() // HAZ_CELL_M) + 6
                for bi in range(i0 // 16, i1 // 16 + 1):
                    for bj in range(j0 // 16, j1 // 16 + 1):
                        cen += [(i, j, v) for (i, j), v in blocks.get((bi, bj), {}).items()]
                where = f"{case} step {k - 1} act {int(st[k, 9])}"
                if not cen:
                    T.add("lidar no-go cells, the arc driven", "obeyed")
                else:
                    C = np.asarray(cen, float)
                    hx = np.rint(((C[:, 0] + 0.5) * HAZ_CELL_M - x0) / c).astype(int)
                    hy = np.rint(((C[:, 1] + 0.5) * HAZ_CELL_M - y0) / c).astype(int)
                    r = np.where(np.isin(C[:, 2], (1, 2)), rr, 0)
                    go = np.isin(C[:, 2], (1, 2, nogo3))
                    # A sample within the record's float32 rounding (eps) of a
                    # cell edge hits a mark on every reading (hit) or on some (hit_any).
                    hit = np.ones((len(px), len(C)), bool)
                    hit_any = np.zeros((len(px), len(C)), bool)
                    for ex_, ey_ in [(sx_ * eps, sy_ * eps) for sx_ in (-1, 1) for sy_ in (-1, 1)]:
                        sx = np.rint((px + ex_ - x0) / c).astype(int)[:, None]
                        sy = np.rint((py + ey_ - y0) / c).astype(int)[:, None]
                        h_ = (np.abs(sx - hx[None]) <= r[None]) & (np.abs(sy - hy[None]) <= r[None])
                        hit &= h_
                        hit_any |= h_
                    haz, haz_any = (hit & go[None]).any(axis=1), (hit_any & go[None]).any(axis=1)
                    soft = (hit & ~go[None]).any(axis=1)      # slope cells judged by heading, gradient not recorded
                    soft_any = (hit_any & ~go[None]).any(axis=1)
                    verdict = _leaves(haz, haz_any)
                    if verdict == "broken" and rt[k] == 0 and _leaves(haz, haz_any | soft_any) != "broken":
                        T.add("lidar no-go cells: unsettled (a slope cell judged by heading could excuse it)", "broken", where, 1)
                    else:
                        _add_map(T, "lidar no-go cells, the arc driven", verdict, rt[k], where, int(haz.sum()))
                    if soft.any():
                        T.note("lidar slope cells some heading may cross: crossed, heading not judged", "exception", 1)
        for (i, j), v in zip(mij[mo[k]:mo[k + 1]], mv[mo[k]:mo[k + 1]]):
            i, j, v = int(i), int(j), int(v)
            blk = blocks.setdefault((i // 16, j // 16), {})
            if v:
                blk[(i, j)] = v
            else:
                blk.pop((i, j), None)


def slope_rule(T, sm, st, eps, rt, case):
    """Pitch and roll by heading on the orbital map (_feasible_many), every
    step, straight or curved, sampled on the arc driven at the direction of
    travel there, the map read where the Scout believed it was when it chose
    the step: every half cell, and on a turning step every
    SLOPE_TURN_SAMPLE_DEG of heading, so the rule sees the ground between the
    code's own samples. Standing over the limits it may move onto ground no
    steeper, ending less steep (stated exception). A retrace step: _add_map."""
    c = sm.cell
    for k in range(1, len(st)):
        a = _step_arc(st, k, c, turn_deg=SLOPE_TURN_SAMPLE_DEG)
        if a is None:
            continue
        px, py, phi, (ox, oy), body = a
        # Within the record's float32 rounding (eps) a sample may lie on either
        # side of a LOLA cell edge: each sample is judged at its least severe
        # reading, where it stands at its most severe.
        box = [(sx * eps, sy * eps) for sx in (-1, 1) for sy in (-1, 1)]
        sv = np.min([sm.sev(px + ox + ex_, py + oy + ey_, phi) for ex_, ey_ in box], axis=0)
        here = max(float(sm.sev(np.array([px[0] + ox + ex_]), np.array([py[0] + oy + ey_]), np.array([body]))[0])
                   for ex_, ey_ in box)
        curved = abs(_wrap(st[k, 3] - st[k - 1, 3])) > 1e-4
        rule = "orbital pitch and roll, curved steps (arc)" if curved else "orbital pitch and roll, straight steps"
        if here > 1.0:
            ok = bool(np.all(sv <= here) and sv[-1] < here)
            _add_map(T, rule, "exception" if ok else "broken", rt[k], f"{case} step {k - 1}", float(sv.max()))
        else:
            _add_map(T, rule, "obeyed" if np.all(sv <= 1.0) else "broken", rt[k], f"{case} step {k - 1}", float(sv.max()))


def guard_rules(T, s, so, es, st, x0, y0, finds, final_finds, z, sid, rt, eps, case):
    """Back-and-forth cells (Rover._note_move, _feasible_many back_in), a
    waypoint given up not driven to again (drive_to _gave_up), photo points
    facing the landmark (_observe) and taken at their observation points
    (_survey), the filter updating only during fixes, search rules.

    Back-and-forth: no step ends in a cell the guard closed, other than the one
    it starts in, every reading of the end within the record's rounding. The
    cells are steps.npz pingpong, closed from their row on. Records without
    it: replayed from the moves as _note_move fires, in sorties with no
    retrace (retrace steps not marked); a firing whose turnaround lies in the
    cell the Scout stands in closes the local plan's next cell, which the
    record does not keep, so that firing is not judged.

    Search readings: only the search's own readings are held to its radius,
    those on its grid (Sortie._search_grid, reading). A reading on a fix
    survey inside the grid, or on the drive back to the grid, is an ordinary
    one. Records with reading `search_find_id` name the search; older ones
    are judged by the activity of the move the reading followed
    (ACT_SEARCH). There a grid point read just after a drive back from a
    survey carries that drive's activity and is not judged."""
    b = PLAN_CELL_M
    box = [(sx * eps, sy * eps) for sx in (-1, 1) for sy in (-1, 1)]

    def cells(p):
        return {(int((p[1] + ey_ - y0) // b), int((p[0] + ex_ - x0) // b)) for ex_, ey_ in box}

    rec = z[f"{sid}.pingpong"] if f"{sid}.pingpong" in z.files else None
    if rec is not None or so.get("retraces", 0) == 0:
        moves, closed, j = [], set(), 0
        for k in range(1, len(st)):
            while rec is not None and j < len(rec) and rec[j, 0] <= k - 1:
                closed.add((int(rec[j, 1]), int(rec[j, 2])))
                j += 1
            if math.hypot(st[k, 1] - st[k - 1, 1], st[k, 2] - st[k - 1, 2]) < 1e-3:
                continue
            si, ei = cells(st[k - 1, 1:3]), cells(st[k, 1:3])
            bad = all(e in closed and e not in si for e in ei)
            T.add("no step ends in a back-and-forth cell",
                  ("exception" if rt[k] == 1 else "broken") if bad else "obeyed", f"{case} step {k - 1}", 1)
            if rec is not None:
                continue
            moves = (moves + [st[k, 1:3].copy()])[-3:]
            if len(moves) == 3 and np.hypot(*(moves[2] - moves[0])) < 0.5:
                mid = cells(moves[1])
                if len(mid) == 1 and not (mid & cells(moves[2])):
                    closed |= mid
                else:
                    T.note("back-and-forth firings whose cell the record does not keep: not judged", "exception", 1)
                moves = []
    for i, e in enumerate(es):
        if e["type"] == "waypoint_skipped" and e["reason"] != "passed_by_fix":
            # the next drive (rows up to the next waypoint event or check) must not head for it
            t_end = next((q["t"] for q in es[i + 1:] if q["type"] in ("waypoint_skipped", "check")), math.inf)
            gx, gy = e["goal"]
            rows = np.flatnonzero((st[:, 0] > e["t"] + 1) & (st[:, 0] < t_end)
                                  & (np.abs(st[:, 10] - gx) < 0.02) & (np.abs(st[:, 11] - gy) < 0.02))
            n = sum(1 for k in rows if k + 1 < len(st)
                    and math.hypot(st[k + 1, 1] - st[k, 1], st[k + 1, 2] - st[k, 2]) > 1e-3)
            T.add("a waypoint just given up is not driven to again", "broken" if n else "obeyed",
                  f"{case} skip {e['reason']} t {e['t']:.0f}", n)
    t_prev = -math.inf
    for e in (q for q in es if q["type"] == "check"):
        lx, ly = e["landmark"][0], e["landmark"][1]
        for k in np.flatnonzero((st[:, 0] > t_prev) & (st[:, 0] < e["t"]) & (st[:, 9] == ACT_CHECK)):
            if k < 1 or k + 1 >= len(st):
                continue
            if st[k + 1, 0] - st[k, 0] >= 60 - 1e-3 and math.hypot(st[k, 1] - st[k - 1, 1], st[k, 2] - st[k - 1, 2]) < 1e-3:
                want = math.atan2(ly - st[k - 1, 5], lx - st[k - 1, 4])   # the estimate before the frame updates it
                off = abs(math.degrees(_wrap(want - st[k, 6])))
                T.add("face the landmark at a photo point", "obeyed" if off < 1.0 else "broken",
                      f"{case} step {k}", off)
                # _survey_points: observation points on a ring fix_survey_offset_m outside the
                # rim; arrived within cam_arrive_m, or blocked_arrive_m on no-go ground (stated)
                ring = abs(math.hypot(st[k - 1, 4] - lx, st[k - 1, 5] - ly) - (e["landmark"][2] / 2 + s.fix_survey_offset_m))
                T.add("each exposure at its observation point (believed)",
                      "obeyed" if ring <= s.cam_arrive_m + 0.01 else
                      ("exception" if ring <= DriveModel().blocked_arrive_m + 0.01 else "broken"),
                      f"{case} step {k}", ring)
        t_prev = e["t"]
    bd = st[:, 7]
    for k in range(1, len(st)):
        if st[k, 9] != ACT_CHECK:
            T.add("the filter updates only during a fix", "broken" if bd[k] < bd[k - 1] * 0.95 - 0.05 else "obeyed",
                  f"{case} step {k}", bd[k - 1] - bd[k])
    for e in es:
        if e["type"] != "search_start":
            continue
        T.add("the searcher is not the finder", "obeyed" if finds[e["find_id"]]["scout"] != e["scout"] else "broken",
              f"{case} find {e['find_id']}", 1)
        end = next((q for q in es if q["t"] >= e["t"] and q["type"] in ("search_end", "search_abandoned")
                    and q["find_id"] == e["find_id"]), None)
        f = final_finds.get(e["find_id"], finds[e["find_id"]])
        for q in es:
            if (q["type"] == "reading" and e["t"] < q["t"] <= (end["t"] if end else math.inf)
                    and _search_own(q, e["find_id"], st)):
                dd = math.hypot(q["est"][0] - f["est"][0], q["est"][1] - f["est"][1])
                T.add("search readings inside the search radius", "obeyed" if dd <= e["radius_m"] + 1e-6 else "broken",
                      f"{case} find {e['find_id']} t {q['t']:.0f}", dd - e["radius_m"])


def _search_own(q, fid, st):
    """Whether reading event q is one of search fid's own readings
    (guard_rules). Event times are rounded to 0.1 s; a steps.npz row's t is
    the time before its move, so the move a reading followed is the last
    row before the reading's time less that rounding."""
    if "search_find_id" in q:
        return q["search_find_id"] == fid
    k = int(np.searchsorted(st[:, 0], q["t"] - 0.05, side="left")) - 1
    return k >= 0 and int(st[k, 9]) == ACT_SEARCH


def check_batch(bdir: Path, slope=True) -> Tally:
    T = Tally()
    for rec in sorted(bdir.glob("*/record.json")):
        r = json.loads(rec.read_text(encoding="utf-8"))
        if r.get("nav") is None or not (rec.parent / "steps.npz").exists():
            continue
        s = _settings(r)
        keep = crater_keepout_m(s, _ranges(r))
        # The start map the Scouts plan round (campaign_camera: block_craters on
        # w.map_start; sim/drive_check.py reads it the same way). The record's
        # crater_map.start is cut to the driven neighbourhood.
        rows = np.asarray(make_world(r["seed"], s, _ranges(r), r["summary"]["site"]).map_start, float).reshape(-1, 3)
        g = r["ground"]
        x0, y0 = g["x0"], g["y0"]
        # The record keeps positions in float32: two of its steps at these coordinates.
        eps = 2.0 * float(np.spacing(np.float32(max(abs(v) for v in g["bounds"]))))
        z = np.load(rec.parent / "steps.npz")
        # SlopeMap.block_craters: the 2 m cells (centres x0 + (j + 0.5) b) within a mapped crater's radius plus keep
        nx2 = int(math.ceil((g["bounds"][2] - x0) / PLAN_CELL_M)) + 2
        ny2 = int(math.ceil((g["bounds"][3] - y0) / PLAN_CELL_M)) + 2
        keep2m = crater_block(rows, x0 + (np.arange(nx2) + 0.5) * PLAN_CELL_M,
                              y0 + (np.arange(ny2) + 0.5) * PLAN_CELL_M, keep)
        sm = None
        if slope and r["settings"].get("plan_slope") == "orbital":
            from sim.psr_sites import load_site
            gr = np.load(DATA / "terrain" / g["file"])
            sm = SlopeMap(gr["height"], float(gr["x0"]), float(gr["y0"]), float(gr["cell"]), mode=s.slope_test,
                          pitch_deg=s.pitch_limit_deg, roll_deg=s.roll_limit_deg)
            site = load_site(r["terrain"]["site"])
            sm.use_orbital(site["slope"], site["x0"], site["y0"], site["cell"], height=site["height"])
            del gr, site
        finds = {e["find_id"]: e for e in r["events"] if e["type"] == "find"}
        final_finds = {f["find_id"]: f for f in r.get("finds", [])}
        for so in r["sorties"]:
            sid = so["sortie_id"]
            if f"{sid}.step" not in z.files:
                continue
            st = z[f"{sid}.step"].astype(np.float64)
            es = [e for e in r["events"] if e.get("sortie_id") == sid]
            case = f"{r['run_id']} {r['terrain']['site']} {sid}"
            motion_rules(T, s, st, case)
            sortie_rules(T, s, so, es, st, case, r["events"])
            # The craters whose keep-out could reach this sortie's believed track.
            reach = float(rows[:, 2].max()) / 2 + keep + STEP_M if len(rows) else 0.0
            near = ((rows[:, 0] > st[:, 4].min() - reach) & (rows[:, 0] < st[:, 4].max() + reach)
                    & (rows[:, 1] > st[:, 5].min() - reach) & (rows[:, 1] < st[:, 5].max() + reach))
            rt = _retrace_rows(z, sid, so, st)
            keepout_rule(T, keep2m, keep, x0, y0, rows[near], st, float(g["cell"]), eps, rt, case)
            lidar_rule(T, z, sid, st, x0, y0, float(g["cell"]), eps, rt, case)
            if sm is not None:
                slope_rule(T, sm, st, eps, rt, case)
            guard_rules(T, s, so, es, st, x0, y0, finds, final_finds, z, sid, rt, eps, case)
        del sm
    return T


def print_table(name, T: Tally):
    print(f"\n## {name}\n")
    print("| rule | obeyed | stated exception | broken | worst broken case |")
    print("|---|---|---|---|---|")
    for rule, c in sorted(T.rows.items(), key=lambda kv: (-kv[1]["broken"], kv[0])):
        w = f"{c['worst'][1]} ({c['worst'][0]:.3g})" if c["worst"] else ""
        print(f"| {rule} | {c['obeyed']} | {c['exception']} | {c['broken']} | {w} |")
    print_sorties(T)


def print_sorties(T: Tally):
    """Reported, not judged: each docked sortie's hours, hours past sortie_h,
    and for a turn-back the return the Scout forecast (turn_back return_h)
    against the return driven (turn_back to dock_arrive)."""
    S = T.sorties
    if not S:
        return
    past = [r for r in S if r["past_h"] > 0]
    tb = [r for r in S if r["return_fc_h"] is not None]
    print(f"\nSorties docked: {len(S)}. Past sortie_h: {len(past)}, "
          f"worst {max((r['past_h'] for r in S), default=0.0):.2f} h past.")
    if tb:
        miss = np.array([r["return_h"] - r["return_fc_h"] for r in tb])
        print(f"Turn-backs: {len(tb)}. Return driven minus return forecast: "
              f"mean {miss.mean():+.2f} h, worst {miss.max():+.2f} h, {int((miss > 0).sum())} slower than forecast.")
    print("\n| sortie | hours | past sortie_h | turn-back | forecast at turn-back | return forecast | return driven |")
    print("|---|---|---|---|---|---|---|")
    f = lambda v: "" if v is None else f"{v:.2f}"
    for r in sorted(S, key=lambda r: -r["past_h"]):
        if r["turn_back"] is None and r["past_h"] == 0:
            continue
        print(f"| {r['case']} | {r['hours']:.2f} | {r['past_h']:.2f} | {r['turn_back'] or ''} | "
              f"{f(r['forecast_h'])} | {f(r['return_fc_h'])} | {f(r['return_h'])} |")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", nargs="+", help="folder under DATA/campaigns, or a path")
    ap.add_argument("--no-slope", action="store_true", help="skip the orbital slope rule (loads each run's ground)")
    a = ap.parse_args(argv)
    for b in a.batch:
        p = Path(b) if Path(b).is_dir() else DATA / "campaigns" / b
        if not p.is_dir():
            sys.exit(f"no batch folder {b}")
        print_table(p.name, check_batch(p, slope=not a.no_slope))


if __name__ == "__main__":
    main()
