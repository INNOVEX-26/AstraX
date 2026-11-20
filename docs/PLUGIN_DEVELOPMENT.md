# Plugin development

## Add a detector without editing the core

Install the satellite package in an environment, then create a Python package for the detector. A minimal detector implements the metadata/configuration/detect methods and returns `DetectionCandidate` records:

```python
from person1_app.plugins.contracts import DetectionCandidate, PluginMetadata

class MyDetector:
    metadata = PluginMetadata(
        name="my-lab-detector", version="0.1.0", interface_version="1.0",
        description="Candidate detector for my research data",
        capabilities=("detector",),
    )

    def validate_config(self, config):
        # Validate every supported option and reject invalid values.
        pass

    def detect(self, raster, config):
        # Return standardized candidates; do not assign AIS status or review score.
        return []
```

Register the factory in the contributor package's `pyproject.toml`:

```toml
[project.entry-points."astrax.plugins"]
my_lab_detector = "my_detector.package:MyDetector"
```

Install that package through a trusted development workflow and call `person1_app.plugins.registry.discover_plugins()`. AstraX never installs a plugin automatically. For local iteration, import and instantiate the class directly.

## Conformance

Run `run_detector_conformance(plugin, raster, config)` on representative synthetic inputs. It validates the plugin metadata and capability, configuration hook, output record type/schema, numeric ranges, and duplicate IDs. Add cases for invalid config, no detections, NoData/masked pixels, tile boundaries, geolocation, and deterministic output. Add real labelled data only when it is licensed and documented.

Satellite providers should retain source identity, acquisition time, provenance, and footprint. Preprocessors should provide CRS, pixel spacing, band labels, and a completion receipt. AIS providers must distinguish a missing/invalid coverage declaration from declared coverage and must not imply coverage guarantees radio reception. Review strategies must return contributions and reasons and must never describe a score as illegal-activity probability.

The registered `astrax-example-peak` detector is a runnable starting example, not a maritime algorithm. See `person1_satellite_app/tests/test_plugins.py` and [API_CONTRACT.md](API_CONTRACT.md).
