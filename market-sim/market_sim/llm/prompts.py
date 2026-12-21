"""提示词读取和变量替换。

刻意不用模板引擎：提示词只是文本，只支持 ``{{变量名}}`` 的简单字符串替换，
不执行任何代码，也不嵌套解析变量值里的 ``{{...}}``。
这样商品数据或模型输出里就算出现 ``{{`` 字样，也只会被当作普通文字。
"""

import json
import re

from market_sim.config import project_root
from market_sim.core.errors import EngineError

# 一级标题后面跟着的段落，就是要发给模型的对应部分。
SECTION_SYSTEM = "系统提示词"
SECTION_USER = "用户消息"
SECTION_STAGE = "环节消息（每个环节发送一次）"

_VARIABLE_PATTERN = re.compile(r"\{\{[^{}]+\}\}")
_HEADING_PATTERN = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


def load_prompt_sections(filename: str) -> dict[str, str]:
    """读取 prompts 目录下的一个 Markdown 提示词文件，按一级标题拆成段落。

    返回的字典以标题文字为键（例如 ``系统提示词``），值是该标题到下一个
    一级标题之间的正文。HTML 注释在一级标题之前，不会混进任何段落。
    """

    path = project_root() / "prompts" / filename
    if not path.exists():
        raise EngineError(f"找不到提示词文件：prompts/{filename}")
    text = path.read_text(encoding="utf-8")

    sections: dict[str, str] = {}
    matches = list(_HEADING_PATTERN.finditer(text))
    for index, match in enumerate(matches):
        title = match.group(1).strip()
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections[title] = text[start:end].strip("\n")
    return sections


def render_prompt(template: str, variables: dict[str, object]) -> str:
    """把 ``{{变量名}}`` 替换成变量值。

    替换完成后如果还残留 ``{{...}}``，说明调用方漏传了变量；
    带着模板去问模型只会得到莫名其妙的输出，所以这里直接报错。
    """

    result = template
    for name, value in variables.items():
        result = result.replace("{{" + name + "}}", str(value))
    leftover = _VARIABLE_PATTERN.search(result)
    if leftover:
        raise EngineError(f"提示词变量 {leftover.group(0)} 没有提供对应的值")
    return result


def dump_json(data: object) -> str:
    """结构化内容统一序列化：保留中文、键排序，保证 fake client 的输入稳定。"""

    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def render_concern_topics(topics: dict[str, str]) -> str:
    """把平台的顾虑分类表渲染成多行文本，按平台配置顺序。"""

    return "\n".join(f"{topic}：{label}" for topic, label in topics.items())
