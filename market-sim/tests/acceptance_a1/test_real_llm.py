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
                            "message": {"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)},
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
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            }
        else:
            body = {"error": {"message": "server error", "type": "server_error"}}
        self.responses.append({"status": status, "body": body})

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
                        item = {"status": 500, "body": {"error": {"message": "no scripted response"}}}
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


@pytest.fixture()
def real_settings(fake_server, monkeypatch):
    """指向假服务器的真实装配：密钥用假值，绝不联网。"""
    monkeypatch.setenv("LLM_BASE_URL", fake_server.url())
    monkeypatch.setenv("LLM_MODEL", "test-model")
    return fake_server


# ---------- 2.1 真实客户端装配 ----------

def test_01_missing_key_chinese_error(monkeypatch):
    """[1] 防的：密钥缺失时报英文或泄露内部细节。必须中文提示且不出现密钥值。"""
    monkeypatch.delenv("SILICONFLOW_API_KEY", raising=False)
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
