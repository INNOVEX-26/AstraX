# Security policy

## Reporting

Please report suspected vulnerabilities privately to the repository maintainers using GitHub's private vulnerability reporting feature when enabled. Do not publish secrets, sensitive evidence, or exploit details in an issue. Include affected version/commit, impact, reproduction steps, and a safe contact method.

## Current deployment boundary

AstraX is a local research prototype. The API currently has no user authentication or authorization. CORS is configured for local Vite origins, and the default sample AIS source is synthetic. Evidence is stored outside public source directories, is addressed by generated identifiers, and is limited by a configurable upload size. These controls do not make a network-accessible instance production-ready.

Before exposing a deployment to a network, add and review authentication, authorization, TLS termination, request-body limits at the reverse proxy, rate limiting, managed secrets, backup/retention rules, and an operational evidence access policy. Third-party Python plugins execute with the application's process permissions and are not sandboxed. Do not automatically install untrusted plugins.

Never commit `.env` files, credentials, private data, SAFE archives, or large raster products.
