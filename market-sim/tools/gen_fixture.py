# 生成 F2 的标准示例数据（golden fixture），数字严格按定稿设计稿，并自检一致性。
# ruff: noqa: E501  （示例文案是整句中文，不拆行）
import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
S = ["search_card", "detail_page", "reviews", "shipping_returns", "checkout"]
STAGE_LABEL = {
    "search_card": "搜索结果",
    "detail_page": "详情页",
    "reviews": "评价区",
    "shipping_returns": "物流与退货",
    "checkout": "结账",
}


def step(stage, text, concerns=(), quote_zh=None, quote_en=None, leave=False):
    d = {
        "stage": stage,
        "decision": "leave" if leave else "continue",
        "reasoning_zh": text,
        "concerns": list(concerns),
    }
    if quote_zh:
        d["quote_zh"] = quote_zh
    if quote_en:
        d["quote_en"] = quote_en
    return d


def P(pid, name, age, city, income, sens, purpose, habit, intent, left_at, journey):
    return {
        "id": pid,
        "name": name,
        "age": age,
        "city": city,
        "income_band_label": income,
        "price_sensitivity": sens,
        "purchase_for_label": purpose,
        "shopping_intent_label": habit,
        "final_purchase_intent": intent,
        "outcome": "purchased" if left_at is None else "left",
        "left_at": left_at,
        "journey": journey,
    }


LEAK, BAT, PRICE, WAR, NEW = "漏液", "续航没写清", "比同类贵", "保修只有 90 天", "店铺太新"

