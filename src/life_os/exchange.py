"""Versioned local JSONL exchange, with atomic file publication and store import."""

import hashlib
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from pydantic import ValidationError

from . import contracts as c, storage
from .snapshots import (COLUMNS, JSON_COLUMNS, KEYS, SPECS, canonical, index_rows,
                        require, utc, uuid, validate_rows)

FORMAT_VERSION = 1


def digest(lines):
    return hashlib.sha256("".join(canonical(line) + "\n" for line in lines).encode("utf-8")).hexdigest()


def body(rows):
    return [{"table": table, "row": row} for table in SPECS
            for row in sorted(rows[table], key=lambda row: tuple(row[k] for k in KEYS[table]))]


def read_rows(conn):
    rows = {}
    for table in SPECS:
        rows[table] = []
        for item in conn.execute(f"SELECT {', '.join(COLUMNS[table])} FROM {table}"):
            row = dict(item)
            for key in JSON_COLUMNS & row.keys():
                row[key] = c.load_json(row[key])
            rows[table].append(row)
    return rows


def insert_rows(conn, rows):
    # All names come from the format whitelist; all imported values are parameters.
    conn.execute("PRAGMA defer_foreign_keys = ON")
    for table in SPECS:
        columns = COLUMNS[table]
        for row in rows[table]:
            values = [canonical(row[k]) if k in JSON_COLUMNS else row[k] for k in columns]
            conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})", values)
    require(conn.execute("PRAGMA foreign_key_check").fetchone() is None, "Missing or cross-module snapshot reference")


def validate_snapshot(rows):
    validate_rows(rows)
    # Trusted application DDL, never schema/SQL supplied by the bundle or target.
    conn = sqlite3.connect(":memory:", isolation_level=None)
    try:
        storage.initialize_connection(conn)
        conn.execute("BEGIN")
        insert_rows(conn, rows)
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise c.ContractError("VALIDATION_ERROR", "Snapshot violates stored constraints") from exc
    finally:
        conn.close()


def select_scope(rows, module_id, subtree):
    modules = {r["id"]: r for r in rows["modules"]}
    if module_id not in modules:
        raise c.ContractError("NOT_FOUND", "Export module does not exist")
    selected = {module_id}
    if subtree:
        while True:
            expanded = selected | {r["id"] for r in modules.values() if r["parent_id"] in selected}
            if expanded == selected:
                break
            selected = expanded
    closure = set(selected)
    for mid in selected:
        parent = modules[mid]["parent_id"]
        while parent is not None:
            closure.add(parent)
            parent = modules[parent]["parent_id"]
    result = {table: [] for table in SPECS}
    for table in SPECS:
        if table == "receipts":
            continue
        if table == "modules":
            result[table] = [r for r in rows[table] if r["id"] in closure]
        elif table == "session_intervals":
            sessions = {r["session_id"] for r in rows["sessions"] if r["module_id"] in selected}
            result[table] = [r for r in rows[table] if r["session_id"] in sessions]
        else:
            result[table] = [r for r in rows[table] if r["module_id"] in selected]
    return result


def load_bundle(source):
    if not Path(source).is_file():
        raise c.ContractError("NOT_FOUND", "Snapshot source file does not exist")
    with Path(source).open(encoding="utf-8") as stream:
        first = stream.readline()
        outer = c.load_json(first)
        require(type(outer) is dict and set(outer) == {"manifest"}, "Missing bundle manifest")
        manifest = outer["manifest"]
        require(type(manifest) is dict and set(manifest) == {"format_version", "store_schema_version", "kind", "created_at", "scope", "counts", "sha256"}, "Invalid manifest fields")
        for version, expected in (("format_version", FORMAT_VERSION), ("store_schema_version", storage.VERSION)):
            require(type(manifest[version]) is int, "Invalid manifest version")
            if manifest[version] != expected:
                raise c.ContractError("UNSUPPORTED_VERSION", "Unsupported snapshot version")
        utc(manifest["created_at"])
        require(manifest["kind"] in ("full", "scope"), "Invalid snapshot kind")
        scope = manifest["scope"]
        require(type(scope) is dict and set(scope) == {"module_id", "subtree"} and type(scope["subtree"]) is bool, "Invalid snapshot scope")
        if manifest["kind"] == "full":
            require(scope["module_id"] is None and not scope["subtree"], "Full backup cannot have a scope filter")
        else:
            uuid(scope["module_id"])
        counts = manifest["counts"]
        require(type(counts) is dict and set(counts) == set(SPECS) and all(type(v) is int and v >= 0 for v in counts.values()), "Invalid manifest counts")
        require(type(manifest["sha256"]) is str and bool(re.fullmatch("[0-9a-f]{64}", manifest["sha256"])), "Invalid manifest digest")
        rows, lines = {table: [] for table in SPECS}, []
        for line in stream:
            item = c.load_json(line)
            require(type(item) is dict and set(item) == {"table", "row"}, "Invalid bundle line")
            require(type(item["table"]) is str and item["table"] in SPECS and type(item["row"]) is dict, "Unknown bundle table or row")
            rows[item["table"]].append(item["row"])
            lines.append(item)
    require({t: len(r) for t, r in rows.items()} == counts, "Manifest counts do not match")
    require(digest(lines) == manifest["sha256"], "Manifest digest does not match")
    validate_snapshot(rows)
    if manifest["kind"] == "scope":
        require(not rows["receipts"], "Scope exports cannot contain receipts")
        require(canonical(select_scope(rows, scope["module_id"], scope["subtree"])) == canonical(rows), "Scope contains unrelated rows")
    return manifest, rows


