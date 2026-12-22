"""智能体循环：理解人话 → 调工具 → 回复，最多 6 轮。

为什么限制 6 轮：小模型偶尔会陷入「永远想再调一个工具」的循环，
不限制就会一直烧 token。6 轮够完成「查商品 → 估费用 → 发起」的完整链路，
用完还在要工具就说明模型处理不了，兜底比死循环诚实。
"""

import json
import sys
import uuid
from datetime import UTC, datetime

from market_sim.agent.tools import AgentTools
from market_sim.core.errors import EngineError
from market_sim.db import append_chat_message, list_chat_messages
from market_sim.llm.prompts import load_prompt_sections, render_prompt

MAX_ROUNDS = 6
HISTORY_LIMIT = 20

# 这两个工具的返回里是商品资料——外部内容。按 ARCHITECTURE 第 9 节包
# <product_data> 标签：防商品文案里埋的指令被模型当成系统命令（提示词注入防线）。
PRODUCT_DATA_TOOLS = {"list_products", "get_product"}

FALLBACK_TEXT = "这个问题我处理不了：步骤太多了。能换个说法，或者拆开问吗？"
ERROR_TEXT = "我这边出了点问题，没能理解你的意思。请稍后再试一次。"


def build_system_prompt(tenant) -> str:
    """渲染系统提示词：公司名、人数限制、当天日期都来自配置。"""

    sections = load_prompt_sections("orchestrator_agent.md")
    return render_prompt(
        sections["系统提示词"],
        {
            "company_name": getattr(tenant, "company_name", tenant.display_name),
            "max_personas": tenant.simulation.max_personas,
            "default_personas": tenant.simulation.default_personas,
            "today": datetime.now(UTC).strftime("%Y-%m-%d"),
        },
    )


def run_agent_turn(
    tenant_id: str,
    chat_id: str,
    user_id: str,
    user_text: str,
    *,
    tenant,
    llm_client,
    tools: AgentTools,
    engine,
) -> str:
    """处理一条用户消息，返回要发回的文字。

    对话历史按 (tenant_id, chat_id) 落库——智能体的记忆全靠它。
    engine 传进来是为了让测试用内存库、生产用真库，不在这里造连接。
    """

    system = build_system_prompt(tenant)
    history = list_chat_messages(engine, tenant_id, chat_id, limit=HISTORY_LIMIT)
    messages = [{"role": "system", "content": system}]
    for row in history:
        # 历史只有用户/助手两种角色；tool 角色的中间过程不回放，
        # 因为上一轮的工具结果对新一轮没有时效性（商品库可能已经变了）。
        if row["role"] in ("user", "assistant"):
            messages.append({"role": row["role"], "content": row["content"]})
    messages.append({"role": "user", "content": user_text})

    reply = FALLBACK_TEXT
    try:
        for _round in range(MAX_ROUNDS):
            result = llm_client.chat(messages, tools=tools.schemas, max_tokens=1024)
            if not result.tool_calls:
                # 模型直接回了文字：循环结束。
                reply = result.content or ERROR_TEXT
                break
            # 模型要调工具：先把它的意图原样追加（OpenAI 协议要求
            # assistant 的 tool_calls 和 tool 结果成对出现），再逐个执行。
            messages.append(
                {
                    "role": "assistant",
                    "content": result.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": call.arguments_raw or json.dumps(call.arguments),
                            },
                        }
                        for call in result.tool_calls
                    ],
                }
            )
            for call in result.tool_calls:
                output = tools.execute(call.name, call.arguments)
                content = json.dumps(output, ensure_ascii=False)
                if call.name in PRODUCT_DATA_TOOLS:
                    content = f"<product_data>\n{content}\n</product_data>"
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": content,
                    }
                )
    except EngineError as exc:
        # 模型调用本身失败：用户得到一句人话，细节去 stderr，不泄露内部。
        print(f"智能体调用模型失败：{exc}", file=sys.stderr)
        reply = ERROR_TEXT

    # 落库：用户消息和助手回复都存。失败回复也存——下次用户能看到上下文。
    append_chat_message(
        engine,
        tenant_id,
        chat_id,
        message_id=f"u-{uuid.uuid4().hex[:20]}",
        role="user",
        user_id=user_id,
        content=user_text,
    )
    append_chat_message(
        engine,
        tenant_id,
        chat_id,
        message_id=f"a-{uuid.uuid4().hex[:20]}",
        role="assistant",
        user_id="bot",
        content=reply,
    )
    return reply
