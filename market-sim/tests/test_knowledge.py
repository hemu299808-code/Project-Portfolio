"""B1 知识库的开发者补充测试。

锁定的验收测试检查主要结果；这里补一些它没明确覆盖的边界，
例如空商品文件夹、额外配置保留、多个商品的输出顺序。
"""

import json
import shutil
from pathlib import Path

import pytest

from market_sim.__main__ import run_check
from market_sim.config import (
    ConfigError,
    LLMSettings,
    list_products,
    load_knowledge,
    load_platform,
    load_tenant,
    read_secret,
)
from market_sim.schemas import Knowledge, Product

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def kb_root(tmp_path):
    shutil.copytree(ROOT / "tenants", tmp_path / "tenants")
    shutil.copytree(ROOT / "platforms", tmp_path / "platforms")
    return tmp_path


def test_list_products_returns_empty_list_for_empty_folder(tmp_path):
    """新公司还没来得及放商品时，商品列表应该是空列表，而不是程序崩溃。"""

    products_dir = tmp_path / "tenants" / "empty_company" / "products"
    products_dir.mkdir(parents=True)

    assert list_products("empty_company", root=tmp_path) == []


def test_tenant_extra_llm_config_is_preserved():
    """租户里的 llm/llm_profiles 不是 B1 的核心字段，但后续模型配置还要用，不能丢掉。"""

    tenant = load_tenant("demo_company")
    data = tenant.model_dump()

    assert data["llm"]["simulate"] == "fast"
    assert data["llm_profiles"]["fast"]["provider"] == "dashscope"


def test_platform_extra_market_description_is_preserved():
    """平台文件里规格表没有列出的 market_description 也要原样保留。"""

    platform = load_platform("amazon_us")

    assert platform.model_dump()["market_description"] == "美国线上消费市场"


def test_list_products_sorts_multiple_products_by_id(kb_root):
    """商品顺序不能依赖操作系统返回文件的顺序，要固定按 id 排序。"""

    source = kb_root / "tenants" / "demo_company" / "products" / "pulppal-juicer.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    data["product_id"] = "aa-test"
    data["name"] = "排序测试商品"
    target = kb_root / "tenants" / "demo_company" / "products" / "aa-test.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    assert [product.product_id for product in list_products("demo_company", root=kb_root)] == [
        "aa-test",
        "pulppal-juicer",
    ]
    assert list(load_knowledge("demo_company", root=kb_root).products) == [
        "aa-test",
        "pulppal-juicer",
    ]


def test_empty_secret_file_path_is_error_even_if_env_key_exists(monkeypatch):
    """*_FILE 一旦设置错了就必须报错，不能悄悄退回环境变量，避免生产环境用错密钥。"""

    monkeypatch.setenv("DASHSCOPE_API_KEY_FILE", "")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "sk-test-env-key")

    with pytest.raises(ConfigError, match="DASHSCOPE_API_KEY_FILE"):
        read_secret("DASHSCOPE_API_KEY")


def test_check_output_lists_multiple_products(monkeypatch, capsys):
    """check 命令应该一眼列出多个商品，方便接入者核对有没有漏文件。"""

    knowledge = load_knowledge("demo_company")
    first = knowledge.products["pulppal-juicer"]
    second_data = first.model_dump()
    second_data["product_id"] = "aa-test"
    second_data["name"] = "排序测试商品"
    products = {"aa-test": Product.model_validate(second_data), **knowledge.products}
    multiple = Knowledge(tenant=knowledge.tenant, platforms=knowledge.platforms, products=products)

    monkeypatch.setattr("market_sim.__main__.load_knowledge", lambda tenant_id: multiple)

    assert run_check("demo_company") == 0
    output = capsys.readouterr().out
    assert "aa-test" in output
    assert "pulppal-juicer" in output
    assert output.index("aa-test") < output.index("pulppal-juicer")


def test_to_log_dict_masks_short_secret_completely():
    """很短的密钥连前三位也不能露出来，否则等于泄露了大部分内容。"""

    settings = LLMSettings(
        purpose="simulate",
        profile="fast",
        provider="test",
        model="test-model",
        base_url="https://example.invalid",
        api_key="short",
    )

    data = settings.to_log_dict()

    assert data["api_key"] == "***"
    assert data["model"] == "test-model"
    assert "short" not in str(data)
