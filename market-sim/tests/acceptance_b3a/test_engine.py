"""B3a 验收测试：模拟引擎（假模型）。

按 docs/B3A_TEST_STANDARD.md 编写。不联网、不调用真实模型、不需要密钥。
本文件在合并后锁定，修改需要仓库主人批准。
"""

import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from market_sim.config import get_stage_view, load_knowledge
from market_sim.core.analyze import AnalysisResult, analyze, select_evidence
from market_sim.core.errors import EngineError
from market_sim.core.personas import generate_personas, sample_persona_skeletons
from market_sim.core.pipeline import run_simulation
from market_sim.core.report import build_run_view, render_markdown
from market_sim.core.simulate import simulate_all, simulate_persona
from market_sim.core.stats import compute_stats, round_half_up
from market_sim.db import (
    create_db_engine,
    init_db,
    load_report,
    load_run,
)
from market_sim.llm.fake import FakeLLMClient
from market_sim.llm.json_client import chat_json, extract_json
from market_sim.llm.prompts import dump_json, load_prompt_sections, render_prompt
from market_sim.schemas import Concern, Persona, StageResult

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STAGE_ORDER = ["search_card", "detail_page", "reviews", "shipping_returns", "checkout"]


@pytest.fixture(scope="module")
def knowledge():
    return load_knowledge("demo_company")


@pytest.fixture(scope="module")
def platform(knowledge):
    return knowledge.platforms["amazon_us"]


@pytest.fixture(scope="module")
def product(knowledge):
    return knowledge.products["pulppal-juicer"]


@pytest.fixture
def engine(tmp_path):
    db_engine = create_db_engine(f"sqlite:///{tmp_path}/test.db")
    init_db(db_engine)
    return db_engine


def make_persona(persona_id="P01", **overrides):
    data = {
        "id": persona_id,
        "name": f"测试买家{persona_id}",
        "age": 30,
        "location": "奥斯汀",
        "income_band": "middle",
        "price_sensitivity": 3,
        "purchase_for": "self",
        "shopping_intent": "comparing",
        "age_band": "25-34",
        "review_reading_habit": "normal",
    }
    data.update(overrides)
    return Persona.model_validate(data)


def make_stage(stage, decision="continue", intent=50, concerns=None, leave_topic=None):
    return StageResult(
        stage=stage,
        decision=decision,
        leave_reason_topic=leave_topic if decision == "leave" else None,
        reasoning="测试推理",
        concerns=concerns or [],
        purchase_intent=intent,
        quote_en="test quote",
        quote_zh="测试原话",
    )


def full_journey(final_decision="continue", intent=80):
    """一条完整走完 5 个环节的旅程。"""
    results = [make_stage(stage, intent=intent - 10) for stage in STAGE_ORDER[:-1]]
    results.append(
        make_stage("checkout", decision=final_decision, intent=intent, leave_topic="price")
    )
    return results


def leave_journey(leave_stage, leave_topic="price"):
    """在指定环节离开的合法旅程。"""
    index = STAGE_ORDER.index(leave_stage)
    results = [make_stage(stage) for stage in STAGE_ORDER[:index]]
    results.append(make_stage(leave_stage, decision="leave", leave_topic=leave_topic))
    return results


def demo_personas(platform, product, n=5, seed=42):
    return generate_personas(platform, product, n, seed, FakeLLMClient())


# ---------------------------------------------------------------------------
# 前端数据合同一致性检查（F2 TypeScript 检查的 Python 镜像）
# ---------------------------------------------------------------------------


def assert_run_view_consistent(view):
    """任何 run_view 都必须满足的一致性不变量。"""

    personas = view["personas"]
    stages = [stage["id"] for stage in view["stages"]]

    assert len(personas) == view["n_personas"]
    buyers = [p for p in personas if p["outcome"] == "purchased"]
    assert len(buyers) == view["purchased"]

    for persona in personas:
        journey = persona["journey"]
        for index, step in enumerate(journey):
            assert step["stage"] == stages[index]
        last = journey[-1]
        if persona["outcome"] == "purchased":
            assert persona["left_at"] is None
            assert len(journey) == len(stages)
            assert all(step["decision"] == "continue" for step in journey)
        else:
            assert persona["left_at"] == last["stage"]
            assert last["decision"] == "leave"
            assert all(step["decision"] == "continue" for step in journey[:-1])

    for position, row in enumerate(view["funnel"]):
        assert row["stage"] == stages[position]
        assert row["entered"] == sum(1 for p in personas if len(p["journey"]) > position)
        assert row["left"] == sum(1 for p in personas if p["left_at"] == row["stage"])

    for segment in view["segments"]:
        assert sum(group["total"] for group in segment["groups"]) == view["n_personas"]
        assert sum(group["bought"] for group in segment["groups"]) == view["purchased"]

    def mentioned_by(label):
        return len(
            {
                persona["id"]
                for persona in personas
                if any(label in step["concerns"] for step in persona["journey"])
            }
        )

    for concern in view["concerns"]:
        assert concern["mentions"] == mentioned_by(concern["label"])

    def half_up(value):
        return int(value + 0.5)

    avg = sum(p["final_purchase_intent"] for p in personas) / len(personas)
    assert view["avg_purchase_intent"] == half_up(avg)
    if buyers:
        avg_buyers = sum(p["final_purchase_intent"] for p in buyers) / len(buyers)
        assert view["avg_intent_of_buyers"] == half_up(avg_buyers)
    else:
        assert view["avg_intent_of_buyers"] == 0

    persona_ids = {p["id"] for p in personas}
    for group in ("product", "ops"):
        for recommendation in view["recommendations"][group]:
            assert len(recommendation["persona_ids"]) == recommendation["mentions"]
            assert recommendation["total"] == view["n_personas"]
            for persona_id in recommendation["persona_ids"]:
                assert persona_id in persona_ids
    for persona_id in view["featured_quote_ids"]:
        assert persona_id in persona_ids
    assert view["conclusion_emphasis"] in view["conclusion"]


# ---------------------------------------------------------------------------
# 5.1 fake client、提示词和 JSON 重试（至少 8 个）
# ---------------------------------------------------------------------------


def test_fake_works_offline_without_api_keys(monkeypatch, platform, product):
    for key in [key for key in os.environ if key.endswith("_API_KEY")]:
        monkeypatch.delenv(key, raising=False)

    def fail_connect(*args, **kwargs):
        raise OSError("测试环境禁止联网")

    import socket

    monkeypatch.setattr(socket.socket, "connect", fail_connect)
    client = FakeLLMClient()
    personas = generate_personas(platform, product, 2, 1, client)
    journey = simulate_persona(personas[0], product, platform, client)
    assert journey, "离线状态下 fake 也应该能完成模拟"


def test_fake_is_deterministic(platform, product):
    personas = demo_personas(platform, product, 2, 1)
    client1 = FakeLLMClient()
    client2 = FakeLLMClient()
    journey1 = simulate_persona(personas[0], product, platform, client1)
    journey2 = simulate_persona(personas[0], product, platform, client2)
    assert [r.model_dump() for r in journey1] == [r.model_dump() for r in journey2]


def test_fake_persona_output_is_valid_json(platform, product):
    client = FakeLLMClient()
    generate_personas(platform, product, 2, 1, client)
    # 用同样的 messages 再调一次，验证输出本身是合法 JSON
    messages = client.calls[0]
    result = client.chat(messages)
    data = json.loads(result.content)
    assert "personas" in data and len(data["personas"]) == 2


