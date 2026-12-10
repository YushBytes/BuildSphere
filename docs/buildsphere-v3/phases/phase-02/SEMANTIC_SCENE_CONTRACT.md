# Semantic scene contract

The scene contract records project, snapshot version and analysis. Nodes carry ID, label, kind, shape, district and source coordinates. Edges carry stable IDs, ordered endpoints, kind, method, provenance and optional source location. The mapper rejects absent scope, stale version/analysis, duplicates, dangling endpoints and inputs above 200 nodes or 400 edges. These bounds mirror the current semantic endpoint. The browser performs no source-path lookup outside the existing authorized evidence calls.
