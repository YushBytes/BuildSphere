# Security verification

The existing authenticated API proxy, project membership, immutable snapshot, secret filters and citation checks remain authoritative. The desktop renderer accepts no scripts, HTML, URLs, materials or shaders from project input. Labels are plain text. Only valid node IDs can be selected in the scene. Stable scopes cover cached query state and authorization is enforced server-side. Controlled malformed scene tests verify rejection before rendering.
