"""要求模型输出 JSON 的调用封装。

大模型经常会在 JSON 外面包一层解释文字或代码围栏，字段也可能不符合要求。
这个模块做三件事：提取 JSON、pydantic 校验、失败时把问题反馈给模型重试。

关键设计：chat_json 不修改调用方传入的 messages。纠错过程发生在内部复制的
临时对话里，这样格式错误和纠错提示不会污染买家后续环节的角色扮演记忆。
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from market_sim.core.errors import EngineError


@dataclass(frozen=True)
class JsonChatResult:
    """一次 JSON 调用的最终结果。"""

    value: Any  # pydantic 校验后的对象
    content: str  # 最后一次合法输出的原文（去掉围栏后）
    attempts: int  # 实际调用了几次模型


def _strip_code_fence(text: str) -> str:
    """去掉 ```json ... ``` 代码围栏；只去首尾空白和围栏，不执行任何代码。"""

    stripped = text.strip()
    if stripped.startswith("```"):
        first_newline = stripped.find("\n")
        if first_newline != -1:
            body = stripped[first_newline + 1 :]
            if body.rstrip().endswith("```"):
                body = body.rstrip()[: -len("```")]
            return body.strip()
    return stripped


def extract_json(text: str) -> Any:
    """从模型输出里提取第一个 JSON 值。

    允许首尾空白和代码围栏，但除此之外还有多余文字就算失败：
    因为我们要求模型「只输出 JSON」，容忍闲聊会让格式问题被悄悄掩盖。
    """

    candidate = _strip_code_fence(text)
    decoder = json.JSONDecoder()
    value, end = decoder.raw_decode(candidate)
    if candidate[end:].strip():
        raise ValueError("JSON 后面还有多余文字")
    return value


def chat_json(
    client,
    messages: list[dict],
    schema: type[BaseModel],
    *,
    max_retries: int = 2,
    validate: Callable[[Any], None] | None = None,
    max_tokens: int | None = 1024,
) -> JsonChatResult:
    """调用 client.chat，提取 JSON 并用 pydantic 校验，失败时反馈重试。

    max_retries=2 表示第一次失败后最多再试 2 次，总共最多 3 次。
    validate 是可选回调，检查 pydantic 表达不了的上下文规则（例如
    「stage 必须等于当前环节」）；它抛 ValueError 也算一次校验失败。
    """

    # 复制一份临时对话：格式错误的回复和纠错提示只活在这里，
    # 不会污染调用方用来扮演买家的那段多轮记忆。
    conversation = [dict(message) for message in messages]
    total_attempts = max_retries + 1
    last_category = "未知错误"

    for attempt in range(1, total_attempts + 1):
        result = client.chat(conversation, max_tokens=max_tokens)
        raw = result.content
        failure_category = ""
        try:
            data = extract_json(raw)
            value = schema.model_validate(data)
            if validate is not None:
                validate(value)
            return JsonChatResult(value=value, content=raw.strip(), attempts=attempt)
        except json.JSONDecodeError:
            failure_category = "输出不是合法 JSON"
        except ValidationError:
            failure_category = "JSON 字段不符合要求"
        except ValueError as exc:
            # 多余文字或 validate 回调的上下文校验失败。validate 的中文原因
            # 可以反馈给模型帮助它修正，但最终对外的错误只说类别。
            failure_category = str(exc) if str(exc) else "输出不满足上下文规则"

        last_category = failure_category
        if attempt < total_attempts:
            conversation.append({"role": "assistant", "content": raw})
            conversation.append(
                {
                    "role": "user",
                    "content": (
                        f"你刚才的输出不符合要求：{failure_category}。"
                        "请只输出修正后的 JSON，不要输出任何其他文字。"
                    ),
                }
            )

    raise EngineError(f"模型输出连续 {total_attempts} 次不符合要求：{last_category}")
