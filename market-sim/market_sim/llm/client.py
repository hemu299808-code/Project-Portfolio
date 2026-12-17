"""统一的大模型客户端。

所有厂商都走 OpenAI 兼容接口；厂商、模型、地址和密钥都来自配置，不写死在这里。
"""

from dataclasses import dataclass
from typing import Any

from openai import OpenAI

from market_sim.config import LLMSettings
from market_sim.llm.usage import TokenUsage


@dataclass(frozen=True)
class ChatResult:
    """一次聊天调用的结果，包含文本和 token 用量。"""

    content: str
    model: str
    usage: TokenUsage


class LLMClient:
    """OpenAI 兼容接口的最小封装。"""

    def __init__(self, settings: LLMSettings, timeout_seconds: float = 60.0):
        self.settings = settings
        self._client = OpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=timeout_seconds,
        )

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = 256,
        temperature: float | None = None,
    ) -> ChatResult:
        """发送一组消息并返回文本结果。

        temperature 默认不传，因为不同厂商对默认值和取值范围的规定不一样。
        """

        request: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        if temperature is not None:
            request["temperature"] = temperature

        response = self._client.chat.completions.create(**request)
        message = response.choices[0].message
        return ChatResult(
            content=_content_to_text(message.content),
            model=getattr(response, "model", self.settings.model),
            usage=TokenUsage.from_openai_usage(getattr(response, "usage", None)),
        )


def _content_to_text(content: Any) -> str:
    """兼容少数厂商把 content 返回为分段列表的情况。"""

    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        texts = []
        for part in content:
            if isinstance(part, dict):
                texts.append(str(part.get("text", "")))
            else:
                texts.append(str(getattr(part, "text", "")))
        return "".join(texts)
    return str(content)
