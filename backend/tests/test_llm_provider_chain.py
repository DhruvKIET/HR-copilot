from app.services.llm import LLMProviderChain, LLMClient, LLMResult


class StubLLM(LLMClient):
    def __init__(self, result: LLMResult) -> None:
        self.result = result
        self.name = "stub"
        self.available = True
        self.calls = 0

    def generate(self, system: str, user: str, model_override: str | None = None) -> LLMResult:
        self.calls += 1
        return self.result


def test_openrouter_primary_result_does_not_call_grok():
    primary = StubLLM(LLMResult(text="primary answer", provider="openrouter:test"))
    fallback = StubLLM(LLMResult(text="grok answer", provider="grok:test"))

    result = LLMProviderChain(primary, fallback).generate("system", "question")

    assert result.text == "primary answer"
    assert fallback.calls == 0


def test_grok_is_used_when_openrouter_fails():
    primary = StubLLM(LLMResult(text="", provider="openrouter:test", error="OpenRouter unavailable"))
    fallback = StubLLM(LLMResult(text="grok answer", provider="grok:test"))

    result = LLMProviderChain(primary, fallback).generate("system", "question")

    assert result.text == "grok answer"
    assert result.provider.startswith("grok:")
    assert primary.calls == 1
    assert fallback.calls == 1
