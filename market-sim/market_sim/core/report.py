"""报告模块：把内部数据结构转成前端合同 SimulationRunView 和 Markdown。

内部存储结构（SimulationRun）和前端视图结构（SimulationRunView）是分开的：
数据库需要记录全部尝试和错误，前端只能接收口径一致、能重新数出来的数据。
所以这里有一个显式的转换层，所有映射规则集中在这一个文件里。
"""

from market_sim.core.cost import format_cost_line, load_pricing
from market_sim.core.errors import EngineError

FRONTEND_STAGE_IDS = {"search_card", "detail_page", "reviews", "shipping_returns", "checkout"}

INCOME_LABELS = {"low": "低收入", "middle": "中等收入", "high": "高收入"}
PURCHASE_FOR_LABELS = {"self": "自用", "gift": "送礼", "family": "家庭使用"}
INTENT_LABELS = {"ready_to_buy": "准备购买", "comparing": "比较中", "browsing": "随便看看"}
DIMENSION_LABELS = {
    "price_sensitivity": "按价格敏感度",
    "purchase_for": "按购买目的",
    "age_band": "按年龄",
}


def _label(mapping: dict, value: str) -> str:
    if not value or value == "unknown":
        return "未知"
    return mapping.get(value, value)


def _check_stage_ids(platform) -> None:
    unknown = [stage.id for stage in platform.stages if stage.id not in FRONTEND_STAGE_IDS]
    if unknown:
        raise EngineError(f"平台环节 {'、'.join(unknown)} 不在前端支持的环节列表里，无法生成报告")


def build_run_view(
    *,
    run_id: str,
    question: str,
    product,
    platform,
    created_at_text: str,
    duration_min: float,
    planned_n: int,
    personas,
    journeys: dict,
    stats: dict,
    analysis: dict,
    usage: dict | None = None,
    is_sample_data: bool = True,
) -> dict:
    """生成严格符合 web/src/types.ts 的 SimulationRunView dict。"""

    _check_stage_ids(platform)
    valid_ids = stats.get("valid_persona_ids", [])
    persona_by_id = {persona.id: persona for persona in personas}
    valid_personas = [persona_by_id[pid] for pid in valid_ids if pid in persona_by_id]

    failed_count = planned_n - len(valid_ids)
    if failed_count > 0:
        run_label = f"{product.name} · {planned_n} 人模拟（{len(valid_ids)} 人有效）"
    else:
        run_label = f"{product.name} · {planned_n} 人模拟"

    summary_items = [item.strip() for item in analysis.get("one_page_summary", []) if item.strip()]
    if summary_items:
        conclusion = "".join(
            item if item.endswith(("。", "；", ";")) else item + "。" for item in summary_items[:2]
        )
        first = summary_items[0]
        conclusion_emphasis = first if len(first) <= 60 else first[:60]
    else:
        conclusion = "本次模拟没有生成有效结论"
        conclusion_emphasis = conclusion

    persona_views = [
        _build_persona_view(persona, journeys[persona.id], platform) for persona in valid_personas
    ]

    funnel = [
        {
            "stage": row["stage"],
            "entered": row["entered"],
            "left": row["left"],
            "top_reason": platform.concern_topics.get(row["top_reason"], row["top_reason"])
            if row["top_reason"]
            else "—",
        }
        for row in stats["funnel"]
    ]

    concerns = []
    for item in stats.get("concerns", [])[:5]:
        concerns.append(
            {
                "topic": item["topic"],
                "label": platform.concern_topics.get(item["topic"], item["topic"]),
                "mentions": item["mentions"],
                "main_stage": item["main_stage"],
                "severity": item["severity"],
                "quote_zh": item["quote_zh"],
            }
        )

    recommendations = _build_recommendations(
        analysis, valid_ids, valid_personas, journeys, platform, stats
    )
    featured = _build_featured_quote_ids(analysis, valid_ids, journeys)

    return {
        "run_id": run_id,
        "run_label": run_label,
        "is_sample_data": is_sample_data,
        "question": question,
        "product": {
            "id": product.product_id,
            "name": product.name,
            "price_usd": product.search_card.price_usd,
        },
        "platform": {"id": platform.id, "label": platform.label},
        "created_at": created_at_text,
        "duration_min": round(duration_min, 1),
        "usage": usage
        or {
            "total_tokens": 0,
            "cost_cny": 0,
            "model_label": "fake-llm（未调用真实模型）",
        },
        "conclusion": conclusion,
        "conclusion_emphasis": conclusion_emphasis,
        "stages": [{"id": stage.id, "label": stage.label} for stage in platform.stages],
        "n_personas": len(valid_ids),
        "purchased": stats["purchased"],
        "avg_purchase_intent": stats["avg_purchase_intent"],
        "avg_intent_of_buyers": stats["avg_intent_of_buyers"],
        "funnel": funnel,
        "segments": _build_segment_cards(valid_personas, valid_ids, journeys, stats, platform),
        "concerns": concerns,
        "featured_quote_ids": featured,
        "personas": persona_views,
        "recommendations": recommendations,
        "compare": None,
    }


