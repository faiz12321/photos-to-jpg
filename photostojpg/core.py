"""Photos to JPG core: turn iPhone .heic photos into ordinary .jpg copies, safely.

The promise, in plain words:
  - Your originals are never changed, moved or deleted. Photos to JPG only
    reads them.
  - The JPG copies land in a new folder called "JPG copies" inside
    each folder you pick. Existing files are never overwritten - a copy
    that would clash gets " (2)" added to its name.
  - Every copy Photos to JPG makes is written down in a manifest file as it
    is made, so Undo can remove exactly those copies later - its own
    verified files and nothing else. A copy you edited is left alone.
  - Everything happens on this computer. No uploads, no accounts.

Safety rules (same family as TwinPic and FolderEcho):
  - Scanning changes nothing and skips Photos to JPG output folders.
  - Symbolic links and Windows reparse points (junctions) are skipped.
  - Cloud-synced folders (OneDrive, Dropbox) are skipped unless you
    opt in.
  - Each JPG is written to a temporary file first and moved into place
    only when it is complete, so a crash never leaves half a photo.
  - Undo deletes only files that are listed in the manifest AND still
    match the recorded fingerprint (SHA-256). Anything else is left.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field

HEIC_EXTS = {".heic", ".heif"}
CLOUD_MARKERS = ("onedrive", "dropbox")
OUTPUT_FOLDER_NAME = "JPG copies"
MANIFEST_NAME = "photos-to-jpg-manifest.json"
MANIFEST_VERSION = 1
JPEG_QUALITY = 92
_TMP_SUFFIX = ".photostojpg-tmp"

try:
    import pillow_heif
    from PIL import Image, ImageOps

    pillow_heif.register_heif_opener()
except ImportError:  # pragma: no cover
    Image = None
    ImageOps = None


class ManifestError(RuntimeError):
    """The output folder's manifest is missing, unreadable or damaged."""


@dataclass
class HeicFile:
    path: str
    size: int
    mtime: float
    root: str  # the picked folder this file was found under


@dataclass
class ScanResult:
    files: list = field(default_factory=list)        # HeicFile
    roots: list = field(default_factory=list)        # folders that were picked
    cloud_skipped: int = 0
    links_skipped: int = 0
    output_dirs: list = field(default_factory=list)  # planned output folders

    @property
    def total_bytes(self) -> int:
        return sum(f.size for f in self.files)


def _is_cloud(path: str) -> bool:
    parts = [p.lower() for p in os.path.normpath(path).split(os.sep)]
    return any(any(seg.startswith(m) for m in CLOUD_MARKERS) for seg in parts)


def _is_link(path: str) -> bool:
    """Symbolic link or, on Windows, any reparse point (junction etc.)."""
    if os.path.islink(path):
        return True
    try:  # Windows only: FILE_ATTRIBUTE_REPARSE_POINT
        attrs = os.lstat(path).st_file_attributes  # type: ignore[attr-defined]
        return bool(attrs & 0x400)
    except (AttributeError, OSError):
        return False


def sha256_of(path: str, _chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(_chunk), b""):
            h.update(block)
    return h.hexdigest()


def check_folders(folders) -> list:
    """Folders that do not exist; the caller turns these into a message."""
    return [f for f in folders if not os.path.isdir(f)]


def scan(folders, include_cloud: bool = False) -> ScanResult:
    """Find every .heic/.heif under the picked folders. Changes nothing."""
    if not folders:
        raise ValueError("pick a folder first")
    bad = check_folders(folders)
    if bad:
        raise ValueError(f"folder not found: {bad[0]}")
    res = ScanResult(roots=[os.path.abspath(f) for f in folders])
    seen_dirs = set()
    for root in res.roots:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            real = os.path.realpath(dirpath)
            if real in seen_dirs:  # hard-link loops and overlapping roots
                dirnames[:] = []
                continue
            seen_dirs.add(real)
            keep = []
            for d in dirnames:
                full = os.path.join(dirpath, d)
                if d == OUTPUT_FOLDER_NAME or _is_link(full):
                    if _is_link(full):
                        res.links_skipped += 1
                    continue
                if not include_cloud and _is_cloud(full):
                    res.cloud_skipped += 1
                    continue
                keep.append(d)
            dirnames[:] = keep
            if not include_cloud and _is_cloud(dirpath):
                continue
            for name in filenames:
                if os.path.splitext(name)[1].lower() not in HEIC_EXTS:
                    continue
                full = os.path.join(dirpath, name)
                if _is_link(full):
                    res.links_skipped += 1
                    continue
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                res.files.append(HeicFile(full, st.st_size, st.st_mtime, root))
    res.files.sort(key=lambda f: f.path)
    res.output_dirs = sorted({planned_output_dir(f.root) for f in res.files})
    return res


