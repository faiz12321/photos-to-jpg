"""Photos to JPG command line.

  python run.py                 (opens the window - the normal way)
  python run.py scan <folder> [folder...] [--include-cloud]
  python run.py convert <folder> [folder...] [--include-cloud]
  python run.py undo --output <dir>
  python run.py ui [--no-browser] [--port N]
"""

import argparse
import sys

from . import core


def _scan_or_message(args):
    """Run the scan; a bad folder is a message, not a crash."""
    try:
        return core.scan(args.folders, include_cloud=args.include_cloud)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return None


def _print_scan(res: core.ScanResult):
    print(f"Found {len(res.files)} HEIC photos "
          f"({res.total_bytes / 1e6:.0f} MB).")
    if res.cloud_skipped:
        print(f"Skipped {res.cloud_skipped} cloud-synced folders "
              "(use --include-cloud if you really want those).")
    if res.links_skipped:
        print(f"Skipped {res.links_skipped} links/shortcuts.")
    if res.files:
        print("JPG copies would go to:")
        for d in res.output_dirs:
            print(f"  {d}")


def _cmd_scan(args) -> int:
    res = _scan_or_message(args)
    if res is None:
        return 2
    _print_scan(res)
    if not res.files:
        print("No HEIC photos found there.")
    return 0


def _cmd_convert(args) -> int:
    res = _scan_or_message(args)
    if res is None:
        return 2
    if not res.files:
        print("No HEIC photos found there. Nothing to do.")
        return 0
    last = [0]

    def progress(done, total, current):
        if total and done * 20 // total != last[0]:
            last[0] = done * 20 // total
            print(f"  {done}/{total}...", flush=True)

    out = core.convert(res, progress=progress)
    print(f"Converted {len(out['converted'])} of {out['total']} photos.")
    if out["already_done"]:
        print(f"{len(out['already_done'])} already had copies from an "
              "earlier run (skipped).")
    for d in out["output_dirs"]:
        print(f"  JPG copies are in {d}")
    if out["cancelled"]:
        print("Stopped early. The copies already made are fine to keep "
              "or undo.")
    if out["failed"]:
        print(f"Could not convert {len(out['failed'])} files (left alone):")
        for f in out["failed"]:
            print(f"  - {f['path']} ({f['error']})")
    print("Originals were not touched. To remove the copies it made:")
    for d in out["output_dirs"]:
        print(f"  python run.py undo --output \"{d}\"")
    return 0


def _cmd_undo(args) -> int:
    try:
        out = core.undo(args.output)
    except FileNotFoundError:
        print(f"no Photos to JPG output folder found at {args.output}",
              file=sys.stderr)
        return 1
    except core.ManifestError as e:
        print(str(e), file=sys.stderr)
        return 1
    n = len(out['removed'])
    print(f"Removed {n} {'copy' if n == 1 else 'copies'}.")
    if out["left_changed"]:
        print("Left alone (changed since they were made):")
        for p in out["left_changed"]:
            print(f"  - {p}")
    if out["already_missing"]:
        print(f"{len(out['already_missing'])} copies were already gone.")
    return 0


def _cmd_ui(args) -> int:
    from . import ui
    return ui.serve(port=args.port, open_browser=not args.no_browser)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="photos-to-jpg",
        description="Turn iPhone .heic photos into ordinary .jpg copies. "
                    "Originals are never touched.")
    sub = ap.add_subparsers(dest="cmd")

    def add_scan_flags(p):
        p.add_argument("--include-cloud", action="store_true",
                       help="also look in OneDrive/Dropbox folders "
                            "(off by default)")

    p_scan = sub.add_parser("scan", help="count HEIC photos "
                                         "(changes nothing)")
    p_scan.add_argument("folders", nargs="+")
    add_scan_flags(p_scan)
    p_scan.set_defaults(fn=_cmd_scan)

    p_conv = sub.add_parser("convert", help="make JPG copies of HEIC photos")
    p_conv.add_argument("folders", nargs="+")
    add_scan_flags(p_conv)
    p_conv.set_defaults(fn=_cmd_convert)

    p_undo = sub.add_parser("undo", help="remove the copies Photos to JPG made "
                                         "in an output folder")
    p_undo.add_argument("--output", required=True)
    p_undo.set_defaults(fn=_cmd_undo)

    p_ui = sub.add_parser("ui", help="open the Photos to JPG window")
    p_ui.add_argument("--no-browser", action="store_true",
                      help="do not open a browser tab, just print the link")
    p_ui.add_argument("--port", type=int, default=0,
                      help="port to listen on (0 = pick a free one)")
    p_ui.set_defaults(fn=_cmd_ui)

    args = ap.parse_args(argv)
    if not getattr(args, "fn", None):
        args = ap.parse_args(["ui"])
    return args.fn(args)
