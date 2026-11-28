"""Smoke test for the built program:
python tests/smoke_exe.py <path-to-exe-or-'python run.py'>"""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

cmd = shlex.split(sys.argv[1], posix=(os.name != "nt"))
base = os.path.realpath(tempfile.mkdtemp(prefix="smoke",
                                         dir=os.environ.get("PHOTOSTOJPG_TEST_TMP")))
try:
    import pillow_heif
    from PIL import Image
    pillow_heif.register_heif_opener()
    os.makedirs(os.path.join(base, "pics"))
    Image.new("RGB", (16, 16), (200, 120, 40)).save(
        os.path.join(base, "pics", "one.heic"))
    Image.new("RGB", (16, 16), (20, 60, 200)).save(
        os.path.join(base, "pics", "two.heic"))

    out = subprocess.run(cmd + ["scan", os.path.join(base, "pics")],
                         capture_output=True, text=True, timeout=120)
    print(out.stdout, out.stderr)
    assert out.returncode == 0 and "Found 2 HEIC photos" in out.stdout, \
        "scan failed"

    out = subprocess.run(cmd + ["convert", os.path.join(base, "pics")],
                         capture_output=True, text=True, timeout=120)
    print(out.stdout, out.stderr)
    jpg = os.path.join(base, "pics", "JPG copies", "one.jpg")
    assert out.returncode == 0 and os.path.exists(jpg), "convert failed"
    with Image.open(jpg) as j:
        assert j.format == "JPEG" and j.size == (16, 16)

    out = subprocess.run(cmd + ["undo", "--output",
                                os.path.join(base, "pics", "JPG copies")],
                         capture_output=True, text=True, timeout=120)
    print(out.stdout, out.stderr)
    assert out.returncode == 0 and not os.path.exists(jpg), "undo failed"
    assert os.path.exists(os.path.join(base, "pics", "one.heic")), \
        "original was touched"

    proc = subprocess.Popen(cmd + ["ui", "--no-browser"],
                            stdout=subprocess.PIPE, text=True)
    url = None
    end = time.time() + 60
    while time.time() < end:
        line = proc.stdout.readline()
        if line.startswith("http://127.0.0.1:"):
            url = line.strip()
            break
    assert url, "ui did not print its link"
    html = urllib.request.urlopen(url, timeout=15).read().decode()
    assert "Photos to JPG" in html and "__TOKEN__" not in html
    try:
        urllib.request.urlopen(url.split("?")[0], timeout=15)
        raise SystemExit("page opened without the key")
    except urllib.error.HTTPError as e:
        assert e.code == 403
    proc.terminate()
    proc.wait(20)
    print("SMOKE OK")
finally:
    shutil.rmtree(base, True)
