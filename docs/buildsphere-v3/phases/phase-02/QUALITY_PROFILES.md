# Quality profiles

| Profile | DPR cap | Node cap | Edge cap | Differences |
| --- | ---: | ---: | ---: | --- |
| Cinematic | 2 | 200 | 400 | Rounded geometry, enhanced rim light, antialiasing |
| Balanced | 1.25 | 140 | 270 | Simplified shapes and manual camera controls |
| Compatibility | 1 | 80 | 120 | Simpler materials with immediate camera moves |

Balanced is the default. The workspace remembers manual choice. Repeated render submissions above the local threshold offer a lower quality profile; this signal is not a GPU frame-time benchmark. The list is available independently of the selected profile and is the automatic fallback for a failed renderer.
