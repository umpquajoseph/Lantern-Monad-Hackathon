"""One Scout's sortie, the workflow of docs/spec.md steps 1 to 7.

    python -m sim.sortie --ground dev-s89_134e-w00001 --seed 1 --nav standin --id dev-sortie

The Scout leaves the dock (step 1), drives a planned route at top speed in
straight segments (step 2), dead-reckons between fixes (step 3), fixes on
landmark craters by half circles (step 4), logs unmapped craters from its
camera every Settings.sighting_spacing_m (step 5), reads for ice every
Settings.reading_spacing_m (step 6), and turns home by the battery rule
(step 7). The dock's merge and the second Scout's checks (steps 8 and 9)
are campaign steps, built on top of this.

The truth (true pose, odometry slip, ground, ice) lives here; the Scout's
own knowledge is its navigation belief (`nav`, docs/handoffs.md), its
orbital map (sim/plan.py Knowledge) and its lidar record (sim/lidar.py).
Every decision is made from the Scout's knowledge.
"""
from __future__ import annotations

import argparse
import math
import time
from dataclasses import asdict, replace

import numpy as np

from sim.grid_plan import astar, nearest_free, shorten
from sim.ground import Ground
from sim.ice import Ice
from sim.lidar import Lidar
from sim.plan import GridGeom, Knowledge, point_at, polyline_s, project, schedule_landmarks
from sim.record import ACTIVITIES, Recorder
from sim.settings import Footprint, Settings
from sim.terrain import campaign_world

OUT, SURVEY, FIX, HOME, DOCKED = (ACTIVITIES.index(a) for a in ACTIVITIES)


class TurnHome(Exception):
    """The battery rule fired."""


class Stuck(Exception):
    """No route to where the Scout must go."""


class World:
    """Everything shared by the Scouts of one run: truth and the dock's knowledge."""

    def __init__(self, ground_name: str, seed: int, settings: Settings, nav_kind: str, run_id: str):
        self.s = settings
        self.seed = seed
        self.nav_kind = nav_kind
        self.ground = Ground.load(ground_name)
        g = self.ground
        self.w = campaign_world(g.meta["site"], int(g.meta["seed"]))
        if int(g.meta["seed"]) != seed:
            raise ValueError(f"ground {ground_name} was built for world seed {g.meta['seed']}, not {seed}")
        self.geom = GridGeom(g.x0, g.y0, g.cell, g.shape)
        self.know = Knowledge(self.geom, self.w, settings, Footprint().side_m / 2, settings.edge_margin_m)
        # the starting map: the world's orbital map over this ground
        m = self.w.map_start
        inside = (m[:, 0] > g.x0) & (m[:, 0] < g.x_max) & (m[:, 1] > g.y0) & (m[:, 1] < g.y_max)
        self.crater_map = m[inside].copy()
        # the true crater each map row stands for (harness and stand-in only; the Scout never sees it)
        self.crater_map_truth = self.w.craters[self.w.map_index[inside]]
        self.know.set_map(self.crater_map)
        self.ice = Ice(self.w.ice, settings)
        self.dock_true = np.array(self.w.dock, np.float64)
        self.dock_map = self.dock_true + np.array(self.w.draws["dock_reg_err"])
        self.home = self.know.home_field(self.dock_map)
        self.blocks = self.know.blocks(self.home, settings.survey_block_m)
        self.block_state = {b["id"]: {"done": False, "lane": 0} for b in self.blocks}
        self.finds = []
        self.rec = Recorder(run_id, {
            "ground": ground_name, "site": g.meta["site"], "seed": seed, "nav": nav_kind,
            "settings": asdict(settings), "world_draws": self.w.draws,
            "dock_true": self.dock_true, "dock_map": self.dock_map,
            "ground_box": [g.x0, g.x_max, g.y0, g.y_max],
            "ice": self.w.ice,
            "crater_map_start": self.crater_map,
            "crater_map_truth": self.crater_map_truth,
            "blocks": [{k: b[k] for k in ("id", "dist_m", "cells")} for b in self.blocks],
        })

    def make_nav(self, rng):
        if self.nav_kind == "standin":
            from sim.nav_standin import StandinNav
            nav = StandinNav(self.ground, self.s, rng)
            nav.map_truth_xy = self.crater_map_truth
            return nav
        if self.nav_kind == "camera":
            from sim.camera import CameraNav
            return CameraNav(self.ground, self.s, rng)
        raise ValueError(self.nav_kind)