def planned_output_dir(root: str) -> str:
    return os.path.join(os.path.abspath(root), OUTPUT_FOLDER_NAME)


def _unique_dest(output_dir: str, rel_base: str, taken: set) -> str:
    """A destination path that overwrites nothing (name clashes get a suffix)."""
    stem = os.path.splitext(rel_base)[0]  # rel_base arrives extension-free
    candidate = os.path.join(output_dir, stem + ".jpg")
    n = 2
    while os.path.exists(candidate) or candidate.lower() in taken:
        candidate = os.path.join(output_dir, f"{stem} ({n}).jpg")
        n += 1
    taken.add(candidate.lower())
    return candidate


def _manifest_path(output_dir: str) -> str:
    return os.path.join(output_dir, MANIFEST_NAME)


def _start_manifest(output_dir: str):
    """Create the manifest with its header line if it is not there yet.

    Unlike TwinPic's one-shot holding folders, an output folder's
    manifest is append-only across runs: converting more photos into
    the same folder later simply adds lines.
    """
    if os.path.exists(_manifest_path(output_dir)):
        return
    line = json.dumps({"photostojpg": MANIFEST_VERSION,
                       "created": time.time(),
                       "output": os.path.abspath(output_dir)})
    with open(_manifest_path(output_dir), "x") as f:
        f.write(line + "\n")


def _append_copy(output_dir: str, src: str, dst: str, sha: str, size: int):
    line = json.dumps({"from": os.path.abspath(src),
                       "to": os.path.abspath(dst),
                       "sha256": sha, "size": size})
    with open(_manifest_path(output_dir), "a") as f:
        f.write(line + "\n")


def _read_manifest(output_dir: str):
    """(header, copies) from an output folder's manifest.

    Raises FileNotFoundError when there is no manifest, ManifestError for
    anything unreadable or malformed. A cut-short last line (crash during
    an append) is ignored - the copy it described never completed.
    """
    damaged = ManifestError(
        f"The Photos to JPG manifest in {output_dir} is damaged. The converted "
        "photos are still in that folder; nothing was deleted.")
    try:
        with open(_manifest_path(output_dir)) as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        raise
    except OSError as e:
        raise ManifestError(
            f"Photos to JPG could not read the manifest in {output_dir} "
            f"({e.strerror or e}). The converted photos are still in "
            "that folder; nothing was deleted.")
    if not lines:
        raise damaged
    try:
        header = json.loads(lines[0])
    except json.JSONDecodeError:
        raise damaged
    if not isinstance(header, dict) \
            or header.get("photostojpg") != MANIFEST_VERSION:
        raise ManifestError(
            f"The file in {output_dir} does not look like a Photos to JPG "
            "manifest. Nothing was deleted.")
    copies = []
    for i, line in enumerate(lines[1:], start=2):
        try:
            cp = json.loads(line)
        except json.JSONDecodeError:
            if i == len(lines):
                break  # crash mid-append: that copy never completed
            raise damaged
        if not isinstance(cp, dict) or not isinstance(cp.get("from"), str) \
                or not isinstance(cp.get("to"), str) \
                or not isinstance(cp.get("sha256"), str):
            raise damaged
        copies.append(cp)
    return header, copies


def _decode_to_jpg(src: str, tmp: str):
    """Read one HEIC and write it as a complete JPEG at tmp.

    Raises on undecodable input; the caller treats that as a failure
    entry, never a crash. Orientation is baked into the pixels and the
    EXIF date and camera details are carried over.
    """
    with Image.open(src) as im:
        im.load()
        try:
            exif = im.getexif()
        except Exception:
            exif = None
        icc = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        kwargs = {"quality": JPEG_QUALITY}
        if exif:
            try:
                exif[0x0112] = 1  # orientation is baked into the pixels now
                kwargs["exif"] = exif.tobytes()
            except Exception:
                pass
        if icc:
            kwargs["icc_profile"] = icc
        im.save(tmp, "JPEG", **kwargs)


