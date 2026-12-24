"""«جدارة التحقق»: هل في الجملة أو الخبر ما يمكن التحقق منه؟ قواعد شفافة لكل منها سبب يظهر للصحفي.

تُستعمل في ترتيب الرصد («الأجدر بالتحقق») وفي الجلسة المباشرة. ليست حكمًا على الصحة: «فيه رقم» يعني أن فيه ما يُفحص.
المساعد الذكي (إن فُعّل) يقترح فقط، والقرار للصحفي.
"""

from __future__ import annotations

import re

from marsad.text import normalize_ar

# (السبب كما يظهر، الوزن، النمط على النص الموحّد)
RULES: list[tuple[str, float, re.Pattern]] = [
    ("فيه رقم", 0.25, re.compile(r"[0-9٠-٩]")),
    ("فيه نسبة", 0.2, re.compile(r"(بالميه|بالمايه|في الميه|في المايه|بالمئه|بالمائه|%|٪)")),
    ("أعداد بالكلمات", 0.15, re.compile(r"(مليون|مليار|الف|الاف|عشرات|مئات|نصف|ربع|ثلث|ضعف)")),
    ("مقارنة", 0.15, re.compile(r"(اكثر من|اقل من|ارتفع|ارتفعت|ارتفاع|انخفض|انخفضت|انخفاض|تضاعف|اعلي|ادني|زياده|تراجع)")),
    ("حكم مطلق", 0.15, re.compile(r"(?:^|\s)(كل|جميع|ابدا|دائما|لم يحدث|لا يوجد|مطلقا|الوحيد|اول مره|غير مسبوق|الاكبر|الاعلي)(?:\s|$)")),
    ("يذكر جهة رسمية", 0.2, re.compile(r"(وزاره|وزير|الحكومه|هيئه|دائره|مجلس|البنك المركزي|مديريه|امانه عمان|البلديه|الجامعه|"
                                         r"المحكمه|النيابه|الامن العام|الجيش|النواب|الاعيان|رئيس الوزراء|الديوان|مؤسسه)")),
    ("واقعة منسوبة", 0.15, re.compile(r"(بلغ|بلغت|سجل|سجلت|اعلن|اعلنت|قرر|قررت|افتتح|خصص|انفق|وقع|صرح|اكد|كشف|نفي|تنفي)")),
    ("تاريخ أو مدة", 0.05, re.compile(r"(عام [0-9]|منذ|خلال العام|الشهر الماضي|العام الماضي|حتي الان|اليوم|امس)")),
    ("يُتداول", 0.15, re.compile(r"(متداول|يتداول|انتشر|ينتشر|شاهد|عاجل|حقيقه|شائعه|اشاعه)")),
]
OPINION = re.compile(r"(نامل|نتمني|نعتقد|اري|ارجو|شكرا|اهلا|السلام عليكم|نرحب|برايي|في رايي)")
QUESTION = re.compile(r"[؟?]\s*$")


def score(text: str) -> dict:
    """{score: 0..1، reasons: [..]} للجملة أو الخبر."""
    raw = text or ""
    n = normalize_ar(raw)
    if len(n.split()) < 4:
        return {"score": 0.0, "reasons": []}
    reasons, s = [], 0.0
    for name, w, rx in RULES:
        if rx.search(n) or (name == "فيه نسبة" and rx.search(raw)) or (name == "فيه رقم" and rx.search(raw)):
            reasons.append(name)
            s += w
    if OPINION.search(n) and "فيه رقم" not in reasons:
        s *= 0.4
        reasons.append("رأي لا واقعة")
    if QUESTION.search(raw.strip()):
        s *= 0.6
    return {"score": round(min(1.0, s), 2), "reasons": reasons}


def explain(reasons: list[str]) -> str:
    good = [r for r in reasons if r != "رأي لا واقعة"]
    return "، ".join(f"«{r}»" for r in good) if good else "لا شيء واضح يُفحص"


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!؟?])\s+|\n+", text or "")
    return [" ".join(p.split()) for p in parts if len(p.split()) >= 3]
