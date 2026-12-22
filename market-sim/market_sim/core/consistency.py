"""数字一致性检查器：报告解读里的数字必须和 stats 对得上。

为什么要这个：报告的数字由代码统计，但解读文字是模型写的——模型可能
看串行、算错或干脆编数字。这个检查器用正则提取「N 人（X%）」格式的数字，
和 stats 逐一比对。提取不到就老实说提取不到，不强行猜。
"""

import re

# 「6 人（30%）」的各种变体：全角/半角括号、有无空格。
# 「6 人（30%）」「6 人下单（30%）」都算：人和括号之间允许至多 4 个非数字字符（动词）。
COUNT_PERCENT_RE = re.compile(r"(\d+)\s*人[^\d（(]{0,4}[（(]\s*(\d+(?:\.\d+)?)\s*%[)）]")


def extract_count_percent(text: str) -> tuple[int, float] | None:
    """从一小段文字提取「N 人（X%）」。找不到返回 None。"""
    match = COUNT_PERCENT_RE.search(text)
    if not match:
        return None
    return int(match.group(1)), float(match.group(2))


def _stat(stats: dict, *names: str):
    """按候选键名读统计值。真实 stats 的键是 valid_persona_ids/avg_purchase_intent，
    测试 fixture 里用 n_valid/avg_intent 简写——都认，检查器不该纠结键名。"""

    for name in names:
        if name in stats:
            return stats[name]
    return None


def _n_valid(stats: dict):
    if "n_valid" in stats:
        return stats["n_valid"]
    ids = stats.get("valid_persona_ids")
    return len(ids) if isinstance(ids, list) else None


def check_narrative_numbers(narrative: str, stats: dict) -> tuple[list[str], dict]:
    """比对解读文字和 stats。返回 (警告列表, 提取到的数字)。

    检查的关键数字：下单人数、有效人数、平均购买意愿。
    提取规则按提示词要求的输出格式写死；格式对不上时 extracted 为空，
    由调用方按「无法提取」处理（脚本退出码 2）。
    """
    warnings = []
    extracted = {}

    purchased_pair = None
    for line in narrative.splitlines():
        if "下单" in line or "购买" in line:
            pair = extract_count_percent(line)
            if pair:
                purchased_pair = pair
                break
    if purchased_pair:
        extracted["purchased"] = purchased_pair[0]
        expected = _stat(stats, "purchased")
        if expected is not None and purchased_pair[0] != expected:
            warnings.append(
                f"解读说下单一共 {purchased_pair[0]} 人，但统计是 {expected} 人——数字对不上"
            )

    intent_match = re.search(r"平均购买意愿[^\d]*(\d+(?:\.\d+)?)", narrative)
    if intent_match:
        extracted["avg_intent"] = float(intent_match.group(1))
        expected = _stat(stats, "avg_intent", "avg_purchase_intent")
        if expected is not None and abs(extracted["avg_intent"] - expected) > 1:
            warnings.append(
                f"解读说平均购买意愿 {extracted['avg_intent']:g}，但统计是 {expected}——数字对不上"
            )

    n_valid_match = re.search(r"(\d+)\s*位有效买家", narrative)
    if n_valid_match:
        extracted["n_valid"] = int(n_valid_match.group(1))
        expected = _n_valid(stats)
        if expected is not None and extracted["n_valid"] != expected:
            warnings.append(
                f"解读说有效买家 {extracted['n_valid']} 位，但统计是 {expected} 位——数字对不上"
            )

    return warnings, extracted
