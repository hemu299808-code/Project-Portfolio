# 后端镜像：FastAPI + 模拟引擎。
# 安全规则逐条对应 docs/SECURITY.md 第 1 节：
# 普通用户运行、版本固定、日志到 stdout、不含 .env 和 outputs。
FROM python:3.11-slim-bookworm

# 不生成 .pyc（只读文件系统下写不进去）、日志不缓冲直接到 stdout。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 先装依赖再复制代码：依赖不变时可以用构建缓存，加快 CI。
# 用 editable 安装（pip install -e）：project_root() 是按包所在位置向上找一层，
# 普通安装会把包放进 site-packages，tenants/platforms 就找不到了；
# editable 安装让包留在 /app，和仓库目录结构一致，知识库路径不用改代码。
COPY market-sim/pyproject.toml market-sim/README.md ./
COPY market-sim/market_sim ./market_sim
# 先升级打包工具链：基础镜像自带的 wheel 0.45.1 / jaraco.context 5.3.0 有 HIGH 级
# CVE（Trivy 在 CI 里实际扫出来的），修复版已发布数月，升级是标准做法。
RUN pip install --no-cache-dir --upgrade pip setuptools wheel jaraco.context \
    && pip install --no-cache-dir -e .

# CPython 的 ensurepip 里捆着一份旧版 setuptools/pip 的 wheel 安装包（只有「在容器里
# 创建 venv」才会用到），pip upgrade 碰不到它，但漏洞扫描会扫出里面的旧版本。运行容器不需要建 venv，删掉。
RUN rm -f /usr/local/lib/python3*/ensurepip/_bundled/*.whl

# 【调试】Trivy 仍报 setuptools 70.3.0 但 ensurepip 不是源头（3.11 捆的是 79.0.1）。
# 把全文件系统的 setuptools 痕迹打进构建日志，定位后删除，然后再去掉这一步。
RUN echo "== setuptools files in image ==" \
    && find / -iname "*setuptools*" -not -path "/proc/*" -not -path "/sys/*" 2>/dev/null | grep -iv "site-packages/setuptools" | head -40

# 知识库和提示词是只读数据，运行时按文件读取。
COPY market-sim/tenants ./tenants
COPY market-sim/platforms ./platforms
COPY market-sim/prompts ./prompts

# 普通用户，不用 root（SECURITY.md 硬性要求）。
RUN useradd --create-home app && mkdir -p /app/outputs && chown -R app:app /app
USER app

EXPOSE 8000
CMD ["python", "-m", "market_sim", "serve", "--host", "0.0.0.0", "--port", "8000"]
