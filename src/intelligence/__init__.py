"""
BuildSphere Intelligence (roadmap Phase 2): turns a raw project idea into
structured, validated, versioned, traceable engineering artifacts and a
machine-readable project specification for Boom Engine.

Layout:
  contracts/   versioned public schemas (the Intelligence -> Boom contract)
  engine.py    structured LLM generation with validation and bounded repair
  prompts.py   prompt construction with a data/instruction boundary
  ambiguity.py deterministic clarification rules
  srs.py       SRS assembly and Markdown rendering
  mermaid.py   diagrams derived from architecture specs
  validation.py specification readiness validation
  models.py / repository.py   persistence
  service.py   business logic
  api.py       HTTP routes (/v1/projects/{project_id}/intelligence)
"""
