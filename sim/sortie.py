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
from scipy import ndimage
from scipy.spatial import cKDTree

from sim.grid_plan import astar, nearest_free, shorten
from sim.ground import Ground
from sim.ice import Ice
from sim.lidar import Lidar
from sim.plan import GridGeom, Knowledge, due_candidates, due_detours, leave_point, pass_marks, point_at, polyline_s, project, route_headings, thread_landmarks
from sim.record import ACTIVITIES, Recorder
from sim.settings import CameraModel, Footprint, Settings, WorldRanges
from sim.orbital_map import with_map_err
from sim.terrain import _world_rng, campaign_world

OUT, SURVEY, FIX, HOME, DOCKED, SEARCH, DRILL = (ACTIVITIES.index(a) for a in ACTIVITIES)


class TurnHome(Exception):
    """The sortie turns home: its length (Settings.descent_m + survey_m) or the battery rule."""


class Stuck(Exception):
    """No route to where the Scout must go."""


class Flat(Exception):
    """The battery is empty: the Scout stops where it is."""


class Edge(Exception):
    """The true Scout would come within Settings.true_edge_m of the run ground's edge: the sim
    holds no ground beyond, so the sortie ends where the Scout is."""


class Confirmed(Exception):
    """A strong reading during a search."""


DRIFT_DIR_KEY, DRIFT_NOISE_KEY = 5, 6     # world-seed streams of the drift (sim/terrain.py _world_rng keys 0, 3, 4 are taken)


