"""
Run Alembic migrations at app startup.
======================================
نستخدم subprocess معزول لأن alembic/env.py يعتمد على asyncio.run،
وهذا يتعارض مع event loop الخاص بـ FastAPI lifespan.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def run_migrations_to_head() -> None:
    """يطبّق كل الـ revisions حتى head (idempotent)."""
    backend_root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        msg = (result.stderr or result.stdout or "alembic upgrade failed").strip()
        raise RuntimeError(f"Alembic upgrade failed:\n{msg}")
    # اطبع آخر سطر مفيد للـ logs
    tail = (result.stderr or result.stdout or "").strip().splitlines()
    if tail:
        print(tail[-1])
