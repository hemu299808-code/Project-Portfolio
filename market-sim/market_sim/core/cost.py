"""花费估算：token 数 × 单价 = 人民币。

单价全部来自 eval_pricing.yaml 配置文件，代码里不硬编码任何价格——
价格变得快，硬编码一定过期；查不到就老实说查不到。
"""

from pathlib import Path

import yaml

from market_sim.config import project_root


def compute_cost_cny(
    input_tokens: int,
    output_tokens: int,
    *,
    input_price: float,
    output_price: float,
) -> float:
    """按「元/百万 token」单价计算花费（元）。"""
    return input_tokens / 1_000_000 * input_price + output_tokens / 1_000_000 * output_price


def load_pricing(path: Path | None = None) -> dict:
    """读取 eval_pricing.yaml；文件不存在时返回空配置（花费显示为未知）。"""
    path = path or project_root() / "eval_pricing.yaml"
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def format_cost_line(
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    *,
    pricing: dict,
) -> str:
    """生成报告里的一行花费说明。三种情况：

    - 没跑（老数据/无用量）：说明无用量记录；
    - 模型没配单价：如实说「未配置单价」，绝不瞎编数字；
    - 都有：给出折算人民币（保留两位小数）。
    """
    if input_tokens is None or output_tokens is None:
        return f"模型：{model}；本次运行没有 token 用量记录（老数据）"
    prices = (pricing.get("models") or {}).get(model)
    if not prices:
        return (
            f"模型：{model}；输入 {input_tokens} token / 输出 {output_tokens} token；"
            "未配置单价，请查官方价格页"
        )
    cost = compute_cost_cny(
        input_tokens,
        output_tokens,
        input_price=prices["input_per_million"],
        output_price=prices["output_per_million"],
    )
    return (
        f"模型：{model}；输入 {input_tokens} token / 输出 {output_tokens} token；"
        f"约 ¥{cost:.2f}（按 eval_pricing.yaml 单价折算）"
    )
