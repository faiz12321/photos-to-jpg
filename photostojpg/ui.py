"""The Photos to JPG window: a small local web page that talks to this computer only.

The server listens on 127.0.0.1 (this computer, never the network) and
prints a link with a fresh random key, new every time Photos to JPG starts.
Without the key every page answers 403, and pages that arrive with a
foreign Host header are refused, so no other program or tab can drive it.
"""

from __future__ import annotations

import io
import json
import os
import secrets
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import core

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

_HTML_PATH = os.path.join(os.path.dirname(__file__), "ui.html")


def _load_html() -> str:
    with open(_HTML_PATH, encoding="utf-8") as f:
        return f.read()


def _split_folders(raw: str) -> list:
    return [f.strip() for f in raw.split("\n") if f.strip()]


class _Handler(BaseHTTPRequestHandler):
    server_version = "Photos to JPG/1.0"

    # quieter logs
    def log_message(self, *a):  # noqa: D102
        pass

    # --- helpers -----------------------------------------------------
    def _key_ok(self, query) -> bool:
        return query.get("key", [""])[0] == self.server.token

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _forbidden(self):
        self._send(403, b"Forbidden: open Photos to JPG from the link it "
                        b"printed when it started.",
                   "text/plain; charset=utf-8")

    def _gate(self, url):
        query = urllib.parse.parse_qs(url.query)
        if not self._host_ok() or not self._key_ok(query):
            self._forbidden()
            return None
        return query

    # --- routes ------------------------------------------------------
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        query = self._gate(url)
        if query is None:
            return
        if url.path == "/":
            html = _load_html().replace("__TOKEN__", self.server.token)
            self._send(200, html.encode(), "text/html; charset=utf-8")
        elif url.path == "/api/scan":
            folders = _split_folders(query.get("folders", [""])[0])
            try:
                res = core.scan(folders,
                                include_cloud=query.get("cloud", ["0"])[0] == "1")
            except ValueError as e:
                self._json(400, {"error": str(e)})
                return
            # the preview the next "convert" is allowed to touch
            self.server.last_scan = res
            self._json(200, {
                "count": len(res.files),
                "total_bytes": res.total_bytes,
                "cloud_skipped": res.cloud_skipped,
                "links_skipped": res.links_skipped,
                "output_dirs": res.output_dirs,
                "sample": [f.path for f in res.files[:6]],
            })
        elif url.path == "/api/progress":
            self._json(200, self.server.job)
        elif url.path == "/thumb":
            self._thumb(query.get("p", [""])[0])
        else:
            self._send(404, b"Not found", "text/plain; charset=utf-8")

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        query = self._gate(url)
        if query is None:
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            self._json(400, {"error": "could not read the request"})
            return
        if url.path == "/api/convert":
            self._start_convert(body)
        elif url.path == "/api/cancel":
            if self.server.job.get("state") == "running":
                self.server.cancel_event.set()
            self._json(200, {"ok": True})
        elif url.path == "/api/undo":
            output = str(body.get("output", "")).strip()
            if not output:
                self._json(400, {"error": "an output folder is needed"})
                return
            try:
                self._json(200, core.undo(output))
            except FileNotFoundError:
                self._json(404, {"error": "no Photos to JPG output folder found "
                                          "there"})
            except core.ManifestError as e:
                self._json(400, {"error": str(e)})
        else:
            self._send(404, b"Not found", "text/plain; charset=utf-8")

    def _start_convert(self, body):
        if self.server.job.get("state") == "running":
            self._json(400, {"error": "a conversion is already running"})
            return
        res = self.server.last_scan
        if res is None or not res.files:
            self._json(400, {"error": "find HEIC photos first - "
                                      "there is nothing to convert yet"})
            return
        job = self.server.job
        job.update({"state": "running", "done": 0, "total": len(res.files),
                    "current": "", "result": None, "error": None})
        self.server.cancel_event.clear()

        def progress(done, total, current):
            job.update({"done": done, "total": total, "current": current})

        def work():
            try:
                result = core.convert(res, progress=progress,
                                      cancel=self.server.cancel_event)
                job.update({"state": "done", "result": result,
                            "done": result["total"] if not result["cancelled"]
                            else job["done"]})
            except Exception as e:  # a batch-level crash, not one bad file
                job.update({"state": "done",
                            "error": str(e) or type(e).__name__})

        threading.Thread(target=work, daemon=True).start()
        self._json(200, {"ok": True, "total": len(res.files)})

    def _thumb(self, path: str):
        if Image is None:
            self._json(500, {"error": "Pillow is required"})
            return
        path = os.path.abspath(path)
        ext = os.path.splitext(path)[1].lower()
        if ext not in core.HEIC_EXTS and ext not in (".jpg", ".jpeg"):
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        if not os.path.isfile(path):
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                im.thumbnail((160, 160))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=75)
            self._send(200, buf.getvalue(), "image/jpeg")
        except Exception:
            self._send(415, b"Cannot show this image",
                       "text/plain; charset=utf-8")


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, token: str):
        super().__init__(("127.0.0.1", port), _Handler)
        self.token = token
        self.last_scan: "core.ScanResult | None" = None
        self.cancel_event = threading.Event()
        self.job = {"state": "idle", "done": 0, "total": 0,
                    "current": "", "result": None, "error": None}


def serve(port: int = 0, open_browser: bool = True) -> int:
    token = secrets.token_urlsafe(16)
    httpd = _Server(port, token)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/?key={token}"
    print(url, flush=True)
    print("Photos to JPG is ready. Keep this window open; close it to quit.",
          flush=True)
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0
