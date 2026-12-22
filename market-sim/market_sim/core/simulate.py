"""购物模拟：每个买家按平台环节逐个浏览，决定继续还是离开。

每个买家用同一段多轮对话扮演：system 里是他的人设，每轮追加一个环节的
商品信息和模型的决定。这样模型在第 4 轮做决定时，能"记得"前面看到了什么。

两层重试不要混淆：
- chat_json 内部：JSON 坏了最多反馈重试 2 次（总共 3 次调用）；
- simulate_all 外层：整个买家失败（例如连续坏 JSON）最多完整重来 2 次，
  每次都从第一个环节重新开始，不能把半条旅程拼起来。
合法的 leave 是买家的决定，绝不是失败，不能为了提高购买率而重跑。
"""

import asyncio

from market_sim.config import PlatformConfig, Product, get_stage_view
from market_sim.core.errors import EngineError
from market_sim.llm.json_client import chat_json
from market_sim.llm.prompts import (
    dump_json,
    load_prompt_sections,
    render_concern_topics,
    render_prompt,
)
from market_sim.schemas import Persona, StageResult

LAST_STAGE_NOTE = "这是最后一步：continue 表示你下单购买，leave 表示放弃购买。"


def build_shopper_system_prompt(persona: Persona, platform: PlatformConfig) -> str:
    """组装单个买家的 system 提示词。"""

    sections = load_prompt_sections("shopper_simulator.md")
    return render_prompt(
        sections["系统提示词"],
        {
            "platform_name": platform.name,
            "persona_json": dump_json(persona.model_dump(mode="json")),
            "concern_topics": render_concern_topics(platform.concern_topics),
            "market_context": platform.market_context,
        },
    )


def build_stage_message(
    product: Product,
    platform: PlatformConfig,
    stage,
    stage_index: int,
) -> str:
    """组装一个环节的用户消息；商品数据只取这个环节能看到的分块。"""

    sections = load_prompt_sections("shopper_simulator.md")
    template = sections.get("环节消息（每个环节发送一次）")
    if template is None:
        raise EngineError("shopper_simulator.md 缺少「环节消息」段落")
    view = get_stage_view(product, platform, stage.id)
    is_last = stage_index == len(platform.stages)
    return render_prompt(
        template,
        {
            "stage_index": stage_index,
            "stage_total": len(platform.stages),
            "stage_id": stage.id,
            "stage_name": stage.name,
            "stage_description": stage.description,
            "stage_data": dump_json(view),
            "last_stage_note": LAST_STAGE_NOTE if is_last else "",
        },
    )


def simulate_persona(persona, product, platform, llm_client) -> list[StageResult]:
    """模拟一个买家走完全部环节（或在中途离开），返回他的旅程。"""

    topics = set(platform.concern_topics)
    messages = [{"role": "system", "content": build_shopper_system_prompt(persona, platform)}]
    journey: list[StageResult] = []

    for index, stage in enumerate(platform.stages, start=1):
        user_message = build_stage_message(product, platform, stage, index)
        messages.append({"role": "user", "content": user_message})

        def validate_result(result: StageResult, stage_id=stage.id) -> None:
            if result.stage != stage_id:
                raise ValueError(f"stage 应该是 {stage_id}")
            for concern in result.concerns:
                if concern.topic not in topics:
                    raise ValueError("concern topic 不在平台分类表中")
            if result.leave_reason_topic is not None and result.leave_reason_topic not in topics:
                raise ValueError("leave_reason_topic 不在平台分类表中")

        result = chat_json(
            llm_client,
            messages,
            StageResult,
            validate=validate_result,
            max_tokens=1024,
        )
        journey.append(result.value)
        # 只把合法输出追加进扮演记忆；纠错过程留在 chat_json 的临时对话里。
        messages.append({"role": "assistant", "content": result.content})
        if result.value.decision == "leave":
            break
    return journey


def _simulate_with_retries(persona, product, platform, llm_client) -> list[StageResult]:
    """单个买家整体失败时完整重试，最多 3 次尝试；每次都从第一个环节重来。"""

    last_error: Exception | None = None
    for _attempt in range(3):
        try:
            return simulate_persona(persona, product, platform, llm_client)
        except Exception as exc:  # noqa: BLE001 —— 任何失败都不能拖垮其他买家
            last_error = exc
    raise EngineError(f"模拟买家 {persona.id} 连续 3 次失败") from last_error


async def simulate_all(
    personas, product, platform, llm_client, max_concurrency, progress_callback=None
) -> tuple[dict[str, list[StageResult]], list[dict]]:
    """并发模拟一批买家，返回（按输入顺序的旅程字典, 错误列表）。

    单个买家失败不影响其他人：失败写入 errors，能跑完多少就跑完多少。
    progress_callback 可选：每结束一个买家（含失败）调用一次 (done, total)，
    用来给网页汇报进度。回调里出错不能影响模拟本身。
    """

    if not 1 <= max_concurrency <= 20:
        raise EngineError(f"并发数必须在 1 到 20 之间，实际是 {max_concurrency}")

    semaphore = asyncio.Semaphore(max_concurrency)
    total = len(personas)
    done = 0

    def report_progress():
        # 进度回调是网页接口塞进来的外部代码，出错不能拖垮模拟。
        if progress_callback is None:
            return
        try:
            progress_callback(done, total)
        except Exception:  # noqa: BLE001 —— 进度汇报失败无所谓
            pass

    async def run_one(persona):
        async with semaphore:
            # fake client 是同步函数；用 to_thread 避免阻塞事件循环。
            return await asyncio.to_thread(
                _simulate_with_retries, persona, product, platform, llm_client
            )

    async def run_guarded(persona):
        nonlocal done
        try:
            return persona.id, await run_one(persona), None
        except Exception as exc:  # noqa: BLE001 —— 收集而不是抛出
            message = str(exc)[:120] if str(exc) else "未知错误"
            return persona.id, None, {"persona_id": persona.id, "stage": None, "message": message}
        finally:
            done += 1
            report_progress()

    results = await asyncio.gather(*(run_guarded(persona) for persona in personas))

    journeys: dict[str, list[StageResult]] = {}
    errors: list[dict] = []
    # gather 保持输入顺序，所以这里按输入顺序组装，结果和并发完成顺序无关。
    for persona_id, journey, error in results:
        if journey is not None:
            journeys[persona_id] = journey
        if error is not None:
            errors.append(error)
    return journeys, errors
