"""接口请求体的 pydantic 模型。

响应直接返回 dict（形状已由 types.ts / B3a 的 run_view 固定），
只有请求体需要校验，所以模型很少。
"""

from pydantic import BaseModel, Field


class BriefRequest(BaseModel):
    """POST /api/briefs 的请求体：用户的一句话问题。"""

    question: str = Field(max_length=2000)


class RunRequest(BaseModel):
    """POST /api/runs 的请求体：一份模拟简报（和前端 types.ts 的 Brief 一致）。

    compare 在 B3b 必须为 None——对照实验还没有实现，
    悄悄忽略比明确拒绝更危险，所以在路由里单独检查。
    """

    product_id: str = Field(max_length=128)
    platform_id: str = Field(max_length=64)
    questions: list[str] = Field(default_factory=list)
    n_personas: int
    compare: dict | None = None
