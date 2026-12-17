from types import SimpleNamespace

import market_sim.llm.client as client_module
from market_sim.config import LLMSettings
from market_sim.llm.client import LLMClient
from market_sim.llm.usage import TokenUsage


class FakeCompletions:
    def __init__(self):
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        message = SimpleNamespace(content="你好，market-sim")
        choice = SimpleNamespace(message=message)
        usage = SimpleNamespace(prompt_tokens=12, completion_tokens=5, total_tokens=17)
        return SimpleNamespace(model=kwargs["model"], choices=[choice], usage=usage)


class FakeOpenAI:
    instances = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.completions = FakeCompletions()
        self.chat = SimpleNamespace(completions=self.completions)
        FakeOpenAI.instances.append(self)


def make_settings() -> LLMSettings:
    return LLMSettings(
        purpose="simulate",
        profile="fast",
        provider="dashscope",
        model="qwen-plus",
        base_url="https://example.com/v1",
        api_key="secret-key",
        api_key_env="DASHSCOPE_API_KEY",
    )


def test_chat_returns_content_and_usage(monkeypatch):
    monkeypatch.setattr(client_module, "OpenAI", FakeOpenAI)
    FakeOpenAI.instances.clear()

    client = LLMClient(make_settings(), timeout_seconds=12)
    result = client.chat(
        [{"role": "user", "content": "你好"}],
        max_tokens=32,
        temperature=0.3,
    )

    fake = FakeOpenAI.instances[-1]
    assert fake.kwargs == {
        "api_key": "secret-key",
        "base_url": "https://example.com/v1",
        "timeout": 12,
    }
    assert fake.completions.requests == [
        {
            "model": "qwen-plus",
            "messages": [{"role": "user", "content": "你好"}],
            "max_tokens": 32,
            "temperature": 0.3,
        }
    ]
    assert result.content == "你好，market-sim"
    assert result.usage == TokenUsage(prompt_tokens=12, completion_tokens=5, total_tokens=17)


def test_temperature_is_not_sent_when_not_provided(monkeypatch):
    monkeypatch.setattr(client_module, "OpenAI", FakeOpenAI)
    FakeOpenAI.instances.clear()

    client = LLMClient(make_settings())
    client.chat([{"role": "user", "content": "你好"}], max_tokens=32)

    request = FakeOpenAI.instances[-1].completions.requests[-1]
    assert "temperature" not in request


def test_estimate_cost_cny():
    usage = TokenUsage(prompt_tokens=1_000_000, completion_tokens=500_000, total_tokens=1_500_000)

    assert usage.estimate_cost_cny(2, 8) == 6
    assert usage.estimate_cost_cny(None, 8) is None
