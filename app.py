"""Lantern, one command: python app.py

Builds whatever terrain and web assets are missing, then serves Mission
Control at http://localhost:8000. Each step is skipped when its output is
newer than its inputs.

    python app.py              build what is missing, open the site
    python app.py --no-open    do not open a browser
    python app.py --port 8001

Steps:
    1. terrain       sim/terrain.py build           -> DATA/terrain/shoemaker.npz
    2. display layer sim/terrain_display.py build   -> DATA/terrain/display/
    3. web assets    web/build_assets.py            -> web/assets/terrain/
    4. site          web/serve.py                   -> http://localhost:<port>

DATA is LANTERN_DATA if set, else the main checkout's data/, else ./data.
Set LANTERN_DATA=lantern_data to use the committed terrain.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from sim.terrain import DATA, LOLA_SHOEMAKER  # noqa: E402
TERRAIN = DATA / "terrain" / "shoemaker.npz"
DISPLAY = DATA / "terrain" / "display" / "display.json"
WEB = ROOT / "web"
ASSETS_META = WEB / "assets" / "terrain" / "meta.json"
PY = sys.executable


def say(msg):
    print(f"[lantern] {msg}", flush=True)


def run(args, what):
    say(f"{what}: {' '.join(str(a) for a in args)}")
    t0 = time.perf_counter()
    subprocess.run([PY, *map(str, args)], cwd=ROOT, check=True)
    say(f"{what}: done in {time.perf_counter() - t0:.0f} s")


def mtime(p: Path) -> float:
    return p.stat().st_mtime if p.exists() else 0.0


def stale(out: Path, *inputs: Path) -> bool:
    return not out.exists() or any(mtime(i) > mtime(out) for i in inputs)


def build():
    if not TERRAIN.exists():
        run(["sim/terrain.py", "build"], "terrain")
    else:
        say(f"terrain: {TERRAIN} (kept)")

    # A git checkout stamps files in checkout order, so a committed display layer can look
    # older than the terrain. It cannot be rebuilt without the LOLA tile; keep it then.
    lola = Path(str(LOLA_SHOEMAKER).format("surf"))
    if DISPLAY.exists() and stale(DISPLAY, TERRAIN) and not lola.exists():
        say(f"display layer: {DISPLAY.parent} (kept; no LOLA tile to rebuild it from)")
    elif stale(DISPLAY, TERRAIN):
        run(["sim/terrain_display.py", "build"], "display layer")
    else:
        say(f"display layer: {DISPLAY.parent} (kept)")

    if stale(ASSETS_META, TERRAIN, DISPLAY, WEB / "build_assets.py"):
        run(["web/build_assets.py"], "web assets")
    else:
        say(f"web assets: {ASSETS_META.parent} (kept)")


def serve(port: int, open_browser: bool):
    url = f"http://localhost:{port}/"
    proc = subprocess.Popen([PY, str(WEB / "serve.py"), str(port)], cwd=WEB)
    for _ in range(50):
        try:
            urllib.request.urlopen(url, timeout=0.5)
            break
        except OSError:
            time.sleep(0.1)
    say(f"site: {url}   (Ctrl+C stops it)")
    if open_browser:
        webbrowser.open(url)
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()


def main():
    ap = argparse.ArgumentParser(description="Build what is missing and open Mission Control.")
    ap.add_argument("--no-open", action="store_true", help="do not open a browser")
    ap.add_argument("--no-serve", action="store_true", help="build only")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()

    build()
    if not a.no_serve:
        serve(a.port, not a.no_open)


if __name__ == "__main__":
    main()