personas = [
    P(
        "P01",
        "Emily R.",
        34,
        "奥斯汀",
        "$6–9 万",
        3,
        "自用",
        "目标明确",
        38,
        "reviews",
        [
            step(S[0], "价格在预算内，4.2 分也还行，点进去看看。"),
            step(S[1], "便携、USB-C 充电正合我意，但没写充一次电能打几杯。", [BAT]),
            step(
                S[2],
                "连着三条说漏液，健身包里可不能出这种事。",
                [LEAK],
                "本来挺想买的，但连着三条说漏液，健身包里可不能出这种事。",
                "I was ready to buy, but three reviews in a row mention leaking.",
                True,
            ),
        ],
    ),
    P(
        "P02",
        "Marcus T.",
        27,
        "芝加哥",
        "$4–6 万",
        2,
        "自用",
        "随便逛逛",
        78,
        None,
        [
            step(S[0], "颜色好看，价格能接受。"),
            step(S[1], "能直接对嘴喝，通勤路上正好用。"),
            step(S[2], "有人说漏液，但也有人说拧紧就没事，先不管。", [LEAK]),
            step(S[3], "店才开 8 个月有点新，但 30 天能退，不喜欢就退。", [NEW]),
            step(
                S[4],
                "用券后到手 $37.99，下单。",
                [],
                "USB-C 充电，能直接对嘴喝，用券后 $37.99 可以接受。",
                "USB-C and I can drink straight from it. $37.99 with the coupon is fine.",
            ),
        ],
    ),
    P(
        "P03",
        "Linda K.",
        52,
        "坦帕",
        "$3–6 万",
        5,
        "送礼",
        "货比三家",
        12,
        "search_card",
        [
            step(
                S[0],
                "差不多的东西别家卖 $25，我没理由点进去。",
                [PRICE],
                "差不多的东西别家卖 $25，我没理由点进去。",
                "Similar ones are $25. No reason to click.",
                True,
            )
        ],
    ),
    P(
        "P04",
        "Jason P.",
        41,
        "西雅图",
        "$9 万以上",
        1,
        "自用",
        "目标明确",
        55,
        "shipping_returns",
        [
            step(S[0], "看起来做工不错。"),
            step(S[1], "参数写得挺清楚。"),
            step(S[2], "漏液那几条我会留意，整体还行。", [LEAK]),
            step(
                S[3],
                "带电机的东西只保修 90 天，太短了，我去买保修一年的那款。",
                [WAR],
                "带电机的东西只保修 90 天，太短了。",
                "90 days of warranty on a motor? I will pick the one with a year.",
                True,
            ),
        ],
    ),
    P(
        "P05",
        "Sofia M.",
        23,
        "洛杉矶",
        "$3 万以下",
        4,
        "自用",
        "货比三家",
        20,
        "detail_page",
        [
            step(S[0], "图挺好看，点进去看看。"),
            step(
                S[1],
                "没写续航，也看不出杯子多大，我再看看别家。",
                [BAT, "看不出尺寸"],
                "没写续航，也看不出杯子多大，我再看看别家。",
                "No battery info, no size reference. Going back.",
                True,
            ),
        ],
    ),
    P(
        "P06",
        "David L.",
        38,
        "丹佛",
        "$6–9 万",
        2,
        "送礼",
        "目标明确",
        70,
        None,
        [
            step(S[0], "送给爱健身的妹妹正合适。"),
            step(S[1], "有礼盒包装的图，送人拿得出手。"),
            step(S[2], "差评不多，可以接受。"),
            step(S[3], "保修短了点，但 30 天可退，送礼不合适也能退。", [WAR]),
            step(
                S[4],
                "价格合适，下单。",
                [],
                "送给妹妹正合适，下单了。",
                "Good gift for my sister. Ordered.",
            ),
        ],
    ),
    P(
        "P07",
        "Priya S.",
        30,
        "纽约",
        "$9 万以上",
        2,
        "自用",
        "随便逛逛",
        60,
        "checkout",
        [
            step(S[0], "看着挺精致。"),
            step(S[1], "功能够用。"),
            step(S[2], "漏液的评价有点担心，但不多。", [LEAK]),
            step(S[3], "保修才 90 天，店也挺新，先往下看看。", [WAR, NEW]),
            step(
                S[4],
                "加上税比我想的贵，先放购物车再说。",
                ["到手价偏高"],
                "加上税比我想的贵，先放购物车再说。",
                "With tax it is more than I expected. Saving it for later.",
                True,
            ),
        ],
    ),
    P(
        "P08",
        "Tom W.",
        45,
        "凤凰城",
        "$4–6 万",
        3,
        "自用",
        "目标明确",
        30,
        "reviews",
        [
            step(S[0], "价格还行。"),
            step(S[1], "没写续航，有点犹豫。", [BAT]),
            step(
                S[2],
                "漏液加上电池不耐用，两个问题都有人提，算了。",
                [LEAK, "电池不耐用"],
                "漏液加上电池不耐用，两个问题都有人提，算了。",
                "Leaks and a weak battery. Two red flags.",
                True,
            ),
        ],
    ),
    P(
        "P09",
        "Anna B.",
        58,
        "波士顿",
        "$3–6 万",
        5,
        "送礼",
        "货比三家",
        18,
        "search_card",
        [
            step(
                S[0],
                "同类产品便宜一截，没必要多花这个钱。",
                [PRICE],
                "同类产品便宜一截，没必要多花这个钱。",
                "Others are much cheaper. Not worth the extra.",
                True,
            )
        ],
    ),
    P(
        "P10",
        "Chris D.",
        49,
        "休斯敦",
        "$4–6 万",
        4,
        "自用",
        "货比三家",
        22,
        "search_card",
        [
            step(
                S[0],
                "$39.99 对一个随行杯来说太贵了。",
                [PRICE],
                "$39.99 对一个随行杯来说太贵了。",
                "$39.99 for a travel blender is too much.",
                True,
            )
        ],
    ),
    P(
        "P11",
        "Nora H.",
        29,
        "迈阿密",
        "$3 万以下",
        5,
        "送礼",
        "随便逛逛",
        15,
        "search_card",
        [
            step(
                S[0],
                "预算只有 $25 左右，这个超了。",
                [PRICE],
                "预算只有 $25 左右，这个超了。",
                "My budget is around $25. This is over.",
                True,
            )
        ],
    ),
    P(
        "P12",
        "Kevin J.",
        36,
        "达拉斯",
        "$4–6 万",
        4,
        "自用",
        "货比三家",
        35,
        "detail_page",
        [
            step(S[0], "比别家贵一点，先看看有什么特别的。", [PRICE]),
            step(
                S[1],
                "贵在哪里没说清楚，续航也没写，不值。",
                [BAT],
                "贵在哪里没说清楚，续航也没写，不值。",
                "No clear reason it costs more, and no battery info.",
                True,
            ),
        ],
    ),
    P(
        "P13",
        "Mia C.",
        26,
        "旧金山",
        "$6–9 万",
        3,
        "送礼",
        "目标明确",
        40,
        "detail_page",
        [
            step(S[0], "颜色适合送朋友。"),
            step(
                S[1],
                "想知道充一次能用几天，页面上找不到。",
                [BAT],
                "充一次电能打几杯？页面上找不到。",
                "How many blends per charge? It does not say.",
                True,
            ),
        ],
    ),
    P(
        "P14",
        "Ethan G.",
        44,
        "亚特兰大",
        "$3–6 万",
        4,
        "送礼",
        "货比三家",
        30,
        "detail_page",
        [
            step(S[0], "价格偏高，但图片不错。", [PRICE]),
            step(
                S[1],
                "看不出杯子到底多大，放不放得进车里的杯架？",
                ["看不出尺寸"],
                "看不出杯子到底多大，放不放得进车里的杯架？",
                "Can not tell the size. Will it fit my cup holder?",
                True,
            ),
        ],
    ),
    P(
        "P15",
        "Grace Y.",
        33,
        "波特兰",
        "$6–9 万",
        2,
        "自用",
        "目标明确",
        45,
        "detail_page",
        [
            step(S[0], "正好想找一个上班带的。"),
            step(
                S[1],
                "续航完全没提，每天都要充电的话太麻烦。",
                [BAT],
                "续航完全没提，每天都要充电的话太麻烦。",
                "Nothing about battery life. Charging daily is a pain.",
                True,
            ),
        ],
    ),
    P(
        "P16",
        "Omar F.",
        39,
        "费城",
        "$6–9 万",
        3,
        "自用",
        "目标明确",
        48,
        "reviews",
        [
            step(S[0], "评分还可以。"),
            step(S[1], "续航没写，先看看评价怎么说。", [BAT]),
            step(
                S[2],
                "好几个人说漏液，还有人说杯盖拧不紧。",
                [LEAK],
                "好几个人说漏液，还有人说杯盖拧不紧。",
                "Several people say it leaks. Hard pass.",
                True,
            ),
        ],
    ),
    P(
        "P17",
        "Julia N.",
        47,
        "明尼阿波利斯",
        "$9 万以上",
        1,
        "送礼",
        "目标明确",
        52,
        "reviews",
        [
            step(S[0], "送人的话价格不是问题。"),
            step(S[1], "外观和包装都不错。"),
            step(
                S[2],
                "送人的东西要是漏液就尴尬了。",
                [LEAK],
                "送人的东西要是漏液就尴尬了。",
                "A leaking gift would be embarrassing.",
                True,
            ),
        ],
    ),
    P(
        "P18",
        "Ben S.",
        31,
        "纳什维尔",
        "$3–6 万",
        4,
        "自用",
        "随便逛逛",
        40,
        "reviews",
        [
            step(S[0], "有点贵，但看看再说。"),
            step(S[1], "功能还行。"),
            step(
                S[2],
                "花这个钱还漏液？不考虑了。",
                [LEAK],
                "花这个钱还漏液？不考虑了。",
                "Paying this much for something that leaks? No.",
                True,
            ),
        ],
    ),
    P(
        "P19",
        "Hannah Z.",
        42,
        "盐湖城",
        "$6–9 万",
        2,
        "自用",
        "目标明确",
        64,
        "shipping_returns",
        [
            step(S[0], "看起来不错。"),
            step(S[1], "参数基本够用。"),
            step(S[2], "有漏液的差评，但我可以接受先试试。", [LEAK]),
            step(
                S[3],
                "店太新、保修又短，万一坏了没人管。",
                [WAR, NEW],
                "店才开了 8 个月，坏了找谁？",
                "The store is only 8 months old. Who do I call if it breaks?",
                True,
            ),
        ],
    ),
    P(
        "P20",
        "Leo M.",
        25,
        "圣地亚哥",
        "$4–6 万",
        3,
        "自用",
        "随便逛逛",
        68,
        None,
        [
            step(S[0], "价格还能接受。"),
            step(S[1], "USB-C 充电很方便。"),
            step(S[2], "差评主要是漏液，我拧紧一点应该没事。"),
            step(S[3], "保修短、店也新，不过 30 天能退。", [WAR, NEW]),
            step(
                S[4],
                "用券后可以，下单。",
                [],
                "用券后价格可以，先买一个试试。",
                "With the coupon it is fine. Giving it a try.",
            ),
        ],
    ),
]


