"""飞书入口适配器：长连接收消息 → 后台智能体 → 回复和卡片。

结构分两层，这是可测性的关键：
- FeishuBot：纯 Python 核心（去重/分流/队列/worker），事件是 dict、
  发送是注入的函数——验收测试不需要真的飞书。
- run_feishu_bot：把 lark-oapi 长连接接到 FeishuBot 上的薄壳，
  只有这层碰 SDK。
"""

import json
import os
import queue
import sys
import threading
from collections import deque
from collections.abc import Callable

from market_sim.channels.base import AgentBackend
from market_sim.core.errors import EngineError

GROUP_HINT = "请在单聊里找我：群里人多嘴杂，模拟这事咱们私聊说。"
NON_TEXT_HINT = "我暂时只看得懂文字消息，打字告诉我你想分析什么商品吧。"


def load_feishu_credentials() -> tuple[str, str]:
    """从环境变量读飞书凭证，支持 *_FILE 文件方式（SECURITY.md 要求）。

    缺失时报中文错——不静默失败，也不把 secret 放进错误信息。
    """

    def read(name: str) -> str:
        file_var = f"{name}_FILE"
        if os.environ.get(file_var):
            try:
                with open(os.environ[file_var], encoding="utf-8") as handle:
                    return handle.read().strip()
            except OSError:
                raise EngineError(f"读不到 {file_var} 指向的文件：{os.environ[file_var]}") from None
        return os.environ.get(name, "").strip()

    app_id = read("FEISHU_APP_ID")
    app_secret = read("FEISHU_APP_SECRET")
    if not app_id or not app_secret:
        raise EngineError(
            "缺少飞书凭证：请在 .env 里配置 FEISHU_APP_ID 和 FEISHU_APP_SECRET"
            "（或对应的 *_FILE 文件）。配置步骤见 docs/FEISHU_SETUP.md"
        )
    return app_id, app_secret


class FeishuBot:
    """飞书消息的纯 Python 处理核心。

    send_text / send_card 由外部注入：生产环境是 lark SDK 调用，
    测试里是记录桩。message_id 去重防飞书重推——重推是飞书的正常行为
    （几秒内没 ack 就重发），不去重就会重复回复甚至重复发起模拟。
    """

    def __init__(
        self,
        backend: AgentBackend,
        send_text: Callable[[str, str], None],
        send_card: Callable[[str, dict, str], None],
    ):
        self._backend = backend
        self._send_text = send_text
        self._send_card = send_card
        self._seen: deque[str] = deque(maxlen=1000)
        self._seen_set: set[str] = set()
        self._lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue()
        self._worker = threading.Thread(target=self._work, daemon=True)
        self._worker.start()

    # ---------- 去重 ----------

    def _is_duplicate(self, message_id: str) -> bool:
        with self._lock:
            if message_id in self._seen_set:
                return True
            # deque 满了会淘汰最老的：先把它的 id 从 set 里清掉再追加，
            # 两个结构始终保持同步，内存不会涨。
            if len(self._seen) >= (self._seen.maxlen or 1000):
                self._seen_set.discard(self._seen[0])
            self._seen.append(message_id)
            self._seen_set.add(message_id)
            return False

    # ---------- 事件入口（必须快，飞书几秒内要响应） ----------

    def on_event(self, event: dict) -> None:
        """接收一个 receive_v1 事件（dict 形状）。只做解析和入队，不做耗时操作。"""

        try:
            message = event["event"]["message"]
            message_id = message["message_id"]
            chat_id = message["chat_id"]
            chat_type = message.get("chat_type", "p2p")
            msg_type = message.get("message_type", "")
            sender = event["event"].get("sender", {})
            user_id = (sender.get("sender_id") or {}).get("open_id", "unknown")
        except (KeyError, TypeError):
            print("飞书事件形状不认识，已丢弃", file=sys.stderr)
            return

        if self._is_duplicate(message_id):
            return  # 重推：直接丢弃，不回复不处理

        if chat_type != "p2p":
            self._queue.put(("reply", chat_id, None, GROUP_HINT))
            return
        if msg_type != "text":
            self._queue.put(("reply", chat_id, None, NON_TEXT_HINT))
            return

        try:
            text = json.loads(message.get("content") or "{}").get("text", "").strip()
        except json.JSONDecodeError:
            text = ""
        if not text:
            self._queue.put(("reply", chat_id, None, NON_TEXT_HINT))
            return
        self._queue.put(("message", chat_id, user_id, text))

    # ---------- 后台 worker ----------

    def _work(self) -> None:
        while True:
            kind, chat_id, user_id, text = self._queue.get()
            try:
                if kind == "reply":
                    self._send_text(chat_id, text)
                else:
                    reply = self._backend.handle_message(chat_id, user_id, text)
                    self._send_text(chat_id, reply)
            except Exception as exc:  # noqa: BLE001 —— 一条坏消息不能杀死机器人
                print(f"处理飞书消息失败：{type(exc).__name__}", file=sys.stderr)
                try:
                    self._send_text(chat_id, "我这边出了点问题，请稍后再发一次。")
                except Exception:  # noqa: BLE001 —— 发送也失败就只能记日志了
                    print("连错误提示都发不出去", file=sys.stderr)

    # ---------- 完成推送 ----------

    def make_card_sender(self) -> Callable[[str, dict, str], None]:
        """给 AgentBackend 的 on_card 用：卡片发不出去就降级发文字。"""

        def send_card_or_text(chat_id: str, card: dict, fallback: str) -> None:
            try:
                if card:
                    self._send_card(chat_id, card, fallback)
                else:
                    self._send_text(chat_id, fallback)
            except Exception as exc:  # noqa: BLE001 —— 推送失败不炸 watcher
                print(f"卡片发送失败：{type(exc).__name__}", file=sys.stderr)
                try:
                    self._send_text(chat_id, fallback)
                except Exception:  # noqa: BLE001
                    print("降级文字也发不出去", file=sys.stderr)

        return send_card_or_text


