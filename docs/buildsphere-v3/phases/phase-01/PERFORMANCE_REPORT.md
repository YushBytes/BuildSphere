# Performance report

Two initial local inference calls on the pinned model took 25.515 s and 5.547 s including the post-generation digest check. Ollama reported 3.2 GB loaded, 38% CPU / 62% GPU and 4096 context. Peak system memory, native acceleration API, VRAM allocation, first-token time, multiprocess resource contention, and measured graphical frame times are open. The source graph caps response and visual sizes and stays interactive independently of the worker.

The final model-backed browser job captured 15.546 s generation. The accepted corpus calls measured a median of 3.81 s. These counts exclude scope-denied requests. The measured responsive layout check found no horizontal overflow at 390 px.


## Quality correction

The 14 pinned Qwen calls took 3.734–16.266 s with median 4.399 s at 4,096 context and the existing output cap. Seven literal lookups bypassed the provider. This is an observed latency distribution for the controlled corpus. Ollama reported 3.2 GB loaded and mixed CPU/GPU execution. Device allocator peaks and representative rendering workloads remain unmeasured.

Server cancellation took 5.290 s from the persisted cancellation request to terminal completion. The browser observed 6.025 s in the same run. The cancelled task had no persisted result. Edge measured 14 ms from the start of the automated citation action to confirmed focus, and 16.7 ms median between 15 animation-frame callbacks during the local job. These are single-run observations rather than latency guarantees. The laptop has a Ryzen 5 5600H, approximately 16 GB RAM and a Radeon RX 5500M with 4 GB reported adapter memory. [Browser and cancellation receipt](correction-browser-verification.json).
