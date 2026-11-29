"""
Pytest Configuration & Shared Fixtures
========================================

asyncio_mode = auto (في pytest.ini) → كل الـ tests تعمل as async تلقائياً.

الـ fixtures هنا مشتركة بين كل الـ test files.
"""

import asyncio
import sys

import pytest

# Windows: نفس الإصلاح الذي في run.py
# psycopg3 async لا يعمل مع ProactorEventLoop
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
