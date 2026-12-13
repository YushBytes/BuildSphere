# API and data

All new reads are under `/v1/projects/{project}/repository/snapshots/{version}/analyses/{analysis}/code`:

| GET endpoint | Contract |
| --- | --- |
| directory | Relative prefix, offset/limit, optional active-child focus; actual inventory children |
| source | Path, start/count; verified source lines, hash, total and clipping metadata |
| outline | Exact file, offset/limit; actual recorded declaration nodes |
| entity | Exact 24-hex node and path; strict current-analysis membership |
| search | query, mode, prefix/category/language/case/file, cursor/limit; bounded source evidence |

Existing shared explanation submit/job/cancel routes accept the additional code_kind and optional paired source_start/source_end. No schema migration, alternate source database or independent explanation service is added. Existing pi_files, graph, artifacts and preferences remain authoritative.
