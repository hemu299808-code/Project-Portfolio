"""统一的大模型客户端。

所有厂商都走 OpenAI 兼容接口；厂商、模型、地址和密钥都来自配置，不写死在这里。
"""

import json
from dataclasses import dataclass, field
from typing import Any

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI

from market_sim.config import LLMSettings
from market_sim.core.errors import EngineError
from market_sim.llm.usage import TokenUsage


@dataclass(frozen=True)
class ToolCall:
    """模型要求执行的一次工具调用。

    arguments 是已解析的 dict：模型返回的是 JSON 字符串，小模型经常写出
    坏 JSON——解析失败时按空 dict 处理，原文留在 arguments_raw，
    不让一次解析失败炸掉整个智能体循环。
    """

    id: str
    name: str
    arguments: dict[str, Any]
    arguments_raw: str = ""


@dataclass(frozen=True)
class ChatResult:
    """一次聊天调用的结果，包含文本和 token 用量。"""

    content: str
    model: str
    usage: TokenUsage
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMClient:
    """OpenAI 兼容接口的最小封装。"""

    def __init__(self, settings: LLMSettings, timeout_seconds: float = 60.0):
        self.settings = settings
        self._timeout_seconds = timeout_seconds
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
        extra_body: dict[str, Any] | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResult:
        """发送一组消息并返回文本结果。

        temperature 默认不传，因为不同厂商对默认值和取值范围的规定不一样。
        extra_body 是厂商私有参数的通道（例如阿里百炼的思考模式开关），
        原样合并进请求体——client 不理解也不校验这些参数。
        tools 是 OpenAI 格式的工具描述；不传时行为和旧版本完全一致。
        """

        request: dict[str, Any] = {
            "model": self.settings.model,
            "messages": messages,
        }
        if max_tokens is not None:
            request["max_tokens"] = max_tokens
        if temperature is not None:
            request["temperature"] = temperature
        if tools:
            request["tools"] = tools
        if extra_body:
            # OpenAI SDK 的官方机制：extra_body 里的键原样合并进请求 JSON。
            # 直接塞进 kwargs 会被 SDK 以「未知参数」拒绝。
            request["extra_body"] = extra_body

        try:
            response = self._client.chat.completions.create(**request)
        except APITimeoutError as exc:
            raise EngineError(
                f"调用大模型超时（{self._timeout_seconds:g} 秒无响应）："
                "厂商服务繁忙或网络异常，请稍后重试"
            ) from exc
        except APIStatusError as exc:
            # 保留状态码和厂商报错原文（截断），一是给用户排障线索，
            # 二是 RealClient 要靠报文识别「不支持思考参数」做降级。
            # 厂商报错里不会出现我们的密钥，也不含请求体。
            detail = str(exc).replace("\n", " ")[:150]
            raise EngineError(f"大模型服务返回错误（状态码 {exc.status_code}）：{detail}") from exc
        except APIConnectionError as exc:
            raise EngineError("连不上大模型服务：请检查网络连接和 base_url 配置是否正确") from exc
        except EngineError:
            raise
        except Exception as exc:  # noqa: BLE001 —— 兜底，统一中文且不带内部细节
            raise EngineError(f"调用大模型失败：{type(exc).__name__}") from exc
        message = response.choices[0].message
        return ChatResult(
            content=_content_to_text(message.content),
            model=getattr(response, "model", self.settings.model),
            usage=TokenUsage.from_openai_usage(getattr(response, "usage", None)),
            tool_calls=_parse_tool_calls(getattr(message, "tool_calls", None)),
        )


def _parse_tool_calls(raw: Any) -> list[ToolCall]:
    """把响应里的 tool_calls 解析成 ToolCall 列表；没有就是空列表。"""

    if not raw:
        return []
    calls = []
    for item in raw:
        # SDK 对象和 dict 两种形状都兼容（不同厂商/版本有差异）。
        if isinstance(item, dict):
            call_id = str(item.get("id", ""))
            function = item.get("function") or {}
            name = str(function.get("name", ""))
            arguments_raw = str(function.get("arguments", "") or "")
        else:
            call_id = str(getattr(item, "id", "") or "")
            function = getattr(item, "function", None)
            name = str(getattr(function, "name", "") or "")
            arguments_raw = str(getattr(function, "arguments", "") or "")
        try:
            arguments = json.loads(arguments_raw) if arguments_raw.strip() else {}
            if not isinstance(arguments, dict):
                arguments = {}
        except (json.JSONDecodeError, ValueError):
            # 坏 JSON 不炸循环：按空调用处理，原文留档方便排查。
            arguments = {}
        calls.append(
            ToolCall(id=call_id, name=name, arguments=arguments, arguments_raw=arguments_raw)
        )
    return calls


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
