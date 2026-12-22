"""区分度实验：商品变差后，买家行为必须跟着变差。

这是「模拟有没有意义」的最根本检验：如果商品变贵变差之后下单率不变，
说明买家只是在随机演戏，整个工具没有价值。
做法：同一批配置跑两次——原版一次、降级版一次（涨价 50% + 评分降低），
对比下单率。原版必须显著更高。
"""

import sys

from scripts.eval_common import cli_main, run_and_collect

THRESHOLD_PP = 0.15  # 下单率差距阈值：15 个百分点


def passes_discrimination(rate_original: float, rate_degraded: float) -> bool:
    """原版下单率至少比降级版高 15 个百分点才算通过。

    注意方向：降级版反而更高（负数差距）绝不能过——那说明买家根本不看商品。
    """
    return rate_original - rate_degraded >= THRESHOLD_PP


def _degraded_overrides() -> dict:
    """构造「变差版」商品：涨价 50%、评分降到 3.5。只改内存副本。"""
    from market_sim.config import load_knowledge

    knowledge = load_knowledge("demo_company")
    product = knowledge.products["pulppal-juicer"]
    return {
        "search_card": {
            "price_usd": round(product.search_card.price_usd * 1.5, 2),
            "rating": 3.5,
        }
    }


def run_discrimination(
    fake_llm: bool = False, n: int = 20, seed: int | None = None, llm_mode=None
) -> dict:
    mode = llm_mode or ("fake" if fake_llm else "real")
    original = run_and_collect(llm_mode=mode, n=n, seed=seed, tag="original")
    degraded = run_and_collect(
        llm_mode=mode, n=n, seed=seed, product_overrides=_degraded_overrides(), tag="degraded"
    )
    result = {
        "experiment": "discrimination",
        "llm_mode": mode,
        "n": n,
        "original": original["run_id"],
        "degraded": degraded["run_id"],
        "purchase_rate_original": original["purchase_rate"],
        "purchase_rate_degraded": degraded["purchase_rate"],
        "passed": passes_discrimination(original["purchase_rate"], degraded["purchase_rate"]),
        "detail": {"original": original, "degraded": degraded},
    }
    return result


def main() -> int:
    return cli_main("discrimination", run_discrimination)


if __name__ == "__main__":
    sys.exit(main())
