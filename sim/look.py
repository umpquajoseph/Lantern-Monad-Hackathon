"""Pictures of a run, for an agent or a person to open and judge.

    python -m sim.look RUN_ID [--sortie S1-01] [--at X Y --size M]

Writes to DATA/runs/<run_id>/look/:

  <sortie>_map.png       the whole sortie on the true ground: true track,
                         believed track, routes, fixes by result, sightings,
                         finds, deposits, turn-home and the dock
  <sortie>_timeline.png  against distance driven: position error and the
                         belief's 95% bound, battery with reserve and
                         turn-home, activity, fixes and readings
  <sortie>_fixes.png     one panel per fix (up to 48): the landmark as mapped
                         and as it truly is, the half circle the Scout meant
                         to drive, the true and believed tracks, each image
                         and whether it corrected the belief
  <sortie>_zoom.png      with --at: one window of the map at full detail
  <sortie>_frames.png    contact sheet of fix image thumbs, when the
                         navigation saved them

Colours: true track yellow, believed track cyan dashed, planned routes
white dotted, steep ground (footprint tilt over 15 deg) red, true crater
rims grey, mapped craters blue, deposits magenta, finds green stars.
Every picture is saved at most 1800 px wide.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from matplotlib.patches import Circle  # noqa: E402

from sim.ground import Ground  # noqa: E402
from sim.record import ACTIVITIES, POSE_COLUMNS, READING_COLUMNS, load  # noqa: E402

C = {k: i for i, k in enumerate(POSE_COLUMNS)}
RC = {k: i for i, k in enumerate(READING_COLUMNS)}
FIX_COLOR = {"fixed": "#3ddc84", "circled": "#ffb300", "missed": "#ff4d4d", "aborted": "#b0b0b0"}
ACT_COLOR = {"out": "#7f9cff", "survey": "#e6e6e6", "fix": "#3ddc84", "home": "#ff9f5a", "docked": "#555555",
             "search": "#ff4dff", "drill": "#00e5ff"}


def hillshade(z, cell):
    gy, gx = np.gradient(z.astype(np.float64), cell)
    az, alt = math.radians(315), math.radians(35)
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    hs = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    return np.clip(hs, 0, 1)


class Look:
    def __init__(self, run_id):
        self.r = load(run_id)
        self.g = Ground.load(self.r["ground"])
        self.out = Path(self.r["dir"]) / "look"
        self.out.mkdir(exist_ok=True)
        self.ev = self.r["events"]
        self.cmap = np.asarray(self.r["crater_map_start"]).reshape(-1, 3)

    def events(self, sid, *types):
        return [e for e in self.ev if e.get("sortie") == sid and e["type"] in types]

    # ---------------------------------------------------------------- ground
    def ground(self, ax, box, detail):
        g = self.g
        x0, x1, y0, y1 = box
        i0, j0 = g.ij(x0, y0)
        i1, j1 = g.ij(x1, y1)
        step = max(1, int((j1 - j0) / 1800))
        z = g.height[i0:i1 + 1:step, j0:j1 + 1:step]
        ext = (g.x0 + j0 * g.cell, g.x0 + j1 * g.cell, g.y0 + i0 * g.cell, g.y0 + i1 * g.cell)
        ax.imshow(hillshade(z, g.cell * step), cmap="gray", origin="lower", extent=ext, vmin=0, vmax=1.2)
        steep = (g.tilt[i0:i1 + 1:step, j0:j1 + 1:step] > self.r["settings"]["pitch_limit_deg"]).astype(float)
        ax.imshow(np.ma.masked_where(steep == 0, steep), cmap="autumn", origin="lower", extent=ext, alpha=0.35,
                  vmin=0, vmax=1)
        if detail:
            tc = g.craters
            m = (tc[:, 0] > x0 - 20) & (tc[:, 0] < x1 + 20) & (tc[:, 1] > y0 - 20) & (tc[:, 1] < y1 + 20)
            for x, y, d in tc[m]:
                ax.add_patch(Circle((x, y), d / 2, fill=False, ec="#bbbbbb", lw=0.5, alpha=0.7))
            cm = self.cmap
            m = (cm[:, 0] > x0 - 20) & (cm[:, 0] < x1 + 20) & (cm[:, 1] > y0 - 20) & (cm[:, 1] < y1 + 20)
            for x, y, d in cm[m]:
                ax.add_patch(Circle((x, y), d / 2, fill=False, ec="#4da3ff", lw=0.8, ls="--"))
        for dep in self.r["ice"]:
            ax.add_patch(Circle((dep["x"], dep["y"]), dep["radius"], fill=False, ec="#ff4dff", lw=1.2))
        ax.plot(*self.r["dock_true"], "s", ms=8, mfc="none", mec="white", mew=1.5)
        ax.plot(*self.r["dock_map"], "+", ms=10, color="cyan")
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        ax.set_aspect("equal")
        ax.set_facecolor("black")

    def tracks(self, ax, P, sid, lw=1.2):
        ax.plot(P[:, C["bx"]], P[:, C["by"]], "--", color="#33e0ff", lw=lw * 0.8, label="believed")
        ax.plot(P[:, C["x"]], P[:, C["y"]], "-", color="#ffd400", lw=lw, label="true")

    def routes(self, ax, sid):
        for e in self.events(sid, "route"):
            xy = np.asarray(e["xy"])
            ax.plot(xy[:, 0], xy[:, 1], ":", color="white", lw=0.7, alpha=0.8)

    def marks(self, ax, sid, P):
        for e in self.events(sid, "fix_start"):
            res = next((f["result"] for f in self.events(sid, "fix_end") if f["fix"] == e["fix"]), "aborted")
            ax.add_patch(Circle(e["centre"], e["r"], fill=False, ec=FIX_COLOR[res], lw=0.8, alpha=0.9))
        sg = [e["believed"] for e in self.events(sid, "sighting")]
        if sg:
            sg = np.asarray(sg)
            ax.plot(sg[:, 0], sg[:, 1], "x", color="#ff9f5a", ms=4, mew=1)
        for e in self.events(sid, "find"):
            ax.plot(*e["believed"], "*", color="#3ddc84", ms=12, mec="black")
            ax.plot(*e["true"], ".", color="#3ddc84", ms=5)
        for e in self.events(sid, "turn_home"):
            k = int(np.argmin(np.abs(P[:, C["t"]] - e["t"])))
            ax.plot(P[k, C["x"]], P[k, C["y"]], "v", color="#ff9f5a", ms=10, mec="black")
        for e in self.events(sid, "stuck"):
            if "true" in e:
                ax.plot(*e["true"][:2], "X", color="red", ms=12, mec="white")

    # ---------------------------------------------------------------- pictures
    def map(self, sid):
        P = self.r["poses"][sid]
        xs = np.concatenate([P[:, C["x"]], P[:, C["bx"]]])
        ys = np.concatenate([P[:, C["y"]], P[:, C["by"]]])
        pad = 40
        x0, x1, y0, y1 = xs.min() - pad, xs.max() + pad, ys.min() - pad, ys.max() + pad
        side = max(x1 - x0, y1 - y0)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        box = (cx - side / 2, cx + side / 2, cy - side / 2, cy + side / 2)
        fig, ax = plt.subplots(figsize=(12, 12), dpi=150)
        self.ground(ax, box, detail=side < 900)
        self.routes(ax, sid)
        self.tracks(ax, P, sid)
        self.marks(ax, sid, P)
        s = next(x for x in self.r["sorties"] if x["sortie_id"] == sid)
        ax.set_title(f"{self.r['run_id']}  {sid}  {s['outcome']}  {s['odo_m'] / 1000:.2f} km  {s['fixes']} fixes  "
                     f"nav {self.r['nav']}", fontsize=10)
        ax.legend(loc="upper right", fontsize=8)
        return self.save(fig, f"{sid}_map.png")

    def zoom(self, sid, x, y, size):
        P = self.r["poses"][sid]
        box = (x - size / 2, x + size / 2, y - size / 2, y + size / 2)
        fig, ax = plt.subplots(figsize=(10, 10), dpi=150)
        self.ground(ax, box, detail=True)
        self.routes(ax, sid)
        self.tracks(ax, P, sid, lw=1.5)
        self.marks(ax, sid, P)
        for e in self.events(sid, "fix_image"):
            ax.plot(*e["true"][:2], "o", ms=4, color="#3ddc84" if e["used"] else "#ff4d4d")
        ax.set_title(f"{sid} at ({x:.0f}, {y:.0f}), {size:.0f} m", fontsize=10)
        return self.save(fig, f"{sid}_zoom_{x:.0f}_{y:.0f}_{size:.0f}.png")

    def timeline(self, sid):
        P = self.r["poses"][sid]
        R = self.r["readings"].get(sid)
        odo = P[:, C["odo"]] / 1000
        err = np.hypot(P[:, C["bx"]] - P[:, C["x"]], P[:, C["by"]] - P[:, C["y"]])
        fig, axs = plt.subplots(4, 1, figsize=(14, 10), dpi=120, sharex=True,
                                gridspec_kw={"height_ratios": [3, 2, 0.6, 1.4]})
        ax = axs[0]
        ax.plot(odo, err, color="#d62728", lw=1, label="true position error")
        ax.plot(odo, P[:, C["r95"]], color="#1f77b4", lw=1, label="belief 95% bound")
        ax.axhline(self.r["settings"]["drill_limit_m"], color="k", ls=":", lw=1, label="drill-site limit")
        for e in self.events(sid, "fix_image"):
            k = int(np.argmin(np.abs(P[:, C["t"]] - e["t"])))
            ax.axvline(odo[k], color="#3ddc84" if e["used"] else "#ff9f5a", lw=0.3, alpha=0.5)
        ax.set_ylabel("m")
        ax.legend(fontsize=8, loc="upper left")
        ax.set_title(f"{self.r['run_id']} {sid}: error, battery, activity, readings against distance driven", fontsize=10)
        ax = axs[1]
        ax.plot(odo, P[:, C["energy_wh"]] / 1000, color="k", lw=1)
        ax.axhline(self.r["settings"]["reserve_frac"] * self.r["settings"]["battery_kwh"], color="#d62728", ls="--", lw=1,
                   label="reserve")
        for e in self.events(sid, "turn_home"):
            k = int(np.argmin(np.abs(P[:, C["t"]] - e["t"])))
            ax.axvline(odo[k], color="#ff9f5a", lw=1.5, label="turn home")
        ax.set_ylabel("battery kWh")
        ax.legend(fontsize=8)
        ax = axs[2]
        act = P[:, C["activity"]].astype(int)
        segs = [((a, 0), (b, 0)) for a, b in zip(odo[:-1], odo[1:])]
        ax.add_collection(LineCollection(segs, colors=[ACT_COLOR[ACTIVITIES[k]] for k in act[:-1]], lw=14))
        ax.set_ylim(-1, 1)
        ax.set_yticks([])
        ax.set_facecolor("#222")
        for i, a in enumerate(ACTIVITIES):
            ax.text(0.01 + 0.07 * i, 0.82, a, color=ACT_COLOR[a], transform=ax.transAxes, fontsize=8, va="top")
        ax = axs[3]
        if R is not None and len(R):
            ax.plot(R[:, RC["odo"]] / 1000, R[:, RC["value"]], ".", ms=1.5, color="#555")
            ax.plot(R[:, RC["odo"]] / 1000, R[:, RC["true_wt"]], "-", lw=0.8, color="#ff4dff", label="true wt%")
            ax.axhline(self.r["settings"]["find_threshold_wt"], color="#3ddc84", ls="--", lw=1, label="find threshold")
            ax.legend(fontsize=8)
        ax.set_ylabel("reading wt%")
        ax.set_xlabel("distance driven, km")
        ax.set_xlim(odo[0], max(odo[-1], 0.01))
        return self.save(fig, f"{sid}_timeline.png")

    def fixes(self, sid, limit=48):
        P = self.r["poses"][sid]
        starts = self.events(sid, "fix_start")
        if not starts:
            return None
        ends = {e["fix"]: e for e in self.events(sid, "fix_end")}
        imgs = {}
        for e in self.events(sid, "fix_image"):
            imgs.setdefault(e["fix"], []).append(e)
        pick = starts if len(starts) <= limit else [starts[int(k)] for k in np.linspace(0, len(starts) - 1, limit)]
        n = len(pick)
        cols = min(8, n)
        rows = int(math.ceil(n / cols))
        fig, axs = plt.subplots(rows, cols, figsize=(2.6 * cols, 2.8 * rows), dpi=110, squeeze=False)
        tc = self.g.craters
        for ax, e in zip(axs.flat, pick):
            c = np.asarray(e["centre"])
            half = e["r"] + 18
            box = (c[0] - half, c[0] + half, c[1] - half, c[1] + half)
            m = (P[:, C["fix"]] == e["fix"])
            k = np.flatnonzero(m)
            sel = slice(max(k[0] - 30, 0), k[-1] + 30) if len(k) else slice(0, 0)
            self.ground(ax, box, detail=True)
            ax.add_patch(Circle(c, e["r"], fill=False, ec="white", lw=0.6, ls=":"))
            ax.plot(P[sel, C["x"]], P[sel, C["y"]], "-", color="#a0a0a0", lw=0.7)
            if len(k):
                fs = slice(k[0], k[-1] + 1)
                ax.plot(P[fs, C["bx"]], P[fs, C["by"]], "--", color="#33e0ff", lw=0.9)
                ax.plot(P[fs, C["x"]], P[fs, C["y"]], "-", color="#ffd400", lw=1.2)
            for im in imgs.get(e["fix"], []):
                ax.plot(*im["true"][:2], "o", ms=3.5, color="#3ddc84" if im["used"] else "#ff4d4d")
            end = ends.get(e["fix"], {})
            res = end.get("result", "aborted")
            ims = imgs.get(e["fix"], [])
            e0 = math.hypot(ims[0]["before"][0] - ims[0]["true"][0], ims[0]["before"][1] - ims[0]["true"][1]) if ims else float("nan")
            e1 = math.hypot(ims[-1]["after"][0] - ims[-1]["true"][0], ims[-1]["after"][1] - ims[-1]["true"][1]) if ims else float("nan")
            ax.set_title(f"#{e['fix']} {res} d{e['d']:.0f}\nerr {e0:.1f}->{e1:.1f} m, {end.get('odo_spent', 0):.0f} m",
                         fontsize=7, color=FIX_COLOR[res])
            ax.set_xticks([])
            ax.set_yticks([])
        for ax in list(axs.flat)[n:]:
            ax.axis("off")
        fig.suptitle(f"{self.r['run_id']} {sid}: fixes ({len(starts)} total, {n} shown). White dotted: the half circle "
                     f"as planned on the map; yellow: true track during the fix, cyan dashed: believed; grey: approach and "
                     f"departure; dots: images (green corrected the belief)", fontsize=9)
        return self.save(fig, f"{sid}_fixes.png")

    def frames(self, sid, limit=40):
        d = Path(self.r["dir"]) / "frames" / sid
        files = sorted(d.glob("*.jpg")) if d.exists() else []
        if not files:
            return None
        import cv2
        pick = files if len(files) <= limit else [files[int(k)] for k in np.linspace(0, len(files) - 1, limit)]
        cols = 5
        rows = int(math.ceil(len(pick) / cols))
        fig, axs = plt.subplots(rows, cols, figsize=(3.6 * cols, 2.9 * rows), dpi=100, squeeze=False)
        info = {e["frame"]: e for e in self.events(sid, "fix_image")}
        for ax, f in zip(axs.flat, pick):
            img = cv2.imread(str(f))[:, :, ::-1]
            ax.imshow(img)
            e = info.get(int(f.stem), {})
            ax.set_title(f"frame {f.stem} fix {e.get('fix')} rims {e.get('rims')} {'used' if e.get('used') else ''}",
                         fontsize=7)
            ax.axis("off")
        for ax in list(axs.flat)[len(pick):]:
            ax.axis("off")
        return self.save(fig, f"{sid}_frames.png")

    def save(self, fig, name):
        p = self.out / name
        fig.tight_layout()
        fig.savefig(p, dpi=fig.dpi, facecolor="white")
        plt.close(fig)
        import cv2
        img = cv2.imread(str(p))
        if img is not None and img.shape[1] > 1800:
            s = 1800 / img.shape[1]
            cv2.imwrite(str(p), cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA))
        return p


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run")
    ap.add_argument("--sortie")
    ap.add_argument("--at", type=float, nargs=2)
    ap.add_argument("--size", type=float, default=200.0)
    a = ap.parse_args()
    L = Look(a.run)
    sids = [a.sortie] if a.sortie else [s["sortie_id"] for s in L.r["sorties"]]
    for sid in sids:
        if a.at:
            print(L.zoom(sid, a.at[0], a.at[1], a.size))
            continue
        for f in (L.map, L.timeline, L.fixes, L.frames):
            p = f(sid)
            if p:
                print(p)


if __name__ == "__main__":
    main()
