"""人设生成：分层维度由代码抽样，细节由模型补全。

为什么不能把人群比例也交给模型？因为模型倾向于生成"理想用户"，
比例完全不可控。所以五个分层维度（年龄区间、收入档、价格敏感度、
为谁购买、购买意愿）由代码按平台配置的权重抽样，模型只能在约束里
补全姓名、职业、动机等细节；就算模型偷改分层字段，代码也会用骨架
原值覆盖回来。
"""

import random
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from market_sim.config import PlatformConfig
from market_sim.core.errors import EngineError
from market_sim.llm.json_client import chat_json
from market_sim.llm.prompts import dump_json, load_prompt_sections, render_prompt
from market_sim.schemas import Persona

REQUIRED_DIMENSIONS = [
    "age_band",
    "income_band",
    "price_sensitivity",
    "purchase_for",
    "shopping_intent",
]

VALID_READING_HABITS = {"skim", "normal", "deep"}

# 每批最多生成几个人设。依据：3 人短输出实测一次成功，20 人长输出连续失败；
# 5 是「输出够短、调用不太多」的折中。
PERSONA_BATCH_SIZE = 5


def sample_persona_skeletons(platform: PlatformConfig, n: int, seed: int) -> list[dict]:
    """按平台配置的权重独立抽样 n 个人设骨架。

    配置里没有联合分布，所以代码不能自行编造维度之间的相关性；
    每个维度独立抽。同一个 platform + n + seed 必须得到完全相同的骨架。
    """

    missing = [name for name in REQUIRED_DIMENSIONS if name not in platform.persona_dimensions]
    if missing:
        raise EngineError(f"平台 {platform.id} 缺少人群维度：{'、'.join(missing)}")

    rng = random.Random(seed)
    skeletons = []
    for index in range(1, n + 1):
        skeleton: dict[str, Any] = {"id": f"P{index:02d}"}
        for dimension in REQUIRED_DIMENSIONS:
            weights = platform.persona_dimensions[dimension]
            options = list(weights)
            values = [weights[option] for option in options]
            picked = rng.choices(options, weights=values, k=1)[0]
            skeleton[dimension] = int(picked) if dimension == "price_sensitivity" else picked
        skeletons.append(skeleton)
    return skeletons


class _LoosePersona(BaseModel):
    """模型补全人设的中间结构。

    分层维度字段故意宽松（允许缺失、允许类型不严）：这些值反正要由代码
    用骨架覆盖，模型填错不值得浪费一次重试。其余必填字段保持严格，
    因为姓名、年龄这些只能来自模型。
    """

    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    age: int = Field(ge=0, le=120)
    gender: str = ""
    location: str = ""
    occupation: str = ""
    household: str = ""
    unknown_brand_attitude: str = ""
    motivation: str = ""
    use_scenario: str = ""
    must_haves: list[str] = Field(default_factory=list)
    deal_breakers: list[str] = Field(default_factory=list)
    budget_usd: float | None = None
    review_reading_habit: str = ""


class _PersonaBatch(BaseModel):
    model_config = ConfigDict(extra="allow")

    personas: list[_LoosePersona]


def _age_matches_band(age: int, age_band: str) -> bool:
    """检查年龄和年龄段是否大致一致；认不出的自定义年龄段跳过检查。"""

    match = re.fullmatch(r"(\d+)-(\d+)", age_band)
    if match:
        return int(match.group(1)) <= age <= int(match.group(2))
    plus = re.fullmatch(r"(\d+)\+", age_band)
    if plus:
        return age >= int(plus.group(1))
    return True


def generate_personas(platform, product, n, seed, llm_client) -> list[Persona]:
    """抽样骨架并让模型补全，返回 n 个严格的 Persona。

    分批生成，每批最多 PERSONA_BATCH_SIZE 个。实测证据：n=20 一次生成要
    输出 3600+ token，Qwen3-8B 连续三次失败（裸数组、长 JSON 中间语法错误、
    65+ 年龄段写 63 岁）；n=3 的短输出一次就成功。小模型扛不住长输出，
    那就把任务切小——这是让任务适配模型能力，不是放松校验：
    每一批仍然过完整的 validate。n<=5 时仍是一次调用，行为和老版本一致。
    """

    skeletons = sample_persona_skeletons(platform, n, seed)
    sections = load_prompt_sections("persona_generator.md")
    system = render_prompt(
        sections["系统提示词"],
        {
            "platform_name": platform.name,
            "market_description": getattr(platform, "market_description", platform.name),
            "search_query": product.search_query,
        },
    )

    skeleton_by_id = {skeleton["id"]: skeleton for skeleton in skeletons}
    personas = []
    for batch_start in range(0, n, PERSONA_BATCH_SIZE):
        batch_skeletons = skeletons[batch_start : batch_start + PERSONA_BATCH_SIZE]
        batch_n = len(batch_skeletons)
        batch_ids = {skeleton["id"] for skeleton in batch_skeletons}

        def validate_batch(batch: _PersonaBatch, batch_n=batch_n, batch_ids=batch_ids) -> None:
            if len(batch.personas) != batch_n:
                raise ValueError(f"人设数量应该是 {batch_n} 个")
            seen = set()
            for item in batch.personas:
                if item.id in seen:
                    raise ValueError("人设 id 重复")
                seen.add(item.id)
                if item.id not in batch_ids:
                    raise ValueError("人设 id 和骨架对不上")
                skeleton = skeleton_by_id[item.id]
                if item.review_reading_habit not in VALID_READING_HABITS:
                    raise ValueError("review_reading_habit 必须是 skim/normal/deep")
                if not _age_matches_band(item.age, str(skeleton["age_band"])):
                    raise ValueError("年龄和骨架的年龄段不一致")
            if seen != batch_ids:
                raise ValueError("人设 id 没有和骨架一一对应")

        user = render_prompt(
            sections["用户消息"],
            {"n": batch_n, "skeletons_json": dump_json(batch_skeletons)},
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

        # max_tokens 按批内人数缩放：实测 3 个人设约 684 token 输出，
        # 写死固定值时长输出会在 JSON 中途被截断，重试多少次都是坏 JSON。
        scaled_max_tokens = min(4096, 1024 + batch_n * 350)

        result = chat_json(
            llm_client,
            messages,
            _PersonaBatch,
            validate=validate_batch,
            max_tokens=scaled_max_tokens,
        )

        for item in result.value.personas:
            data = item.model_dump()
            skeleton = skeleton_by_id[item.id]
            # 不信任模型对分层维度的输出：一律用骨架原值覆盖/补回。
            for dimension in REQUIRED_DIMENSIONS:
                data[dimension] = skeleton[dimension]
            personas.append(Persona.model_validate(data))
    return personas
