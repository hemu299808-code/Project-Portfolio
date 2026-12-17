"""读取项目配置。

M0 只实现大模型连通所需的最小配置读取；租户、商品、平台的完整校验会在 M1 完成。
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv


class ConfigError(RuntimeError):
    """配置错误。用中文说明哪里错了，方便零基础使用者排查。"""


@dataclass(frozen=True)
class LLMSettings:
    """一次大模型调用需要的全部连接信息。"""

    purpose: str
    profile: str
    provider: str
    model: str
    base_url: str
    api_key: str = field(repr=False)
    api_key_env: str = ""
    input_price_cny_per_million: float | None = None
    output_price_cny_per_million: float | None = None


def project_root() -> Path:
    """返回 market-sim 项目根目录。"""

    return Path(__file__).resolve().parents[1]


def load_env(root: Path | None = None) -> None:
    """读取 .env。文件不存在时不报错，因为 CI 和单元测试也可以直接设置环境变量。"""

    root = root or project_root()
    load_dotenv(root / ".env", override=False)


def _read_yaml(path: Path) -> dict:
    if not path.exists():
        raise ConfigError(f"找不到配置文件：{path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"配置文件不是合法的 YAML：{path}；错误：{exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件内容应为 YAML 对象：{path}")
    return data


def load_tenant_config(tenant_id: str = "demo_company", root: Path | None = None) -> dict:
    """读取租户配置，并做最基础的检查。"""

    root = root or project_root()
    path = root / "tenants" / tenant_id / "config.yaml"
    config = _read_yaml(path)
    if config.get("tenant_id") != tenant_id:
        raise ConfigError(
            f"租户配置文件内容不匹配：路径是 {tenant_id}，"
            f"但 tenant_id 写的是 {config.get('tenant_id')!r}"
        )
    return config


def resolve_llm_settings(
    purpose: str = "simulate",
    tenant_id: str = "demo_company",
    root: Path | None = None,
    use_dotenv: bool = True,
) -> LLMSettings:
    """根据租户配置和 .env 覆盖项，算出本次要用的大模型连接信息。

    默认使用 tenants/<租户>/config.yaml 里的 llm_profiles。
    如果 .env 里设置了 LLM_PROVIDER / LLM_MODEL / LLM_BASE_URL，则优先使用这些覆盖项；
    这样只改 .env 就能从百炼切换到 DeepSeek 或 MiniMax，不需要改代码。
    """

    root = root or project_root()
    if use_dotenv:
        load_env(root)

    tenant_config = load_tenant_config(tenant_id, root)
    llm_purposes = tenant_config.get("llm", {})
    profile_name = llm_purposes.get(purpose)
    if not profile_name:
        raise ConfigError(f"租户 {tenant_id} 没有配置大模型用途 {purpose!r}")

    profiles = tenant_config.get("llm_profiles", {})
    profile = profiles.get(profile_name)
    if not isinstance(profile, dict):
        raise ConfigError(f"租户 {tenant_id} 没有配置大模型档案 {profile_name!r}")

    configured_provider = profile.get("provider")
    provider_override = os.getenv("LLM_PROVIDER") or None
    provider_name = provider_override or configured_provider

    providers = tenant_config.get("providers", {})
    provider = providers.get(provider_name)
    if not isinstance(provider, dict):
        known = "、".join(sorted(providers)) or "无"
        raise ConfigError(
            f"租户 {tenant_id} 不认识大模型厂商 {provider_name!r}；已配置的厂商：{known}"
        )

    model_override = os.getenv("LLM_MODEL") or None
    if model_override:
        model = model_override
    elif provider_override and provider_override != configured_provider:
        # 切换厂商后，原档案里的模型名通常不适用，所以改用该厂商的默认模型。
        model = provider.get("default_model")
    else:
        model = profile.get("model")
    if not model:
        raise ConfigError(
            f"厂商 {provider_name} 没有可用模型名；请在 .env 的 LLM_MODEL 或租户配置中填写"
        )

    base_url = os.getenv("LLM_BASE_URL") or provider.get("base_url")
    if not base_url or "待核对" in str(base_url):
        raise ConfigError(f"厂商 {provider_name} 缺少有效的 base_url，请检查租户配置")

    api_key_env = provider.get("api_key_env")
    if not api_key_env:
        raise ConfigError(f"厂商 {provider_name} 缺少 api_key_env 配置")
    api_key = os.getenv(api_key_env, "")
    if not api_key:
        raise ConfigError(
            f"没有找到 {api_key_env}。请复制 .env.example 为 .env，"
            "填入密钥后重试；不要把密钥写进代码或仓库。"
        )

    pricing = tenant_config.get("pricing_cny_per_million_tokens", {}).get(model) or {}
    return LLMSettings(
        purpose=purpose,
        profile=profile_name,
        provider=provider_name,
        model=model,
        base_url=str(base_url),
        api_key=api_key,
        api_key_env=api_key_env,
        input_price_cny_per_million=pricing.get("input"),
        output_price_cny_per_million=pricing.get("output"),
    )
