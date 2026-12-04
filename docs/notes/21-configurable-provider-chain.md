# 21 — سلسلة providers قابلة للتعديل + OpenRouter و Cloudflare Workers AI

**من تجربة الـ demo (4 Dec 2026):** Gemini خلص الـ quota (20 طلب/يوم على الخطة المجانية)، و Ollama بطيء على الـ CPU.

## ليش هدول الاتنين (فحصت المواقع الرسمية، 4 Dec 2026)

| Provider | مجاني فعلاً؟ | الحدود | JSON schema |
|---|---|---|---|
| **OpenRouter** | ✅ بدون بطاقة | 50 طلب/يوم على الموديلات `:free` (1,000/يوم بعد $10 مرة وحدة)، 20/دقيقة | ✅ لموديلات فيها `structured_outputs` |
| **Cloudflare Workers AI** | ✅ الخطة المجانية | 10,000 neurons/يوم ≈ 49 طلب على llama-3.3-70b، 300/دقيقة | ✅ `json_schema` (بدون ضمان كامل) |
| Cerebras | ❌ | رصيد $5 مرة وحدة، بدها بطاقة، بتنتهي بعد 30 يوم | — |
| Mistral | ❌ | الخطة المجانية ما فيها API (HTTP 402) | — |
| GitHub Models | ❌ | انلغت 30 July 2026 | — |

المصادر: openrouter.ai/docs/faq، developers.cloudflare.com/workers-ai (pricing، limits، json-mode،
open-ai-compatibility)، inference-docs.cerebras.ai/support/rate-limits، docs.mistral.ai/admin/user-management-finops/tier،
docs.github.com/en/github-models.

**الموديلات:**
- OpenRouter: `nvidia/nemotron-3.5-super-vl:free`، واحد من 4 موديلات مجانية بـ `/api/v1/models` عندها `structured_outputs`.
- Cloudflare: `@cf/meta/llama-3.3-70b-instruct-fp8-fast`، من قائمة JSON mode الرسمية.

الاتنين قابلين للتغيير من `.env` (`OPENROUTER_MODEL`، `CLOUDFLARE_MODEL`).

## شو تغيّر
- `LLM_PROVIDERS` بالـ `.env` بيحدد الترتيب (الافتراضي `groq,openrouter,cloudflare,gemini,ollama`).
  أسماء مش معروفة أو مكررة بتنتجاهل مع تحذير.
- كل provider إله builder لحاله بـ `wrapper.py`. إذا ما إله مفتاح (أو لـ Cloudflare: account id + token) بيطلع من السلسلة لحاله.
- OpenRouter و Cloudflare عن طريق `langchain-openai==1.8.5` (OpenAI-compatible؛ هالنسخة ما بتغيّر `langchain-core` 1.8.5)،
  مع `temperature=0`، `max_retries=0`، و`json_schema`.
- الأسعار بـ `pricing.py`: نسخة `:free` = 0؛ Cloudflare حسب سعر الـ neurons بعد الحصة المجانية.

## مفاتيح
- OpenRouter: https://openrouter.ai/keys
- Cloudflare: Account ID من الـ dashboard، و API token بصلاحية Workers AI: https://dash.cloudflare.com/profile/api-tokens

## الحد
ما جرّبت OpenRouter ولا Cloudflare بطلب حقيقي (ما في مفاتيح لسا). الاختبارات بتغطي الترتيب، والتخطي،
والـ base URL، والـ json_schema. أول تجربة حقيقية لازم تكون بعد ما تنحط المفاتيح.
لا تبعت بيانات حقيقية أو شخصية على الـ free tiers؛ أفكار الـ demo ما فيها مشكلة.
