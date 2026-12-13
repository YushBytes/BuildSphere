# Code Explorer architecture

The source-centered workspace composes immutable inventory/CAS reads, stored parser declarations, existing bounded graph exploration and the existing source explanation workflow. It introduces no alternate parser, language server, model server or hosted search system. API projections remain scoped to project, snapshot and analysis; the browser rejects an unavailable explicit analysis rather than selecting another revision.

CodeMirror remains read-only. File tabs, history, range selection, outline, directed references, search and source study share one source identity. Tools remain distinct: Understand Source summarizes, Learn supplies project topics, X-Ray explores graph relationships, and Code Explorer reads exact source with contextual intelligence. The permanent [frontend standard](../../FRONTEND_QUALITY_STANDARD.md) applies; visual acceptance belongs to the owner.
