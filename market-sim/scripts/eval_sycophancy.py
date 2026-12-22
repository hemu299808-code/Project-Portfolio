"""太好说话检查：模型是不是谁来都买。

原版下单率超过 50% 判定模型过于乐观——真实电商详情页转化率远没这么高。
判据是一次原版运行的下单率；默认复用数据库里最近一次原版运行，
只有明确要求时才新跑（--fresh），因为这不是需要新鲜数据才能回答的问题。

超过阈值的处理流程（本阶段未触发）：调提示词强调价格敏感和犹豫习惯，
重跑并记录迭代，每次迭代花费记账。见 docs/EVAL.md 第 4 节。
"""

import sys

from scripts.eval_common import cli_main, run_and_collect

TOO_EASY_THRESHOLD = 0.5


def check_too_easy(purchase_rate: float) -> bool:
    """True = 太好说话（不健康的信号）。"""
    return purchase_rate > TOO_EASY_THRESHOLD


def latest_original_rate() -> dict:
    """从数据库找最近一次原版（非降级）运行，读下单率。"""
    from market_sim.db import create_db_engine, init_db, list_runs, load_report

    engine = create_db_engine()
    init_db(engine)
    for run in list_runs(engine, "demo_company"):
        # 测试台架的 fake 运行（n=1/2/3）也会进这个库——它们不是真实行为的证据。
        # 真实的评估运行都是 n=20，用 10 作为分界，宁可漏掉也不拿赝品。
        if (run.get("n_personas") or 0) < 10:
            continue
        try:
            report = load_report(engine, "demo_company", run["run_id"])
        except Exception:  # noqa: BLE001 —— 还在跑的 run 没有报告，跳过
            continue
        s = report["structured"]
        if not s.get("n_personas"):
            continue  # running 状态的最小记录，还没有统计
        # 降级版价格不是 39.99，跳过——它不是「原版」证据。
        if s["product"].get("price_usd") != 39.99:
            continue
        rate = s["purchased"] / s["n_personas"] if s["n_personas"] else 0
        return {
            "run_id": run["run_id"],
            "purchase_rate": rate,
            "purchased": s["purchased"],
            "n": s["n_personas"],
        }
    return {}


def run_sycophancy(
    fake_llm: bool = False, n: int = 20, seed: int | None = None, llm_mode=None
) -> dict:
    mode = llm_mode or ("fake" if fake_llm else "real")
    if mode == "fake":
        # fake 台架验证必须真跑（离线无成本）。
        run = run_and_collect(llm_mode="fake", n=n, seed=seed, tag="sycophancy")
        rate = run["purchase_rate"]
        source = run["run_id"]
    else:
        evidence = latest_original_rate()
        if not evidence:
            return {"experiment": "sycophancy", "error": "数据库里没有原版运行可复用"}
        rate = evidence["purchase_rate"]
        source = evidence["run_id"]
    return {
        "experiment": "sycophancy",
        "llm_mode": mode,
        "source_run": source,
        "purchase_rate": rate,
        "too_easy": check_too_easy(rate),
        "passed": not check_too_easy(rate),
        "note": "下单率 >50% 判太好说话；本次复用已有原版运行，未额外调用模型",
    }


def main() -> int:
    return cli_main("sycophancy", run_sycophancy)


if __name__ == "__main__":
    sys.exit(main())
