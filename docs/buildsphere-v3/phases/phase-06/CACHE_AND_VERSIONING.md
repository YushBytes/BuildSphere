# Cache and version consistency

The cache reuses existing completed Boom jobs rather than adding a new datastore. Same-actor/project/organization recent candidates are bounded to 100 and checked against a fingerprint of version, analysis, analyzer/schema/prompt/index versions, approved model/digest, objective, question, purpose/depth/topic/step and retrieved proof identity/bytes. Fresh authorized retrieval precedes compatible reuse. Pending identical work is deduplicated.

Teaching requests may reuse compatible completed work. Ordinary source requests retain fresh-request behavior unless saved-only lookup is explicitly requested. Regenerate bypasses completed reuse; it does not duplicate identical pending work. Saved-only misses return 409 without starting a job or contacting the model. This permits useful saved content when inference is unavailable.

An explicit unavailable version is an error, not latest. Evidence/query keys include source context and line hints. Source selection resets displayed interpretations. Historical analyses are readable but visibly identified when they predate `pi-2.3`; reanalysis applies parser corrections without reacquisition. Changed-source tests verify separate results. There is no cross-version incremental knowledge graph in Phase 6.
