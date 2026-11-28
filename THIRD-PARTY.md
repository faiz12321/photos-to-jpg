# Third-party software in HeicPal

HeicPal is built on these open-source projects. Their license texts are
in the `licenses/` folder.

| Software | License | Used for |
|---|---|---|
| Python | PSF License (`PSF-LICENSE.txt`) | the language HeicPal is written in |
| Pillow | MIT-CMU (`PIL-LICENSE.txt`) | reading and writing images |
| pillow-heif | BSD-3-Clause (`pillow-heif-LICENSE.txt`) | the HEIC decoder bridge |

The pillow-heif Windows wheel also bundles compiled codec libraries.
That makes the **binary download** (HeicPal.exe) subject to the GNU
General Public License v2, which is why HeicPal itself is GPLv2. The
bundled libraries, per pillow-heif's own notice
(`pillow-heif-bundled-LICENSES.txt`):

| Library | License | Role |
|---|---|---|
| libheif | LGPL v3 | HEIC container decoding |
| libde265 | LGPL v3 | HEVC image decoding |
| x265 | GPL v2 | HEVC encoder (bundled by the wheel) |
| MinGW-w64 runtime | GPL-3.0-with-GCC-exception / MIT / BSD | Windows runtime |

HeicPal's own source code is licensed GPL-2.0 (see `LICENSE`). Sources
for the bundled libraries are linked in
`licenses/pillow-heif-bundled-LICENSES.txt`.
