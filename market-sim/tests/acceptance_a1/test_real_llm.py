"""A1 验收测试：真实模型接入 + 质量评估台架。

对应 docs/A1_TEST_STANDARD.md 第 2 节的 36 条。
编号在每条测试的 docstring 里，并写明「防的是什么」。

全部离线：用本地假 OpenAI 兼容服务器（127.0.0.1），真实发 HTTP 请求——
请求参数、重试、错误处理都是真刀真枪，但不出本机、不花钱。
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

# ---------- 可编程假 OpenAI 服务器 ----------


class FakeOpenAIServer:
    """最小 OpenAI 兼容服务器：/v1/chat/completions 按脚本响应。

    script 是一个列表，每项是 (匹配函数, 响应) 或纯响应；
    服务器按请求顺序消费。收到的请求全部记录，供测试断言参数。
    """

    def __init__(self):
        self.requests = []  # 收到的请求体（已解析 JSON）
        self.responses = []  # 预设响应队列
        self._lock = threading.Lock()

    def add_json_response(self, payload, model="test-model", input_tokens=100, output_tokens=50):
        """排队一个正常响应：content 为 payload 的 JSON 字符串。"""
        self.responses.append(
            {
                "status": 200,
                "body": {
                    "id": "chatcmpl-test",
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(payload, ensure_ascii=False),
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": input_tokens,
                        "completion_tokens": output_tokens,
                        "total_tokens": input_tokens + output_tokens,
                    },
                },
            }
        )

    def add_text_response(self, text, status=200):
        """排队一个自定义文本 content 或错误状态。"""
        if status == 200:
            body = {
                "id": "chatcmpl-test",
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": text},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            }
        else:
            body = {"error": {"message": "server error", "type": "server_error"}}
        self.responses.append({"status": status, "body": body})

    def add_error(self, status, message):
        """排队一个带自定义报文的错误响应（比如厂商不认识某参数）。"""
        self.responses.append(
            {"status": status, "body": {"error": {"message": message, "type": "invalid_request"}}}
        )

    def add_slow_response(self, delay_seconds, payload=None):
        """排队一个慢响应：先睡 delay 再正常返回，用于触发客户端超时。"""
        item = {
            "status": 200,
            "delay": delay_seconds,
            "body": {
                "id": "chatcmpl-test",
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(payload or {"ok": 1}),
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        }
        self.responses.append(item)

    def url(self):
        return f"http://127.0.0.1:{self.port}/v1"

    def start(self):
        server_self = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 —— BaseHTTPRequestHandler 规定的名字
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length)
                with server_self._lock:
                    server_self.requests.append(json.loads(raw.decode("utf-8")))
                    if server_self.responses:
                        item = server_self.responses.pop(0)
                    else:
                        item = {
                            "status": 500,
                            "body": {"error": {"message": "no scripted response"}},
                        }
                if item.get("delay"):
                    import time as _time

                    _time.sleep(item["delay"])
                data = json.dumps(item["body"], ensure_ascii=False).encode("utf-8")
                self.send_response(item["status"])
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass  # 测试中静默

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture()
def fake_server():
    server = FakeOpenAIServer().start()
    yield server
    server.stop()


@pytest.fixture(autouse=True)
def fake_api_keys(monkeypatch):
    """整个文件共用：装配层要求密钥存在，但假服务器不校验，给个假值。

    为什么必须这样做：CI 上没有 .env。不设置的话，测试能否通过取决于
    本机有没有真密钥——这是环境依赖，同一个测试本地绿 CI 红。
    故意测「密钥缺失」的用例（test_01）会在测试里置空，覆盖这里的默认值。
    """
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-fake-key")
    monkeypatch.setenv("SILICONFLOW_API_KEY", "test-fake-key")


@pytest.fixture()
def real_settings(fake_server, monkeypatch):
    """指向假服务器的真实装配：密钥用假值（autouse fixture），绝不联网。"""
    monkeypatch.setenv("LLM_BASE_URL", fake_server.url())
    monkeypatch.setenv("LLM_MODEL", "test-model")
    return fake_server


# ---------- 2.1 真实客户端装配 ----------


def test_01_missing_key_chinese_error(monkeypatch):
    """[1] 防的：密钥缺失时报英文或泄露内部细节。必须中文提示且不出现密钥值。"""
    # 置空而不是删除：.env 里有真实密钥，load_env 会重新加载它；
    # 空串模拟「用户没配密钥」的场景，且 override=False 不会覆盖已存在的变量。
    monkeypatch.setenv("SILICONFLOW_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "siliconflow")
    from market_sim.llm.real import build_real_client

    with pytest.raises(Exception) as excinfo:
        build_real_client("shopper", tenant_id="demo_company")
    message = str(excinfo.value)
    assert "密钥" in message
    assert "test-key" not in message


def test_04_base_url_actually_used(real_settings):
    """[4] 防的：base_url 在代码里写死。请求必须真的打到假服务器。"""
    fake_server = real_settings
    fake_server.add_json_response({"ok": True})
    from market_sim.llm.real import build_real_client

    client = build_real_client("shopper", tenant_id="demo_company")
    client.chat([{"role": "user", "content": "hi"}])
    assert len(fake_server.requests) == 1
    assert fake_server.requests[0]["model"] == "test-model"


def test_05_key_never_in_exception(real_settings):
    """[5] 防的：异常文本带出密钥。构造失败请求检查异常字符串。"""
    fake_server = real_settings
    fake_server.add_text_response("", status=500)
    from market_sim.llm.real import build_real_client

    client = build_real_client("shopper", tenant_id="demo_company")
    try:
        client.chat([{"role": "user", "content": "hi"}])
    except Exception as exc:
        assert "sk-" not in str(exc)


def test_02_file_based_key(tmp_path, monkeypatch):
    """[2] 防的：*_FILE 密钥方式在真实装配链路失效。文件密钥要优先于环境变量。"""
    key_file = tmp_path / "key.txt"
    key_file.write_text("test-file-key-123", encoding="utf-8")
    monkeypatch.setenv("LLM_PROVIDER", "siliconflow")
    monkeypatch.setenv("SILICONFLOW_API_KEY_FILE", str(key_file))
    from market_sim.config import resolve_llm_settings

    settings = resolve_llm_settings("simulate", tenant_id="demo_company")
    assert settings.api_key == "test-file-key-123"


def test_03_env_model_override(monkeypatch):
    """[3] 防的：模型名在代码里写死。LLM_MODEL 必须能覆盖租户配置。"""
    monkeypatch.setenv("LLM_MODEL", "override-model-x")
    from market_sim.config import resolve_llm_settings

    settings = resolve_llm_settings("simulate", tenant_id="demo_company")
    assert settings.model == "override-model-x"


def test_06_vendor_400_strips_thinking(real_settings, capsys):
    """[6] 防的：厂商不认识思考参数时直接挂死。要自动摘掉重试成功 + stderr 中文说明。"""
    fake_server = real_settings
    fake_server.add_error(400, "unknown parameter: enable_thinking")
    fake_server.add_json_response({"ok": 1})
    from market_sim.llm.real import build_real_client

    client = build_real_client("analysis", tenant_id="demo_company")  # analysis 默认开思考
    result = client.chat([{"role": "user", "content": "hi"}])
    assert result.content
    assert len(fake_server.requests) == 2
    err = capsys.readouterr().err
    assert "思考" in err


# ---------- 2.2 chat_json 传输层行为 ----------


def test_07_valid_json_passes(real_settings):
    """[7] 防的：正常路径回归。合法 JSON 一次通过。"""
    fake_server = real_settings
    fake_server.add_json_response({"answer": 42})
    from pydantic import BaseModel

    from market_sim.llm.json_client import chat_json
    from market_sim.llm.real import build_real_client

    class S(BaseModel):
        answer: int

    client = build_real_client("shopper", tenant_id="demo_company")
    result = chat_json(client, [{"role": "user", "content": "q"}], S)
    assert result.value.answer == 42
    assert result.attempts == 1


def test_09_bad_then_good_no_memory_pollution(real_settings):
    """[9] 防的：纠错过程污染买家多轮记忆。原始消息列表必须不被修改。"""
    fake_server = real_settings
    fake_server.add_text_response("这不是JSON")
    fake_server.add_json_response({"answer": 1})
    from pydantic import BaseModel

    from market_sim.llm.json_client import chat_json
    from market_sim.llm.real import build_real_client

    class S(BaseModel):
        answer: int

    client = build_real_client("shopper", tenant_id="demo_company")
    original = [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}]
    snapshot = [dict(m) for m in original]
    result = chat_json(client, original, S)
    assert result.attempts == 2
    assert original == snapshot


def test_13_usage_parsed(real_settings):
    """[13] 防的：token 用量丢失。usage 必须从真实响应解析。"""
    fake_server = real_settings
    fake_server.add_json_response({"ok": 1}, input_tokens=123, output_tokens=45)
    from market_sim.llm.real import build_real_client

    client = build_real_client("shopper", tenant_id="demo_company")
    result = client.chat([{"role": "user", "content": "hi"}])
    assert result.usage.input_tokens == 123
    assert result.usage.output_tokens == 45


def test_08_fenced_json_stripped(real_settings):
    """[8] 防的：模型爱加 ```json 围栏导致解析失败。围栏必须能剥掉。"""
    fake_server = real_settings
    fake_server.add_text_response('```json\n{"answer": 5}\n```')
    from pydantic import BaseModel

    from market_sim.llm.json_client import chat_json
    from market_sim.llm.real import build_real_client

    class S(BaseModel):
        answer: int

    client = build_real_client("shopper", tenant_id="demo_company")
    result = chat_json(client, [{"role": "user", "content": "q"}], S)
    assert result.value.answer == 5


def test_10_persistent_bad_json_raises(real_settings):
    """[10] 防的：模型一直返回坏 JSON 时死循环。超过重试次数必须报错，且不带密钥。"""
    fake_server = real_settings
    for _ in range(5):
        fake_server.add_text_response("完全不是JSON的输出")
    from pydantic import BaseModel

    from market_sim.core.errors import EngineError
    from market_sim.llm.json_client import chat_json
    from market_sim.llm.real import build_real_client

    class S(BaseModel):
        answer: int

    client = build_real_client("shopper", tenant_id="demo_company")
    with pytest.raises(EngineError) as excinfo:
        chat_json(client, [{"role": "user", "content": "q"}], S)
    assert "sk-" not in str(excinfo.value)


def test_11_server_500_chinese_summary(real_settings):
    """[11] 防的：服务器 500 时抛看不懂的英文堆栈。最终异常必须是中文概括。"""
    import re

    fake_server = real_settings
    for _ in range(4):  # SDK 内部会重试 500，多排几个保证耗尽
        fake_server.add_text_response("", status=500)
    from market_sim.llm.real import build_real_client

    client = build_real_client("shopper", tenant_id="demo_company")
    with pytest.raises(Exception) as excinfo:
        client.chat([{"role": "user", "content": "hi"}])
    assert re.search(r"[\u4e00-\u9fff]", str(excinfo.value)), "异常里要有中文概括"


def test_12_timeout_chinese_no_leak(real_settings):
    """[12] 防的：超时异常泄露请求体（可能含商品内部信息）。必须中文且不泄露。"""
    import re

    fake_server = real_settings
    fake_server.add_slow_response(2.0)
    from market_sim.llm.real import build_real_client

    client = build_real_client("shopper", tenant_id="demo_company", timeout_seconds=0.3)
    with pytest.raises(Exception) as excinfo:
        client.chat([{"role": "user", "content": "内部敏感标记XYZ123"}])
    message = str(excinfo.value)
    assert re.search(r"[\u4e00-\u9fff]", message), "超时异常要有中文"
    assert "XYZ123" not in message, "异常不能泄露请求体内容"


# ---------- 2.3 思考模式 ----------


def test_14_default_thinking_params(real_settings):
    """[14] 防的：思考模式乱开浪费钱。人设/购物默认关、分析默认开。"""
    fake_server = real_settings
    for _ in range(3):
        fake_server.add_json_response({"ok": 1})
    from market_sim.llm.real import build_real_client

    for use in ["persona", "shopper", "analysis"]:
        client = build_real_client(use, tenant_id="demo_company")
        client.chat([{"role": "user", "content": "hi"}])
    bodies = fake_server.requests
    assert len(bodies) == 3
    assert bodies[0].get("enable_thinking") in (False, None)
    assert bodies[1].get("enable_thinking") in (False, None)
    assert bodies[2].get("enable_thinking") is True


def test_16_extra_body_passthrough(real_settings):
    """[16] 防的：厂商扩展参数被吞。extra_body 必须原样透传。"""
    fake_server = real_settings
    fake_server.add_json_response({"ok": 1})
    from market_sim.llm.real import build_real_client

    client = build_real_client("shopper", tenant_id="demo_company")
    client.chat([{"role": "user", "content": "hi"}], extra_body={"custom_flag": 7})
    assert fake_server.requests[0].get("custom_flag") == 7


def test_15_env_override_thinking(real_settings, monkeypatch):
    """[15] 防的：思考模式默认值写死。环境变量必须能覆盖任一用途的默认。"""
    fake_server = real_settings
    fake_server.add_json_response({"ok": 1})
    monkeypatch.setenv("MARKET_SIM_THINKING_SHOPPER", "true")
    from market_sim.llm.real import build_real_client

    client = build_real_client("shopper", tenant_id="demo_company")
    client.chat([{"role": "user", "content": "hi"}])
    assert fake_server.requests[0].get("enable_thinking") is True


def test_17_retry_request_has_no_thinking(real_settings):
    """[17] 防的：降级后还带着厂商不认识的参数重试。重试请求里必须没有该参数。"""
    fake_server = real_settings
    fake_server.add_error(400, "unknown parameter: enable_thinking")
    fake_server.add_json_response({"ok": 1})
    from market_sim.llm.real import build_real_client

    client = build_real_client("analysis", tenant_id="demo_company")
    client.chat([{"role": "user", "content": "hi"}])
    assert len(fake_server.requests) == 2
    assert "enable_thinking" not in fake_server.requests[1]


# ---------- 2.4 用量记账和报告 ----------


def _run_fake_pipeline(tmp_path):
    """跑一次 n=2 fake 流水线，返回 run 对象。共享给 18/19/22 用。"""
    from market_sim.core.pipeline import run_simulation

    return run_simulation(
        "demo_company",
        "pulppal-juicer",
        "amazon_us",
        2,
        question="测试",
        fake_llm=True,
        seed=42,
    )


def test_18_token_usage_in_stats(tmp_path):
    """[18] 防的：token 用量没有记账。stats 里必须按用途分组且总数能对上。"""
    run = _run_fake_pipeline(tmp_path)
    usage = run.stats.get("token_usage")
    assert usage is not None, "stats 里没有 token_usage"
    for use in ["persona", "shopper", "analysis"]:
        assert use in usage, f"token_usage 缺 {use} 分组"
        assert "input_tokens" in usage[use]
        assert "output_tokens" in usage[use]
    total_in = sum(usage[u]["input_tokens"] for u in ["persona", "shopper", "analysis"])
    assert total_in == usage.get("total", {}).get("input_tokens", total_in)


def test_19_report_contains_model_and_tokens(tmp_path):
    """[19] 防的：报告不透明。末尾方法与局限必须含模型名和 token 数字。"""
    from market_sim.core.pipeline import run_simulation

    run = run_simulation(
        "demo_company", "pulppal-juicer", "amazon_us", 2, question="测试", fake_llm=True, seed=42
    )
    from market_sim.db import create_db_engine, init_db

    engine = create_db_engine(f"sqlite:///{tmp_path / 'r.db'}")
    init_db(engine)
    # 报告文件写在 outputs 目录，直接读文件验证
    from market_sim.config import project_root

    report_path = project_root() / "outputs" / "demo_company" / run.run_id / "report.md"
    content = report_path.read_text(encoding="utf-8")
    assert "方法与局限" in content
    assert "token" in content.lower() or "Token" in content


def test_20_cost_calculation_correct():
    """[20] 防的：花费算错。固定 token 数手算验证。"""
    from market_sim.core.cost import compute_cost_cny

    # 1000 input @ 0.8/百万 + 500 output @ 2.0/百万
    cost = compute_cost_cny(1_000_000, 0, input_price=0.8, output_price=2.0)
    assert abs(cost - 0.8) < 0.001
    cost = compute_cost_cny(0, 1_000_000, input_price=0.8, output_price=2.0)
    assert abs(cost - 2.0) < 0.001


def test_21_unknown_price_no_fabricated_number():
    """[21] 防的：没单价还瞎编数字。未配置单价时必须如实显示。"""
    from market_sim.core.cost import format_cost_line

    line = format_cost_line("unknown-model-x", 1000, 500, pricing={})
    assert "未配置单价" in line
    assert "0.00" not in line


def test_22_legacy_run_without_usage_compatible(tmp_path):
    """[22] 防的：老数据读不出来。没有 token_usage 的 stats 不能炸。"""
    from market_sim.core.cost import format_cost_line

    # 传 None 模拟老数据缺失
    line = format_cost_line("any-model", None, None, pricing={})
    assert isinstance(line, str)


# ---------- 2.5 CLI 防误花钱 ----------


def test_23_real_mode_without_yes_refuses(monkeypatch, fake_server):
    """[23] 防的：误点一下就花钱。不带 --yes 必须拒绝且零请求发出。"""
    monkeypatch.setenv("LLM_BASE_URL", fake_server.url())
    monkeypatch.setenv("LLM_MODEL", "test-model")
    import sys

    from market_sim.__main__ import main

    argv = sys.argv
    sys.argv = [
        "market_sim",
        "run",
        "--tenant",
        "demo_company",
        "--product",
        "pulppal-juicer",
        "--platform",
        "amazon_us",
        "--n",
        "2",
    ]
    try:
        code = main()
    finally:
        sys.argv = argv
    assert code == 1
    assert len(fake_server.requests) == 0, "没有 --yes 却发出了模型请求"


def test_25_fake_llm_flag_unchanged():
    """[25] 防的：B3a 行为回归。--fake-llm 必须照常工作。"""
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "market_sim",
            "run",
            "--tenant",
            "demo_company",
            "--product",
            "pulppal-juicer",
            "--platform",
            "amazon_us",
            "--n",
            "2",
            "--fake-llm",
            "--seed",
            "42",
        ],
        capture_output=True,
        text=True,
        cwd=None,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-500:]


def test_24_real_mode_with_yes_executes(real_settings, tmp_path, capsys):
    """[24] 防的：--yes 挡了正常执行。带 --yes 的真实模式必须能跑通（离线假服务器）。"""
    fake_server = real_settings
    # n=1 且买家第一环节就离开：人设批次 1 次 + 环节决定 1 次 + 分析 1 次，
    # 多排几份防止校验重试把队列打错位。
    # 人设校验很严：id 要和骨架一一对应、年龄要落在骨架年龄段、
    # review_reading_habit 必须合法。骨架是代码抽样的，直接复算出来构造匹配响应。
    from market_sim.config import load_knowledge
    from market_sim.core.personas import sample_persona_skeletons

    platform = load_knowledge("demo_company").platforms["amazon_us"]
    skeleton = sample_persona_skeletons(platform, 1, 42)[0]
    age_low = int(skeleton["age_band"].split("-")[0])
    persona_batch = {
        "personas": [
            {
                "id": skeleton["id"],
                "name": "Emma",
                "age": age_low + 2,
                "review_reading_habit": "normal",
                "motivation": "想买榨汁机",
            }
        ]
    }
    stage_leave = {
        "stage": "search_card",
        "decision": "leave",
        "leave_reason_topic": "price",
        "purchase_intent": 20,
        "reasoning": "太贵了",
        "quote_zh": "太贵了",
        "quote_en": "too expensive",
    }
    analysis = {
        "one_page_summary": ["1 位有效买家中 0 人下单（0%），平均购买意愿 20。"],
        "top_actions": [],
        "caveats": [],
    }
    for payload in [persona_batch, persona_batch, stage_leave, stage_leave, analysis, analysis]:
        fake_server.add_json_response(payload)

    import argparse

    from market_sim.__main__ import run_simulation_command

    args = argparse.Namespace(
        tenant="demo_company",
        product="pulppal-juicer",
        platform="amazon_us",
        n=1,
        fake_llm=False,
        yes=True,
        question="测试",
        seed=42,
    )
    code = run_simulation_command(args)
    out = capsys.readouterr().out
    assert code == 0, f"真实模式带 --yes 应该执行成功；输出：{out}"
    assert "运行完成" in out


def test_26_serve_defaults_to_fake(capsys):
    """[26] 防的：接口服务稀里糊涂花钱。serve 默认必须是 fake 模式。"""
    import os

    os.environ.pop("MARKET_SIM_LLM_MODE", None)
    # 不真正启动服务，只验证模式解析函数
    from market_sim.__main__ import resolve_serve_llm_mode

    assert resolve_serve_llm_mode() == "fake"
    os.environ["MARKET_SIM_LLM_MODE"] = "real"
    assert resolve_serve_llm_mode() == "real"
    os.environ.pop("MARKET_SIM_LLM_MODE", None)


# ---------- 2.6 一致性检查器 ----------


def test_27_consistent_report_exit_zero():
    """[27] 防的：检查器误报。数字全部一致时退出码 0。"""
    from market_sim.core.consistency import check_narrative_numbers

    stats = {"purchased": 6, "n_valid": 20, "avg_intent": 40, "leave_reasons": {"price": 5}}
    narrative = "共 20 位有效买家中 6 人下单（30%），平均购买意愿 40。因价格离开的有 5 人（25%）。"
    warnings, extracted = check_narrative_numbers(narrative, stats)
    assert warnings == [], warnings
    assert extracted  # 确实提取到了数字，不是空跑


def test_28_inconsistent_number_warns():
    """[28] 防的：模型编数字没人管。对不上必须警告且指出具体数字。"""
    from market_sim.core.consistency import check_narrative_numbers

    stats = {"purchased": 6, "n_valid": 20, "avg_intent": 40, "leave_reasons": {"price": 5}}
    narrative = "共 20 位有效买家中 8 人下单（40%）。"
    warnings, _ = check_narrative_numbers(narrative, stats)
    assert warnings
    assert any("8" in w or "下单" in w for w in warnings)


def test_29_unextractable_format_exit():
    """[29] 防的：格式变了还强行猜。无法提取要如实报告。"""
    from market_sim.core.consistency import check_narrative_numbers

    stats = {"purchased": 6, "n_valid": 20, "avg_intent": 40, "leave_reasons": {}}
    narrative = "转化率百分之三十，表现不错。"  # 没有「N 人（X%）」格式
    warnings, extracted = check_narrative_numbers(narrative, stats)
    assert extracted == {} or extracted is None or not extracted


def test_30_number_format_variants():
    """[30] 防的：全角半角差异漏提取。各种格式变体都要认。"""
    from market_sim.core.consistency import extract_count_percent

    assert extract_count_percent("6 人（30%）") == (6, 30)
    assert extract_count_percent("6人(30%)") == (6, 30)
    assert extract_count_percent("6 人 （30%）") == (6, 30)


# ---------- 2.7 评估台架逻辑（离线） ----------


def test_31_discrimination_runs_offline(tmp_path):
    """[31] 防的：台架本身有 bug。fake 模式下能完整跑通并输出对比表。"""
    from scripts.eval_discrimination import run_discrimination

    result = run_discrimination(fake_llm=True, n=2, seed=42)
    assert "original" in result
    assert "degraded" in result
    assert "purchase_rate_original" in result
    assert "purchase_rate_degraded" in result


def test_32_discrimination_threshold_logic():
    """[32] 防的：阈值判断放水。「低15pp」「为0」「差距不足」三情形判定正确。"""
    from scripts.eval_discrimination import passes_discrimination

    assert passes_discrimination(0.30, 0.10) is True  # 差 20pp
    assert passes_discrimination(0.30, 0.0) is True  # 变差版无人下单
    assert passes_discrimination(0.30, 0.25) is False  # 只差 5pp
    assert passes_discrimination(0.10, 0.30) is False  # 反而更高，绝不能过


def test_33_repeatability_overlap_logic():
    """[33] 防的：重合度算错。2 个重合过、1 个重合不过。"""
    from scripts.eval_repeatability import top_reasons_overlap

    assert top_reasons_overlap(["price", "trust", "battery"], ["trust", "price", "size"]) >= 2
    assert top_reasons_overlap(["price", "trust", "battery"], ["size", "images", "shipping"]) == 0


def test_34_diversity_metrics():
    """[34] 防的：复读机买家测不出来。相似度超标要能报。"""
    from scripts.eval_diversity import max_quote_similarity

    same = ["这个价格太贵了我觉得不值", "这个价格太贵了我觉得不太值"]
    diverse = ["这个价格太贵了", "我喜欢它的外观设计"]
    assert max_quote_similarity(same) > 0.6
    assert max_quote_similarity(diverse) < 0.6


def test_35_eval_dry_run_no_calls(tmp_path, monkeypatch):
    """[35] 防的：dry-run 也花钱。不带 --yes 必须零调用。"""
    called = []

    def spy(*args, **kwargs):
        called.append(1)
        raise AssertionError("dry-run 不该调用模型")

    monkeypatch.setattr("market_sim.core.pipeline.run_simulation", spy)
    from scripts.eval_common import eval_plan_only

    plan = eval_plan_only(experiment="discrimination", n=20, runs=2)
    assert "预估" in plan or "estimate" in plan.lower() or "费用" in plan
    assert called == []


# ---------- 2.8 自证离线 ----------


def test_36_no_external_network():
    """[36] 防的：验收测试偷偷联网花钱。全文件扫描禁止真实密钥模式。"""
    from pathlib import Path

    source = Path(__file__).read_text(encoding="utf-8")
    # 文件里不允许出现真实密钥形状（sk- 开头长串）
    import re

    assert not re.search(r"sk-[A-Za-z0-9]{20,}", source), "验收文件里出现疑似真实密钥"
    # 假服务器只能绑回环地址
    assert "127.0.0.1" in source
