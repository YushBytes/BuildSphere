# Retrieval architecture

Start at the selected source symbol. Examine up to 24 actual adjacent edges and up to 12 lexical matches over indexed graph symbol names, using the same analysis key. Deduplicate file/span pairs, exclude unreadable or sensitive source, and retain at most three excerpts. Serialize question and snippets as data within 4,800 UTF-8 bytes. No entire repository, vector store or embedding runtime is required for this flow.

Current ranking is selected symbol first, adjacency before lexical matches. Deep dependency traversal, code-body full-text search, paraphrase retrieval, reranking and version-aware cache reuse remain open. The model and prompt versions are recorded alongside the result.
