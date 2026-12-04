# 20 — Groq `json_validate_failed`: محاولة تانية عند نفس الـ provider

**من تجربة الـ demo (4 Dec 2026).**

## شو صار
بـ run من Intake، رجّع Groq:
`Error code: 400 - ... "Failed to validate JSON. Please adjust your prompt." ... 'code': 'json_validate_failed'`
والسلسلة نزلت فوراً لـ Gemini (429) وبعدين Ollama. هالخطأ عشوائي: نفس الطلب بينجح غالباً بالمحاولة التانية.

## السبب
الـ wrapper عنده أصلاً مسار "retry مرة وحدة مع correction hint" لأخطاء الـ parse/validation،
بس `is_structured_parse_error` كان يدوّر على كلمة **"validation"**، ورسالة Groq فيها **"validate"**.
فالخطأ ما كان يدخل بهالمسار.

## التصليح
`is_structured_parse_error` (بـ `structured_repair.py`) صار يعرف `json_validate_failed` و
"failed to validate json". هيك الخطأ بيمرّ بنفس المسار الموجود: محاولة وحدة عند نفس الـ provider مع
رسالة تصحيح، وإذا فشلت كمان، بينتقل للـ provider اللي بعده.

أخطاء 400 التانية (متل `model_not_found`) ما بتتعاد.

## التحقق
`tests/test_llm_json_validate_retry.py` (بنص الخطأ الحقيقي من `llm_calls`):
- مرة وحدة → نفس الـ provider بينجح (`groq, groq`).
- مرتين → بينتقل لـ Ollama (`groq, groq, ollama`).
- 400 تاني ما بيتعاد.