def ids(pred):
    return [p["id"] for p in personas if pred(p)]


def has(label):
    return lambda p: any(label in s["concerns"] for s in p["journey"])


n = len(personas)
funnel = []
reasons = {
    "search_card": "价格比同类贵",
    "detail_page": "续航没写清",
    "reviews": "漏液差评",
    "shipping_returns": "保修只有 90 天",
    "checkout": "加税后比预期贵",
}
for i, st in enumerate(S):
    entered = sum(1 for p in personas if len(p["journey"]) > i)
    left = sum(1 for p in personas if p["left_at"] == st)
    funnel.append({"stage": st, "entered": entered, "left": left, "top_reason": reasons[st]})

purchased = sum(1 for p in personas if p["outcome"] == "purchased")


def grp(label, pred):
    m = [p for p in personas if pred(p)]
    return {
        "label": label,
        "bought": sum(1 for p in m if p["outcome"] == "purchased"),
        "total": len(m),
    }


segments = [
    {
        "dimension_label": "按价格敏感度",
        "groups": [
            grp("不敏感（1–3 分）", lambda p: p["price_sensitivity"] <= 3),
            grp("敏感（4–5 分）", lambda p: p["price_sensitivity"] >= 4),
        ],
        "note": "价格敏感的 8 位一个都没买，多数在搜索结果页就走了。",
    },
    {
        "dimension_label": "按购买目的",
        "groups": [
            grp("自用", lambda p: p["purchase_for_label"] == "自用"),
            grp("送礼", lambda p: p["purchase_for_label"] == "送礼"),
        ],
        "note": "自用和送礼差别不大。",
    },
    {
        "dimension_label": "按年龄",
        "groups": [
            grp("18–34 岁", lambda p: p["age"] <= 34),
            grp("35 岁以上", lambda p: p["age"] >= 35),
        ],
        "note": "年轻买家更愿意买，但人数少，只作参考。",
    },
]


