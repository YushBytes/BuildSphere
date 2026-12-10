# Security verification

Existing project membership remains the primary authorization boundary. Additive routes constrain snapshot and analysis by project and tenant. The worker reauthorizes the initiator and rejects inactive accounts before collecting source. The read path uses content-hash verified blobs and existing redaction detectors. Questions with detected credentials are rejected. Source and model prose are treated as data, and no tool execution surface exists.

The controlled tests exercise cross-account access, wrong version, fake evidence keys, loopback redirect refusal, cancellation and schema validation. Existing secret detectors remain heuristic. Dedicated multi-process abuse testing, full private-provider verification, database retention, and a production security review remain open.
