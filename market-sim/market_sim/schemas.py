"""知识库的数据结构。

这些 pydantic 模型只描述“数据长什么样、怎样算合法”；
读文件、拼路径和把报错翻译成中文的工作放在 config.py。
"""

import json
import math
import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Stage(BaseModel):
    """买家浏览商品时经历的一个环节。"""

    model_config = ConfigDict(extra="allow")

    id: str
    name: str
    label: str
    description: str
    product_fields: list[str] = Field(min_length=1)


class PlatformConfig(BaseModel):
    """一个电商平台的规则和背景知识。"""

    model_config = ConfigDict(extra="allow")

    id: str
    name: str
    label: str
    currency: str
    market_context: str
    stages: list[Stage] = Field(min_length=1)
    persona_dimensions: dict[str, dict[str, float]]
    concern_topics: dict[str, str]

    @model_validator(mode="after")
    def check_platform_rules(self):
        # 这些规则跨多个字段，单靠字段类型表达不了，所以集中在这里检查。
        stage_ids = [stage.id for stage in self.stages]
        repeated = sorted({stage_id for stage_id in stage_ids if stage_ids.count(stage_id) > 1})
        if repeated:
            raise ValueError(f"环节 id 重复：{'、'.join(repeated)}")

        for stage in self.stages:
            if "internal" in stage.product_fields:
                raise ValueError(f"环节 {stage.id} 的 product_fields 不能包含 internal")

        for dimension, weights in self.persona_dimensions.items():
            if not weights:
                raise ValueError(f"人群维度 {dimension} 至少要有一个选项")
            for option, weight in weights.items():
                if weight < 0:
                    raise ValueError(f"人群维度 {dimension} 的选项 {option} 比例不能小于 0")
            total = sum(weights.values())
            if abs(total - 1) > 0.01:
                raise ValueError(f"人群维度 {dimension} 的比例加起来是 {total:.2f}，应该是 1")

        if "other" not in self.concern_topics:
            raise ValueError("concern_topics 必须包含 other，用来收纳无法分类的顾虑")

        return self


class SearchCard(BaseModel):
    """搜索结果页上那张商品卡片里的关键数字。"""

    model_config = ConfigDict(extra="allow")

    title: str
    price_usd: float = Field(gt=0)
    rating: float = Field(ge=0, le=5)
    review_count: int = Field(ge=0)


class Product(BaseModel):
    """一个商品的全部资料。未列出的分块原样保留。"""

    model_config = ConfigDict(extra="allow")

    product_id: str
    name: str = Field(min_length=1)
    fictional: bool
    category: str
    search_query: str
    search_card: SearchCard


class SimulationSettings(BaseModel):
    """一次模拟允许使用的人数、并发和费用确认阈值。"""

    model_config = ConfigDict(extra="allow")

    default_personas: int = Field(ge=1)
    max_personas: int = Field(ge=1)
    max_concurrency: int = Field(ge=1)
    confirm_if_cost_over_cny: float = Field(ge=0)

    @model_validator(mode="after")
    def check_persona_limit(self):
        if self.default_personas > self.max_personas:
            raise ValueError(
                f"default_personas（{self.default_personas}）不能大于 "
                f"max_personas（{self.max_personas}）"
            )
        return self


class TenantConfig(BaseModel):
    """一个租户（公司）的基础配置。模型和渠道等额外配置原样保留。"""

    model_config = ConfigDict(extra="allow")

    tenant_id: str
    display_name: str
    team_label: str
    platforms: list[str] = Field(min_length=1)
    simulation: SimulationSettings
    chat_retention_days: int = Field(default=90, ge=1, le=3650)


class Persona(BaseModel):
    """一个虚构模拟买家。"""

    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1)
    age: int = Field(ge=0, le=120)
    gender: str = ""
    location: str = ""
    occupation: str = ""
    household: str = ""
    income_band: str = ""
    price_sensitivity: int = Field(ge=1, le=5)
    unknown_brand_attitude: str = ""
    purchase_for: str = ""
    shopping_intent: str = ""
    motivation: str = ""
    use_scenario: str = ""
    must_haves: list[str] = Field(default_factory=list)
    deal_breakers: list[str] = Field(default_factory=list)
    budget_usd: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    review_reading_habit: str = ""
    segment_tags: list[str] = Field(default_factory=list)


