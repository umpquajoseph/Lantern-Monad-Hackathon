"""Rule check: test every recorded step and event of a camera batch against the
rules the Scout claims to follow, from the records alone (no sim).

    python -m sim.rule_check <batch> [more batches]

<batch> is a folder name under DATA/campaigns or a path. Prints one table per
batch, rules down the side, most broken first: obeyed, a stated exception,
broken, and the worst broken case. The paper batch gets this check before any
of its numbers is used.

Each rule is judged as the Scout must judge it: the map read where it believed
it was (est - true), the lidar map as it stood before the step (steps.npz map_*
replayed from empty), the path actually driven. Not tested, because the record
lacks what they need: the orbital slope on curved steps (sampled on the chord,
a known fault, judged apart), lidar slope cells (no gradient recorded), the
time and energy forecasts' inputs, retrace steps (not marked per step) and the
neutron reading spacing (readings under the threshold are not recorded).

Record conventions used here (docs/handoffs.md): steps.npz `<sid>.step` columns
t, true_x, true_y, true_heading, est_x, est_y, est_heading, bound95, energy,
activity, goal_x, goal_y. A row's t is the time before that step's own
duration, so step k's duration is t[k + 1] - t[k] and its move is row k-1 to
row k. Lidar map cells are 0.5 m (LidarModel.haz_cell_m), index i along x and j
along y, centre ((i + 0.5) c, (j + 0.5) c), verdict 1 crater, 2 rock, 3 slope.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import fields
from pathlib import Path

import numpy as np

from sim.campaign import crater_keepout_m
from sim.lidar import HAZ_CELL_M
from sim.rover import ROVER_HALF_WIDTH_M, STEP_M, SlopeMap
from sim.settings import DriveModel, Settings, WorldRanges
from sim.terrain import DATA

ACT_RETURN, ACT_SURVEY, ACT_CHECK, ACT_DRILL, ACT_SEARCH = 2, 1, 3, 5, 6
PLAN_CELL_M = 2.0   # SlopeMap.b on the run grounds: the 2 m planning cell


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


def _arc(x, y, x1, y1, h0, h1, f):
    """Points at fractions f along the arc from (x, y) to (x1, y1), the body turning h0 -> h1."""
    c = math.hypot(x1 - x, y1 - y)
    dh = _wrap(h1 - h0)
    if abs(dh) < 1e-6:
        return x + f * (x1 - x), y + f * (y1 - y)
    d = c * (dh / 2) / math.sin(dh / 2)
    t0 = math.atan2(y1 - y, x1 - x) - dh / 2
    k = dh / d
    return x + (np.sin(t0 + k * f * d) - math.sin(t0)) / k, y - (np.cos(t0 + k * f * d) - math.cos(t0)) / k


class Tally:
    def __init__(self):
        self.rows = {}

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


def sortie_rules(T, s, so, es, st, case):
    """22 h, the reserve at the dock, turn-back, fix spacing, photo stops, drills."""
    la = next(e for e in es if e["type"] == "launch")
    da = next((e for e in es if e["type"] == "dock_arrive"), None)
    if da is None:
        T.add(f"sortie within sortie_h", "exception", case)
    else:
        hrs = (da["t"] - la["t"]) / 3600
        T.add("sortie within sortie_h", "obeyed" if hrs <= s.sortie_h + 1e-6 else "broken", case, hrs)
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
            over = e["d_since_fix_m"] - e["due_m"]
            T.add("a fix by the spacing (late: stated exception)",
                  "obeyed" if over <= 0.15 else ("exception" if e.get("late") else "broken"),
                  f"{case} check t {e['t']:.0f}", over)
            if s.fix_stop_model == "exposure":
                T.add("fix_exposure_stop_s at each photo point",
                      "obeyed" if abs(e["stop_s"] - e["stops"] * s.fix_exposure_stop_s) < 0.5 else "broken",
                      f"{case} check t {e['t']:.0f}", abs(e["stop_s"] - e["stops"] * s.fix_exposure_stop_s))
    drills = [e for e in es if e["type"] == "drill"]
    conf = {e["find_id"] for e in es if e["type"] == "search_end" and e["result"] == "confirmed"}
    for e in drills:
        T.add("drill only a confirmed find", "obeyed" if e["find_id"] in conf else "broken", case, 1)
    T.add("at most drill_sites_max drills", "obeyed" if len(drills) <= s.drill_sites_max else "broken",
          case, len(drills))


def keepout_rule(T, rows, keep, x0, y0, st, case):
    """Mapped-crater keep-out (SlopeMap.block_craters, crater_keepout_m): no step
    ends in a closed 2 m cell, read where the Scout believes it is (base_ok_at:
    the true cell shifted by round(offset / b)). Exceptions: it stood in that
    crater's closed cells already, or its goal is there. Also: never inside a
    mapped rim at the believed position."""
    b = PLAN_CELL_M
    tx, ty, ex, ey, gx, gy = st[:, 1], st[:, 2], st[:, 4], st[:, 5], st[:, 10], st[:, 11]
    ci = np.floor((ty - y0) / b).astype(int) + np.rint((ey - ty) / b).astype(int)
    cj = np.floor((tx - x0) / b).astype(int) + np.rint((ex - tx) / b).astype(int)
    cx, cy = x0 + (cj + 0.5) * b, y0 + (ci + 0.5) * b
    gcx, gcy = x0 + (np.floor((gx - x0) / b) + 0.5) * b, y0 + (np.floor((gy - y0) / b) + 0.5) * b

    def inside(px, py, margin):
        out, which = np.zeros(len(px), bool), np.full(len(px), -1)
        for k, (x, y, d) in enumerate(rows):
            m = np.hypot(px - x, py - y) <= d / 2 + margin
            which[m & ~out] = k
            out |= m
        return out, which
    cl, wk = inside(cx, cy, keep)
    rim, _ = inside(ex, ey, 0.0)
    for k in range(1, len(st)):
        if math.hypot(tx[k] - tx[k - 1], ty[k] - ty[k - 1]) < 1e-3:
            continue
        T.add("never inside a mapped crater's rim (believed)", "broken" if rim[k] else "obeyed",
              f"{case} step {k - 1}", 1)
        if not cl[k]:
            T.add("no step ends in a mapped crater's keep-out", "obeyed")
        elif cl[k - 1] and wk[k - 1] == wk[k]:
            T.add("no step ends in a mapped crater's keep-out", "exception")
        else:
            x, y, d = rows[wk[k]]
            if min(math.hypot(gcx[k] - x, gcy[k] - y), math.hypot(gx[k] - x, gy[k] - y)) <= d / 2 + keep:
                T.add("no step ends in a mapped crater's keep-out", "exception")
            else:
                T.add("no step ends in a mapped crater's keep-out", "broken",
                      f"{case} step {k - 1} act {int(st[k, 9])}", d / 2 + keep - math.hypot(ex[k] - x, ey[k] - y))


def lidar_rule(T, z, sid, st, x0, y0, c, case):
    """Lidar crater and rock cells (Rover.add_hazards, _mark: marked within
    ceil(ROVER_HALF_WIDTH_M / cell) grid cells), the map as it stood before
    the step, sampled every half cell as _feasible_many samples it: on the
    chord (the code's check) and on the arc driven. Standing on a mark, a step
    may leave it in one run and must end clear. The arc is broken only when its
    centre comes within ROVER_HALF_WIDTH_M of a crater or rock cell."""
    rr = int(math.ceil(ROVER_HALF_WIDTH_M / c))
    mo, mij, mv = z[f"{sid}.map_o"], z[f"{sid}.map_ij"], z[f"{sid}.map_v"]
    ver, blocks = {}, {}
    for k in range(len(st)):
        if k >= 1:
            xa, ya, ha = st[k - 1, 1:4]
            xb, yb, hb = st[k, 1:4]
            cl = math.hypot(xb - xa, yb - ya)
            if cl > 1e-3:
                dh = float(_wrap(hb - ha))
                d = _step_d(cl, dh)
                n = max(1, int(math.ceil(d / (0.5 * c) - 1e-6)))
                f = np.arange(0, n + 1) / n
                cen = []
                i0, j0 = int(min(xa, xb) // HAZ_CELL_M) - 12, int(min(ya, yb) // HAZ_CELL_M) - 12
                i1, j1 = int(max(xa, xb) // HAZ_CELL_M) + 12, int(max(ya, yb) // HAZ_CELL_M) + 12
                for bi in range(i0 // 16, i1 // 16 + 1):
                    for bj in range(j0 // 16, j1 // 16 + 1):
                        cen += list(blocks.get((bi, bj), ()))
                where = f"{case} step {k - 1}"
                if not cen:
                    T.add("lidar crater/rock marks: the code's chord check", "obeyed")
                    T.add("lidar crater/rock cells: the arc driven, body clear", "obeyed")
                else:
                    C = (np.asarray(cen, float) + 0.5) * HAZ_CELL_M
                    hx = np.rint((C[:, 0] - x0) / c).astype(int)
                    hy = np.rint((C[:, 1] - y0) / c).astype(int)
                    px, py = xa + f * (xb - xa) * (d / cl), ya + f * (yb - ya) * (d / cl)
                    haz = ((np.abs(np.rint((px - x0) / c).astype(int)[:, None] - hx[None]) <= rr)
                           & (np.abs(np.rint((py - y0) / c).astype(int)[:, None] - hy[None]) <= rr)).any(axis=1)
                    if haz[0]:
                        lead = np.logical_and.accumulate(haz)
                        bad = bool((haz & ~lead).any() or haz[-1])
                        T.add("lidar crater/rock marks: the code's chord check", "broken" if bad else "exception",
                              where + " (a lidar slope cell at the start may excuse it: not recorded)", 1)
                    else:
                        T.add("lidar crater/rock marks: the code's chord check", "broken" if haz.any() else "obeyed",
                              where + " (a lidar slope cell at the start may excuse it: not recorded)", 1)
                    ax, ay = _arc(xa, ya, xb, yb, ha, hb, np.linspace(0, 1, 100))
                    gx = np.maximum(np.abs(ax[:, None] - C[None, :, 0]) - HAZ_CELL_M / 2, 0)
                    gy = np.maximum(np.abs(ay[:, None] - C[None, :, 1]) - HAZ_CELL_M / 2, 0)
                    near = float(np.hypot(gx, gy).min())
                    T.add("lidar crater/rock cells: the arc driven, body clear",
                          "broken" if near < ROVER_HALF_WIDTH_M else "obeyed", where, ROVER_HALF_WIDTH_M - near)
        for (i, j), v in zip(mij[mo[k]:mo[k + 1]], mv[mo[k]:mo[k + 1]]):
            i, j, v = int(i), int(j), int(v)
            key = (i // 16, j // 16)
            if ver.get((i, j), 0) in (1, 2):
                blocks[key].discard((i, j))
            if v in (1, 2):
                blocks.setdefault(key, set()).add((i, j))
            ver[(i, j)] = v


def slope_rule(T, sm, st, case):
    """Pitch and roll by heading on the orbital map (_feasible_many), straight
    steps only, read where the Scout believed it was. Standing over the limits
    it may move onto ground no steeper, ending less steep (stated exception)."""
    c = sm.cell
    for k in range(len(st) - 1):
        x, y, h = st[k, 1:4]
        x1, y1, h1 = st[k + 1, 1:4]
        cl = math.hypot(x1 - x, y1 - y)
        if cl < 1e-3:
            continue
        if abs(_wrap(h1 - h)) > 1e-4:
            T.note("orbital pitch and roll: curved steps (not tested here)", "exception", 1)
            continue
        tr = math.atan2(y1 - y, x1 - x)
        d = _step_d(cl, 0.0)
        n = max(1, int(math.ceil(d / (0.5 * c) - 1e-6)))
        f = np.arange(0, n + 1) / n
        ox, oy = st[k, 4] - x, st[k, 5] - y
        sv = sm.sev(x + f * d * math.cos(tr) + ox, y + f * d * math.sin(tr) + oy, np.full(n + 1, h))
        here = float(sm.sev(np.array([x + ox]), np.array([y + oy]), np.array([h]))[0])
        if here > 1.0:
            ok = bool(np.all(sv <= here) and sv[-1] < here)
            T.add("orbital pitch and roll, straight steps", "exception" if ok else "broken",
                  f"{case} step {k}", float(sv.max()))
        else:
            T.add("orbital pitch and roll, straight steps", "obeyed" if np.all(sv <= 1.0) else "broken",
                  f"{case} step {k}", float(sv.max()))


def guard_rules(T, s, so, es, st, x0, y0, finds, final_finds, case):
    """Back-and-forth cells (Rover._note_move, _feasible_many back_in; sorties
    with no retrace, whose steps the record does not mark), a waypoint given up
    not driven to again (drive_to _gave_up), photo points facing the landmark
    (_observe) and taken at their observation points (_survey), the filter updating only during fixes, search rules."""
    b = PLAN_CELL_M
    if so.get("retraces", 0) == 0:
        moves, closed = [], set()
        for k in range(1, len(st)):
            if math.hypot(st[k, 1] - st[k - 1, 1], st[k, 2] - st[k - 1, 2]) < 1e-3:
                continue
            si = (int((st[k - 1, 2] - y0) // b), int((st[k - 1, 1] - x0) // b))
            ei = (int((st[k, 2] - y0) // b), int((st[k, 1] - x0) // b))
            T.add("no step ends in a back-and-forth cell", "broken" if ei in closed and ei != si else "obeyed",
                  f"{case} step {k - 1}", 1)
            moves = (moves + [st[k, 1:3].copy()])[-3:]
            if len(moves) == 3 and np.hypot(*(moves[2] - moves[0])) < 0.5:
                closed.add((int((moves[1][1] - y0) // b), int((moves[1][0] - x0) // b)))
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
            if q["type"] == "reading" and e["t"] < q["t"] <= (end["t"] if end else math.inf):
                dd = math.hypot(q["est"][0] - f["est"][0], q["est"][1] - f["est"][1])
                T.add("search readings inside the search radius", "obeyed" if dd <= e["radius_m"] + 1e-6 else "broken",
                      f"{case} find {e['find_id']} t {q['t']:.0f}", dd - e["radius_m"])


def check_batch(bdir: Path, slope=True) -> Tally:
    T = Tally()
    for rec in sorted(bdir.glob("*/record.json")):
        r = json.loads(rec.read_text(encoding="utf-8"))
        if r.get("nav") is None or not (rec.parent / "steps.npz").exists():
            continue
        s = _settings(r)
        keep = crater_keepout_m(s, _ranges(r))
        rows = np.asarray(r["crater_map"]["start"], float).reshape(-1, 3)
        g = r["ground"]
        x0, y0 = g["x0"], g["y0"]
        z = np.load(rec.parent / "steps.npz")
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
            sortie_rules(T, s, so, es, st, case)
            keepout_rule(T, rows, keep, x0, y0, st, case)
            lidar_rule(T, z, sid, st, x0, y0, float(g["cell"]), case)
            if sm is not None:
                slope_rule(T, sm, st, case)
            guard_rules(T, s, so, es, st, x0, y0, finds, final_finds, case)
        del sm
    return T


def print_table(name, T: Tally):
    print(f"\n## {name}\n")
    print("| rule | obeyed | stated exception | broken | worst broken case |")
    print("|---|---|---|---|---|")
    for rule, c in sorted(T.rows.items(), key=lambda kv: (-kv[1]["broken"], kv[0])):
        w = f"{c['worst'][1]} ({c['worst'][0]:.3g})" if c["worst"] else ""
        print(f"| {rule} | {c['obeyed']} | {c['exception']} | {c['broken']} | {w} |")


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
