"""Serve Mission Control locally: python web/serve.py [port]  ->  http://localhost:8000

/ opens the run viewer (run.html); the 3D terrain view is /index.html.

Pins the MIME types the page needs: on Windows, Python's guess for .js can
come from the registry as text/plain, which browsers refuse for modules.
Serves the run records too: /runs/<id>/... is data/runs/<id>/..., and
/runs/index.json lists every run with its sorties (web/run.html reads both).
"""
import http.server
import json
import socketserver
import sys
from functools import partial
from pathlib import Path

WEB = Path(__file__).resolve().parent
sys.path.insert(0, str(WEB.parent))
from sim.record import RUNS_DIR as RUNS  # noqa: E402  (data/runs, or LANTERN_DATA/runs)
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".json": "application/json", ".css": "text/css",
                      ".bin": "application/octet-stream", ".npy": "application/octet-stream", ".txt": "text/plain", ".jpg": "image/jpeg", ".png": "image/png"}

    def translate_path(self, path):
        p = path.split("?", 1)[0].split("#", 1)[0]
        if p.startswith("/runs/"):
            rel = Path(*[q for q in p[len("/runs/"):].split("/") if q not in ("", ".", "..")])
            return str(RUNS / rel)
        return super().translate_path(path)

    def do_GET(self):
        if self.path.split("?", 1)[0] == "/":
            self.send_response(302)
            self.send_header("Location", "/run.html")
            self.end_headers()
            return
        if self.path.split("?", 1)[0] == "/runs/index.json":
            runs = []
            for d in sorted(RUNS.iterdir(), key=lambda q: (q / "record.json").stat().st_mtime if (q / "record.json").exists() else 0, reverse=True) if RUNS.exists() else []:
                f = d / "record.json"
                if not f.exists():
                    continue
                try:
                    r = json.loads(f.read_text())
                except ValueError:
                    continue
                runs.append({"id": d.name, "nav": r.get("nav"), "ground": r.get("ground"),
                             "prepared": (d / "view" / "view.json").exists(),
                             "sorties": [{k: s.get(k) for k in ("sortie_id", "outcome", "odo_m", "fixes")}
                                         for s in r.get("sorties", [])]})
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
    with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), partial(Handler, directory=str(WEB))) as s:
        print(f"Lantern site: http://localhost:{PORT}", flush=True)
        s.serve_forever()
