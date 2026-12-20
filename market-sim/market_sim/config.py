"""读取项目配置和知识库。

这个文件做三件事：
1. 安全地按租户读取 YAML / JSON 文件；
2. 用 pydantic 校验数据，并把报错翻译成接入者能看懂的中文；
3. 读取大模型连接信息，保证密钥不会被打印出来。
"""

import copy
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import ValidationError

from market_sim.schemas import Knowledge, PlatformConfig, Product, TenantConfig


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

    def to_log_dict(self) -> dict:
        """返回适合打印/写日志的配置；完整密钥一律打码。"""

        data = asdict(self)
        data["api_key"] = mask_secret(self.api_key)
        return data


TENANT_ID_PATTERN = re.compile(r"^[a-z0-9_]+$")
PLATFORM_ID_PATTERN = TENANT_ID_PATTERN
PRODUCT_ID_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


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
        raise ConfigError(f"配置文件不是合法的 YAML：{path}；请检查括号和缩进。") from exc
    except OSError as exc:
        raise ConfigError(f"读取配置文件失败：{path}；{exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件内容应为 YAML 对象：{path}")
    return data


def _read_json(path: Path) -> dict:
    if not path.exists():
        raise ConfigError(f"找不到数据文件：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"数据文件不是合法的 JSON：{path}；请检查逗号和括号。") from exc
    except OSError as exc:
        raise ConfigError(f"读取数据文件失败：{path}；{exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"数据文件内容应为 JSON 对象：{path}")
    return data


def _display_path(path: Path, root: Path) -> str:
    """报错里尽量显示相对路径，既清楚又不暴露无关的本机目录。"""

    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _format_field_path(parts) -> str:
    """把 pydantic 的 loc（例如 search_card/price_usd）连成点分字段路径。"""

    if not parts:
        return "文件整体"
    return ".".join(str(part) for part in parts)


def _translate_validation_error(error: dict) -> str:
    """把一条 pydantic 错误翻成中文。不要把整段英文 ValidationError 直接给用户。"""

    field_path = _format_field_path(error.get("loc", ()))
    error_type = error.get("type", "")
    message = error.get("msg", "")
    value = error.get("input")
    context = error.get("ctx", {})

    if error_type == "missing":
        detail = "缺少必填字段"
    elif error_type in {
        "string_type",
        "int_type",
        "float_type",
        "bool_type",
        "list_type",
        "dict_type",
        "model_type",
    }:
        detail = f"类型不对，实际是 {value!r}"
    elif error_type in {"int_parsing", "float_parsing"}:
        detail = f"应该是数字，实际是 {value!r}"
    elif error_type == "greater_than":
        detail = f"应该大于 {context.get('gt')}，实际是 {value!r}"
    elif error_type == "greater_than_equal":
        detail = f"应该大于或等于 {context.get('ge')}，实际是 {value!r}"
    elif error_type == "less_than":
        detail = f"应该小于 {context.get('lt')}，实际是 {value!r}"
    elif error_type == "less_than_equal":
        detail = f"应该小于或等于 {context.get('le')}，实际是 {value!r}"
    elif error_type in {"too_short", "string_too_short"}:
        detail = "内容太短或数量不足"
    elif error_type == "value_error":
        # 自定义校验的 ValueError 已经是中文，只去掉 pydantic 加的英文前缀。
        detail = re.sub(r"^Value error,\s*", "", message)
    else:
        detail = f"不符合规则（{error_type or '未知错误'}）"

    return f"- {field_path}：{detail}"


def _validate_data(model, data: dict, path: Path, root: Path, kind: str):
    """用 pydantic 校验一份资料；失败时统一转成 ConfigError。"""

    try:
        return model.model_validate(data)
    except ValidationError as exc:
        lines = [f"{kind}有误：{_display_path(path, root)}"]
        lines.extend(_translate_validation_error(error) for error in exc.errors())
        raise ConfigError("\n".join(lines)) from exc


def _check_id_format(value: str, pattern: re.Pattern, label: str, example: str) -> None:
    """先检查 id 格式再拼路径，避免用 ../ 读到别的租户或系统文件。"""

    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ConfigError(
            f"{label}格式不正确：{value!r}。请使用小写字母、数字以及该 id 允许的符号，"
            f"例如 {example!r}；不能使用空格、大写字母、斜杠或 ..。"
        )


def _check_tenant_id(tenant_id: str) -> None:
    _check_id_format(tenant_id, TENANT_ID_PATTERN, "租户 id", "demo_company")


def _check_platform_id(platform_id: str) -> None:
    _check_id_format(platform_id, PLATFORM_ID_PATTERN, "平台 id", "amazon_us")


def _check_product_id(product_id: str) -> None:
    _check_id_format(product_id, PRODUCT_ID_PATTERN, "商品 id", "pulppal-juicer")


def load_tenant(tenant_id: str, root: Path | None = None) -> TenantConfig:
    """读取并校验一个租户的配置。"""

    root = root or project_root()
    _check_tenant_id(tenant_id)
    path = root / "tenants" / tenant_id / "config.yaml"
    data = _read_yaml(path)
    tenant = _validate_data(TenantConfig, data, path, root, "租户配置")
    if tenant.tenant_id != tenant_id:
        raise ConfigError(
            f"租户配置有误：{_display_path(path, root)}\n"
            f"- tenant_id：文件夹名是 {tenant_id!r}，文件里写的是 {tenant.tenant_id!r}"
        )
    return tenant


def load_platform(platform_id: str, root: Path | None = None) -> PlatformConfig:
    """读取并校验一个平台的规则。"""

    root = root or project_root()
    _check_platform_id(platform_id)
    path = root / "platforms" / f"{platform_id}.yaml"
    if not path.exists():
        raise ConfigError(f"找不到平台 {platform_id!r} 的配置文件：{_display_path(path, root)}")
    data = _read_yaml(path)
    platform = _validate_data(PlatformConfig, data, path, root, "平台配置")
    if platform.id != platform_id:
        raise ConfigError(
            f"平台配置有误：{_display_path(path, root)}\n"
            f"- id：文件名是 {platform_id!r}，文件里写的是 {platform.id!r}"
        )
    return platform


def load_product(tenant_id: str, product_id: str, root: Path | None = None) -> Product:
    """只在一个租户自己的 products 文件夹里读取商品。"""

    root = root or project_root()
    _check_tenant_id(tenant_id)
    _check_product_id(product_id)
    path = root / "tenants" / tenant_id / "products" / f"{product_id}.json"
    if not path.exists():
        raise ConfigError(
            f"租户 {tenant_id!r} 里找不到商品 {product_id!r}：{_display_path(path, root)}"
        )
    data = _read_json(path)
    product = _validate_data(Product, data, path, root, "商品资料")
    if product.product_id != product_id:
        raise ConfigError(
            f"商品资料有误：{_display_path(path, root)}\n"
            f"- product_id：文件名是 {product_id!r}，文件里写的是 {product.product_id!r}"
        )
    return product


def list_products(tenant_id: str, root: Path | None = None) -> list[Product]:
    """列出一个租户的全部商品，按商品 id 排序。"""

    root = root or project_root()
    _check_tenant_id(tenant_id)
    tenant_dir = root / "tenants" / tenant_id
    if not tenant_dir.exists():
        raise ConfigError(f"找不到租户 {tenant_id!r}：{_display_path(tenant_dir, root)}")

    products_dir = tenant_dir / "products"
    if not products_dir.exists():
        return []

    products = []
    for path in sorted(products_dir.glob("*.json"), key=lambda item: item.stem):
        _check_product_id(path.stem)
        products.append(load_product(tenant_id, path.stem, root=root))
    return sorted(products, key=lambda product: product.product_id)


def load_knowledge(tenant_id: str, root: Path | None = None) -> Knowledge:
    """读取一个租户、它用的平台和全部商品，并做跨文件检查。"""

    root = root or project_root()
    tenant = load_tenant(tenant_id, root=root)
    platforms = {
        platform_id: load_platform(platform_id, root=root) for platform_id in tenant.platforms
    }
    product_list = list_products(tenant_id, root=root)
    products = {product.product_id: product for product in product_list}

    # 单个文件合法不代表整套资料能用；这里检查商品是否具备每个环节要展示的分块。
    for product in product_list:
        product_data = product.model_dump()
        product_path = root / "tenants" / tenant_id / "products" / f"{product.product_id}.json"
        for platform in platforms.values():
            for stage in platform.stages:
                for field_name in stage.product_fields:
                    if field_name not in product_data:
                        raise ConfigError(
                            f"商品资料不完整：{_display_path(product_path, root)}\n"
                            f"- {field_name}：商品 {product.product_id!r} 缺少平台 "
                            f"{platform.id!r} 的环节 {stage.id!r} 需要展示的分块"
                        )

    return Knowledge(tenant=tenant, platforms=platforms, products=products)


def get_stage_view(product: Product, platform: PlatformConfig, stage_id: str) -> dict:
    """返回某个环节能看到的商品分块，并深拷贝，避免模拟过程改坏原始商品。"""

    stage = next((item for item in platform.stages if item.id == stage_id), None)
    if stage is None:
        known = "、".join(item.id for item in platform.stages)
        raise ConfigError(f"平台 {platform.id!r} 没有环节 {stage_id!r}；已有环节：{known}")

    product_data = product.model_dump()
    view = {}
    for field_name in stage.product_fields:
        if field_name not in product_data:
            raise ConfigError(
                f"商品 {product.product_id!r} 缺少环节 {stage_id!r} 需要的分块 {field_name!r}"
            )
        view[field_name] = copy.deepcopy(product_data[field_name])
    return view


def read_secret(env_name: str) -> str:
    """读取密钥。优先使用 <名称>_FILE 指向的文件，且文件出错时不能悄悄退回环境变量。"""

    file_env_name = f"{env_name}_FILE"
    if file_env_name in os.environ:
        file_text = os.environ[file_env_name]
        if not file_text.strip():
            raise ConfigError(f"{file_env_name} 设置了，但路径是空的")
        path = Path(file_text)
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ConfigError(f"无法读取 {file_env_name} 指向的文件：{file_text}") from exc
        if not value:
            raise ConfigError(f"{file_env_name} 指向的文件是空的：{file_text}")
        return value

    return os.getenv(env_name, "")


def mask_secret(value: str) -> str:
    """打印密钥时只留前三位；太短则完全遮住。"""

    if not value:
        return ""
    if len(value) < 8:
        return "***"
    return value[:3] + "***"


def load_tenant_config(tenant_id: str = "demo_company", root: Path | None = None) -> dict:
    """读取租户原始配置字典。保留给 M0 的模型配置解析使用。"""

    root = root or project_root()
    _check_tenant_id(tenant_id)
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
    api_key = read_secret(api_key_env)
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