class World:
    """Everything shared by the Scouts of one run: truth and the dock's knowledge."""

    def __init__(self, ground_name: str, seed: int, settings: Settings, nav_kind: str, run_id: str):
        self.s = settings
        self.seed = seed
        self.nav_kind = nav_kind
        self.ground = Ground.load(ground_name)
        g = self.ground
        # a ground built at a set crater density (sim/site_ground.py --density) is that world
        dens = g.meta.get("crater_n_ge10_per_km2_set")
        ranges = None if dens is None else replace(WorldRanges(), crater_n_ge10_per_km2=(dens, dens))
        # a set true drift replaces the seed's draw; the seed's other draws stay as they were
        if settings.true_drift_frac > 0:
            ranges = replace(ranges or WorldRanges(), drift_frac=(settings.true_drift_frac,) * 2)
        # a set map error replaces the assumed one; the map's random draws stay as they were
        ranges = with_map_err(settings, ranges)
        self.w = campaign_world(g.meta["site"], int(g.meta["seed"]), ranges)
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
        self.block_read = {}            # block id -> open cells read so far, all sorties (Sortie.block_reads)
        self.block_share = {}           # block id -> share of its open cells read so far
        self.finds = []
        # A24 "Motion Model": one drift direction per sortie, drawn from the world seed in the
        # order sorties start (Sortie.__init__), recorded with the world's draws
        self.drift_dirs = {}            # sortie id -> direction of the odometry bias, degrees from +x
        self.rec = Recorder(run_id, {
            "ground": ground_name, "site": g.meta["site"], "seed": seed, "nav": nav_kind,
            "settings": asdict(settings), "camera_model": asdict(CameraModel()), "world_draws": {**self.w.draws, "drift_dir_deg": self.drift_dirs},
            "dock_true": self.dock_true, "dock_map": self.dock_map,
            "ground_box": [g.x0, g.x_max, g.y0, g.y_max],
            "ice": self.w.ice,
            "crater_map_start": self.crater_map,
            "crater_map_truth": self.crater_map_truth,
            "blocks": [{k: b[k] for k in ("id", "dist_m", "cells")} for b in self.blocks],
        })

    def sortie_drift(self, sortie_id: str):
        """The true wheel drift of one sortie (A24 Eqs. 4-6): a unit direction
        d-hat drawn uniform over all directions "at the start of a replay of a
        trajectory", and the random stream of its noise, both from the world
        seed and the sortie's place in the run."""
        k = len(self.drift_dirs)
        a = float(_world_rng(self.seed, DRIFT_DIR_KEY, k).uniform(0.0, 2 * math.pi))
        self.drift_dirs[sortie_id] = math.degrees(a)
        return np.array([math.cos(a), math.sin(a)]), _world_rng(self.seed, DRIFT_NOISE_KEY, k)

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
        # true wheel drift, A24 "Motion Model" Eqs. 4-6: odometry counts each true step s plus a
        # bias r ~ N(mu, diag(|mu|)), mu = slip |s| d-hat, d-hat fixed for the sortie. slip is the
        # world's drift_frac (Settings.true_drift_frac when set); the Scout plans and filters
        # with Settings.drift_frac
        self.slip = world.w.draws["drift_frac"] if self.s.odometry_slip_from_world else 0.0
        self.drift_dir, self.drift_rng = world.sortie_drift(sortie_id)
        self.drift_sum = np.zeros(2)       # odometry minus truth, summed over the sortie
        self.nav = world.make_nav(rng)
        self.crater_map = world.crater_map.copy()          # the map this Scout carries this sortie
        self.nav.start(tuple(world.dock_map), world.w.draws["dock_reg_sigma_m"], self.crater_map)
        self.new_finds = []
        self.sightings = []
        self.leads = []                    # Settings.corroborate: reported craters the dock hands this Scout to check
        self.leads_done = []               # ids of those it set off to check
        self.leads_seen = []               # and of those it drove round (lead_check)
        self.lead_m = 0.0                  # driven for them
        self.searching = None
        self.route_s = 0.0
        self.task_results = []
        self.lidar = Lidar(self.g, self.s)
        self.corr = np.zeros(2)            # sum of fix corrections: believed minus dead reckoning
        self.odo = 0.0
        self.since_fix = 0.0
        self.bound_at_fix = 0.0            # the 95% bound when since_fix last restarted (0 at the dock)
        self.max_gap = 0.0                 # longest driving between used corrections (or from the dock)
        self.next_reading = 0.0
        self.next_sighting = self.s.sighting_spacing_m
        self.activity = OUT
        self.returning = False
        self.fix_no = 0
        self.frame_no = 0
        self.fix_id = -1
        self.fix_extra = []                # odometer each fix cost beyond route progress
        self.last_landmark = -1
        self.fixed_at = set()           # map ids of the landmarks fixed at this sortie
        self.pass_ = None               # the landmark pass under way (docs/spec.md step 4), or None
        self.no_pass = -1               # the landmark of the last half circle: no pass until out of its band
        self.plan_lm = -1               # the landmark the route followed now bends round to pass, or -1
        self.unreachable = set()        # landmarks whose circle the Scout failed to reach this sortie
        self.resets = 0                 # fixes so far (passes that counted, half circles): a route's plan follows them
        self.last_detour = -1           # the landmark of the last half circle
        self.detour_odo = 0.0           # after a missed circle, no half circle before this odometer reading
        cm = np.asarray(self.crater_map, np.float64).reshape(-1, 3)
        lo, hi = self.s.fix_crater_d_m
        self.lm_rows = np.flatnonzero((cm[:, 2] >= lo) & (cm[:, 2] <= hi))
        self.lm_tree = cKDTree(cm[self.lm_rows, :2]) if len(self.lm_rows) else None
        self.progress = 0.0                # route arc length progressed, all routes
        self.back_progress = -math.inf     # progress at the last half circle to a landmark behind
        self.back_m = 0.0                  # driven back to the route after half circles off it
        self.none_in_reach = False         # a fix fell due with no landmark in reach since the last fix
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
        haz, clr = self.lidar.window((i0, j0, i1, j1), self.corr)
        b = (self.know.blocked[i0:i1, j0:j1] & ~clr) | haz
        return b, (i0, j0, i1, j1)

    def blocked_near(self, xy, radius_m):
        """The map's no-go grid with blocked_window laid over the square of
        radius_m round believed xy."""
        i, j = self.W.geom.cell_of(*xy)
        r = int(radius_m / self.g.cell)
        out = self.know.blocked.copy()
        blk, (i0, j0, i1, j1) = self.blocked_window((i - r, j - r, i + r + 1, j + r + 1))
        out[i0:i1, j0:j1] = blk
        return out

    def blocked_at(self, i, j):
        """Cell (i, j) is known no-go: as blocked_window."""
        return bool(self.blocked_window((i, j, i + 1, j + 1))[0][0, 0])

    def driven(self):
        """The believed track driven so far this sortie, (n, 2)."""
        if not self.poses:
            return np.zeros((0, 2))
        P = np.asarray(self.poses, np.float64)
        return P[:, 3:5]

    def detour(self):
        """Distance driven outside fixes per metre of route progressed outside
        fixes this sortie (lidar detours, rejoining the route); 1 until 500 m.
        The way back from a half circle off the route is left out: the way
        home's estimate counts it with each half circle (plan.due_detours)."""
        if self.progress < 500.0:
            return 1.0
        fix_m = float(sum(self.fix_odo)) + self.back_m
        return max((self.odo - fix_m) / self.progress, 1.0)

    def plan_route(self, a_xy, b_xy, margin_m=200.0):
        """A route from a to b on the map with the lidar's recent view laid over
        it within Settings.home_lidar_m of a (blocked_near), as the drive
        itself sees the ground: where the map leaves a gap the lidar has seen
        closed, the route goes round, and where the map closes ground the
        lidar has seen clear (the Scout drove in), it may pass. The map alone
        when the overlay leaves no route."""
        route = self.know.route(a_xy, b_xy, blocked=self.blocked_near(a_xy, self.s.home_lidar_m), margin_m=margin_m)
        return route if route is not None else self.know.route(a_xy, b_xy, margin_m=margin_m)

    def transit_route(self, b_xy):
        """The route out to a block or home from here. With Settings.stepping_stones, by way of mapped craters no more
        than the fix spacing apart (Knowledge.stepping_route), planned on the same ground as plan_route."""
        a = self.believed()
        if not self.s.stepping_stones:
            return self.plan_route(a, b_xy)
        for blk in (self.blocked_near(a, self.s.home_lidar_m), None):
            route, leg = self.know.stepping_route(a, b_xy, self.s.fix_spacing_m, self.s.fix_survey_offset_m, blocked=blk)
            if route is not None:
                plain = self.plan_route(a, b_xy)
                self.ev("stepping_route", leg_m=leg, length_m=float(polyline_s(route)[-1]),
                        plain_m=float(polyline_s(plain)[-1]) if plain is not None else None)
                return route
        return None

    def home_plan(self):
        """The way home as the Scout would drive it now: the route to the
        believed dock on its map, planned through the landmarks of its fixes.
        Driving outside the half circles is scaled by detour(), the half
        circles by fix_cost_factor(). Returns (metres, fixes, route m)."""
        b = self.believed()
        route = self.plan_route(b, self.W.dock_map)
        if route is None:
            return np.inf, 0, np.inf
        lms = due_detours(route, self.crater_map, self.since_fix, self.spacing(), self.s.fix_crater_d_m,
                          self.standoff(), self.s.fix_pass_band_m, self.s.fix_pass_min_arc_deg,
                          detour=self.detour(), exclude=self.blocked_circles(), in_time=self.in_time)
        arcs = sum(lm["cost"] for lm in lms)
        L = float(polyline_s(route)[-1]) * self.detour()
        return L + arcs * self.fix_cost_factor(), len(lms), L

    @property
    def in_time(self):
        """Settings.fix_due_at 'image': fixes are timed by their first image."""
        return self.s.fix_due_at == "image"

    def leave_for(self, route, s_cum, s, enters):
        """docs/spec.md step 4, Settings.fix_due_at 'image': whether the Scout at
        arc length s of the route keeps to it, and how far. The next pass on
        the route whose band it enters by the spacing (enters: pass_marks
        entries) is its next fix, and so is one it is on, within
        Settings.fix_due_grace of the spacing. Otherwise it leaves at
        plan.leave_point. After a circle that saw no rim the spacing runs from
        that circle's end (detour_odo). Returns (leave now, metres of route to
        the leaving point or None, landmark behind)."""
        sp = self.spacing()
        det = self.detour()
        since = self.since_fix
        if self.odo < self.detour_odo:
            since = min(since, self.odo - (self.detour_odo - self.s.fix_spacing_m))
        to_pass = None
        for s_in, s_count, k in enters:
            if s_count > s and k != self.no_pass:
                if s_in <= s and since <= (1 + self.s.fix_due_grace) * sp:
                    return False, None, False
                to_pass = since + det * max(s_in - s, 0.0)
                if to_pass <= sp:
                    return False, None, False
                break
        ok = self.half_circle_rows()
        lv = leave_point(np.asarray(route, np.float64), s_cum, s, since, sp, self.crater_map, ok, self.standoff(), det,
                         p=self.believed(), behind_ok=self.progress - self.back_progress >= sp) if ok else None
        if lv is None or (to_pass is not None and to_pass <= lv[2]):
            return since >= sp, None, False     # none in reach, or the pass comes sooner
        return lv[0] - s < 1.0, lv[0] - s, lv[1]

    def half_circle_rows(self):
        """Map ids a half circle may be driven round now: landmark-sized, not the
        last half circle's, its circle clear of no-go ground (blocked_circles)
        and not one the Scout failed to reach this sortie."""
        lo, hi = self.s.fix_crater_d_m
        cm = np.asarray(self.crater_map, np.float64)
        no_circle = self.blocked_circles()
        return [int(k) for k in np.flatnonzero((cm[:, 2] >= lo) & (cm[:, 2] <= hi))
                if int(k) != self.last_detour and int(k) not in self.unreachable and int(k) not in no_circle]

    def standoff(self):
        """Planned distance outside a landmark's rim, for half circles, passes
        and the plans that count them: fix_survey_offset_m (draft 4.1), plus
        the belief's 95% bound now if Settings.fix_offset_adds_r95, kept
        fix_gate_margin_m inside CameraModel.gate_m (A24 sec. III-E2)."""
        o = self.s.fix_survey_offset_m
        if self.s.fix_offset_adds_r95:
            o = min(o + self.nav.estimate()[2], CameraModel().gate_m - self.s.fix_gate_margin_m)
        return o

    def blocked_circles(self):
        """docs/spec.md step 4: map ids of the landmarks whose fix circle,
        standoff() outside the rim, crosses ground the map holds no-go (other
        craters, steep ground). These are not taken for a half circle; the
        circle is checked whole, since a fix that sees no rim completes it."""
        off = self.standoff()
        cm = np.asarray(self.crater_map, np.float64).reshape(-1, 3)
        key = (round(off, 1), len(cm), id(self.know.blocked))
        if getattr(self, "_circles_key", None) != key:
            g = self.W.geom
            rows = self.lm_rows[self.lm_rows < len(cm)]
            r = cm[rows, 2] / 2 + off
            n = int(math.ceil(2 * math.pi * float(r.max(initial=0.0)) / g.cell)) + 1
            th = np.linspace(0.0, 2 * math.pi, n, endpoint=False)
            x = cm[rows, 0, None] + r[:, None] * np.cos(th)
            y = cm[rows, 1, None] + r[:, None] * np.sin(th)
            i = np.clip(np.rint((y - g.y0) / g.cell).astype(int), 0, g.shape[0] - 1)
            j = np.clip(np.rint((x - g.x0) / g.cell).astype(int), 0, g.shape[1] - 1)
            self._circles = {int(k) for k in rows[self.know.blocked[i, j].any(axis=1)]}
            self._circles_key = key
        return self._circles

    def bound_limit(self):
        """The 95% bound at which a fix falls due (Settings.fix_on_bound): the
        room the stand-off has to widen inside A24 sec. III-E2's gate,
        CameraModel.gate_m - fix_gate_margin_m - fix_survey_offset_m."""
        return CameraModel().gate_m - self.s.fix_gate_margin_m - self.s.fix_survey_offset_m

    def spacing(self):
        """Distance between fixes, counted like since_fix: the draft Table 1
        spacing (fix_spacing_m), or, with Settings.fix_on_bound, the distance
        at which Table 1's model e(d) = e_now + drift_frac d (draft 4.1)
        takes the bound to bound_limit(), if sooner. Re-evaluated with the
        live bound, so a fix is due once the bound reaches the limit. When the
        last fix left the bound at or above the limit, the Table 1 spacing."""
        sp = self.s.fix_spacing_m
        lim = self.bound_limit()
        if self.s.fix_on_bound and self.bound_at_fix < lim:
            left = max(lim - self.nav.estimate()[2], 0.0) / self.s.drift_frac
            sp = min(sp, self.since_fix + left)
        return sp

    def fix_cost_guess(self, route, lm):
        """A half circle's distance by geometry, as fix() drives it: out to
        the circle and the half circle."""
        b = self.believed()
        D = math.hypot(b[0] - lm["x"], b[1] - lm["y"])
        return abs(D - lm["r"]) + math.pi * lm["r"]

    def fix_cost_factor(self):
        """Measured distance of this sortie's fixes over their geometric guess
        (circles completed, arcs skirting hazards); 1 until five fixes."""
        if len(self.fix_guess) < 5:
            return 1.0
        return max(sum(self.fix_odo[:len(self.fix_guess)]) / max(sum(self.fix_guess), 1.0), 1.0)

    # ------------------------------------------------------------ one step
    def look(self, heading=None):
        """One lidar scan from the true pose toward `heading` (default the
        body's), written into the record."""
        tl = time.perf_counter()
        ti, tj, haz = self.lidar.scan(self.true, self.heading if heading is None else heading, None)
        self.lidar.record(ti, tj, haz, self.true, self.believed(), self.corr, self.odo)
        self.timing["lidar"] += time.perf_counter() - tl

    def step(self, target, face=None):
        """Move up to one step toward `target` (believed frame). The body
        faces `face` if given (crabbing during a fix), else the motion. On a
        new heading the lidar looks first; a step onto ground no scan from
        here has seen (crabbing outside the field of view) waits for a scan
        toward the step, and is refused if that leaves any of it unseen;
        a step onto ground seen as a core hazard (docs/spec.md step 2) is
        refused: returns 0."""
        t0 = time.perf_counter()
        b = self.believed()
        v = np.asarray(target, np.float64) - b
        dist = float(np.hypot(*v))
        if dist < 1e-6:
            return 0.0
        d = min(self.s.step_m, dist)
        u = v / dist
        if face is None and self.pass_ is not None:
            face = self.pass_["c"]       # on a pass the body faces the landmark (crabbing, as on a half circle)
        heading = math.atan2(*(np.asarray(face) - b)[::-1]) if face is not None else math.atan2(u[1], u[0])
        if heading != self.heading:
            self.heading = heading
            self.look()
        # truth: heading exact; the true step is the odometry step u d less A24's bias r (Eq. 4),
        # mean slip d d-hat (Eq. 5; |s| taken as d, which differs by slip squared), variance
        # |mu| per axis (Eq. 6: diag(|mu|), read as m^2 numerically equal to |mu| in m)
        mu = self.slip * d * self.drift_dir
        r = self.drift_rng.normal(mu, np.sqrt(np.abs(mu))) if self.slip > 0 else np.zeros(2)
        move = u * d - r
        # the lidar sees the ground round the true Scout, so the step it checks is the true one
        seen = self.lidar.ahead(self.true, move)
        if seen == "unseen":
            self.look(math.atan2(u[1], u[0]))
            seen = self.lidar.ahead(self.true, move)
        for _ in range(3):
            if seen != "unseen":
                break
            self.look(self.lidar.unseen_bearing)     # a cell the step clips at its corner: look straight at it
            seen = self.lidar.ahead(self.true, move)
        if seen != "clear":             # a core hazard, or ground no scan has seen
            self.lidar.refused(b, u * d, self.corr, self.odo)
            return 0.0
        if not self.g.inside(*(self.true + move), margin=self.s.true_edge_m):
            raise Edge()
        self.true += move
        self.drift_sum += r
        tn = time.perf_counter()
        self.nav.move(float(u[0] * d), float(u[1] * d))
        self.timing["nav"] += time.perf_counter() - tn
        self.odo += d
        self.since_fix += d
        self.max_gap = max(self.max_gap, self.since_fix)
        dt = d / self.s.top_speed_mps
        self.t += dt
        self.energy -= self.e_per_m * d
        if self.energy <= 0.0:
            raise Flat()        # an empty battery drives no further
        self.steps += 1
        if self.steps > self.s.max_steps:
            raise Stuck("max_steps")
        self.look()
        self.lidar.drove(self.true, self.believed(), self.corr, self.odo)
        while self.odo >= self.next_reading:
            self.next_reading += self.s.reading_spacing_m
            self.read_ice()
        if self.odo >= self.next_sighting:
            if self.activity != FIX and self.pass_ is None:
                self.sighting_frame()
            self.next_sighting += self.s.sighting_spacing_m
        self.pose_row()
        if self.activity != FIX:
            self.pass_step()
        self.timing["step"] += time.perf_counter() - t0
        if not self.returning:
            self.check_battery()
        return d

    def step_aside(self, target, face=None):
        """After step() refused the move toward target: one step on the heading
        nearest it, within Settings.aside_max_deg either way in
        Settings.aside_step_deg increments, that this spot's scans show clear
        (hazard avoidance drives the arc rated best for both hazard and
        heading to the goal: GESTALT, Goldberg 2002, arc selection steps 4-7). The lidar measures from where the Scout truly is, so
        where its believed position sits elsewhere in its cell a hazard at the
        cell's edge can bar a move the record shows open, and a retry of the
        same move would be refused again. Returns the distance moved, 0 if no
        heading is clear."""
        b = self.believed()
        v = np.asarray(target, np.float64) - b
        if float(np.hypot(*v)) < 1e-6:
            return 0.0
        base = math.atan2(v[1], v[0])
        d = self.s.step_m
        n = int(self.s.aside_max_deg // self.s.aside_step_deg)
        for k in range(1, n + 1):
            for sg in (1, -1):
                a = base + sg * math.radians(k * self.s.aside_step_deg)
                u = np.array([math.cos(a), math.sin(a)])
                seen = self.lidar.ahead(self.true, u * d)
                if seen == "unseen":
                    self.look(a)
                    seen = self.lidar.ahead(self.true, u * d)
                if seen == "clear":
                    return self.step(b + u * d, face=face)
        return 0.0

    def check_battery(self):
        """docs/spec.md step 7. The Scout turns home once it has driven the
        sortie's length (Settings.descent_m + survey_m), or by the battery
        rule. For the battery rule, every Settings.home_check_m the way home is
        planned in full (home_plan); in between, the driving distance to the
        dock on the map is scaled by the last plan's ratio, and only brings the
        next full plan forward (every 20 m near the turn, every 5 m at it). The
        Scout turns when a full plan finds that what is left above the reserve
        would not also cover the next 20 m."""
        b = self.believed()
        # the paper's sortie (brief p.6, draft 4.1): home once the descent and the survey are driven
        if self.odo >= self.s.descent_m + self.s.survey_m:
            self.ev("turn_home", reason="sortie length", energy_wh=self.energy, reserve_wh=self.reserve,
                    odo=self.odo, sortie_out_m=self.s.descent_m + self.s.survey_m, believed=b)
            raise TurnHome()
        i, j = self.W.geom.cell_of(*b)
        home_m = self.W.home[i, j]
        if not np.isfinite(home_m):
            c = nearest_free(self.know.blocked, (i, j))
            home_m = self.W.home[c] if c is not None else np.inf
        ahead = self.s.home_check_m * self.e_per_m
        planned = False
        # no finite home distance from this cell: no scaled estimate, so a full plan decides now
        scaled = bool(np.isfinite(home_m))
        if not scaled or self.odo >= self.next_home_check or self.home_ratio is None:
            tp = time.perf_counter()
            m, n_fix, L = self.home_plan()
            self.home_last = (m, n_fix, L)
            if scaled:
                self.home_ratio = m / max(home_m, 1.0)
            self.next_home_check = self.odo + self.s.home_check_m
            self.timing["plan"] += time.perf_counter() - tp
            planned = True
        need = home_m * self.home_ratio * self.e_per_m if scaled else self.home_last[0] * self.e_per_m
        if self.energy - self.reserve <= need + 3 * ahead:
            # near the turn: plan in full every fifth of the check distance
            self.next_home_check = min(self.next_home_check, self.odo + self.s.home_check_m / 5)
        # a full plan decides; between plans, the scaled estimate may only bring the next plan forward
        if not planned:
            if self.energy - self.reserve <= need + ahead / 5:
                self.next_home_check = min(self.next_home_check, self.odo + 5.0)
            return
        m, n_fix, L = self.home_last
        if self.energy - self.reserve <= m * self.e_per_m + ahead / 5:
            self.ev("turn_home", reason="battery", energy_wh=self.energy, needed_wh=m * self.e_per_m, reserve_wh=self.reserve,
                    home_m=m, route_m=L, fixes=n_fix, believed=b, lookahead_wh=ahead / 5, detour=self.detour(),
                    fix_factor=self.fix_cost_factor())
            raise TurnHome()

    def read_ice(self):
        bx, by, r95 = self.nav.estimate()
        v = self.W.ice.reading(*self.true, self.rng)
        tw = float(self.W.ice.true_wt(*self.true))
        self.readings.append([self.t, self.odo, self.true[0], self.true[1], bx, by, r95, v, tw])
        if v > self.s.find_threshold_wt:
            if self.searching is not None:
                raise Confirmed((bx, by, r95, v, tw))
            for f in self.W.finds + self.new_finds:
                if math.hypot(f["x"] - bx, f["y"] - by) <= self.s.find_merge_m:
                    return
            f = {"find": f"{self.id}-f{len(self.new_finds) + 1}", "x": bx, "y": by, "r95": r95, "value": v,
                 "scout": self.scout, "sortie": self.id, "t": self.t,
                 "true": [float(self.true[0]), float(self.true[1])], "true_wt": tw, "status": "candidate"}
            self.new_finds.append(f)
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
            self.sightings.append({"x": sg["x"], "y": sg["y"], "d": sg["d"], "true_id": k, "t": self.t})
            self.ev("sighting", believed=[sg["x"], sg["y"], sg["d"]], sigma_xy=sg.get("sigma_xy"),
                    sigma_d=sg.get("sigma_d"), true_id=k, in_fix=in_fix, true_pose=[*self.true, self.heading])

    def log_drive_sightings(self):
        """Settings.sighting_source filter: the craters the filter placed over the whole drive, logged at its end.
        They are placed in the map's frame, so no share of the Scout's error at the end is taken off to find the
        true crater nearest (harness only)."""
        tc = self.g.craters
        for sg in getattr(self.nav, "drive_sightings", list)():
            k = int(np.argmin(np.hypot(tc[:, 0] - sg["x"], tc[:, 1] - sg["y"]) + 0.5 * np.abs(tc[:, 2] - sg["d"])))
            self.sightings.append({"x": sg["x"], "y": sg["y"], "d": sg["d"], "true_id": k, "t": self.t,
                                   "sigma_xy": sg["sigma_xy"]})
            self.ev("sighting", believed=[sg["x"], sg["y"], sg["d"]], sigma_xy=sg["sigma_xy"], sigma_d=sg["sigma_d"],
                    true_id=k, in_fix=False, looks=sg["looks"], true_pose=[*self.true, self.heading])

    def sighting_frame(self):
        tn = time.perf_counter()
        before = self.nav.estimate()
        r = self.nav.sighting_image((float(self.true[0]), float(self.true[1]), self.heading))
        self.timing["nav"] += time.perf_counter() - tn
        after = self.nav.estimate()
        # Settings.fix_scoring all_craters: a drive frame can move the belief, by a mapped crater or by one
        # the map lacks that the Scout has seen before
        if tuple(after[:2]) != tuple(before[:2]):
            self.corr += np.array(after[:2]) - np.array(before[:2])
            self.ev("drive_image", true=[*self.true, self.heading], before=before, after=after, rims=r["rims"],
                    used=r["used"], matched=r["matched"], seconds=r["seconds"])
        self._log_sightings(r.get("sightings"), in_fix=False)

    # ------------------------------------------------------------ moving
    def local_path(self, target, margin_m=40.0):
        """Straight-segment path (believed xy) from here to target around the
        orbital map and the lidar's hazards, or None. With no path, the Scout
        turns in place and scans all round (the forward lidar sees
        Settings.lidar_hfov_deg at a time), then plans once more: the map's
        craters it has not seen clear can seal it in on open ground. With
        still no path it drops the hazards and refused steps those scans did
        not see (Lidar.forget_unseen) and plans a last time: held hazards,
        widened as they age, can close a ring round it that is open."""
        tp = time.perf_counter()
        out = self._plan(target, margin_m)
        if out is None:
            n = int(math.ceil(360.0 / self.s.lidar_hfov_deg))
            for k in range(1, n + 1):
                self.look(self.heading + k * 2 * math.pi / n)
            out = self._plan(target, margin_m)
            forgot = out is None and self.lidar.forget_unseen()
            if forgot:
                out = self._plan(target, margin_m)
            self.ev("look_around", believed=self.believed(), scans=n, found=out is not None, forgot=forgot)
        self.timing["plan"] += time.perf_counter() - tp
        return out

    def _plan(self, target, margin_m):
        """local_path's planner over the record as it stands."""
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
                self.plan_fail = "start enclosed" if sa is None else "target enclosed"
                continue
            p = astar(blk, sa, sz)
            if p is None:
                # the start may sit in a sealed pocket of no-go cells (a fix arc
                # can end against a crater's margin): step out to the nearest
                # cell, within Settings.pocket_escape_m, joined to the target
                lab, _ = ndimage.label(~blk)     # 4-connected: the planner never cuts a corner
                # only out of a pocket, never into one: the start's piece of free
                # ground must be the smaller, or the step would strand the Scout
                small = lab[sa] and lab[sz] and (np.count_nonzero(lab == lab[sa])
                                                 < np.count_nonzero(lab == lab[sz]))
                if small and lab[sz] != lab[sa]:
                    ii, jj = np.nonzero(lab == lab[sz])
                    d2 = (ii - sa[0]) ** 2 + (jj - sa[1]) ** 2
                    k = int(np.argmin(d2))
                    if d2[k] * geom.cell ** 2 <= self.s.pocket_escape_m ** 2:
                        p2 = astar(blk, (int(ii[k]), int(jj[k])), sz)
                        if p2 is not None:
                            p = np.vstack([np.array([sa]), p2])
                            self.ev("pocket_escape", believed=b, through_m=math.sqrt(d2[k]) * geom.cell)
            self.plan_fail = "no path in window" if p is None else None
            if p is not None:
                p = shorten(blk, p)
                out = geom.cells_to_xy(p + [i0, j0])
                # the path is planned from the start cell's centre; the Scout drives
                # from where it is in that cell. Where the first leg from there
                # crosses a no-go cell, it goes by the cell's centre first
                if len(out) < 2 or not self.leg_clear(b, out[1], lambda i, j: bool(blk[i - i0, j - j0])
                                                      if 0 <= i - i0 < blk.shape[0] and 0 <= j - j0 < blk.shape[1]
                                                      else False):
                    out = np.vstack([b, out])
                else:
                    out[0] = b
                break
        return out

    def leg_clear(self, p, q, blocked=None):
        """The straight leg p to q crosses no no-go cell other than p's own,
        sampled four times a cell as Lidar.ahead samples a step. blocked(i, j):
        the no-go test (default blocked_at)."""
        geom = self.W.geom
        blocked = blocked or self.blocked_at
        own = geom.cell_of(*p)
        q = np.asarray(q, np.float64)
        n = max(int(math.ceil(4 * float(np.hypot(*(q - p))) / geom.cell)), 1)
        seen = {own}
        for f in np.linspace(1.0 / n, 1.0, n):
            ij = geom.cell_of(*(p + f * (q - p)))
            if ij in seen:
                continue
            seen.add(ij)
            if blocked(*ij):
                return False
        return True

    def cuts_corner(self, p):
        """A one-cell diagonal step from here to p passes a no-go cell at the
        corner. The planner never makes that move (sim/grid_plan.py: no
        corner cutting past a blocked cell), since the Scout's footprint
        would overlap the no-go cell; a step it would not plan is not driven."""
        geom = self.W.geom
        a = geom.cell_of(*self.believed())
        z = geom.cell_of(*p)
        if abs(a[0] - z[0]) != 1 or abs(a[1] - z[1]) != 1:
            return False
        lo = (min(a[0], z[0]), min(a[1], z[1]))
        b, _ = self.blocked_window((lo[0], lo[1], lo[0] + 2, lo[1] + 2))
        return bool(b[a[0] - lo[0], z[1] - lo[1]] or b[z[0] - lo[0], a[1] - lo[1]])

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
                if self.blocked_at(i, j):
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
        refused = 0
        while float(np.hypot(*(target - self.believed()))) > tol:
            if path is None or k >= len(path) or not self.path_clear(path, k, 15.0):
                if path is not None and k < len(path):
                    self.ev("divert", believed=self.believed())
                path = self.local_path(target)
                k = 1
                if path is None:
                    return "nopath"
            # a path point within 0.5 m is passed by, unless the leg from here to
            # the next one crosses a no-go cell (the point is the start cell's
            # centre, local_path)
            while k < len(path):
                gap = float(np.hypot(*(path[k] - self.believed())))
                if gap < 1e-3 or (gap < 0.5 and (k + 1 >= len(path) or self.leg_clear(self.believed(), path[k + 1]))):
                    k += 1
                else:
                    break
            if k >= len(path):
                # the path ends at the free cell nearest a target on no-go ground
                return "nopath" if float(np.hypot(*(target - self.believed()))) > tol else "arrived"
            d = self.step(path[k], face=face)
            if d == 0.0:
                d = self.step_aside(path[k], face=face)
            if d == 0.0:
                refused += 1
                if refused >= 3:
                    return "nopath"
                path = None             # the lidar saw a hazard on the next step: plan again
                continue
            refused = 0
            driven += d
            if max_m is not None and driven > max_m:
                return "budget"
        return "arrived"

    # ------------------------------------------------------------ routes
    def follow(self, route, kind, carrot=None, replanned=False, thread=True):
        """Follow a believed-frame route to its end, fixing on schedule.
        thread=False drives the route as given, with no landmarks in it; a
        fix that falls due on it is made at the landmark ahead on it
        (due_landmark), and the route resumes where the Scout rejoins it. A survey route the Scout
        cannot follow raises Stuck instead of being replanned to its end, so
        survey_lanes resumes at the next lane."""
        carrot = carrot or self.s.carrot_m
        if route is None or len(route) < 2:
            return
        base = np.asarray(route, float)
        base_cum = polyline_s(base)
        base_k = 0
        base_s = 0.0                    # base arc length the rest of the route last started from
        base_off = 0.0                  # base arc length where the route now followed starts
        route, planned = self.thread(base) if thread else (base, [])
        enters_of, enters = None, []    # the route `enters` was measured on; its passes (plan.pass_marks)
        stops_of, stops = None, []      # and its crater checks (lead_windows)
        lms = []                        # planned passes are part of the route; pass_step takes them
        resets = self.resets
        self.ev("route", kind=kind, xy=route)
        s_cum = polyline_s(route)
        s = 0.0
        idle = 0
        # progress is measured along the route as given (base), the furthest point
        # reached on it: re-planning the passes on the rest of the route starts a
        # new followed route at s = 0, and a measure along that one would count
        # the same metres of the given route again after every re-plan
        odo_progress = self.odo
        base_best = 0.0
        self.base_reached = 0.0
        fixes_idle = 0                  # fixes since the last progress along the route
        self.plan_lm = -1

        def base_at(b, s_route):
            """Arc length on the given route of the point nearest b, searched only
            round where the Scout is along it: the route followed starts at
            base_off and runs nearly with it (its arcs replace short stretches).
            A search of the whole rest of the route would take a later stretch
            that passes near, such as a survey track crossing this one."""
            k_lo = max(base_k, int(np.searchsorted(base_cum, base_off + s_route - carrot)) - 1)
            k_hi = int(np.searchsorted(base_cum, base_off + s_route + 3 * carrot)) + 1
            return project(base, base_cum, b, min(k_lo, len(base) - 2), k_hi)[0]
        corner_of, heads = None, None
        while True:
            steps0 = self.steps
            if idle >= 3 and s_cum[-1] - s < 15.0:
                return                  # at the free ground nearest a route end on no-go ground
            if idle >= 3:
                raise Stuck(f"no progress on {kind} route at s={s:.0f} of {s_cum[-1]:.0f}")
            b = self.believed()
            if thread and self.resets != resets:
                # a fix came off the plan's schedule (a pass the plan did not count
                # on, or a half circle): plan the passes on the rest of the route again
                resets = self.resets
                sb = base_at(b, s)
                sb = base_s = base_off = max(sb, base_s)
                base_k = max(int(np.searchsorted(base_cum, sb)) - 1, 0)
                rest = np.vstack([point_at(base, base_cum, sb), base[base_cum > sb]])
                if len(rest) >= 2 and base_cum[-1] - sb > 1.0:
                    route, planned = self.thread(rest)
                    self.ev("route", kind=kind, xy=route)
                    s_cum = polyline_s(route)
                    s = 0.0
                    corner_of = None
            s_prev = s
            s, off = project(route, s_cum, b, max(int(np.searchsorted(s_cum, s) - 2), 0),
                             int(np.searchsorted(s_cum, s + 3 * carrot)) + 1)
            s = max(s, s_prev)
            sb_now = base_at(b, s)
            if sb_now > base_best + 0.5:
                self.progress += sb_now - base_best
                base_best = self.base_reached = sb_now
                odo_progress = self.odo
                fixes_idle = 0
            self.route_s = s
            if s_cum[-1] - s < 1.0 and float(np.hypot(*(route[-1] - b))) < 1.5:
                return
            # a fix falls due: the Scout keeps on for a pass under way or a planned
            # pass just ahead while within Settings.fix_due_grace of the spacing
            sp = self.spacing()
            grace = (1 + self.s.fix_due_grace) * sp
            nxt = next((p for p in planned if p["s_exit"] > s), None)
            # from the planned pass's entry to its exit, pass_step counts that landmark
            self.plan_lm = nxt["map_id"] if nxt is not None and s >= nxt["s"] else -1
            wait = (self.pass_ is not None and self.since_fix <= grace) or (
                nxt is not None and self.since_fix + max(nxt["s"] - s, 0.0) <= grace)
            # Settings.corroborate: a check of a reported crater, on the way out or in the
            # survey, from the stretch of route near it, if it ends before a fix falls due
            to_stop = None
            if self.leads and thread and not self.returning:
                if route is not stops_of:
                    stops_of, stops = route, self.lead_windows(route, s_cum)
                go = self.lead_now(stops, route, s_cum, s) if stops else None
                if go is not None:
                    odo0 = self.odo
                    s = self.lead_check(go[0]["lead"], go[1], route, s_cum, s)
                    odo_progress += self.odo - odo0     # not a stall
                    self.resets += 1                    # plan the passes again from the distance now driven
                    continue
                to_stop = min((w[q] - s for w in stops for q in ("a", "best") if w[q] > s + 1.0), default=None)
            due, behind, to_leave = self.since_fix >= sp and not wait and self.odo >= self.detour_odo, False, None
            if self.in_time:
                if route is not enters_of:
                    enters_of = route
                    enters = sorted(pass_marks(route, self.crater_map, self.s.fix_crater_d_m, self.standoff(),
                                               self.s.fix_pass_band_m, self.s.fix_pass_min_arc_deg, entries=True),
                                    key=lambda e: e[1])
                due, to_leave, behind = self.leave_for(route, s_cum, s, enters)
            # once fixes have left the Scout no further along its route stall_fixes
            # times, the route is given up below (stalled) rather than fixed at again
            if due and fixes_idle < self.s.stall_fixes:
                lm = self.due_landmark(route, s_cum, s, behind)
                if lm is None:
                    self.none_in_reach = True
                else:
                    lm["late"] = self.none_in_reach or (self.in_time and self.since_fix + lm["waste_m"] > sp + 2.0)
                    odo0 = self.odo
                    s = self.due_fix(lm, route, s_cum, s)
                    odo_progress += self.odo - odo0     # the fix and the way back are not a stall
                    fixes_idle += 1
                    self.resets += 1
                    continue    # the route resumes where it was rejoined
            # a fix planned in time can fall due before its landmark when lidar
            # diversions lengthen the drive. The planned landmark is kept while it
            # is reached within Settings.fix_due_grace of the spacing past due;
            # beyond that, docs/spec.md step 4 fixes when due, so fix at the
            # landmark ahead now (due_landmark) and plan the rest of the route again
            if (thread and lms and not lms[0]["late"] and fixes_idle < self.s.stall_fixes
                    and self.since_fix + max(lms[0]["s"] - s, 0.0) > (1 + self.s.fix_due_grace) * self.spacing()
                    and self.since_fix >= self.spacing()
                    and math.hypot(b[0] - lms[0]["x"], b[1] - lms[0]["y"]) > lms[0]["r"] + 1.0):
                lm = self.due_landmark(route, s_cum, s)
                if lm is not None:
                    lm["late"] = False
                    odo0 = self.odo
                    s = self.due_fix(lm, route, s_cum, s)
                    odo_progress += self.odo - odo0     # the fix and the way back are not a stall
                    fixes_idle += 1
                    b = self.believed()
                    sb = base_at(b, s)
                    sb = base_s = base_off = max(sb, base_s)    # the rest never starts behind the last start
                    base_k = max(int(np.searchsorted(base_cum, sb)) - 1, 0)
                    rest = np.vstack([point_at(base, base_cum, sb), base[base_cum > sb]])
                    if len(rest) >= 2:
                        route, lms = self.thread(rest)
                        self.ev("route", kind=kind, xy=route)
                        s_cum = polyline_s(route)
                        s = 0.0
                    continue
            # a fix starts where the route meets the landmark's circle, or on the
            # stretch leading to it where the Scout, pushed off the route, is
            # already at the circle (a landmark planned further on is not taken
            # early when the Scout passes near it)
            if lms and (s >= lms[0]["s"] - 2.0
                        or (s >= lms[0]["s"] - lms[0]["r"] - self.s.carrot_m
                            and math.hypot(b[0] - lms[0]["x"], b[1] - lms[0]["y"]) <= lms[0]["r"] + 1.0)):
                lm = lms.pop(0)
                s_before = s
                odo0 = self.odo
                self.fix(lm, route, s_cum, s)
                b = self.believed()
                s, _ = project(route, s_cum, b, max(int(np.searchsorted(s_cum, s_before) - 2), 0),
                               int(np.searchsorted(s_cum, s_before + 4 * lm["r"] + self.s.carrot_m)) + 1)
                s = max(s, s_before)
                self.fix_extra.append(max(self.odo - odo0 - (s - s_before), 0.0))
                # a fix's own driving (docs/spec.md step 4: out to the circle, the half
                # circle, the full circle once) is not a stall along the route
                odo_progress += self.odo - odo0
                fixes_idle += 1
                if thread and self.since_fix >= self.odo - odo0 and s_cum[-1] - s > 1.0:
                    # no image corrected the belief: plan the rest of the route
                    # through its landmarks again from the distance now driven,
                    # from no earlier than where the half circle rejoins it
                    floor = max(base_off + lm.get("rejoin", 0.0), base_s)
                    k_lo = max(int(np.searchsorted(base_cum, floor)) - 1, 0)
                    k_hi = int(np.searchsorted(base_cum, floor + 4 * lm["r"] + self.s.carrot_m)) + 1
                    sb, _ = project(base, base_cum, b, k_lo, k_hi)
                    sb = base_s = base_off = max(sb, floor)
                    base_k = max(int(np.searchsorted(base_cum, sb)) - 1, 0)
                    rest = np.vstack([point_at(base, base_cum, sb), base[base_cum > sb]])
                    if len(rest) >= 2:
                        route, lms = self.thread(rest)
                        self.ev("route", kind=kind, xy=route)
                        s_cum = polyline_s(route)
                        s = 0.0
                continue
            # aim a carrot along the route; skip carrots on known hazards
            # the carrot stops where the route ahead has turned Settings.carrot_turn_deg
            # from the stretch the Scout is on (a lane's end, an arc round a landmark),
            # so the Scout drives the route's corners and curves rather than cutting them
            if route is not corner_of:
                corner_of, heads = route, route_headings(route)
            aim = s + carrot
            i_seg = min(max(int(np.searchsorted(s_cum, s + 0.5, side="right")) - 1, 0), len(heads) - 1)
            j_end = int(np.searchsorted(s_cum, aim))
            turned = np.flatnonzero(np.abs(heads[i_seg + 1:j_end] - heads[i_seg])
                                    > math.radians(self.s.carrot_turn_deg))
            if len(turned):
                aim = min(aim, float(s_cum[i_seg + 1 + turned[0]]))
            target = point_at(route, s_cum, aim)
            for _ in range(20):
                i, j = self.W.geom.cell_of(*target)
                if not self.blocked_at(i, j):
                    break
                aim += 5.0
                target = point_at(route, s_cum, aim)
            # on a tight curve (the inside of a search spiral) the carrot can lie
            # within the arrival tolerance: move it on until driving to it moves the Scout
            tol = min(2.0, carrot / 2)
            while float(np.hypot(*(target - b))) <= tol and aim < s_cum[-1]:
                aim += 1.0
                target = point_at(route, s_cum, aim)
            capped = bool(lms) and lms[0]["s"] <= aim
            if capped:
                target = point_at(route, s_cum, lms[0]["s"])
            if capped and float(np.hypot(*(target - b))) <= 3.0:
                lms[0]["s"] = min(lms[0]["s"], s)        # at the landmark's point: fix now
                continue
            # a fix's own driving is not a stall, but fixes that leave the Scout no
            # further along its route are
            stalled = self.odo - odo_progress > self.s.stall_m or fixes_idle >= self.s.stall_fixes
            # every drive stops where the fix falls due, so the due check above
            # comes then (docs/spec.md step 4); past due it comes every couple of metres
            chunk = min(10.0, max(self.spacing() - self.since_fix, 2.0))
            if to_leave is not None:
                chunk = min(chunk, max(to_leave, 2.0))      # and where it leaves the route for one
            if to_stop is not None:
                chunk = min(chunk, max(to_stop, 2.0))       # or for a crater check
            if self.goto(target, tol=tol, max_m=chunk) == "nopath" or stalled:
                if capped and not stalled:
                    lms[0]["s"] = min(lms[0]["s"], s)    # the landmark's route point is out of reach: fix from here
                    continue
                if s_cum[-1] - s < 15.0:
                    return              # the route ends on ground known to be no-go: close enough
                # carrot unreachable: try further along the route, each try
                # stopping where the fix falls due (past due, every couple of metres)
                to_due = max(self.spacing() - self.since_fix, 2.0)
                for extra in (() if stalled else (20, 40, 80, 160)):
                    if self.goto(point_at(route, s_cum, aim + extra), tol=min(2.0, carrot / 2),
                                 max_m=min(extra + 40, to_due)) != "nopath":
                        break
                else:
                    # replan from the orbital map to the route's end, once
                    why = getattr(self, "plan_fail", None)
                    fresh = None if replanned or kind == "survey" else self.transit_route(route[-1]) if kind in ("out", "home") else self.plan_route(b, route[-1])
                    why = "no progress along the route" if stalled else why
                    self.ev("replan", kind=kind, s=s, why=why, believed=b, ok=fresh is not None)
                    if fresh is None:
                        raise Stuck(f"no path along {kind} route at s={s:.0f} ({why})")
                    return self.follow(fresh, kind, carrot, replanned=True, thread=thread)
            idle = idle + 1 if self.steps == steps0 else 0

    def thread(self, route, log=True):
        """The route planned through its fix landmarks (sim/plan.py
        thread_landmarks), counting the distance driven since the last fix
        and from here to the route's start. Half circles are checked against
        the map with the lidar's recent view laid over it (blocked_near), as
        routes are. Returns (route, landmarks)."""
        rejoin = float(np.hypot(*(np.asarray(route[0]) - self.believed())))
        off = self.standoff()
        marks = pass_marks(route, self.crater_map, self.s.fix_crater_d_m, off,
                           self.s.fix_pass_band_m, self.s.fix_pass_min_arc_deg)
        route, lms = thread_landmarks(route, self.crater_map, self.since_fix, self.spacing(),
                                      self.s.fix_crater_d_m, off, self.s.fix_landmark_off_m,
                                      exclude={self.last_landmark}, rejoin_m=rejoin, no_circle=self.blocked_circles(),
                                      detour=self.detour(), cover_m=self.s.footprint_radius_m,
                                      blocked=self.blocked_near(self.believed(), self.s.home_lidar_m),
                                      geom=self.W.geom, covered=self.driven(),
                                      used=self.fixed_at, reuse_slack_m=self.s.fix_reuse_slack_m,
                                      arc_deg=self.s.fix_pass_plan_arc_deg, free_marks=marks, in_time=self.in_time)
        if log:
            self.ev("landmarks", list=lms, since_fix=self.since_fix)
        return route, lms

    # ------------------------------------------------------------ fixes
    def due_landmark(self, route, s_cum, s, behind=False):
        """docs/spec.md step 4: the landmark a Scout at arc length s of the
        route takes when a fix falls due with no pass. Of the mapped craters
        in the landmark size range whose way back from here (centre distance
        plus circle radius, d/2 + standoff()) is under the spacing, not the
        landmark of the last half circle nor one whose circle the Scout failed
        to reach this sortie: the one whose circle is nearest the believed
        position among those ahead on the route (plan.due_candidates: the route
        from s still closes on them). With none ahead, the one nearest among
        those behind, unless the Scout took one behind less than the spacing
        of route progress ago. One not fixed at this sortie is taken if its
        circle is within Settings.fix_reuse_slack_m as near. None if there is
        none: the Scout drives on, and the half circle it then drives is
        flagged late. The landmark carries s_p, where the route passes it (the
        Scout rejoins the route there or beyond), or behind=True (it returns
        where it left). behind: take only one behind (leave_for)."""
        cm = np.asarray(self.crater_map, np.float64)
        ok = self.half_circle_rows()
        if not ok:
            return None
        off = self.standoff()
        b = self.believed()
        cands = [] if behind else due_candidates(np.asarray(route, np.float64), s_cum, s, b, cm, ok, off, self.spacing())
        behind = not cands
        if behind:
            # none ahead: one behind, at most once per spacing of progress, so the
            # Scout never shuttles between landmarks it has passed
            if self.progress - self.back_progress < self.spacing():
                return None
            D = np.hypot(cm[ok, 0] - b[0], cm[ok, 1] - b[1])
            r = cm[ok, 2] / 2 + off
            cands = [{"k": k, "gap": float(abs(Dk - rk)), "s_p": None}
                     for k, Dk, rk in zip(ok, D, r) if Dk + rk < self.spacing()]
            if not cands:
                return None
        best = min(cands, key=lambda c: c["gap"])
        fresh = [c for c in cands if c["k"] not in self.fixed_at]
        un = min(fresh, key=lambda c: c["gap"]) if fresh else None
        slack = self.s.fix_reuse_slack_m
        if self.in_time:                # one not fixed at yet, if its first image comes in time too
            slack = min(slack, max(self.spacing() - self.since_fix - best["gap"], 0.0))
        if un is not None and un["gap"] <= best["gap"] + slack:
            best = un
        k = best["k"]
        x, y, d = (float(v) for v in cm[k, :3])
        return {"map_id": k, "x": x, "y": y, "d": d, "r": d / 2 + off, "late": False, "s_p": best["s_p"],
                "behind": behind, "waste_m": best["gap"], "unused_id": un["k"] if un is not None else -1,
                "unused_waste_m": un["gap"] if un is not None else None}

    def due_fix(self, lm, route, s_cum, s):
        """The half circle due_landmark chose, then back to the route. For a
        landmark ahead: to the point nearest where the half circle ended, no
        earlier than where the route passes the landmark (lm["s_p"]), so the
        Scout comes back further along its route. For one behind, or a
        circle not reached: where it left. Returns the arc length rejoined."""
        if lm["behind"]:
            self.back_progress = self.progress
        self.fix(lm, route, s_cum, s if lm["behind"] else lm["s_p"])
        odo1 = self.odo
        if lm["behind"] or lm["map_id"] in self.unreachable:
            s_back = s
        else:
            k_lo = max(int(np.searchsorted(s_cum, lm["s_p"], side="right")) - 1, 0)
            k_hi = int(np.searchsorted(s_cum, lm["s_p"] + 2 * lm["r"] + self.s.carrot_m)) + 1
            s_back = max(project(route, s_cum, self.believed(), k_lo, k_hi)[0], lm["s_p"])
        self.goto(point_at(route, s_cum, s_back), tol=1.5, max_m=4 * lm["r"])
        self.back_m += self.odo - odo1
        return s_back

    def fix(self, lm, route, s_cum, s_now):
        """docs/spec.md step 4: a half circle d/2 + standoff() round the landmark
        (10 m, plus the 95% bound at the fix's start if Settings.fix_offset_adds_r95),
        an image every 10 m, body turned to the landmark; if no image corrects
        the belief, the rest of the circle once."""
        prev = self.activity
        if self.pass_ is not None:
            p = self.pass_
            self.ev("pass_end", fix=p["id"], map_id=p["map_id"], images=p["images"], used=p["used"],
                    arc_deg=math.degrees(p["hi"] - p["lo"]), counted=p["counted"], odo=self.odo)
            self.pass_ = None
        self.activity = FIX
        self.fix_id = self.fix_no
        self.fix_no += 1
        c = np.array([lm["x"], lm["y"]])
        r = lm["d"] / 2 + self.standoff()
        odo0 = self.odo
        self.last_landmark = lm["map_id"]
        self.no_pass = self.last_detour = int(lm["map_id"])
        self.fixed_at.add(int(lm["map_id"]))
        self.fix_guess.append(self.fix_cost_guess(route, lm))
        self.ev("fix_start", fix=self.fix_id, map_id=lm["map_id"], centre=c, d=lm["d"], r=r, odo=self.odo,
                since_fix=self.since_fix, bound=self.nav.estimate()[2], spacing=self.spacing(),
                late=lm["late"], behind=lm.get("behind", False), legs_m=lm.get("legs", [0.0, 0.0]),
                waste_m=lm.get("waste_m"), unused_id=lm.get("unused_id", -1), unused_waste_m=lm.get("unused_waste_m"))
        b = self.believed()
        th0 = math.atan2(*(b - c)[::-1])
        # enter at the point of the circle nearest the Scout that is not known no-go
        for dth in sorted(np.radians(np.arange(-90, 91, 5)), key=abs):
            q = c + r * np.array([math.cos(th0 + dth), math.sin(th0 + dth)])
            if not self.blocked_at(*self.W.geom.cell_of(*q)):
                th0 += dth
                break
        if "sign" in lm:
            sign = lm["sign"]           # the side the route was planned round
        else:
            # a landmark taken off the route: go round the side nearer the route ahead
            ahead = point_at(route, s_cum, s_now + 2 * r + self.s.carrot_m)
            mids = [c + r * np.array([math.cos(th0 + sg * math.pi / 2), math.sin(th0 + sg * math.pi / 2)])
                    for sg in (1, -1)]
            sign = 1 if np.hypot(*(mids[0] - ahead)) <= np.hypot(*(mids[1] - ahead)) else -1
        images = used = 0
        result = "aborted"
        try:
            entry = c + r * np.array([math.cos(th0), math.sin(th0)])
            # within a few metres of the circle the arc itself steers onto it
            self.fix_odo_end = self.odo + self.s.fix_drive_factor * 2 * math.pi * r
            if np.hypot(*(entry - b)) > 3.0 and self.goto(entry, tol=1.0, max_m=self.fix_odo_end - self.odo) != "arrived":
                self.unreachable.add(int(lm["map_id"]))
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
                if not used:
                    # docs/spec.md step 4: it fixes at the next landmark: the route goes
                    # on for a spacing (passing what it passes) before another half circle
                    self.detour_odo = self.odo + self.s.fix_spacing_m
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
            left = self.fix_odo_end - self.odo
            if left <= 0:
                break           # the fix's driving limit (Settings.fix_drive_factor)
            a = L * k / n_steps
            th = th_start + math.copysign(a / r, sweep)
            p = c + r * np.array([math.cos(th), math.sin(th)])
            i, j = self.W.geom.cell_of(*p)
            if self.blocked_at(i, j):
                continue        # this arc point is known no-go; carry on to the next
            if float(np.hypot(*(p - self.believed()))) > 1.5 * self.s.step_m or self.cuts_corner(p):
                if self.goto(p, tol=0.5, face=None, max_m=min(6 * r, left)) != "arrived":
                    continue
            else:
                while float(np.hypot(*(p - self.believed()))) > 1e-3:
                    if self.step(p, face=c) == 0.0:
                        break           # the lidar saw a hazard on the step
            if a + 1e-6 >= next_img:
                images += 1
                used += self.fix_image(c)
                next_img += spacing
        return images, used

    def pass_step(self):
        """docs/spec.md step 4: a stretch of route that passes a mapped landmark
        standoff() outside its rim (taken at the pass's start), within Settings.fix_pass_band_m,
        is a fix. While the believed position is in a landmark's band the body
        faces it and the camera takes an image every fix_survey_spacing_m; the
        pass ends after fix_survey_spacing_m driven outside the band. The
        pass counts once the stretch in the band spans
        Settings.fix_pass_min_arc_deg round the landmark and an image has
        corrected the belief: the distance since the last fix then runs from
        that correction. Where two landmarks' bands overlap, the one the route
        was planned to pass (plan_lm) is the one passed."""
        if self.lm_tree is None:
            return
        b = self.believed()
        cm = self.crater_map
        band = self.s.fix_pass_band_m
        off = self.standoff()
        p = self.pass_
        if (p is not None and not p["counted"] and self.plan_lm >= 0 and p["map_id"] != self.plan_lm
                and self.plan_lm != self.no_pass):
            # the route is on its planned pass of another landmark whose band overlaps
            # this one's: once in that landmark's band, the pass is of that landmark
            x, y, d = (float(v) for v in cm[self.plan_lm, :3])
            if abs(math.hypot(b[0] - x, b[1] - y) - (d / 2 + off)) <= band:
                self.ev("pass_end", fix=p["id"], map_id=p["map_id"], images=p["images"], used=p["used"],
                        arc_deg=math.degrees(p["hi"] - p["lo"]), counted=p["counted"], odo=self.odo)
                self.pass_ = p = None
        if p is not None:
            c, r = p["c"], p["r"]
            if abs(math.hypot(b[0] - c[0], b[1] - c[1]) - r) <= band:
                p["in_odo"] = self.odo
            elif self.odo - p["in_odo"] < self.s.fix_survey_spacing_m:
                return          # briefly out of the band (a lidar detour): the pass goes on, no image
            else:
                self.ev("pass_end", fix=p["id"], map_id=p["map_id"], images=p["images"], used=p["used"],
                        arc_deg=math.degrees(p["hi"] - p["lo"]), counted=p["counted"], odo=self.odo)
                self.pass_ = None
                return
        else:
            if self.no_pass >= 0:
                x, y, d = (float(v) for v in cm[self.no_pass, :3])
                if abs(math.hypot(b[0] - x, b[1] - y) - (d / 2 + off)) > band:
                    self.no_pass = -1
            near = self.lm_tree.query_ball_point(b, float(np.max(cm[self.lm_rows, 2])) / 2
                                                 + off + band)
            best = None
            for q in near:
                k = int(self.lm_rows[q])
                if k == self.no_pass:
                    continue
                x, y, d = (float(v) for v in cm[k, :3])
                gap = abs(math.hypot(b[0] - x, b[1] - y) - (d / 2 + off))
                # the landmark of a planned pass under way first, then the nearest band
                key = (k != self.plan_lm, gap)
                if gap <= band and (best is None or key < best[0]):
                    best = (key, k, x, y, d)
            if best is None:
                return
            _, k, x, y, d = best
            th = math.atan2(b[1] - y, b[0] - x)
            p = self.pass_ = {"id": self.fix_no, "map_id": k, "c": np.array([x, y]), "d": d,
                              "r": d / 2 + off, "th": th, "lo": th, "hi": th,
                              "next": self.odo, "images": 0, "used": 0, "used_odo": None, "counted": False,
                              "in_odo": self.odo}
            self.fix_no += 1
            self.last_landmark = k
            self.ev("pass_start", fix=p["id"], map_id=k, centre=p["c"], d=d, r=p["r"], odo=self.odo,
                    since_fix=self.since_fix)
        # image positions' bearing round the landmark, unwrapped from the last
        th = math.atan2(b[1] - p["c"][1], b[0] - p["c"][0])
        th = p["th"] + (th - p["th"] + math.pi) % (2 * math.pi) - math.pi
        p["th"] = th
        p["lo"], p["hi"] = min(p["lo"], th), max(p["hi"], th)
        if self.odo >= p["next"]:
            self.fix_id = p["id"]
            u = self.fix_image(p["c"], landmark=p["map_id"], count=False)
            self.fix_id = -1
            p["images"] += 1
            p["used"] += u
            if u:
                p["used_odo"] = self.odo
            p["next"] = self.odo + self.s.fix_survey_spacing_m
        if p["used_odo"] is not None and p["hi"] - p["lo"] >= math.radians(self.s.fix_pass_min_arc_deg):
            if not p["counted"]:
                self.ev("pass_fix", fix=p["id"], map_id=p["map_id"], odo=self.odo, since_fix=self.since_fix)
                self.resets += 1
            p["counted"] = True
            self.since_fix = self.odo - p["used_odo"]
            self.bound_at_fix = self.nav.estimate()[2]
            self.none_in_reach = False
            self.fixed_at.add(p["map_id"])

    # ------------------------------------------------------------ crater checks (Settings.corroborate)
    def lead_windows(self, route, s_cum):
        """The stretches of the route from which a check of each crater the
        dock handed this Scout costs at most Settings.corroborate_each_m of
        driving out to its circle, standoff() outside the rim, half round it
        and back: [{lead, a, z, best}], a and z the stretch's arc lengths,
        best where the route comes nearest the circle on it."""
        todo = [ld for ld in self.leads if ld["id"] not in self.leads_done]
        if not todo or s_cum[-1] < 2.0:
            return []
        sv = np.linspace(0.0, s_cum[-1], max(int(math.ceil(s_cum[-1] / 2.0)), 1) + 1)
        pts = np.array([point_at(route, s_cum, v) for v in sv])
        out = []
        for ld in todo:
            r = ld["d"] / 2 + self.standoff()
            gap = np.abs(np.hypot(pts[:, 0] - ld["x"], pts[:, 1] - ld["y"]) - r)
            near = np.flatnonzero(2 * gap + math.pi * r <= self.s.corroborate_each_m)
            for run in np.split(near, np.flatnonzero(np.diff(near) > 1) + 1):
                if len(run):
                    out.append({"lead": ld, "a": float(sv[run[0]]), "z": float(sv[run[-1]]),
                                "best": float(sv[run[int(np.argmin(gap[run]))]])})
        return out

    def lead_side(self, ld, ahead):
        """The half circle to drive round a reported crater from here: 1
        counter-clockwise or -1 clockwise, the one with more of it off known
        no-go ground, or, alike, the one nearer `ahead`. None if neither has
        Settings.corroborate_open_frac of it off."""
        c = np.array([ld["x"], ld["y"]])
        r = ld["d"] / 2 + self.standoff()
        th0 = math.atan2(*(self.believed() - c)[::-1])
        best = None
        for sg in (1, -1):
            a = th0 + sg * np.linspace(0.0, math.pi, 25)
            arc = c + r * np.column_stack([np.cos(a), np.sin(a)])
            open_ = float(np.mean([not self.blocked_at(*self.W.geom.cell_of(*w)) for w in arc]))
            key = (-round(open_, 1), float(np.hypot(*(arc[12] - ahead))), sg)
            if open_ >= self.s.corroborate_open_frac and (best is None or key < best):
                best = key
        return None if best is None else best[2]

    def lead_now(self, windows, route, s_cum, s):
        """(window, side) of the crater check to start at arc length s, or
        None. A check may start anywhere on its window if its half circle ends
        before a fix falls due and the sortie's allowance covers it, and only
        while the Scout's own 95% bound is within corroborate_report_m: past
        that, no crater it saw could be reported. It waits
        for the window's nearest point unless a fix will fall due by then."""
        sp, b = self.spacing(), self.believed()
        if self.pass_ is not None or self.odo < self.detour_odo:
            return None
        if self.nav.estimate()[2] > self.s.corroborate_report_m:
            return None
        for w in windows:
            if not w["a"] - 1.0 <= s <= w["z"] + 1.0 or w["lead"]["id"] in self.leads_done:
                continue
            ld = w["lead"]
            r = ld["d"] / 2 + self.standoff()
            gap = abs(math.hypot(b[0] - ld["x"], b[1] - ld["y"]) - r)
            cost = 2 * gap + math.pi * r
            if (cost > self.s.corroborate_each_m + 5.0 or self.lead_m + cost > self.s.corroborate_sortie_m
                    or self.since_fix + gap + math.pi * r > sp):
                continue
            if s < w["best"] - 1.0 and self.since_fix + (w["best"] - s) + math.pi * r <= sp:
                continue                # still in time at the nearest point
            side = self.lead_side(ld, point_at(route, s_cum, s + 2 * r + self.s.carrot_m))
            if side is not None:
                return w, side
        return None

    def lead_check(self, ld, sign, route, s_cum, s):
        """A half circle standoff() outside a reported crater's rim, the body
        turned to its centre, so the frames of the drive show it; then back to
        the route at the point nearest, no earlier than where it left. The
        belief takes no account of the report: the Scout's own frames place
        the crater, and its sighting is compared with the report at the dock.
        Returns the arc length rejoined."""
        c = np.array([ld["x"], ld["y"]])
        r = ld["d"] / 2 + self.standoff()
        odo0, fr0 = self.odo, self.next_sighting
        self.leads_done.append(ld["id"])
        b = self.believed()
        th0 = math.atan2(*(b - c)[::-1])
        entry = c + r * np.array([math.cos(th0), math.sin(th0)])
        limit = self.odo + self.s.fix_drive_factor * 2 * math.pi * r        # as a fix's
        driven = 0.0
        try:
            if np.hypot(*(entry - b)) <= 3.0 or self.goto(entry, tol=1.0, max_m=limit - self.odo) == "arrived":
                arc0 = self.odo
                n = max(int(math.ceil(math.pi * r / self.s.step_m)), 1)
                for k in range(n + 1):
                    if self.odo >= limit:
                        break
                    a = th0 + sign * math.pi * k / n
                    p = c + r * np.array([math.cos(a), math.sin(a)])
                    if self.blocked_at(*self.W.geom.cell_of(*p)):
                        continue
                    if float(np.hypot(*(p - self.believed()))) > 1.5 * self.s.step_m or self.cuts_corner(p):
                        self.goto(p, tol=0.5, max_m=min(6 * r, max(limit - self.odo, 0.0)))
                        continue
                    while float(np.hypot(*(p - self.believed()))) > 1e-3:
                        if self.step(p, face=c) == 0.0:
                            break           # the lidar saw a hazard on the step
                driven = self.odo - arc0
                if driven >= self.s.corroborate_open_frac * math.pi * r:
                    self.leads_seen.append(ld["id"])
            k_lo = max(int(np.searchsorted(s_cum, s, side="right")) - 1, 0)
            s = max(s, project(route, s_cum, self.believed(), k_lo, int(np.searchsorted(s_cum, s + 4 * r)) + 1)[0])
            self.goto(point_at(route, s_cum, s), tol=1.5, max_m=4 * r)
        finally:
            self.lead_m += self.odo - odo0
            self.back_m += self.odo - odo0
            self.ev("lead_check", lead=ld["id"], believed=[ld["x"], ld["y"], ld["d"]], round_m=driven,
                    odo_spent=self.odo - odo0, frames=int(round((self.next_sighting - fr0) / self.s.sighting_spacing_m)))
        return s

    def fix_image(self, c, landmark=None, count=True):
        """One fix image toward c, scored against `landmark` (default the last
        landmark). count=False leaves the distance since the last fix to the
        pass that took it."""
        b = self.believed()
        self.heading = math.atan2(*(c - b)[::-1])
        before = self.nav.estimate()
        tn = time.perf_counter()
        res = self.nav.fix_image((float(self.true[0]), float(self.true[1]), self.heading),
                                 self.last_landmark if landmark is None else landmark)
        self.timing["nav"] += time.perf_counter() - tn
        after = self.nav.estimate()
        delta = np.array(after[:2]) - np.array(before[:2])
        self.corr += delta
        if res["used"] and count:
            self.since_fix = 0.0
            self.bound_at_fix = after[2]
            self.none_in_reach = False
        self.W.rec.frame(self.id, self.frame_no, res.get("thumb"))
        self.ev("fix_image", fix=self.fix_id, frame=self.frame_no, true=[*self.true, self.heading], before=before,
                after=after, rims=res["rims"], used=res["used"], matched=res["matched"], seconds=res["seconds"],
                has_thumb=res.get("thumb") is not None)
        self.frame_no += 1
        self._log_sightings(res.get("sightings"), in_fix=True)
        self.pose_row()
        return int(bool(res["used"]))

    # ------------------------------------------------------------ checks (step 9)
    def search(self, f):
        """docs/spec.md step 9: search out from the find to a radius set by
        both Scouts' 95% bounds combined (root sum of squares, assumed; never
        capped), along an outward spiral whose rings are one spectrometer
        footprint apart, driven as planned (no landmark threaded into it). The
        first strong reading within the radius confirms, the one on arrival at
        the centre included; the whole radius with none rejects; the battery
        rule leaves it open."""
        c = np.array([f["x"], f["y"]])
        route = self.plan_route(self.believed(), c)
        if route is not None:
            self.follow(route, "out")
        r95_me = self.nav.estimate()[2]
        R = math.hypot(f["r95"], r95_me)
        ring = 2.0 * self.s.footprint_radius_m
        th_max = 2 * math.pi * R / ring
        th = [math.pi]              # from half a ring out: the reading on arrival covers the centre
        while th[-1] < th_max:      # points about 1 m apart along the spiral r = ring * th / 2 pi
            r = ring * th[-1] / (2 * math.pi)
            th.append(th[-1] + 1.0 / max(r, 0.5))
        th = np.array(th)
        rr = ring * th / (2 * math.pi)
        spiral = c + np.column_stack([rr * np.cos(th), rr * np.sin(th)])
        spiral[0] = self.believed()
        self.ev("search_start", find=f["find"], radius_m=R, r95_find=f["r95"], r95_self=r95_me, centre=c)
        odo0 = self.odo
        prev = self.activity
        self.activity = SEARCH
        self.searching = f
        try:
            last = self.readings[-1] if self.readings else None
            if (last is not None and last[7] > self.s.find_threshold_wt
                    and math.hypot(last[4] - c[0], last[5] - c[1]) <= R):
                raise Confirmed(tuple(last[4:9]))
            self.follow(spiral, "search", carrot=3.0, thread=False)
            res = {"result": "rejected"}
        except Confirmed as e:
            bx, by, r95, v, tw = e.args[0]
            res = {"result": "confirmed", "believed": [bx, by], "r95": r95, "value": v, "true_wt": tw,
                   "true": [float(self.true[0]), float(self.true[1])]}
        except TurnHome:
            self.ev("search_end", find=f["find"], result="open", searched_m=self.odo - odo0)
            self.task_results.append({"find": f["find"], "kind": "check", "result": "open"})
            raise
        finally:
            self.searching = None
            self.activity = prev
        self.ev("search_end", find=f["find"], searched_m=self.odo - odo0, **res)
        self.task_results.append(dict(res, find=f["find"], kind="check", scout=self.scout, sortie=self.id))
        if res["result"] == "confirmed":
            self.drill(f)

    def drill(self, f):
        """Drill where the Scout stands (only confirmed finds are drilled), if
        the battery still covers the way home and the reserve afterwards."""
        e_drill = (self.s.drill_w + self.s.hotel_w) * self.s.drill_h
        m, _, _ = self.home_plan()
        if self.energy - e_drill - self.reserve < m * self.e_per_m:
            self.ev("drill_deferred", find=f["find"], reason="battery")
            self.task_results.append({"find": f["find"], "kind": "drill", "result": "deferred"})
            return
        prev = self.activity
        self.activity = DRILL
        self.pose_row()
        self.t += self.s.drill_h * 3600.0
        self.energy -= e_drill
        self.pose_row()
        self.activity = prev
        bx, by, r95 = self.nav.estimate()
        tw = float(self.W.ice.true_wt(*self.true))
        err = float(math.hypot(bx - self.true[0], by - self.true[1]))
        self.ev("drill", find=f["find"], believed=[bx, by], true=self.true, r95=r95, true_err_m=err, true_wt=tw)
        self.task_results.append({"find": f["find"], "kind": "drill", "result": "drilled", "true_err_m": err,
                                  "r95": r95, "true_wt": tw, "scout": self.scout, "sortie": self.id})

    def drill_at(self, f):
        """A drill deferred from an earlier sortie: go back to the confirmed spot and drill."""
        route = self.plan_route(self.believed(), np.array(f["confirmed_at"]))
        if route is not None:
            self.follow(route, "out")
        self.drill(f)

    # ------------------------------------------------------------ the sortie
    def run(self, take_block, tasks=()):
        """Assigned checks and drilling first, then survey blocks the dock
        hands out (take_block() -> block or None, with its first lane), until
        the battery rule sends the Scout home. Returns the sortie summary."""
        W = self.W
        self.ev("sortie_start", battery_wh=self.energy, believed=self.believed(), true=self.true,
                tasks=[(t["kind"], t["find"]["find"]) for t in tasks])
        self.pose_row()
        outcome = None
        t_wall = time.perf_counter()
        self.blocks_used = []
        try:
            try:
                for task in tasks:
                    try:
                        if task["kind"] == "check":
                            self.search(task["find"])
                        else:
                            self.drill_at(task["find"])
                    except Stuck as e:
                        self.ev("goal_dropped", goal=f"{task['kind']} {task['find']['find']}", reason=str(e))
                        self.task_results.append({"find": task["find"]["find"], "kind": task["kind"], "result": "open"})
                while True:
                    got = take_block()
                    if got is None:
                        break
                    blk, lane0 = got
                    # a block's lane plan is made when it is first taken, from where the
                    # Scout is then, and kept for the sorties that resume it
                    if "lane_plan" not in blk:
                        if self.s.survey_pattern == "viper":
                            blk["lane_plan"] = self.know.tracks(blk, self.s.survey_viper_spacing_m, self.believed())
                        elif self.s.survey_pattern == "lanes":
                            blk["lane_plan"] = self.know.lanes(blk, self.s.survey_line_spacing_m, self.believed())
                        else:
                            raise ValueError(f"survey_pattern {self.s.survey_pattern!r}")
                    lanes = blk["lane_plan"][lane0:]
                    self.blocks_used.append({"id": blk["id"], "lane0": lane0, "lanes": len(lanes) + lane0, "lane_end": lane0})
                    if not lanes:
                        self.blocks_used[-1]["lane_end"] = self.blocks_used[-1]["lanes"]
                        continue
                    self.activity = OUT
                    route = self.transit_route(np.array(lanes[0][0]))
                    if route is None:
                        self.ev("stuck", reason=f"no route to block {blk['id']}")
                        self.blocks_used[-1]["lane_end"] = self.blocks_used[-1]["lanes"]
                        continue
                    try:
                        self.follow(route, "out")
                    except Stuck as e:
                        self.ev("goal_dropped", goal=f"block {blk['id']}", reason=str(e))
                        self.blocks_used[-1]["lane_end"] = lane0
                        continue
                    self.activity = SURVEY
                    self.survey_lanes(blk["id"], lanes, lane0)
                    self.blocks_used[-1]["lane_end"] = self.blocks_used[-1]["lanes"]
                raise TurnHome()
            except TurnHome:
                pass
            self.returning = True
            self.activity = HOME
            route = self.transit_route(W.dock_map)
            if route is None:
                raise Stuck("no route home")
            self.follow(route, "home")
            # the last stretch to the believed dock is given up, as a route is, after
            # Settings.stall_m of driving beyond the straight way there (docs/spec.md step 2)
            left = float(np.hypot(*(W.dock_map - self.believed())))
            reached = self.goto(W.dock_map, tol=1.0, max_m=left + self.s.stall_m) == "arrived"
            if not reached:
                self.ev("goal_dropped", goal="dock", reason="no way to the believed dock", believed=self.believed())
            # docs/handoffs.md: the drive home is over (at the believed dock, or the last stretch
            # given up); home or lost by the distance from the true dock
            err = float(np.hypot(*(self.true - W.dock_true)))
            outcome = "lost" if err > self.s.dock_find_m else ("flat" if self.energy <= 0 else "home")
            self.ev("home", true_err_m=err, energy_wh=self.energy, outcome=outcome,
                    reserve_used_wh=max(self.reserve - self.energy, 0.0), reached_believed_dock=reached)
        except Stuck as e:
            outcome = "stuck"
            self.ev("stuck", reason=str(e), believed=self.believed(), true=self.true)
        except Flat:
            outcome = "flat"
            self.ev("flat", believed=self.believed(), true=self.true, energy_wh=self.energy,
                    true_err_m=float(np.hypot(*(self.true - W.dock_true))), returning=self.returning)
        except Edge:
            outcome = "edge"
            self.ev("edge", believed=self.believed(), true=self.true, energy_wh=self.energy,
                    true_err_m=float(np.hypot(*(self.true - W.dock_true))), returning=self.returning)
        self.log_drive_sightings()
        self.activity = DOCKED
        self.pose_row()
        self.block_reads()
        W.rec.poses[self.id] = self.poses
        W.rec.readings[self.id] = self.readings
        summary = {"sortie_id": self.id, "scout": self.scout, "t_start": self.poses[0][0], "t_end": self.t,
                   "outcome": outcome, "odo_m": self.odo, "energy_end_wh": self.energy, "fixes": self.fix_no,
                   "frames": self.frame_no, "wall_s": time.perf_counter() - t_wall,
                   "timing_s": {k: round(v, 2) for k, v in self.timing.items()}, "slip": self.slip,
                   "drift_dir_deg": self.W.drift_dirs[self.id], "drift_sum_m": self.drift_sum.tolist(),
                   "blocks": self.blocks_used, "finds": [f["find"] for f in self.new_finds],
                   "sightings": len(self.sightings), "max_gap_m": self.max_gap,
                   "leads": len(self.leads), "leads_checked": len(self.leads_seen), "lead_m": self.lead_m}
        W.rec.sorties.append(summary)
        return summary

    def block_reads(self):
        """What each block this sortie surveyed has had: the share of its open
        ground (survey region off no-go ground) within footprint_radius_m of a
        reading's believed position, this sortie and over every sortie so far
        (World.block_read). Written into the sortie's blocks entries."""
        if not self.blocks_used or not self.readings:
            return
        R = np.asarray(self.readings, np.float64)
        tree = cKDTree(R[:, 4:6])
        g = self.W.geom
        for bu in self.blocks_used:
            i0, j0, nb = next(b["cells"] for b in self.W.blocks if b["id"] == bu["id"])
            H, Wd = g.shape
            i1, j1 = min(i0 + nb, H), min(j0 + nb, Wd)
            open_ = (self.know.region & ~self.know.blocked)[i0:i1, j0:j1]
            ii, jj = np.mgrid[i0:i1, j0:j1]
            xy = np.column_stack([g.x0 + jj.ravel() * g.cell, g.y0 + ii.ravel() * g.cell])
            d, _ = tree.query(xy, distance_upper_bound=self.s.footprint_radius_m)
            read = (np.isfinite(d).reshape(open_.shape)) & open_
            had = self.W.block_read.get(bu["id"])
            had = read if had is None else (had | read)
            self.W.block_read[bu["id"]] = had
            n = max(int(open_.sum()), 1)
            bu.update(pattern=self.s.survey_pattern, read_share_sortie=float(read.sum()) / n,
                      read_share=float(had.sum()) / n, open_m2=float(n) * g.cell ** 2)
            self.W.block_share[bu["id"]] = bu["read_share"]
            self.ev("block_read", block=bu["id"], pattern=self.s.survey_pattern, lane0=bu["lane0"],
                    lane_end=bu["lane_end"], lanes=bu["lanes"], read_share_sortie=bu["read_share_sortie"],
                    read_share=bu["read_share"])

    def survey_lanes(self, blk_id, lanes, lane0):
        """A block's lanes, in their boustrophedon order, driven as one route
        and planned through its fix landmarks once (docs/spec.md step 4: the
        route passes the landmark). A fix is the stretch of the lane pattern
        that bends round a landmark's circle, not a trip off the lanes; a
        crater the lanes pass again may serve again, unused ones first. Where
        a lane cannot be driven, the pattern resumes at the next one: the lane
        after the furthest the Scout reached along the route (follow's
        base_reached), so lanes already driven are not driven again."""
        k0 = 0
        while k0 < len(lanes):
            self.blocks_used[-1]["lane_end"] = lane0 + k0
            route, starts = self.lane_route(lanes[k0:])
            try:
                self.follow(route, "survey")
                return
            except Stuck as e:
                k = k0 + self.lane_at(starts)
                self.ev("goal_dropped", goal=f"block {blk_id} lane {lane0 + k}", reason=str(e))
                k0 = k + 1
            except TurnHome:
                # the block resumes at the lane the Scout is on
                self.blocks_used[-1]["lane_end"] = lane0 + k0 + self.lane_at(starts)
                raise

    def lane_at(self, starts):
        """Index, among the lanes of the route last followed, of the lane the
        Scout had reached: the last lane starting at or before the furthest
        point reached along that route (follow's base_reached)."""
        return max(int(np.searchsorted(starts, self.base_reached, side="right")) - 1, 0)

    def lane_route(self, lanes):
        """One route along the lanes from here: each lane by Knowledge.lane_leg,
        and from one lane's end to the next lane's start by plan_route (the
        map with the lidar's recent view laid over it). Returns the route and each lane's start as arc length
        along it."""
        out = [self.believed()]
        starts = []
        for a, z in lanes:
            leg = self.plan_route(out[-1], np.asarray(a, np.float64), margin_m=60.0)
            if leg is not None:
                out.extend(leg[1:])
            starts.append(float(polyline_s(np.array(out))[-1]))
            out.extend(self.know.lane_leg(out[-1], z)[1:])
        return np.array(out), np.array(starts)



def seg_dist(p, a, z):
    """Distance from point p to the segment a-z."""
    p, a, z = (np.asarray(v, np.float64) for v in (p, a, z))
    v = z - a
    t = 0.0 if not v.any() else float(np.clip(np.dot(p - a, v) / np.dot(v, v), 0.0, 1.0))
    return float(np.hypot(*(p - a - t * v)))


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
    queue = list(W.blocks)
    summ = so.run(lambda: (queue.pop(0), 0) if queue else None)
    W.rec.extra["finds"] = so.new_finds
    d = W.rec.write()
    from sim.webprep import prep
    prep(run_id)
    print({k: (round(v, 1) if isinstance(v, float) else v) for k, v in summ.items()})
    print(f"record: {d}")


if __name__ == "__main__":
    main()
