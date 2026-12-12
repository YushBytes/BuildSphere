# Phase 5 language and framework capability matrix

| Language/document | Parser and scope | Important limits |
|---|---|---|
| Python | Python 3.12 `ast`; existing functions/classes/methods, imports, calls, selected route/ORM/migration patterns | Not a complete type checker or runtime resolver; nested/local and framework patterns outside the supported subset remain incomplete |
| JavaScript / JSX | Tree-sitter 0.27.0, JavaScript grammar 0.25.0 | Supported syntax extraction and conservative links; grammar diagnostics can affect valid JSX; CommonJS export assignment/re-exports and dynamic semantics are incomplete |
| TypeScript / TSX / MTS / CTS | Tree-sitter 0.27.0, TypeScript grammar 0.23.2 | Interfaces/enums/types plus JS constructs; no TypeScript compiler/type inference, JSONC/extends or complete package resolution |
| SQL | Existing bounded regex DDL analysis | Heuristic, not a complete SQL dialect parser or live database inspection |
| Conventional OpenAPI/Swagger JSON/YAML | PyYAML 6.0.4 safe loader with duplicate-key, alias, token, nesting and size controls | OpenAPI 3.0/3.1 or Swagger 2.0; structural validation, bounded schema summaries; no full conformance validation, API execution or reference expansion |
| HTML | Standard-library HTMLParser | Title, generator declarations and script declaration counts only; no script/asset execution, crawling or backend source recovery |
| Java, C/C++, Go, Rust, C#, PHP, Ruby, Kotlin, Swift and other detected languages | File inventory and applicable dependency manifest support | No unsupported deep symbol/type/call analysis claim |
| CSS, assets, generated files, binaries, docs, lockfiles | Classification/inventory and existing manifest handling | Not equivalent to structured code parsing; withheld/excluded reasons retained |

Framework/library detection uses actual declared manifest dependencies or observed import syntax, with file/line and method. Supported mappings include React, Next.js, Vue, Angular, Svelte/SvelteKit, Express, NestJS, FastAPI, Flask, Django, Starlette, SQLAlchemy, selected Java/Rust/Go frameworks and common test/build/database libraries. These mappings do not imply complete route or ORM extraction for every framework. Dockerfiles are declared container definitions, not successful builds. Compose/configuration paths are inventoried. ASP.NET and other unmapped conventions can remain unknown or dependency-only.

Repository files named `openapi.*` or `swagger.*` receive specification analysis; arbitrary JSON/YAML files are not guessed to be API contracts. Uploaded specifications receive the conventional immutable document name. Read coverage counts, diagnostics and unresolved-import classifications alongside entity counts. No claim of universal language understanding or complete runtime call graphs is made.
