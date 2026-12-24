"""بطاقات تعريف المزوّدين: ما هو، وما يحتاجه، وكلفته، وخصوصيته — تُعرض قبل الإضافة أو التفعيل.

الأسعار وأسماء النماذج تتغير كل بضعة أشهر، فلا تُكتب هنا: النماذج تُجلب حيّة من المزوّد بمفتاحك،
والأسعار من صفحة المزوّد (الرابط في البطاقة)، ويُدخَل السعر في المحرك ليحسب البرنامج الكلفة ويُطبّق حدّ الإنفاق.
"""

import re

PROVIDER_INFO = {
    "local": {
        "title": "على جهازي (مجاني وخاص)",
        "what": "نماذج مجانية تعمل داخل البرنامج على جهازك، دون إنترنت ودون أن يخرج النص. يختار البرنامج ما يناسب جهازك، فيُنزَّل مرة واحدة.",
        "needs": ["تنزيل النموذج مرة واحدة (من 1.3 إلى 22 غيغابايت حسب النموذج)", "ذاكرة كافية؛ بطاقة رسوم تسرّعه كثيرًا"],
        "cost": "مجاني تمامًا",
        "privacy": "النص لا يغادر جهازك",
        "internet": "عند التنزيل فقط",
        "quality": "جيدة إلى ممتازة حسب حجم النموذج؛ أبطأ من المدفوعة على جهاز عادي",
        "key_url": "", "pricing_url": "", "docs_url": "https://github.com/ggml-org/llama.cpp",
    },
    "anthropic": {
        "title": "Claude (Anthropic)",
        "what": "نماذج Claude: Haiku (سريع واقتصادي)، Sonnet (متوازن)، Opus (الأقوى). قوية في العربية والتحليل والالتزام بالتعليمات.",
        "needs": ["مفتاح (رمز سري تنسخه من صفحة المفاتيح في حساب Anthropic) مع رصيد مدفوع مسبقًا", "اتصال بالإنترنت"],
        "cost": "تدفع حسب ما تستعمل؛ يضع البرنامج حدًا شهريًا للإنفاق فلا تُفاجأ بفاتورة",
        "privacy": "يُرسل النص إلى خوادم Anthropic، ولا يُستعمل لتدريب نماذجها حسب سياستها",
        "internet": "دائمًا",
        "quality": "من الأعلى في التحليل والكتابة العربية",
        "key_url": "https://console.anthropic.com/settings/keys", "pricing_url": "https://www.anthropic.com/pricing#api",
        "docs_url": "https://docs.claude.com",
    },
    "openai": {
        "title": "OpenAI (GPT)",
        "what": "نماذج GPT من OpenAI بأحجام مختلفة، من الاقتصادية إلى نماذج الاستدلال.",
        "needs": ["مفتاح (رمز سري) من platform.openai.com مع وسيلة دفع أو رصيد", "اتصال بالإنترنت"],
        "cost": "تدفع حسب ما تستعمل؛ يضع البرنامج حدًا شهريًا للإنفاق فلا تُفاجأ بفاتورة",
        "privacy": "يُرسل النص إلى خوادم OpenAI، ولا يُستعمل لتدريب نماذجها افتراضيًا",
        "internet": "دائمًا",
        "quality": "عالية؛ نماذج الاستدلال أقوى وأغلى وأبطأ",
        "key_url": "https://platform.openai.com/api-keys", "pricing_url": "https://openai.com/api/pricing/",
        "docs_url": "https://platform.openai.com/docs",
    },
    "gemini": {
        "title": "Google Gemini",
        "what": "نماذج Gemini من Google: Flash (سريع واقتصادي) وPro (الأقوى). سياق طويل جدًا يناسب الوثائق الكبيرة.",
        "needs": ["مفتاح من Google AI Studio", "اتصال بالإنترنت"],
        "cost": "فئة مجانية محدودة، ثم مدفوع حسب الاستعمال",
        "privacy": "يُرسل النص إلى Google؛ في الفئة المجانية قد يُستعمل لتحسين الخدمة حسب شروطها",
        "internet": "دائمًا",
        "quality": "عالية، وممتاز للوثائق الطويلة",
        "key_url": "https://aistudio.google.com/app/apikey", "pricing_url": "https://ai.google.dev/pricing",
        "docs_url": "https://ai.google.dev/gemini-api/docs",
    },
    "openai_compatible": {
        "title": "مزوّد متوافق مع OpenAI",
        "what": "خدمة أو خادم في مؤسستك يعمل بطريقة OpenAI نفسها (يُعدّه عادةً قسم تقنية المعلومات).",
        "needs": ["عنوان الخدمة", "مفتاح إن طلبته الخدمة"],
        "cost": "حسب المزوّد",
        "privacy": "حسب مكان الخادم: داخل مؤسستك أو لدى المزوّد",
        "internet": "حسب مكان الخادم",
        "quality": "حسب النموذج",
        "key_url": "", "pricing_url": "", "docs_url": "",
    },
    "ollama": {
        "title": "Ollama (برنامج منفصل)",
        "what": "لمن ثبّت برنامج Ollama على جهازه: يستعمل نماذجه المنزَّلة فيه. البديل الأسهل هو «على جهازي (مجاني وخاص)» دون تثبيت شيء.",
        "needs": ["تثبيت Ollama من ollama.com وتنزيل نموذج فيه"],
        "cost": "مجاني",
        "privacy": "النص لا يغادر جهازك",
        "internet": "عند تنزيل النموذج فقط",
        "quality": "حسب النموذج",
        "key_url": "", "pricing_url": "", "docs_url": "https://ollama.com",
    },
}


