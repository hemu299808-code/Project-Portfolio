"""评估实验的公共件：费用预估、运行入口、结果落盘。

四个实验脚本（区分度/重复性/多样性/太好说话）共用这一套，
保证「先预估、同意后、才花钱」的纪律在每个实验里都一致。
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from market_sim.config import project_root
from market_sim.core.cost import load_pricing


def estimate_tokens(n: int, runs: int, pricing: dict) -> tuple[int, int]:
    """按经验值粗估（n 人 × runs 次运行）的总 token。宁可高估。"""
    per = pricing.get("per_persona_tokens") or {}
    per_in = per.get("input", 15000)
    per_out = per.get("output", 1500)
    # 人设和分析的开销摊进每买家经验值里，不再单独估。
    return per_in * n * runs, per_out * n * runs


def eval_plan_only(experiment: str, n: int, runs: int) -> str:
    """只生成预估说明，绝不调用任何模型——dry-run 的零花费靠这个保证。

    返回中文文本，包含预估 token 和折算费用（或如实说估不出来）。
    """
    pricing = load_pricing()
    est_in, est_out = estimate_tokens(n, runs, pricing)
    lines = [
        f"实验「{experiment}」计划：每次 {n} 位买家 × {runs} 次运行。",
        f"预估消耗：输入约 {est_in / 10000:.0f} 万 token / 输出约 {est_out / 1000:.0f} 千 token。",
    ]
    # 费用折算需要知道用哪个模型；模型在租户配置和 .env 里，这里按配置读。
    try:
        from market_sim.config import resolve_llm_settings

        model = resolve_llm_settings("simulate").model
    except Exception:  # noqa: BLE001 —— 预估阶段配置问题不挡路，正式跑会报
        model = None
    prices = (pricing.get("models") or {}).get(model or "")
    if prices is not None:
        cost = (
            est_in / 1_000_000 * prices["input_per_million"]
            + est_out / 1_000_000 * prices["output_per_million"]
        )
        if cost == 0:
            lines.append(f"费用预估：¥0.00（{model} 是免费模型；仍有限速限量，请控制次数）。")
        else:
            lines.append(f"费用预估：约 ¥{cost:.2f}（按 eval_pricing.yaml 里 {model} 的单价）。")
    else:
        lines.append(
            f"费用预估：eval_pricing.yaml 没有 {model or '当前模型'} 的单价，请查官方价格页。"
        )
    lines.append("确认执行请加 --yes；不加 --yes 时本脚本只做这页预估，不调用任何模型。")
    return "\n".join(lines)


def run_and_collect(
    *,
    llm_mode: str,
    n: int,
    seed: int | None,
    product_overrides: dict | None = None,
    output_root: Path | None = None,
    tag: str = "",
) -> dict:
    """跑一次模拟并抽出评估需要的指标。真实模式的花费在这一步发生。

    返回：run_id、purchased、n_valid、下单率、top 离开原因、全部原声引文。
    """
    from market_sim.core.pipeline import run_simulation

    run = run_simulation(
        "demo_company",
        "pulppal-juicer",
        "amazon_us",
        n,
        seed=seed,
        llm_mode=llm_mode,
        product_overrides=product_overrides,
        output_root=output_root,
    )
    stats = run.stats
    # stats 里没有 n_valid 键——有效人数要用 valid_persona_ids 数出来。
    n_valid = len(stats.get("valid_persona_ids", []))
    purchased = stats.get("purchased", 0)
    quotes = []
    for steps in run.journeys.values():
        for step in steps:
            quote = getattr(step, "quote_zh", "") or ""
            if quote.strip():
                quotes.append(quote.strip())
    leave = stats.get("leave_reasons") or []
    if isinstance(leave, dict):
        top = sorted(leave.items(), key=lambda kv: -kv[1])[:3]
        top_reasons = [k for k, _ in top]
    else:
        top_reasons = [item["topic"] for item in leave[:3]]
    return {
        "run_id": run.run_id,
        "tag": tag,
        "purchased": purchased,
        "n_valid": n_valid,
        "purchase_rate": purchased / n_valid if n_valid else 0.0,
        "top_reasons": top_reasons,
        "quotes": quotes,
        "token_usage": stats.get("token_usage", {}),
    }


def write_eval_result(name: str, result: dict) -> Path:
    """评估结果存 outputs/eval/，附时间戳；这是 EVAL.md 的原始证据。"""
    directory = project_root() / "outputs" / "eval"
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"{name}_{stamp}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def require_yes(yes: bool, experiment: str, n: int, runs: int) -> bool:
    """统一的防误花钱闸门。返回 True 表示继续执行，False 表示只打印了预估。"""
    if yes:
        return True
    print(eval_plan_only(experiment, n, runs))
    return False


def cli_main(experiment: str, runner, argv: list[str] | None = None) -> int:
    """各实验脚本的统一入口：--n --runs --seed --fake-llm --yes。"""
    import argparse

    parser = argparse.ArgumentParser(description=f"{experiment} 评估实验")
    parser.add_argument("--n", type=int, default=20, help="每次运行的买家数")
    parser.add_argument("--runs", type=int, default=2, help="运行次数（视实验而定）")
    parser.add_argument("--seed", type=int, default=None, help="随机种子")
    parser.add_argument("--fake-llm", action="store_true", help="离线台架验证（不花钱）")
    parser.add_argument("--yes", action="store_true", help="确认要花真实 API 的钱")
    args = parser.parse_args(argv)

    llm_mode = "fake" if args.fake_llm else "real"
    if llm_mode == "real" and not require_yes(args.yes, experiment, args.n, args.runs):
        return 1
    result = runner(llm_mode=llm_mode, n=args.n, seed=args.seed)
    path = write_eval_result(experiment, result)
    print(f"评估结果已保存：{path}")
    print(
        json.dumps({k: v for k, v in result.items() if k != "quotes"}, ensure_ascii=False, indent=2)
    )
    return 0


if __name__ == "__main__":  # 直接运行时只打印预估，永远不花钱
    print(eval_plan_only("demo", 20, 2))
    sys.exit(0)
