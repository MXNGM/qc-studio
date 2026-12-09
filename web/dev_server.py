"""Lokalny serwer do testów strony (zamiast `vercel dev`).

    python dev_server.py          # http://localhost:8000

Serwuje pliki statyczne z tego folderu i obsługuje POST /api/ibm tak jak Vercel.
Wymaga: pip install -r requirements.txt
"""

import importlib.util
import json
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ibm_api", ROOT / "api" / "ibm.py")
ibm_api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ibm_api)


class DevHandler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript", ".qc": "application/json"}

    def do_POST(self):
        if self.path.split("?")[0] != "/api/ibm":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = {}
        code, data = ibm_api.handle(body if isinstance(body, dict) else {})
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        if self.command != "POST":   # zapytania POST zawierają klucz - nie logujemy ich
            super().log_message(fmt, *args)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(DevHandler, directory=str(ROOT)))
    print(f"QC Studio: http://localhost:{port}")
    server.serve_forever()
