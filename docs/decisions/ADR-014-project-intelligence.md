# ADR-014: Project Intelligence: static, evidence-backed repository understanding on Boom

- **Status:** Accepted (2026-12-04)
- **Context:** Phase 5 must let BuildSphere understand existing repositories: structure, dependencies, APIs, schema, architecture and risks. Several constraints apply:
  - no credentials vault or verified authentication exists yet;
  - no sandbox exists (ADR-011);
  - repository contents are untrusted, and may contain prompt injection, archive bombs and hostile paths;
  - findings must be traceable to source, not model opinion.

## Decision

- **Deterministic analysis is the source of truth.** Parsers and rules extract facts with evidence (path, line, extraction method, support level). No language model participates in extraction, reports or the graph. Agents may only interpret that output, and they must cite it.
- **Nothing from the repository is executed.** There is no import, build, install, test run, Dockerfile build or lifecycle script. Python is parsed with `ast.parse`, which does not run code. `setup.py` is reported as an unanalyzed executable manifest. AST tests forbid `subprocess`, `importlib`, `pickle`, `eval`/`exec`, socket and HTTP client modules in `src/project_intel`. The single exception is `urllib` in the GitHub client.
- **Import modes:**
  - **Public GitHub.**
    - Only `https://github.com/<owner>/<repo>` is accepted, and the client talks only to `https://api.github.com/repos/...` endpoints built from the validated owner and name.
    - Requests are anonymous, with a request budget, response caps and rate-limit classification.
    - The default strategy downloads the **tarball of the resolved commit**, following exactly one redirect, and only if it is HTTPS to `codeload.github.com` for the same owner, repository and commit. Any other redirect is refused before it is contacted.
    - The archive then goes through the same safe reader as uploads.
    - An `api` strategy (tree plus one blob request per file, with bounded walking when the tree is truncated) is available for small repositories.
  - **Archive upload** (`.zip`, `.tar`, `.tar.gz`) as a raw request body with its own size limit.
    - Entries are read in memory and never extracted.
    - Traversal, absolute, drive and control-character paths are rejected, and so are links and special files.
    - Per-entry, total, entry-count and compression-ratio limits are charged on bytes actually decompressed.
  - **Private repositories:** deferred. The endpoint returns `501` until a credentials vault and verified authentication exist. Tokens are never accepted in requests.
- **Snapshots are immutable and content-identified.**
  - File contents go to a tenant-scoped, content-addressed blob store under the project workspace. Writes are atomic and every read is re-hashed.
  - A snapshot's identity is the canonical hash of its manifest (path, content hash, size, status), unique per project. Re-importing identical content reuses the snapshot.
  - Changed content creates a new snapshot and never alters an old one. GitHub snapshots record the exact commit SHA.
- **Inventory rules depend only on paths and bytes**, never on `.gitignore` or attributes. VCS, virtualenv, build and dependency-cache directories are excluded. Binary, undecodable and oversized files are listed without content. Secret-bearing files (`.env`, keys, credential files) are listed by name and never stored, read or analyzed.
- **Language support is stated honestly:**
  - Python: full (AST).
  - JavaScript, TypeScript and SQL DDL: `heuristic` (regular expressions), labelled as such everywhere.
  - Everything else: inventory only, reported under `unknowns`.
- **Pipeline on Boom.** `repository_analysis@1` runs import, inventory, static analysis, dependencies, API and database extraction, architecture, risks, graph and report.
  - Each step's output is cached per (snapshot, analyzer version) in `pi_analyses.steps`, so retries, resume and duplicate imports reuse work.
  - Step outputs are artifacts.
  - Writes are fenced: run lock plus fencing token in the same transaction.
- **Knowledge store:**
  - `pi_nodes`, `pi_edges` and `pi_findings` are scoped to an analysis (and through it a snapshot, project and organization), with indexes for kind, name, path and adjacency;
  - large reports and documents are artifacts;
  - no vector database.
- **Project X-Ray contract:**
  - node and edge ids are `sha256(kind + key)` and `sha256(kind + source + target)`, so the same snapshot and analyzer version always produce identical graphs;
  - every edge carries evidence;
  - unresolved calls and imports are not drawn;
  - limits truncate by priority and are reported;
  - no layout coordinates are stored, so the data serves any future 2D or 3D client.
- **Agent integration:**
  - three read-only tools (`repository.metadata.read`) return structured analysis data, never raw file contents, so README and comment text cannot reach a model as instructions;
  - the `repository_analyst@1` agent's evidence must match exact paths or ids from tool results;
  - its output is labelled `analysis` with `verified: false`;
  - it is metered like every agent (ADR-008, ADR-013).

## Consequences

- Analysis is reproducible and auditable. Every claim links to a file and line.
- Coverage is limited to what parsers can see statically. Dynamic imports, reflection, runtime configuration, generated code and non-Python call graphs are not analyzed, and the reports say so.
- Unauthenticated GitHub access limits imports to public repositories, the tarball size limit and anonymous rate limits.
- Phase 6 (sandbox) and Phase 7 (Quality Guardian) consume snapshots and graphs. Verdicts that need execution or advisory feeds (vulnerabilities, coverage, test results) belong there.
