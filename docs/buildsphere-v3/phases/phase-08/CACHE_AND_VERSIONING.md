# Cache and versioning

Compatible explanation reuse fingerprints the complete source request (including kind, level and range), source evidence/hashes, analysis/producer, model/digest, prompt and schema identity. A changed snapshot, selected range or prompt cannot reuse another answer. Compatible saved results remain useful during a genuine model outage after current source protections are checked.

Tabs, reading preferences and remembered jobs are scoped to exact source identity. Remembered jobs live in the existing query cache and clear on identity switch; source bytes and answers are not placed in local storage. Browser Back cannot reuse a range tagged for another source context. Explicit unavailable analyses and mismatched snapshot pairs are rejected. Existing read-only snapshot comparison remains available.
