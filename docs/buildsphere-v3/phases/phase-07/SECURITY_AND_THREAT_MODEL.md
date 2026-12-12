# Security and threat model

## Preserved boundaries

Production identity remains fail-closed. Local dev_header identity requires explicit enablement and a visible unverified-identity warning, including fullscreen. No Auth0/OAuth/passwordless provider or external abuse service is configured. All previously deferred release gates remain mandatory.

Every projection authorizes the project before resolving an exact snapshot/ready analysis pair. SQL queries bind analysis IDs and inventory snapshot IDs; a client-supplied graph node cannot select another workspace or historical analysis. Path endpoints and relationship explanation endpoints must exist in the selected scope. Group IDs are derived view identities, not source permissions. Request cache keys contain project/version/analysis/filter context.

Graph input is untrusted source data. Imported code is not executed, installed or used as model instructions. Existing source verification, secret screening, prompt instructions, structured model schema, citation-ID validation and runtime-observation guard remain in force. Relationship context is built from stored data, size-budgeted and screened for sensitive content. These controls reduce risk; they are not a universal proof against all prompt injection or hallucination.

## Resource bounds and limitations

Frontier batching, node/edge/depth budgets and cooperative elapsed-time checks prevent unlimited application traversal. They do not impose a hard database execution deadline. Graph overview aggregation avoids full-graph transfer, but database work still scales with stored graph size. Source previews remain bounded. Model generation uses the existing workflow/provider concurrency and cancellation behavior.

Security verification includes invalid kind/prefix, unknown endpoints, foreign analysis-version combinations, unauthorized projects, cross-workspace requests and incompatible explanation context. Local verification helpers and fault controls live only in ignored outputs, never product routes. No secrets, private runtime identities, databases or owner environment files are committed.
