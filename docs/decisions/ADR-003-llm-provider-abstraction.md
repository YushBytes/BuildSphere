# ADR-003: Provider-independent LLM layer on the Google Gen AI SDK

- **Status:** Accepted (2026-12-03)
- **Context:** The original integration used `google-generativeai`, which has reached end of support. It exposed only `generate(prompt) -> str`, with no structured output, no usage metadata and SDK-specific errors. Intelligence needs structured, validated output, and the platform must not depend on one provider.

## Decision

- Replace `google-generativeai` with **`google-genai` 3.7.0** (the supported SDK).
- `src/llm/` defines the provider-independent interface:
  - `LLMClient.complete(LLMRequest) -> LLMResponse`: system instruction, JSON schema, temperature and token limit in; text, provider, model, token usage and latency out.
  - `generate(prompt)` is kept for the original callers.
  - Normalized errors (`LLMConfigurationError`, `LLMAuthenticationError`, `LLMRequestError`, `LLMRateLimitError`, `LLMTimeoutError`, `LLMUnavailableError`, `LLMResponseError`) carry status codes only, never response bodies or prompts.
  - A bounded `RetryPolicy` retries only retryable errors.
- `GeminiProvider`:
  - timeout via `HttpOptions` (milliseconds);
  - JSON mode for schema requests;
  - empty or blocked responses are errors.
- **Native schema enforcement (`response_json_schema`) is opt-in** (`GEMINI_NATIVE_JSON_SCHEMA`). The SDK documents only partial JSON Schema support, and it has not been verified live against these schemas. By default the schema goes into the prompt. **Every response is validated locally regardless** (ADR-004, `src/intelligence/engine.py`).
- `LLM_PROVIDER` selects the adapter. Only `gemini` exists. No placeholder adapters are shipped: an adapter is added only when it is implemented and tested.

## Consequences

- Business logic and tests depend on `LLMClient`; tests use deterministic doubles, and CI never calls a provider.
- Adding OpenAI or Anthropic means one new class implementing `complete()` and one branch in `factory.py`.
- The live provider path is exercised only manually. One live call (2026-12-03, while verifying the Docker stack) returned output that passed contract validation on the first attempt. This is evidence, not a test.
