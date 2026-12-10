# Resource management

Boom owns persisted job status, task attempts, lease renewal and result fencing. The submit route bounds active requests to eight per API process under an admission lock and deduplicates equivalent active submissions by account and project. Each worker process grants one local inference slot. This is a single-host operating profile. Multi-process global admission and a configurable fleet-wide slot limit are still required. Use a single API process and single inference worker for the demonstrated profile.

The worker closes its Ollama HTTP stream when its task reports cancellation, deadline or lease loss. A recording transport verifies client cancellation. Server-side cancellation latency and competing-resource behavior require independent measurement.
