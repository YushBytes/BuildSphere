# Local ai provider

Ollama listens on literal loopback 127.0.0.1:11434. Only the installed qwen3.5:4b tag with manifest digest d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04 is accepted. It is checked before and after generation. Requests disable redirects and proxy environment variables. No tools, model pulls or external fallbacks are exposed. The existing LLMRequest and LLMResponse types carry schema, identity, usage and timing.

The request uses Ollama 0.40.21 with a 4096-token context, at most 256 predicted tokens, temperature zero, thinking disabled, and 30 seconds keep-alive. Payload input and response bytes are capped. The async transport is cooperatively cancelled by the Boom lease/task callback. Model output is delivered after full validation. [Generate API](https://docs.ollama.com/api/generate) · [Model inventory API](https://docs.ollama.com/api/tags)
