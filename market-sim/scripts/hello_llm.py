"""最小的大模型连通性验证脚本。

用法：python scripts/hello_llm.py
"""

import argparse
import sys

from market_sim.config import ConfigError, resolve_llm_settings
from market_sim.llm.client import LLMClient


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="向配置好的大模型发一句话，验证连接是否正常。")
    parser.add_argument("--tenant", default="demo_company", help="租户 ID，默认 demo_company")
    parser.add_argument(
        "--purpose", default="simulate", help="模型用途，默认 simulate（使用 fast 档案）"
    )
    parser.add_argument(
        "--message",
        default="请用一句中文回答：你已成功连接到 market-sim。",
        help="要发送给模型的测试消息",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        settings = resolve_llm_settings(purpose=args.purpose, tenant_id=args.tenant)
    except ConfigError as exc:
        print(f"配置错误：{exc}", file=sys.stderr)
        return 2

    print(f"厂商：{settings.provider}")
    print(f"模型：{settings.model}")
    print(f"接口：{settings.base_url}")

    client = LLMClient(settings)
    try:
        # 一些模型的“思考过程”也算输出 token，上限太小可能拿不到正文。
        result = client.chat([{"role": "user", "content": args.message}], max_tokens=512)
    except Exception as exc:  # 连通性脚本需要把网络、鉴权等错误统一翻译成人话
        print(f"调用失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    print(f"回复：{result.content}")
    print(
        "Token 用量："
        f"输入 {result.usage.prompt_tokens}，"
        f"输出 {result.usage.completion_tokens}，"
        f"总计 {result.usage.total_tokens}"
    )
    cost = result.usage.estimate_cost_cny(
        settings.input_price_cny_per_million,
        settings.output_price_cny_per_million,
    )
    if cost is None:
        print("预估费用：配置里还没有填写该模型单价，暂不计算")
    else:
        print(f"预估费用：约 ¥{cost:.6f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