def concern(topic, label, stage, sev, quote):
    return {
        "topic": topic,
        "label": label,
        "mentions": len(ids(has(label))),
        "main_stage": stage,
        "severity": sev,
        "quote_zh": quote,
    }


concerns = [
    concern("quality_leak", LEAK, "reviews", 3, "连着三条说漏液，健身包里可不能出这种事。"),
    concern("battery_info", BAT, "detail_page", 2, "充一次电能打几杯？页面上找不到。"),
    concern("price_high", PRICE, "search_card", 2, "差不多的东西别家卖 $25，我没理由点进去。"),
    concern("warranty_short", WAR, "shipping_returns", 2, "带电机的东西只保修 90 天，太短了。"),
    concern("store_new", NEW, "shipping_returns", 1, "店才开了 8 个月，坏了找谁？"),
]

leak_ids, bat_ids, price_ids, war_ids = (
    ids(has(LEAK)),
    ids(has(BAT)),
    ids(has(PRICE)),
    ids(has(WAR)),
)
either = sorted(set(leak_ids) | set(bat_ids))
recommendations = {
    "product": [
        {
            "priority": 1,
            "title": "解决漏液，并让买家看到你解决了",
            "mentions": len(leak_ids),
            "total": n,
            "stages": ["reviews"],
            "why": "漏液是流失最大的原因：进入评价区的 11 位里走了 5 位，5 位都提到了漏液。对照实验里降价也没让这部分人回来。",
            "todo": [
                "排查密封圈和杯盖螺纹，确认漏液是不是批次问题",
                "改进后拍一段「装满倒置 24 小时不漏」的测试视频，放到详情页",
            ],
            "quote_zh": "连着三条说漏液，健身包里可不能出这种事。",
            "persona_ids": leak_ids,
        },
        {
            "priority": 2,
            "title": "确认电池续航够用，并给出实测数字",
            "mentions": len(bat_ids),
            "total": n,
            "stages": ["detail_page"],
            "why": "买家想知道「充一次电能打几杯」，页面上没有答案，有 3 位因此直接离开。",
            "todo": [
                "实测满电能打多少杯（冰块、冻水果各测一次）",
                "如果低于 10 杯，评估换更大容量的电池",
            ],
            "quote_zh": "充一次电能打几杯？页面上找不到。",
            "persona_ids": bat_ids,
        },
        {
            "priority": 3,
            "title": "把保修从 90 天延长到 1 年",
            "mentions": len(war_ids),
            "total": n,
            "stages": ["shipping_returns"],
            "why": "对带电机的小家电，买家把保修长短当作质量信号。走到这一步的 6 位里有 2 位因为保修太短离开。",
            "todo": ["先算延长保修的预期返修成本，再决定"],
            "quote_zh": "带电机的东西只保修 90 天，太短了。",
            "persona_ids": war_ids,
        },
    ],
    "ops": [
        {
            "priority": 1,
            "title": "详情页第一屏直接回答「漏不漏、能用多久」",
            "mentions": len(either),
            "total": n,
            "stages": ["detail_page", "reviews"],
            "why": "漏液和续航是两大顾虑，但现在的五点描述和主图都没正面回答。",
            "todo": ["主图第 2 张放防漏测试，第 3 张放续航数字", "五点描述第一条写防漏设计"],
            "quote_zh": "没写续航，也看不出杯子多大，我再看看别家。",
            "persona_ids": either,
        },
        {
            "priority": 2,
            "title": "逐条回复漏液差评，说明改进批次",
            "mentions": len(leak_ids),
            "total": n,
            "stages": ["reviews"],
            "why": "买家看到差评下面有商家认真回复，顾虑会小很多。现在 3 条漏液差评都没有回复。",
            "todo": ["产品改进后，在每条漏液差评下说明原因和改进批次", "附上售后联系方式"],
            "quote_zh": "有人说漏液，但也有人说拧紧就没事。",
            "persona_ids": leak_ids,
        },
        {
            "priority": 3,
            "title": "先别直接降价，用优惠券测试价格",
            "mentions": len(price_ids),
            "total": n,
            "stages": ["search_card"],
            "why": "对照实验显示降到 $29.99 能多 3 单，但漏液问题不会因此消失。先修好漏液，再用限时优惠券测试价格，比直接降价更灵活。",
            "todo": ["漏液改进上线后，再跑一次对照实验", "用限时券代替直接改价，方便随时撤回"],
            "quote_zh": "差不多的东西别家卖 $25，我没理由点进去。",
            "persona_ids": price_ids,
        },
    ],
}

