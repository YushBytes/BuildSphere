# Architecture decisions

Use the snapshot UUID as the version key and the manifest hash as its content fingerprint. Reuse the graph rows as the semantic index. An explanation uses a completed analysis explicitly scoped to the requested version. Boom task records hold the explanation and its evidence provenance.

Keep the current organization authorization checks under an account-scoped view. The context exposes the authenticated account and project, and requires membership on each request. Existing shared projects retain shared access. Sole ownership and transfers need explicit migration rules.

The explain workflow uses a dedicated Ollama adapter. Legacy providers still serve their existing workflows. One approved installed manifest is pinned to prevent a mutable tag silently selecting alternate weights. Current UI uses a small interactive topology on the existing design tokens.
