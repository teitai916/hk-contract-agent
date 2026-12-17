"""SQLite-backed Mock OA adapter; remove/replace before connecting real OA."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class MockOAAdapter:
    def __init__(self, database: str | Path = "contract_cases.sqlite"):
        self.database = str(database)
        with self._connect() as connection:
            connection.execute("""CREATE TABLE IF NOT EXISTS mock_oa_cases (
                oa_case_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL,
                contract_number TEXT NOT NULL, initiator TEXT NOT NULL,
                current_total TEXT NOT NULL, current_internal TEXT NOT NULL, current_external TEXT NOT NULL,
                cumulative_total TEXT NOT NULL, cumulative_internal TEXT NOT NULL, cumulative_external TEXT NOT NULL,
                draft_markdown TEXT NOT NULL, missing_items TEXT NOT NULL, status TEXT NOT NULL,
                pdf_filename TEXT, pdf_sha256 TEXT,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            columns = {row[1] for row in connection.execute("PRAGMA table_info(mock_oa_cases)")}
            if "pdf_filename" not in columns:
                connection.execute("ALTER TABLE mock_oa_cases ADD COLUMN pdf_filename TEXT")
            if "pdf_sha256" not in columns:
                connection.execute("ALTER TABLE mock_oa_cases ADD COLUMN pdf_sha256 TEXT")

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def create_case(self, payload: dict[str, Any], idempotency_key: str) -> str:
        with self._connect() as connection:
            row = connection.execute("SELECT oa_case_id FROM mock_oa_cases WHERE idempotency_key=?", (idempotency_key,)).fetchone()
            if row:
                return row["oa_case_id"]
            oa_id = str(uuid.uuid4())
            now = datetime.now(timezone.utc).isoformat()
            connection.execute("""INSERT INTO mock_oa_cases (
                oa_case_id,idempotency_key,contract_number,initiator,current_total,current_internal,current_external,
                cumulative_total,cumulative_internal,cumulative_external,draft_markdown,missing_items,status,
                pdf_filename,pdf_sha256,created_at,updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                oa_id, idempotency_key, payload["contract_number"], payload["initiator"],
                payload["current_total"], payload["current_internal"], payload["current_external"],
                payload["cumulative_total"], payload["cumulative_internal"], payload["cumulative_external"],
                payload["draft_markdown"], json.dumps(payload["missing_items"]), "pending",
                payload.get("pdf_filename"), payload.get("pdf_sha256"), now, now,
            ))
            return oa_id

    def get_status(self, oa_case_id: str) -> str:
        with self._connect() as connection:
            row = connection.execute("SELECT status FROM mock_oa_cases WHERE oa_case_id=?", (oa_case_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown Mock OA case: {oa_case_id}")
        return row["status"]

    def simulate_decision(self, oa_case_id: str, decision: str) -> None:
        if decision not in {"approved", "returned", "cancelled"}:
            raise ValueError("decision must be approved, returned, or cancelled")
        with self._connect() as connection:
            cursor = connection.execute("UPDATE mock_oa_cases SET status=?, updated_at=? WHERE oa_case_id=?", (decision, datetime.now(timezone.utc).isoformat(), oa_case_id))
            if cursor.rowcount != 1:
                raise KeyError(f"Unknown Mock OA case: {oa_case_id}")

    def list_history(self, contract_number: str) -> list[dict[str, str]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT * FROM mock_oa_cases WHERE contract_number=? AND status='approved' ORDER BY created_at", (contract_number,)).fetchall()
        return [{"contract_number": row["contract_number"], "amount": row["current_total"], "internal_amount": row["current_internal"], "external_amount": row["current_external"], "status": "approved"} for row in rows]

    def get_case(self, oa_case_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM mock_oa_cases WHERE oa_case_id=?", (oa_case_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown Mock OA case: {oa_case_id}")
        result = dict(row)
        result["missing_items"] = json.loads(result["missing_items"])
        return result

    def count_cases(self) -> int:
        with self._connect() as connection:
            return connection.execute("SELECT COUNT(*) FROM mock_oa_cases").fetchone()[0]
