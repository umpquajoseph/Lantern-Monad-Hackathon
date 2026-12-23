"""Check a run against docs/spec.md, rule by rule, from its record alone.

    python -m sim.rules RUN_ID [--zoom]

Prints one line per check, PASS or FAIL with the numbers behind it, and
writes them to DATA/runs/<run_id>/look/<sortie>_rules.txt. With --zoom it
also draws a map window round each place a check failed (sim/look.py).

A PASS means the record obeys the rule as written here. It does not mean
the run is right: open the pictures too.
"""
from __future__ import annotations

import argparse
import math

import numpy as np

from sim.look import Look
from sim.record import POSE_COLUMNS, READING_COLUMNS

C = {k: i for i, k in enumerate(POSE_COLUMNS)}
RC = {k: i for i, k in enumerate(READING_COLUMNS)}


def clusters(xy, radius=15.0):
    """Group points within radius of a group's first point."""
    out = []
    for p in xy:
        for c in out:
            if math.hypot(p[0] - c[0][0], p[1] - c[0][1]) <= radius:
                c.append(p)
                break
        else:
            out.append([p])
    return [(np.mean([q[0] for q in c]), np.mean([q[1] for q in c]), len(c)) for c in out]


class Check:
    def __init__(self, look: Look, sid: str):
        self.L = look
        self.r = look.r
        self.s = look.r["settings"]
        self.sid = sid
        self.P = look.r["poses"][sid]
        self.R = look.r["readings"].get(sid)
        self.ev = [e for e in look.r["events"] if e.get("sortie") == sid]
        self.lines = []
        self.fail_at = []

    def out(self, ok, name, msg, where=()):
        self.lines.append(f"{'PASS' if ok else 'FAIL'}  {name}: {msg}")
        if not ok:
            self.fail_at.extend(where)

    def of(self, *types):
        return [e for e in self.ev if e["type"] in types]

    # ------------------------------------------------------------------ rules
    def start(self):
        p = self.P[0]
        dt = math.hypot(p[C["x"]] - self.r["dock_true"][0], p[C["y"]] - self.r["dock_true"][1])
        db = math.hypot(p[C["bx"]] - self.r["dock_map"][0], p[C["by"]] - self.r["dock_map"][1])
        # the camera filter draws its particles round the mapped dock with the world's
        # dock_reg_sigma_m, so its mean lies within sampling noise of it: 3 sigma / sqrt(N),
        # radially. The stand-in starts exactly at the mapped dock.
        if self.r["nav"] == "camera":
            from sim.settings import CameraModel
            n = self.r.get("camera_model", {}).get("n_particles", CameraModel().n_particles)
            lim = 3 * self.r["world_draws"]["dock_reg_sigma_m"] / math.sqrt(n)
        else:
            lim = 0.01
        self.out(dt < 0.01 and db < lim, "1 leave the dock",
                 f"starts {dt:.2f} m from the true dock, believes itself {db:.2f} m from the mapped dock "
                 f"(limit {lim:.2f} m, "
                 f"registration error {math.hypot(*np.subtract(self.r['dock_map'], self.r['dock_true'])):.2f} m)")

    def hazards(self):
        g = self.L.g
        P = self.P
        i, j = g.ij(P[:, C["x"]], P[:, C["y"]])
        steep = g.tilt[i, j] > self.s["pitch_limit_deg"]
        inside = g.interior[i, j]
        bad = steep | inside
        pts = P[bad][:, [C["x"], C["y"]]]
        cl = clusters(pts)
        names = self.r["activities"]
        acts = np.bincount(P[bad, C["activity"]].astype(int), minlength=len(names))
        by = ", ".join(f"{names[k]} {acts[k]}" for k in range(len(names)) if acts[k])
        self.out(not bad.any(), "2 stays off steep ground and out of craters",
                 f"{int(steep.sum())} steps on footprint tilt over {self.s['pitch_limit_deg']:g} deg, "
                 f"{int(inside.sum())} steps inside a true crater rim, in {len(cl)} places"
                 + (f" (by activity: {by}); worst tilt {g.tilt[i, j][bad].max():.1f} deg" if bad.any() else ""),
                 [(x, y) for x, y, _ in cl])

    def on_ground(self):
        """The sim holds no ground past the run ground's edge (sim/ground.py): every true pose
        stays inside it, Settings.true_edge_m clear of the edge where the record has it."""
        g = self.L.g
        P = self.P
        m = float(self.s.get("true_edge_m", 0.0))
        x, y = P[:, C["x"]], P[:, C["y"]]
        clear = np.minimum.reduce([x - g.x0, g.x_max - x, y - g.y0, g.y_max - y])
        bad = clear < m - 1e-3
        self.out(not bad.any(), "2b stays on the simulated ground",
                 f"{int(bad.sum())} true poses within {m:g} m of the run ground's edge or past it; "
                 f"nearest the edge {clear.min():.1f} m", [tuple(P[k, [C['x'], C['y']]]) for k in np.flatnonzero(bad)[:5]])

    def motion(self):
        P = self.P
        so = next((x for x in self.r["sorties"] if x["sortie_id"] == self.sid), self.r["sorties"][0])
        slip = so.get("slip", 0)
        d_true = np.hypot(np.diff(P[:, C["x"]]), np.diff(P[:, C["y"]]))
        d_odo = np.diff(P[:, C["odo"]])
        # A24 Eqs. 4-6: true step = odometry step - r, r ~ N(slip d d-hat, diag(slip d |d-hat|)),
        # so a step differs from its odometry count by at most slip d plus 6 sigma of the noise
        lim = d_odo * (1.0 + slip) + 6.0 * np.sqrt(slip * d_odo) + 5e-3     # poses are float32
        ratio_bad = d_true > lim
        self.out(not ratio_bad.any(), "3a true motion is odometry less A24 drift",
                 f"{int(ratio_bad.sum())} steps moved further than odometry and drift allow; max step {d_true.max():.2f} m")
        # believed motion equals odometry except at fix images
        db = np.hypot(np.diff(P[:, C["bx"]]), np.diff(P[:, C["by"]]))
        jump = np.abs(db - d_odo) > 0.05
        # a fix image's row repeats the step's time and odometer, with the fix number set
        at_img = (d_odo == 0) & (P[1:, C["fix"]] >= 0)
        # with Settings.fix_scoring all_craters a drive frame corrects the belief too, in the step's own row
        td = np.array([e["t"] for e in self.of("drive_image")], np.float32)
        at_img |= np.isin(P[1:, C["t"]].astype(np.float32), td)
        stray = jump & ~at_img
        self.out(not stray.any(), "3b belief moves only by odometry and fixes",
                 f"{int(stray.sum())} belief jumps away from a fix image", [tuple(P[k + 1, [C['x'], C['y']]]) for k in np.flatnonzero(stray)[:5]])
        # the sortie's summed drift (odometry minus truth) against A24's model: slip x distance
        # along d-hat, noise variance at most slip x distance on either component; 4 sigma
        if "drift_sum_m" in so:
            D = float(so["odo_m"])
            a = math.radians(so["drift_dir_deg"])
            r = np.asarray(so["drift_sum_m"])
            along = float(r @ (math.cos(a), math.sin(a)))
            cross = float(r @ (-math.sin(a), math.cos(a)))
            tol = 4.0 * math.sqrt(slip * D) + 1e-6
            ok = abs(along - slip * D) <= tol and abs(cross) <= tol
            self.out(ok, "3c dead reckoning",
                     f"drift {100 * slip:.2f}% toward {so['drift_dir_deg']:.0f} deg (A24 Eqs. 4-6), heading exact: "
                     f"{along:.1f} m along (model {slip * D:.1f} m), {cross:.1f} m across, over {D:.0f} m "
                     f"(4 sigma {tol:.1f} m)")
        else:
            self.out(True, "3c dead reckoning", f"slip {slip:.3f} of distance (world draw), heading exact")

    def fixes(self):
        starts = self.of("fix_start")
        ends = {e["fix"]: e for e in self.of("fix_end")}
        imgs = {}
        for e in self.of("fix_image"):
            imgs.setdefault(e["fix"], []).append(e)
        lo, hi = self.s["fix_crater_d_m"]
        bad_d = [e for e in starts if not (lo <= e["d"] <= hi)]
        self.out(not bad_d, "4a landmarks 7.5 to 20 m across", f"{len(starts)} fixes, {len(bad_d)} outside the range")
        # images on the planned circle, in the believed frame
        off = []
        for e in starts:
            c = np.asarray(e["centre"])
            for im in imgs.get(e["fix"], []):
                off.append(abs(math.hypot(im["before"][0] - c[0], im["before"][1] - c[1]) - e["r"]))
        off = np.asarray(off) if off else np.zeros(1)
        self.out(np.percentile(off, 95) < 2.0, "4b images taken on the half circle d/2 + 10 m out",
                 f"believed distance from the circle: median {np.median(off):.2f} m, 95th pct {np.percentile(off, 95):.2f} m, "
                 f"max {off.max():.2f} m")
        # spacing of images along each fix
        sp = []
        for k, ims in imgs.items():
            for a, b in zip(ims[:-1], ims[1:]):
                sp.append(math.hypot(b["true"][0] - a["true"][0], b["true"][1] - a["true"][1]))
        sp = np.asarray(sp) if sp else np.zeros(1)
        self.out(np.median(sp) > 6, "4c an image every 10 m of arc",
                 f"straight-line spacing of consecutive images: median {np.median(sp):.1f} m (chord of 10 m arc is a bit less)")
        res = {}
        for e in ends.values():
            res[e["result"]] = res.get(e["result"], 0) + 1
        circled_ok = all(len(imgs.get(f, [])) > 0 for f, e in ends.items() if e["result"] == "circled")
        self.out(circled_ok, "4d a missed half circle completes the circle once", f"results {res}")
        # distance driven between corrections
        P = self.P
        used_t = [e["t"] for e in self.of("fix_image") if e["used"]]
        odo_at = np.interp(used_t, P[:, C["t"]], P[:, C["odo"]]) if used_t else np.zeros(0)
        marks = np.concatenate([[0.0], odo_at, [P[-1, C["odo"]]]])
        gaps = np.diff(marks)
        spacing = self.s["fix_spacing_m"]
        # docs/spec.md step 4: each fix starts by the time it falls due, with a 25% margin.
        # A later start (or a sortie end with a fix overdue) is explained when it was
        # flagged late (no landmark before due) or a fix since the last fix missed or
        # was cut short. The last fix is where the distance since a fix last fell (an
        # image on a pass too short to count corrects the belief but is no fix). The
        # driving between used corrections is reported.
        # With Settings.fix_due_at 'image' a half circle is timed at its first image.
        due = spacing * 1.25
        if self.s.get("fix_due_at", "start") == "image":
            first = {}
            for e in self.of("fix_image"):
                first.setdefault(e["fix"], e["t"])
            odo = lambda t: float(np.interp(t, P[:, C["t"]], P[:, C["odo"]]))
            starts = [dict(e, since_fix=e["since_fix"] + odo(first[e["fix"]]) - odo(e["t"])) for e in starts if e["fix"] in first]
        bad_end = {f for f, e in ends.items() if e["result"] in ("missed", "aborted")}
        end_t = {f: e["t"] for f, e in ends.items()}

        def excused(t_lo, t_hi, e=None):
            return bool(e is not None and e.get("late")) or any(
                f in bad_end and t_lo <= end_t[f] <= t_hi for f in end_t)

        sf = P[:, C["since_fix"]]
        reset_t = P[1:, C["t"]][np.diff(sf) < -0.5]

        def last_used(t):
            prior = reset_t[reset_t < t]
            return prior[-1] if len(prior) else -np.inf

        over = [e for e in starts if e["since_fix"] > due and not excused(last_used(e["t"]), e["t"], e)]
        where = [tuple(P[int(np.argmin(np.abs(P[:, C["t"]] - e["t"]))), [C["x"], C["y"]]]) for e in over]
        end_over = P[-1, C["since_fix"]] > due and not excused(last_used(P[-1, C["t"]]), P[-1, C["t"]])
        if end_over:
            where.append((P[-1, C["x"]], P[-1, C["y"]]))
        n_bad = len(over) + int(end_over)
        n_past = sum(1 for e in starts if e["since_fix"] > due) + int(P[-1, C["since_fix"]] > due)
        late = sum(1 for e in starts if e.get("late"))
        self.out(n_bad == 0, "4e fixes by distance driven (Table 1 spacing)",
                 f"spacing {spacing:g} m; {n_past} fixes started past 1.25x the spacing, {n_bad} of them not "
                 f"explained by a late or missed fix; {late} fixes flagged late (no landmark before due); "
                 f"driving between used corrections: median {np.median(gaps):.0f} m, max {gaps.max():.0f} m", where)
        extra = [e["odo_spent"] for e in ends.values()]
        self.out(True, "4f cost of fixes", f"{np.sum(extra) / max(P[-1, C['odo']], 1) * 100:.0f}% of distance driven, "
                 f"{np.mean(extra) if extra else 0:.0f} m a fix")

    def sightings(self):
        sg = self.of("sighting")
        tc = self.L.g.craters
        mt = np.asarray(self.r.get("crater_map_truth", [])).reshape(-1, 3)
        errs = []
        mapped_hits = 0
        for e in sg:
            k = e["true_id"]
            if k < 0:
                continue
            x, y, d = tc[k]
            if len(mt) and np.min(np.hypot(mt[:, 0] - x, mt[:, 1] - y)) < 1e-3:
                mapped_hits += 1
            errs.append(math.hypot(e["believed"][0] - x, e["believed"][1] - y))
        errs = np.asarray(errs) if errs else np.zeros(1)
        self.lines.append(f"INFO  5 sightings: {len(sg)} sightings; {mapped_hits} credited to a crater the map holds "
                          f"(credit goes to the true crater nearest in centre and size, so a small crater beside a "
                          f"mapped one can be miscredited); centre error median "
                          f"{np.median(errs):.1f} m, 95th pct {np.percentile(errs, 95):.1f} m (includes the Scout's own error)")

    def readings(self):
        R = self.R
        if R is None or not len(R):
            self.out(False, "6 ice readings every 5 m", "no readings")
            return
        sp = np.diff(R[:, RC["odo"]])
        self.out(np.all(np.abs(sp - self.s["reading_spacing_m"]) < 1.01), "6a ice readings every 5 m",
                 f"{len(R)} readings, spacing {sp.min():.2f}-{sp.max():.2f} m, each with position and 95% bound")
        strong = R[R[:, RC["value"]] > self.s["find_threshold_wt"]]
        finds = self.of("find")
        # a strong reading is accounted for by a find this sortie logged, a
        # find the dock already knew of (within find_merge_m), or a search
        known = [e["believed"] for e in finds] + [[f["x"], f["y"]] for f in self.r.get("finds", [])
                                                  if f.get("sortie") != self.sid and f["t"] < self.P[0, C["t"]]]
        known += [e["believed"] for e in self.of("search_end") if e.get("result") == "confirmed"]
        fxy = np.array(known).reshape(-1, 2)
        unlogged = 0
        for row in strong:
            if not len(fxy) or np.min(np.hypot(fxy[:, 0] - row[RC["bx"]], fxy[:, 1] - row[RC["by"]])) > self.s["find_merge_m"] + 0.01:
                unlogged += 1
        true_on = int((R[:, RC["true_wt"]] > self.s["find_threshold_wt"]).sum())
        self.out(unlogged == 0, "6b strong readings become finds",
                 f"{len(strong)} readings over {self.s['find_threshold_wt']:g} wt%, {len(finds)} finds, {unlogged} strong "
                 f"readings with no find or known find; {true_on} readings were truly over the threshold")

    def battery(self):
        th = self.of("turn_home")
        home = self.of("home")
        res = self.s["reserve_frac"] * self.s["battery_kwh"] * 1000
        out_m = self.s.get("descent_m", 0.0) + self.s.get("survey_m", 0.0)
        if th and th[0].get("reason") == "sortie length":
            e = th[0]
            P = self.P
            k = int(np.searchsorted(P[:, C["t"]], e["t"]))
            driven = P[-1, C["odo"]] - P[k, C["odo"]]
            # docs/spec.md step 7: home once the descent and survey are driven, at the step that reaches it
            ok = out_m <= e["odo"] <= out_m + self.s["step_m"] + 1e-6 and e["energy_wh"] - e["reserve_wh"] > 0
            self.out(ok, "7a turns home at the sortie's length or by the battery rule",
                     f"turned at {e['odo']:.0f} m driven (sortie length {out_m:.0f} m) with {e['energy_wh']:.0f} Wh, "
                     f"reserve {e['reserve_wh']:.0f} Wh; drove {driven:.0f} m home")
        elif th:
            e = th[0]
            margin = e["energy_wh"] - e["reserve_wh"] - e["needed_wh"]
            P = self.P
            k = int(np.searchsorted(P[:, C["t"]], e["t"]))
            driven = P[-1, C["odo"]] - P[k, C["odo"]]
            # the Scout's own estimate of the way home is good to about 15%
            self.out(margin <= e.get("lookahead_wh", 0) + 0.15 * e["needed_wh"], "7a turns home when the battery holds the way home plus 25%",
                     f"at the turn: {e['energy_wh']:.0f} Wh, planned way home {e['home_m']:.0f} m ({e.get('route_m', 0):.0f} m "
                     f"of route and {e.get('fixes', 0)} fixes) = {e['needed_wh']:.0f} Wh, reserve {e['reserve_wh']:.0f} Wh, "
                     f"slack {margin:.0f} Wh; drove {driven:.0f} m home ({driven / max(e['home_m'], 1):.2f} of plan)")
        else:
            self.out(False, "7a turns home by the battery rule", "never turned home")
        if home:
            e = home[0]
            # docs/spec.md step 7, the battery rule: the 25% reserve is the margin
            # for error in the return plan, so the Scout may use some of it,
            # never all of it. Reaching the believed dock far from the true one
            # (outcome lost) is a navigation result, reported here, not judged.
            cap = self.s["battery_kwh"] * 1000.0
            self.out(e["energy_wh"] > 0, "7b back at the dock, the reserve not used up",
                     f"home with {e['energy_wh']:.0f} Wh = {100 * e['energy_wh'] / cap:.1f}% (reserve {res:.0f} Wh = "
                     f"{100 * res / cap:.0f}%; {100 * max(res - e['energy_wh'], 0) / res:.0f}% of it used), "
                     f"{e['true_err_m']:.1f} m from the true dock, outcome {e['outcome']}")
        else:
            st = self.of("stuck")
            fl = self.of("flat")
            ed = self.of("edge")
            why = (st[-1]["reason"] if st else f"battery empty {fl[0]['true_err_m']:.0f} m from the true dock"
                   if fl else f"reached the run ground's edge {ed[0]['true_err_m']:.0f} m from the true dock"
                   if ed else "unknown")
            ev = st or fl or ed
            self.out(False, "7b home with the reserve", f"never home: {why}",
                     [tuple(ev[0]["true"][:2])] if ev and "true" in ev[0] else [])

    def outcome(self):
        """docs/handoffs.md: the sortie summary's outcome against the event that ended it."""
        so = next((x for x in self.r["sorties"] if x["sortie_id"] == self.sid), self.r["sorties"][0])
        o = so["outcome"]
        home = self.of("home")
        last = {k: self.of(k) for k in ("stuck", "flat", "edge")}
        lim = self.s["dock_find_m"]
        if o in ("home", "lost"):
            e = home[0] if home else None
            ok = bool(e) and e["outcome"] == o and ((e["true_err_m"] <= lim) == (o == "home")) and e["energy_wh"] > 0
            gave_up = any(g["goal"] == "dock" for g in self.of("goal_dropped"))
            reached = e.get("reached_believed_dock", not gave_up) if e else False
            msg = (f"{o}: drive home ended {e['true_err_m']:.1f} m from the true dock (limit {lim:g} m), "
                   f"believed dock {'reached' if reached else 'not reached, last stretch given up'}"
                   if e else f"{o} with no home event")
        elif o == "flat" and home:
            # the battery emptied on the last step to the dock: the home event says flat
            ok = home[0]["outcome"] == "flat" and home[0]["energy_wh"] <= 0
            msg = f"flat: home event outcome {home[0]['outcome']}, {home[0]['energy_wh']:.0f} Wh left"
        else:
            ok = bool(last[o]) and not home
            msg = f"{o}: {len(last[o])} {o} event, {len(home)} home events"
        self.out(ok, "8 outcome fits its definition", msg)

    def run(self):
        for f in (self.start, self.hazards, self.on_ground, self.motion, self.fixes, self.sightings, self.readings,
                  self.battery, self.outcome):
            f()
        return self.lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--zoom", action="store_true")
    a = ap.parse_args()
    L = Look(a.run)
    for s in L.r["sorties"]:
        sid = s["sortie_id"]
        ck = Check(L, sid)
        lines = ck.run()
        head = f"{a.run} {sid}: {s['outcome']}, {s['odo_m'] / 1000:.2f} km, {s['fixes']} fixes, {s['wall_s']:.0f} s"
        text = "\n".join([head] + lines)
        (L.out / f"{sid}_rules.txt").write_text(text)
        print(text)
        if a.zoom:
            for x, y in ck.fail_at[:12]:
                print(L.zoom(sid, x, y, 120))


if __name__ == "__main__":
    main()
