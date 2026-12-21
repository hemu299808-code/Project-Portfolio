"""命令行入口。

目前提供知识库检查、租户数据删除预览/确认、过期对话清理；后续里程碑会在这里增加 run 等子命令。
"""

import argparse

from market_sim.config import ConfigError, load_knowledge, load_tenant
from market_sim.db import (
    DatabaseError,
    cleanup_expired_chat_messages,
    count_tenant_rows,
    create_db_engine,
    init_db,
    purge_tenant,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="market_sim", description="跨境电商用户决策模拟工具")
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_parser = subparsers.add_parser("check", help="检查租户知识库是否填写正确")
    check_parser.add_argument("--tenant", required=True, help="租户 id，例如 demo_company")

    purge_parser = subparsers.add_parser("purge", help="删除一个租户在数据库里的全部数据")
    purge_parser.add_argument("--tenant", required=True, help="租户 id，例如 demo_company")
    purge_parser.add_argument("--yes", action="store_true", help="确认真正删除；不加时只预览")

    cleanup_parser = subparsers.add_parser("cleanup-chat", help="清理一个租户的过期对话记录")
    cleanup_parser.add_argument("--tenant", required=True, help="租户 id，例如 demo_company")

    return parser


def run_check(tenant_id: str) -> int:
    try:
        knowledge = load_knowledge(tenant_id)
    except ConfigError as exc:
        # 配置错误是预期内的用户输入问题，打印中文说明即可，不需要 Traceback。
        print(exc)
        return 1

    print(f"租户：{knowledge.tenant.display_name}（{knowledge.tenant.tenant_id}）")
    print(f"平台：{'、'.join(knowledge.platforms)}")
    print(f"商品：{'、'.join(knowledge.products) if knowledge.products else '无'}")
    print("全部通过校验")
    return 0


def _format_counts(counts: dict[str, int]) -> str:
    order = ["runs", "personas", "stage_results", "reports", "chat_messages"]
    parts = [f"{name}：{counts.get(name, 0)}" for name in order]
    return "、".join(parts) + f"、总数：{sum(counts.values())}"


def run_purge(tenant_id: str, confirmed: bool) -> int:
    try:
        engine = create_db_engine()
        init_db(engine)
        if not confirmed:
            counts = count_tenant_rows(engine, tenant_id)
            print("预览（未删除任何数据）：" + _format_counts(counts))
            print("确认要删除时，请重新运行并加上 --yes")
            return 0
        counts = purge_tenant(engine, tenant_id)
        print("已删除：" + _format_counts(counts))
        return 0
    except (ConfigError, DatabaseError) as exc:
        print(exc)
        return 1


def run_cleanup_chat(tenant_id: str) -> int:
    try:
        tenant = load_tenant(tenant_id)
        engine = create_db_engine()
        init_db(engine)
        deleted = cleanup_expired_chat_messages(engine, tenant_id, tenant.chat_retention_days)
        print(f"已清理过期对话：{deleted} 条（保留 {tenant.chat_retention_days} 天）")
        return 0
    except (ConfigError, DatabaseError) as exc:
        print(exc)
        return 1


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "check":
        return run_check(args.tenant)
    if args.command == "purge":
        return run_purge(args.tenant, args.yes)
    if args.command == "cleanup-chat":
        return run_cleanup_chat(args.tenant)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
