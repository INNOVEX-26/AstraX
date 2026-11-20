# Plugin architecture

AstraX exposes Python typing protocols in `person1_app.plugins.contracts` for replaceable workstreams:

| Interface | Responsibility | Contract method |
| --- | --- | --- |
| `SatelliteProvider` | Identify/read a source product and its metadata. | `identify(source) -> SatelliteProduct` |
| `Preprocessor` | Convert a product into standardized rasters and processing metadata. | `process(product, config) -> PreprocessedRaster` |
| `DetectorPlugin` | Convert a supported raster into API-shaped candidate records. | `detect(raster, config) -> Sequence[DetectionCandidate]` |
| `AISProvider` | Provide timestamped observations, source/provenance, and coverage metadata. | `observations(query) -> AISDataset` |
| `ReviewStrategy` | Return an explainable assessment from candidate and context inputs. | `assess(candidate, context) -> ReviewAssessment` |

Each plugin exposes `PluginMetadata`: unique name, version, supported interface version (`1.0`), description, and capabilities. Each validates its configuration with `validate_config(config)`. The discovery registry loads Python entry points from `astrax.plugins`; it does not install dependencies. The detector conformance helper validates schema, ranges, and per-run ID uniqueness.

`DetectionCandidate.to_api_dict()` produces the shared API v1 fields. The backend adds AIS and review fields; detector plugins do not own these. The same standard output is described in [DETECTION_OUTPUT_SCHEMA.md](DETECTION_OUTPUT_SCHEMA.md).

The example peak detector is deliberately simple and only demonstrates the interface with synthetic rasters. It is not a maritime detector. VV/VH associations preserve all original candidates and never grant independent-corroboration points automatically.

Python plugins execute code in the AstraX process with its permissions. Entry-point discovery is not sandboxing. Do not automatically install or load untrusted code in a deployment.