class Sortie:
    def __init__(self, world: World, scout: str, sortie_id: str, t0: float, battery_wh: float, rng):
        self.W = world
        self.s = world.s
        self.g = world.ground
        self.know = world.know
        self.scout = scout
        self.id = sortie_id
        self.rng = rng
        self.t = t0
        self.energy = battery_wh
        self.reserve = self.s.reserve_frac * self.s.battery_kwh * 1000.0
        self.true = world.dock_true.copy()
        self.heading = 0.0
        self.slip = world.w.draws["drift_frac"] if self.s.odometry_slip_from_world else 0.0
        self.nav = world.make_nav(rng)
        self.nav.start(tuple(world.dock_map), world.w.draws["dock_reg_sigma_m"], world.crater_map)
        self.lidar = Lidar(self.g, self.s)
        self.corr = np.zeros(2)            # sum of fix corrections: believed minus dead reckoning
        self.odo = 0.0
        self.since_fix = 0.0
        self.next_reading = 0.0
        self.next_sighting = self.s.sighting_spacing_m
        self.activity = OUT
        self.returning = False
        self.fix_no = 0
        self.frame_no = 0
        self.fix_id = -1
        self.fix_extra = []                # odometer each fix cost beyond route progress
        self.last_landmark = -1
        self.progress = 0.0                # route arc length progressed, all routes
        self.home_ratio = None
        self.next_home_check = 0.0
        self.home_last = None
        self.fix_odo = []                  # odometer spent in each fix
        self.fix_guess = []                # fix_cost_guess of each fix at its start
        self.poses = []
        self.readings = []
        self.steps = 0
        self.timing = {"nav": 0.0, "plan": 0.0, "lidar": 0.0, "step": 0.0}
        self.e_per_m = (self.s.drive_w + self.s.hotel_w) / self.s.top_speed_mps / 3600.0   # Wh per metre

    # ------------------------------------------------------------ helpers
    def ev(self, type_, **kw):
        self.W.rec.event(t=self.t, type=type_, scout=self.scout, sortie=self.id, **kw)

    def believed(self):
        x, y, _ = self.nav.estimate()
        return np.array([x, y])

    def pose_row(self):
        bx, by, r95 = self.nav.estimate()
        self.poses.append([self.t, self.true[0], self.true[1], bx, by, self.heading, r95, self.energy,
                           self.activity, self.odo, self.since_fix, self.fix_id])

    def blocked_window(self, win):
        i0, j0, i1, j1 = win
        H, W = self.g.shape
        i0, j0, i1, j1 = max(i0, 0), max(j0, 0), min(i1, H), min(j1, W)
        b = self.know.blocked[i0:i1, j0:j1] | self.lidar.blocked_window((i0, j0, i1, j1), self.corr)
        return b, (i0, j0, i1, j1)

    def detour(self):
        """Distance driven outside fixes per metre of route progressed outside
        fixes this sortie (lidar detours, rejoining the route); 1 until 500 m."""
        if self.progress < 500.0:
            return 1.0
        fix_m = float(sum(self.fix_odo))
        return max((self.odo - fix_m) / self.progress, 1.0)

    def home_plan(self):
        """The way home as the Scout would drive it now: the route to the
        believed dock on its map, plus each fix scheduled on that route (half
        circle, and the way out to it and back). Returns (metres, fixes, route m)."""
        b = self.believed()
        route = self.know.route(b, self.W.dock_map)
        if route is None:
            return np.inf, 0, np.inf
        L = float(polyline_s(route)[-1]) * self.detour()
        lms = schedule_landmarks(route, self.W.crater_map, self.since_fix, self.s.fix_spacing_m,
                                 self.s.fix_crater_d_m, self.s.fix_survey_offset_m, self.s.fix_detour_m)
        extra = 0.0
        for lm in lms:
            extra += self.fix_cost_guess(route, lm)
        return L + extra * self.fix_cost_factor(), len(lms), L

    def fix_cost_guess(self, route, lm):
        """A fix's distance by geometry: the half circle and the way out to it and back."""
        off = project(route, polyline_s(route), np.array([lm["x"], lm["y"]]))[1]
        return math.pi * lm["r"] + 2.0 * max(off - lm["r"], 0.0)

    def fix_cost_factor(self):
        """Measured distance of this sortie's fixes over their geometric guess
        (circles completed, arcs skirting hazards); 1 until five fixes."""
        if len(self.fix_guess) < 5:
            return 1.0
        return max(sum(self.fix_odo[:len(self.fix_guess)]) / max(sum(self.fix_guess), 1.0), 1.0)

    # ------------------------------------------------------------ one step
    def step(self, target, face=None):
        """Move up to one step toward `target` (believed frame). The body
        faces `face` if given (crabbing during a fix), else the motion."""
        t0 = time.perf_counter()
        b = self.believed()
        v = np.asarray(target, np.float64) - b
        dist = float(np.hypot(*v))
        if dist < 1e-6:
            return 0.0
        d = min(self.s.step_m, dist)
        u = v / dist
        self.heading = math.atan2(*(np.asarray(face) - b)[::-1]) if face is not None else math.atan2(u[1], u[0])
        # truth: heading exact, distance short of what odometry counts by the slip
        self.true += u * d * (1.0 - self.slip)
        tn = time.perf_counter()
        self.nav.move(float(u[0] * d), float(u[1] * d))
        self.timing["nav"] += time.perf_counter() - tn
        self.odo += d
        self.since_fix += d
        dt = d / self.s.top_speed_mps
        self.t += dt
        self.energy -= self.e_per_m * d
        self.steps += 1
        if self.steps > self.s.max_steps:
            raise Stuck("max_steps")
        tl = time.perf_counter()
        ti, tj, haz = self.lidar.scan(self.true, self.heading, None)
        err = self.believed() - self.true
        self.lidar.record(ti, tj, haz, err, self.corr)
        self.timing["lidar"] += time.perf_counter() - tl
        while self.odo >= self.next_reading:
            self.read_ice()
            self.next_reading += self.s.reading_spacing_m
        if self.odo >= self.next_sighting:
            if self.activity != FIX:
                self.sighting_frame()
            self.next_sighting += self.s.sighting_spacing_m
        self.pose_row()
        self.timing["step"] += time.perf_counter() - t0
        if not self.returning:
            self.check_battery()
        return d

    def check_battery(self):
        """docs/spec.md step 7. Every Settings.home_check_m the way home is
        planned in full (home_plan); in between, the driving distance to the
        dock on the map is scaled by the last plan's ratio. The Scout turns when
        what is left above the reserve would not also cover the next check."""
        b = self.believed()
        i, j = self.W.geom.cell_of(*b)
        home_m = self.W.home[i, j]
        if not np.isfinite(home_m):
            c = nearest_free(self.know.blocked, (i, j))
            home_m = self.W.home[c] if c is not None else np.inf
        if self.odo >= self.next_home_check or self.home_ratio is None:
            tp = time.perf_counter()
            m, n_fix, L = self.home_plan()
            self.home_last = (m, n_fix, L)
            self.home_ratio = m / max(home_m, 1.0)
            self.next_home_check = self.odo + self.s.home_check_m
            self.timing["plan"] += time.perf_counter() - tp
        need_m = home_m * self.home_ratio
        need = need_m * self.e_per_m
        ahead = self.s.home_check_m * self.e_per_m
        if self.energy - self.reserve <= need + 3 * ahead:
            # near the turn: plan in full every fifth of the check distance
            self.next_home_check = min(self.next_home_check, self.odo + self.s.home_check_m / 5)
        if self.energy - self.reserve <= need + ahead / 5:
            m, n_fix, L = self.home_plan()
            if self.energy - self.reserve > m * self.e_per_m + ahead / 5:
                self.home_ratio = m / max(home_m, 1.0)
                return
            self.ev("turn_home", energy_wh=self.energy, needed_wh=m * self.e_per_m, reserve_wh=self.reserve,
                    home_m=m, route_m=L, fixes=n_fix, believed=b, lookahead_wh=ahead / 5, detour=self.detour(),
                    fix_factor=self.fix_cost_factor())
            raise TurnHome()

    def read_ice(self):
        bx, by, r95 = self.nav.estimate()
        v = self.W.ice.reading(*self.true, self.rng)
        tw = float(self.W.ice.true_wt(*self.true))
        self.readings.append([self.t, self.odo, self.true[0], self.true[1], bx, by, r95, v, tw])
        if v > self.s.find_threshold_wt:
            for f in self.W.finds:
                if math.hypot(f["x"] - bx, f["y"] - by) <= self.s.find_merge_m:
                    return
            f = {"find": len(self.W.finds), "x": bx, "y": by, "r95": r95, "value": v, "scout": self.scout,
                 "sortie": self.id, "t": self.t, "true": [float(self.true[0]), float(self.true[1])], "true_wt": tw}
            self.W.finds.append(f)
            self.ev("find", find=f["find"], believed=[bx, by], r95=r95, value=v, true=f["true"], true_wt=tw)

    def _log_sightings(self, sightings, in_fix):
        if not sightings:
            return
        err = self.believed() - self.true
        tc = self.g.craters
        for sg in sightings:
            tx, ty = sg["x"] - err[0], sg["y"] - err[1]
            # harness only: the true crater nearest in centre and size
            k = int(np.argmin(np.hypot(tc[:, 0] - tx, tc[:, 1] - ty) + 0.5 * np.abs(tc[:, 2] - sg["d"]))) if len(tc) else -1
            self.ev("sighting", believed=[sg["x"], sg["y"], sg["d"]], sigma_xy=sg.get("sigma_xy"),
                    sigma_d=sg.get("sigma_d"), true_id=k, in_fix=in_fix, true_pose=[*self.true, self.heading])

    def sighting_frame(self):
        tn = time.perf_counter()
        r = self.nav.sighting_image((float(self.true[0]), float(self.true[1]), self.heading))
        self.timing["nav"] += time.perf_counter() - tn
        self._log_sightings(r.get("sightings"), in_fix=False)

    # ------------------------------------------------------------ moving
    def local_path(self, target, margin_m=40.0):
        """Straight-segment path (believed xy) from here to target around the
        orbital map and the lidar's hazards, or None."""
        tp = time.perf_counter()
        geom = self.W.geom
        b = self.believed()
        a = geom.cell_of(*b)
        z = geom.cell_of(*target)
        out = None
        for m in (margin_m, margin_m * 3):
            mc = int(m / geom.cell)
            win = (min(a[0], z[0]) - mc, min(a[1], z[1]) - mc, max(a[0], z[0]) + mc + 1, max(a[1], z[1]) + mc + 1)
            blk, win = self.blocked_window(win)
            i0, j0 = win[0], win[1]
            sa = nearest_free(blk, (a[0] - i0, a[1] - j0), 10)
            sz = nearest_free(blk, (z[0] - i0, z[1] - j0), 10)
            if sa is None or sz is None:
                continue
            p = astar(blk, sa, sz)
            if p is not None:
                p = shorten(blk, p)
                out = geom.cells_to_xy(p + [i0, j0])
                out[0] = b
                break
        self.timing["plan"] += time.perf_counter() - tp
        return out

    def path_clear(self, path, k, ahead_m):
        """The next ahead_m of `path` from vertex k crosses no known hazard."""
        if path is None:
            return False
        geom = self.W.geom
        b = self.believed()
        pts = [b] + [path[i] for i in range(k, len(path))]
        left = ahead_m
        for p, q in zip(pts[:-1], pts[1:]):
            L = float(np.hypot(*(q - p)))
            n = max(int(L / (geom.cell * 0.5)), 1)
            for t in np.linspace(0, 1, n + 1)[1:]:
                x, y = p + t * (q - p)
                i, j = geom.cell_of(x, y)
                if self.know.blocked[i, j]:
                    return False
                if self.lidar.blocked_window((i, j, i + 1, j + 1), self.corr)[0, 0]:
                    return False
                left -= L / n
                if left <= 0:
                    return True
        return True

    def goto(self, target, tol=1.0, face=None, max_m=None):
        """Drive to target (believed) around known hazards. Returns "arrived",
        "budget" (drove max_m first) or "nopath"."""
        target = np.asarray(target, np.float64)
        path = None
        k = 1
        driven = 0.0
        while float(np.hypot(*(target - self.believed()))) > tol:
            if path is None or k >= len(path) or not self.path_clear(path, k, 15.0):
                if path is not None and k < len(path):
                    self.ev("divert", believed=self.believed())
                path = self.local_path(target)
                k = 1
                if path is None:
                    return "nopath"
            while k < len(path) and float(np.hypot(*(path[k] - self.believed()))) < 0.5:
                k += 1
            if k >= len(path):
                # the path ends at the free cell nearest a target on no-go ground
                return "nopath" if float(np.hypot(*(target - self.believed()))) > tol else "arrived"
            driven += self.step(path[k], face=face)
            if max_m is not None and driven > max_m:
                return "budget"
        return "arrived"

    # ------------------------------------------------------------ routes
    def follow(self, route, kind):
        """Follow a believed-frame route to its end, fixing on schedule."""
        if route is None or len(route) < 2:
            return
        self.ev("route", kind=kind, xy=route)
        self.route_used = set()
        s_cum = polyline_s(route)
        lms = self.schedule(route, s_cum, 0.0)
        s = 0.0
        idle = 0
        while True:
            steps0 = self.steps
            if idle >= 3 and s_cum[-1] - s < 15.0:
                return                  # at the free ground nearest a route end on no-go ground
            if idle >= 3:
                raise Stuck(f"no progress on {kind} route at s={s:.0f} of {s_cum[-1]:.0f}")
            b = self.believed()
            s_prev = s
            s, off = project(route, s_cum, b, max(int(np.searchsorted(s_cum, s) - 2), 0),
                             int(np.searchsorted(s_cum, s + 3 * self.s.carrot_m)) + 1)
            s = max(s, s_prev)
            self.progress += s - s_prev
            if s_cum[-1] - s < 1.0 and float(np.hypot(*(route[-1] - b))) < 1.5:
                return
            if lms and s >= lms[0]["s"] - 2.0:
                lm = lms.pop(0)
                s_before = s
                odo0 = self.odo
                self.fix(lm, route, s_cum, s)
                b = self.believed()
                s, _ = project(route, s_cum, b, max(int(np.searchsorted(s_cum, s_before) - 2), 0),
                               int(np.searchsorted(s_cum, s_before + 4 * lm["r"] + self.s.carrot_m)) + 1)
                s = max(s, s_before)
                self.fix_extra.append(max(self.odo - odo0 - (s - s_before), 0.0))
                lms = self.schedule(route, s_cum, s)
                continue
            # aim a carrot along the route; skip carrots on known hazards
            aim = s + self.s.carrot_m
            target = point_at(route, s_cum, aim)
            for _ in range(20):
                i, j = self.W.geom.cell_of(*target)
                if not (self.know.blocked[i, j] or self.lidar.blocked_window((i, j, i + 1, j + 1), self.corr)[0, 0]):
                    break
                aim += 5.0
                target = point_at(route, s_cum, aim)
            capped = bool(lms) and lms[0]["s"] <= aim
            if capped:
                target = point_at(route, s_cum, lms[0]["s"])
            if capped and float(np.hypot(*(target - b))) <= 3.0:
                lms[0]["s"] = min(lms[0]["s"], s)        # at the landmark's point: fix now
                continue
            if self.goto(target, tol=2.0, max_m=10.0) == "nopath":
                if s_cum[-1] - s < 15.0:
                    return              # the route ends on ground known to be no-go: close enough
                # carrot unreachable: try further along the route
                for extra in (20, 40, 80, 160):
                    if self.goto(point_at(route, s_cum, aim + extra), tol=2.0, max_m=extra + 40) != "nopath":
                        break
                else:
                    raise Stuck(f"no path along {kind} route at s={s:.0f}")
            idle = idle + 1 if self.steps == steps0 else 0

    def schedule(self, route, s_cum, s_from):
        """Landmarks for the rest of the route from arc length s_from."""
        k = int(np.searchsorted(s_cum, s_from))
        rest = np.vstack([point_at(route, s_cum, s_from), route[k:]]) if k < len(route) else route[-1:]
        if len(rest) < 2:
            return []
        rejoin = float(np.hypot(*(rest[0] - self.believed())))
        lms = schedule_landmarks(rest, self.W.crater_map, self.since_fix, self.s.fix_spacing_m,
                                 self.s.fix_crater_d_m, self.s.fix_survey_offset_m, self.s.fix_detour_m,
                                 exclude=self.route_used | {self.last_landmark}, rejoin_m=rejoin)
        for lm in lms:
            lm["s"] += s_from
            lm["reach"] += s_from
        self.ev("landmarks", list=lms, s_from=s_from, since_fix=self.since_fix)
        return lms

    # ------------------------------------------------------------ fixes
    def fix(self, lm, route, s_cum, s_now):
        """docs/spec.md step 4: a half circle d/2 + 10 m round the landmark,
        an image every 10 m, body turned to the landmark; if no image corrects
        the belief, the rest of the circle once."""
        prev = self.activity
        self.activity = FIX
        self.fix_id = self.fix_no
        self.fix_no += 1
        c = np.array([lm["x"], lm["y"]])
        r = lm["r"]
        odo0 = self.odo
        self.last_landmark = lm["map_id"]
        self.fix_guess.append(self.fix_cost_guess(route, lm))
        self.route_used.add(lm["map_id"])
        self.ev("fix_start", fix=self.fix_id, map_id=lm["map_id"], centre=c, d=lm["d"], r=r, odo=self.odo,
                since_fix=self.since_fix, late=lm["late"])
        b = self.believed()
        th0 = math.atan2(*(b - c)[::-1])
        # go round the way that ends nearer the route ahead
        ahead = point_at(route, s_cum, s_now + 2 * r + self.s.carrot_m)
        ends = [c + r * np.array([math.cos(th0 + sg * math.pi), math.sin(th0 + sg * math.pi)]) for sg in (1, -1)]
        sign = 1 if np.hypot(*(ends[0] - ahead)) <= np.hypot(*(ends[1] - ahead)) else -1
        images = used = 0
        result = "aborted"
        try:
            entry = c + r * np.array([math.cos(th0), math.sin(th0)])
            if self.goto(entry, tol=1.0) == "nopath":
                return
            n_img, n_used = self.arc(c, r, th0, sign * math.pi)
            images += n_img
            used += n_used
            if used:
                result = "fixed"
            else:
                n_img, n_used = self.arc(c, r, th0 + sign * math.pi, sign * math.pi)
                images += n_img
                used += n_used
                result = "circled" if used else "missed"
        finally:
            self.fix_odo.append(self.odo - odo0)
            self.ev("fix_end", fix=self.fix_id, result=result, images=images, used=used,
                    odo_spent=self.odo - odo0)
            self.activity = prev
            self.fix_id = -1

    def arc(self, c, r, th_start, sweep):
        """Crab along an arc of the circle, body to the centre, imaging every
        Settings.fix_survey_spacing_m of arc. Returns (images, used)."""
        L = abs(sweep) * r
        n_steps = max(int(math.ceil(L / self.s.step_m)), 1)
        spacing = self.s.fix_survey_spacing_m
        next_img = 0.0
        images = used = 0
        for k in range(n_steps + 1):
            a = L * k / n_steps
            th = th_start + math.copysign(a / r, sweep)
            p = c + r * np.array([math.cos(th), math.sin(th)])
            i, j = self.W.geom.cell_of(*p)
            if self.know.blocked[i, j] or self.lidar.blocked_window((i, j, i + 1, j + 1), self.corr)[0, 0]:
                continue        # this arc point is known no-go; carry on to the next
            if float(np.hypot(*(p - self.believed()))) > 1.5 * self.s.step_m:
                if self.goto(p, tol=0.5, face=None, max_m=6 * r) != "arrived":
                    continue
            else:
                while float(np.hypot(*(p - self.believed()))) > 1e-3:
                    self.step(p, face=c)
            if a + 1e-6 >= next_img:
                images += 1
                used += self.fix_image(c)
                next_img += spacing
        return images, used

    def fix_image(self, c):
        b = self.believed()
        self.heading = math.atan2(*(c - b)[::-1])
        before = self.nav.estimate()
        tn = time.perf_counter()
        res = self.nav.fix_image((float(self.true[0]), float(self.true[1]), self.heading))
        self.timing["nav"] += time.perf_counter() - tn
        after = self.nav.estimate()
        delta = np.array(after[:2]) - np.array(before[:2])
        self.corr += delta
        if res["used"]:
            self.since_fix = 0.0
        self.W.rec.frame(self.id, self.frame_no, res.get("thumb"))
        self.ev("fix_image", fix=self.fix_id, frame=self.frame_no, true=[*self.true, self.heading], before=before,
                after=after, rims=res["rims"], used=res["used"], matched=res["matched"], seconds=res["seconds"],
                has_thumb=res.get("thumb") is not None)
        self.frame_no += 1
        self._log_sightings(res.get("sightings"), in_fix=True)
        self.pose_row()
        return int(bool(res["used"]))

    # ------------------------------------------------------------ the sortie
    def run(self, blocks):
        """Survey the given blocks in order until the battery rule sends the
        Scout home. Returns the sortie summary."""
        W = self.W
        self.ev("sortie_start", battery_wh=self.energy, believed=self.believed(), true=self.true,
                blocks=[b["id"] for b in blocks])
        self.pose_row()
        outcome = None
        t_wall = time.perf_counter()
        try:
            try:
                for blk in blocks:
                    if W.block_state[blk["id"]]["done"]:
                        continue
                    lanes = self.know.lanes(blk, self.s.survey_line_spacing_m)
                    if not lanes:
                        W.block_state[blk["id"]]["done"] = True
                        continue
                    # out to the block's first lane
                    self.activity = OUT if self.activity == OUT else self.activity
                    start = np.array(lanes[0][0])
                    route = self.know.route(self.believed(), start)
                    if route is None:
                        self.ev("stuck", reason=f"no route to block {blk['id']}")
                        W.block_state[blk["id"]]["done"] = True
                        continue
                    self.follow(route, "out")
                    self.activity = SURVEY
                    pts = [self.believed()]
                    for a, z in lanes:
                        pts += [np.array(a), np.array(z)]
                    survey = self.lane_route(pts)
                    self.follow(survey, "survey")
                    W.block_state[blk["id"]]["done"] = True
                raise TurnHome()
            except TurnHome:
                pass
            self.returning = True
            self.activity = HOME
            route = self.know.route(self.believed(), W.dock_map)
            if route is None:
                raise Stuck("no route home")
            self.follow(route, "home")
            self.goto(W.dock_map, tol=1.0)
            err = float(np.hypot(*(self.true - W.dock_true)))
            outcome = "lost" if err > self.s.dock_find_m else ("below_reserve" if self.energy < self.reserve else "home")
            self.ev("home", true_err_m=err, energy_wh=self.energy, outcome=outcome)
        except Stuck as e:
            outcome = "stuck"
            self.ev("stuck", reason=str(e), believed=self.believed(), true=self.true)
        self.activity = DOCKED
        self.pose_row()
        W.rec.poses[self.id] = self.poses
        W.rec.readings[self.id] = self.readings
        summary = {"sortie_id": self.id, "scout": self.scout, "t_start": self.poses[0][0], "t_end": self.t,
                   "outcome": outcome, "odo_m": self.odo, "energy_end_wh": self.energy, "fixes": self.fix_no,
                   "frames": self.frame_no, "wall_s": time.perf_counter() - t_wall,
                   "timing_s": {k: round(v, 2) for k, v in self.timing.items()}, "slip": self.slip}
        W.rec.sorties.append(summary)
        return summary

    def lane_route(self, pts):
        """A route through lane end points, each leg planned on the orbital map."""
        out = [np.asarray(pts[0], np.float64)]
        for a, z in zip(pts[:-1], pts[1:]):
            leg = self.know.route(out[-1], z, margin_m=60.0)
            if leg is None:
                continue
            out.extend(leg[1:])
        return np.array(out)


