"""简报的规则起草：把用户的一句自然语言问题变成结构化的模拟简报。

B3b 刻意用纯规则、不调用任何模型（真正的语言理解是 A1/A2 的事）。
规则简单确定，方便测试，也不会因为模型"自由发挥"而出错。
"""

import re


def draft_brief(question, products, platforms, simulation):
    """根据问题文本起草简报。

    参数：
        question: 用户输入的一句话。
        products: 商品列表，每项是至少有 id/name 属性的对象。
        platforms: 平台列表，每项至少有 id/label。
        simulation: 租户配置里的 simulation 段（default_personas / max_personas）。

    返回 dict，形状和前端 types.ts 的 Brief 一致。
    """
    text = question.strip()
    if not text:
        raise ValueError("请先输入你的问题")

    product_id = products[0].product_id
    for product in products:
        # 商品名整体或去掉空格后的片段出现在问题里，就认为说的是它。
        if product.name in text or product.product_id in text:
            product_id = product.product_id
            break

    platform_id = platforms[0].id
    for platform in platforms:
        label = getattr(platform, "label", "") or ""
        if platform.id in text or (label and label in text):
            platform_id = platform.id
            break

    n_personas = simulation.default_personas
    match = re.search(r"(\d+)\s*[位个人名]", text)
    if match:
        wanted = int(match.group(1))
        if 1 <= wanted <= simulation.max_personas:
            n_personas = wanted

    return {
        "product_id": product_id,
        "platform_id": platform_id,
        "questions": [text],
        "n_personas": n_personas,
        "compare": None,
    }
