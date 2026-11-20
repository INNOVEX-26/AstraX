# Contributing to AstraX

Contributions that improve one component without coupling it to the whole application are welcome. Before changing an API field, plugin contract, provenance rule, or AIS status, open an issue or pull request describing the compatibility impact.

## Development workflow

1. Create a focused branch from the current integration target.
2. Read the relevant module guide and existing tests before changing behavior.
3. Keep fixtures synthetic and label them as such.
4. Add tests for new behavior and run the commands in [docs/TESTING.md](docs/TESTING.md).
5. Update the API, plugin, setup, or limitation documentation when a contract changes.
6. Open a pull request with a concise summary, test results, and any external integrations that were not exercised.

Do not commit SAFE products, large GeoTIFFs, model weights, `node_modules`, virtual environments, `.env` files, credentials, or private user data. Check the licence and provenance of code, imagery, datasets, and checkpoints before proposing them.

New detectors should implement `DetectorPlugin` and return the shared API v1 detection fields. New AIS sources should preserve timestamp, source, provenance, and coverage metadata. See [docs/PLUGIN_DEVELOPMENT.md](docs/PLUGIN_DEVELOPMENT.md).

## Reports and security issues

Use repository issues for reproducible bugs and feature proposals. Do not place credentials, private datasets, or vulnerability details in public issues. Follow [SECURITY.md](SECURITY.md) for security reports.

By contributing, you agree that maintainers may review and discuss the proposed change. No contributor licence agreement is currently required; the project licence remains subject to repository-owner approval.
