"""命令行入口。

B1 先提供 check 子命令；后续里程碑会在同一个入口里增加 run 等子命令。
"""

import argparse

from market_sim.config import ConfigError, load_knowledge


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="market_sim", description="跨境电商用户决策模拟工具")
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_parser = subparsers.add_parser("check", help="检查租户知识库是否填写正确")
    check_parser.add_argument("--tenant", required=True, help="租户 id，例如 demo_company")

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


def main() -> int:
    args = build_parser().parse_args()
    if args.command == "check":
        return run_check(args.tenant)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
