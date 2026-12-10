# Performance report

Two initial local inference calls on the pinned model took 25.515 s and 5.547 s including the post-generation digest check. Ollama reported 3.2 GB loaded, 38% CPU / 62% GPU and 4096 context. Peak system memory, native acceleration API, VRAM allocation, first-token time, multiprocess resource contention, and measured graphical frame times are open. The source graph caps response and visual sizes and stays interactive independently of the worker.

The final model-backed browser job captured 15.546 s generation. The accepted corpus calls measured a median of 3.81 s. These counts exclude scope-denied requests. The measured responsive layout check found no horizontal overflow at 390 px.
