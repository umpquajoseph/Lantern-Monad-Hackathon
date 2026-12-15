"""Turn a terrain grid into static files Mission Control loads.

Writes, under web/assets/terrain/[<site>/ or grounds/<name>/]:

    meta.json          grid geometry, quantisation, file list, real vs made up
    coarse.bin         whole map at 1 m, uint16, gzip
    tiles/r{i}_c{j}.bin  fine tiles of 512 cells (513 samples, shared edges),
                       uint16, gzip; the viewer loads the ones near the rovers
    backdrop.bin       LOLA backdrop at 20 m, uint16, gzip
    map.png            hillshade for the 2D map, north up
    craters.json       the crater list [[x, y, diameter], ...], world metres
    albedo.png         display albedo, north up
    detail_normal.png, detail_albedo.png   tileable close-up detail

Heights: metres = hmin + value * hscale. Row 0 of every grid is the south
edge (rows run north).

    python web/build_assets.py                          # the Shoemaker display window
    python web/build_assets.py --site s89_134e          # a PSR site's 0.25 m window
    python web/build_assets.py --site s89_134e --ground PATH.npz
                                                        # a run ground (sim/site_ground.py)

For a PSR site the backdrops come from the site's own 5 m LOLA window. A run
ground gets the camera texture built for it (sim/terrain_display.py
build_for_ground); rim lips, rocks and the site albedo are left out.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sim.terrain import TERRAIN_DIR, load_terrain  # noqa: E402

DATA = TERRAIN_DIR  # LANTERN_DATA/terrain, or the default in sim/terrain.py


def run_display(ground_path):
    """sim/terrain_display.py build_for_ground: the run ground's camera texture dir."""
    sim_dir = str(ROOT / "sim")
    if sim_dir not in sys.path:
        sys.path.insert(0, sim_dir)  # terrain_display does `import terrain`
    import terrain_display as TD
    return TD.build_for_ground(ground_path)
OUT = ROOT / "web" / "assets" / "terrain"
TILE = 512          # cells per fine tile (128 m)
COARSE = 4          # coarse grid keeps every 4th sample (1 m)


def imwrite(path, img):
    """cv2.imwrite that fails loudly: cv2 returns False instead of raising."""
    if not cv2.imwrite(str(path), img):
        raise OSError(f"could not write {path}")


def write_u16(path, z, hmin, hscale):
    q = np.clip(np.round((z - hmin) / hscale), 0, 65535).astype("<u2")
    path.write_bytes(gzip.compress(np.ascontiguousarray(q).tobytes(), 9))


def hillshade(z, cell, az_deg=315.0, el_deg=25.0):
    gy, gx = np.gradient(z.astype(np.float64), cell)
    nx, ny, nz = -gx, -gy, np.ones_like(z)
    n = np.sqrt(nx * nx + ny * ny + 1)
    az, el = np.radians(az_deg), np.radians(el_deg)
    lx, ly, lz = np.cos(el) * np.sin(az), np.cos(el) * np.cos(az), np.sin(el)
    return np.clip((nx * lx + ny * ly + nz * lz) / n, 0, 1)


def add_lips(height, craters, lips, x0, y0, cell, s):
    """Rim lips from the display layer (lips.npy, one row per
    crater: lip height, lip width), as in sim/terrain_display.py Display.patch:
    h += s * lh * exp(-((r - R) / lw)^2). Display only; the sim grid is untouched."""
    h = height.copy()
    H, W = h.shape
    for (cx, cy, D), (lh, lw) in zip(craters, lips):
        R = D / 2
        reach = R + 3 * lw
        j0, j1 = max(int((cx - reach - x0) / cell), 0), min(int((cx + reach - x0) / cell) + 2, W)
        i0, i1 = max(int((cy - reach - y0) / cell), 0), min(int((cy + reach - y0) / cell) + 2, H)
        if j0 >= j1 or i0 >= i1:
            continue
        X = x0 + cell * np.arange(j0, j1)
        Y = y0 + cell * np.arange(i0, i1)
        r = np.hypot(X[None, :] - cx, Y[:, None] - cy)
        h[i0:i1, j0:j1] += (s * lh * np.exp(-((r - R) / lw) ** 2)).astype(np.float32)
    return h


