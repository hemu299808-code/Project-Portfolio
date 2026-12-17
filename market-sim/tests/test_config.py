import pytest

from market_sim.config import ConfigError, resolve_llm_settings


@pytest.fixture(autouse=True)
def clean_llm_env(monkeypatch):
    """每个测试都从干净的环境变量开始，避免本机 .env 影响结果。"""

    for name in [
        "LLM_PROVIDER",
        "LLM_MODEL",
        "LLM_BASE_URL",
        "DASHSCOPE_API_KEY",
        "DEEPSEEK_API_KEY",
        "MINIMAX_API_KEY",
        "SILICONFLOW_API_KEY",
        "ZAI_API_KEY",
    ]:
        monkeypatch.delenv(name, raising=False)


def test_default_settings_use_dashscope(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-dashscope-key")

    settings = resolve_llm_settings(use_dotenv=False)

    assert settings.provider == "dashscope"
    assert settings.model == "qwen-plus"
    assert settings.base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"
    assert settings.api_key == "test-dashscope-key"


def test_can_switch_provider_to_deepseek_from_env(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-key")
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")

    settings = resolve_llm_settings(use_dotenv=False)

    assert settings.provider == "deepseek"
    assert settings.model == "deepseek-flash"
    assert settings.base_url == "https://api.deepseek.com"
    assert settings.api_key == "test-deepseek-key"


def test_can_switch_provider_by_editing_dotenv(tmp_path):
    """直接写一个临时 .env，验证“只改 .env、不改代码”这条验收标准。"""

    tenant_dir = tmp_path / "tenants" / "demo_company"
    tenant_dir.mkdir(parents=True)
    (tenant_dir / "config.yaml").write_text(
        """
tenant_id: demo_company
llm:
  simulate: fast
llm_profiles:
  fast:
    provider: dashscope
    model: qwen-plus
providers:
  dashscope:
    base_url: https://dashscope.aliyuncs.com/compatible-mode/v1
    api_key_env: DASHSCOPE_API_KEY
    default_model: qwen-plus
  deepseek:
    base_url: https://api.deepseek.com
    api_key_env: DEEPSEEK_API_KEY
    default_model: deepseek-flash
""".strip(),
        encoding="utf-8",
    )
    (tmp_path / ".env").write_text(
        "LLM_PROVIDER=deepseek\nDEEPSEEK_API_KEY=test-deepseek-key\n",
        encoding="utf-8",
    )

    settings = resolve_llm_settings(root=tmp_path, use_dotenv=True)

    assert settings.provider == "deepseek"
    assert settings.model == "deepseek-flash"
    assert settings.api_key == "test-deepseek-key"


def test_can_override_model_from_env(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-key")
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("LLM_MODEL", "deepseek-v4-pro")

    settings = resolve_llm_settings(use_dotenv=False)

    assert settings.model == "deepseek-v4-pro"


def test_minimax_openai_compatible_settings(monkeypatch):
    monkeypatch.setenv("MINIMAX_API_KEY", "test-minimax-key")
    monkeypatch.setenv("LLM_PROVIDER", "minimax")

    settings = resolve_llm_settings(use_dotenv=False)

    assert settings.provider == "minimax"
    assert settings.model == "MiniMax-M3.1-Flash"
    assert settings.base_url == "https://api.minimax.cn/v1"


def test_siliconflow_free_model_settings(monkeypatch):
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-siliconflow-key")
    monkeypatch.setenv("LLM_PROVIDER", "siliconflow")

    settings = resolve_llm_settings(use_dotenv=False)

    assert settings.provider == "siliconflow"
    assert settings.model == "Qwen/Qwen3-8B"
    assert settings.base_url == "https://api.siliconflow.cn/v1"
    assert settings.input_price_cny_per_million == 0
    assert settings.output_price_cny_per_million == 0


def test_bigmodel_free_model_settings(monkeypatch):
    monkeypatch.setenv("ZAI_API_KEY", "test-zai-key")
    monkeypatch.setenv("LLM_PROVIDER", "bigmodel")

    settings = resolve_llm_settings(use_dotenv=False)

    assert settings.provider == "bigmodel"
    assert settings.model == "glm-4.7-flash"
    assert settings.base_url == "https://open.bigmodel.cn/api/paas/v4"
    assert settings.input_price_cny_per_million == 0
    assert settings.output_price_cny_per_million == 0


def test_missing_api_key_has_chinese_error():
    with pytest.raises(ConfigError, match="DASHSCOPE_API_KEY"):
        resolve_llm_settings(use_dotenv=False)


def test_unknown_provider_has_chinese_error(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "not-a-provider")

    with pytest.raises(ConfigError, match="不认识大模型厂商"):
        resolve_llm_settings(use_dotenv=False)