def _is_buyer(journey, platform) -> bool:
    last_stage = platform.stages[-1].id
    return bool(journey) and journey[-1].stage == last_stage and journey[-1].decision == "continue"


def _build_persona_view(persona, journey, platform) -> dict:
    buyer = _is_buyer(journey, platform)
    last = journey[-1]
    steps = []
    for result in journey:
        labels = []
        for concern in result.concerns:
            label = platform.concern_topics.get(concern.topic, concern.topic)
            if label not in labels:
                labels.append(label)
        step = {
            "stage": result.stage,
            "decision": result.decision,
            "reasoning_zh": result.reasoning,
            "concerns": labels,
        }
        if result.quote_en:
            step["quote_en"] = result.quote_en
        if result.quote_zh:
            step["quote_zh"] = result.quote_zh
        steps.append(step)
    age_band = getattr(persona, "age_band", "")
    view = {
        "id": persona.id,
        "name": persona.name,
        "age": persona.age,
        "city": persona.location,
        "income_band_label": _label(INCOME_LABELS, persona.income_band),
        "price_sensitivity": persona.price_sensitivity,
        "purchase_for_label": _label(PURCHASE_FOR_LABELS, persona.purchase_for),
        "shopping_intent_label": _label(INTENT_LABELS, persona.shopping_intent),
        "final_purchase_intent": last.purchase_intent,
        "outcome": "purchased" if buyer else "left",
        "left_at": None if buyer else last.stage,
        "journey": steps,
    }
    if age_band:
        view["age_band"] = age_band
    return view


def _build_segment_cards(valid_personas, valid_ids, journeys, stats, platform) -> list:
    """总览页固定 3 张卡片：价格敏感度、购买目的、年龄。

    stats 里保留全部 5 个维度；这里只把设计稿要的 3 组做合并分组。
    只显示 total > 0 的分组，避免出现 0/0。
    """

    buyer_ids = {
        persona.id
        for persona in valid_personas
        if _is_buyer(journeys.get(persona.id, []), platform)
    }

    def bump(counter_dict, key, persona_id):
        entry = counter_dict.setdefault(key, {"total": 0, "bought": 0})
        entry["total"] += 1
        entry["bought"] += int(persona_id in buyer_ids)

    # 价格敏感度：1-3 不敏感，4-5 敏感
    sensitivity_groups: dict = {}
    purpose_groups: dict = {}
    age_groups: dict = {}
    for persona in valid_personas:
        sensitivity = persona.price_sensitivity
        key = "不敏感（1–3 分）" if sensitivity <= 3 else "敏感（4–5 分）"
        bump(sensitivity_groups, key, persona.id)
        bump(purpose_groups, _label(PURCHASE_FOR_LABELS, persona.purchase_for), persona.id)
        age_band = getattr(persona, "age_band", "") or ""
        if age_band in {"18-24", "25-34"}:
            age_key = "18–34 岁"
        elif age_band:
            age_key = "35 岁以上"
        else:
            age_key = "年龄未知"
        bump(age_groups, age_key, persona.id)

    cards = []
    for dimension, groups in (
        ("price_sensitivity", sensitivity_groups),
        ("purchase_for", purpose_groups),
        ("age_band", age_groups),
    ):
        ordered = sorted(groups.items(), key=lambda item: -item[1]["total"])
        card_groups = [
            {"label": label, "bought": counts["bought"], "total": counts["total"]}
            for label, counts in ordered
            if counts["total"] > 0
        ]
        non_zero = [counts["total"] for counts in groups.values() if counts["total"] > 0]
        if non_zero and min(non_zero) < 3:
            note = "部分分组人数少于 3 位，只作方向参考。"
        else:
            note = "分组基于本次有效模拟买家，只作方向参考。"
        cards.append(
            {"dimension_label": DIMENSION_LABELS[dimension], "groups": card_groups, "note": note}
        )
    return cards


