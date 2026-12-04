# 22 — الاختبارات والـ evals ما بتقرأ المفاتيح الحقيقية

**المشكلة:** `Settings` بيقرأ `../.env`، يعني أي `pytest` محلي كان ياخد `LLM_MODE=real` ومفاتيح Groq/Gemini الحقيقية.
هيك ممكن الاختبار يبعت طلبات حقيقية، ويصرف الـ quota (Gemini عنده 20 طلب/يوم)، ونتيجته بتختلف عن الـ CI.

**الحل:** `tests/conftest.py`، بالـ `pytest_configure`:
- قبل ما تنقرأ ملفات الـ evals، بيحط `LLM_MODE=mock`، وبيفضّي `GROQ/GEMINI/OPENROUTER/CLOUDFLARE` و`OLLAMA_CHAT_MODEL`
  ومفاتيح Langfuse، وبيشيل `OLLAMA_AVAILABLE`.
- متغيرات الـ process أقوى من `.env` بـ pydantic-settings، فالقيمة الفاضية بتغطي على المفتاح الحقيقي.
- بالآخر `pytest_unconfigure` بيرجع كل شي متل ما كان.
- أي اختبار بيعمل `monkeypatch.setenv(...)` لحاله لسا بيشتغل متل قبل.

**اختبار حقيقي (مقصود):**
```powershell
$env:RUN_REAL_EVALS = "1"; .\.venv\Scripts\python.exe -m pytest tests/evals -m eval
```
الـ job تبع Groq بـ `.github/workflows/evals.yml` صار يحط `RUN_REAL_EVALS: "1"`.

**الاختبار:** `tests/test_offline_by_default.py` بيتأكد إنه `llm_mode() == "mock"`، وإنه ما في ولا مفتاح، وإنه سلسلة الـ providers فاضية.
