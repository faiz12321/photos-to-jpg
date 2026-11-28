"""Photos to JPG window tests: the local page, its key, and the full
scan -> convert -> undo flow over HTTP."""

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

import pillow_heif
from PIL import Image

pillow_heif.register_heif_opener()

from photostojpg import core, ui

TEST_TMP = os.environ.get("PHOTOSTOJPG_TEST_TMP")


def make_heic(path, size=(24, 16), color=(200, 100, 50)):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


class ServerBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ui._Server(0, "test-token")
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.key = "test-token"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def url(self, path, key=None):
        k = self.key if key is None else key
        sep = "&" if "?" in path else "?"
        return f"{self.base_url}{path}{sep}key={k}"

    def get(self, path, key=None, host=None):
        req = urllib.request.Request(self.url(path, key=key))
        if host is not None:
            req.add_header("Host", host)
        return urllib.request.urlopen(req, timeout=15)

    def get_json(self, path, key=None):
        with self.get(path, key=key) as r:
            return json.loads(r.read().decode())

    def post_json(self, path, payload, key=None):
        req = urllib.request.Request(
            self.url(path, key=key),
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            body = e.read().decode()
            try:
                return e.code, json.loads(body)
            except json.JSONDecodeError:
                return e.code, {"raw": body}

    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(
            prefix="photostojpg-ui", dir=TEST_TMP))
        self.httpd.last_scan = None
        self.httpd.job.update({"state": "idle", "done": 0, "total": 0,
                               "current": "", "result": None,
                               "error": None})
        self.httpd.cancel_event.clear()

    def tearDown(self):
        shutil.rmtree(self.base, True)


class GateTests(ServerBase):
    def test_page_loads_with_key(self):
        with self.get("/") as r:
            html = r.read().decode()
        self.assertIn("Photos to JPG", html)
        self.assertNotIn("__TOKEN__", html)

    def test_every_route_403_without_key(self):
        for path in ("/", "/api/scan", "/api/progress"):
            try:
                self.get(path, key="wrong")
                self.fail(f"{path} opened without the key")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 403)

    def test_foreign_host_refused(self):
        try:
            self.get("/", host="evil.example.com")
            self.fail("foreign Host was accepted")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 403)

    def test_post_403_without_key(self):
        code, _ = self.post_json("/api/undo", {"output": "x"}, key="no")
        self.assertEqual(code, 403)


class FlowTests(ServerBase):
    def test_scan_convert_undo_over_http(self):
        make_heic(os.path.join(self.base, "one.heic"))
        make_heic(os.path.join(self.base, "two.heic"))

        scan = self.get_json("/api/scan?folders=" +
                             urllib.parse.quote(self.base))
        self.assertEqual(scan["count"], 2)
        self.assertEqual(len(scan["sample"]), 2)
        outdir = os.path.join(self.base, core.OUTPUT_FOLDER_NAME)
        self.assertEqual(scan["output_dirs"], [outdir])

        code, started = self.post_json("/api/convert", {})
        self.assertEqual(code, 200)
        self.assertEqual(started["total"], 2)

        deadline = time.time() + 30
        while time.time() < deadline:
            job = self.get_json("/api/progress")
            if job["state"] == "done":
                break
            time.sleep(0.1)
        else:
            self.fail("conversion never finished")
        self.assertIsNone(job["error"])
        self.assertEqual(len(job["result"]["converted"]), 2)
        self.assertTrue(os.path.exists(
            os.path.join(outdir, "one.jpg")))

        code, undone = self.post_json("/api/undo", {"output": outdir})
        self.assertEqual(code, 200)
        self.assertEqual(len(undone["removed"]), 2)
        self.assertFalse(os.path.exists(outdir))

    def test_convert_without_scan_is_a_message(self):
        code, data = self.post_json("/api/convert", {})
        self.assertEqual(code, 400)
        self.assertIn("find HEIC photos first", data["error"])

    def test_scan_bad_folder_is_a_message(self):
        try:
            self.get("/api/scan?folders=" +
                     urllib.parse.quote(os.path.join(self.base, "nope")))
            self.fail("bad folder scanned")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)

    def test_second_convert_while_running_refused(self):
        for i in range(30):
            make_heic(os.path.join(self.base, f"p{i}.heic"))
        self.get_json("/api/scan?folders=" + urllib.parse.quote(self.base))
        code, _ = self.post_json("/api/convert", {})
        self.assertEqual(code, 200)
        code, data = self.post_json("/api/convert", {})
        self.assertEqual(code, 400)
        self.assertIn("already running", data["error"])
        self.post_json("/api/cancel", {})
        deadline = time.time() + 30
        while time.time() < deadline:
            if self.get_json("/api/progress")["state"] == "done":
                break
            time.sleep(0.1)
        else:
            self.fail("cancelled conversion never settled")

    def test_undo_missing_folder_404(self):
        code, data = self.post_json("/api/undo",
                                    {"output": os.path.join(self.base,
                                                            "none")})
        self.assertEqual(code, 404)

    def test_thumb_serves_jpeg_for_heic(self):
        p = make_heic(os.path.join(self.base, "pic.heic"))
        with self.get("/thumb?p=" + urllib.parse.quote(p)) as r:
            self.assertEqual(r.headers["Content-Type"], "image/jpeg")
            self.assertTrue(r.read(2) == b"\xff\xd8")

    def test_thumb_refuses_other_types(self):
        txt = os.path.join(self.base, "notes.txt")
        with open(txt, "w") as f:
            f.write("hi")
        try:
            self.get("/thumb?p=" + urllib.parse.quote(txt))
            self.fail("thumb served a text file")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 404)


if __name__ == "__main__":
    unittest.main()
