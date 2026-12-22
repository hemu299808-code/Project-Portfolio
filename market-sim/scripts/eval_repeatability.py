"""重复性实验：同样的配置跑两次，结论不能翻脸。

模拟有随机性（不同 seed），单次结果可能是运气。如果两次运行的主要离开原因
完全对不上，说明结果 Noise 太大，不能拿来做决策依据。
判据：两次运行的 Top3 离开原因至少重合 2 个。
"""

import sys

from scripts.eval_common import cli_main, run_and_collect

MIN_OVERLAP = 2  # Top3 里至少重合 2 个


def top_reasons_overlap(reasons1: list[str], reasons2: list[str]) -> int:
    """两组离开原因的重合个数。顺序不重要，看的是「同一些原因」。"""
    return len(set(reasons1) & set(reasons2))


def run_repeatability(
    fake_llm: bool = False, n: int = 20, seed: int | None = None, llm_mode=None
) -> dict:
    mode = llm_mode or ("fake" if fake_llm else "real")
    # 两次运行用不同 seed：测的正是「随机扰动下结论稳不稳」。
    seed1 = seed if seed is not None else 101
    seed2 = seed1 + 1
    run1 = run_and_collect(llm_mode=mode, n=n, seed=seed1, tag="run1")
    run2 = run_and_collect(llm_mode=mode, n=n, seed=seed2, tag="run2")
    overlap = top_reasons_overlap(run1["top_reasons"], run2["top_reasons"])
    return {
        "experiment": "repeatability",
        "llm_mode": mode,
        "n": n,
        "run1": run1["run_id"],
        "run2": run2["run_id"],
        "top_reasons_run1": run1["top_reasons"],
        "top_reasons_run2": run2["top_reasons"],
        "overlap": overlap,
        "passed": overlap >= MIN_OVERLAP,
        "detail": {"run1": run1, "run2": run2},
    }


def main() -> int:
    return cli_main("repeatability", run_repeatability)


if __name__ == "__main__":
    sys.exit(main())
