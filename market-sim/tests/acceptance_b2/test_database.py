import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import inspect
from sqlalchemy.engine.url import make_url
from sqlalchemy.exc import SQLAlchemyError

from market_sim.db import (
    DatabaseError,
    append_chat_message,
    cleanup_expired_chat_messages,
    count_tenant_rows,
    create_db_engine,
    init_db,
    list_chat_messages,
    list_runs,
    load_report,
    load_run,
    mask_database_url,
    metadata,
    purge_tenant,
    save_report,
    save_run,
    update_run_status,
)
from market_sim.schemas import Concern, Persona, SimulationRun, StageResult

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def make_persona(persona_id="p1"):
    return Persona(id=persona_id, name="虚构买家", age=32, price_sensitivity=3)


def make_stage(decision="continue", stage="search"):
    return StageResult(
        stage=stage,
        decision=decision,
        leave_reason_topic="other" if decision == "leave" else None,
        reasoning="测试",
        concerns=[Concern(topic="price", detail="有点贵", severity=2)],
        purchase_intent=55,
    )


def make_run(run_id="run-1", tenant="demo_company", status="running", personas=2):
    people = [make_persona(f"p{i}") for i in range(1, personas + 1)]
    return SimulationRun(
        run_id=run_id,
        tenant_id=tenant,
        product_id="pulppal-juicer",
        platform_id="amazon_us",
        question="测试问题",
        status=status,
        n_personas=personas,
        overrides={"n": personas},
        personas=people,
        journeys={p.id: [make_stage(), make_stage(stage="details")] for p in people},
        stats={"漏斗": {"search": personas}, "nested": {"a": [1, 2]}},
        analysis={"summary": "中文 '引号' 测试"},
        usage={"total_tokens": 100},
        created_at=NOW,
        updated_at=NOW,
        finished_at=NOW if status in {"completed", "failed"} else None,
    )


@pytest.fixture
def engine(tmp_path):
    external = os.getenv("MARKET_SIM_TEST_DATABASE_URL")
    if external:
        parsed = make_url(external)
        if not (parsed.database or "").endswith("_test"):
            pytest.fail("PostgreSQL 测试数据库名必须以 _test 结尾")
        db_engine = create_db_engine(external)
        metadata.drop_all(db_engine)
    else:
        db_engine = create_db_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    init_db(db_engine)
    yield db_engine
    if external:
        metadata.drop_all(db_engine)
    db_engine.dispose()


def save_sample(engine, tenant="demo_company", run_id="run-1"):
    run = make_run(run_id=run_id, tenant=tenant)
    save_run(engine, run, {"sections": []}, "# 报告")
    return run


def test_valid_simulation_run():
    assert make_run().run_id == "run-1"


@pytest.mark.parametrize("value", [0, 6])
def test_persona_price_sensitivity_rejected(value):
    with pytest.raises(ValidationError):
        Persona(id="p", name="x", age=30, price_sensitivity=value)


@pytest.mark.parametrize(
    "field,value",
    [("age", -1), ("age", 121), ("budget_usd", 0), ("budget_usd", float("inf"))],
)
def test_persona_ranges_rejected(field, value):
    values = {"id": "p", "name": "x", "age": 30, "price_sensitivity": 3, field: value}
    with pytest.raises(ValidationError):
        Persona(**values)


@pytest.mark.parametrize("decision", ["buy", "", None])
def test_stage_decision_rejected(decision):
    with pytest.raises(ValidationError):
        StageResult(stage="s", decision=decision, purchase_intent=1)


@pytest.mark.parametrize("intent", [-1, 101])
def test_purchase_intent_range(intent):
    with pytest.raises(ValidationError):
        StageResult(stage="s", decision="continue", purchase_intent=intent)


@pytest.mark.parametrize("severity", [0, 4])
def test_concern_severity_range(severity):
    with pytest.raises(ValidationError):
        Concern(topic="x", severity=severity)


def test_leave_requires_reason():
    with pytest.raises(ValidationError):
        StageResult(stage="s", decision="leave", purchase_intent=1)


def test_continue_forbids_reason():
    with pytest.raises(ValidationError):
        StageResult(stage="s", decision="continue", leave_reason_topic="price", purchase_intent=1)


def test_status_rejected():
    with pytest.raises(ValidationError):
        make_run(status="done")


