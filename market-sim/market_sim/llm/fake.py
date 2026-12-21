"""确定性的假大模型客户端。

B3a 阶段的全部模拟都跑在这个 fake 上：不联网、不需要密钥、不花钱，
同一输入永远得到同一输出，方便测试和排查。

实现要点：
- 用 SHA256 哈希做确定性的"伪随机"，不能用系统随机数；
- 任务类型只看受调用方控制的 system 提示词里的固定措辞，
  防止商品正文里出现 <persona_skeletons> 等字样时认错任务；
- scripted 能力只用于测试注入坏输出，用锁保证并发安全。
"""

import hashlib
import json
import re
import threading
from typing import Any

from market_sim.core.errors import EngineError
from market_sim.llm.client import ChatResult
from market_sim.llm.usage import TokenUsage

_TAG_PATTERNS = {
    "persona_skeletons": re.compile(r"<persona_skeletons>\s*(.*?)\s*</persona_skeletons>", re.S),
    "persona": re.compile(r"<persona>\s*(.*?)\s*</persona>", re.S),
    "product_data": re.compile(r"<product_data>\s*(.*?)\s*</product_data>", re.S),
    "stats": re.compile(r"<stats>\s*(.*?)\s*</stats>", re.S),
    "evidence": re.compile(r"<evidence>\s*(.*?)\s*</evidence>", re.S),
    "stage_id": re.compile(r"stage_id[:：]\s*([a-z_]+)"),
}

# 产品负责功能品质，运营负责页面/价格/物流/评价。分析 fake 按这个分组出建议。
PRODUCT_TOPICS = {
    "quality_leak",
    "quality_durability",
    "performance",
    "battery",
    "cleaning",
    "size_portability",
    "safety_materials",
}
OPS_TOPICS = {
    "price",
    "brand_trust",
    "rating_reviews",
    "listing_clarity",
    "images",
    "shipping_speed",
    "returns_warranty",
    "seller_trust",
    "alternatives",
    "not_needed",
}

FIRST_NAMES = [
    "Emma",
    "Liam",
    "Olivia",
    "Noah",
    "Ava",
    "Ethan",
    "Sophia",
    "Mason",
    "Isabella",
    "Logan",
    "Mia",
    "Lucas",
    "Amelia",
    "James",
    "Harper",
    "Benjamin",
    "Evelyn",
    "Jacob",
    "Abigail",
    "Michael",
    "Ella",
    "Daniel",
    "Scarlett",
    "Henry",
    "Grace",
    "Jackson",
    "Chloe",
    "Sebastian",
    "Zoey",
    "Aiden",
    "Lily",
    "Matthew",
    "Layla",
    "Samuel",
    "Nora",
    "David",
    "Hazel",
    "Joseph",
    "Violet",
    "Carter",
]
CITIES = [
    "奥斯汀",
    "西雅图",
    "丹佛",
    "芝加哥",
    "波特兰",
    "亚特兰大",
    "圣地亚哥",
    "波士顿",
    "明尼阿波利斯",
    "菲尼克斯",
    "达拉斯",
    "纳什维尔",
]
OCCUPATIONS = [
    "小学老师",
    "护士",
    "软件工程师",
    "咖啡店店长",
    "会计师",
    "健身教练",
    "平面设计师",
    "仓库主管",
    "市场营销专员",
    "自由撰稿人",
    "电工",
    "研究生",
]


def _hash_int(key: str, modulo: int) -> int:
    """把一个字符串稳定地映射成 0 ~ modulo-1 的整数。"""

    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return int(digest[:12], 16) % modulo


def _extract(tag: str, text: str) -> str:
    match = _TAG_PATTERNS[tag].search(text)
    return match.group(1) if match else ""


