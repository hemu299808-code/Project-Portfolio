"""后台任务：内存队列 + 单 worker 线程执行模拟。

为什么这样设计：
- run_simulation 是同步函数且内部自己开 asyncio 事件循环，
  必须放在独立线程里跑，否则会把 uvicorn 的事件循环卡死。
- 单 worker = 同一时刻只跑一个模拟。演示规模够用，还是天然限流。
- 进度放在内存登记表里；重启后内存丢失，但数据库里的 queued/running
  会在启动时被标记成 failed（见 app.py 的启动恢复），不会悄悄丢任务。
"""

import os
import queue
import threading

from market_sim.core.errors import EngineError
from market_sim.core.pipeline import make_run_id, run_simulation
from market_sim.db import save_run, update_run_status, utc_now
from market_sim.schemas import SimulationRun


class RunQueue:
    """一个进程内的模拟任务队列。"""

    def __init__(self, engine, tenant_id):
        self.engine = engine
        self.tenant_id = tenant_id
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        # run_id -> (done, total)，worker 每跑完一个买家更新一次。
        self._progress = {}
        self._worker = threading.Thread(target=self._work_loop, daemon=True, name="run-worker")

    def start(self):
        self._worker.start()

    def enqueue(self, product_id, platform_id, n, question):
        """写入 queued 记录并入队，立即返回 run_id。"""
        run_id = make_run_id()
        now = utc_now()
        minimal = SimulationRun(
            run_id=run_id,
            tenant_id=self.tenant_id,
            product_id=product_id,
            platform_id=platform_id,
            question=question,
            status="queued",
            n_personas=n,
            created_at=now,
            updated_at=now,
        )
        save_run(self.engine, minimal)
        self._queue.put((run_id, product_id, platform_id, n, question))
        return run_id

    def progress(self, run_id):
        with self._lock:
            return self._progress.get(run_id)

    def _set_progress(self, run_id, done, total):
        with self._lock:
            self._progress[run_id] = (done, total)

    def _work_loop(self):
        while True:
            run_id, product_id, platform_id, n, question = self._queue.get()
            try:
                run_simulation(
                    self.tenant_id,
                    product_id,
                    platform_id,
                    n,
                    question=question,
                    llm_mode=os.environ.get("MARKET_SIM_LLM_MODE", "fake"),
                    engine=self.engine,
                    run_id=run_id,
                    progress_callback=lambda done, total, rid=run_id: self._set_progress(
                        rid, done, total
                    ),
                )
            except Exception as exc:  # noqa: BLE001 —— 兜底：pipeline 没接住的异常
                # pipeline 自己处理的失败已经入库；这里只补它没接住的（比如数据库断连）。
                message = str(exc)[:200] if str(exc) else "未知错误"
                try:
                    update_run_status(self.engine, self.tenant_id, run_id, "failed", message)
                except EngineError:
                    pass
                except Exception:  # noqa: BLE001 —— 数据库都断了，只能记日志
                    print(f"无法写入失败状态：{run_id}")


def recover_interrupted_runs(engine, tenant_id):
    """启动时把数据库里残留的 queued/running 标记成 failed。

    依据 TECH_STACK：容器重启后要能看到任务失败了，而不是悄悄丢失。
    """
    from market_sim.db import list_runs

    for row in list_runs(engine, tenant_id, limit=100):
        if row["status"] in ("queued", "running"):
            update_run_status(engine, tenant_id, row["run_id"], "failed", "服务重启，任务中断")