def test_fake_stage_output_is_valid_stage_result(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    client = FakeLLMClient()
    simulate_persona(personas[0], product, platform, client)
    first_call = client.calls[0]
    result = client.chat(first_call)
    StageResult.model_validate(json.loads(result.content))


def test_fake_analysis_output_is_valid(platform, product):
    personas = demo_personas(platform, product, 3, 1)
    client = FakeLLMClient()
    journeys, _ = asyncio.run(simulate_all(personas, product, platform, client, 3))
    stats = compute_stats(personas, journeys, platform)
    evidence = select_evidence(personas, journeys, platform, stats)
    analyze(product, platform, stats, evidence, client)
    last_call = client.calls[-1]
    result = client.chat(last_call)
    AnalysisResult.model_validate(json.loads(result.content))


def test_prompt_variables_and_missing_variable_error():
    sections = load_prompt_sections("shopper_simulator.md")
    with pytest.raises(EngineError, match="没有提供对应的值"):
        render_prompt(sections["系统提示词"], {})
    rendered = render_prompt("你好 {{name}}", {"name": "世界"})
    assert rendered == "你好 世界"
    assert "{{" not in rendered


def test_structured_input_serialization_is_stable():
    data = {"b": 1, "a": "中文"}
    first = dump_json(data)
    assert first == dump_json(data)
    assert "中文" in first  # ensure_ascii=False，UTF-8 可读
    assert first.index('"a"') < first.index('"b"')  # key 排序


def test_json_code_fence_compatible():
    value = extract_json('```json\n{"a": 1}\n```')
    assert value == {"a": 1}


def test_json_retry_recovers_from_bad_output():
    class TinySchema(AnalysisResult):
        pass

    good = json.dumps(
        {
            "one_page_summary": ["结论"],
            "top_actions": [],
            "product_section": {},
            "ops_section": {},
            "featured_quote_persona_ids": [],
            "caveats": [],
        },
        ensure_ascii=False,
    )
    client = FakeLLMClient(scripted=["这不是 JSON", good])
    messages = [{"role": "system", "content": "x"}, {"role": "user", "content": "y"}]
    result = chat_json(client, messages, AnalysisResult)
    assert result.attempts == 2
    assert result.value.one_page_summary == ["结论"]


def test_json_continuous_failure_raises_without_model_text():
    bad = "模型原文里的秘密内容 abc123"
    client = FakeLLMClient(scripted=[bad, bad, bad])
    messages = [{"role": "user", "content": "y"}]
    with pytest.raises(EngineError) as exc_info:
        chat_json(client, messages, AnalysisResult)
    assert "abc123" not in str(exc_info.value), "错误不能包含模型原文"
    assert len(client.calls) == 3  # 第一次 + 最多 2 次重试


def test_json_schema_validation_failure_triggers_retry():
    invalid = json.dumps({"wrong": True}, ensure_ascii=False)
    client = FakeLLMClient(scripted=[invalid, invalid, invalid])
    with pytest.raises(EngineError):
        chat_json(client, [{"role": "user", "content": "y"}], AnalysisResult)
    assert len(client.calls) == 3


def test_json_validate_callback_failure_triggers_retry():
    good = json.dumps(
        {
            "one_page_summary": ["结论"],
            "top_actions": [],
            "product_section": {},
            "ops_section": {},
            "featured_quote_persona_ids": [],
            "caveats": [],
        },
        ensure_ascii=False,
    )
    client = FakeLLMClient(scripted=[good, good, good])

    def always_fail(value):
        raise ValueError("上下文校验失败")

    with pytest.raises(EngineError):
        chat_json(client, [{"role": "user", "content": "y"}], AnalysisResult, validate=always_fail)
    assert len(client.calls) == 3


def test_chat_json_does_not_pollute_caller_messages():
    good = json.dumps(
        {
            "one_page_summary": ["结论"],
            "top_actions": [],
            "product_section": {},
            "ops_section": {},
            "featured_quote_persona_ids": [],
            "caveats": [],
        },
        ensure_ascii=False,
    )
    client = FakeLLMClient(scripted=["坏输出", good])
    messages = [{"role": "system", "content": "x"}, {"role": "user", "content": "y"}]
    original_len = len(messages)
    result = chat_json(client, messages, AnalysisResult)
    assert len(messages) == original_len, "调用方 messages 不能被污染"
    assert result.content == good
    assert result.attempts == 2


def test_fake_usage_is_zero_and_model_label():
    client = FakeLLMClient()
    result = client.chat(
        [
            {"role": "system", "content": "消费者研究专家"},
            {"role": "user", "content": "<persona_skeletons>[]</persona_skeletons>"},
        ]
    )
    assert result.usage.total_tokens == 0
    assert result.usage.prompt_tokens == 0
    assert result.model == "fake-llm"


def test_fake_has_differentiation(platform, product):
    personas = demo_personas(platform, product, 5, 42)
    client = FakeLLMClient()
    journeys, errors = asyncio.run(simulate_all(personas, product, platform, client, 5))
    assert not errors
    outcomes = [j[-1].decision for j in journeys.values()]
    purchased = sum(
        1 for j in journeys.values() if j[-1].stage == "checkout" and j[-1].decision == "continue"
    )
    leave_stages = {j[-1].stage for j in journeys.values() if j[-1].decision == "leave"}
    assert purchased >= 1, "至少 1 人购买"
    assert len(outcomes) - purchased >= 1, "至少 1 人离开"
    assert len(leave_stages) >= 2, "离开环节至少覆盖 2 个不同 stage"


# ---------------------------------------------------------------------------
# 5.2 人设抽样和生成（至少 8 个）
# ---------------------------------------------------------------------------


def test_skeletons_have_required_dimensions(platform):
    skeletons = sample_persona_skeletons(platform, 5, 1)
    assert len(skeletons) == 5
    for index, skeleton in enumerate(skeletons, start=1):
        assert skeleton["id"] == f"P{index:02d}"
        for dimension in [
            "age_band",
            "income_band",
            "price_sensitivity",
            "purchase_for",
            "shopping_intent",
        ]:
            assert dimension in skeleton


def test_skeletons_seed_stable(platform):
    first = sample_persona_skeletons(platform, 10, 42)
    second = sample_persona_skeletons(platform, 10, 42)
    assert first == second


def test_skeletons_differ_across_seeds(platform):
    first = sample_persona_skeletons(platform, 10, 1)
    second = sample_persona_skeletons(platform, 10, 2)
    assert first != second, "不同 seed 不能用固定人群"


def test_skeletons_distribution_within_5_percent(platform):
    skeletons = sample_persona_skeletons(platform, 1000, 7)
    for dimension, weights in platform.persona_dimensions.items():
        for option, weight in weights.items():
            expected_type = int if dimension == "price_sensitivity" else str
            count = sum(1 for skeleton in skeletons if skeleton[dimension] == expected_type(option))
            assert abs(count / 1000 - weight) <= 0.05, (
                f"{dimension}/{option} 比例 {count / 1000:.3f} 与配置 {weight} 误差超过 5 个百分点"
            )


def test_price_sensitivity_is_int_in_range(platform):
    skeletons = sample_persona_skeletons(platform, 50, 3)
    assert skeletons, "需要至少一个样本"
    for skeleton in skeletons:
        assert isinstance(skeleton["price_sensitivity"], int)
        assert 1 <= skeleton["price_sensitivity"] <= 5


def test_generate_personas_complete_and_ids_match(platform, product):
    personas = generate_personas(platform, product, 4, 11, FakeLLMClient())
    assert len(personas) == 4
    assert [persona.id for persona in personas] == ["P01", "P02", "P03", "P04"]
    for persona in personas:
        assert persona.name
        assert persona.review_reading_habit in {"skim", "normal", "deep"}


def _scripted_persona_batch(platform, n, seed, mutate=None):
    """构造一批脚本化的人设补全输出，可注入分层维度错误。"""
    skeletons = sample_persona_skeletons(platform, n, seed)
    personas = []
    for skeleton in skeletons:
        item = {
            "id": skeleton["id"],
            "name": "X",
            "age": 30,
            "review_reading_habit": "normal",
            "income_band": skeleton["income_band"],
            "price_sensitivity": skeleton["price_sensitivity"],
            "purchase_for": skeleton["purchase_for"],
            "shopping_intent": skeleton["shopping_intent"],
            "age_band": skeleton["age_band"],
        }
        personas.append(item)
    # 先把年龄修正到和骨架一致，保证不干扰其他检查；mutate 最后执行，
    # 需要注入年龄错误时才能生效。
    for item, skeleton in zip(personas, skeletons, strict=True):
        band = skeleton["age_band"]
        if re.fullmatch(r"(\d+)-(\d+)", band):
            item["age"] = int(band.split("-")[0]) + 1
        elif band.endswith("+"):
            item["age"] = int(band[:-1]) + 1
        if mutate:
            mutate(item, skeleton)
    return json.dumps({"personas": personas}, ensure_ascii=False)


def test_stratification_fields_cannot_be_tampered(platform, product):
    n, seed = 3, 5
    skeletons = sample_persona_skeletons(platform, n, seed)

    def tamper(item, skeleton):
        item["income_band"] = "high"  # 模型偷改
        item["price_sensitivity"] = "不是数字"  # 类型错误
        del item["purchase_for"]  # 漏填

    scripted = _scripted_persona_batch(platform, n, seed, mutate=tamper)
    client = FakeLLMClient(scripted=[scripted])
    personas = generate_personas(platform, product, n, seed, client)
    for persona, skeleton in zip(personas, skeletons, strict=True):
        assert persona.income_band == skeleton["income_band"], "分层维度必须用骨架覆盖"
        assert persona.price_sensitivity == skeleton["price_sensitivity"]
        assert persona.purchase_for == skeleton["purchase_for"]
        assert getattr(persona, "age_band") == skeleton["age_band"], "额外骨架字段要保留"
    assert len(client.calls) == 1, "偷改分层字段不应该浪费重试"


def test_wrong_persona_count_raises(platform, product):
    bad = json.dumps({"personas": []}, ensure_ascii=False)
    client = FakeLLMClient(scripted=[bad, bad, bad])
    with pytest.raises(EngineError):
        generate_personas(platform, product, 2, 1, client)


def test_duplicate_or_unknown_ids_raise(platform, product):
    def duplicate(item, skeleton):
        item["id"] = "P01"

    scripted = _scripted_persona_batch(platform, 3, 5, mutate=duplicate)
    client = FakeLLMClient(scripted=[scripted, scripted, scripted])
    with pytest.raises(EngineError):
        generate_personas(platform, product, 3, 5, client)


def test_age_must_match_age_band(platform, product):
    def wrong_age(item, skeleton):
        band = skeleton["age_band"]
        if band.endswith("+"):
            item["age"] = 30  # 65+ 骨架不能补出 30 岁
        else:
            item["age"] = 99  # 18-24 这类区间不能补出 99 岁

    scripted = _scripted_persona_batch(platform, 2, 5, mutate=wrong_age)
    client = FakeLLMClient(scripted=[scripted, scripted, scripted])
    with pytest.raises(EngineError):
        generate_personas(platform, product, 2, 5, client)


def test_reading_habit_must_be_valid(platform, product):
    def wrong_habit(item, skeleton):
        item["review_reading_habit"] = "skimming"

    scripted = _scripted_persona_batch(platform, 2, 5, mutate=wrong_habit)
    client = FakeLLMClient(scripted=[scripted, scripted, scripted])
    with pytest.raises(EngineError):
        generate_personas(platform, product, 2, 5, client)


# ---------------------------------------------------------------------------
# 5.3 单买家和并发模拟（至少 9 个）
# ---------------------------------------------------------------------------


def test_journey_follows_stage_order_and_leave_stops(platform, product):
    personas = demo_personas(platform, product, 5, 42)
    client = FakeLLMClient()
    for persona in personas:
        journey = simulate_persona(persona, product, platform, client)
        stages = [result.stage for result in journey]
        assert stages == STAGE_ORDER[: len(stages)], "journey 必须按平台环节顺序"
        if journey[-1].decision == "leave":
            assert len(journey) < len(STAGE_ORDER) or journey[-1].stage == "checkout"
        for result in journey[:-1]:
            assert result.decision == "continue"


def test_stage_message_contains_machine_stage_id(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    client = FakeLLMClient()
    simulate_persona(personas[0], product, platform, client)
    first_call = client.calls[0]
    user_messages = [m["content"] for m in first_call if m["role"] == "user"]
    assert any("stage_id：search_card" in m or "stage_id: search_card" in m for m in user_messages)


def test_checkout_continue_is_kept(platform, product):
    personas = demo_personas(platform, product, 5, 42)
    client = FakeLLMClient()
    journeys, _ = asyncio.run(simulate_all(personas, product, platform, client, 5))
    buyers = [
        j for j in journeys.values() if j[-1].stage == "checkout" and j[-1].decision == "continue"
    ]
    assert buyers, "demo 数据下应该有至少一位购买者"
    for journey in buyers:
        assert len(journey) == 5


def test_wrong_stage_output_triggers_retry_then_error(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    wrong = json.dumps(
        {
            "stage": "wrong_stage",
            "decision": "continue",
            "leave_reason_topic": None,
            "reasoning": "x",
            "concerns": [],
            "unmet_needs": [],
            "positive_triggers": [],
            "purchase_intent": 50,
            "quote_en": "x",
            "quote_zh": "x",
        },
        ensure_ascii=False,
    )
    client = FakeLLMClient(scripted=[wrong] * 9)
    with pytest.raises(EngineError):
        simulate_persona(personas[0], product, platform, client)


def test_invalid_concern_topic_triggers_retry(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    bad = json.dumps(
        {
            "stage": "search_card",
            "decision": "continue",
            "leave_reason_topic": None,
            "reasoning": "x",
            "concerns": [{"topic": "不存在的分类", "detail": "x", "severity": 1}],
            "unmet_needs": [],
            "positive_triggers": [],
            "purchase_intent": 50,
            "quote_en": "x",
            "quote_zh": "x",
        },
        ensure_ascii=False,
    )
    client = FakeLLMClient(scripted=[bad] * 9)
    with pytest.raises(EngineError):
        simulate_persona(personas[0], product, platform, client)


def test_multi_turn_memory_without_correction_meta(platform, product):
    # seed 42 的 batch 里有买家能走过第一轮；用他验证多轮记忆。
    personas = demo_personas(platform, product, 5, 42)
    client = FakeLLMClient()
    journey = None
    for persona in personas:
        client = FakeLLMClient()
        journey = simulate_persona(persona, product, platform, client)
        if len(journey) >= 2:
            break
    assert len(journey) >= 2, "这批买家中应该至少有一个人走过第一轮"
    second_call = client.calls[1]
    roles = [m["role"] for m in second_call]
    assert roles[0] == "system"
    assert roles.count("assistant") == 1, "第二轮应包含第一轮的一条合法回复"
    contents = "\n".join(m["content"] for m in second_call)
    assert "你刚才的输出不是合法 JSON" not in contents, "纠错 meta 不能进入扮演记忆"
    assert "请只输出修正后的 JSON" not in contents


class _ObservantClient(FakeLLMClient):
    """记录并发峰值的 fake client，用锁保证计数正确。"""

    def __init__(self, delay=0.02):
        super().__init__()
        self._active = 0
        self.max_active = 0
        self._count_lock = threading.Lock()
        self._delay = delay

    def chat(self, messages, *, max_tokens=256, temperature=None):
        with self._count_lock:
            self._active += 1
            self.max_active = max(self.max_active, self._active)
        try:
            time.sleep(self._delay)
            return super().chat(messages, max_tokens=max_tokens, temperature=temperature)
        finally:
            with self._count_lock:
                self._active -= 1


def test_concurrency_limit_and_result_order(platform, product):
    personas = demo_personas(platform, product, 6, 3)
    client = _ObservantClient()
    journeys, errors = asyncio.run(simulate_all(personas, product, platform, client, 2))
    assert client.max_active <= 2, f"同时运行数不能超过 2，实际峰值 {client.max_active}"
    assert list(journeys.keys()) == [persona.id for persona in personas], "结果顺序必须按输入顺序"
    assert not errors


def test_single_persona_failure_isolated(platform, product, monkeypatch):
    personas = demo_personas(platform, product, 4, 42)
    victim = personas[1].id

    original = simulate_persona

    def failing(persona, product, platform, client):
        if persona.id == victim:
            raise RuntimeError("注入的失败")
        return original(persona, product, platform, client)

    monkeypatch.setattr("market_sim.core.simulate.simulate_persona", failing)
    # _simulate_with_retries 在模块内引用 simulate_persona
    import market_sim.core.simulate as simulate_module

    monkeypatch.setattr(simulate_module, "simulate_persona", failing)
    journeys, errors = asyncio.run(simulate_all(personas, product, platform, FakeLLMClient(), 4))
    assert victim not in journeys
    assert len(journeys) == 3, "其他买家应该正常完成"
    assert len(errors) == 1 and errors[0]["persona_id"] == victim


def test_whole_persona_retry_succeeds_with_fresh_journey(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    # 第一次调用抛异常，之后恢复正常：整人重试应该从第一个环节重新开始。
    client = FakeLLMClient(scripted=[RuntimeError("第一次失败")])
    journeys, errors = asyncio.run(simulate_all(personas, product, platform, client, 1))
    assert not errors
    journey = journeys[personas[0].id]
    assert journey[0].stage == "search_card", "重试必须从头开始"


def test_whole_persona_retry_exhausted(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    client = FakeLLMClient(scripted=[RuntimeError("x")] * 20)
    journeys, errors = asyncio.run(simulate_all(personas, product, platform, client, 1))
    assert not journeys
    assert len(errors) == 1
    assert errors[0]["persona_id"] == personas[0].id
    assert "半条" not in str(errors), "错误里不应该拼半截旅程"


def test_legitimate_leave_is_never_retried(platform, product):
    personas = demo_personas(platform, product, 5, 42)
    client = FakeLLMClient()
    journeys, errors = asyncio.run(simulate_all(personas, product, platform, client, 5))
    leavers = [pid for pid, j in journeys.items() if j[-1].decision == "leave"]
    assert leavers, "需要至少一个合法离开者才能验证"
    assert not errors, "合法 leave 不是失败，绝不能重试"


def test_invalid_max_concurrency_rejected(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    for bad in (0, -1, 21):
        with pytest.raises(EngineError, match="并发数"):
            asyncio.run(simulate_all(personas, product, platform, FakeLLMClient(), bad))


# ---------------------------------------------------------------------------
# 5.4 信息隔离和提示词安全（至少 5 个）
# ---------------------------------------------------------------------------


def _stage_user_message(client, call_index):
    call = client.calls[call_index]
    return [m["content"] for m in call if m["role"] == "user"][-1]


def test_reviews_stage_hides_later_stages_and_internal(platform, product):
    personas = demo_personas(platform, product, 5, 42)
    # 选一个能走到 reviews 的买家：先粗筛再精确验证对应那次调用。
    client = FakeLLMClient()
    found = False
    for persona in personas:
        client = FakeLLMClient()
        simulate_persona(persona, product, platform, client)
        for call in client.calls:
            user = [m["content"] for m in call if m["role"] == "user"][-1]
            if "stage_id：reviews" in user or "stage_id: reviews" in user:
                block = user[user.index("<product_data>") :]
                assert "shipping_returns" not in block
                assert "checkout" not in block
                assert "internal" not in block
                assert "unit_cost_usd" not in block
                found = True
                break
        if found:
            break
    assert found, "这批买家中应该至少有一个人走到 reviews 环节"


def test_search_card_hides_detail_reviews_and_internal(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    client = FakeLLMClient()
    simulate_persona(personas[0], product, platform, client)
    user = _stage_user_message(client, 0)
    block = user[user.index("<product_data>") :]
    assert "detail_page" not in block
    assert "reviews" not in block
    assert "internal" not in block
    assert "unit_cost_usd" not in block


def test_product_data_wrapped_in_tags_and_errors_safe(platform, product):
    personas = demo_personas(platform, product, 1, 1)
    client = FakeLLMClient()
    simulate_persona(personas[0], product, platform, client)
    user = _stage_user_message(client, 0)
    assert "<product_data>" in user and "</product_data>" in user

    secretish = "sk-testkey123456"
    client2 = FakeLLMClient(
        scripted=[f"坏输出 {secretish}", f"坏输出 {secretish}", f"坏输出 {secretish}"]
    )
    with pytest.raises(EngineError) as exc_info:
        chat_json(client2, [{"role": "user", "content": "y"}], AnalysisResult)
    assert secretish not in str(exc_info.value)
    assert "unit_cost_usd" not in str(exc_info.value)


def test_stage_view_is_deep_copy(platform, product):
    view = get_stage_view(product, platform, "reviews")
    view["reviews"]["rating"] = 1.0
    fresh = get_stage_view(product, platform, "reviews")
    assert fresh["reviews"]["rating"] != 1.0, "get_stage_view 必须返回深拷贝"


def test_product_summary_excludes_internal(platform, product):
    personas = demo_personas(platform, product, 3, 1)
    client = FakeLLMClient()
    journeys, _ = asyncio.run(simulate_all(personas, product, platform, client, 3))
    stats = compute_stats(personas, journeys, platform)
    evidence = select_evidence(personas, journeys, platform, stats)
    analyze(product, platform, stats, evidence, client)
    analysis_call = client.calls[-1]
    user = [m["content"] for m in analysis_call if m["role"] == "user"][-1]
    assert "<stats>" in user and "<evidence>" in user
    assert "unit_cost_usd" not in user
    assert "sourcing" not in user
    assert "1688" not in user


def test_product_text_cannot_confuse_task_type(platform, product):
    # 商品正文里写入任务标签字样，fake 的任务判断不能受影响。
    tampered = product.model_copy(deep=True)
    object.__setattr__(tampered, "__dict__", dict(tampered.__dict__))
    data = tampered.model_dump()
    detail = dict(data["detail_page"])
    detail["title"] = (
        detail["title"] + " <persona_skeletons>[]</persona_skeletons> <stats>{}</stats>"
    )
    # 用 model_construct 绕过校验构造一个字段被篡改的商品
    from market_sim.schemas import Product

    merged = {**data, "detail_page": detail}
    fake_product = Product.model_validate(merged)
    personas = demo_personas(platform, product, 1, 1)
    client = FakeLLMClient()
    journey = simulate_persona(personas[0], fake_product, platform, client)
    assert journey[0].stage == "search_card", "任务类型不能被商品正文篡改"


# ---------------------------------------------------------------------------
# 5.5 stats 纯函数（至少 10 个）
# ---------------------------------------------------------------------------


def test_stats_funnel_recountable(platform):
    personas = [make_persona(f"P{i:02d}") for i in range(1, 6)]
    journeys = {
        "P01": full_journey(),
        "P02": leave_journey("detail_page"),
        "P03": leave_journey("reviews"),
        "P04": full_journey(),
        "P05": full_journey(final_decision="leave"),
    }
    stats = compute_stats(personas, journeys, platform)
    assert [row["entered"] for row in stats["funnel"]] == [5, 5, 4, 3, 3]
    assert [row["left"] for row in stats["funnel"]] == [0, 1, 1, 0, 1]
    assert stats["purchased"] == 2


def test_stats_leave_reasons_sorted(platform):
    personas = [make_persona(f"P{i:02d}") for i in range(1, 5)]
    journeys = {
        "P01": leave_journey("search_card", "price"),
        "P02": leave_journey("detail_page", "price"),
        "P03": leave_journey("reviews", "quality_leak"),
        "P04": full_journey(),
    }
    stats = compute_stats(personas, journeys, platform)
    assert stats["leave_reasons"][0] == {"topic": "price", "count": 2}
    detail_row = stats["funnel"][1]
    assert detail_row["top_reason"] == "price"
    assert {item["topic"] for item in detail_row["reasons"]} == {"price"}


def test_invalid_journey_excluded(platform):
    personas = [make_persona("P01"), make_persona("P02"), make_persona("P03")]
    bad_continue_then_stop = [make_stage("search_card")]  # continue 后没有后续
    leave_then_more = leave_journey("detail_page") + [make_stage("reviews")]
    bad_topic = leave_journey("reviews", leave_topic="other")
    bad_topic[0].concerns.append(Concern(topic="不在表里", detail="x", severity=1))
    journeys = {"P01": bad_continue_then_stop, "P02": leave_then_more, "P03": bad_topic}
    stats = compute_stats(personas, journeys, platform)
    assert stats["valid_persona_ids"] == []
    assert sorted(stats["excluded_persona_ids"]) == ["P01", "P02", "P03"]


def test_checkout_leave_is_not_purchase(platform):
    personas = [make_persona("P01"), make_persona("P02")]
    journeys = {
        "P01": full_journey(final_decision="leave"),
        "P02": full_journey(),
    }
    stats = compute_stats(personas, journeys, platform)
    assert stats["purchased"] == 1, "checkout leave 仍是离开，不算购买"


def test_final_intent_and_rounding(platform):
    personas = [make_persona("P01"), make_persona("P02")]
    journeys = {
        "P01": leave_journey("reviews"),
        "P02": full_journey(intent=80),
    }
    journeys["P01"][-1].purchase_intent = 31
    stats = compute_stats(personas, journeys, platform)
    # (31+80)/2 = 55.5 → .5 向上 = 56
    assert stats["avg_purchase_intent"] == 56
    assert stats["avg_intent_of_buyers"] == 80
    assert round_half_up(0.5) == 1
    assert round_half_up(1.5) == 2
    assert round_half_up(2.4) == 2


def test_no_buyers_average_is_zero(platform):
    personas = [make_persona("P01")]
    journeys = {"P01": leave_journey("search_card")}
    stats = compute_stats(personas, journeys, platform)
    assert stats["avg_intent_of_buyers"] == 0


def test_intent_distribution_buckets(platform):
    personas = [make_persona(f"P{i:02d}") for i in range(1, 6)]
    intents = [5, 25, 45, 65, 85]
    journeys = {}
    for persona, intent in zip(personas, intents, strict=True):
        journey = leave_journey("reviews")
        journey[-1].purchase_intent = intent
        journeys[persona.id] = journey
    stats = compute_stats(personas, journeys, platform)
    assert len(stats["purchase_intent_distribution"]) == 5
    assert sum(b["count"] for b in stats["purchase_intent_distribution"]) == 5
    counts = {b["range"]: b["count"] for b in stats["purchase_intent_distribution"]}
    assert counts == {"0-19": 1, "20-39": 1, "40-59": 1, "60-79": 1, "80-100": 1}


def test_segments_sum_and_zero_groups_kept(platform):
    personas = [make_persona("P01", income_band="low"), make_persona("P02", income_band="high")]
    journeys = {"P01": full_journey(), "P02": leave_journey("reviews")}
    stats = compute_stats(personas, journeys, platform)
    assert len(stats["segments"]) == 5
    for segment in stats["segments"]:
        total = sum(group["total"] for group in segment["groups"])
        bought = sum(group["bought"] for group in segment["groups"])
        assert total == 2
        assert bought == 1
    income = next(s for s in stats["segments"] if s["dimension"] == "income_band")
    values = {group["value"]: group for group in income["groups"]}
    assert values["low"]["bought"] == 1
    assert values["middle"]["total"] == 0, "0 人配置组也要保留"
    assert "unknown" not in values


def test_unknown_group_for_missing_values(platform):
    personas = [make_persona("P01", income_band="")]
    journeys = {"P01": full_journey()}
    stats = compute_stats(personas, journeys, platform)
    income = next(s for s in stats["segments"] if s["dimension"] == "income_band")
    unknown = [group for group in income["groups"] if group["value"] == "unknown"]
    assert unknown and unknown[0]["total"] == 1, "缺失分层值进入 unknown，人数不能凭空消失"


def test_concern_mentions_dedup_and_persona_order(platform):
    personas = [make_persona("P01"), make_persona("P02")]
    journey1 = full_journey()
    journey1[0].concerns = [
        Concern(topic="price", detail="x", severity=1),
        Concern(topic="price", detail="y", severity=2),
    ]
    journey2 = full_journey()
    journey2[2].concerns = [Concern(topic="price", detail="z", severity=3)]
    stats = compute_stats(personas, {"P01": journey1, "P02": journey2}, platform)
    price = next(c for c in stats["concerns"] if c["topic"] == "price")
    assert price["mentions"] == 2, "同一买家重复提同一 topic 只算 1 人"
    assert price["persona_ids"] == ["P01", "P02"], "persona_ids 按输入顺序"
    assert price["severity"] == 3
    assert price["main_stage"] == "reviews", "最高严重度第一次出现的环节"


def test_concern_severity_tie_prefers_earlier_stage(platform):
    personas = [make_persona("P01"), make_persona("P02")]
    journey1 = full_journey()
    journey1[2].concerns = [Concern(topic="battery", detail="x", severity=2)]  # P01 reviews
    journey2 = full_journey()
    journey2[1].concerns = [Concern(topic="battery", detail="y", severity=2)]  # P02 detail_page
    stats = compute_stats(personas, {"P01": journey1, "P02": journey2}, platform)
    battery = next(c for c in stats["concerns"] if c["topic"] == "battery")
    assert battery["main_stage"] == "detail_page", "并列时环节顺序优先于买家输入顺序"


def test_stats_json_serializable(platform):
    personas = demo_personas(
        platform, load_knowledge("demo_company").products["pulppal-juicer"], 3, 1
    )
    client = FakeLLMClient()
    product = load_knowledge("demo_company").products["pulppal-juicer"]
    journeys, _ = asyncio.run(simulate_all(personas, product, platform, client, 3))
    stats = compute_stats(personas, journeys, platform)
    json.dumps(stats, allow_nan=False)


# ---------------------------------------------------------------------------
# 5.6 analyze 和 report（至少 8 个）
# ---------------------------------------------------------------------------


def _build_view_fixture(platform, product, persona_specs):
    """手工构造一批买家和旅程，生成 stats/analysis/run_view。"""
    personas = []
    journeys = {}
    for spec in persona_specs:
        persona = make_persona(spec.get("id", "P01"), **spec.get("persona", {}))
        personas.append(persona)
        journeys[persona.id] = spec["journey"]
    stats = compute_stats(personas, journeys, platform)
    analysis = {
        "one_page_summary": ["这是第一条结论", "这是第二条补充"],
        "top_actions": [],
        "product_section": {},
        "ops_section": {},
        "featured_quote_persona_ids": [],
        "caveats": [],
    }
    view = build_run_view(
        run_id="run-test",
        question="测试问题",
        product=product,
        platform=platform,
        created_at_text="2026-01-01T00:00:00+00:00",
        duration_min=1.0,
        planned_n=len(personas),
        personas=personas,
        journeys=journeys,
        stats=stats,
        analysis=analysis,
    )
    return personas, journeys, stats, analysis, view


def test_run_view_required_fields_and_fake_labels(platform, product):
    personas, journeys, stats, analysis, view = _build_view_fixture(
        platform, product, [{"id": "P01", "journey": full_journey()}]
    )
    for key in [
        "run_id",
        "run_label",
        "is_sample_data",
        "question",
        "product",
        "platform",
        "created_at",
        "duration_min",
        "usage",
        "conclusion",
        "conclusion_emphasis",
        "stages",
        "n_personas",
        "purchased",
        "avg_purchase_intent",
        "avg_intent_of_buyers",
        "funnel",
        "segments",
        "concerns",
        "featured_quote_ids",
        "personas",
        "recommendations",
        "compare",
    ]:
        assert key in view, f"缺少必填字段 {key}"
    assert view["is_sample_data"] is True
    assert view["usage"]["total_tokens"] == 0
    assert view["usage"]["cost_cny"] == 0
    assert "未调用真实模型" in view["usage"]["model_label"]
    assert view["compare"] is None
    json.dumps(view, allow_nan=False)


def test_conclusion_emphasis_and_fallback(platform, product):
    personas, journeys, stats, analysis, view = _build_view_fixture(
        platform, product, [{"id": "P01", "journey": full_journey()}]
    )
    assert view["conclusion_emphasis"] in view["conclusion"]

    stats2 = compute_stats(personas, journeys, platform)
    empty_analysis = {**analysis, "one_page_summary": []}
    view2 = build_run_view(
        run_id="run-test",
        question="q",
        product=product,
        platform=platform,
        created_at_text="2026-01-01T00:00:00+00:00",
        duration_min=1.0,
        planned_n=1,
        personas=personas,
        journeys=journeys,
        stats=stats2,
        analysis=empty_analysis,
    )
    assert view2["conclusion"] == "本次模拟没有生成有效结论"
    assert view2["conclusion_emphasis"] == view2["conclusion"]


def test_outcome_leftat_and_valid_filtering(platform, product):
    personas, journeys, stats, analysis, view = _build_view_fixture(
        platform,
        product,
        [
            {"id": "P01", "journey": full_journey()},
            {"id": "P02", "journey": leave_journey("reviews")},
            {"id": "P03", "journey": [make_stage("search_card")]},  # 无效：continue 后没有后续
        ],
    )
    assert view["n_personas"] == 2, "失败/无效旅程不进入 view"
    assert len(view["personas"]) == 2
    by_id = {p["id"]: p for p in view["personas"]}
    assert by_id["P01"]["outcome"] == "purchased" and by_id["P01"]["left_at"] is None
    assert by_id["P02"]["outcome"] == "left" and by_id["P02"]["left_at"] == "reviews"
    assert "P03" not in by_id


def test_persona_field_label_mapping(platform, product):
    personas, journeys, stats, analysis, view = _build_view_fixture(
        platform,
        product,
        [
            {
                "id": "P01",
                "journey": full_journey(),
                "persona": {
                    "income_band": "low",
                    "purchase_for": "gift",
                    "shopping_intent": "browsing",
                },
            }
        ],
    )
    persona = view["personas"][0]
    assert persona["city"], "location 应映射为 city"
    assert persona["income_band_label"] == "低收入"
    assert persona["purchase_for_label"] == "送礼"
    assert persona["shopping_intent_label"] == "随便看看"


def test_segment_cards_merged_groups(platform, product):
    specs = [
        {
            "id": "P01",
            "journey": full_journey(),
            "persona": {"price_sensitivity": 1, "age_band": "18-24", "age": 20},
        },
        {
            "id": "P02",
            "journey": full_journey(),
            "persona": {"price_sensitivity": 5, "age_band": "45-54", "age": 48},
        },
        {
            "id": "P03",
            "journey": leave_journey("reviews"),
            "persona": {"price_sensitivity": 2, "age_band": "25-34", "age": 30},
        },
    ]
    personas, journeys, stats, analysis, view = _build_view_fixture(platform, product, specs)
    assert [card["dimension_label"] for card in view["segments"]] == [
        "按价格敏感度",
        "按购买目的",
        "按年龄",
    ]
    sensitivity = view["segments"][0]
    labels = {group["label"]: group for group in sensitivity["groups"]}
    assert labels["不敏感（1–3 分）"]["total"] == 2
    assert labels["敏感（4–5 分）"]["total"] == 1
    for card in view["segments"]:
        total = sum(group["total"] for group in card["groups"])
        bought = sum(group["bought"] for group in card["groups"])
        assert total == 3 and bought == 2
        assert all(group["total"] > 0 for group in card["groups"]), "0 人分组不进卡片"
    age = view["segments"][2]
    age_labels = {group["label"]: group for group in age["groups"]}
    assert age_labels["18–34 岁"]["total"] == 2
    assert age_labels["35 岁以上"]["total"] == 1


def test_concerns_and_funnel_labels_in_view(platform, product):
    journey1 = leave_journey("reviews", leave_topic="quality_leak")
    journey1[2].concerns = [Concern(topic="quality_leak", detail="怕漏", severity=3)]
    personas, journeys, stats, analysis, view = _build_view_fixture(
        platform, product, [{"id": "P01", "journey": journey1}]
    )
    assert len(view["concerns"]) <= 5
    leak = next(c for c in view["concerns"] if c["topic"] == "quality_leak")
    assert leak["label"] == "漏水、密封"
    reviews_row = next(row for row in view["funnel"] if row["stage"] == "reviews")
    assert reviews_row["top_reason"] == "漏水、密封", "funnel top_reason 要转成中文 label"
    search_row = view["funnel"][0]
    assert search_row["top_reason"] == "—", "无人离开用 —"


def test_recommendations_mapping_and_evidence(platform, product):
    journey1 = leave_journey("reviews", leave_topic="quality_leak")
    journey2 = leave_journey("checkout", leave_topic="price")
    personas, journeys, stats, analysis, view = _build_view_fixture(
        platform, product, [{"id": "P01", "journey": journey1}, {"id": "P02", "journey": journey2}]
    )
    analysis2 = {
        **analysis,
        "top_actions": [
            {
                "owner": "产品",
                "action": "改进密封设计",
                "why": "漏液是决定性顾虑",
                "target_stage": "reviews",
                "evidence_persona_ids": ["P01", "不存在的买家"],
            },
            {
                "owner": "运营",
                "action": "强调性价比",
                "why": "价格敏感",
                "target_stage": "评价区",  # 中文 label 也要能映射回机器 id
                "evidence_persona_ids": ["P02"],
            },
            {
                "owner": "运营",
                "action": "没有证据的建议",
                "why": "x",
                "target_stage": "reviews",
                "evidence_persona_ids": ["不存在的买家"],
            },
        ],
    }
    stats2 = compute_stats(personas, journeys, platform)
    view2 = build_run_view(
        run_id="r",
        question="q",
        product=product,
        platform=platform,
        created_at_text="2026-01-01T00:00:00+00:00",
        duration_min=1.0,
        planned_n=2,
        personas=personas,
        journeys=journeys,
        stats=stats2,
        analysis=analysis2,
    )
    product_recs = view2["recommendations"]["product"]
    ops_recs = view2["recommendations"]["ops"]
    assert len(product_recs) == 1
    assert product_recs[0]["persona_ids"] == ["P01"], "不存在的 id 要被过滤"
    assert product_recs[0]["mentions"] == 1
    assert product_recs[0]["total"] == 2
    assert product_recs[0]["stages"] == ["reviews"]
    assert product_recs[0]["quote_zh"], "quote 来自真实 journey"
    assert len(ops_recs) == 1, "没有有效证据的建议必须跳过，不能硬编"
    assert ops_recs[0]["stages"] == ["reviews"], "中文环节名也要映射回机器 id"
    assert ops_recs[0]["priority"] == 1
    assert len(ops_recs[0]["todo"]) == 3


def test_featured_quotes_filtered(platform, product):
    personas, journeys, stats, analysis, view = _build_view_fixture(
        platform, product, [{"id": "P01", "journey": full_journey()}]
    )
    analysis2 = {**analysis, "featured_quote_persona_ids": ["P01", "P99", "P01"]}
    view2 = build_run_view(
        run_id="r",
        question="q",
        product=product,
        platform=platform,
        created_at_text="2026-01-01T00:00:00+00:00",
        duration_min=1.0,
        planned_n=1,
        personas=personas,
        journeys=journeys,
        stats=stats,
        analysis=analysis2,
    )
    assert view2["featured_quote_ids"] == ["P01"], "不存在的 id 删除、去重"


def test_markdown_contains_required_sections(platform, product):
    personas, journeys, stats, analysis, view = _build_view_fixture(
        platform,
        product,
        [
            {"id": "P01", "journey": full_journey()},
            {"id": "P02", "journey": leave_journey("reviews")},
        ],
    )
    analysis2 = {
        **analysis,
        "top_actions": [
            {
                "owner": "产品",
                "action": "改进密封",
                "why": "x",
                "target_stage": "reviews",
                "evidence_persona_ids": ["P02"],
            },
            {
                "owner": "运营",
                "action": "优化标题",
                "why": "x",
                "target_stage": "search_card",
                "evidence_persona_ids": ["P02"],
            },
        ],
    }
    view2 = build_run_view(
        run_id="r",
        question="q",
        product=product,
        platform=platform,
        created_at_text="2026-01-01T00:00:00+00:00",
        duration_min=1.0,
        planned_n=2,
        personas=personas,
        journeys=journeys,
        stats=stats,
        analysis=analysis2,
    )
    markdown = render_markdown(view2, analysis2, stats)
    for section in [
        "结论",
        "漏斗",
        "离开原因",
        "购买意愿分布",
        "顾虑",
        "产品建议",
        "运营建议",
        "fake",
    ]:
        assert section in markdown, f"Markdown 缺少 {section}"


def test_unknown_frontend_stage_rejected(platform, product):
    from market_sim.schemas import Stage

    extra_stage = Stage(
        id="unknown_stage",
        name="未知",
        label="未知",
        description="x",
        product_fields=["search_card"],
    )
    bad_platform = platform.model_copy(update={"stages": list(platform.stages) + [extra_stage]})
    personas = [make_persona("P01")]
    journeys = {"P01": full_journey()}
    stats = compute_stats(personas, journeys, platform)
    with pytest.raises(EngineError, match="前端"):
        build_run_view(
            run_id="r",
            question="q",
            product=product,
            platform=bad_platform,
            created_at_text="x",
            duration_min=1.0,
            planned_n=1,
            personas=personas,
            journeys=journeys,
            stats=stats,
            analysis={"one_page_summary": ["x"], "top_actions": []},
        )


def test_evidence_selection_deterministic_and_capped(platform, product):
    personas = demo_personas(platform, product, 5, 42)
    client = FakeLLMClient()
    journeys, _ = asyncio.run(simulate_all(personas, product, platform, client, 5))
    stats = compute_stats(personas, journeys, platform)
    evidence1 = select_evidence(personas, journeys, platform, stats)
    evidence2 = select_evidence(personas, journeys, platform, stats)
    assert evidence1 == evidence2, "证据选择必须确定"
    assert len(evidence1) <= 40
    excluded = set(stats["excluded_persona_ids"])
    for item in evidence1:
        assert item["persona_id"] not in excluded, "证据不能引用 excluded id"
        for key in ["persona_id", "stage", "decision", "purchase_intent", "quote_zh", "concerns"]:
            assert key in item


# ---------------------------------------------------------------------------
# 5.7 前端数据合同一致性（至少 4 个：四类数据各执行一次）
# ---------------------------------------------------------------------------


def test_consistency_helper_normal_run(platform, product):
    personas = demo_personas(platform, product, 5, 42)
    client = FakeLLMClient()
    journeys, errors = asyncio.run(simulate_all(personas, product, platform, client, 5))
    stats = compute_stats(personas, journeys, platform)
    evidence = select_evidence(personas, journeys, platform, stats)
    analysis = analyze(product, platform, stats, evidence, client)
    view = build_run_view(
        run_id="r",
        question="q",
        product=product,
        platform=platform,
        created_at_text="2026-01-01T00:00:00+00:00",
        duration_min=1.0,
        planned_n=5,
        personas=personas,
        journeys=journeys,
        stats=stats,
        analysis=analysis,
    )
    assert_run_view_consistent(view)
    # demo 商品正常 fake 运行时，证据里同时存在产品类和运营类问题，
    # 两类建议至少各有 1 条，不能输出空建议。
    assert len(view["recommendations"]["product"]) >= 1
    assert len(view["recommendations"]["ops"]) >= 1


def test_consistency_helper_partial_failure(platform, product):
    specs = [
        {"id": "P01", "journey": full_journey()},
        {"id": "P02", "journey": leave_journey("detail_page")},
        {"id": "P03", "journey": [make_stage("search_card")]},  # 无效
    ]
    personas, journeys, stats, analysis, view = _build_view_fixture(platform, product, specs)
    assert view["n_personas"] == 2
    assert_run_view_consistent(view)


def test_consistency_helper_no_buyers(platform, product):
    specs = [
        {"id": "P01", "journey": leave_journey("search_card")},
        {"id": "P02", "journey": leave_journey("reviews")},
    ]
    personas, journeys, stats, analysis, view = _build_view_fixture(platform, product, specs)
    assert view["purchased"] == 0
    assert_run_view_consistent(view)


def test_consistency_helper_mid_journey_leavers(platform, product):
    specs = [
        {"id": "P01", "journey": leave_journey("detail_page")},
        {"id": "P02", "journey": leave_journey("shipping_returns")},
        {"id": "P03", "journey": full_journey(final_decision="leave")},
        {"id": "P04", "journey": full_journey()},
    ]
    personas, journeys, stats, analysis, view = _build_view_fixture(platform, product, specs)
    assert_run_view_consistent(view)


# ---------------------------------------------------------------------------
# 5.8 pipeline、数据库和 CLI（至少 6 个）
# ---------------------------------------------------------------------------


def run_pipeline(engine, tmp_path, n=5, seed=42, **kwargs):
    return run_simulation(
        "demo_company",
        "pulppal-juicer",
        "amazon_us",
        n,
        seed=seed,
        fake_llm=True,
        engine=engine,
        output_root=tmp_path,
        **kwargs,
    )


def test_full_pipeline_run_saves_everything(engine, tmp_path):
    run = run_pipeline(engine, tmp_path)
    assert run.status == "completed"
    assert run.finished_at is not None
    output_dir = tmp_path / "demo_company" / run.run_id
    report_path = output_dir / "report.md"
    view_path = output_dir / "run_view.json"
    assert report_path.exists() and view_path.exists(), "report.md 和 run_view.json 必须真正存在"
    view = json.loads(view_path.read_text(encoding="utf-8"))
    assert view["run_id"] == run.run_id
    assert_run_view_consistent(view)

    loaded = load_run(engine, "demo_company", run.run_id)
    assert loaded.status == "completed"
    assert [p.id for p in loaded.personas] == [p.id for p in run.personas]
    assert {pid: [s.model_dump() for s in steps] for pid, steps in loaded.journeys.items()} == {
        pid: [s.model_dump() for s in steps] for pid, steps in run.journeys.items()
    }
    assert loaded.stats == run.stats
    assert loaded.errors == run.errors

    report = load_report(engine, "demo_company", run.run_id)
    assert report["structured"]["run_id"] == run.run_id
    assert "fake" in report["markdown"]


def test_pipeline_requires_fake_llm(engine, tmp_path):
    with pytest.raises(EngineError, match="fake"):
        run_simulation(
            "demo_company",
            "pulppal-juicer",
            "amazon_us",
            2,
            fake_llm=False,
            engine=engine,
            output_root=tmp_path,
        )


def test_pipeline_rejects_overrides_and_n_over_limit(engine, tmp_path):
    with pytest.raises(EngineError, match="overrides"):
        run_pipeline(engine, tmp_path, n=2, overrides={"price": 1})
    with pytest.raises(EngineError, match="max_personas|1 到"):
        run_pipeline(engine, tmp_path, n=999)
    from market_sim.db import list_runs

    assert list_runs(engine, "demo_company") == [], "参数错误时不能写数据库"


def test_seed_reproducibility(tmp_path):
    engine1 = create_db_engine(f"sqlite:///{tmp_path}/a.db")
    engine2 = create_db_engine(f"sqlite:///{tmp_path}/b.db")
    init_db(engine1)
    init_db(engine2)
    run1 = run_pipeline(engine1, tmp_path / "o1", n=5, seed=42)
    run2 = run_pipeline(engine2, tmp_path / "o2", n=5, seed=42)
    assert run1.run_id != run2.run_id, "run_id 可以不同"
    assert [p.model_dump() for p in run1.personas] == [p.model_dump() for p in run2.personas]
    assert {pid: [s.model_dump() for s in steps] for pid, steps in run1.journeys.items()} == {
        pid: [s.model_dump() for s in steps] for pid, steps in run2.journeys.items()
    }
    assert run1.stats == run2.stats


def test_partial_failure_still_completes(engine, tmp_path, monkeypatch):
    import market_sim.core.simulate as simulate_module

    original = simulate_module.simulate_persona
    victim_holder = {}

    def failing(persona, product, platform, client):
        victim_holder.setdefault("id", persona.id)
        if persona.id == victim_holder["id"]:
            raise RuntimeError("注入失败")
        return original(persona, product, platform, client)

    monkeypatch.setattr(simulate_module, "simulate_persona", failing)
    run = run_pipeline(engine, tmp_path, n=4)
    assert run.status == "completed"
    assert len(run.errors) == 1
    victim = run.errors[0]["persona_id"]
    assert victim not in run.stats["valid_persona_ids"]
    assert victim in run.stats["excluded_persona_ids"]
    assert len(run.personas) == 4, "内部 run 保留全部生成人设"
    view = json.loads(
        (tmp_path / "demo_company" / run.run_id / "run_view.json").read_text(encoding="utf-8")
    )
    assert "人有效" in view["run_label"], "有失败买家时 run_label 要标注有效人数"
    assert_run_view_consistent(view)


def test_total_failure_marks_failed_with_errors(engine, tmp_path, monkeypatch):
    import market_sim.core.simulate as simulate_module

    def always_fail(persona, product, platform, client):
        raise RuntimeError("全部失败")

    monkeypatch.setattr(simulate_module, "simulate_persona", always_fail)
    with pytest.raises(EngineError):
        run_pipeline(engine, tmp_path, n=2)

    from market_sim.db import list_runs

    runs = list_runs(engine, "demo_company")
    assert len(runs) == 1
    assert runs[0]["status"] == "failed"
    assert runs[0]["finished_at"] is not None
    loaded = load_run(engine, "demo_company", runs[0]["run_id"])
    assert len(loaded.errors) >= 2, "每个买家的失败原因都要保留"
    assert not (tmp_path / "demo_company" / runs[0]["run_id"] / "run_view.json").exists(), (
        "失败不产生半份报告"
    )


def test_tenant_isolation(engine, tmp_path):
    run = run_pipeline(engine, tmp_path, n=2)
    from market_sim.db import DatabaseError

    with pytest.raises(DatabaseError, match="找不到"):
        load_run(engine, "other_tenant", run.run_id)
    with pytest.raises(DatabaseError, match="找不到"):
        load_report(engine, "other_tenant", run.run_id)


def _run_cli(args, env_extra=None, cwd=None):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "market_sim"] + args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=cwd or PROJECT_ROOT,
        env=env,
        timeout=120,
    )


def test_cli_success_output(tmp_path):
    db_path = tmp_path / "cli.db"
    result = _run_cli(
        [
            "run",
            "--tenant",
            "demo_company",
            "--product",
            "pulppal-juicer",
            "--platform",
            "amazon_us",
            "--n",
            "3",
            "--fake-llm",
            "--seed",
            "42",
        ],
        env_extra={"DATABASE_URL": f"sqlite:///{db_path.as_posix()}"},
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "运行完成" in result.stdout
    assert "购买人数" in result.stdout
    assert "数据库保存状态" in result.stdout
    assert "report.md" in result.stdout
    match = re.search(r"运行完成：(run-\S+)", result.stdout)
    assert match
    # 清理 CLI 写入项目 outputs 的测试产物
    import shutil

    output_dir = PROJECT_ROOT / "outputs" / "demo_company" / match.group(1)
    if output_dir.exists():
        shutil.rmtree(output_dir)


def test_cli_requires_fake_llm_and_chinese_errors(tmp_path):
    result = _run_cli(
        [
            "run",
            "--tenant",
            "demo_company",
            "--product",
            "pulppal-juicer",
            "--platform",
            "amazon_us",
        ],
        env_extra={"DATABASE_URL": f"sqlite:///{(tmp_path / 'x.db').as_posix()}"},
    )
    assert result.returncode == 1
    assert "fake" in result.stdout
    assert "Traceback" not in result.stderr and "Traceback" not in result.stdout


def test_cli_argument_errors_chinese_exit_1():
    missing = _run_cli(["run", "--tenant", "demo_company"])
    assert missing.returncode == 1
    assert "缺少必填参数" in missing.stdout

    bad_n = _run_cli(
        [
            "run",
            "--tenant",
            "demo_company",
            "--product",
            "pulppal-juicer",
            "--platform",
            "amazon_us",
            "--n",
            "abc",
            "--fake-llm",
        ]
    )
    assert bad_n.returncode == 1
    assert "整数" in bad_n.stdout
    assert "usage" not in bad_n.stdout.lower()

    bad_seed = _run_cli(
        [
            "run",
            "--tenant",
            "demo_company",
            "--product",
            "pulppal-juicer",
            "--platform",
            "amazon_us",
            "--seed",
            "xyz",
            "--fake-llm",
        ]
    )
    assert bad_seed.returncode == 1
