# Potential static impact

Selecting “Review potential impact” requests incoming bounded reachability from the selected entity. Source/target directions are retained in results and evidence. Increasing depth expands potential review candidates through stored relationships; it does not predict actual control flow, runtime failures or a guaranteed blast radius.

The interface explicitly states this uncertainty. It does not generate numerical risk scores, infer breakage from degree, or claim that shared dependencies establish direct coupling. Relationship filters limit exploration; evidence-method filters affect the displayed bounded scene without upgrading confidence.

Existing repository findings are shown only when loaded successfully. Amber glyphs indicate findings associated with a node's actual source path in the loaded finding page. Loaded/total finding counts are disclosed. These are static indicators, not verified vulnerabilities or runtime failures. A failed findings request produces an explicit unavailable message.

Unsupported or unresolved relationships remain absent. No runtime traces, test results, voice session, full evolution timeline or Phase 8 editor is introduced.

Finding associations are also exposed as text in entity labels/lists and in a selected-path details section with the actual title, severity, confidence, description and recommendation. Amber is not the only way to identify an associated finding. The association is explicitly to the source path and loaded report page, not a claim that every symbol in that file has an independently verified failure.