avg = round(sum(p["final_purchase_intent"] for p in personas) / n)
buyers = [p for p in personas if p["outcome"] == "purchased"]
avg_b = round(sum(p["final_purchase_intent"] for p in buyers) / len(buyers))

run = {
    "run_id": "pulppal-3",
    "is_sample_data": True,
    "question": "这款榨汁杯在美国亚马逊能卖吗？",
    "run_label": "运行 #3",
    "product": {"id": "pulppal-juicer", "name": "PulpPal 便携榨汁杯", "price_usd": 39.99},
    "platform": {"id": "amazon_us", "label": "亚马逊美国"},
    "created_at": "2026-12-20T14:32:00+08:00",
    "duration_min": 6,
    "usage": {"total_tokens": 41200, "cost_cny": 0.6, "model_label": "千问"},
    "conclusion": "有需求，但评价区的「漏液」差评挡住了将近一半看到它的人。先解决漏液，再考虑降价：对照实验显示，降价能拉回价格敏感的买家，却一个也拉不回担心漏液的人。",
    "conclusion_emphasis": "先解决漏液，再考虑降价",
    "stages": [{"id": s, "label": STAGE_LABEL[s]} for s in S],
    "n_personas": n,
    "purchased": purchased,
    "avg_purchase_intent": avg,
    "avg_intent_of_buyers": avg_b,
    "funnel": funnel,
    "segments": segments,
    "concerns": concerns,
    "featured_quote_ids": ["P01", "P02", "P03"],
    "personas": personas,
    "recommendations": recommendations,
    "compare": {
        "variant_label": "降价 $29.99",
        "question": "如果把价格降到 $29.99 会怎样？",
        "change": {"field": "price_usd", "from": 39.99, "to": 29.99},
        "metrics": [
            {
                "label": "模拟下单率",
                "base": "15%（3 位）",
                "variant": "30%（6 位）",
                "delta": "多 3 位",
                "better": True,
            },
            {
                "label": "价格敏感人群下单",
                "base": "0 / 8",
                "variant": "3 / 8",
                "delta": "多 3 位",
                "better": True,
            },
            {
                "label": "在搜索结果页离开",
                "base": "4 位",
                "variant": "1 位",
                "delta": "少 3 位",
                "better": True,
            },
            {
                "label": "提到漏液",
                "base": "9 位",
                "variant": "9 位",
                "delta": "没变",
                "better": None,
            },
            {
                "label": "平均购买意愿",
                "base": "42",
                "variant": "55",
                "delta": "高 13",
                "better": True,
            },
        ],
        "insight": "降价把价格敏感的买家拉了回来，但担心漏液的一位都没少。降价治不了漏液，建议先修漏液，再决定要不要降价。",
        "insight_emphasis": "降价治不了漏液",
    },
}

