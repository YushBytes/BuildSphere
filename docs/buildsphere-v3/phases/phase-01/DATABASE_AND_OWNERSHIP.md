# Database and ownership

Phase 1 reuses pi_snapshots, pi_files, pi_analyses, pi_nodes, pi_edges and Boom workflow/task storage. No new table or schema revision is needed for this slice. Existing snapshot and analysis uniqueness and foreign keys constrain source identity. Workflow input holds the bound version and analysis and the worker validates both again against the requesting account. Existing shared access remains in force.

The local browser harness upgrades a fresh SQLite database using Alembic. Multi-process concurrency constraints and full retention/deletion behavior for explanation records need further design. See the test report for hosted PostgreSQL verification.
