"""
The Boom orchestration engine.

Turns a user's business intent into a durable, observable execution run by
chaining the existing AI/ML sub-service (intent parser, Figma classifier,
code generator) through discrete, retryable, persisted stages.

Phase 2 wires exactly four stages — intent, figma, generate, validate(stub)
— and explicitly does NOT provision real services, run a real build
sandbox, self-heal, or deploy anything. See docs/architecture/boom-engine.md for the full
architecture and known limitations.
"""
