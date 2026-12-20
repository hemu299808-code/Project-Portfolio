"""知识库的数据结构。

这些 pydantic 模型只描述“数据长什么样、怎样算合法”；
读文件、拼路径和把报错翻译成中文的工作放在 config.py。
"""

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class Knowledge(BaseModel):
    """一个租户运行时需要的全部背景资料。"""

    tenant: TenantConfig
    platforms: dict[str, PlatformConfig]
    products: dict[str, Product]