def far_normal(z, cell):
    """Tileable tangent-space normal map (x east, y north, z up) of a periodic height tile."""
    gx = (np.roll(z, -1, 1) - np.roll(z, 1, 1)) / (2 * cell)
    gy = (np.roll(z, -1, 0) - np.roll(z, 1, 0)) / (2 * cell)
    n = np.stack([-gx, -gy, np.ones_like(z)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    rgb = np.clip(n * 127.5 + 127.5, 0, 255).astype(np.uint8)
    return rgb[::-1]  # north up


def site_backdrops(site):
    """(backdrop, backdrop_near) dicts of height, x0, y0, cell from the site's 5 m LOLA window."""
    z = np.load(DATA / "psr_sites" / f"{site}.npz")
    h, x0, y0, c = z["height"].astype(np.float32), float(z["x0"]), float(z["y0"]), float(z["cell"])
    k = 4
    n0, n1 = (h.shape[0] // k) * k, (h.shape[1] // k) * k
    far = h[:n0, :n1].reshape(n0 // k, k, n1 // k, k).mean((1, 3))
    # A block of k cells centred at x0 + c * (k - 1) / 2.
    return ({"height": far, "x0": x0 + c * (k - 1) / 2, "y0": y0 + c * (k - 1) / 2, "cell": c * k},
            {"height": h, "x0": x0, "y0": y0, "cell": c})


def main(site=None, ground=None, out=None):
    """out: write here instead of the default folder under web/assets/terrain."""
    global OUT
    ground = Path(ground) if ground else None
    if out is not None:
        OUT = Path(out)
    elif ground:
        OUT = OUT / "grounds" / ground.stem
    elif site:
        OUT = OUT / site
    OUT.mkdir(parents=True, exist_ok=True)
    src = ground if ground else DATA / f"{site or 'shoemaker'}.npz"
    height, craters, x0, y0, cell = load_terrain(src)
    H, W = height.shape
    disp = run_display(src) if ground else DATA / (f"display_{site}" if site else "display")
    dj = disp / "display.json"
    d = json.loads(dj.read_text()) if dj.exists() else None
    if d is not None and (disp / "lips.npy").exists() and not ground:
        height = add_lips(height, craters, np.load(disp / "lips.npy"), x0, y0, cell, d["params"]["strength"])
    hmin = float(height.min()) - 1.0
    hscale = (float(height.max()) + 1.0 - hmin) / 65535.0
    (OUT / "tiles").mkdir(parents=True, exist_ok=True)

    coarse = height[::COARSE, ::COARSE]
    write_u16(OUT / "coarse.bin", coarse, hmin, hscale)

    tiles = []
    for i in range(0, H - 1, TILE):
        for j in range(0, W - 1, TILE):
            t = height[i:i + TILE + 1, j:j + TILE + 1]
            name = f"tiles/r{i // TILE}_c{j // TILE}.bin"
            write_u16(OUT / name, t, hmin, hscale)
            tiles.append({"file": name, "i0": i, "j0": j, "rows": t.shape[0], "cols": t.shape[1]})

    # 2D map: hillshade at 1 m, north up (flip rows for the image).
    hs = hillshade(coarse, cell * COARSE)
    img = (40 + 170 * hs ** 0.8).astype(np.uint8)[::-1]
    imwrite(OUT / "map.png", img)

    (OUT / "craters.json").write_text(json.dumps(np.round(craters, 2).tolist(), separators=(",", ":")))

    meta = {
        "source": (f"{ground.name} (sim/site_ground.py)" if ground
                   else f"{site}.npz (sim/terrain.py build --site {site})" if site
                   else "shoemaker.npz (sim/terrain.py build)"),
        "site": site or "shoemaker",
        **({"ground": ground.name} if ground else {}),
        "x0": x0, "y0": y0, "cell": cell, "rows": H, "cols": W,
        "hmin": hmin, "hscale": hscale,
        "coarse": {"file": "coarse.bin", "step": COARSE, "rows": coarse.shape[0], "cols": coarse.shape[1]},
        "tile": TILE, "tiles": tiles,
        "map": {"file": "map.png", "note": "hillshade, north up, light from the north-west (display only)"},
        "craters": "craters.json",
    }

    if d is not None:
        P = d["params"]
        meta["display"] = {"real": d.get("real", []), "made_up": d.get("made_up", []),
                           "detail_period_m": P["tile_period_m"], "strength": P["strength"],
                           "lips": "none: the run's own ground" if ground else "baked into the heights above (display only)",
                           "moon_radius_m": d.get("moon_radius_m", 1737400.0)}
        # Hapke parameters (Xu 2020), from display.json.
        meta["hapke"] = {k: P[k] for k in ("hapke_w", "hapke_b", "hapke_bs0", "hapke_hs")}
        meta["hapke"]["source"] = d.get("sources", {}).get("hapke", "")
        bds = dict(zip(("backdrop", "backdrop_near"), site_backdrops(site))) if site else {}
        for key, name in (("backdrop", "backdrop.npz"), ("backdrop_near", "backdrop_near.npz")):
            if site:
                bd = bds[key]
            elif (disp / name).exists():
                bd = np.load(disp / name)
            else:
                continue
            bh = bd["height"]
            bmin = float(bh.min()) - 1.0
            bscale = (float(bh.max()) + 1.0 - bmin) / 65535.0
            write_u16(OUT / f"{key}.bin", bh, bmin, bscale)
            meta[key] = {"file": f"{key}.bin", "x0": float(bd["x0"]), "y0": float(bd["y0"]),
                         "cell": float(bd["cell"]), "rows": bh.shape[0], "cols": bh.shape[1],
                         "hmin": bmin, "hscale": bscale}
        if site:
            meta["backdrop"]["note"] = f"LOLA 5 m mosaic (87S) averaged to 20 m, the site's 8 km window (real)"
            meta["backdrop_near"]["note"] = f"LOLA 5 m mosaic (87S), the site's 8 km window, native (real)"
        else:
            meta["backdrop"]["note"] = "LOLA Shoemaker 5 m averaged to 20 m, whole 20 km tile (real)"
            if "backdrop_near" in meta:
                meta["backdrop_near"]["note"] = "LOLA Shoemaker native 5 m, 5 km square (real)"
        if (disp / "far_detail_height.npy").exists():
            fz = np.load(disp / "far_detail_height.npy") * P["strength"]
            imwrite(OUT / "far_normal.png", far_normal(fz, P["far_tile_cell_m"])[..., ::-1])
            meta["far_detail"] = {"normal": "far_normal.png", "period_m": fz.shape[0] * P["far_tile_cell_m"],
                                  "note": "made-up sub-5 m relief for the backdrops"}
        if (disp / "rocks.npy").exists() and not ground:
            rk = np.load(disp / "rocks.npy").astype("<f4")
            rk = rk[: int(round(P["strength"] * len(rk)))]
            # Relative to the grid origin so float32 keeps millimetres.
            rel = rk.copy()
            rel[:, 0] -= x0
            rel[:, 1] -= y0
            (OUT / "rocks.bin").write_bytes(gzip.compress(np.ascontiguousarray(rel).tobytes(), 9))
            meta["rocks"] = {"file": "rocks.bin", "count": len(rk), "cols": 7,
                             "layout": "[x - x0, y - y0, long_m, short_m, height_m, yaw_rad, seed] float32",
                             "rock_albedo": P["rock_albedo"], "sink_frac": P["rock_sink_frac"]}
        # Rim lips, for the viewer's fine patch near each rover: lips are a few
        # cm wide, finer than the 0.25 m tiles they are also baked into.
        lp = np.load(disp / "lips.npy") if not ground else None
        lt = None if lp is None else np.column_stack([craters[:, 0] - x0, craters[:, 1] - y0, craters[:, 2],
                              P["strength"] * lp[:, 0], lp[:, 1]]).astype(np.float32)
        if lt is not None:
            (OUT / "lips.bin").write_bytes(gzip.compress(np.ascontiguousarray(lt).tobytes(), 9))
            meta["lips"] = {"file": "lips.bin", "count": len(lt), "cols": 5,
                            "layout": "[x - x0, y - y0, diameter_m, lip_height_m * strength, lip_width_m] float32",
                            "formula": "h += lip_height * exp(-((r - D/2) / lip_width)^2), already in the tiles"}
        if not ground:
            alb = cv2.imread(str(disp / "albedo.png"), cv2.IMREAD_UNCHANGED)[::-1]
            imwrite(OUT / "albedo.png", alb)
            meta["albedo"] = {"file": "albedo.png", "factor": "value / 128", "north_up": True}
        for name in ("detail_normal.png", "detail_albedo.png"):
            im = cv2.imread(str(disp / name), cv2.IMREAD_UNCHANGED)
            im = cv2.resize(im, (1024, 1024), interpolation=cv2.INTER_AREA)[::-1]
            imwrite(OUT / name, im)
        meta["detail"] = {"normal": "detail_normal.png", "albedo": "detail_albedo.png",
                          "period_m": d["params"]["tile_period_m"], "north_up": True}

    (OUT / "meta.json").write_text(json.dumps(meta, indent=1))
    total = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"{len(tiles)} tiles, {total / 1e6:.1f} MB -> {OUT}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", help="a PSR site (default: the Shoemaker display window)")
    ap.add_argument("--ground", help="a run ground .npz from sim/site_ground.py; --site gives its backdrops")
    a = ap.parse_args()
    main(a.site, a.ground)
