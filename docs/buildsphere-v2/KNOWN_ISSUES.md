# Known issues

The code workspace, learning progress and snapshot comparison now have desktop/mobile browser acceptance checks. Complete acceptance across all six X-Ray modes and every Copilot capability remains open. Previous reports identify external configuration dependencies for live identity, secrets and providers. Two benchmark traceability failures were previously documented and need re-evaluation using the original thresholds.

The current Copilot supports persisted private turns, verified source excerpts and response cancellation. It still needs asynchronous generation, streaming and typed action tools. Cancellation discards a late response and prevents subsequent metered retries. An in-flight provider attempt may finish. A process interruption can leave a pending turn requiring reconciliation.

The source viewer supports 120-line windows for stored UTF-8 files up to 256 KiB. Files matching the credential detector are withheld. The WebGL scene displays up to 600 nodes with instanced meshes and 4,000 candidate relationships. It offers city, network, architecture, static-flow and dependency-concentration views. Snapshot comparison currently uses a table and source previews. Runtime tracing, full risk overlays, large-repository measurements and camera transition refinement remain open. Learning progress is saved in the browser per identity and analysis.
