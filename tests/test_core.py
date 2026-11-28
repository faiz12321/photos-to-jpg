"""Photos to JPG core tests: conversion correctness and the safety rules.

Fixtures are real HEIC files written by pillow-heif, so decode and
encode share no shortcuts with the code under test beyond the library
itself. Pixel checks compare against the source image we encoded.
"""

import json
import os
import shutil
import tempfile
import threading
import time
import unittest

import pillow_heif
from PIL import Image

pillow_heif.register_heif_opener()

from photostojpg import core

TEST_TMP = os.environ.get("PHOTOSTOJPG_TEST_TMP")


def make_heic(path, size=(24, 16), color=(200, 100, 50), exif=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGB", size, color)
    kwargs = {}
    if exif is not None:
        kwargs["exif"] = exif.tobytes()
    img.save(path, **kwargs)
    return path


def exif_with(orientation=None, date=None):
    ex = Image.Exif()
    if orientation is not None:
        ex[0x0112] = orientation
    if date is not None:
        ex[0x9003] = date
    return ex


class Base(unittest.TestCase):
    def setUp(self):
        self.base = os.path.realpath(tempfile.mkdtemp(
            prefix="photostojpg-test", dir=TEST_TMP))

    def tearDown(self):
        shutil.rmtree(self.base, True)

    def p(self, *parts):
        return os.path.join(self.base, *parts)


class ScanTests(Base):
    def test_finds_heic_and_heif_case_insensitive(self):
        make_heic(self.p("a.heic"))
        make_heic(self.p("b.HEIC"))
        make_heic(self.p("c.heif"))
        Image.new("RGB", (8, 8)).save(self.p("d.jpg"))
        res = core.scan([self.base])
        self.assertEqual(len(res.files), 3)
        self.assertEqual(res.output_dirs,
                         [os.path.join(self.base, "JPG copies")])

    def test_nested_folders_found_once_with_overlapping_roots(self):
        sub = self.p("sub")
        make_heic(self.p("one.heic"))
        make_heic(os.path.join(sub, "two.heic"))
        res = core.scan([self.base, sub])
        paths = [f.path for f in res.files]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(len(paths), 2)

    def test_missing_folder_is_a_message(self):
        with self.assertRaises(ValueError):
            core.scan([self.p("nope")])
        with self.assertRaises(ValueError):
            core.scan([])

    def test_cloud_folders_skipped_unless_opted_in(self):
        make_heic(self.p("OneDrive", "cloud.heic"))
        make_heic(self.p("local.heic"))
        res = core.scan([self.base])
        self.assertEqual(len(res.files), 1)
        self.assertGreaterEqual(res.cloud_skipped, 1)
        res2 = core.scan([self.base], include_cloud=True)
        self.assertEqual(len(res2.files), 2)

    def test_symlink_file_and_dir_skipped(self):
        make_heic(self.p("real.heic"))
        try:
            os.symlink(self.p("real.heic"), self.p("link.heic"))
            os.makedirs(self.p("targetdir"), exist_ok=True)
            os.symlink(self.p("targetdir"), self.p("dirlink"),
                       target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("no symlink permission here")
        res = core.scan([self.base])
        self.assertEqual(len(res.files), 1)
        self.assertGreaterEqual(res.links_skipped, 1)

    def test_own_output_folder_is_not_scanned(self):
        make_heic(self.p("a.heic"))
        res = core.scan([self.base])
        core.convert(res)
        res2 = core.scan([self.base])
        self.assertEqual(len(res2.files), 1)  # still just the original


class ConvertTests(Base):
    def test_pixels_and_format(self):
        src = make_heic(self.p("photo.heic"), size=(32, 20),
                        color=(10, 200, 90))
        out = core.convert(core.scan([self.base]))
        self.assertEqual(len(out["converted"]), 1)
        dst = out["converted"][0]
        self.assertTrue(dst.endswith(os.path.join("JPG copies",
                                                  "photo.jpg")))
        with Image.open(dst) as j:
            self.assertEqual(j.format, "JPEG")
            self.assertEqual(j.size, (32, 20))
            r, g, b = j.convert("RGB").getpixel((16, 10))
            self.assertAlmostEqual(g, 200, delta=15)
            self.assertLess(r, 70)
            self.assertLess(b, 120)
        # the original is byte-identical afterwards
        self.assertEqual(src, self.p("photo.heic"))
        self.assertTrue(os.path.exists(src))

    def test_exif_date_and_orientation_carried(self):
        ex = exif_with(orientation=6, date="2023:05:01 10:20:30")
        make_heic(self.p("rot.heic"), size=(40, 20), exif=ex)
        out = core.convert(core.scan([self.base]))
        with Image.open(out["converted"][0]) as j:
            self.assertEqual(j.size, (20, 40))  # baked rotation
            self.assertEqual(j.getexif().get(0x0112), 1)
            self.assertEqual(j.getexif().get(0x9003),
                             "2023:05:01 10:20:30")

    def test_output_keeps_original_file_date(self):
        src = make_heic(self.p("dated.heic"))
        old = time.time() - 3 * 365 * 24 * 3600
        os.utime(src, (old, old))
        res = core.scan([self.base])
        out = core.convert(res)
        self.assertAlmostEqual(os.stat(out["converted"][0]).st_mtime,
                               old, delta=2)

    def test_never_overwrites_existing(self):
        make_heic(self.p("photo.heic"))
        outdir = self.p("JPG copies")
        os.makedirs(outdir)
        keep = os.path.join(outdir, "photo.jpg")
        with open(keep, "w") as f:
            f.write("precious")
        out = core.convert(core.scan([self.base]))
        self.assertEqual(len(out["converted"]), 1)
        self.assertNotEqual(os.path.abspath(out["converted"][0]),
                            os.path.abspath(keep))
        with open(keep) as f:
            self.assertEqual(f.read(), "precious")
        self.assertTrue(os.path.exists(
            os.path.join(outdir, "photo (2).jpg")))

    def test_corrupt_and_impostor_files_are_failures_not_crashes(self):
        make_heic(self.p("good.heic"))
        with open(self.p("broken.heic"), "wb") as f:
            f.write(b"this is not a heic file")
        Image.new("RGB", (8, 8)).save(self.p("fake.heic"))  # jpg in disguise
        open(self.p("empty.heic"), "wb").close()
        out = core.convert(core.scan([self.base]))
        # a decodable impostor converts fine; undecodable files are failures
        self.assertEqual(len(out["converted"]), 2)
        self.assertEqual(len(out["failed"]), 2)
        failed_names = sorted(os.path.basename(f["path"])
                              for f in out["failed"])
        self.assertEqual(failed_names, ["broken.heic", "empty.heic"])
        # originals, including the bad ones, are all still there
        for name in failed_names:
            self.assertTrue(os.path.exists(self.p(name)))

    def test_unicode_and_spaces(self):
        make_heic(self.p("mój álbum", "föto 1 (kopia).heic"))
        out = core.convert(core.scan([self.base]))
        self.assertEqual(len(out["converted"]), 1)
        with Image.open(out["converted"][0]) as j:
            self.assertEqual(j.format, "JPEG")

    def test_nested_structure_preserved(self):
        make_heic(self.p("2024", "june", "trip.heic"))
        out = core.convert(core.scan([self.base]))
        self.assertTrue(out["converted"][0].endswith(os.path.join(
            "JPG copies", "2024", "june", "trip.jpg")))

    def test_manifest_written_per_copy(self):
        make_heic(self.p("a.heic"))
        make_heic(self.p("b.heic"))
        core.convert(core.scan([self.base]))
        mpath = self.p("JPG copies", core.MANIFEST_NAME)
        with open(mpath) as f:
            lines = f.read().splitlines()
        self.assertEqual(len(lines), 3)  # header + 2 copies
        header = json.loads(lines[0])
        self.assertEqual(header["photostojpg"], core.MANIFEST_VERSION)
        for line in lines[1:]:
            cp = json.loads(line)
            self.assertTrue(os.path.exists(cp["to"]))
            self.assertEqual(core.sha256_of(cp["to"]), cp["sha256"])

    def test_second_run_skips_already_converted(self):
        make_heic(self.p("a.heic"))
        core.convert(core.scan([self.base]))
        make_heic(self.p("a2.heic"))
        out2 = core.convert(core.scan([self.base]))
        self.assertEqual(len(out2["converted"]), 1)
        self.assertTrue(out2["converted"][0].endswith("a2.jpg"))
        self.assertEqual(len(out2["already_done"]), 1)
        with open(self.p("JPG copies", core.MANIFEST_NAME)) as f:
            self.assertEqual(len(f.read().splitlines()), 3)  # 1 + 1 copies

    def test_deleted_copy_is_remade_on_second_run(self):
        make_heic(self.p("a.heic"))
        out = core.convert(core.scan([self.base]))
        os.remove(out["converted"][0])  # user deleted the jpg by hand
        out2 = core.convert(core.scan([self.base]))
        self.assertEqual(len(out2["converted"]), 1)  # remade, not skipped
        self.assertEqual(out2["already_done"], [])

    def test_cancel_stops_cleanly(self):
        for i in range(6):
            make_heic(self.p(f"p{i}.heic"))
        cancel = threading.Event()
        seen = []

        def progress(done, total, current):
            seen.append(done)
            if done >= 2:
                cancel.set()

        out = core.convert(core.scan([self.base]), progress=progress,
                           cancel=cancel)
        self.assertTrue(out["cancelled"])
        self.assertLess(len(out["converted"]), 6)
        # every finished copy is in the manifest, so undo still works
        undone = core.undo(self.p("JPG copies"))
        self.assertEqual(len(undone["removed"]), len(out["converted"]))
        self.assertFalse(os.path.exists(self.p("JPG copies",
                                               core.MANIFEST_NAME)))

    def test_no_half_files_left_on_failure(self):
        with open(self.p("bad.heic"), "wb") as f:
            f.write(b"junk")
        core.convert(core.scan([self.base]))
        outdir = self.p("JPG copies")
        if os.path.exists(outdir):
            leftovers = [f for f in os.listdir(outdir)
                         if f.endswith(core._TMP_SUFFIX)]
            self.assertEqual(leftovers, [])

    def test_progress_called_to_completion(self):
        make_heic(self.p("a.heic"))
        calls = []
        core.convert(core.scan([self.base]),
                     progress=lambda d, t, c: calls.append((d, t)))
        self.assertEqual(calls[-1], (1, 1))


class UndoTests(Base):
    def _converted(self, names=("a.heic", "b.heic")):
        for n in names:
            make_heic(self.p(n))
        core.convert(core.scan([self.base]))
        return self.p("JPG copies")

    def test_undo_removes_only_photostojpg_copies(self):
        outdir = self._converted()
        foreign = os.path.join(outdir, "my-own-edit.jpg")
        with open(foreign, "w") as f:
            f.write("not photostojpg's")
        out = core.undo(outdir)
        self.assertEqual(len(out["removed"]), 2)
        self.assertTrue(os.path.exists(foreign))  # foreign file untouched
        self.assertFalse(os.path.exists(os.path.join(outdir,
                                                     core.MANIFEST_NAME)))
        # originals still in place
        self.assertTrue(os.path.exists(self.p("a.heic")))
        self.assertTrue(os.path.exists(self.p("b.heic")))

    def test_undo_leaves_tampered_copy_and_can_retry(self):
        outdir = self._converted(("a.heic",))
        dst = os.path.join(outdir, "a.jpg")
        with open(dst, "ab") as f:
            f.write(b"user edited this")
        out = core.undo(outdir)
        self.assertEqual(out["removed"], [])
        self.assertEqual(len(out["left_changed"]), 1)
        self.assertTrue(os.path.exists(dst))
        self.assertTrue(os.path.exists(os.path.join(outdir,
                                                    core.MANIFEST_NAME)))

    def test_undo_without_manifest_refuses(self):
        os.makedirs(self.p("random"), exist_ok=True)
        with self.assertRaises(FileNotFoundError):
            core.undo(self.p("random"))
        # a folder that merely has jpg files is left alone
        d = self.p("photos-out")
        os.makedirs(d)
        Image.new("RGB", (8, 8)).save(os.path.join(d, "x.jpg"))
        with self.assertRaises(FileNotFoundError):
            core.undo(d)
        self.assertTrue(os.path.exists(os.path.join(d, "x.jpg")))

    def test_damaged_manifest_deletes_nothing(self):
        outdir = self._converted(("a.heic",))
        with open(os.path.join(outdir, core.MANIFEST_NAME), "w") as f:
            f.write("garbage{{{")
        with self.assertRaises(core.ManifestError):
            core.undo(outdir)
        self.assertTrue(os.path.exists(os.path.join(outdir, "a.jpg")))

    def test_foreign_manifest_deletes_nothing(self):
        outdir = self._converted(("a.heic",))
        with open(os.path.join(outdir, core.MANIFEST_NAME), "w") as f:
            f.write(json.dumps({"other-tool": 1}) + "\n")
        with self.assertRaises(core.ManifestError):
            core.undo(outdir)
        self.assertTrue(os.path.exists(os.path.join(outdir, "a.jpg")))

    def test_truncated_last_line_tolerated(self):
        outdir = self._converted(("a.heic",))
        mpath = os.path.join(outdir, core.MANIFEST_NAME)
        with open(mpath, "a") as f:
            f.write('{"from": "/x", "to": "/y", "sha256": "')  # cut short
        out = core.undo(outdir)  # must not raise
        self.assertEqual(len(out["removed"]), 1)

    def test_manifest_entry_outside_folder_never_followed(self):
        outdir = self._converted(("a.heic",))
        outside = self.p("precious.jpg")
        Image.new("RGB", (8, 8)).save(outside)
        sha = core.sha256_of(outside)
        with open(os.path.join(outdir, core.MANIFEST_NAME), "a") as f:
            f.write(json.dumps({"from": "/tmp/x", "to": outside,
                                "sha256": sha, "size": 1}) + "\n")
        core.undo(outdir)
        self.assertTrue(os.path.exists(outside))

    def test_undo_then_folder_cleanup(self):
        outdir = self._converted(("a.heic",))
        core.undo(outdir)
        self.assertFalse(os.path.exists(outdir))  # empty folder removed


if __name__ == "__main__":
    unittest.main()
