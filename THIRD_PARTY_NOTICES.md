# Third-Party Notices

My-Instant 3D Quote uses and integrates third-party open-source software.

All third-party components remain subject to their respective copyright notices and license terms.

## Project License and Corresponding Source (AGPL-3.0)

My-Instant 3D Quote is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** (see `LICENSE`).

- **Remote network interaction (AGPL-3.0 Section 13):** Deployed web and administration interfaces display a persistent footer link to the license and to the exact deployed source revision (`https://github.com/EdgarMata/mymachines-3d-quote/tree/<commit-sha>` when built with `VITE_SOURCE_REVISION`, or the repository URL in unpinned development builds).
- **External binary or container redistribution (AGPL-3.0 Sections 4–6 & LGPL-2.1 Section 6):** Operating the application as a hosted service triggers Section 13 remote-interaction obligations, whereas publishing or conveying container images or binary archives externally additionally requires providing the complete Corresponding Source for covered components (exact Git revision, build scripts, OrcaSlicer 2.4.2 source, and applicable Debian/Alpine/LGPL source packages) and preserving LGPL relinking obligations where applicable.

## OrcaSlicer 2.4.2 and Embedded Native Runtime Libraries

- **Project:** OrcaSlicer
- **Version:** 2.4.2
- **Copyright:** SoftFever and OrcaSlicer contributors
- **License:** GNU Affero General Public License v3.0 (`third_party/orcaslicer/LICENSE.txt`)
- **Repository:** https://github.com/OrcaSlicer/OrcaSlicer
- **Release and corresponding source:** https://github.com/OrcaSlicer/OrcaSlicer/releases/tag/v2.4.2 · https://github.com/OrcaSlicer/OrcaSlicer/archive/refs/tags/v2.4.2.tar.gz (see `third_party/orcaslicer/SOURCE.md`)

My-Instant 3D Quote integrates OrcaSlicer through its command-line interface to estimate printing time and material consumption. The backend Docker image downloads the official upstream Linux AppImage for the target architecture, verifies its SHA-256 checksum, and extracts it without modifying the OrcaSlicer executable.

### Embedded Native Libraries Observed in the Official v2.4.2 Runtime

The extracted upstream Ubuntu 24.04 AppImage runtime (`/opt/orca/lib/orca-runtime/`) bundles the following native libraries alongside OrcaSlicer:

| Library | Observed Version / SONAME | Upstream License | Source / Reference |
| --- | --- | --- | --- |
| Expat | `2.6.1` (`libexpat.so.1.9.1`) | MIT | https://github.com/libexpat/libexpat/blob/master/expat/COPYING |
| XZ Utils (`liblzma`) | `5.4.5` (`liblzma.so.5.4.5`) | 0BSD / Public Domain | https://tukaani.org/xz/old.html |
| `libmspack` | `0.11` (`libmspack.so.0.1.0`) | **LGPL-2.1-only** | https://github.com/kyz/libmspack/blob/master/libmspack/COPYING.LIB |
| `zlib` | `1.3` (`libz.so.1.3`) | Zlib License | https://www.zlib.net/zlib_license.html |

Before any external binary redistribution of the backend image, confirm LGPL-2.1 Section 6 corresponding-source availability and dynamic library replacement compatibility for `libmspack` as well as exact upstream source correspondence for the AppImage build.

### Slicer Profiles

This project includes printer, filament, and process configuration profiles compatible with OrcaSlicer under `profiles/`. Some profiles are based on or inherit settings from OrcaSlicer system presets and have been adapted for quotation purposes. Original upstream contributions remain subject to their applicable licenses and copyright notices. MyMachines-specific profiles are intended for quotation and estimation and are not validated production profiles.

## Frontend JavaScript Dependencies

Production browser bundles are built by Vite from `frontend/package-lock.json` (66 production package entries; all permissive licenses: 57 MIT, 5 Apache-2.0, 3 ISC, 1 BSD-3-Clause).

- **Automated bundled license notices:** Vite automatically generates `/THIRD_PARTY_LICENSES.md` (`frontend/vite.config.ts`) containing the full extracted license texts and copyright notices for every JavaScript module bundled into the served assets.
- **Core shipped libraries:** React (`react`, `react-dom`, MIT), Three.js (`three`, MIT), React Three Fiber (`@react-three/fiber`, MIT), React Three Drei (`@react-three/drei`, MIT), and supporting WebGL/3D utilities (MIT, Apache-2.0, ISC, BSD-3-Clause).
- **Verified lockfile exception — `webgl-constants` 1.1.1:** Its npm `package.json` omits the `"license"` metadata field, causing lockfile scanners to report `UNKNOWN`. Inspection of the official npm release tarball (`webgl-constants-1.1.1.tgz`, `package/LICENSE`) confirms **MIT License, Copyright (c) 2019 Tim van Scherpenzeel** (constants ported from MDN WebGL specifications).

## Backend Python Dependencies

Direct application dependencies are pinned in `backend/requirements.txt`. The worker image (`backend/worker.Dockerfile`) uses only the Python standard library and installs no third-party Python packages.

| Package | Pinned / Observed Version | License |
| --- | --- | --- |
| FastAPI (`fastapi`) | `0.141.1` | MIT |
| Starlette (`starlette`) | `1.10.0` | BSD-3-Clause |
| Uvicorn (`uvicorn`) | `0.54.0` | BSD-3-Clause |
| Pydantic (`pydantic`, `pydantic-core`) | `2.14.4` / `2.50.5` | MIT |
| Python-Multipart (`python-multipart`) | `0.0.32` | Apache-2.0 |
| Trimesh (`trimesh`) | `5.1.0` | MIT |
| NumPy (`numpy`) | `2.5.3` | BSD-3-Clause |
| HTTPX2 / HTTPCore2 (`httpx2`, `httpcore2`) | `2.13.1` | BSD-3-Clause |
| AnyIO (`anyio`), Click (`click`), h11 (`h11`), IDNA (`idna`), Truststore (`truststore`), `annotated-doc`, `annotated-types`, `typing-extensions`, `typing-inspection` | Resolved transitive versions (see image SPDX) | MIT / BSD-3-Clause / PSF-2.0 |

## Container Base Runtimes and System Packages

- **Frontend runtime:** Official `nginx:1.30.8-alpine-slim` (Nginx 2-clause BSD License, Alpine Linux 3.24 packages including OpenSSL 3.5.10 under Apache-2.0, zlib 1.4 under Zlib License, and BusyBox under GPL-2.0-only).
- **Backend and worker runtimes:** Official `python:3.13-slim` (Python Software Foundation License v2, Debian 13 Trixie base packages including OpenSSL 3.5.10 under Apache-2.0, SQLite in the Public Domain, and system libraries under their respective Debian/GPL/LGPL/MIT/BSD terms; backend additionally installs Debian WebKitGTK/Mesa/OpenGL runtime dependencies required by OrcaSlicer).
- Complete per-image package inventories (SPDX-2.3) are generated during native qualification for `frontend`, `backend`, and `worker`.

MyMachines gratefully acknowledges the work of all upstream developers and contributors.
