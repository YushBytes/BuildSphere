from abc import ABC, abstractmethod


class LLMClient(ABC):
    """
    Thin abstraction over a text-generation LLM provider.

    Callers depend only on this interface, not on a specific SDK, so the
    provider can be swapped (or mocked in tests) without touching business
    logic in the intent parser, Figma classifier, or advisor.
    """

    @abstractmethod
    def generate(self, prompt: str) -> str:
        """Send a prompt and return the raw text response."""
        raise NotImplementedError
