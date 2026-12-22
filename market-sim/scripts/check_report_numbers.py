"""数字一致性检查脚本：报告解读里的数字必须和统计对得上。

用法：python -m scripts.check_report_numbers <run_id> [--tenant demo_company]
退出码：0 一致 / 1 有不一致 / 2 无法提取数字（格式变了，需要人看）。

为什么不自动修：数字对不上说明模型在编，这是质量问题信号，
悄悄修掉等于把信号埋了。检查器只做「报警」，修要人去修。
"""

import argparse
import sys

from market_sim.core.consistency import check_narrative_numbers


def extract_narrative(markdown: str) -> str:
    """提取报告里的解读文字：结论段和建议的「为什么」。

    统计表格是代码生成的，不需要查；要查的是模型写的自然语言部分。
    """
    lines = markdown.splitlines()
    narrative = []
    in_conclusion = False
    for line in lines:
        if line.startswith("## 结论"):
            in_conclusion = True
            continue
        if line.startswith("## ") and in_conclusion:
            in_conclusion = False
        if in_conclusion or line.startswith("- 为什么"):
            narrative.append(line)
    return "\n".join(narrative)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="检查报告数字一致性")
    parser.add_argument("run_id", help="运行 id")
    parser.add_argument("--tenant", default="demo_company")
    args = parser.parse_args(argv)

    from market_sim.db import create_db_engine, init_db, load_report

    engine = create_db_engine()
    init_db(engine)
    report = load_report(engine, args.tenant, args.run_id)
    stats = report["structured"].get("stats") or {}
    narrative = extract_narrative(report["markdown"])

    warnings, extracted = check_narrative_numbers(narrative, stats)
    if not extracted:
        print("无法从解读文字提取数字（格式可能变了）；请人工核对。")
        return 2
    if warnings:
        print("发现数字不一致：")
        for warning in warnings:
            print(f"- {warning}")
        return 1
    print(f"数字一致性检查通过（提取到 {len(extracted)} 项数字，全部和统计一致）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