class Concern(BaseModel):
    """买家的一条顾虑。"""

    model_config = ConfigDict(extra="allow")

    topic: str = Field(min_length=1)
    detail: str = ""
    severity: int = Field(ge=1, le=3)


class StageResult(BaseModel):
    """一个买家在一个浏览环节里的决定。"""

    model_config = ConfigDict(extra="allow")

    stage: str = Field(min_length=1, max_length=64)
    decision: Literal["continue", "leave"]
    leave_reason_topic: str | None = None
    reasoning: str = ""
    concerns: list[Concern] = Field(default_factory=list)
    unmet_needs: list[str] = Field(default_factory=list)
    positive_triggers: list[str] = Field(default_factory=list)
    purchase_intent: int = Field(ge=0, le=100)
    quote_en: str = ""
    quote_zh: str = ""

    @model_validator(mode="after")
    def check_leave_reason(self):
        # 报告需要归因，所以离开必须给出分类；继续时又不能带着“离开原因”误导统计。
        if self.decision == "leave" and not self.leave_reason_topic:
            raise ValueError("decision 是 leave 时必须填写 leave_reason_topic")
        if self.decision == "continue" and self.leave_reason_topic:
            raise ValueError("decision 是 continue 时不能填写 leave_reason_topic")
        return self


RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
TENANT_ID_TEXT = r"^[a-z0-9_]+$"
PRODUCT_ID_TEXT = r"^[a-z0-9]+(-[a-z0-9]+)*$"


def _ensure_utc(value: datetime | None, name: str) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise ValueError(f"{name} 必须带时区，统一使用 UTC")
    return value.astimezone(UTC) if value is not None else value


def _ensure_jsonable(value: Any, name: str) -> None:
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须只包含可 JSON 序列化的值") from exc
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{name} 里的数字必须是有限值")
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{name} 里的对象键必须是字符串")
            _ensure_jsonable(child, name)
    elif isinstance(value, list):
        for child in value:
            _ensure_jsonable(child, name)
    else:
        raise ValueError(f"{name} 必须只包含 JSON 基本类型")


class SimulationRun(BaseModel):
    """一次完整或进行中的模拟运行。"""

    model_config = ConfigDict(extra="allow")

    run_id: str = Field(pattern=RUN_ID_PATTERN, max_length=64)
    tenant_id: str = Field(pattern=TENANT_ID_TEXT, max_length=64)
    product_id: str = Field(pattern=PRODUCT_ID_TEXT, max_length=128)
    platform_id: str = Field(pattern=TENANT_ID_TEXT, max_length=64)
    question: str = ""
    status: Literal["queued", "running", "completed", "failed"]
    n_personas: int = Field(ge=1)
    overrides: dict[str, Any] = Field(default_factory=dict)
    personas: list[Persona] = Field(default_factory=list)
    journeys: dict[str, list[StageResult]] = Field(default_factory=dict)
    stats: dict[str, Any] = Field(default_factory=dict)
    analysis: dict[str, Any] = Field(default_factory=dict)
    usage: dict[str, Any] = Field(default_factory=dict)
    errors: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None = None

    @field_validator("created_at", "updated_at", "finished_at")
    @classmethod
    def check_timezone(cls, value: datetime | None):
        return _ensure_utc(value, "时间字段")

    @model_validator(mode="after")
    def check_run_consistency(self):
        if self.updated_at < self.created_at:
            raise ValueError("updated_at 不能早于 created_at")
        if self.finished_at is not None and self.finished_at < self.created_at:
            raise ValueError("finished_at 不能早于 created_at")
        if self.status in {"completed", "failed"} and self.finished_at is None:
            raise ValueError("completed/failed 状态必须有 finished_at")
        persona_ids = [persona.id for persona in self.personas]
        if len(persona_ids) != len(set(persona_ids)):
            raise ValueError("personas 里的 id 不能重复")
        unknown = sorted(set(self.journeys) - set(persona_ids))
        if unknown:
            raise ValueError(f"journeys 包含不存在的人设 id：{'、'.join(unknown)}")
        for name in ["overrides", "stats", "analysis", "usage", "errors"]:
            _ensure_jsonable(getattr(self, name), name)
        return self


class Knowledge(BaseModel):
    """一个租户运行时需要的全部背景资料。"""

    tenant: TenantConfig
    platforms: dict[str, PlatformConfig]
    products: dict[str, Product]
