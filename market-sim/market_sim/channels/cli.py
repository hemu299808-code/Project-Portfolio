"""命令行入口：在本机终端里和智能体对话。

存在的意义：飞书应用没配好之前，智能体的完整闭环（人话 → 工具 → 模拟 →
完成推送）没法演示也没法手动测。CLI 和飞书共用同一个 AgentBackend，
区别只是消息从键盘进、往屏幕出——所以在终端里演通了，
飞书通道剩下的唯一风险就是「飞书 itself」。
"""

import sys


def render_card_text(card: dict, fallback: str) -> str:
    """把卡片渲染成终端文字版（CLI 没有卡片 UI）。"""

    if not card:
        return fallback
    lines = []
    header = card.get("header") or {}
    title = (header.get("title") or {}).get("content", "")
    if title:
        lines.append(f"== {title} ==")
    for element in card.get("elements") or []:
        if element.get("tag") == "div":
            text = ((element.get("text") or {}).get("content") or "").replace("**", "")
            if text:
                lines.append(text)
            for field in element.get("fields") or []:
                content = ((field.get("text") or {}).get("content") or "").replace("**", "")
                if content:
                    lines.append(content.replace("\n", "：", 1))
    lines.append(f"报告链接：{fallback.split('：')[-1] if '：' in fallback else ''}")
    return "\n".join(line for line in lines if line)


def cleanup_expired_chats(tenant_id: str, engine) -> None:
    """启动时清一次过期对话（SECURITY.md 第 3 节：按 chat_retention_days 保留）。

    为什么放在启动时而不是定时任务：bot 进程可能跑几天也可能跑几分钟，
    定时任务在短生命周期里没意义；启动跑一次零成本，容器化部署每次重启
    都会自然触发。清理失败不阻断启动——删不掉下次再删。
    """

    try:
        from market_sim.config import load_tenant
        from market_sim.db import cleanup_expired_chat_messages

        retention = load_tenant(tenant_id).chat_retention_days
        deleted = cleanup_expired_chat_messages(engine, tenant_id, retention)
        if deleted:
            print(f"已清理 {deleted} 条过期对话记录（保留 {retention} 天）", file=sys.stderr)
    except Exception as exc:  # noqa: BLE001 —— 清理失败不值得阻断服务启动
        print(f"过期对话清理失败（不影响启动）：{exc}", file=sys.stderr)


def run_chat_cli(tenant_id: str, api_base: str, llm_client, engine) -> int:
    """终端多轮对话。输入 quit 或空行退出。"""

    from market_sim.channels.base import AgentBackend

    def print_card(chat_id: str, card: dict, fallback: str) -> None:
        print("\n--- 模拟完成推送 ---")
        print(render_card_text(card, fallback))
        print("--------------------\n")

    cleanup_expired_chats(tenant_id, engine)
    backend = AgentBackend(tenant_id, api_base, llm_client, engine, on_card=print_card)
    print("市场模拟助手（命令行版）。输入 quit 或空行退出。")
    while True:
        try:
            text = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not text or text.lower() in ("quit", "exit"):
            return 0
        reply = backend.handle_message("cli-local", "cli-user", text)
        print(f"助手：{reply}")
        sys.stdout.flush()