def convert(res: ScanResult, progress=None, cancel=None) -> dict:
    """Convert every file from a scan. Returns a plain summary dict.

    progress(done, total, current_path) is called before each file and
    once at the end. cancel, when given, is a threading.Event checked
    between files: a cancelled run simply stops; every finished copy is
    already in the manifest and can be undone.
    """
    if Image is None:  # pragma: no cover
        raise RuntimeError("Pillow and pillow-heif are required")
    files = res.files
    total = len(files)
    taken = set()
    made, failed, already = [], [], []
    out_dirs = {}
    done_before = _already_converted(res)
    for done, hf in enumerate(files):
        if cancel is not None and cancel.is_set():
            return {"converted": made, "failed": failed,
                    "already_done": already,
                    "output_dirs": sorted(set(out_dirs.values())),
                    "cancelled": True, "total": total}
        if progress is not None:
            progress(done, total, hf.path)
        output_dir = out_dirs.setdefault(hf.root, planned_output_dir(hf.root))
        prev = done_before.get(os.path.abspath(hf.path))
        if prev is not None and _copy_intact(prev):
            # this photo already has a verified copy from an earlier run
            already.append(prev["to"])
            continue
        try:
            rel = os.path.splitext(os.path.relpath(hf.path, hf.root))[0]
            dst = _unique_dest(output_dir, rel, taken)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + _TMP_SUFFIX
            try:
                _decode_to_jpg(hf.path, tmp)
                sha = sha256_of(tmp)
                size = os.stat(tmp).st_size
                os.replace(tmp, dst)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
            _start_manifest(output_dir)
            _append_copy(output_dir, hf.path, dst, sha, size)
            try:
                os.utime(dst, (time.time(), hf.mtime))  # keep the photo's date
            except OSError:
                pass  # best effort only; the copy is made and recorded
            made.append(dst)
        except Exception as e:
            failed.append({"path": hf.path, "error": str(e) or
                           type(e).__name__})
    if progress is not None:
        progress(total, total, "")
    return {"converted": made, "failed": failed, "already_done": already,
            "output_dirs": sorted(set(out_dirs.values())),
            "cancelled": False, "total": total}


def _already_converted(res: ScanResult) -> dict:
    """Source path -> manifest entry, for photos an earlier run already
    converted into the same output folder. A damaged or missing manifest
    simply means no skips."""
    known = {}
    for root in {f.root for f in res.files}:
        output_dir = planned_output_dir(root)
        try:
            _, copies = _read_manifest(output_dir)
        except (FileNotFoundError, ManifestError):
            continue
        for cp in copies:
            known.setdefault(cp["from"], cp)
    return known


def _copy_intact(cp) -> bool:
    """True when the recorded copy is still there, byte for byte."""
    try:
        return os.path.isfile(cp["to"]) \
            and sha256_of(cp["to"]) == cp["sha256"]
    except OSError:
        return False


def undo(output_dir: str) -> dict:
    """Remove the copies Photos to JPG made in an output folder - only its own.

    A copy is deleted only when it sits inside the output folder, is
    listed in the manifest, and still matches its recorded SHA-256.
    Edited copies and foreign files are left untouched. Returns a plain
    summary dict.
    """
    output_dir = os.path.abspath(output_dir)
    header, copies = _read_manifest(output_dir)  # may raise
    root_real = os.path.realpath(output_dir)
    removed, left_changed, missing = [], [], []
    remaining = []
    for cp in copies:
        dst = cp["to"]
        real_dst = os.path.realpath(dst)
        try:
            inside = os.path.commonpath([root_real, real_dst]) == root_real \
                and real_dst != root_real
        except ValueError:  # different drives on Windows
            inside = False
        if not inside:
            # a manifest line pointing outside the folder is never followed
            remaining.append(cp)
            left_changed.append(dst)
            continue
        if not os.path.isfile(dst):
            missing.append(dst)
            continue  # already gone; drop it from the manifest
        try:
            if sha256_of(dst) != cp["sha256"]:
                remaining.append(cp)
                left_changed.append(dst)
                continue
            os.remove(dst)
            removed.append(dst)
        except OSError:
            remaining.append(cp)
            left_changed.append(dst)
    if remaining:
        _rewrite_manifest(output_dir, remaining)
    else:
        os.remove(_manifest_path(output_dir))
        _remove_empty_dirs(output_dir)
    return {"removed": removed, "left_changed": left_changed,
            "already_missing": missing}


def _rewrite_manifest(output_dir: str, copies: list):
    """Replace the manifest with the copies still outstanding.
    Written atomically, so it is never half-written."""
    tmp = _manifest_path(output_dir) + ".tmp"
    with open(tmp, "w") as f:
        f.write(json.dumps({"photostojpg": MANIFEST_VERSION,
                            "created": time.time(),
                            "output": os.path.abspath(output_dir)}) + "\n")
        for cp in copies:
            f.write(json.dumps(cp) + "\n")
    os.replace(tmp, _manifest_path(output_dir))


def _remove_empty_dirs(output_dir: str):
    """Remove now-empty folders inside the output folder, then the output
    folder itself if empty. Only folders Photos to JPG made can be empty here;
    anything holding a file stays."""
    for dirpath, dirnames, filenames in os.walk(output_dir, topdown=False):
        if not os.listdir(dirpath):
            try:
                os.rmdir(dirpath)
            except OSError:
                pass
