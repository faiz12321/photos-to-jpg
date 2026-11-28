# Third-party software in Photos to JPG

Photos to JPG is built on these open-source projects. Exact versions shipped
in the Windows exe, pinned in `requirements.txt` and the release
workflow:

| Software | Version | License | Used for |
|---|---|---|---|
| Python | 3.12 | PSF License (`PSF-LICENSE.txt`) | the language and runtime |
| Pillow | 13.0.0 | MIT-CMU (`PIL-LICENSE.txt`) | reading and writing images |
| pillow-heif | 1.9.0 | BSD-3-Clause (`pillow-heif-LICENSE.txt`) | the HEIC decoder bridge |
| PyInstaller | 6.22.3 | GPL-2.0-or-later with a bootloader exception that permits frozen programs under any license (<https://pyinstaller.org/en/stable/license.html>) | packs the exe |

Pillow's Windows build links its image codecs (libjpeg-turbo, zlib,
libtiff, libwebp, openjpeg, lcms2, freetype, harfbuzz) statically; they
come under permissive BSD / zlib / MIT / IJG licenses. Pillow source:
<https://github.com/python-pillow/Pillow/tree/13.0.0>

## Codec libraries bundled by the pillow-heif Windows wheel

The pillow-heif 1.9.0 Windows wheel ships these compiled libraries,
which end up inside PhotosToJPG.exe (its own notice is
`licenses/pillow-heif-bundled-LICENSES.txt`):

| Library | Version | License | Corresponding source |
|---|---|---|---|
| libheif | 1.23.7 | LGPL v3 | <https://github.com/strukturag/libheif/tree/v1.23.7> |
| libde265 | 1.1.3 | LGPL v3 or later | <https://github.com/strukturag/libde265/tree/v1.1.3> |
| x265 | 4.3 | GPL v2 or later | <https://github.com/Multicorewareinc/x265/tree/4.3> |
| MinGW-w64 runtime (libgcc, libstdc++, libwinpthread) | bundled | GPL-3.0 with the GCC runtime exception; MIT and BSD (libwinpthread) | <https://sourceforge.net/p/mingw-w64/mingw-w64/ci/master/tree/> |

## Why Photos to JPG is GPL-3.0-or-later

x265 comes under GPL v2 or later, and libheif and libde265 under LGPL
v3. GPL v3 is the one GNU license version every component accepts for
the combined binary, so Photos to JPG itself is licensed GPL-3.0-or-later
(see `LICENSE`) and PhotosToJPG.exe is distributed under GPL v3 terms. The
GCC runtime exception covers the MinGW-w64 runtime DLLs.

## Getting the corresponding source

Photos to JPG's own source is this repository. Every release attaches the
**complete corresponding source of the exact shipped build** as
`PhotosToJPG-source-<version>.zip`, next to the Windows zip on the same
release page (GPL v3 section 6(d)). That archive contains this repository
at the release tag plus the exact source archives of the libraries above -
each downloaded from its official release location and verified against a
pinned SHA-256, all listed in `sources.txt`. The codec libraries are linked
as ordinary DLLs, not merged statically into Photos to JPG's own code, and
their license texts ship in the zip next to the exe, as their licenses
require.
