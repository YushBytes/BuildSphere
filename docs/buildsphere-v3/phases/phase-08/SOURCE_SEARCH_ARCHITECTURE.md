# Source search architecture

Four deterministic modes reuse current storage: path substring, stored symbol substring, literal source lines and relevant-file discovery. Discovery ranks actual paths/declaration names using bounded concept expansion and terms from the question; it is not embeddings, semantic execution tracing or proof that a feature exists. No AI runs for ordinary search.

Search can filter directory, language, category, case and exact current file. Literal scanning verifies source first and reads at most 40 files/2 MiB per cooperative one-second batch, with at most 100 matches. Cursor resumes within a file without dropping subsequent matching lines. Partial batches and missing matches remain explicit. Symbol retrieval verifies readable files before exposing results. Case-sensitive metadata search uses database substring operations rather than SQLite case-insensitive LIKE.

Existing immutable inventory/graph indexes are reused. No separate materialized text index or full incremental parser was introduced. Larger incremental evolution remains Phase 14 scope; do not describe this bounded scan as an unrestricted repository index.
