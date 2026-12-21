# Twiggy Genie

India AI Open Round 2 · AI Engineer · Build

Phase 1 establishes an authenticated Streamable HTTP connection to a temporary
diagnostic MCP tool. The food ordering features are planned in later phases.
See [the architecture and release checks](ARCHITECTURE.md).

## AI usage log

| Date (IST) | Tool | Assistance |
| --- | --- | --- |
| 21 Dec 2026 | ChatGPT | Reviewed the brief and dataset, compared architecture choices and prepared the design with the participant. |
| 21 Dec 2026 | Codex | Reviewed the Phase 1 scope, prepared repository exclusions and checked the development environment. |
| 21 Dec 2026 | Codex | Implemented the FastAPI and MCP transport, temporary authentication and configuration. Used MCP Inspector CLI against a local Uvicorn process to check discovery, both schemas, execution and credential rejection. |
| 21 Dec 2026 | Codex | Wrote Pytest checks for startup, authentication, routing, origin rules and the official Python SDK client contract. Ran all 16 cases locally. |
| 21 Dec 2026 | Codex | Prepared a non-root Docker image and GitHub Actions checks for dependency compatibility, tests and a running container. |
| 21 Dec 2026 | Codex | Diagnosed a connection reset on the first Docker health probe and added bounded startup retries. |
| 21 Dec 2026 | Codex | Reproduced acceptance of blank and repeated Origin headers with valid credentials, added a check before the SDK and reran the regression tests. |
