"""真实大模型客户端的装配。

为什么单独一个文件：pipeline 只认识 .chat() 接口，不关心背后是真是假；
「从配置和密钥装配出真客户端」这件事的全部细节都收在这里。

读这份文件时注意三件事：
1. 密钥只从环境变量（或 *_FILE）读，报错绝不带密钥值；
2. 思考模式是厂商私有参数，通过 extra_body 透传，不写死在 client.py；
3. 每个用途的默认值（人设/购物关、分析开）可以用环境变量覆盖——
   这是 ROADMAP 要求的「开和关对比实验」的开关。
"""

import os
import sys

from market_sim.config import ConfigError, resolve_llm_settings
from market_sim.llm.client import ChatResult, LLMClient

# 各用途的思考模式默认值：角色扮演不需要深度推理（开了浪费 token），
# 分析要读统计数字写结论，推理质量值钱。
THINKING_DEFAULTS = {
    "persona": False,
    "shopper": False,
    "analysis": True,
    "agent": False,
}

ENV_PREFIX = "MARKET_SIM_THINKING_"


def thinking_enabled(use: str) -> bool:
    """某个用途是否开启思考模式。环境变量 MARKET_SIM_THINKING_<USE> 可覆盖。"""
    override = os.environ.get(ENV_PREFIX + use.upper())
    if override is not None:
        return override.strip().lower() in ("1", "true", "yes", "on")
    return THINKING_DEFAULTS.get(use, False)


class RealClient(LLMClient):
    """带用途感知的真实客户端：chat 时按用途自动带思考模式参数。"""

    def __init__(self, settings, use: str, timeout_seconds: float = 120.0):
        super().__init__(settings, timeout_seconds=timeout_seconds)
        self.use = use
        self.thinking = thinking_enabled(use)
        # 厂商不支持思考参数时置 True，之后不再带（见 chat 里的降级逻辑）。
        self._thinking_unsupported = False

    def _thinking_extra(self) -> dict:
        if self._thinking_unsupported:
            return {}
        # 阿里百炼（OpenAI 兼容模式）的思考开关参数；以官方文档为准。
        # 其他厂商不认识时会在第一次 400 后被摘掉（见 chat）。
        return {"enable_thinking": self.thinking}

    def chat(
        self, messages, *, max_tokens=1024, temperature=None, extra_body=None, tools=None
    ) -> ChatResult:
        extra = self._thinking_extra()
        if extra_body:
            extra.update(extra_body)
        try:
            return super().chat(
                messages,
                max_tokens=max_tokens,
                temperature=temperature,
                extra_body=extra or None,
                tools=tools,
            )
        except Exception as exc:
            # 厂商不认识思考参数（400 且报文提到该参数）时：摘掉重试一次，
            # 之后这个客户端不再带。这是厂商差异的显式降级，不是静默吞错。
            text = str(exc)
            if not self._thinking_unsupported and "400" in text and "thinking" in text.lower():
                self._thinking_unsupported = True
                print(
                    "该厂商不支持思考模式参数，已按关闭处理（后续请求不再携带）",
                    file=sys.stderr,
                )
                return super().chat(
                    messages,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    extra_body=extra_body,
                    tools=tools,
                )
            raise


def build_real_client(
    use: str, tenant_id: str = "demo_company", timeout_seconds: float = 300.0
) -> RealClient:
    """从租户配置和环境变量装配真实客户端。

    use：persona / shopper / analysis（决定思考模式默认值）。
    密钥缺失：中文报错，绝不泄露密钥值。

    timeout 默认 300 秒：免费档模型生成速度慢（约 20~30 token/秒），
    人设批次一次要写 20 个人的细节，120 秒实测超时。
    超时只是上限，正常调用多快就多快返回，不受影响。
    """
    try:
        settings = resolve_llm_settings(purpose=_purpose_of(use), tenant_id=tenant_id)
    except ConfigError:
        raise
    except Exception as exc:  # noqa: BLE001 —— 统一翻成中文，防止密钥细节外泄
        raise ConfigError(f"装配大模型客户端失败：{type(exc).__name__}") from exc

    if not settings.api_key:
        env_name = settings.api_key_env or "<厂商>_API_KEY"
        raise ConfigError(
            f"缺少密钥：请在 .env 里设置 {env_name}（或对应的 *_FILE 文件）；"
            "密钥只放在本地 .env，不要写进代码或配置"
        )
    return RealClient(settings, use, timeout_seconds=timeout_seconds)


def _purpose_of(use: str) -> str:
    """config.yaml 的 llm 段按用途命名；A1 的三个用途映射过去。"""
    return {
        "persona": "persona",
        "shopper": "simulate",
        "analysis": "analyze",
    }.get(use, use)
