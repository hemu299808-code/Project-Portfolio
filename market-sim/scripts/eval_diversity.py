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


def run_diversity(
    fake_llm: bool = False, n: int = 20, seed: int | None = None, llm_mode=None
) -> dict:
    mode = llm_mode or ("fake" if fake_llm else "real")
    run = run_and_collect(llm_mode=mode, n=n, seed=seed, tag="diversity")
    similarity = max_quote_similarity(run["quotes"])
    return {
        "experiment": "diversity",
        "llm_mode": mode,
        "n": n,
        "run_id": run["run_id"],
        "quote_count": len(run["quotes"]),
        "max_similarity": round(similarity, 4),
        "passed": similarity < SIMILARITY_LIMIT,
        "purchase_rate": run["purchase_rate"],
        "too_easy_warning": run["purchase_rate"] > 0.5,
        "detail": {"run": {k: v for k, v in run.items() if k != "quotes"}},
    }


def main() -> int:
    return cli_main("diversity", run_diversity)


if __name__ == "__main__":
    sys.exit(main())
