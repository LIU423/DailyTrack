import json
import os
import sqlite3
import subprocess
import sys
from uuid import uuid4

import pytest
from pydantic import ValidationError

from life_os import service, storage
from life_os.contracts import ContractError, parse


def envelope(name="测试", parent=None):
    return {"schema_version": 1, "command_id": str(uuid4()), "command_type": "module.create", "issued_at": "2026-01-01T08:00:00+08:00", "provenance": {"channel": "manual", "client_id": "test", "actor": "test"}, "payload": {"name": name, "parent_id": parent}}


def command(data):
    return parse(json.dumps(data, ensure_ascii=False))


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "test.sqlite3"
    storage.initialize(path)
    return path


def test_tree_init_and_reopen(db):
    first = envelope()
    root = service.submit(db, command(first))
    child = service.submit(db, command(envelope("child", root["result"]["id"])))
    service.submit(db, command(envelope("grandchild", child["result"]["id"])))
    storage.initialize(db)
    assert service.submit(db, command(first)) == root
    assert [x["name"] for x in service.list_modules(db)["result"]] == ["测试", "child", "grandchild"]
    first["payload"]["name"] = "different"
    with pytest.raises(ContractError, match="different input"):
        service.submit(db, command(first))
    with pytest.raises(ContractError, match="Parent"):
        service.submit(db, command(envelope(parent=str(uuid4()))))
    assert len(service.list_modules(db)["result"]) == 3


def test_rollback_after_business_write(db):
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        service.submit(db, command(envelope()))
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM modules").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM receipts").fetchone()[0] == 0


def test_validation_and_normalization(db):
    data = envelope()
    first = service.submit(db, command(data))
    data["issued_at"] = "2026-01-01T00:00:00Z"
    assert service.submit(db, command(data)) == first
    for key, value, error in [("schema_version", 2, ContractError), ("command_type", "other", ContractError), ("extra", 1, ValidationError)]:
        bad = envelope()
        bad[key] = value
        with pytest.raises(error):
            command(bad)
    with pytest.raises(ValueError):
        parse('{"schema_version":1,"schema_version":1}')
    with pytest.raises(ValueError):
        parse('{"x":NaN}')
    bad = envelope()
    bad["schema_version"] = True
    with pytest.raises(ValueError):
        command(bad)
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM receipts").fetchone()[0] == 1


def test_future_version_foreign_keys_and_missing(tmp_path, db):
    missing = tmp_path / "missing" / "db.sqlite3"
    with pytest.raises(ContractError):
        service.list_modules(missing)
    assert not missing.exists() and not missing.parent.exists()
    conn = storage.connect(db)
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO modules VALUES (?, ?, ?, ?, ?)", (str(uuid4()), str(uuid4()), "x", "active", "time"))
        conn.execute("PRAGMA user_version = 99")
    finally:
        conn.close()
    with pytest.raises(ContractError, match="newer"):
        service.list_modules(db)
    with pytest.raises(ContractError, match="newer"):
        storage.initialize(db)


def test_cli(tmp_path):
    env = dict(os.environ, LIFE_OS_DATA_DIR=str(tmp_path / "store"), PYTHONPATH=str(__import__("pathlib").Path(__file__).resolve().parents[1] / "src"), PYTHONIOENCODING="utf-8")
    def run(*args):
        return subprocess.run([sys.executable, "-m", "life_os", *args], env=env, text=True, encoding="utf-8", capture_output=True)
    for args in [("--help",), ("--version",), ("--json", "module", "list"), ("--json", "bad")]:
        run_result = run(*args)
        assert not (tmp_path / "store").exists()
        if "--json" in args:
            assert json.loads(run_result.stdout)["status"] == "error"
    assert run("--json", "db", "init").returncode == 0
    result = run("--json", "module", "create", "示例")
    assert json.loads(result.stdout)["result"]["name"] == "示例"
    assert len(json.loads(run("--json", "module", "list").stdout)["result"]) == 1
