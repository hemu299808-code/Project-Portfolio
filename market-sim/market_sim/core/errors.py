"""模拟引擎的错误类型。

单独放在一个小文件里，是为了让 pipeline、simulate、llm 等模块都能引入，
而不会形成循环依赖。
"""


class EngineError(RuntimeError):
    """模拟引擎错误。对外只给中文概括，不暴露模型原文、商品/人设完整 JSON 或密钥。"""
