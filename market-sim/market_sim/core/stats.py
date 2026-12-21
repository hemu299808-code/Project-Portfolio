"""统计模块：所有数字都由纯代码计算，模型不能发明数字。

compute_stats 是纯函数：不读文件、不调用模型、不依赖当前时间。
同样的 personas + journeys 永远得到同样的结果，这是报告可信的基础。

关键概念是「有效旅程」：格式不完整、顺序错乱、topic 非法的旅程不参与
任何分母。宁可少统计几个人，也不能让坏数据混进漏斗里误导决策。
"""

import json
import math

from market_sim.schemas import Persona, StageResult

INTENT_BUCKETS = ["0-19", "20-39", "40-59", "60-79", "80-100"]
DIMENSIONS = ["age_band", "income_band", "price_sensitivity", "purchase_for", "shopping_intent"]


def round_half_up(value: float) -> int:
    """四舍五入且 .5 向上。Python 内置 round 是银行家舍入，这里不用它。"""

    return int(math.floor(value + 0.5))


def _persona_dimension(persona: Persona, dimension: str):
    """读取分层维度值。age_band 等骨架字段作为 extra 保留在 Persona 上。"""

    value = getattr(persona, dimension, None)
    if dimension == "price_sensitivity":
        return str(value) if value is not None else ""
    return value if isinstance(value, str) else ""


def validate_journey(journey: list[StageResult], stage_order: list[str], topics: set[str]) -> bool:
    """检查一条旅程是否能进入统计。规则见 B3A_SPEC 8.1。"""

    if not journey:
        return False
    if len(journey) > len(stage_order):
        return False
    for index, result in enumerate(journey):
        if result.stage != stage_order[index]:
            return False
        for concern in result.concerns:
            if concern.topic not in topics:
                return False
        if result.leave_reason_topic is not None and result.leave_reason_topic not in topics:
            return False
        if index < len(journey) - 1 and result.decision != "continue":
            return False
    last = journey[-1]
    if last.decision == "leave":
        return True
    # 最后一条是 continue：只有走完最后一个环节才算有效购买；
    # 中途 continue 之后没有后续，说明旅程不完整。
    return last.stage == stage_order[-1]