def main():
    ap = argparse.ArgumentParser(description="One sortie of one Scout.")
    ap.add_argument("--ground", default="dev-s89_134e-w00001")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--nav", default="standin", choices=["standin", "camera"])
    ap.add_argument("--id", default=None)
    ap.add_argument("--rng", type=int, default=0, help="seed of the run's own random draws")
    ap.add_argument("--battery-wh", type=float, default=None)
    a = ap.parse_args()
    s = Settings()
    run_id = a.id or f"sortie-{a.nav}-w{a.seed:05d}-r{a.rng}"
    t0 = time.perf_counter()
    W = World(a.ground, a.seed, s, a.nav, run_id)
    print(f"world ready in {time.perf_counter() - t0:.1f} s: {len(W.crater_map)} mapped craters, "
          f"{len(W.blocks)} survey blocks, slip {W.w.draws['drift_frac']:.3f}")
    rng = np.random.default_rng(np.random.SeedSequence([a.seed, a.rng, 1]))
    so = Sortie(W, "S1", "S1-01", 0.0, a.battery_wh or s.battery_kwh * 1000.0, rng)
    summ = so.run(W.blocks)
    W.rec.extra["finds"] = W.finds
    d = W.rec.write()
    print({k: (round(v, 1) if isinstance(v, float) else v) for k, v in summ.items()})
    print(f"record: {d}")


if __name__ == "__main__":
    main()
