"""SQLite persistence for the local prototype.

The important production-like property is atomicity: order evaluation, order storage
and permit consumption happen inside one BEGIN IMMEDIATE transaction.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .core.crypto import canonical, sha256_hex
from .core.domain import synthetic_patients

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("MUILAP_DB", BASE_DIR / "data" / "muilap_guard.sqlite3"))

_db_lock = threading.RLock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
create table if not exists patients (
  pid text primary key,
  version integer not null,
  identity_json text not null,
  fixed_json text not null,
  readings_json text not null
);
create table if not exists receipts (
  id text primary key,
  pid text not null references patients(pid),
  request_id text not null,
  body_json text not null,
  signature text not null,
  status text not null,
  created_at real not null,
  used_at real,
  withdrawn_at real
);
create table if not exists permits (
  id text primary key,
  pid text not null references patients(pid),
  receipt_id text not null references receipts(id),
  body_json text not null,
  signature text not null,
  status text not null,
  created_at real not null,
  used_at real,
  recalled_at real
);
create table if not exists orders (
  id text primary key,
  permit_id text not null references permits(id),
  pid text not null,
  order_json text not null,
  decision text not null check (decision in ('ALLOW','HOLD','FREEZE')),
  reason text not null,
  override_reason text,
  checked_at real not null
);
create table if not exists vault_mappings (
  id text primary key,
  pid text not null references patients(pid),
  ciphertext text not null,
  nonce text not null,
  wrapped_key text not null,
  wrapped_nonce text not null,
  created_at real not null
);
create table if not exists recalls (
  id text primary key,
  receipt_id text,
  permit_id text,
  pid text not null,
  reason text not null,
  status text not null,
  created_at real not null,
  acked_at real
);
create table if not exists audit (
  seq integer primary key,
  at real not null,
  event_json text not null,
  prev_hash text not null,
  hash text not null
);
create table if not exists meta (
  key text primary key,
  value text not null
);
"""


