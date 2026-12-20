"""B1 知识库验收测试。

🔒 由仓库主人编写并锁定，开发者不许修改（CI 会检查）。觉得测试有错，写进 PR 描述的「文档问题」。
规格见 docs/B1_SPEC.md，测试标准见 docs/B1_TEST_STANDARD.md。

五组测试：
1. 样例数据能加载，并且和前端的标准示例数据对得上
2. 写错时，报错是看得懂的中文，指出哪个文件、哪个字段
3. 租户之间互相读不到商品（包括用 ../ 之类的路径绕过去）
4. get_stage_view 只给出当前环节能看到的字段
5. 密钥：*_FILE 优先；打印配置时看不到完整密钥
另外检查命令行 `python -m market_sim check --tenant <租户>`。
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from market_sim.config import (
    ConfigError,
    get_stage_view,
    list_products,
    load_knowledge,
    load_platform,
    load_product,
    load_tenant,
    mask_secret,
    read_secret,
    resolve_llm_settings,
)
from market_sim.schemas import Knowledge, PlatformConfig, Product, Stage, TenantConfig

ROOT = Path(__file__).resolve().parents[2]  # market-sim/
MOCK = ROOT / "web" / "src" / "mock"  # 前端的标准示例数据
CHINESE = re.compile(r"[\u4e00-\u9fff]")
STAGE_IDS = ["search_card", "detail_page", "reviews", "shipping_returns", "checkout"]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """每个测试都从干净的环境变量开始，避免本机 .env 或系统变量影响结果。"""

    for name in [
        "LLM_PROVIDER",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "DASHSCOPE_API_KEY",
        "DASHSCOPE_API_KEY_FILE",
    ]:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def kb_root(tmp_path):
    """把真实的 tenants/ 和 platforms/ 复制到临时目录。报错类测试在副本上故意改错。"""

    shutil.copytree(ROOT / "tenants", tmp_path / "tenants")
    shutil.copytree(ROOT / "platforms", tmp_path / "platforms")
    return tmp_path


def edit_json(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def edit_yaml(path: Path, change) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def product_file(root: Path) -> Path:
    return root / "tenants" / "demo_company" / "products" / "pulppal-juicer.json"


def platform_file(root: Path) -> Path:
    return root / "platforms" / "amazon_us.yaml"


def tenant_file(root: Path) -> Path:
    return root / "tenants" / "demo_company" / "config.yaml"


def assert_readable(exc_info, *must_contain: str) -> None:
    """报错必须是 ConfigError、有中文、点名出错的文件或字段，而且不是原样抛出的 pydantic 报错。"""

    message = str(exc_info.value)
    assert CHINESE.search(message), f"报错里没有中文：{message}"
    assert "errors.pydantic.dev" not in message, f"不要原样抛出 pydantic 的英文报错：{message}"
    for text in must_contain:
        assert text in message, f"报错里应该出现 {text!r}：{message}"


# ---------------------------------------------------------------- 1. 样例数据能加载


def test_demo_company_knowledge_loads():
    kb = load_knowledge("demo_company")

    assert isinstance(kb, Knowledge)
    assert isinstance(kb.tenant, TenantConfig)
    assert kb.tenant.tenant_id == "demo_company"
    assert list(kb.platforms) == ["amazon_us"]
    assert isinstance(kb.platforms["amazon_us"], PlatformConfig)
    assert list(kb.products) == ["pulppal-juicer"]
    assert isinstance(kb.products["pulppal-juicer"], Product)


def test_every_tenant_folder_loads():
    tenant_ids = sorted(p.name for p in (ROOT / "tenants").iterdir() if p.is_dir())

    assert tenant_ids == ["demo_company", "test_company_b"]
    for tenant_id in tenant_ids:
        assert load_knowledge(tenant_id).tenant.tenant_id == tenant_id


def test_amazon_us_platform():
    platform = load_platform("amazon_us")

    assert platform.id == "amazon_us"
    assert platform.currency == "USD"
    assert [stage.id for stage in platform.stages] == STAGE_IDS
    assert all(isinstance(stage, Stage) for stage in platform.stages)
    assert platform.stages[0].product_fields == ["search_card", "market_alternatives"]
    assert "other" in platform.concern_topics
    assert len(platform.concern_topics) == 18
    assert set(platform.persona_dimensions) == {
        "age_band",
        "income_band",
        "price_sensitivity",
        "purchase_for",
        "shopping_intent",
    }
    assert set(platform.persona_dimensions["price_sensitivity"]) == {"1", "2", "3", "4", "5"}
    for weights in platform.persona_dimensions.values():
        assert sum(weights.values()) == pytest.approx(1.0, abs=0.01)


def test_tenant_settings():
    demo = load_tenant("demo_company")
    other = load_tenant("test_company_b")

    assert demo.platforms == ["amazon_us"]
    assert demo.simulation.default_personas == 20
    assert demo.simulation.max_personas == 50
    assert demo.simulation.max_concurrency == 5
    assert demo.chat_retention_days == 90
    assert other.chat_retention_days == 30


def test_knowledge_matches_frontend_sample_data():
    """知识库里给网页显示的名字，要和前端的标准示例数据一致，B3b 联调时才不用改前端。"""

    kb = load_knowledge("demo_company")
    tenant_view = json.loads((MOCK / "tenant.json").read_text(encoding="utf-8"))
    run_view = json.loads((MOCK / "run_pulppal_3.json").read_text(encoding="utf-8"))
    platform = kb.platforms["amazon_us"]
    product = kb.products["pulppal-juicer"]

    assert kb.tenant.tenant_id == tenant_view["id"]
    assert kb.tenant.display_name == tenant_view["display_name"]
    assert kb.tenant.team_label == tenant_view["team_label"]
    assert platform.id == run_view["platform"]["id"]
    assert platform.label == run_view["platform"]["label"]
    assert [{"id": s.id, "label": s.label} for s in platform.stages] == run_view["stages"]
    assert product.product_id == run_view["product"]["id"]
    assert product.name == run_view["product"]["name"]
    assert product.search_card.price_usd == run_view["product"]["price_usd"]


def test_list_products_returns_products_sorted_by_id():
    products = list_products("demo_company")

    assert [p.product_id for p in products] == ["pulppal-juicer"]
    assert all(isinstance(p, Product) for p in products)


# ---------------------------------------------------------------- 2. 报错能看懂


def test_wrong_price_type_names_file_and_field(kb_root):
    edit_json(product_file(kb_root), lambda d: d["search_card"].update(price_usd="便宜"))

    with pytest.raises(ConfigError) as exc_info:
        load_product("demo_company", "pulppal-juicer", root=kb_root)

    assert_readable(exc_info, "pulppal-juicer.json", "search_card.price_usd")


def test_rating_out_of_range_names_field(kb_root):
    edit_json(product_file(kb_root), lambda d: d["search_card"].update(rating=6))

    with pytest.raises(ConfigError) as exc_info:
        load_product("demo_company", "pulppal-juicer", root=kb_root)

    assert_readable(exc_info, "pulppal-juicer.json", "search_card.rating")


def test_missing_product_name_names_field(kb_root):
    edit_json(product_file(kb_root), lambda d: d.pop("name"))

    with pytest.raises(ConfigError) as exc_info:
        load_product("demo_company", "pulppal-juicer", root=kb_root)

    assert_readable(exc_info, "pulppal-juicer.json", "name")


def test_product_id_must_match_file_name(kb_root):
    edit_json(product_file(kb_root), lambda d: d.update(product_id="other-juicer"))

    with pytest.raises(ConfigError) as exc_info:
        load_product("demo_company", "pulppal-juicer", root=kb_root)

    assert_readable(exc_info, "pulppal-juicer", "other-juicer")


def test_broken_json_names_file(kb_root):
    product_file(kb_root).write_text('{"product_id": "pulppal-juicer",', encoding="utf-8")

    with pytest.raises(ConfigError) as exc_info:
        load_product("demo_company", "pulppal-juicer", root=kb_root)

    assert_readable(exc_info, "pulppal-juicer.json")


def test_dimension_weights_must_add_up_to_one(kb_root):
    def change(d):
        d["persona_dimensions"]["age_band"]["65+"] = 0  # 加起来变成 0.92

    edit_yaml(platform_file(kb_root), change)

    with pytest.raises(ConfigError) as exc_info:
        load_platform("amazon_us", root=kb_root)

    assert_readable(exc_info, "amazon_us.yaml", "age_band")


def test_duplicate_stage_id_is_rejected(kb_root):
    edit_yaml(platform_file(kb_root), lambda d: d["stages"][1].update(id="search_card"))

    with pytest.raises(ConfigError) as exc_info:
        load_platform("amazon_us", root=kb_root)

    assert_readable(exc_info, "amazon_us.yaml", "search_card")


def test_concern_topics_must_include_other(kb_root):
    edit_yaml(platform_file(kb_root), lambda d: d["concern_topics"].pop("other"))

    with pytest.raises(ConfigError) as exc_info:
        load_platform("amazon_us", root=kb_root)

    assert_readable(exc_info, "amazon_us.yaml", "other")


def test_stage_may_not_show_internal_fields(kb_root):
    edit_yaml(platform_file(kb_root), lambda d: d["stages"][0]["product_fields"].append("internal"))

    with pytest.raises(ConfigError) as exc_info:
        load_platform("amazon_us", root=kb_root)

    assert_readable(exc_info, "amazon_us.yaml", "internal")


def test_broken_yaml_names_file(kb_root):
    platform_file(kb_root).write_text("id: amazon_us\nstages: [\n", encoding="utf-8")

    with pytest.raises(ConfigError) as exc_info:
        load_platform("amazon_us", root=kb_root)

    assert_readable(exc_info, "amazon_us.yaml")


def test_missing_platform_file_names_platform():
    with pytest.raises(ConfigError) as exc_info:
        load_platform("amazon_xx")

    assert_readable(exc_info, "amazon_xx")


def test_missing_display_name_names_field(kb_root):
    edit_yaml(tenant_file(kb_root), lambda d: d.pop("display_name"))

    with pytest.raises(ConfigError) as exc_info:
        load_tenant("demo_company", root=kb_root)

    assert_readable(exc_info, "config.yaml", "display_name")


def test_default_personas_cannot_exceed_max(kb_root):
    edit_yaml(tenant_file(kb_root), lambda d: d["simulation"].update(default_personas=60))

    with pytest.raises(ConfigError) as exc_info:
        load_tenant("demo_company", root=kb_root)

    assert_readable(exc_info, "config.yaml", "default_personas", "max_personas")


def test_tenant_with_unknown_platform_names_platform(kb_root):
    edit_yaml(tenant_file(kb_root), lambda d: d.update(platforms=["amazon_xx"]))

    with pytest.raises(ConfigError) as exc_info:
        load_knowledge("demo_company", root=kb_root)

    assert_readable(exc_info, "amazon_xx")


def test_product_missing_a_stage_field_is_caught_when_loading_knowledge(kb_root):
    edit_json(product_file(kb_root), lambda d: d.pop("reviews"))

    with pytest.raises(ConfigError) as exc_info:
        load_knowledge("demo_company", root=kb_root)

    assert_readable(exc_info, "pulppal-juicer", "reviews")


# ---------------------------------------------------------------- 3. 租户隔离


def test_tenant_a_cannot_read_tenant_b_product():
    with pytest.raises(ConfigError) as exc_info:
        load_product("demo_company", "desk-lamp")

    assert_readable(exc_info, "desk-lamp")


def test_tenant_b_cannot_read_tenant_a_product():
    with pytest.raises(ConfigError):
        load_product("test_company_b", "pulppal-juicer")


def test_product_lists_are_separate():
    assert [p.product_id for p in list_products("demo_company")] == ["pulppal-juicer"]
    assert [p.product_id for p in list_products("test_company_b")] == ["desk-lamp"]
    assert list(load_knowledge("test_company_b").products) == ["desk-lamp"]


@pytest.mark.parametrize(
    "product_id",
    [
        "../../test_company_b/products/desk-lamp",  # 真能走到租户 B 的文件
        "..\\..\\test_company_b\\products\\desk-lamp",  # Windows 写法
        "Desk-Lamp",
        "desk lamp",
        "",
    ],
)
def test_product_id_cannot_escape_tenant_folder(product_id):
    with pytest.raises(ConfigError) as exc_info:
        load_product("demo_company", product_id)

    assert_readable(exc_info)


@pytest.mark.parametrize(
    "tenant_id",
    ["demo_company/../test_company_b", "..\\test_company_b", "../tenants/test_company_b", ""],
)
def test_tenant_id_cannot_escape_tenants_folder(tenant_id):
    with pytest.raises(ConfigError) as exc_info:
        load_tenant(tenant_id)
    assert_readable(exc_info)

    with pytest.raises(ConfigError):
        list_products(tenant_id)


@pytest.mark.parametrize("platform_id", ["../platforms/amazon_us", "amazon_us/../amazon_us", ""])
def test_platform_id_cannot_escape_platforms_folder(platform_id):
    with pytest.raises(ConfigError) as exc_info:
        load_platform(platform_id)

    assert_readable(exc_info)


# ---------------------------------------------------------------- 4. get_stage_view


def demo_product_and_platform():
    kb = load_knowledge("demo_company")
    return kb.products["pulppal-juicer"], kb.platforms["amazon_us"]


def test_reviews_view_hides_later_stages_and_internal_info():
    product, platform = demo_product_and_platform()

    view = get_stage_view(product, platform, "reviews")
    text = json.dumps(view, ensure_ascii=False)

    assert set(view) == {"reviews"}
    assert view["reviews"]["rating"] == 4.2
    for hidden in [
        "shipping_returns",
        "checkout",
        "internal",
        "unit_cost_usd",
        "1688",
        "90-day",
        "final_price_usd",
    ]:
        assert hidden not in text, f"评价区不应该看到 {hidden}"


def test_each_stage_shows_exactly_its_own_fields():
    product, platform = demo_product_and_platform()

    for stage in platform.stages:
        view = get_stage_view(product, platform, stage.id)
        assert set(view) == set(stage.product_fields)
        assert "internal" not in json.dumps(view, ensure_ascii=False)


def test_search_card_view_includes_market_alternatives():
    product, platform = demo_product_and_platform()

    view = get_stage_view(product, platform, "search_card")

    assert set(view) == {"search_card", "market_alternatives"}
    assert view["search_card"]["price_usd"] == 39.99
    assert view["market_alternatives"]["price_range_usd"] == [19.99, 59.99]


def test_stage_view_is_a_copy():
    """改返回的结果，不能改到商品本身（不然一位买家的模拟会影响下一位）。"""

    product, platform = demo_product_and_platform()

    view = get_stage_view(product, platform, "reviews")
    view["reviews"]["rating"] = 1.0
    view["reviews"]["top_critical"].clear()

    again = get_stage_view(product, platform, "reviews")
    assert again["reviews"]["rating"] == 4.2
    assert len(again["reviews"]["top_critical"]) == 3


def test_unknown_stage_names_stage():
    product, platform = demo_product_and_platform()

    with pytest.raises(ConfigError) as exc_info:
        get_stage_view(product, platform, "payment")

    assert_readable(exc_info, "payment")


def test_stage_field_missing_from_product_names_field(kb_root):
    edit_yaml(platform_file(kb_root), lambda d: d["stages"][1]["product_fields"].append("video"))
    platform = load_platform("amazon_us", root=kb_root)
    product = load_product("demo_company", "pulppal-juicer", root=kb_root)

    with pytest.raises(ConfigError) as exc_info:
        get_stage_view(product, platform, "detail_page")

    assert_readable(exc_info, "video")


# ---------------------------------------------------------------- 命令行：check


def run_check(*args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-m", "market_sim", "check", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def test_check_command_passes_for_demo_company():
    result = run_check("--tenant", "demo_company")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "演示公司" in result.stdout
    assert "amazon_us" in result.stdout
    assert "pulppal-juicer" in result.stdout


def test_check_command_explains_errors_without_traceback():
    result = run_check("--tenant", "no_such_company")
    output = result.stdout + result.stderr

    assert result.returncode == 1, output
    assert CHINESE.search(output)
    assert "no_such_company" in output
    assert "Traceback" not in output


# ---------------------------------------------------------------- 5. 密钥


def test_key_file_wins_over_env_var(monkeypatch, tmp_path):
    key_file = tmp_path / "dashscope.txt"
    key_file.write_text("file-secret-123\n", encoding="utf-8")
    monkeypatch.setenv("DASHSCOPE_API_KEY_FILE", str(key_file))
    monkeypatch.setenv("DASHSCOPE_API_KEY", "env-secret-456")

    assert read_secret("DASHSCOPE_API_KEY") == "file-secret-123"
    assert resolve_llm_settings(use_dotenv=False).api_key == "file-secret-123"


def test_env_var_is_used_when_no_file(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "env-secret-456")

    assert read_secret("DASHSCOPE_API_KEY") == "env-secret-456"
    assert resolve_llm_settings(use_dotenv=False).api_key == "env-secret-456"


def test_no_secret_returns_empty_string():
    assert read_secret("DASHSCOPE_API_KEY") == ""


def test_missing_key_file_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setenv("DASHSCOPE_API_KEY_FILE", str(tmp_path / "nope.txt"))
    monkeypatch.setenv("DASHSCOPE_API_KEY", "env-secret-456")

    with pytest.raises(ConfigError) as exc_info:
        read_secret("DASHSCOPE_API_KEY")
    assert_readable(exc_info, "DASHSCOPE_API_KEY_FILE")

    with pytest.raises(ConfigError):
        resolve_llm_settings(use_dotenv=False)


def test_empty_key_file_is_an_error(monkeypatch, tmp_path):
    key_file = tmp_path / "empty.txt"
    key_file.write_text("  \n", encoding="utf-8")
    monkeypatch.setenv("DASHSCOPE_API_KEY_FILE", str(key_file))

    with pytest.raises(ConfigError) as exc_info:
        read_secret("DASHSCOPE_API_KEY")

    assert_readable(exc_info, "DASHSCOPE_API_KEY_FILE")


@pytest.mark.parametrize(
    ("value", "masked"),
    [("sk-abcdef1234567890", "sk-***"), ("abcdefgh", "abc***"), ("abcdefg", "***"), ("", "")],
)
def test_mask_secret(value, masked):
    assert mask_secret(value) == masked


def test_printing_settings_does_not_show_the_key(monkeypatch):
    secret = "sk-test-1234567890"
    monkeypatch.setenv("DASHSCOPE_API_KEY", secret)

    settings = resolve_llm_settings(use_dotenv=False)
    log_dict = settings.to_log_dict()

    assert secret not in repr(settings)
    assert secret not in str(settings)
    assert log_dict["api_key"] == "sk-***"
    assert log_dict["model"] == "qwen-plus"
    assert log_dict["provider"] == "dashscope"
    assert secret not in json.dumps(log_dict, ensure_ascii=False)
