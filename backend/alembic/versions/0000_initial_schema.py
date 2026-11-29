"""Initial schema: tables, RLS, grants, audit triggers

Revision ID: 0000_initial_schema
Revises:
Create Date: 2026-11-29

Single source of truth for app schema. Docker initdb keeps only
extensions + roles (+ langfuse DB). Fresh volumes: Alembic creates
tables on first API startup via run_migrations_to_head().
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence, Union

from alembic import op

revision: str = "0000_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SQL_PATH = Path(__file__).resolve().parents[1] / "sql" / "0000_initial_schema.sql"


def _statements_from_sql(script: str) -> list[str]:
    """Split on ';' outside $$ dollar-quoted bodies (PL/pgSQL)."""
    stmts: list[str] = []
    buf: list[str] = []
    in_dollar = False
    i = 0
    n = len(script)
    while i < n:
        if script.startswith("$$", i):
            in_dollar = not in_dollar
            buf.append("$$")
            i += 2
            continue
        ch = script[i]
        if ch == ";" and not in_dollar:
            stmt = "".join(buf).strip()
            buf = []
            i += 1
            if not stmt:
                continue
            # drop pure-comment chunks
            code_lines = [
                ln for ln in stmt.splitlines()
                if ln.strip() and not ln.strip().startswith("--")
            ]
            if code_lines:
                stmts.append(stmt)
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        code_lines = [
            ln for ln in tail.splitlines()
            if ln.strip() and not ln.strip().startswith("--")
        ]
        if code_lines:
            stmts.append(tail)
    return stmts


def upgrade() -> None:
    sql = _SQL_PATH.read_text(encoding="utf-8")
    for stmt in _statements_from_sql(sql):
        op.execute(stmt)


def downgrade() -> None:
    # Destructive — local/dev only. Order respects FKs.
    op.execute("DROP TABLE IF EXISTS audit_logs CASCADE")
    op.execute("DROP TABLE IF EXISTS llm_calls CASCADE")
    op.execute("DROP TABLE IF EXISTS approvals CASCADE")
    op.execute("DROP TABLE IF EXISTS stage_runs CASCADE")
    op.execute("DROP TABLE IF EXISTS ideas CASCADE")
    op.execute("DROP TABLE IF EXISTS users CASCADE")
    op.execute("DROP SEQUENCE IF EXISTS audit_log_seq")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_modification()")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_truncate()")
    op.execute("DROP FUNCTION IF EXISTS compute_audit_hash()")
    op.execute("DROP FUNCTION IF EXISTS verify_audit_chain()")