def connect() -> sqlite3.Connection:
    global _conn
    with _db_lock:
        if _conn is None:
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
            _conn.row_factory = sqlite3.Row
            _conn.execute("pragma foreign_keys = on")
            _conn.execute("pragma journal_mode = wal")
            _conn.executescript(SCHEMA)
        return _conn


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Serialize writers and expose one immediate SQLite transaction."""
    conn = connect()
    with _db_lock:
        conn.execute("begin immediate")
        try:
            yield conn
            conn.execute("commit")
        except Exception:
            conn.execute("rollback")
            raise


def dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def loads(text: str) -> Any:
    return json.loads(text)


def patient_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "pid": row["pid"],
        "version": row["version"],
        "identity": loads(row["identity_json"]),
        "fixed": loads(row["fixed_json"]),
        "readings": loads(row["readings_json"]),
    }


def seed_if_empty() -> None:
    with transaction() as conn:
        count = conn.execute("select count(*) from patients").fetchone()[0]
        if count:
            return
        for patient in synthetic_patients():
            conn.execute(
                "insert into patients(pid, version, identity_json, fixed_json, readings_json) values (?,?,?,?,?)",
                (
                    patient["pid"],
                    patient["version"],
                    dumps(patient["identity"]),
                    dumps(patient["fixed"]),
                    dumps(patient["readings"]),
                ),
            )
        add_audit(conn, {"type": "seed", "detail": "synthetic fixtures loaded"}, at=0.0)


def reset_database() -> None:
    with transaction() as conn:
        for table in ("orders", "permits", "receipts", "vault_mappings", "recalls", "audit", "patients", "meta"):
            conn.execute(f"delete from {table}")
    seed_if_empty()


def list_patients() -> list[dict[str, Any]]:
    conn = connect()
    rows = conn.execute("select * from patients order by pid").fetchall()
    return [patient_from_row(r) for r in rows]


def get_patient(conn: sqlite3.Connection, pid: str) -> dict[str, Any]:
    row = conn.execute("select * from patients where pid=?", (pid,)).fetchone()
    if row is None:
        raise KeyError(f"unknown patient {pid}")
    return patient_from_row(row)


def save_patient(conn: sqlite3.Connection, patient: dict[str, Any]) -> None:
    conn.execute(
        "update patients set version=?, identity_json=?, fixed_json=?, readings_json=? where pid=?",
        (
            int(patient["version"]),
            dumps(patient["identity"]),
            dumps(patient["fixed"]),
            dumps(patient["readings"]),
            patient["pid"],
        ),
    )


def insert_receipt(conn: sqlite3.Connection, receipt: dict[str, Any], status: str, at: float) -> None:
    body = receipt["body"]
    conn.execute(
        "insert into receipts(id,pid,request_id,body_json,signature,status,created_at) values (?,?,?,?,?,?,?)",
        (body["receipt_id"], body["pid"], body["request_id"], dumps(body), receipt["signature"], status, at),
    )


def insert_permit(conn: sqlite3.Connection, permit: dict[str, Any], receipt_id: str, status: str, at: float) -> None:
    body = permit["body"]
    conn.execute(
        "insert into permits(id,pid,receipt_id,body_json,signature,status,created_at) values (?,?,?,?,?,?,?)",
        (body["permit_id"], body["pid"], receipt_id, dumps(body), permit["signature"], status, at),
    )


def artifact_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {"body": loads(row["body_json"]), "signature": row["signature"]}


def get_receipt(conn: sqlite3.Connection, receipt_id: str) -> tuple[dict[str, Any], sqlite3.Row]:
    row = conn.execute("select * from receipts where id=?", (receipt_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown receipt {receipt_id}")
    return artifact_from_row(row), row


def get_permit(conn: sqlite3.Connection, permit_id: str) -> tuple[dict[str, Any], sqlite3.Row]:
    row = conn.execute("select * from permits where id=?", (permit_id,)).fetchone()
    if row is None:
        raise KeyError(f"unknown permit {permit_id}")
    return artifact_from_row(row), row


def insert_order(
    conn: sqlite3.Connection,
    *,
    order_id: str,
    permit_id: str,
    pid: str,
    order: dict[str, Any],
    decision: str,
    reason: str,
    override_reason: str | None,
    checked_at: float,
) -> None:
    conn.execute(
        "insert into orders(id,permit_id,pid,order_json,decision,reason,override_reason,checked_at) values (?,?,?,?,?,?,?,?)",
        (order_id, permit_id, pid, dumps(order), decision, reason, override_reason, checked_at),
    )


def add_audit(conn: sqlite3.Connection, event: dict[str, Any], at: float) -> str:
    row = conn.execute("select seq, hash from audit order by seq desc limit 1").fetchone()
    seq = 1 if row is None else int(row["seq"]) + 1
    prev_hash = "0" * 64 if row is None else row["hash"]
    payload = {"seq": seq, "at": float(at), "event": event, "prev_hash": prev_hash}
    digest = sha256_hex(canonical(payload))
    conn.execute(
        "insert into audit(seq,at,event_json,prev_hash,hash) values (?,?,?,?,?)",
        (seq, float(at), dumps(event), prev_hash, digest),
    )
    return digest


def verify_audit() -> dict[str, Any]:
    conn = connect()
    rows = conn.execute("select * from audit order by seq").fetchall()
    prev = "0" * 64
    for index, row in enumerate(rows, start=1):
        event = loads(row["event_json"])
        payload = {"seq": int(row["seq"]), "at": float(row["at"]), "event": event, "prev_hash": prev}
        expected = sha256_hex(canonical(payload))
        if int(row["seq"]) != index or row["prev_hash"] != prev or row["hash"] != expected:
            return {"ok": False, "failed_seq": row["seq"], "events": len(rows)}
        prev = row["hash"]
    return {"ok": True, "events": len(rows), "head": prev if rows else None}


def list_audit(limit: int = 80) -> list[dict[str, Any]]:
    conn = connect()
    rows = conn.execute("select * from audit order by seq desc limit ?", (limit,)).fetchall()
    return [
        {"seq": r["seq"], "at": r["at"], "event": loads(r["event_json"]), "hash": r["hash"], "prev_hash": r["prev_hash"]}
        for r in rows
    ]


def list_permits(limit: int = 30) -> list[dict[str, Any]]:
    conn = connect()
    rows = conn.execute("select * from permits order by created_at desc limit ?", (limit,)).fetchall()
    return [
        {
            "id": r["id"],
            "pid": r["pid"],
            "receipt_id": r["receipt_id"],
            "body": loads(r["body_json"]),
            "signature": r["signature"],
            "status": r["status"],
            "created_at": r["created_at"],
            "used_at": r["used_at"],
            "recalled_at": r["recalled_at"],
        }
        for r in rows
    ]


def list_receipts(limit: int = 30) -> list[dict[str, Any]]:
    conn = connect()
    rows = conn.execute("select * from receipts order by created_at desc limit ?", (limit,)).fetchall()
    return [
        {
            "id": r["id"],
            "pid": r["pid"],
            "request_id": r["request_id"],
            "body": loads(r["body_json"]),
            "signature": r["signature"],
            "status": r["status"],
            "created_at": r["created_at"],
            "used_at": r["used_at"],
            "withdrawn_at": r["withdrawn_at"],
        }
        for r in rows
    ]


def list_orders(limit: int = 30) -> list[dict[str, Any]]:
    conn = connect()
    rows = conn.execute("select * from orders order by checked_at desc limit ?", (limit,)).fetchall()
    return [
        {
            "id": r["id"],
            "permit_id": r["permit_id"],
            "pid": r["pid"],
            "order": loads(r["order_json"]),
            "decision": r["decision"],
            "reason": r["reason"],
            "override_reason": r["override_reason"],
            "checked_at": r["checked_at"],
        }
        for r in rows
    ]


def list_recalls(limit: int = 30) -> list[dict[str, Any]]:
    conn = connect()
    rows = conn.execute("select * from recalls order by created_at desc limit ?", (limit,)).fetchall()
    return [dict(r) for r in rows]
