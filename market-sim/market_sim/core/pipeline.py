"""模拟流水线：把生成人设、逐环节模拟、统计、分析、报告串起来。

设计原则：
- 先存一条 running 状态的最小 run，再开始跑。这样即使中途崩溃，
  数据库里也能看出"这次运行开始过"，而不是无声无息消失。
- 个别买家失败不算失败：能统计多少就统计多少，错误写进 errors。
- 一个有效买家都没有、或者人设生成/分析/报告出错，才是整场失败；
  失败也要尽量把已经得到的现场保存下来，方便排查。
"""

import asyncio
import json
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from market_sim.config import load_knowledge, project_root
from market_sim.core.analyze import analyze, select_evidence
from market_sim.core.errors import EngineError
from market_sim.core.personas import generate_personas
from market_sim.core.report import build_run_view, render_markdown
from market_sim.core.simulate import simulate_all
from market_sim.core.stats import compute_stats
from market_sim.db import create_db_engine, init_db, save_run, update_run_status
from market_sim.llm.fake import FakeLLMClient
from market_sim.schemas import RUN_ID_PATTERN, SimulationRun

DEFAULT_QUESTION = "帮我评估这个商品上线前的用户接受度"


def _utc_now() -> datetime:
    return datetime.now(UTC)


def make_run_id(now: datetime | None = None) -> str:
    """run-YYYYMMDD-HHMMSS-<12位小写十六进制>，时间用 UTC。"""

    now = now or _utc_now()
    return f"run-{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:12]}"


