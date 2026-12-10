# Photos to JPG

**iPhone photos, free at last.** Photos to JPG turns the `.heic` photos your
iPhone makes into ordinary `.jpg` copies that open everywhere - in
forms, emails, print shops, photobook apps, and old programs.

Free, open source, and it works only on your own computer. Nothing is
ever uploaded anywhere.

## What it does

1. You pick a folder (the one where your iPhone photos landed).
2. Photos to JPG finds every `.heic` / `.heif` photo inside, including
   subfolders.
3. It makes a JPG copy of each one in a new folder called
   **"JPG copies"** inside the folder you picked, keeping your
   subfolder layout, each photo's original date, and its camera info.
4. Your originals are **never** changed, moved or deleted. Photos to JPG only
   reads them.

Changed your mind? **Undo** removes the copies Photos to JPG made - and only
those. It checks each copy against its recorded fingerprint first, so a
JPG you edited is left alone, and files that were never Photos to JPG's are
never touched.

## Get it (Windows)

This software is provided 'as is', without warranty, to the extent permitted by applicable law. See the included LICENSE for the disclaimer of warranty and limitation of liability. This notice does not limit any rights that cannot be waived under applicable law.

1. Download `PhotosToJPG-windows.zip` from the latest release.
2. Unzip it anywhere.
3. Double-click `PhotosToJPG.exe`. A small window opens in your browser -
   that window *is* the app, running only on your computer.

No install, no account, no internet needed.

Source code: the complete corresponding source of the exact build - this
repository at the release tag plus the checksum-verified source of every
library inside the exe - sits next to the Windows zip on the same release
page as `PhotosToJPG-source-<version>.zip`, as the GPL requires.

## Safety rules, plainly

- Originals are only ever read, never written.
- Existing files are never overwritten; a name clash gets " (2)" added.
- Every copy Photos to JPG makes is listed in a small manifest file as it is
  made, so even a power cut mid-run leaves a clean record. Undo follows
  that list and verifies each file before removing it.
- OneDrive and Dropbox folders are skipped unless you tick the box.
- Shortcuts/links are skipped.
- Running it again later only converts the new photos; ones that
  already have a copy are skipped.

## Limits (the honest list)

- **Windows SmartScreen may warn** on first run because the app is not
  signed (signing certificates cost money; Photos to JPG is free). Check the
  SHA256 checksum in the zip against the release page if you want to be
  sure the file is the one built here.
- Live Photos keep their still image; the little video part is not
  copied. Videos (`.mov`) are not touched at all.
- HDR photos are converted to ordinary JPG brightness; very new iPhone
  HDR shots can look a little flatter than on the phone screen.
- A big batch (thousands of photos) takes a while - roughly a few
  photos per second. The progress bar shows where it is, and Stop
  leaves everything already made in a clean, undoable state.
- JPEG copies are made at high quality (92). That is plenty for
  printing and sharing, but a JPG is never as small as the HEIC it came
  from - expect the copies to take more disk space.
- The copies keep each photo's EXIF details (date, camera). Whatever
  the HEIC didn't carry can't be kept.

## For the curious

- Written in Python with Pillow and pillow-heif.
- The app window is a tiny local web page served on 127.0.0.1 with a
  fresh random key each start; without the key every page answers 403,
  so no other program or tab can drive it.
- Command line: `python run.py scan <folder>`, `convert <folder>`,
  `undo --output <dir>`, or just `python run.py` for the window.
- Tests: `python -m unittest discover -s tests -v` (Windows and Ubuntu
  in CI), plus a smoke test that exercises the real exe.

## License

GPL-3.0-or-later (see `LICENSE`). The Windows build bundles codec
libraries (LGPL v3 and GPL v2+) that make GPL v3 the one version every
part accepts - see `THIRD-PARTY.md` for the exact versions and licenses.
Each release attaches the complete corresponding source of the exact
build as `PhotosToJPG-source-<version>.zip`; the URLs and SHA-256 sums
behind it are in `sources.txt`.