def publish(destination, content, *, replace):
    """Write, fsync and close a sibling before publishing a complete file."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=destination.parent,
                                         prefix=".life-os-exchange-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            for line in content:
                stream.write(canonical(line) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(temporary, destination)
        else:
            try:
                os.link(temporary, destination)
            except FileExistsError as exc:
                raise c.ContractError("CONFLICT", "Destination exists; use --replace to replace it") from exc
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                # Cleanup must not change a completed publication into failure
                # or mask an earlier write error.
                pass


def export_bundle(path, destination, *, module_id=None, subtree=False, replace=False):
    from .service import now

    path, destination = Path(path).resolve(), Path(destination).expanduser().absolute()
    require(module_id is not None or not subtree, "--subtree requires --module-id")
    if module_id is not None:
        uuid(module_id)
    protected = {path, *(Path(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal"))}
    if destination.is_symlink() or destination.resolve() in protected:
        raise c.ContractError("CONFLICT", "Destination cannot be a database, sidecar or symlink")
    if destination.exists() and not replace:
        raise c.ContractError("CONFLICT", "Destination exists; use --replace to replace it")
    if not destination.parent.is_dir():
        raise c.ContractError("NOT_FOUND", "Destination parent directory does not exist")
    conn = storage.connect(path, readonly=True)
    try:
        storage.check_version(conn)
        conn.execute("BEGIN")
        rows = read_rows(conn)
    finally:
        conn.close()
    validate_snapshot(rows)
    if module_id is not None:
        rows = select_scope(rows, module_id, subtree)
        validate_snapshot(rows)
    lines = body(rows)
    manifest = {"format_version": FORMAT_VERSION, "store_schema_version": storage.VERSION,
                "kind": "full" if module_id is None else "scope", "created_at": now(),
                "scope": {"module_id": module_id, "subtree": subtree},
                "counts": {t: len(r) for t, r in rows.items()}, "sha256": digest(lines)}
    publish(destination, [{"manifest": manifest}, *lines], replace=replace)
    return {"schema_version": 1, "status": "ok", "result": {"destination": str(destination), "kind": manifest["kind"],
            "counts": manifest["counts"], "sha256": manifest["sha256"]}}


def merge_rows(existing, incoming):
    merged, additions, counts = {}, {}, {}
    for table in SPECS:
        indexed = index_rows(existing, table)
        additions[table] = []
        noop = 0
        for row in incoming[table]:
            key = tuple(row[k] for k in KEYS[table])
            old = indexed.get(key)
            if old is not None:
                if canonical(old) != canonical(row):
                    raise c.ContractError("CONFLICT", "Snapshot conflicts with an existing row in " + table)
                noop += 1
            else:
                additions[table].append(row)
        merged[table] = [*existing[table], *additions[table]]
        counts[table] = {"insert": len(additions[table]), "noop": noop}
    try:
        validate_snapshot(merged)
    except (c.ContractError, ValidationError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        raise c.ContractError("CONFLICT", "Merged snapshot violates store invariants") from exc
    return additions, counts


def import_bundle(path, source, *, dry_run=False):
    counts = {}
    try:
        _, incoming = load_bundle(source)
        conn = storage.connect(Path(path), readonly=dry_run)
        try:
            storage.check_version(conn)
            conn.execute("BEGIN" if dry_run else "BEGIN IMMEDIATE")
            additions, counts = merge_rows(read_rows(conn), incoming)
            if not dry_run:
                insert_rows(conn, additions)
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    except (c.ContractError, ValidationError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        code = exc.code if isinstance(exc, c.ContractError) else "VALIDATION_ERROR"
        if not dry_run:
            raise c.ContractError(code, "Snapshot import rejected" if code == "VALIDATION_ERROR" else
                                  exc.message if isinstance(exc, c.ContractError) else "Snapshot import rejected") from exc
        return {"schema_version": 1, "status": "ok", "result": {"dry_run": True, "applicable": False, "counts": counts,
                "issues": [{"code": code, "message": "Snapshot import rejected"}], "truncated": False}}
    return {"schema_version": 1, "status": "ok", "result": {"dry_run": dry_run, "applicable": True,
            "counts": counts, "issues": [], "truncated": False}}