# ---------- الإعداد السريع للخدمة السحابية («المساعد الذكي») ----------
# يختار البرنامج نموذجًا معقولًا من قائمة المزوّد الحيّة دون أن يسأل المستخدم. الأسعار هنا تقديرية
# (دولار لكل مليون رمز، مُدخل/ناتج) ليعمل حدّ الإنفاق الشهري من أول يوم؛ تُعدَّل من «خيارات متقدمة».

QUICK_CLOUD = {
    "anthropic": {
        "name": "Claude", "prefer": ["sonnet", "haiku", "opus"],
        "skip": [],
        "prices": {"haiku": (1.0, 5.0), "sonnet": (3.0, 15.0), "opus": (15.0, 75.0)}, "default_price": (3.0, 15.0),
    },
    "gemini": {
        "name": "Gemini", "prefer": ["flash", "pro"],
        "skip": ["lite", "image", "tts", "live", "embedding", "audio", "vision", "learnlm", "gemma", "aqa", "exp", "preview"],
        "prices": {"flash": (0.3, 2.5), "pro": (1.25, 10.0)}, "default_price": (1.25, 10.0),
    },
    "openai": {
        "name": "OpenAI", "prefer": ["mini", "gpt"],
        "skip": ["audio", "realtime", "transcribe", "tts", "search", "image", "embedding", "nano", "moderation",
                 "whisper", "dall", "davinci", "babbage", "instruct", "codex", "computer", "preview"],
        "prices": {"mini": (0.4, 1.6)}, "default_price": (2.5, 10.0),
    },
}


def pick_model(provider: str, models: list[dict]) -> dict | None:
    """أنسب نموذج للتحقق من قائمة المزوّد: أول كلمة مفضّلة تُطابق، وبين المتطابقات الأحدث (ترتيب الاسم تنازليًا)."""
    q = QUICK_CLOUD.get(provider)
    if not q or not models:
        return None
    ok = [m for m in models if not any(s in m["id"].lower() for s in q["skip"])]
    if provider == "openai":  # نماذج الدردشة العادية لا نماذج الاستدلال البطيئة
        ok = [m for m in ok if m["id"].lower().startswith("gpt")] or ok

    def key(m: dict) -> tuple[str, bool]:
        # الأحدث أولًا بالاسم دون تاريخ النسخة، ثم الاسم دون تاريخ قبل نسخته المؤرخة
        base = re.sub(r"[-@]?(\d{8}|\d{4}-\d{2}-\d{2})$", "", m["id"].lower())
        return base, base == m["id"].lower()

    for word in q["prefer"]:
        hits = sorted((m for m in ok if word in m["id"].lower()), key=key, reverse=True)
        if hits:
            return hits[0]
    return (ok or models)[0]


def quick_price(provider: str, model_id: str) -> tuple[float, float]:
    q = QUICK_CLOUD[provider]
    low = model_id.lower()
    for word, price in q["prices"].items():
        if word in low:
            return price
    return q["default_price"]
