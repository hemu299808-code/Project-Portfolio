import sys
from pathlib import Path

# 让验收测试能 import scripts.eval_*（评估台架脚本）。
sys.path.insert(0, str(Path(__file__).resolve().parent))
