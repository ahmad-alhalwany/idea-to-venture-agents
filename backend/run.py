"""
Server Entry Point (Windows-compatible)
=========================================

لماذا هذا الملف موجود؟
    psycopg3 (يستخدمه LangGraph PostgresSaver) يتطلب SelectorEventLoop.
    Windows يستخدم ProactorEventLoop افتراضياً منذ Python 3.8.
    
    الحل: نضبط WindowsSelectorEventLoopPolicy قبل أن يبدأ uvicorn
    في إنشاء الـ event loop.

    في Linux/Docker: هذا الكود لا يعمل (sys.platform != 'win32')
    وكل شيء يعمل بشكل طبيعي مع asyncio.
"""

import asyncio
import sys

# Windows Fix: psycopg3 async + uvicorn
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        # لا --reload هنا لأن الـ subprocess لا يرث الـ event loop policy
        # في Windows. نُعيد التشغيل يدوياً عند الحاجة.
        reload=False,
    )
