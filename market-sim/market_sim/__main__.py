"""命令行入口。

提供知识库检查、模拟运行、租户数据删除预览/确认、过期对话清理。
所有用户输入错误统一为中文说明 + 退出码 1，不暴露 argparse 的英文 usage，
也不打印 Traceback——这个工具的使用者是业务同事，不是 Python 开发者。
"""

import argparse

from market_sim.config import ConfigError, load_knowledge, load_tenant
from market_sim.core.errors import EngineError
from market_sim.db import (
    DatabaseError,
    cleanup_expired_chat_messages,
    count_tenant_rows,
    create_db_engine,
    init_db,
    purge_tenant,
)


class ChineseArgumentParser(argparse.ArgumentParser):
    """把命令行输入错误统一转成中文说明 + 退出码 1。

    argparse 默认打印英文 usage 并用退出码 2 退出；对业务同事来说
    「usage: ...」这种输出看不出自己哪里写错了。
    """

    def error(self, message):
        print(f"命令行参数有误：{self._translate(message)}")
        print("请检查必填参数是否齐全、参数格式是否正确。")
        raise SystemExit(1)

    @staticmethod
    def _translate(message: str) -> str:
        if message.startswith("the following arguments are required:"):
            missing = message.split(":", 1)[1].strip()
            return f"缺少必填参数 {missing}"
        if "invalid int value" in message:
            return "参数应该是整数，请检查 --n 或 --seed 的值"
        if message.startswith("argument") and "invalid choice" in message:
            return message
        return message


def build_parser() -> argparse.ArgumentParser:
    parser = ChineseArgumentParser(prog="market_sim", description="跨境电商用户决策模拟工具")
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_parser = subparsers.add_parser("check", help="检查租户知识库是否填写正确")
    check_parser.add_argument("--tenant", required=True, help="租户 id，例如 demo_company")

    run_parser = subparsers.add_parser("run", help="运行一次模拟（B3a 阶段只支持 fake 模型）")
    run_parser.add_argument("--tenant", required=True, help="租户 id，例如 demo_company")
    run_parser.add_argument("--product", required=True, help="商品 id，例如 pulppal-juicer")
    run_parser.add_argument("--platform", required=True, help="平台 id，例如 amazon_us")
    run_parser.add_argument("--n", type=int, default=None, help="模拟人数，默认用租户配置")
    run_parser.add_argument("--fake-llm", action="store_true", help="使用离线假模型（B3a 必填）")
    run_parser.add_argument("--question", default="", help="本次模拟想回答的问题")
    run_parser.add_argument("--seed", type=int, default=None, help="随机种子；传入后结果可复现")

    serve_parser = subparsers.add_parser("serve", help="启动 FastAPI 接口服务（B3b，假模型模式）")
    serve_parser.add_argument("--host", default="127.0.0.1", help="监听地址，容器里用 0.0.0.0")
    serve_parser.add_argument("--port", type=int, default=8000, help="监听端口")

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


def run_simulation_command(args) -> int:
    if not args.fake_llm:
        print("B3a 阶段必须加 --fake-llm 使用离线假模型；真实模型接入要到后面的阶段。")
        return 1
    # 延迟导入：check/purge 这些轻命令不需要加载引擎。
    from market_sim.core.pipeline import run_simulation

    try:
        run = run_simulation(
            args.tenant,
            args.product,
            args.platform,
            args.n,
            question=args.question,
            seed=args.seed,
            fake_llm=args.fake_llm,
        )
    except (ConfigError, DatabaseError, EngineError) as exc:
        print(exc)
        return 1

    valid = len(run.stats.get("valid_persona_ids", []))
    print(f"运行完成：{run.run_id}")
    print(f"购买人数：{run.stats.get('purchased', 0)}/{valid}（有效人数）")
    print(f"平均购买意愿：{run.stats.get('avg_purchase_intent', 0)}")
    print("数据库保存状态：已保存")
    print(f"报告 Markdown：outputs/{args.tenant}/{run.run_id}/report.md")
    print(f"前端 JSON：outputs/{args.tenant}/{run.run_id}/run_view.json")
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


def run_serve(host: str, port: int) -> int:
    """启动接口服务。密钥和数据库地址只从环境变量读，打印时不泄露。"""
    import os

    import uvicorn

    from market_sim.db import get_database_url, mask_database_url

    tenant = os.environ.get("MARKET_SIM_TENANT", "demo_company")
    print(f"租户：{tenant}")
    print(f"数据库：{mask_database_url(get_database_url())}")
    print("模型：fake（离线假模型，B3b 阶段不联网不花钱）")
    print(f"接口服务启动在 http://{host}:{port}")
    uvicorn.run("market_sim.api.app:create_app", host=host, port=port, factory=True)
    return 0


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "check":
        return run_check(args.tenant)
    if args.command == "run":
        return run_simulation_command(args)
    if args.command == "serve":
        return run_serve(args.host, args.port)
    if args.command == "purge":
        return run_purge(args.tenant, args.yes)
    if args.command == "cleanup-chat":
        return run_cleanup_chat(args.tenant)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