class FakeLLMClient:
    """和 LLMClient.chat 接口一致的离线假客户端。

    scripted：仅供测试使用的预设输出队列。元素可以是字符串（原样返回）、
    异常（直接抛出）或 callable（接收 messages 返回字符串）。队列用完后
    恢复正常的 fake 行为。队列访问加锁，并发测试时不会互相抢。
    """

    def __init__(self, scripted: list | None = None):
        self._scripted = list(scripted or [])
        self._lock = threading.Lock()
        self.calls: list[list[dict]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        max_tokens: int | None = 256,
        temperature: float | None = None,
    ) -> ChatResult:
        with self._lock:
            self.calls.append([dict(message) for message in messages])
            if self._scripted:
                item = self._scripted.pop(0)
            else:
                item = None
        if isinstance(item, Exception):
            raise item
        if isinstance(item, str):
            return self._result(item)
        if callable(item):
            return self._result(str(item(messages)))
        return self._result(self._generate(messages))

    @staticmethod
    def _result(content: str) -> ChatResult:
        # usage 全部是 0：假 token 数不能当成真实成本。
        return ChatResult(content=content, model="fake-llm", usage=TokenUsage())

    def _generate(self, messages: list[dict[str, Any]]) -> str:
        system = "\n".join(m.get("content", "") for m in messages if m.get("role") == "system")
        # 拼接全部 user 消息：纠错重试时最后一条 user 是纠错提示，真正的任务
        # 内容（骨架、商品数据、统计）还在更早的消息里。购物模拟的当前环节
        # 取最后一个 stage_id 匹配，避免错配到第一轮。
        user = "\n".join(m.get("content", "") for m in messages if m.get("role") == "user")
        if "消费者研究专家" in system:
            return self._personas_json(user)
        if "完全代入下面这位买家" in system:
            return self._stage_json(system, user)
        if "资深的跨境电商分析师" in system:
            return self._analysis_json(user)
        raise EngineError("fake client 不认识这个任务类型")

    # ---------- 人设补全 ----------

    def _personas_json(self, user: str) -> str:
        raw = _extract("persona_skeletons", user)
        try:
            skeletons = json.loads(raw)
        except json.JSONDecodeError:
            raise EngineError("fake client 无法解析人设骨架") from None
        personas = [self._complete_persona(skeleton) for skeleton in skeletons]
        return json.dumps({"personas": personas}, ensure_ascii=False)

    def _complete_persona(self, skeleton: dict) -> dict:
        persona_id = str(skeleton.get("id", "P00"))
        age_band = str(skeleton.get("age_band", ""))
        income = str(skeleton.get("income_band", "middle"))
        sensitivity = int(skeleton.get("price_sensitivity", 3))
        purchase_for = str(skeleton.get("purchase_for", "self"))
        intent = str(skeleton.get("shopping_intent", "comparing"))

        # 哈希盐里混入骨架签名：同一个 id 在不同 seed（不同骨架）下
        # 生成不同的细节，人群才不会千人一面。
        signature = f"{age_band}|{income}|{sensitivity}|{purchase_for}|{intent}"

        def draw(salt: str, modulo: int) -> int:
            return _hash_int(f"{persona_id}|{signature}|{salt}", modulo)

        age = self._age_in_band(age_band, draw("age", 100))
        name = FIRST_NAMES[draw("name", len(FIRST_NAMES))]
        budget_base = {"low": (15, 35), "middle": (30, 70), "high": (60, 150)}.get(income, (30, 70))
        budget = budget_base[0] + draw("budget", max(1, budget_base[1] - budget_base[0]))
        budget = max(10, budget - (sensitivity - 3) * 5)
        habit = ["skim", "normal", "normal", "deep"][draw("habit", 4)]
        intent_text = {
            "ready_to_buy": "最近确实需要，正在认真挑选",
            "comparing": "想买但还在比较几款",
            "browsing": "随便看看，没有非买不可的理由",
        }.get(intent, "想买但还在比较几款")
        for_text = {"self": "自己用", "gift": "送给别人", "family": "给家人用"}.get(
            purchase_for, "自己用"
        )
        return {
            "id": persona_id,
            "name": name,
            "age": age,
            "age_band": age_band,
            "gender": ["女", "男"][draw("gender", 2)],
            "location": CITIES[draw("city", len(CITIES))],
            "occupation": OCCUPATIONS[draw("job", len(OCCUPATIONS))],
            "household": ["独居", "和伴侣同住", "有孩子的家庭", "和朋友合租"][draw("house", 4)],
            "income_band": income,
            "price_sensitivity": sensitivity,
            "unknown_brand_attitude": [
                "对没听过的品牌会比较谨慎",
                "只要评价好就愿意尝试新品牌",
                "先半信半疑，看评价再决定",
            ][draw("brand", 3)],
            "purchase_for": purchase_for,
            "shopping_intent": intent,
            "motivation": f"{intent_text}，主要是{for_text}",
            "use_scenario": [
                "健身房锻炼后做蛋白粉奶昔",
                "早上出门前快速做一杯果昔",
                "办公室里想喝新鲜果汁",
                "周末露营时给孩子做饮品",
            ][draw("scene", 4)],
            "must_haves": [
                ["不能漏液", "清洗要方便"],
                ["续航不能太短", "杯子要能放进车里杯架"],
                ["材质要安全", "操作要简单"],
            ][draw("must", 3)],
            "deal_breakers": [
                ["评价里很多人说漏液", "退货麻烦"],
                ["价格明显超过预算", "差评集中在质量上"],
                ["充电太慢", "保修太短"],
            ][draw("deal", 3)],
            "budget_usd": float(budget),
            "review_reading_habit": habit,
            "segment_tags": [age_band, income, f"price_{sensitivity}"],
        }

    @staticmethod
    def _age_in_band(age_band: str, draw: int) -> int:
        match = re.fullmatch(r"(\d+)-(\d+)", age_band)
        if match:
            low, high = int(match.group(1)), int(match.group(2))
            return low + draw % max(1, high - low + 1)
        plus = re.fullmatch(r"(\d+)\+", age_band)
        if plus:
            return int(plus.group(1)) + draw % 8
        return 25 + draw % 40

    # ---------- 购物模拟 ----------

    def _stage_json(self, system: str, user: str) -> str:
        persona_raw = _extract("persona", system)
        try:
            persona = json.loads(persona_raw)
        except json.JSONDecodeError:
            raise EngineError("fake client 无法解析人设") from None
        stage_matches = list(_TAG_PATTERNS["stage_id"].finditer(user))
        if not stage_matches:
            raise EngineError("fake client 在当前环节消息里找不到 stage_id")
        stage = stage_matches[-1].group(1)
        data_matches = list(_TAG_PATTERNS["product_data"].finditer(user))
        data_raw = data_matches[-1].group(1) if data_matches else ""
        try:
            view = json.loads(data_raw) if data_raw else {}
        except json.JSONDecodeError:
            view = {}

        persona_id = str(persona.get("id", "P00"))
        sensitivity = int(persona.get("price_sensitivity") or 3)
        intent = str(persona.get("shopping_intent", "comparing"))
        habit = str(persona.get("review_reading_habit", "normal"))
        budget = persona.get("budget_usd") or 0
        purchase_for = str(persona.get("purchase_for", "self"))

        def draw(salt: str) -> int:
            return _hash_int(f"{persona_id}|{stage}|{salt}", 100)

        price = self._find_price(view)
        decision = "continue"
        topic = None
        concerns = []

        if stage == "search_card":
            if sensitivity >= 4 and draw("price") < 8 + 8 * sensitivity:
                decision, topic = "leave", "price"
            elif intent == "browsing" and draw("browse") < 20:
                decision, topic = "leave", "not_needed"
            elif budget and budget < price * 0.7 and draw("budget") < 50:
                decision, topic = "leave", "price"
            elif sensitivity >= 3 and draw("alt") < 15:
                concerns.append(self._concern("alternatives", 1, "同类有更便宜的选择"))
        elif stage == "detail_page":
            if habit == "deep" and draw("clarity") < 25:
                decision, topic = "leave", "listing_clarity"
            elif purchase_for == "gift" and draw("gift") < 12:
                decision, topic = "leave", "brand_trust"
            else:
                if draw("perf") < 30:
                    concerns.append(
                        self._concern("performance", 2, "电机功率没标注，担心打不动冰块")
                    )
                if habit == "deep" and draw("dish") < 25:
                    concerns.append(self._concern("listing_clarity", 1, "是否可机洗没有写"))
        elif stage == "reviews":
            factor = {"skim": 0.4, "normal": 1.0, "deep": 1.2}.get(habit, 1.0)
            if draw("leak") < 25 * factor:
                decision, topic = "leave", "quality_leak"
            else:
                if draw("battery") < 35:
                    concerns.append(self._concern("battery", 2, "有差评说两个月后续航明显下降"))
                if draw("negative") < 30:
                    concerns.append(self._concern("rating_reviews", 1, "一星差评提到用了几周就坏"))
        elif stage == "shipping_returns":
            if draw("warranty") < 20:
                decision, topic = "leave", "returns_warranty"
            elif habit == "deep" and draw("seller") < 12:
                decision, topic = "leave", "seller_trust"
            elif draw("warranty_concern") < 25:
                concerns.append(self._concern("returns_warranty", 1, "保修只有 90 天，偏短"))
        elif stage == "checkout":
            if budget and budget < price and draw("over_budget") < 65:
                decision, topic = "leave", "price"
            elif draw("cold_feet") < 10:
                decision, topic = "leave", "price"

        intent_score = self._intent_score(persona_id, stage, intent, sensitivity, decision)
        quote_en, quote_zh = self._quote(persona_id, stage, decision, topic, price)
        reasoning = self._reasoning(persona, stage, decision, topic, price)

        result = {
            "stage": stage,
            "decision": decision,
            "leave_reason_topic": topic if decision == "leave" else None,
            "reasoning": reasoning,
            "concerns": concerns,
            "unmet_needs": concerns and [c["detail"] for c in concerns[:1]] or [],
            "positive_triggers": []
            if decision == "leave"
            else ["评价数量不少", "支持 Prime 配送"][
                : _hash_int(f"{persona_id}|{stage}|pos", 2) + 1
            ],
            "purchase_intent": intent_score,
            "quote_en": quote_en,
            "quote_zh": quote_zh,
        }
        return json.dumps(result, ensure_ascii=False)

    @staticmethod
    def _find_price(view: dict) -> float:
        for key in ("search_card", "checkout"):
            block = view.get(key)
            if isinstance(block, dict):
                for price_key in ("final_price_usd", "price_usd"):
                    if isinstance(block.get(price_key), (int, float)):
                        return float(block[price_key])
        return 39.99

    @staticmethod
    def _concern(topic: str, severity: int, detail: str) -> dict:
        return {"topic": topic, "detail": detail, "severity": severity}

    @staticmethod
    def _intent_score(
        persona_id: str, stage: str, intent: str, sensitivity: int, decision: str
    ) -> int:
        base = {"ready_to_buy": 55, "comparing": 38, "browsing": 18}.get(intent, 35)
        stage_bonus = {
            "search_card": 0,
            "detail_page": 6,
            "reviews": 2,
            "shipping_returns": 4,
            "checkout": 22,
        }.get(stage, 0)
        jitter = _hash_int(f"{persona_id}|{stage}|intent", 21) - 10
        score = base + stage_bonus + jitter - (sensitivity - 3) * 4
        if decision == "leave":
            score = min(score, 30)
        return max(0, min(100, score))

    @staticmethod
    def _quote(persona_id: str, stage: str, decision: str, topic: str | None, price: float):
        variant = _hash_int(f"{persona_id}|{stage}|quote", 3)
        if decision == "leave":
            en_pool = [
                f"Nah, at ${price:.0f} with these issues, I'm out.",
                "This doesn't feel right for me. Moving on.",
                "I'd rather keep looking at other options.",
            ]
            zh_pool = [
                f"算了，{price:.0f} 美元还有这些问题，我不看了。",
                "感觉不太适合我，再看看别的吧。",
                "我还是继续比较其他选择吧。",
            ]
        elif stage == "checkout":
            en_pool = [
                "Okay, let's do this — it checks my boxes.",
                "The coupon helps. I'll give it a try.",
                "Alright, worst case I return it in 30 days.",
            ]
            zh_pool = [
                "好吧，就它了——各方面都符合我的要求。",
                "有优惠券，试试吧。",
                "行吧，实在不行 30 天内还能退。",
            ]
        else:
            en_pool = [
                "Hmm, not bad so far, but let me keep reading.",
                "Interesting — the reviews will tell the real story.",
                "Looks promising, but I'm not sold yet.",
            ]
            zh_pool = [
                "嗯，目前还行，再看看。",
                "有点意思——评价才能说明真实问题。",
                "看着不错，但我还没下定决心。",
            ]
        return en_pool[variant], zh_pool[variant]

    @staticmethod
    def _reasoning(
        persona: dict, stage: str, decision: str, topic: str | None, price: float
    ) -> str:
        motivation = persona.get("motivation", "想买来看看")
        if decision == "leave":
            return (
                f"我{motivation}。看到这里我已经不想继续了，"
                f"这个顾虑对我来说很实在，而且同类商品还有很多，没必要冒险。"
            )
        stage_text = {
            "search_card": f"搜索卡片上的价格是 {price:.2f} 美元，评分还过得去",
            "detail_page": "详情页的卖点基本覆盖了我的需求，但有些参数没写清楚",
            "reviews": "评价有好有坏，差评里提到的问题我得掂量一下",
            "shipping_returns": "配送和退货政策还算放心，就是保修不算长",
            "checkout": "最后的价格在我能接受的范围里",
        }.get(stage, "这一步的信息还可以")
        return f"我{motivation}。{stage_text}。目前还没碰到让我直接放弃的问题，继续看看。"

    # ---------- 报告分析 ----------

    def _analysis_json(self, user: str) -> str:
        try:
            stats = json.loads(_extract("stats", user) or "{}")
            evidence = json.loads(_extract("evidence", user) or "[]")
        except json.JSONDecodeError:
            raise EngineError("fake client 无法解析统计或证据") from None

        valid = stats.get("valid_persona_ids") or []
        purchased = stats.get("purchased", 0)
        avg_intent = stats.get("avg_purchase_intent", 0)
        concerns_stats = stats.get("concerns") or []
        top_concern = concerns_stats[0] if concerns_stats else {}

        # 汇总证据里每个 topic 的买家，用来给建议找证据。
        topic_people: dict[str, list[str]] = {}
        topic_stage: dict[str, str] = {}
        for item in evidence:
            for concern in item.get("concerns") or []:
                topic = concern.get("topic")
                if not topic:
                    continue
                if item.get("persona_id") not in topic_people.setdefault(topic, []):
                    topic_people[topic].append(item.get("persona_id"))
                topic_stage.setdefault(topic, item.get("stage", ""))
            if item.get("leave_reason_topic"):
                topic = item["leave_reason_topic"]
                if item.get("persona_id") not in topic_people.setdefault(topic, []):
                    topic_people[topic].append(item.get("persona_id"))
                topic_stage.setdefault(topic, item.get("stage", ""))

        def pick_topic(candidates: set[str]) -> str | None:
            best = None
            best_count = 0
            for topic in candidates:
                count = len(topic_people.get(topic, []))
                if count > best_count:
                    best, best_count = topic, count
            return best

        actions = []
        product_topic = pick_topic(PRODUCT_TOPICS)
        if product_topic:
            actions.append(
                {
                    "owner": "产品",
                    "action": f"优先改进与「{product_topic}」相关的产品品质",
                    "why": "模拟买家在这个问题上的顾虑最集中，且多为决定性因素",
                    "target_stage": topic_stage.get(product_topic, ""),
                    "evidence_persona_ids": topic_people[product_topic][:5],
                }
            )
        ops_topic = pick_topic(OPS_TOPICS)
        if ops_topic:
            actions.append(
                {
                    "owner": "运营",
                    "action": f"针对「{ops_topic}」优化页面信息和沟通策略",
                    "why": "多名模拟买家因为这个运营类问题离开或犹豫",
                    "target_stage": topic_stage.get(ops_topic, ""),
                    "evidence_persona_ids": topic_people[ops_topic][:5],
                }
            )

        featured = []
        for item in evidence:
            pid = item.get("persona_id")
            if pid and pid not in featured and item.get("quote_zh"):
                featured.append(pid)
            if len(featured) >= 5:
                break

        result = {
            "one_page_summary": [
                (
                    f"本次模拟 {len(valid)} 位有效买家中 {purchased} 位最终下单，"
                    f"平均购买意愿 {avg_intent}。"
                ),
                (
                    f"最集中的顾虑是「{top_concern.get('topic', '未知')}」，"
                    f"提到人数 {top_concern.get('mentions', 0)} 位。"
                ),
                "流失主要发生在中段环节，建议先看漏斗里掉人最多的那一步。",
            ],
            "top_actions": actions,
            "product_section": {"unmet_needs": [], "suggestions": []},
            "ops_section": {
                "title_and_images": [],
                "bullet_points": [],
                "pricing_and_promotion": [],
                "shipping_and_returns": [],
                "review_management": [],
            },
            "featured_quote_persona_ids": featured,
            "caveats": [
                "这是 fake 模型的离线模拟，结论只用于验证流程，不能当作真实用户调研。",
                f"有效样本 {len(valid)} 位，分组人数较少时只作方向参考。",
            ],
        }
        return json.dumps(result, ensure_ascii=False)
