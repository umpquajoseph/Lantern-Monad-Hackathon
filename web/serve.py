"""Serve Mission Control locally: python web/serve.py [port]  ->  http://localhost:8000

/ opens the run viewer (run.html); the 3D terrain view is /index.html.

Pins the MIME types the page needs: on Windows, Python's guess for .js can
come from the registry as text/plain, which browsers refuse for modules.
Serves the run records too: /runs/<id>/... is data/runs/<id>/..., and
/runs/index.json lists every run with its sorties (web/run.html reads both).
/grounds/<ground>/... is a run ground's 3D terrain (sim/webprep.py builds it),
which the 3D view (index.html?run=<id>) loads.
"""
import http.server
import threading
import json
import socketserver
import sys
from functools import partial
from pathlib import Path

WEB = Path(__file__).resolve().parent
sys.path.insert(0, str(WEB.parent))
from sim.record import RUNS_DIR as RUNS  # noqa: E402  (data/runs, or LANTERN_DATA/runs)
from sim.ground import RUN_GROUND_DIR  # noqa: E402
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000


_INDEX = {}   # run id -> (record.json mtime, its /runs/index.json entry): records are read once
_INDEX_FILE = RUNS / "_index_cache.json"   # the same table kept on disk, so a restart reads only new records
_INDEX_LOCK = threading.Lock()             # one reader of the records at a time; the others wait for its table


def run_index():
    """Every run with its sorties, newest first; each record is read once per change."""
    with _INDEX_LOCK:
        if not _INDEX and _INDEX_FILE.exists():
            try:
                _INDEX.update({k: tuple(v) for k, v in json.loads(_INDEX_FILE.read_text()).items()})
            except ValueError:
                pass
        n = len(_INDEX)
        stamps = {k: v[0] for k, v in _INDEX.items()}
        runs = _run_index()
        if len(_INDEX) != n or stamps != {k: v[0] for k, v in _INDEX.items()}:
            _INDEX_FILE.write_text(json.dumps(_INDEX))
        return runs


def _run_index():
    runs = []
    for d in sorted(RUNS.iterdir(), key=lambda q: (q / "record.json").stat().st_mtime if (q / "record.json").exists() else 0, reverse=True) if RUNS.exists() else []:
        f = d / "record.json"
        if not f.exists():
            continue
        mt = f.stat().st_mtime
        if _INDEX.get(d.name, (None,))[0] != mt:
            try:
                r = json.loads(f.read_text())
            except ValueError:
                continue
            _INDEX[d.name] = (mt, {"id": d.name, "nav": r.get("nav"), "ground": r.get("ground"),
                                   "sorties": [{k: s.get(k) for k in ("sortie_id", "outcome", "odo_m", "fixes")}
                                               for s in r.get("sorties", [])]})
        runs.append(dict(_INDEX[d.name][1], prepared=(d / "view" / "view.json").exists()))
    return runs


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".json": "application/json", ".css": "text/css",
                      ".bin": "application/octet-stream", ".npy": "application/octet-stream", ".txt": "text/plain", ".jpg": "image/jpeg", ".png": "image/png"}

    def translate_path(self, path):
        p = path.split("?", 1)[0].split("#", 1)[0]
        if p.startswith("/runs/"):
            rel = Path(*[q for q in p[len("/runs/"):].split("/") if q not in ("", ".", "..")])
            return str(RUNS / rel)
        if p.startswith("/grounds/"):
            parts = [q for q in p[len("/grounds/"):].split("/") if q not in ("", ".", "..")]
            if parts:
                return str(RUN_GROUND_DIR / f"{parts[0]}_web" / Path(*parts[1:]))
        return super().translate_path(path)

    def do_GET(self):
        if self.path.split("?", 1)[0] == "/":
            self.send_response(302)
            self.send_header("Location", "/run.html")
            self.end_headers()
            return
        if self.path.split("?", 1)[0] == "/runs/index.json":
            runs = run_index()
            body = json.dumps(runs).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    threading.Thread(target=run_index, daemon=True).start()   # read the records before the first page asks
    with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), partial(Handler, directory=str(WEB))) as s:
        print(f"Lantern site: http://localhost:{PORT}", flush=True)
        s.serve_forever()
