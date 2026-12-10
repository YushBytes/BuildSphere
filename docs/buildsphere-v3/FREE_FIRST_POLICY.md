# Mandatory free-first policy

This policy applies to every phase.

Prioritize:

- Open-source software.
- Local execution.
- Local language models.
- Local embeddings.
- Local speech recognition.
- Local speech generation.
- Open-source browser automation.
- Open-source graphics libraries.
- Open-source testing infrastructure.
- Local databases.
- Existing free development infrastructure within applicable usage limits.

Target zero mandatory paid API expenditure during development.

Do not introduce:

- Mandatory paid LLM APIs.
- Mandatory paid speech APIs.
- Mandatory paid embedding APIs.
- Paid browser automation services.
- Paid graphics subscriptions.
- Paid cloud infrastructure.
- Paid databases.
- Paid monitoring services.
- Trial-credit-dependent architecture.
- Mandatory proprietary services requiring payment.

Do not silently use existing API keys.

Do not trigger live Gemini, OpenAI, Anthropic or other external model calls during Phase 0.

Existing external provider integrations may be inspected and documented.

Do not delete useful provider abstractions simply because the V3 default should be local-first.

Distinguish zero mandatory paid API expenditure from hardware, electricity, storage, hosting and infrastructure costs.

Do not guarantee free public production hosting.

Verify software licenses and model licenses before recommending adoption.

Open-weight does not automatically mean unrestricted open-source licensing.

## Audit enforcement and future acceptance

No live external model request is authorized in Phase 0. Test processes disable dotenv, force disposable databases, use fakes or injected transports, and explicitly exclude `tests/test_parser.py`. The offline pytest guard forbids outbound TCP while permitting only the standard library's Windows socketpair wake-up connection. Runtime checks leave the model key empty and execution disabled. No model download, dependency upgrade, cloud provisioning or public deployment is part of Phase 0.

Future provider selection must pass an offline startup test, explicit outbound network policy, model/license pinning, bounded contexts, concurrency and cancellation checks. A paid provider can remain an optional adapter but cannot be the default requirement. Disclose hardware, electricity and storage costs. Free hosting quotas are neither guaranteed nor a production hosting plan.