def _map_target_stage(target: str, platform) -> list:
    """target_stage 可能是机器 id、环节名或 label；都不匹配则为空。"""

    if not target:
        return []
    ids = {stage.id for stage in platform.stages}
    if target in ids:
        return [target]
    for stage in platform.stages:
        if target in {stage.name, stage.label}:
            return [stage.id]
    return []


def _pick_quote(persona_ids, journeys, target_stages) -> str:
    """优先目标环节的第一句非空 quote，其次任意环节的第一句。"""

    fallback = ""
    for persona_id in persona_ids:
        for result in journeys.get(persona_id, []):
            if not result.quote_zh:
                continue
            if result.stage in target_stages:
                return result.quote_zh
            if not fallback:
                fallback = result.quote_zh
    return fallback


def _build_recommendations(analysis, valid_ids, valid_personas, journeys, platform, stats) -> dict:
    valid_set = set(valid_ids)
    total = len(valid_ids)
    result = {"product": [], "ops": []}
    owner_key = {"产品": "product", "运营": "ops"}

    for action in analysis.get("top_actions", []):
        key = owner_key.get(action.get("owner"))
        if key is None:
            continue
        seen = []
        for persona_id in action.get("evidence_persona_ids", []):
            if persona_id in valid_set and persona_id not in seen:
                seen.append(persona_id)
        if not seen:
            # 没有真实证据的建议不能写进报告，宁可空着也不能编。
            continue
        target_stages = _map_target_stage(action.get("target_stage", ""), platform)
        mentions = len(seen)
        if target_stages:
            third_step = "在下一次模拟中观察目标环节流失是否下降"
        else:
            third_step = "在下一次模拟中观察相关指标是否改善"
        todo = [
            action["action"],
            f"核对 {mentions} 位相关模拟买家的原话，确认改动覆盖他们的具体顾虑",
            third_step,
        ]
        result[key].append(
            {
                "title": action["action"],
                "why": action.get("why", ""),
                "todo": todo,
                "mentions": mentions,
                "total": total,
                "stages": target_stages,
                "quote_zh": _pick_quote(seen, journeys, target_stages),
                "persona_ids": seen,
            }
        )

    for key in ("product", "ops"):
        result[key] = result[key][:5]
        for index, item in enumerate(result[key], start=1):
            item["priority"] = min(index, 3)
            # 前端字段顺序：priority 在最前面
        result[key] = [
            {
                "priority": item["priority"],
                "title": item["title"],
                "why": item["why"],
                "todo": item["todo"],
                "mentions": item["mentions"],
                "total": item["total"],
                "stages": item["stages"],
                "quote_zh": item["quote_zh"],
                "persona_ids": item["persona_ids"],
            }
            for item in result[key]
        ]
    return result


def _build_featured_quote_ids(analysis, valid_ids, journeys) -> list:
    valid_set = set(valid_ids)
    featured = []
    for persona_id in analysis.get("featured_quote_persona_ids", []):
        if persona_id in valid_set and persona_id not in featured:
            if any(result.quote_zh for result in journeys.get(persona_id, [])):
                featured.append(persona_id)
        if len(featured) >= 5:
            break
    return featured


