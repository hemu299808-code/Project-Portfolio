"""B2 数据库开发者补充测试：覆盖验收测试之外的实现细节。"""

from datetime import UTC, datetime

import pytest

from market_sim.db import (
    DatabaseError,
    create_db_engine,
    init_db,
    list_runs,
    load_run,
    normalize_database_url,
    save_run,
)
from market_sim.schemas import Persona, SimulationRun, StageResult

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_stage(stage="search"):
    return StageResult(stage=stage, decision="continue", purchase_intent=50)


def make_run(run_id="run-1", tenant="demo_company", personas=2):
    people = [
        Persona(id=f"p{i}", name="虚构买家", age=30, price_sensitivity=3)
        for i in range(1, personas + 1)
    ]
    return SimulationRun(
        run_id=run_id,
        tenant_id=tenant,
        product_id="pulppal-juicer",
        platform_id="amazon_us",
        question="测试问题",
        status="running",
        n_personas=personas,
        personas=people,
        journeys={persona.id: [make_stage()] for persona in people},
        created_at=NOW,
        updated_at=NOW,
    )


@pytest.fixture
def engine(tmp_path):
    db = create_db_engine(f"sqlite:///{(tmp_path / 'own.db').as_posix()}")
    init_db(db)
    yield db
    db.dispose()


def test_postgres_url_is_normalized():
    assert normalize_database_url("postgresql://u:p@h/db").startswith("postgresql+psycopg://")
    assert normalize_database_url("postgres://u:p@h/db").startswith("postgresql+psycopg://")


def test_empty_database_url_file_is_chinese_error(tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("DATABASE_URL_FILE", str(empty))
    from market_sim.db import get_database_url

    with pytest.raises(DatabaseError, match="文件是空的"):
        get_database_url()


def test_incomplete_journey_roundtrip(engine):
    run = make_run(run_id="partial", personas=1)
    run.journeys["p1"] = [make_stage()]
    save_run(engine, run)
    loaded = load_run(engine, "demo_company", "partial")
    assert len(loaded.journeys["p1"]) == 1


def test_report_parts_must_be_together(engine):
    run = make_run(run_id="half-report", personas=1)
    with pytest.raises(DatabaseError, match="同时提供"):
        save_run(engine, run, report_markdown="# 只有 Markdown")


def test_failed_child_insert_rolls_back_run(engine):
    run = make_run(run_id="rollback", personas=1)
    repeated = make_stage(stage="search")
    run.journeys["p1"] = [repeated, repeated]
    with pytest.raises(DatabaseError, match="保存模拟运行失败"):
        save_run(engine, run)
    assert list_runs(engine, "demo_company") == []


def test_loaded_sqlite_time_has_timezone(engine):
    run = make_run(run_id="time", personas=1)
    save_run(engine, run)
    loaded = load_run(engine, "demo_company", "time")
    assert loaded.created_at.tzinfo is not None
    assert loaded.created_at.utcoffset() == NOW.utcoffset()
