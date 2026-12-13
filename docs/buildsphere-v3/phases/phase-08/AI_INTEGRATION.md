# Shared AI integration

Source study reuses the existing Boom task, local explanation service, pinned loopback Qwen, concurrency/cancellation and artifact/cache path. Prompt version 11 supplies bounded verified evidence: selected source in 16-line chunks, a short actual module preface and bounded recorded neighbors. Selected ranges are paired, ordered and at most 80 lines; automatic source study uses at most 40 lines. Input retains the existing 4800-byte budget. Code output has an explicit maximum 640 tokens; the provider default remains 256.

The response schema requires 2–4 cited claims, a concept key and a cited reading action; interview adds a study question. Citation membership, source anchoring, mentioned paths/line bounds and instruction repetition are checked. Rejection returns an honest error, never a fabricated fallback explanation. These guards reduce specific errors; they do not prove all prose semantically correct. See the quality evaluation for actual rejected examples.