def render_markdown(run_view, analysis, stats) -> str:
    """渲染 Markdown 报告。第三个参数 stats 是必须的：购买意愿分布和完整
    离开原因分布在内部 stats 里，前端 run_view 只保留页面需要的摘要。"""

    if (stats.get("token_usage") or {}).get("mode", "fake") == "real":
        disclaimer = (
            "> ⚠️ 本报告由真实大模型驱动的模拟生成；模拟不等于真实用户调研，结论只能当假设。"
        )
    else:
        disclaimer = (
            "> ⚠️ 本报告由 fake 离线模型生成，只用于验证模拟流水线，不能当作真实用户调研结论。"
        )
    lines = [
        f"# {run_view['run_label']}",
        "",
        disclaimer,
        "",
        "## 结论",
        "",
        run_view["conclusion"],
        "",
    ]
    for item in analysis.get("one_page_summary", []):
        lines.append(f"- {item}")
    lines += ["", "## 转化漏斗", "", "| 环节 | 进入 | 离开 | 主要离开原因 |", "|---|---|---|---|"]
    stage_labels = {stage["id"]: stage["label"] for stage in run_view["stages"]}
    for row in run_view["funnel"]:
        label = stage_labels.get(row["stage"], row["stage"])
        lines.append(f"| {label} | {row['entered']} | {row['left']} | {row['top_reason']} |")

    lines += ["", "## 离开原因分布", ""]
    if stats.get("leave_reasons"):
        for item in stats["leave_reasons"]:
            lines.append(f"- {item['topic']}：{item['count']} 人")
    else:
        lines.append("- 本次模拟没有人中途离开")

    lines += ["", "## 购买意愿分布", ""]
    for bucket in stats.get("purchase_intent_distribution", []):
        lines.append(f"- {bucket['range']}：{bucket['count']} 人")

    lines += ["", "## 人群对比", ""]
    for card in run_view["segments"]:
        lines.append(f"### {card['dimension_label']}")
        for group in card["groups"]:
            lines.append(f"- {group['label']}：{group['bought']}/{group['total']} 人下单")
        lines.append(f"  {card['note']}")
        lines.append("")

    lines += ["## 主要顾虑", ""]
    if run_view["concerns"]:
        for concern in run_view["concerns"]:
            stage_label = stage_labels.get(concern["main_stage"], concern["main_stage"])
            lines.append(
                f"- **{concern['label']}**：{concern['mentions']} 人提到"
                f"（严重度 {concern['severity']}，主要出现在 {stage_label}）"
            )
            if concern["quote_zh"]:
                lines.append(f"  > {concern['quote_zh']}")
    else:
        lines.append("- 本次模拟没有记录到顾虑")

    for title, key in (("产品建议", "product"), ("运营建议", "ops")):
        lines += ["", f"## {title}", ""]
        items = run_view["recommendations"][key]
        if items:
            for item in items:
                lines.append(f"### P{item['priority']} {item['title']}")
                lines.append(f"- 为什么：{item['why']}")
                lines.append(f"- 证据：{item['mentions']}/{item['total']} 位模拟买家")
                if item["quote_zh"]:
                    lines.append(f"- 原话：{item['quote_zh']}")
                lines.append("- 怎么做：")
                for step in item["todo"]:
                    lines.append(f"  1. {step}")
        else:
            lines.append("- 本次分析没有有足够证据的建议")

    lines += ["", "## 代表性原声", ""]
    personas_by_id = {persona["id"]: persona for persona in run_view["personas"]}
    for persona_id in run_view["featured_quote_ids"]:
        persona = personas_by_id.get(persona_id)
        if persona is None:
            continue
        quote = next(
            (step.get("quote_zh") for step in persona["journey"] if step.get("quote_zh")), ""
        )
        if quote:
            lines.append(f"- {persona['name']}（{persona_id}）：{quote}")

    lines += ["", "## 方法与局限", ""]
    if (stats.get("token_usage") or {}).get("mode", "fake") == "real":
        token_usage = stats["token_usage"]
        model_label = run_view.get("usage", {}).get("model_label", "真实模型")
        model_name = model_label.split("（")[0]
        total = token_usage.get("total", {})
        cost_line = format_cost_line(
            model_name,
            total.get("input_tokens"),
            total.get("output_tokens"),
            pricing=load_pricing(),
        )
        lines.append(f"- 本次模拟调用真实大模型；有效 {run_view['n_personas']} 人。")
        lines.append(f"- 成本与模型：{cost_line}")
    else:
        lines.append(
            f"- 本次模拟使用 fake 离线模型，未调用真实大模型；有效 {run_view['n_personas']} 人。"
        )
        total = (stats.get("token_usage") or {}).get("total", {})
        lines.append(
            f"- token 用量：输入 {total.get('input_tokens', 0)} / "
            f"输出 {total.get('output_tokens', 0)}"
            "（fake 模型不产生费用，数字仅用于验证记账结构）"
        )
    lines.append(
        f"- 下单 {run_view['purchased']} 人，平均购买意愿 {run_view['avg_purchase_intent']}。"
    )
    for caveat in analysis.get("caveats", []):
        lines.append(f"- 保留意见：{caveat}")
    lines.append("")
    return "\n".join(lines)
