"""多样性实验：买家不能是复读机。

如果 20 个买家说出来的话大同小异，所谓「模拟人群」只是同一个人复印了 20 份。
做法：收集一次运行里全部买家原声，两两算相似度，取最大值。
判据：最大相似度低于 0.85（超过就是复读机警报）。

「太好说话」检查也放这个文件附近的概念里——下单率超过 50% 要在结论里提示
样本可能过于乐观（见 EVAL.md 的记录口径）。
"""

import sys
from difflib import SequenceMatcher

from scripts.eval_common import cli_main, run_and_collect

SIMILARITY_LIMIT = 0.85


def max_quote_similarity(quotes: list[str]) -> float:
    """引文集里的最大两两相似度（0~1）。少于 2 条返回 0。

    用 difflib 的字符级比率：不依赖外部模型，离线可复现；
    它抓不住「换说法的同义」，但对「几乎复制粘贴」足够灵敏——
    复读机检查的正是后者。
    """
    worst = 0.0
    for i in range(len(quotes)):
        for j in range(i + 1, len(quotes)):
            ratio = SequenceMatcher(None, quotes[i], quotes[j]).ratio()
            worst = max(worst, ratio)
    return worst


def dimension_coverage(skeletons: list[dict], platform) -> dict:
    """五个分层维度的取值覆盖率：抽样人群覆盖了配置里多少种取值。

    分母是平台配置里该维度的取值个数，分子是实际人群里出现的取值个数。
    注意必须用骨架（分层抽样的原始输出）而不是报告里的展示版人设——
    后者存的是给前端看的 *_label 文案，原始取值根本不在里面。
    反正骨架完全决定分层取值（模型输出会被骨架覆盖），用骨架算一字不差。
    """

    from market_sim.core.personas import REQUIRED_DIMENSIONS

    report = {}
    for dimension in REQUIRED_DIMENSIONS:
        configured = set((platform.persona_dimensions.get(dimension) or {}).keys())
        if not configured:
            continue
        seen = {str(skeleton.get(dimension, "")) for skeleton in skeletons}
        covered = len(configured & seen)
        report[dimension] = {
            "covered": covered,
            "total": len(configured),
            "ratio": covered / len(configured) if configured else 0,
        }
    return report


def run_diversity(
    fake_llm: bool = False, n: int = 20, seed: int | None = None, llm_mode=None
) -> dict:
    mode = llm_mode or ("fake" if fake_llm else "real")
    run = run_and_collect(llm_mode=mode, n=n, seed=seed, tag="diversity")
    similarity = max_quote_similarity(run["quotes"])
    # 覆盖率用骨架重算：分层取值完全由骨架决定（模型输出会被覆盖），
    # 而骨架是 platform + n + seed 的纯函数——重算和重新生成一字不差，
    # 不花 token 也不依赖数据库里展示版人设的字段形状。
    coverage = {}
    try:
        from market_sim.config import load_knowledge
        from market_sim.core.personas import sample_persona_skeletons

        platform = load_knowledge("demo_company").platforms["amazon_us"]
        effective_seed = seed if seed is not None else int(run["run_id"][-12:], 16)
        skeletons = sample_persona_skeletons(platform, n, effective_seed)
        coverage = dimension_coverage(skeletons, platform)
    except Exception as exc:  # noqa: BLE001 —— 覆盖率算不出来不挡主指标
        coverage = {"error": f"覆盖率计算失败：{type(exc).__name__}"}
    return {
        "experiment": "diversity",
        "llm_mode": mode,
        "n": n,
        "run_id": run["run_id"],
        "quote_count": len(run["quotes"]),
        "max_similarity": round(similarity, 4),
        "dimension_coverage": coverage,
        "coverage_passed": all(
            item.get("ratio", 0) >= 0.6
            for item in coverage.values()
            if isinstance(item, dict) and "ratio" in item
        )
        if coverage and "error" not in coverage
        else None,
        "passed": similarity < SIMILARITY_LIMIT,
        "purchase_rate": run["purchase_rate"],
        "too_easy_warning": run["purchase_rate"] > 0.5,
        "detail": {"run": {k: v for k, v in run.items() if k != "quotes"}},
    }


def main() -> int:
    return cli_main("diversity", run_diversity)


if __name__ == "__main__":
    sys.exit(main())
