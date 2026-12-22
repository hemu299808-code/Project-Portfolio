"""大模型 token 用量与费用估算。"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TokenUsage:
    """一次调用的 token 用量。字段名沿用 OpenAI 返回格式，便于对照。"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    @classmethod
    def from_openai_usage(cls, usage: Any) -> "TokenUsage":
        """把 OpenAI SDK 返回的 usage 对象转成简单的数据类。"""

        if usage is None:
            return cls()

        def read_int(name: str) -> int:
            if isinstance(usage, dict):
                value = usage.get(name, 0)
            else:
                value = getattr(usage, name, 0)
            return int(value or 0)

        prompt_tokens = read_int("prompt_tokens")
        completion_tokens = read_int("completion_tokens")
        total_tokens = read_int("total_tokens") or prompt_tokens + completion_tokens
        return cls(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    @property
    def input_tokens(self) -> int:
        """input/output 是业界的通俗叫法；这里做别名，免得两套叫法并存。"""
        return self.prompt_tokens

    @property
    def output_tokens(self) -> int:
        return self.completion_tokens

    def estimate_cost_cny(
        self,
        input_price_per_million: float | None,
        output_price_per_million: float | None,
    ) -> float | None:
        """按“元 / 百万 token”估算费用；缺少单价时返回 None，避免编造数字。"""

        if input_price_per_million is None or output_price_per_million is None:
            return None
        return (
            self.prompt_tokens * input_price_per_million
            + self.completion_tokens * output_price_per_million
        ) / 1_000_000
