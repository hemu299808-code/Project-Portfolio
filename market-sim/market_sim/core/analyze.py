"""分析模块：把统计数字和买家证据交给模型解读。

统计数字由代码算好，模型的任务只是"解读"，不能发明新数字。
证据选择必须是确定的（排序规则固定、数量有上限），不能随机抽样，
否则同一批数据每次分析报告都不一样，无法复现。
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from market_sim.core.errors import EngineError
from market_sim.llm.json_client import chat_json
from market_sim.llm.prompts import dump_json, load_prompt_sections, render_prompt

MAX_PROBLEM_EVIDENCE = 30
MAX_BUYER_EVIDENCE = 10


class TopAction(BaseModel):
    model_config = ConfigDict(extra="allow")

    owner: Literal["产品", "运营"]
    action: str = Field(min_length=1)
    why: str = ""
    target_stage: str = ""
    evidence_persona_ids: list[str] = Field(default_factory=list)


class AnalysisResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    one_page_summary: list[str] = Field(min_length=1)
    top_actions: list[TopAction] = Field(default_factory=list)
    product_section: dict = Field(default_factory=dict)
    ops_section: dict = Field(default_factory=dict)
    featured_quote_persona_ids: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


def select_evidence(personas, journeys, platform, stats) -> list[dict]:
    """从有效旅程里确定性地挑选证据。

    问题证据：有 concerns 或 decision=leave 的 StageResult。leave 在前，
    其次按最高 severity 从高到低，完全并列按买家输入顺序、环节顺序。
    另附最多 10 条成功购买者在 checkout 的记录（不与问题证据重复）。
    """

    stage_order = {stage.id: index for index, stage in enumerate(platform.stages)}
    valid_ids = stats.get("valid_persona_ids", [])
    persona_index = {persona_id: index for index, persona_id in enumerate(valid_ids)}

    problem_events = []
    buyer_events = []
    for persona_id in valid_ids:
        journey = journeys.get(persona_id, [])
        for result in journey:
            concerns = [concern.model_dump(mode="json") for concern in result.concerns]
            item = {
                "persona_id": persona_id,
                "stage": result.stage,
                "decision": result.decision,
                "purchase_intent": result.purchase_intent,
                "quote_zh": result.quote_zh,
                "concerns": concerns,
                "leave_reason_topic": result.leave_reason_topic,
            }
            max_severity = max((concern.severity for concern in result.concerns), default=0)
            is_problem = bool(result.concerns) or result.decision == "leave"
            if is_problem:
                problem_events.append(
                    (
                        0 if result.decision == "leave" else 1,
                        -max_severity,
                        persona_index.get(persona_id, 0),
                        stage_order.get(result.stage, 0),
                        item,
                    )
                )
            elif result.stage == platform.stages[-1].id and result.decision == "continue":
                buyer_events.append((persona_index.get(persona_id, 0), item))

    problem_events.sort(key=lambda event: event[:4])
    buyer_events.sort(key=lambda event: event[0])

    evidence = [event[4] for event in problem_events[:MAX_PROBLEM_EVIDENCE]]
    existing = {(item["persona_id"], item["stage"]) for item in evidence}
    for _order, item in buyer_events:
        if len(evidence) >= MAX_PROBLEM_EVIDENCE + MAX_BUYER_EVIDENCE:
            break
        if (item["persona_id"], item["stage"]) not in existing:
            evidence.append(item)
    return evidence


def build_product_summary(product) -> dict:
    """分析用的商品摘要：只含公开字段，绝不包含 internal。"""

    search_card = product.search_card
    return {
        "name": product.name,
        "category": product.category,
        "search_query": product.search_query,
        "price_usd": search_card.price_usd,
        "rating": search_card.rating,
        "review_count": search_card.review_count,
    }


def analyze(product, platform, stats, evidence, llm_client) -> dict:
    """调用分析模型，返回校验后的分析结果 dict。失败属于致命失败。"""

    sections = load_prompt_sections("report_analyst.md")
    system = sections["系统提示词"]
    user_template = sections["用户消息"]
    user = render_prompt(
        user_template,
        {
            "product_summary": dump_json(build_product_summary(product)),
            "platform_name": platform.name,
            "stats_json": dump_json(stats),
            "evidence_json": dump_json(evidence),
        },
    )
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    # max_tokens 8192：思考模式的推理也吃输出预算，4096 实测太紧。
    result = chat_json(llm_client, messages, AnalysisResult, max_tokens=8192)

    valid_ids = set(stats.get("valid_persona_ids", []))
    analysis = result.value.model_dump(mode="json")
    # 模型可能引用不存在的买家；不存在的 id 一律删除，不能编进报告。
    analysis["featured_quote_persona_ids"] = [
        persona_id
        for persona_id in analysis["featured_quote_persona_ids"]
        if persona_id in valid_ids
    ]
    for action in analysis["top_actions"]:
        action["evidence_persona_ids"] = [
            persona_id for persona_id in action["evidence_persona_ids"] if persona_id in valid_ids
        ]
    if not any(item.strip() for item in analysis["one_page_summary"]):
        raise EngineError("分析结果没有有效结论")
    return analysis
