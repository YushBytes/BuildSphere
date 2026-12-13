# Source security and threat model

Threats include foreign-tenant enumeration, stale cache disclosure after withholding, raw archive bypass, source HTML execution, credential leakage and malicious instructions in comments. APIs require an actor/API key and project authorization before scoped snapshot/analysis lookup. Foreign and unknown source contexts return the same 404. Paths are normalized relative inventory paths; no arbitrary host path read is provided.

Source is read-only, hash verified, redacted/withheld using existing policy and served private/no-store. Raw repository archive content is blocked on the generic artifact endpoint because it can contain excluded credentials; ingestion's internal read remains intact. Generic source tasks expose status but not result bodies. Imported HTML renders inert code text, never HTML execution. No imported dependencies or source commands run.

Source comments are untrusted model input. Structured validation rejected the actual adversarial evaluation instead of publishing its repeated instruction. This is bounded resistance, not a universal prompt-injection guarantee. External production identity, private GitHub authorization, recovery, abuse protection and complete erasure verification remain mandatory release gates, not verified local features.
