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


def dimension_coverage(personas: list, platform) -> dict:
    """五个分层维度的取值覆盖率：抽样人群覆盖了配置里多少种取值。

    分母是平台配置里该维度的取值个数，分子是实际人群里出现的取值个数。
    20 人独立抽样本来就不可能均匀，覆盖率只是「人群是不是都挤在一格」的体检。
    """

    from market_sim.core.personas import REQUIRED_DIMENSIONS

    report = {}
    for dimension in REQUIRED_DIMENSIONS:
        configured = set((platform.persona_dimensions.get(dimension) or {}).keys())
        if not configured:
            continue
        seen = {str(getattr(persona, dimension, "")) for persona in personas}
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
    # 覆盖率需要人设对象而不是引文：从数据库读回这次运行的人设。
    coverage = {}
    try:
        from market_sim.config import load_knowledge
        from market_sim.db import create_db_engine, init_db, load_report
        from market_sim.schemas import Persona

        engine = create_db_engine()
        init_db(engine)
        report = load_report(engine, "demo_company", run["run_id"])
        personas = [Persona.model_validate(p) for p in report["structured"].get("personas", [])]
        platform = load_knowledge("demo_company").platforms["amazon_us"]
        coverage = dimension_coverage(personas, platform)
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