def test_duplicate_persona_rejected():
    run = make_run(personas=1)
    run.personas.append(make_persona("p1"))
    with pytest.raises(ValidationError):
        SimulationRun.model_validate(run.model_dump())


def test_unknown_journey_persona_rejected():
    data = make_run(personas=1).model_dump()
    data["journeys"] = {"missing": []}
    with pytest.raises(ValidationError):
        SimulationRun.model_validate(data)


def test_naive_datetime_rejected():
    data = make_run().model_dump()
    data["created_at"] = datetime(2026, 1, 1)
    with pytest.raises(ValidationError):
        SimulationRun.model_validate(data)


def test_non_utc_time_is_normalized():
    data = make_run().model_dump()
    data["created_at"] = datetime(2026, 1, 1, 8, tzinfo=timezone(timedelta(hours=8)))
    run = SimulationRun.model_validate(data)
    assert run.created_at == NOW
    assert run.created_at.tzinfo == UTC


def test_nan_in_json_rejected():
    data = make_run().model_dump()
    data["stats"] = {"bad": float("nan")}
    with pytest.raises(ValidationError):
        SimulationRun.model_validate(data)


def test_non_json_types_rejected():
    data = make_run().model_dump()
    data["stats"] = {"bad": ("不是", "JSON 基本类型")}
    with pytest.raises(ValidationError):
        SimulationRun.model_validate(data)


def test_completed_requires_finished_time():
    data = make_run(status="completed").model_dump()
    data["finished_at"] = None
    with pytest.raises(ValidationError):
        SimulationRun.model_validate(data)


def test_extra_fields_preserved():
    persona = Persona(id="p", name="x", age=30, price_sensitivity=3, custom_note="保留")
    assert persona.custom_note == "保留"


