# Package 1 Test Report

## Result

**PASS — 20 automated tests passed in the build environment.**

| Check | Result |
|---|---|
| SAFE directory recognition and missing-manifest handling | Passed |
| SAFE ZIP recognition | Passed |
| Inventory scanning and avoiding duplicate internal TIFFs | Passed |
| GeoTIFF metadata, CRS and sampled statistics | Passed |
| Percentile-stretched preview and non-destructive source handling | Passed |
| Invalid band and invalid polarization handling | Passed |
| SNAP graph operator order and parameters | Passed (XML generation/structural test only) |
| Mocked SNAP execution, log and output contract | Passed |
| CLI inventory report | Passed |
| Workspace initialization and idempotency | Passed |
| Existing user file protection | Passed |
| Asset validation and missing-asset warnings | Passed |
| Python compilation | Passed |
| Module CLI help | Passed |
| Raster inspect/preview end-to-end smoke test | Passed |
| Editable install and console entry point with build isolation disabled | Passed |

## Environment and limits

- Test runtime: Python 3.13.5 in the isolated build container.
- Target user environment: Windows and Python 3.11.9; not directly exercised from this container.
- Raster tests used synthetic GeoTIFFs with EPSG:32644 georeferencing.
- SAFE tests used minimal synthetic SAFE folders and ZIP archives with a manifest file.
- SNAP's actual `gpt` executable is not installed in this build environment. The graph was generated and structurally tested, and the subprocess boundary was tested with a mock executable. The graph has **not** yet been executed against ESA SNAP or the user's downloaded Sentinel-1 scene.
- An ordinary editable-install attempt with pip build isolation could not fetch build dependencies because network access is disabled in this container. The local editable-install check passed with `--no-build-isolation` using the installed setuptools.

## Required user-side acceptance check

On the Windows laptop, run `scripts\verify_package1.ps1`. Then identify the actual SAFE product, run SNAP preprocessing once, inspect the output GeoTIFF and confirm it covers the sea area. Preserve the SNAP log if execution fails; the exact installed SNAP version and local DEM/orbit availability can affect runtime behaviour.