def compute_stats(personas, journeys, platform) -> dict:
    """对一批买家和旅程做纯代码统计。journeys 缺缺失或无效会被排除。"""

    stage_order = [stage.id for stage in platform.stages]
    topics = set(platform.concern_topics)
    topic_order = list(platform.concern_topics)

    valid_ids: list[str] = []
    excluded_ids: list[str] = []
    valid_journeys: dict[str, list[StageResult]] = {}
    for persona in personas:
        journey = journeys.get(persona.id)
        if journey and validate_journey(journey, stage_order, topics):
            valid_ids.append(persona.id)
            valid_journeys[persona.id] = journey
        else:
            excluded_ids.append(persona.id)

    persona_by_id = {persona.id: persona for persona in personas}

    # ---- 漏斗和离开原因 ----
    funnel = []
    leave_counter: dict[str, int] = {}
    for position, stage_id in enumerate(stage_order):
        entered = sum(1 for journey in valid_journeys.values() if len(journey) > position)
        left_here = [
            journey[-1]
            for journey in valid_journeys.values()
            if len(journey) == position + 1 and journey[-1].decision == "leave"
        ]
        reasons_counter: dict[str, int] = {}
        for result in left_here:
            topic = result.leave_reason_topic or ""
            reasons_counter[topic] = reasons_counter.get(topic, 0) + 1
            leave_counter[topic] = leave_counter.get(topic, 0) + 1
        reasons = _sorted_counts(reasons_counter, topic_order)
        funnel.append(
            {
                "stage": stage_id,
                "entered": entered,
                "left": len(left_here),
                "top_reason": reasons[0]["topic"] if reasons else "",
                "reasons": reasons,
            }
        )

    leave_reasons = _sorted_counts(leave_counter, topic_order)

    purchased = sum(
        1
        for journey in valid_journeys.values()
        if journey[-1].stage == stage_order[-1] and journey[-1].decision == "continue"
    )

    # ---- 购买意愿 ----
    final_intents = {
        persona_id: journey[-1].purchase_intent for persona_id, journey in valid_journeys.items()
    }
    buyer_intents = [
        final_intents[persona_id]
        for persona_id, journey in valid_journeys.items()
        if journey[-1].stage == stage_order[-1] and journey[-1].decision == "continue"
    ]
    avg_intent = (
        round_half_up(sum(final_intents.values()) / len(final_intents)) if final_intents else 0
    )
    avg_buyer_intent = (
        round_half_up(sum(buyer_intents) / len(buyer_intents)) if buyer_intents else 0
    )

    distribution = []
    for bucket in INTENT_BUCKETS:
        low, high = (int(part) for part in bucket.split("-"))
        count = sum(1 for score in final_intents.values() if low <= score <= high)
        distribution.append({"range": bucket, "count": count})

    # ---- 人群分组 ----
    buyer_ids = {
        persona_id
        for persona_id, journey in valid_journeys.items()
        if journey[-1].stage == stage_order[-1] and journey[-1].decision == "continue"
    }
    segments = []
    for dimension in DIMENSIONS:
        options = list(platform.persona_dimensions.get(dimension, {}))
        groups_counter: dict[str, dict[str, int]] = {
            option: {"total": 0, "bought": 0} for option in options
        }
        unknown = {"total": 0, "bought": 0}
        for persona_id in valid_ids:
            persona = persona_by_id[persona_id]
            value = _persona_dimension(persona, dimension)
            bought = persona_id in buyer_ids
            if value in groups_counter:
                groups_counter[value]["total"] += 1
                groups_counter[value]["bought"] += int(bought)
            else:
                unknown["total"] += 1
                unknown["bought"] += int(bought)
        groups = [
            {
                "value": option,
                "total": groups_counter[option]["total"],
                "bought": groups_counter[option]["bought"],
            }
            for option in options
        ]
        if unknown["total"] > 0:
            groups.append(
                {"value": "unknown", "total": unknown["total"], "bought": unknown["bought"]}
            )
        segments.append({"dimension": dimension, "groups": groups})

    # ---- 顾虑聚合 ----
    # 同一买家重复提同一 topic 只算 1 人；severity 取最高；main_stage 取最高
    # 严重度第一次出现的环节。并列时环节顺序优先于买家输入顺序，所以先把
    # 所有出现记录下来再统一挑选，而不是边遍历边覆盖。
    mentions_data: dict[str, list[str]] = {}
    occurrences: dict[str, list[tuple[int, int, int, str, str]]] = {}
    for persona_index, persona_id in enumerate(valid_ids):
        journey = valid_journeys[persona_id]
        seen_topics: set[str] = set()
        for stage_index, result in enumerate(journey):
            for concern in result.concerns:
                topic = concern.topic
                if topic not in seen_topics:
                    mentions_data.setdefault(topic, []).append(persona_id)
                    seen_topics.add(topic)
                occurrences.setdefault(topic, []).append(
                    (concern.severity, stage_index, persona_index, result.stage, result.quote_zh)
                )
    concerns = []
    for topic, persona_ids in mentions_data.items():
        events = occurrences[topic]
        max_severity = max(event[0] for event in events)
        best = min(
            (event for event in events if event[0] == max_severity),
            key=lambda event: (event[1], event[2]),
        )
        concerns.append(
            {
                "topic": topic,
                "mentions": len(persona_ids),
                "main_stage": best[3],
                "severity": max_severity,
                "quote_zh": best[4],
                "persona_ids": persona_ids,
            }
        )
    concerns.sort(
        key=lambda item: (
            -item["mentions"],
            -item["severity"],
            topic_order.index(item["topic"]) if item["topic"] in topic_order else len(topic_order),
        )
    )

    stats = {
        "funnel": funnel,
        "leave_reasons": leave_reasons,
        "purchased": purchased,
        "avg_purchase_intent": avg_intent,
        "avg_intent_of_buyers": avg_buyer_intent,
        "purchase_intent_distribution": distribution,
        "segments": segments,
        "concerns": concerns,
        "valid_persona_ids": valid_ids,
        "excluded_persona_ids": excluded_ids,
    }
    # 防御性检查：stats 要存进数据库的 JSON 字段，NaN 之类会破坏序列化。
    json.dumps(stats, allow_nan=False)
    return stats


def _sorted_counts(counter: dict[str, int], topic_order: list[str]) -> list[dict]:
    """计数列表按 count 从大到小，并列按平台分类表顺序。"""

    items = [{"topic": topic, "count": count} for topic, count in counter.items() if topic]
    items.sort(
        key=lambda item: (
            -item["count"],
            topic_order.index(item["topic"]) if item["topic"] in topic_order else len(topic_order),
        )
    )
    return items