def run_simulation(
    tenant_id: str,
    product_id: str,
    platform_id: str,
    n: int | None = None,
    *,
    question: str = "",
    seed: int | None = None,
    overrides: dict | None = None,
    fake_llm: bool,
    engine=None,
    output_root: Path | None = None,
    run_id: str | None = None,
    progress_callback=None,
) -> SimulationRun:
    """执行一次完整的 fake 模拟并写入数据库和本地文件。"""

    if not fake_llm:
        raise EngineError("B3a 只允许使用 --fake-llm；真实模型接入要到后面的阶段")
    if overrides:
        raise EngineError("B3a 还不支持对照实验 overrides")

    knowledge = load_knowledge(tenant_id)
    if platform_id not in knowledge.platforms:
        raise EngineError(f"租户 {tenant_id} 没有开通平台 {platform_id}")
    if product_id not in knowledge.products:
        raise EngineError(f"租户 {tenant_id} 没有商品 {product_id}")
    platform = knowledge.platforms[platform_id]
    product = knowledge.products[product_id]

    settings = knowledge.tenant.simulation
    if n is None:
        n = settings.default_personas
    if not 1 <= n <= settings.max_personas:
        raise EngineError(f"人数 n 必须在 1 到 {settings.max_personas} 之间，实际是 {n}")

    started_at = _utc_now()
    start_clock = time.monotonic()
    if run_id is not None and not re.fullmatch(RUN_ID_PATTERN, run_id):
        raise EngineError(f"run_id 格式不正确：{run_id}")
    run_id = run_id or make_run_id(started_at)
    if seed is None:
        seed = int(run_id[-12:], 16)
    question = question or DEFAULT_QUESTION

    if engine is None:
        engine = create_db_engine()
    init_db(engine)

    # 先保存 running 状态的最小 run，再执行流水线。
    minimal_run = SimulationRun(
        run_id=run_id,
        tenant_id=tenant_id,
        product_id=product_id,
        platform_id=platform_id,
        question=question,
        status="running",
        n_personas=n,
        created_at=started_at,
        updated_at=started_at,
    )
    save_run(engine, minimal_run)

    personas = []
    journeys: dict = {}
    errors: list[dict] = []
    stats: dict = {}
    analysis: dict = {}
    fatal_message = ""

    llm_client = FakeLLMClient()
    try:
        try:
            personas = generate_personas(platform, product, n, seed, llm_client)
        except Exception as exc:
            raise EngineError(f"生成人设失败：{exc}") from exc

        journeys, errors = asyncio.run(
            simulate_all(
                personas,
                product,
                platform,
                llm_client,
                settings.max_concurrency,
                progress_callback=progress_callback,
            )
        )

        stats = compute_stats(personas, journeys, platform)
        if not stats["valid_persona_ids"]:
            raise EngineError("没有有效买家：所有人都模拟失败或旅程无效")

        evidence = select_evidence(personas, journeys, platform, stats)
        try:
            analysis = analyze(product, platform, stats, evidence, llm_client)
        except Exception as exc:
            raise EngineError(f"生成分析失败：{exc}") from exc

        finished_at = _utc_now()
        duration_min = (time.monotonic() - start_clock) / 60
        run_view = build_run_view(
            run_id=run_id,
            question=question,
            product=product,
            platform=platform,
            created_at_text=started_at.isoformat(),
            duration_min=duration_min,
            planned_n=n,
            personas=personas,
            journeys=journeys,
            stats=stats,
            analysis=analysis,
        )
        markdown = render_markdown(run_view, analysis, stats)

        final_run = SimulationRun(
            run_id=run_id,
            tenant_id=tenant_id,
            product_id=product_id,
            platform_id=platform_id,
            question=question,
            status="completed",
            n_personas=n,
            personas=personas,
            journeys=journeys,
            stats=stats,
            analysis=analysis,
            usage={"total_tokens": 0, "cost_cny": 0, "model_label": "fake-llm（未调用真实模型）"},
            errors=errors,
            created_at=started_at,
            updated_at=finished_at,
            finished_at=finished_at,
        )
        save_run(engine, final_run, run_view, markdown)
        # 文件写出放在 try 外面：写出失败时运行本身其实已经 completed，
        # 不能把数据库里保存好的记录覆盖成 failed。
        completed_run = final_run
        completed_view = run_view
        completed_markdown = markdown

    except EngineError as exc:
        fatal_message = str(exc)
    except Exception as exc:  # noqa: BLE001 —— 兜底，保证现场能留下
        fatal_message = f"模拟运行出现未预期错误：{type(exc).__name__}"

    if not fatal_message:
        _write_output_files(output_root, tenant_id, run_id, completed_view, completed_markdown)
        return completed_run

    # ---- 失败也要尽量保留现场 ----
    finished_at = _utc_now()
    fatal_error = {"persona_id": None, "stage": None, "message": fatal_message[:200]}
    all_errors = errors + [fatal_error]
    try:
        failed_run = SimulationRun(
            run_id=run_id,
            tenant_id=tenant_id,
            product_id=product_id,
            platform_id=platform_id,
            question=question,
            status="failed",
            n_personas=n,
            personas=personas,
            journeys=journeys,
            stats=stats,
            analysis=analysis,
            usage={"total_tokens": 0, "cost_cny": 0, "model_label": "fake-llm（未调用真实模型）"},
            errors=all_errors,
            created_at=started_at,
            updated_at=finished_at,
            finished_at=finished_at,
        )
        save_run(engine, failed_run)
    except Exception:  # noqa: BLE001 —— 保存失败现场本身也可能失败，退化为状态更新
        try:
            update_run_status(engine, tenant_id, run_id, "failed", fatal_message[:500])
        except Exception:  # noqa: BLE001 —— 数据库本身不可用时不重复报错
            pass
    raise EngineError(fatal_message) from None


def _write_output_files(
    output_root, tenant_id: str, run_id: str, run_view: dict, markdown: str
) -> None:
    """把报告写到 outputs/<tenant>/<run_id>/。数据库才是正式记录，本地是副本。"""

    root = output_root or project_root() / "outputs"
    directory = root / tenant_id / run_id
    try:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "report.md").write_text(markdown, encoding="utf-8")
        (directory / "run_view.json").write_text(
            json.dumps(run_view, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        raise EngineError(
            f"数据库已保存但本地文件写出失败：{directory}（{exc.strerror or exc}）"
        ) from exc