def run_feishu_bot(tenant_id: str, api_base: str, llm_client, engine) -> int:
    """生产入口：接 lark-oapi 长连接。这一层是唯一碰 SDK 的地方。"""

    import lark_oapi as lark

    from market_sim.channels.cli import cleanup_expired_chats

    app_id, app_secret = load_feishu_credentials()
    cleanup_expired_chats(tenant_id, engine)

    # 先建发送函数，再建 bot（bot 的 on_card 要用）
    client = (
        lark.Client.builder()
        .app_id(app_id)
        .app_secret(app_secret)
        .log_level(lark.LogLevel.INFO)
        .build()
    )

    def send_text(chat_id: str, text: str) -> None:
        from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody

        body = (
            CreateMessageRequestBody.builder()
            .receive_id(chat_id)
            .msg_type("text")
            .content(json.dumps({"text": text}, ensure_ascii=False))
            .build()
        )
        request = (
            CreateMessageRequest.builder().receive_id_type("chat_id").request_body(body).build()
        )
        response = client.im.v1.message.create(request)
        if not response.success():
            raise EngineError(f"飞书发消息失败：错误码 {response.code}")

    def send_card(chat_id: str, card: dict, fallback: str) -> None:
        from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody

        body = (
            CreateMessageRequestBody.builder()
            .receive_id(chat_id)
            .msg_type("interactive")
            .content(json.dumps(card, ensure_ascii=False))
            .build()
        )
        request = (
            CreateMessageRequest.builder().receive_id_type("chat_id").request_body(body).build()
        )
        response = client.im.v1.message.create(request)
        if not response.success():
            raise EngineError(f"飞书发卡片失败：错误码 {response.code}")

    # backend 需要 on_card，on_card 又需要 bot——循环依赖用转发闭包解开：
    # 先转发到一个空格子，bot 建好后把真正的发送函数放进去。
    card_sender: dict = {}

    def forward_card(chat_id: str, card: dict, fallback: str) -> None:
        sender = card_sender.get("fn")
        if sender is not None:
            sender(chat_id, card, fallback)

    backend = AgentBackend(tenant_id, api_base, llm_client, engine, on_card=forward_card)
    bot = FeishuBot(backend, send_text, send_card)
    card_sender["fn"] = bot.make_card_sender()

    def handle_event(data) -> None:
        # lark SDK 把事件包成对象：转成 dict 喂给可测的核心
        try:
            raw = json.loads(data.event.message.model_dump_json()) if hasattr(data, "event") else {}
            event_dict = {
                "event": {
                    "message": raw,
                    "sender": json.loads(data.event.sender.model_dump_json())
                    if hasattr(data.event, "sender")
                    else {},
                }
            }
        except Exception:  # noqa: BLE001 —— SDK 对象形状变了也不能炸回调
            print("飞书事件解析失败", file=sys.stderr)
            return
        bot.on_event(event_dict)

    handler = (
        lark.EventDispatcherHandler.builder("", "")
        .register_p2_im_message_receive_v1(handle_event)
        .build()
    )
    ws_client = lark.ws.Client(
        app_id, app_secret, event_handler=handler, log_level=lark.LogLevel.INFO
    )
    print("飞书机器人已启动（长连接模式）。Ctrl+C 停止。")
    ws_client.start()  # 阻塞运行
    return 0