# ---- 自检：和设计稿数字一致 ----
assert n == 20 and purchased == 3
assert [(f["entered"], f["left"]) for f in funnel] == [(20, 4), (16, 5), (11, 5), (6, 2), (4, 1)], (
    funnel
)
assert [(g["bought"], g["total"]) for g in segments[0]["groups"]] == [(3, 12), (0, 8)]
assert [(g["bought"], g["total"]) for g in segments[1]["groups"]] == [(2, 13), (1, 7)]
assert [(g["bought"], g["total"]) for g in segments[2]["groups"]] == [(2, 9), (1, 11)]
assert [c["mentions"] for c in concerns] == [9, 7, 6, 5, 4], [c["mentions"] for c in concerns]
assert avg == 42 and avg_b == 72, (avg, avg_b)
assert len(either) == 13
for p in personas:
    for i, s in enumerate(p["journey"]):
        assert s["stage"] == S[i]
        last = i == len(p["journey"]) - 1
        assert (s["decision"] == "leave") == (last and p["left_at"] is not None)
    if p["left_at"]:
        assert p["journey"][-1]["stage"] == p["left_at"]
    else:
        assert len(p["journey"]) == 5

runs = [
    {
        "run_id": "pulppal-3",
        "title": "PulpPal 榨汁杯 · 运行 #3",
        "subtitle": "亚马逊美国 · 今天 14:32",
        "is_compare": False,
        "href": "/runs/pulppal-3",
    },
    {
        "run_id": "pulppal-3-compare",
        "title": "对照：改价 $29.99",
        "subtitle": "亚马逊美国 · 今天 14:40",
        "is_compare": True,
        "href": "/runs/pulppal-3/report#compare",
    },
    {
        "run_id": "bottle-2",
        "title": "硅胶折叠水杯 · 运行 #2",
        "subtitle": "亚马逊美国 · 12月18日",
        "is_compare": False,
        "href": "/runs/pulppal-3",
    },
]
products = [
    {"id": "pulppal-juicer", "name": "PulpPal 便携榨汁杯", "price_usd": 39.99},
    {"id": "fold-bottle", "name": "硅胶折叠水杯", "price_usd": 19.99},
]
tenant = {"id": "demo_company", "display_name": "演示公司", "team_label": "产品与运营"}
brief = {
    "product_id": "pulppal-juicer",
    "platform_id": "amazon_us",
    "questions": [
        "美国亚马逊上的目标买家会不会买？下单率大概多少？",
        "买家在哪一步离开，为什么？",
        "降到 $29.99 能挽回多少人？",
    ],
    "n_personas": 20,
    "compare": {"field": "price_usd", "to": 29.99},
}


def dump(name, obj):
    (OUT / name).write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


OUT.mkdir(parents=True, exist_ok=True)
dump("run_pulppal_3.json", run)
dump("runs.json", runs)
dump("products.json", products)
dump("tenant.json", tenant)
dump("brief.json", brief)
print("ok", n, purchased, avg, avg_b, [c["mentions"] for c in concerns], len(either))