def test_default_sqlite_url_is_in_outputs(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL_FILE", raising=False)
    monkeypatch.setattr("market_sim.db.load_env", lambda: None)
    from market_sim.db import get_database_url

    assert "outputs" in get_database_url()
    assert get_database_url().startswith("sqlite:///")


def test_explicit_sqlite_engine(tmp_path):
    sqlite_engine = create_db_engine(f"sqlite:///{(tmp_path / 'explicit.db').as_posix()}")
    init_db(sqlite_engine)
    assert sqlite_engine.dialect.name == "sqlite"
    sqlite_engine.dispose()


def test_database_url_file_wins(tmp_path, monkeypatch):
    secret = tmp_path / "dburl"
    secret.write_text("sqlite:///:memory:", encoding="utf-8")
    monkeypatch.setenv("DATABASE_URL_FILE", str(secret))
    monkeypatch.setenv("DATABASE_URL", "mysql://wrong")
    from market_sim.db import get_database_url

    assert get_database_url() == "sqlite:///:memory:"


def test_unsupported_database_rejected():
    with pytest.raises(DatabaseError, match="SQLite 和 PostgreSQL"):
        create_db_engine("mysql://user:secret@example/db")


def test_tables_created(engine):
    names = set(inspect(engine).get_table_names())
    assert {"runs", "personas", "stage_results", "reports", "chat_messages"} <= names


def test_composite_primary_keys(engine):
    inspector = inspect(engine)
    expected = {
        "runs": ["tenant_id", "run_id"],
        "personas": ["tenant_id", "run_id", "persona_id"],
        "stage_results": ["tenant_id", "run_id", "persona_id", "stage_id"],
        "reports": ["tenant_id", "run_id"],
        "chat_messages": ["tenant_id", "chat_id", "message_id"],
    }
    for table, columns in expected.items():
        assert inspector.get_pk_constraint(table)["constrained_columns"] == columns


def test_stage_results_reference_personas(engine):
    foreign_keys = inspect(engine).get_foreign_keys("stage_results")
    assert any(
        item["referred_table"] == "personas"
        and item["constrained_columns"] == ["tenant_id", "run_id", "persona_id"]
        for item in foreign_keys
    )


def test_init_db_idempotent(engine):
    init_db(engine)


def test_full_run_roundtrip(engine):
    run = save_sample(engine)
    loaded = load_run(engine, run.tenant_id, run.run_id)
    assert loaded.model_dump() == run.model_dump()


def test_order_preserved(engine):
    save_sample(engine)
    loaded = load_run(engine, "demo_company", "run-1")
    assert [p.id for p in loaded.personas] == ["p1", "p2"]
    assert [s.stage for s in loaded.journeys["p1"]] == ["search", "details"]


def test_replace_run_no_duplicates(engine):
    save_sample(engine)
    save_sample(engine)
    assert len(list_runs(engine, "demo_company")) == 1
    assert len(load_run(engine, "demo_company", "run-1").personas) == 2


def test_failed_save_rolls_back(engine):
    run = make_run(run_id="rollback", personas=1)
    repeated = make_stage()
    run.journeys["p1"] = [repeated, repeated]
    with pytest.raises(DatabaseError):
        save_run(engine, run)
    assert list_runs(engine, "demo_company") == []


def test_replace_without_report_removes_old(engine):
    run = save_sample(engine)
    save_run(engine, run)
    with pytest.raises(DatabaseError):
        load_report(engine, run.tenant_id, run.run_id)


def test_update_status(engine):
    save_sample(engine)
    update_run_status(engine, "demo_company", "run-1", "failed", "失败了")
    loaded = load_run(engine, "demo_company", "run-1")
    assert loaded.status == "failed"
    assert loaded.finished_at is not None
    assert loaded.errors[-1]["message"] == "失败了"


def test_list_runs_descending(engine):
    save_sample(engine, run_id="old")
    newer = make_run(run_id="new")
    newer.created_at = NOW + timedelta(days=1)
    newer.updated_at = newer.created_at
    save_run(engine, newer)
    rows = list_runs(engine, "demo_company")
    assert [r["run_id"] for r in rows][:1] == ["new"]
    assert rows[0]["created_at"].tzinfo is not None
    limited = list_runs(engine, "demo_company", limit=1)
    assert len(limited) == 1
    assert limited[0]["run_id"] == "new"


def test_report_roundtrip(engine):
    save_sample(engine)
    report = load_report(engine, "demo_company", "run-1")
    assert report["structured"] == {"sections": []}
    assert report["markdown"] == "# 报告"


def test_save_report_replace(engine):
    save_sample(engine)
    save_report(engine, "demo_company", "run-1", {"x": 1}, "新")
    assert load_report(engine, "demo_company", "run-1")["markdown"] == "新"


@pytest.mark.parametrize("limit", [0, 101])
def test_bad_limit_rejected(engine, limit):
    with pytest.raises(DatabaseError):
        list_runs(engine, "demo_company", limit=limit)


def test_cross_tenant_run_not_found(engine):
    save_sample(engine)
    with pytest.raises(DatabaseError, match="找不到模拟运行"):
        load_run(engine, "test_company_b", "run-1")


def test_cross_tenant_report_not_found(engine):
    save_sample(engine)
    with pytest.raises(DatabaseError, match="找不到报告"):
        load_report(engine, "test_company_b", "run-1")


def test_list_runs_isolated(engine):
    save_sample(engine)
    save_sample(engine, tenant="test_company_b", run_id="b-run")
    assert [r["run_id"] for r in list_runs(engine, "demo_company")] == ["run-1"]


def test_same_run_id_can_exist_in_two_tenants(engine):
    save_sample(engine)
    save_sample(engine, tenant="test_company_b")
    assert load_run(engine, "demo_company", "run-1").tenant_id == "demo_company"
    assert load_run(engine, "test_company_b", "run-1").tenant_id == "test_company_b"


def test_sql_injection_string_is_data(engine):
    evil = "x' OR '1'='1"
    assert append_chat_message(engine, "demo_company", evil, "m1", "user", "u1", evil)
    rows = list_chat_messages(engine, "demo_company", evil)
    assert rows[0]["content"] == evil


def test_cross_tenant_chat_invisible(engine):
    append_chat_message(engine, "demo_company", "c1", "m1", "user", "u1", "秘密")
    assert list_chat_messages(engine, "test_company_b", "c1") == []


def test_purge_only_target_tenant(engine):
    save_sample(engine)
    save_sample(engine, tenant="test_company_b", run_id="b-run")
    purge_tenant(engine, "demo_company")
    assert list_runs(engine, "demo_company") == []
    assert len(list_runs(engine, "test_company_b")) == 1


def test_cross_tenant_error_message_generic(engine):
    save_sample(engine)
    with pytest.raises(DatabaseError, match="找不到模拟运行") as missing:
        load_run(engine, "demo_company", "none")
    with pytest.raises(DatabaseError, match="找不到模拟运行") as other:
        load_run(engine, "test_company_b", "run-1")
    assert str(missing.value) == str(other.value).replace("run-1", "none")


def add_message(engine, message_id, when, tenant="demo_company", content="你好"):
    return append_chat_message(
        engine, tenant, "chat1", message_id, "user", "user1", content, created_at=when
    )


def test_duplicate_message_ignored(engine):
    assert add_message(engine, "m1", NOW)
    assert not add_message(engine, "m1", NOW)


def test_invalid_role_rejected(engine):
    with pytest.raises(DatabaseError):
        append_chat_message(engine, "demo_company", "c", "m", "system", "u", "x")


@pytest.mark.parametrize("tenant", ["UPPER", "../bad", "bad tenant", "a" * 65])
def test_invalid_tenant_rejected(engine, tenant):
    with pytest.raises(DatabaseError, match="租户 id"):
        append_chat_message(engine, tenant, "c", "m", "user", "u", "x")
    with pytest.raises(DatabaseError, match="租户 id"):
        load_run(engine, tenant, "run-1")


def test_naive_chat_time_rejected(engine):
    with pytest.raises(DatabaseError, match="时区"):
        add_message(engine, "naive", datetime(2026, 1, 1))
    with pytest.raises(DatabaseError, match="时区"):
        cleanup_expired_chat_messages(engine, "demo_company", 90, now=datetime(2026, 1, 1))


def test_messages_latest_limit_chronological(engine):
    for i in range(5):
        add_message(engine, f"m{i}", NOW + timedelta(seconds=i))
    rows = list_chat_messages(engine, "demo_company", "chat1", limit=3)
    assert [r["message_id"] for r in rows] == ["m2", "m3", "m4"]
    assert rows[0]["created_at"].tzinfo is not None


def test_cleanup_old_messages(engine):
    now = datetime(2026, 6, 1, tzinfo=UTC)
    add_message(engine, "old", now - timedelta(days=91))
    add_message(engine, "new", now - timedelta(days=1))
    assert cleanup_expired_chat_messages(engine, "demo_company", 90, now=now) == 1
    assert [r["message_id"] for r in list_chat_messages(engine, "demo_company", "chat1")] == ["new"]


def test_cleanup_boundary_kept(engine):
    now = datetime(2026, 6, 1, tzinfo=UTC)
    add_message(engine, "boundary", now - timedelta(days=90))
    assert cleanup_expired_chat_messages(engine, "demo_company", 90, now=now) == 0


def test_cleanup_one_second_after_boundary_deleted(engine):
    now = datetime(2026, 6, 1, tzinfo=UTC)
    add_message(engine, "expired", now - timedelta(days=90, seconds=1))
    assert cleanup_expired_chat_messages(engine, "demo_company", 90, now=now) == 1


def test_cleanup_isolated(engine):
    now = datetime(2026, 6, 1, tzinfo=UTC)
    add_message(engine, "a", now - timedelta(days=100))
    add_message(engine, "b", now - timedelta(days=100), tenant="test_company_b")
    cleanup_expired_chat_messages(engine, "demo_company", 90, now=now)
    assert len(list_chat_messages(engine, "test_company_b", "chat1")) == 1


def test_chat_id_too_long_rejected(engine):
    with pytest.raises(DatabaseError):
        append_chat_message(engine, "demo_company", "c" * 129, "m", "user", "u", "x")


def test_mask_database_url_hides_password():
    url = "postgresql+psycopg://user:secret@example.com:5432/db?sslpassword=querysecret"
    masked = mask_database_url(url)
    assert "secret" not in masked
    assert "querysecret" not in masked
    assert "***" in masked


def test_unsupported_url_error_hides_password():
    try:
        create_db_engine("mysql://user:supersecret@example/db")
    except DatabaseError as exc:
        assert "supersecret" not in str(exc)
    else:
        raise AssertionError("应该报错")


@pytest.mark.parametrize(
    "key",
    [
        "api_key",
        "API_KEY",
        "secret",
        "client_secret",
        "token",
        "access_token",
        "password",
        "authorization",
        "cookie",
    ],
)
def test_secret_keys_in_json_rejected(engine, key):
    run = make_run()
    run.overrides = {"nested": {key: "sk-test"}}
    with pytest.raises(DatabaseError):
        save_run(engine, run)
    save_sample(engine, run_id="report-secret-check")
    with pytest.raises(DatabaseError):
        save_report(
            engine, "demo_company", "report-secret-check", {"nested": {key: "sk-test"}}, "#"
        )


def test_database_error_does_not_include_content(engine, monkeypatch):
    sensitive_content = "敏感聊天内容"

    def broken_begin():
        raise SQLAlchemyError(f"INSERT 参数包含：{sensitive_content}")

    monkeypatch.setattr(engine, "begin", broken_begin)
    with pytest.raises(DatabaseError) as exc_info:
        append_chat_message(engine, "demo_company", "c", "m", "user", "u", sensitive_content)
    assert sensitive_content not in str(exc_info.value)
    assert "保存对话消息失败" in str(exc_info.value)


def test_purge_counts_and_empty_tenant(engine):
    save_sample(engine)
    counts = purge_tenant(engine, "demo_company")
    assert counts["runs"] == 1
    assert purge_tenant(engine, "demo_company")["runs"] == 0


def run_cli(args, env):
    result = subprocess.run(
        [sys.executable, "-m", "market_sim", *args],
        cwd=Path(__file__).parents[2],
        env=env,
        capture_output=True,
        timeout=20,
    )
    # Windows 中文输出默认不是 UTF-8；明确要求子进程用 UTF-8，再按 UTF-8 解码。
    result.stdout = (result.stdout or b"").decode("utf-8", errors="replace")
    result.stderr = (result.stderr or b"").decode("utf-8", errors="replace")
    return result


@pytest.fixture
def cli_env(tmp_path, engine):
    # 依赖 engine 是为了复用它的测试库安全检查；PostgreSQL 验收时 CLI 也走同一个测试库。
    env = os.environ.copy()
    env.pop("DATABASE_URL_FILE", None)
    env["DATABASE_URL"] = os.getenv(
        "MARKET_SIM_TEST_DATABASE_URL", f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    )
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def test_purge_preview_does_not_delete(cli_env, engine):
    save_sample(engine)
    result = run_cli(["purge", "--tenant", "demo_company"], cli_env)
    assert result.returncode == 0
    assert "未删除" in result.stdout
    assert count_tenant_rows(engine, "demo_company")["runs"] == 1


def test_purge_yes_outputs_counts(cli_env, engine):
    save_sample(engine)
    result = run_cli(["purge", "--tenant", "demo_company", "--yes"], cli_env)
    assert result.returncode == 0
    assert "已删除" in result.stdout and "总数" in result.stdout
    assert count_tenant_rows(engine, "demo_company")["runs"] == 0


def test_invalid_tenant_cli_fails(cli_env):
    result = run_cli(["purge", "--tenant", "../bad", "--yes"], cli_env)
    assert result.returncode == 1
    assert "Traceback" not in result.stderr + result.stdout


def test_cleanup_chat_cli(cli_env, engine):
    now = datetime.now(UTC)
    append_chat_message(
        engine,
        "demo_company",
        "chat1",
        "old",
        "user",
        "user1",
        "过期消息",
        created_at=now - timedelta(days=91),
    )
    append_chat_message(
        engine,
        "demo_company",
        "chat1",
        "new",
        "user",
        "user1",
        "新消息",
        created_at=now - timedelta(days=1),
    )
    result = run_cli(["cleanup-chat", "--tenant", "demo_company"], cli_env)
    assert result.returncode == 0
    assert "已清理过期对话：1 条" in result.stdout
    rows = list_chat_messages(engine, "demo_company", "chat1")
    assert [row["message_id"] for row in rows] == ["new"]


def test_count_tenant_rows_shape(engine):
    save_sample(engine)
    counts = count_tenant_rows(engine, "demo_company")
    assert counts["runs"] == 1
    assert counts["chat_messages"] == 0


def test_cleanup_bad_retention_rejected(engine):
    with pytest.raises(DatabaseError):
        cleanup_expired_chat_messages(engine, "demo_company", 0)
