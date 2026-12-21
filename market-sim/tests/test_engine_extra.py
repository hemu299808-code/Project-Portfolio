"""B3a 开发者补充测试：验收测试没覆盖的实现细节。

每条测试在 docstring 里说明防什么问题。和验收测试不同，这个文件
以后可以随实现调整。
"""

import json

import pytest

from market_sim.core.errors import EngineError
from market_sim.core.pipeline import make_run_id, run_simulation
from market_sim.core.report import build_run_view, render_markdown
from market_sim.core.stats import compute_stats, round_half_up
from market_sim.db import create_db_engine, init_db
from market_sim.llm.fake import FakeLLMClient
from market_sim.llm.json_client import extract_json
from market_sim.llm.prompts import render_prompt
from market_sim.schemas import Persona, StageResult

# ---- 自包含的小 helper（验收文件 helpers 的简化版，避免跨文件 import）----

STAGE_ORDER = ["search_card", "detail_page", "reviews", "shipping_returns", "checkout"]


def make_persona(persona_id="P01", **overrides):
    data = {
        "id": persona_id,
        "name": "测试买家",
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


def make_stage(stage, decision="continue", intent=50, leave_topic=None):
    return StageResult(
        stage=stage,
        decision=decision,
        leave_reason_topic=leave_topic if decision == "leave" else None,
        reasoning="测试",
        purchase_intent=intent,
        quote_zh="测试原话",
    )


def full_journey():
    return [make_stage(stage) for stage in STAGE_ORDER]


def leave_journey(leave_stage):
    index = STAGE_ORDER.index(leave_stage)
    return [make_stage(stage) for stage in STAGE_ORDER[:index]] + [
        make_stage(leave_stage, decision="leave", leave_topic="price")
    ]


def test_extract_json_rejects_trailing_text():
    """防什么：模型在 JSON 后面加闲聊（"希望对你有帮助"）。容忍这种输出会让
    格式问题被悄悄掩盖，接真实模型后很难排查，所以一律算失败重试。"""
    with pytest.raises(ValueError, match="多余文字"):
        extract_json('{"a": 1} 希望对你有帮助')
    # 首尾空白是允许的
    assert extract_json('  {"a": 1}  ') == {"a": 1}


def test_scripted_failure_plan_exhausts():
    """防什么：scripted 队列用完后必须恢复正常 fake 行为，而不是一直抛异常
    或卡住。测试注入失败时依赖这个语义。"""
    client = FakeLLMClient(scripted=[RuntimeError("只有一次")])
    messages = [
        {"role": "system", "content": "消费者研究专家"},
        {"role": "user", "content": "<persona_skeletons>[]</persona_skeletons>"},
    ]
    with pytest.raises(RuntimeError):
        client.chat(messages)
    # 队列耗尽后恢复正常
    result = client.chat(messages)
    assert json.loads(result.content) == {"personas": []}


def test_scripted_queue_thread_safe_under_concurrency():
    """防什么：并发模拟时多个买家线程同时取 scripted 元素。如果没加锁，
    两个线程可能拿到同一个元素或丢失元素，测试就会变得忽好忽坏。"""
    import threading

    client = FakeLLMClient(scripted=[f"item{i}" for i in range(50)])
    results = []
    errors = []

    def worker():
        try:
            for _ in range(5):
                result = client.chat([{"role": "user", "content": "x"}])
                results.append(result.content)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        # 50 个元素被 10 个线程 x 5 次抢完；之后恢复正常 fake 行为（抛 EngineError
        # 因为消息不认识，但绝不能崩溃或重复发同一个 scripted 元素）
        thread.join()
    scripted_results = [r for r in results if r.startswith("item")]
    assert len(scripted_results) == len(set(scripted_results)), "同一元素不能被发两次"


def test_report_renders_with_no_buyers():
    """防什么：无购买者时报告渲染不能崩溃（除零、空列表）。"""
    from market_sim.config import load_knowledge

    knowledge = load_knowledge("demo_company")
    platform = knowledge.platforms["amazon_us"]
    product = knowledge.products["pulppal-juicer"]
    personas = [make_persona("P01"), make_persona("P02")]
    journeys = {"P01": leave_journey("search_card"), "P02": leave_journey("reviews")}
    stats = compute_stats(personas, journeys, platform)
    analysis = {
        "one_page_summary": ["没有人购买"],
        "top_actions": [],
        "featured_quote_persona_ids": [],
        "caveats": [],
    }
    view = build_run_view(
        run_id="r",
        question="q",
        product=product,
        platform=platform,
        created_at_text="x",
        duration_min=1.0,
        planned_n=2,
        personas=personas,
        journeys=journeys,
        stats=stats,
        analysis=analysis,
    )
    markdown = render_markdown(view, analysis, stats)
    assert "没有人购买" in markdown
    assert view["avg_intent_of_buyers"] == 0


def test_round_half_up_exact_boundaries():
    """防什么：Python 内置 round 是银行家舍入（round(0.5)=0），和我们的
    统计口径不一致。平均值必须 .5 向上，否则前后端数字会对不上。"""
    assert round_half_up(0.5) == 1
    assert round_half_up(1.5) == 2
    assert round_half_up(2.5) == 3
    assert round_half_up(0.49) == 0
    assert round_half_up(2.51) == 3


def test_run_id_format_and_uniqueness():
    """防什么：run_id 要符合 B2 的 RUN_ID_PATTERN（字母数字横线下划线），
    且两次生成不能相同，否则数据库主键冲突。"""
    import re

    first = make_run_id()
    second = make_run_id()
    assert first != second
    assert re.fullmatch(r"run-\d{8}-\d{6}-[0-9a-f]{12}", first)
    assert re.fullmatch(r"^[A-Za-z0-9_-]{1,64}$", first)


def test_outputs_directory_created_automatically(tmp_path):
    """防什么：outputs 目录（包括租户子目录）不存在时应该自动创建，
    不能让接入者手动 mkdir。"""
    engine = create_db_engine(f"sqlite:///{tmp_path}/x.db")
    init_db(engine)
    fresh_root = tmp_path / "brand" / "new" / "outputs"
    assert not fresh_root.exists()
    run = run_simulation(
        "demo_company",
        "pulppal-juicer",
        "amazon_us",
        2,
        seed=1,
        fake_llm=True,
        engine=engine,
        output_root=fresh_root,
    )
    assert (fresh_root / "demo_company" / run.run_id / "report.md").exists()


def test_action_without_persona_ids_degrades_to_empty():
    """防什么：分析模型返回的建议缺少 persona_ids 字段时，这条建议应该被
    跳过（空列表），而不是崩溃或编造证据。"""
    from market_sim.config import load_knowledge

    knowledge = load_knowledge("demo_company")
    platform = knowledge.platforms["amazon_us"]
    product = knowledge.products["pulppal-juicer"]
    personas = [make_persona("P01")]
    journeys = {"P01": full_journey()}
    stats = compute_stats(personas, journeys, platform)
    analysis = {
        "one_page_summary": ["结论"],
        "top_actions": [
            {"owner": "产品", "action": "没有证据字段的建议", "why": "x", "target_stage": "reviews"}
        ],
        "featured_quote_persona_ids": [],
        "caveats": [],
    }
    view = build_run_view(
        run_id="r",
        question="q",
        product=product,
        platform=platform,
        created_at_text="x",
        duration_min=1.0,
        planned_n=1,
        personas=personas,
        journeys=journeys,
        stats=stats,
        analysis=analysis,
    )
    assert view["recommendations"]["product"] == []
    assert view["recommendations"]["ops"] == []


def test_unknown_template_variable_rejected():
    """防什么：提示词模板里出现拼错的变量名（例如 {{platfrom_name}}）时，
    必须立刻报错，而不是带着模板原文去问模型——那样模型只会输出莫名其妙的东西。"""
    with pytest.raises(EngineError, match="没有提供对应的值"):
        render_prompt("你好 {{name}}，欢迎来到 {{platfrom_name}}", {"name": "x"})


def test_unwritable_output_root_chinese_error(tmp_path, monkeypatch):
    """防什么：output_root 不可写时，报错必须明确告诉用户「数据库已保存但
    本地文件写出失败」，不能假装完全成功，也不能把数据库记录覆盖成 failed。"""
    engine = create_db_engine(f"sqlite:///{tmp_path}/x.db")
    init_db(engine)

    import pathlib

    original_mkdir = pathlib.Path.mkdir

    def failing_mkdir(self, *args, **kwargs):
        if "blocked" in str(self):
            raise OSError(13, "Permission denied")
        return original_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "mkdir", failing_mkdir)
    with pytest.raises(EngineError, match="数据库已保存但本地文件写出失败"):
        run_simulation(
            "demo_company",
            "pulppal-juicer",
            "amazon_us",
            2,
            seed=1,
            fake_llm=True,
            engine=engine,
            output_root=tmp_path / "blocked",
        )

    # 数据库里的记录仍然是 completed，不能被覆盖成 failed
    from market_sim.db import list_runs

    runs = list_runs(engine, "demo_company")
    assert len(runs) == 1
    assert runs[0]["status"] == "completed"
