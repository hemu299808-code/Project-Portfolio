"""A2 验收测试：飞书通道 + 智能体。

对应 docs/A2_TEST_STANDARD.md 第 1 节的 33 条。
铁律：不联网、不花钱、不靠运气。
- 飞书 SDK 全部 mock（事件是构造的 dict，发送是记录桩）
- 智能体模型用剧本式假模型（精确测试循环逻辑，不测真模型脾气）
- HTTP 传输层注入 TestClient——API 的路由/校验/队列真跑，只省 TCP
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from market_sim.llm.client import ChatResult, ToolCall
from market_sim.llm.usage import TokenUsage

_ZERO = TokenUsage()


# ---------- 可编程假 OpenAI 服务器（chat 工具通道的传输层测试用） ----------


class FakeOpenAIServer:
    """和 A1 同款的 127.0.0.1 假服务器：script 响应、记录请求体。"""

    def __init__(self):
        self.responses = []
        self.requests = []
        self._server = None
        self._thread = None

    def url(self):
        return f"http://127.0.0.1:{self.port}/v1"

    def add_json_response(self, body, status=200):
        self.responses.append({"status": status, "body": body})

    def add_tool_call_response(self, name, arguments, call_id="call-1", content=""):
        """构造一个标准的 tool_calls 响应。"""
        self.responses.append(
            {
                "status": 200,
                "body": {
                    "id": "chatcmpl-x",
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": content,
                                "tool_calls": [
                                    {
                                        "id": call_id,
                                        "type": "function",
                                        "function": {"name": name, "arguments": arguments},
                                    }
                                ],
                            },
                            "finish_reason": "tool_calls",
                        }
                    ],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
                },
            }
        )

    def add_text_response(self, content):
        self.responses.append(
            {
                "status": 200,
                "body": {
                    "id": "chatcmpl-x",
                    "model": "test-model",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": content},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
                },
            }
        )

    def start(self):
        server_self = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length)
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
                pass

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
def http_client(fake_server):
    """指向假服务器的最小 LLMClient。"""
    from market_sim.config import LLMSettings
    from market_sim.llm.client import LLMClient

    settings = LLMSettings(
        purpose="agent",
        profile="test",
        provider="test",
        model="test-model",
        base_url=fake_server.url(),
        api_key="test-key",
    )
    return LLMClient(settings)


# ---------- 剧本式假模型（智能体循环测试用） ----------


class ScriptedAgent:
    """按剧本出牌的假模型：每幕要么要调工具，要么回文字。"""

    def __init__(self, script):
        # script: list，每项是 ("tool", name, args) 或 ("text", content)
        self.script = list(script)
        self.messages_seen = []

    def chat(self, messages, *, tools=None, max_tokens=None, **kwargs):
        self.messages_seen.append(list(messages))
        if not self.script:
            return ChatResult(content="剧本用完了", model="script", usage=_ZERO)
        step = self.script.pop(0)
        if step[0] == "text":
            return ChatResult(content=step[1], model="script", usage=_ZERO)
        _, name, args = step
        return ChatResult(
            content="",
            model="script",
            usage=_ZERO,
            tool_calls=[
                ToolCall(
                    id=f"call-{len(self.messages_seen)}",
                    name=name,
                    arguments=args,
                    arguments_raw=json.dumps(args),
                )
            ],
        )


# ---------- 通用小固件 ----------


@pytest.fixture()
def memory_engine(tmp_path):
    """文件库而不是 :memory:——SQLite 内存库每个连接各一份，
    worker 线程（飞书通道）换了个连接就看不到表，本地绿线上红最难查。"""
    from market_sim.db import create_db_engine, init_db

    db_path = tmp_path / "test.db"
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(engine)
    return engine


@pytest.fixture()
def api_test_client(tmp_path):
    """真跑 API 逻辑（fake 引擎）的 TestClient + 配套的 poster。"""
    from fastapi.testclient import TestClient

    from market_sim.api.app import create_app

    db_path = tmp_path / "api-test.db"
    app = create_app(tenant_id="demo_company", database_url=f"sqlite:///{db_path.as_posix()}")
    client = TestClient(app)

    def poster(url, payload):
        response = client.post("/api/runs", json=payload)
        try:
            return response.status_code, response.json()
        except Exception:
            return response.status_code, {}

    return client, poster


# ---------- 1.1 工具调用通道（测试 1-5） ----------

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "demo_tool",
            "description": "演示",
            "parameters": {"type": "object", "properties": {}},
        },
    }
]


def test_01_tools_in_request_body(fake_server, http_client):
    """[1] 防的：工具描述在传输中变形。传给 chat() 的 tools 必须原样进请求体。"""
    fake_server.add_text_response("你好")
    http_client.chat([{"role": "user", "content": "hi"}], tools=TOOL_SCHEMAS)
    assert fake_server.requests[0]["tools"] == TOOL_SCHEMAS


def test_02_tool_calls_parsed(fake_server, http_client):
    """[2] 防的：arguments 是 JSON 字符串，不解析就没法执行工具。"""
    fake_server.add_tool_call_response(
        "start_simulation", '{"n_personas": 20, "platform": "amazon_us"}'
    )
    result = http_client.chat([{"role": "user", "content": "hi"}], tools=TOOL_SCHEMAS)
    assert len(result.tool_calls) == 1
    call = result.tool_calls[0]
    assert call.id == "call-1"
    assert call.name == "start_simulation"
    assert call.arguments == {"n_personas": 20, "platform": "amazon_us"}


def test_03_bad_arguments_json_no_crash(fake_server, http_client):
    """[3] 防的：小模型输出坏 JSON 把智能体循环炸死。"""
    fake_server.add_tool_call_response("broken", "{这不是json")
    result = http_client.chat([{"role": "user", "content": "hi"}], tools=TOOL_SCHEMAS)
    assert result.tool_calls[0].arguments == {}
    assert result.tool_calls[0].arguments_raw == "{这不是json"


def test_04_no_tools_behavior_unchanged(fake_server, http_client):
    """[4] 防的：A1 全部现有调用回归。不传 tools 时响应无 tool_calls 是空列表。"""
    fake_server.add_text_response("普通回复")
    result = http_client.chat([{"role": "user", "content": "hi"}])
    assert result.tool_calls == []
    assert result.content == "普通回复"
    assert "tools" not in fake_server.requests[0]


def test_05_extra_body_and_tools_coexist(fake_server, http_client):
    """[5] 防的：思考模式开关和工具调用互斥。"""
    fake_server.add_text_response("ok")
    http_client.chat(
        [{"role": "user", "content": "hi"}],
        tools=TOOL_SCHEMAS,
        extra_body={"enable_thinking": True},
    )
    body = fake_server.requests[0]
    assert body["tools"] == TOOL_SCHEMAS
    assert body["enable_thinking"] is True


# ---------- 1.2 智能体工具（测试 6-13） ----------


def test_06_list_products_no_tenant_param():
    """[6] 防的：模型自己指定 tenant_id 看到别人家数据——架构级红线。"""
    from market_sim.agent.tools import build_tools

    tools = build_tools("demo_company", "http://x")
    for schema in tools.schemas:
        props = schema["function"]["parameters"].get("properties", {})
        assert "tenant_id" not in props
    result = tools.execute("list_products", {})
    names = [p["name"] for p in result["products"]]
    assert any("PulpPal" in name for name in names)


def test_07_get_product_missing_chinese_error():
    """[7] 防的：工具抛栈把循环炸死，或英文错误被原样转给用户。"""
    from market_sim.agent.tools import build_tools

    tools = build_tools("demo_company", "http://x")
    result = tools.execute("get_product", {"product_id": "不存在的商品"})
    assert "error" in result
    assert "不存在" in result["error"]


def test_08_list_platforms():
    """[8] 防的：平台清单和租户配置脱节。demo 只有 amazon_us。"""
    from market_sim.agent.tools import build_tools

    tools = build_tools("demo_company", "http://x")
    result = tools.execute("list_platforms", {})
    ids = [p["platform_id"] for p in result["platforms"]]
    assert ids == ["amazon_us"]


def test_09_estimate_cost_fields():
    """[9] 防的：智能体被问「多少钱」时现编数字。"""
    from market_sim.agent.tools import build_tools

    tools = build_tools("demo_company", "http://x")
    result = tools.execute("estimate_cost", {"n_personas": 20, "platform": "amazon_us"})
    assert result["estimated_input_tokens"] > 0
    assert result["estimated_minutes"] >= 1


def test_10_start_simulation_over_limit_refused(api_test_client):
    """[10] 防的：费用失控。n=500 被拒，且没有真的发起运行。"""
    client, poster = api_test_client
    from market_sim.agent.tools import build_tools

    tools = build_tools("demo_company", "http://test", poster=poster)
    result = tools.execute(
        "start_simulation",
        {"product_id": "pulppal-juicer", "platform": "amazon_us", "n_personas": 500},
    )
    assert result.get("refused") is True
    assert "50" in result["error"]
    # 没有真的发起：API 里没有任何运行记录
    assert client.get("/api/runs").json() == []


def test_11_start_simulation_legit(api_test_client):
    """[11] 防的：工具以为发起了其实没发起。n=20 时 API 里真出现运行记录。"""
    client, poster = api_test_client
    from market_sim.agent.tools import build_tools

    started = []
    tools = build_tools("demo_company", "http://test", on_run_started=started.append, poster=poster)
    result = tools.execute(
        "start_simulation",
        {"product_id": "pulppal-juicer", "platform": "amazon_us", "n_personas": 20},
    )
    assert result.get("started") is True
    assert result["run_id"].startswith("run-")
    assert started == [result["run_id"]]
    runs = client.get("/api/runs").json()
    assert any(run["run_id"] == result["run_id"] for run in runs)


def test_12_overrides_refused():
    """[12] 防的：悄悄忽略用户要求。overrides 本阶段不支持，必须拒绝。"""
    from market_sim.agent.tools import build_tools

    tools = build_tools("demo_company", "http://x")
    result = tools.execute(
        "start_simulation",
        {
            "product_id": "pulppal-juicer",
            "platform": "amazon_us",
            "n_personas": 20,
            "overrides": {"price": 1},
        },
    )
    assert result.get("refused") is True
    assert "对照实验" in result["error"]


def test_13_api_unreachable_chinese_error():
    """[13] 防的：api 挂了 bot 整个崩掉。死端口返回中文错误 dict。"""
    from market_sim.agent.tools import build_tools

    def dead_poster(url, payload):
        raise OSError("connection refused")

    tools = build_tools("demo_company", "http://127.0.0.1:9", poster=dead_poster)
    result = tools.execute(
        "start_simulation",
        {"product_id": "pulppal-juicer", "platform": "amazon_us", "n_personas": 20},
    )
    assert "error" in result
    assert "连不上" in result["error"]


# ---------- 1.3 智能体循环（测试 14-20） ----------


def _loop_setup(memory_engine, script, poster=None):
    """装一套循环测试环境：剧本模型 + 工具 + demo 租户。"""
    from market_sim.agent.tools import build_tools
    from market_sim.config import load_knowledge

    knowledge = load_knowledge("demo_company")
    poster = poster or (lambda u, p: (200, {"run_id": "run-x"}))
    tools = build_tools("demo_company", "http://test", poster=poster)
    client = ScriptedAgent(script)
    return knowledge, tools, client


def test_14_full_multi_round_loop(memory_engine):
    """[14] 防的：循环骨架错误——这是智能体的心脏。
    剧本三幕跑完，工具按顺序执行，结果以 tool 角色追加。"""
    from market_sim.agent.loop import run_agent_turn

    knowledge, tools, client = _loop_setup(
        memory_engine,
        [
            ("tool", "list_products", {}),
            (
                "tool",
                "start_simulation",
                {"product_id": "pulppal-juicer", "platform": "amazon_us", "n_personas": 20},
            ),
            ("text", "已经开始模拟了"),
        ],
    )
    reply = run_agent_turn(
        "demo_company",
        "c1",
        "u1",
        "帮我看看榨汁杯",
        tenant=knowledge.tenant,
        llm_client=client,
        tools=tools,
        engine=memory_engine,
    )
    assert reply == "已经开始模拟了"
    # 第三轮时 messages 里应该有两个 tool 结果
    third_round_messages = client.messages_seen[-1]
    tool_messages = [m for m in third_round_messages if m.get("role") == "tool"]
    assert len(tool_messages) == 2
    assert "pulppal" in tool_messages[0]["content"]
    assert "run_id" in tool_messages[1]["content"]


def test_15_max_six_rounds(memory_engine):
    """[15] 防的：模型犯傻时死循环烧钱。永远要调工具时 6 轮后兜底。"""
    from market_sim.agent.loop import run_agent_turn

    knowledge, tools, client = _loop_setup(
        memory_engine,
        [("tool", "list_products", {})] * 20,  # 永远要调
    )
    reply = run_agent_turn(
        "demo_company",
        "c1",
        "u1",
        "随便",
        tenant=knowledge.tenant,
        llm_client=client,
        tools=tools,
        engine=memory_engine,
    )
    assert "处理不了" in reply or "换个说法" in reply
    # 最多 6 轮模型调用
    assert len(client.messages_seen) <= 6


def test_16_conversation_persisted(memory_engine):
    """[16] 防的：多轮对话没有记忆。用户消息和助手回复都要落库。"""
    from market_sim.agent.loop import run_agent_turn
    from market_sim.db import list_chat_messages

    knowledge, tools, client = _loop_setup(memory_engine, [("text", "你好，我是助手")])
    run_agent_turn(
        "demo_company",
        "c-persist",
        "u1",
        "你好",
        tenant=knowledge.tenant,
        llm_client=client,
        tools=tools,
        engine=memory_engine,
    )
    rows = list_chat_messages(memory_engine, "demo_company", "c-persist")
    roles = [r["role"] for r in rows]
    assert "user" in roles and "assistant" in roles
    contents = [r["content"] for r in rows]
    assert "你好" in contents and "你好，我是助手" in contents


def test_17_history_in_context(memory_engine):
    """[17] 防的：每轮都是失忆对话。预置历史要出现在 messages 里（正序）。"""
    from market_sim.agent.loop import run_agent_turn
    from market_sim.db import append_chat_message

    knowledge, tools, client = _loop_setup(memory_engine, [("text", "回复")])
    append_chat_message(
        memory_engine,
        "demo_company",
        "c-hist",
        message_id="m1",
        role="user",
        user_id="u1",
        content="最早的问题",
    )
    append_chat_message(
        memory_engine,
        "demo_company",
        "c-hist",
        message_id="m2",
        role="assistant",
        user_id="bot",
        content="最早的回答",
    )
    run_agent_turn(
        "demo_company",
        "c-hist",
        "u1",
        "新问题",
        tenant=knowledge.tenant,
        llm_client=client,
        tools=tools,
        engine=memory_engine,
    )
    messages = client.messages_seen[0]
    texts = [m.get("content", "") for m in messages]
    assert "最早的问题" in texts and "最早的回答" in texts
    # 正序：最早的在新问题之前
    assert texts.index("最早的问题") < texts.index("新问题")


def test_18_tool_error_circled_back(memory_engine):
    """[18] 防的：一个工具 bug 终结整个对话。异常以 dict 回给模型。"""
    from market_sim.agent.loop import run_agent_turn

    knowledge, tools, client = _loop_setup(
        memory_engine,
        [("tool", "不存在的工具", {}), ("text", "圆回来了")],
    )
    reply = run_agent_turn(
        "demo_company",
        "c1",
        "u1",
        "测试",
        tenant=knowledge.tenant,
        llm_client=client,
        tools=tools,
        engine=memory_engine,
    )
    assert reply == "圆回来了"
    # 第二轮 messages 里的 tool 结果是错误 dict 而不是异常
    second = client.messages_seen[-1]
    tool_msg = [m for m in second if m.get("role") == "tool"][0]
    assert "error" in tool_msg["content"]


def test_19_system_prompt_rendered(memory_engine):
    """[19] 防的：提示词模板破洞。公司名/上限/默认人数正确渲染，无残留占位符。"""
    from market_sim.agent.loop import run_agent_turn

    knowledge, tools, client = _loop_setup(memory_engine, [("text", "ok")])
    run_agent_turn(
        "demo_company",
        "c1",
        "u1",
        "hi",
        tenant=knowledge.tenant,
        llm_client=client,
        tools=tools,
        engine=memory_engine,
    )
    system = client.messages_seen[0][0]
    assert system["role"] == "system"
    assert "{{" not in system["content"]
    assert "50" in system["content"]  # max_personas
    assert "20" in system["content"]  # default_personas


def test_20_cross_tenant_isolation(memory_engine):
    """[20] 防的：串话泄露别家对话。租户 A 的历史不进租户 B 的上下文。"""
    from market_sim.agent.loop import run_agent_turn
    from market_sim.db import append_chat_message

    knowledge, tools, client = _loop_setup(memory_engine, [("text", "ok")])
    # 往"另一个租户"的相同 chat_id 塞秘密（直接违反隔离地插入，模拟最坏情况）
    append_chat_message(
        memory_engine,
        "other_tenant",
        "shared-chat",
        message_id="m1",
        role="user",
        user_id="u9",
        content="别家的秘密",
    )
    run_agent_turn(
        "demo_company",
        "shared-chat",
        "u1",
        "新问题",
        tenant=knowledge.tenant,
        llm_client=client,
        tools=tools,
        engine=memory_engine,
    )
    all_text = str(client.messages_seen[0])
    assert "别家的秘密" not in all_text


# ---------- 1.4 CLI 通道（测试 21） ----------


def test_21_cli_one_round(memory_engine, monkeypatch, capsys):
    """[21] 防的：CLI 适配器 wiring 错误。一轮对话输出助手回复。"""
    from market_sim.channels.cli import run_chat_cli

    inputs = iter(["你好", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))
    client = ScriptedAgent([("text", "我是助手，很高兴见你")])
    code = run_chat_cli("demo_company", "http://test", client, memory_engine)
    assert code == 0
    out = capsys.readouterr().out
    assert "我是助手，很高兴见你" in out


# ---------- 1.5 飞书通道（测试 22-27，全 mock） ----------


def make_event(text="你好", message_id="om-1", chat_id="oc-1", chat_type="p2p", msg_type="text"):
    return {
        "event": {
            "sender": {"sender_id": {"open_id": "ou-user1"}},
            "message": {
                "message_id": message_id,
                "chat_id": chat_id,
                "chat_type": chat_type,
                "message_type": msg_type,
                "content": json.dumps({"text": text}, ensure_ascii=False),
            },
        }
    }


def make_bot(memory_engine, script=None):
    """装一个全 mock 的飞书机器人：发送是记录桩。"""
    from market_sim.channels.base import AgentBackend
    from market_sim.channels.feishu import FeishuBot

    sent_texts = []
    sent_cards = []

    def send_text(chat_id, text):
        sent_texts.append((chat_id, text))

    def send_card(chat_id, card, fallback):
        sent_cards.append((chat_id, card, fallback))

    client = ScriptedAgent(script or [("text", "智能体回复")])
    backend = AgentBackend(
        "demo_company", "http://test", client, memory_engine, on_card=lambda c, card, fb: None
    )
    bot = FeishuBot(backend, send_text, send_card)
    return bot, sent_texts, sent_cards


def wait_for(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_22_text_triggers_agent(memory_engine):
    """[22] 防的：事件解析 wiring 错误。文本事件触发智能体并收到回复。"""
    bot, sent_texts, _ = make_bot(memory_engine)
    bot.on_event(make_event("你好"))
    assert wait_for(lambda: len(sent_texts) == 1)
    assert sent_texts[0][0] == "oc-1"
    assert sent_texts[0][1] == "智能体回复"


def test_23_duplicate_message_id_replied_once(memory_engine):
    """[23] 防的：飞书重推导致重复回复/重复发起模拟——花钱。"""
    bot, sent_texts, _ = make_bot(memory_engine)
    event = make_event("你好", message_id="om-dup")
    bot.on_event(event)
    bot.on_event(event)  # 同一 message_id 重推
    bot.on_event(event)
    assert wait_for(lambda: len(sent_texts) == 1)
    time.sleep(0.3)  # 再等一会确认没有第二条
    assert len(sent_texts) == 1


def test_24_non_text_no_crash(memory_engine):
    """[24] 防的：用户发个表情机器人就崩。"""
    bot, sent_texts, _ = make_bot(memory_engine)
    bot.on_event(make_event(msg_type="image"))
    assert wait_for(lambda: len(sent_texts) == 1)
    assert "文字" in sent_texts[0][1]


def test_25_group_chat_hint(memory_engine):
    """[25] 防的：群里多人串话/隐私泄露。群聊只回引导语，不走智能体。"""
    bot, sent_texts, _ = make_bot(memory_engine, script=[("text", "不该出现")])
    bot.on_event(make_event(chat_type="group"))
    assert wait_for(lambda: len(sent_texts) == 1)
    assert "单聊" in sent_texts[0][1]


def test_26_missing_credentials_chinese(monkeypatch):
    """[26] 防的：静默失败/英文栈/泄露密钥。缺凭证中文报错。"""
    monkeypatch.delenv("FEISHU_APP_ID", raising=False)
    monkeypatch.delenv("FEISHU_APP_SECRET", raising=False)
    monkeypatch.delenv("FEISHU_APP_ID_FILE", raising=False)
    monkeypatch.delenv("FEISHU_APP_SECRET_FILE", raising=False)
    from market_sim.channels.feishu import load_feishu_credentials
    from market_sim.core.errors import EngineError

    with pytest.raises(EngineError) as excinfo:
        load_feishu_credentials()
    message = str(excinfo.value)
    assert "飞书凭证" in message
    assert "FEISHU_SETUP" in message


def test_27_send_failure_worker_survives(memory_engine):
    """[27] 防的：一次网络抖动杀死整个机器人。发送失败 worker 存活。"""
    from market_sim.channels.base import AgentBackend
    from market_sim.channels.feishu import FeishuBot

    calls = []

    def flaky_send(chat_id, text):
        calls.append(text)
        if len(calls) == 1:
            raise OSError("网络抖动")

    client = ScriptedAgent([("text", "第一条回复"), ("text", "第二条回复")])
    backend = AgentBackend(
        "demo_company", "http://test", client, memory_engine, on_card=lambda c, card, fb: None
    )
    bot = FeishuBot(backend, flaky_send, lambda c, card, fb: None)
    bot.on_event(make_event("第一条", message_id="om-a"))
    assert wait_for(lambda: len(calls) >= 1)
    # 第一条发送炸了，worker 应该还活着，第二条照常
    bot.on_event(make_event("第二条", message_id="om-b"))
    assert wait_for(lambda: len(calls) >= 2)


# ---------- 1.6 卡片（测试 28-31） ----------


def sample_report():
    # 形状对齐 GET /api/runs/{id} 的真实返回（B3b 的合同）——
    # 卡片测试只有按真实形状喂数据，才能守住生产环境的渲染链路。
    return {
        "n_personas": 20,
        "purchased": 6,
        "product": {"id": "p1", "name": "PulpPal 便携榨汁杯", "price_usd": 39.99},
        "platform": {"id": "amazon_us", "label": "亚马逊美国"},
        "conclusion": "有需求但漏液差评挡住了近一半的人。",
        "stages": [
            {"id": "search_card", "label": "搜索结果"},
            {"id": "detail_page", "label": "详情页"},
            {"id": "reviews", "label": "评价区"},
            {"id": "checkout", "label": "结账"},
        ],
        "funnel": [
            {"stage": "reviews", "entered": 20, "left": 11, "top_reason": "漏液差评"},
            {"stage": "checkout", "entered": 9, "left": 3, "top_reason": "运费"},
        ],
        "concerns": [
            {"topic": "quality_leak", "label": "漏液", "mentions": 9},
            {"topic": "battery", "label": "续航没写清", "mentions": 7},
            {"topic": "price", "label": "比同类贵", "mentions": 6},
        ],
        "recommendations": {
            "product": [
                {"priority": 1, "title": "修密封圈，详情页放防漏测试"},
                {"priority": 2, "title": "写清充一次电能打几杯"},
            ],
            "ops": [{"priority": 1, "title": "逐条回复漏液差评"}],
        },
    }


def test_28_card_structure_valid():
    """[28] 防的：卡片 JSON 非法被飞书拒收。结构自检无问题。"""
    from market_sim.channels.feishu_card import build_result_card, validate_card

    card = build_result_card(sample_report(), "/runs/run-x", 0.0)
    assert validate_card(card) == []


def test_29_card_data_correct():
    """[29] 防的：卡片上的数字和报告对不上。"""
    from market_sim.channels.feishu_card import build_result_card

    card = build_result_card(sample_report(), "/runs/run-x", 0.6)
    dump = str(card)
    assert "30%" in dump  # 6/20
    assert "评价区" in dump  # 流失最多
    assert "漏液 9 位" in dump
    assert "修密封圈" in dump
    assert "¥0.60" in dump
    assert "PulpPal" in card["header"]["title"]["content"]


def test_30_card_degrades_but_keeps_essentials():
    """[30] 防的：残缺报告让用户收到空白卡片。缺啥省啥但三样硬货在。"""
    from market_sim.channels.feishu_card import build_result_card, validate_card

    report = sample_report()
    del report["concerns"]
    del report["recommendations"]
    card = build_result_card(report, "/runs/run-x", None)
    assert validate_card(card) == []
    dump = str(card)
    assert "30%" in dump
    assert "/runs/run-x" in dump
    assert "模拟结果" in dump  # 免责声明


def test_31_card_truncation():
    """[31] 防的：模型写小作文撑爆卡片尺寸。"""
    from market_sim.channels.feishu_card import build_result_card

    report = sample_report()
    report["conclusion"] = "长" * 500
    report["recommendations"] = {"product": [{"priority": 1, "title": "改" * 200}], "ops": []}
    card = build_result_card(report, "/runs/run-x", 0.0)
    dump = str(card)
    assert "长" * 101 not in dump
    assert "改" * 41 not in dump
    assert "…" in dump


# ---------- 1.7 集成闭环（测试 32-33） ----------


def test_32_full_chain_offline(tmp_path, memory_engine):
    """[32] 防的：watcher 和通道的接线断裂——飞书闭环的离线替身。
    假智能体发起模拟 → watcher 检测到完成 → 卡片推送（全程离线）。"""
    from fastapi.testclient import TestClient

    from market_sim.agent.tools import build_tools
    from market_sim.api.app import create_app
    from market_sim.channels.base import RunWatcher
    from market_sim.llm.fake_agent import FakeAgentClient

    db_path = tmp_path / "chain.db"
    app = create_app(tenant_id="demo_company", database_url=f"sqlite:///{db_path.as_posix()}")
    # 必须用 with：starlette 只在进入上下文时跑 lifespan，
    # 而模拟 worker 线程在 lifespan 里启动——否则队列永远没人消费（卡 queued）。
    client = TestClient(app)
    client.__enter__()
    # 注：测试结束不显式退出也没关系——进程退出时 daemon 线程随之消失。

    def poster(url, payload):
        # 假智能体发起 n=20；测试里等不起——改成 2 人（fake 引擎秒完）
        payload = dict(payload, n_personas=2)
        response = client.post("/api/runs", json=payload)
        return response.status_code, response.json()

    def getter(path):
        response = client.get(path)
        return response.json()

    pushed = []

    def on_card(chat_id, card, fallback):
        pushed.append((chat_id, card, fallback))

    # 手工拼装 backend（注入 poster/getter/快轮询），逻辑和生产的 AgentBackend 一致
    watcher = RunWatcher("http://test", on_card, getter=getter, poll_interval=0.2)
    from market_sim.agent.loop import run_agent_turn
    from market_sim.config import load_knowledge

    knowledge = load_knowledge("demo_company")

    def register_watch_factory(chat_id):
        return lambda run_id: watcher.watch(run_id, chat_id)

    tools = build_tools(
        "demo_company",
        "http://test",
        on_run_started=register_watch_factory("cli-local"),
        poster=poster,
    )
    reply = run_agent_turn(
        "demo_company",
        "cli-local",
        "u1",
        "帮我看看榨汁杯在美国亚马逊卖不卖得动",
        tenant=knowledge.tenant,
        llm_client=FakeAgentClient(),
        tools=tools,
        engine=memory_engine,
    )
    assert "模拟" in reply
    # watcher 应该在几秒内推送完成卡片
    assert wait_for(lambda: len(pushed) == 1, timeout=30)
    chat_id, card, fallback = pushed[0]
    assert chat_id == "cli-local"
    # 卡片或降级文字至少有一个带着结果
    assert card or "下单" in fallback


def test_33_self_certified_offline():
    """[33] 防的：偷偷联网。本测试文件没有任何真实外部地址。"""
    from pathlib import Path

    source = Path(__file__).read_text(encoding="utf-8")
    # 允许 127.0.0.1 和占位符；不允许真实域名
    # 禁词拼接构造：原样写出来这个测试就永远过不了（文件里就有它）。
    fragments = [
        ("open.", "feishu.cn"),
        ("api.", "siliconflow"),
        ("dash", "scope"),
        ("openai", ".com"),
    ]
    for forbidden in (a + b for a, b in fragments):
        assert forbidden not in source
