"""كل تقدير يعرضه البرنامج: نسبة باسمها الصادق، وسطور «لماذا؟».

ثلاثة أنواع فقط، ولا يُعرض حكم مطلق:
- «احتمال حسب النموذج»: حيث يخرج الرقم من نموذج مدرَّب (كاشف الصور المولّدة، نموذج «تعلّم من قرارات المكتب»).
- «درجة التشابه»: مقارنة نصين أو منشورين (الشائعة الشبيهة، المطابقة بالمعنى، الحملات، البلاغ المطابق لحكم سابق).
- «درجة الثقة»: تقدير مركّب من قواعد أو من اتفاق المحركات وقوة الأدلة وسجل قرارات الفريق، لا من كلام النموذج عن نفسه.
"""

from __future__ import annotations

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

KIND_AR = {"model": "احتمال حسب النموذج", "similarity": "درجة التشابه", "confidence": "درجة الثقة"}
EARLY_NOTE = "تقدير أولي: قرارات الفريق السابقة قليلة بعد، فالرقم يتحسن كلما قرر الصحفيون."


def make(kind: str, value: float | None, why: list[str], *, label: str = "", note: str = "", early: bool = False) -> dict | None:
    """{kind, label, value 0..1, pct, band, why[], note, early}. value=None ← لا تقدير."""
    if value is None:
        return None
    v = max(0.0, min(1.0, float(value)))
    return {"kind": kind, "label": label or KIND_AR[kind], "value": round(v, 3), "pct": round(v * 100),
            "band": band(v), "why": [w for w in why if w], "note": note, "early": early}


def band(v: float) -> str:
    """كلمة تصف النسبة، تُكتب معها دائمًا لا بدلها."""
    if v >= 0.8:
        return "مرجّح جدًا"
    if v >= 0.6:
        return "مرجّح"
    if v >= 0.4:
        return "غير محسوم"
    return "ضعيف"


def pct(v: float) -> str:
    return f"{round(max(0.0, min(1.0, v)) * 100)}%"


# ---------- اقتراح الحكم من المساعد ----------

EVIDENCE_SHIFT = {"قاطع": 0.07, "مؤشر قوي": 0.0, "لا يكفي": -0.15}
PRIOR_WEIGHT = 6  # كم قرارًا سابقًا يساوي التقدير الأولي
HISTORY_MIN = 10


def _bucket(n: int, share: float) -> str:
    if n <= 1:
        return "single"
    return "unanimous" if share >= 0.999 else "majority"


BUCKET_AR = {"single": "اقتراح من محرك واحد", "unanimous": "اتفاق كل المحركات", "majority": "اتفاق أغلب المحركات"}


def _votes(runs) -> tuple[Counter, list]:
    ok = [r for r in runs if r.status == "ok" and r.output and r.output.get("label")]
    return Counter(r.output["label"] for r in ok), ok


def verdict_history(db: Session, limit: int = 600) -> dict[str, list[int]]:
    """لكل نوع اتفاق: [مرات اعتمد فيها الصحفي الحكم المقترح، كل القرارات]. من قرارات الفريق نفسه."""
    from marsad.models import EngineBatch, EngineDecision

    out: dict[str, list[int]] = {}
    rows = db.execute(select(EngineDecision, EngineBatch).join(EngineBatch, EngineBatch.id == EngineDecision.batch_id)
                      .where(EngineBatch.task == "classify_verdict").order_by(EngineDecision.id.desc()).limit(limit)).all()
    for d, b in rows:
        votes, ok = _votes([r for r in b.runs if r.task == b.task])
        if not ok:
            continue
        top, n = votes.most_common(1)[0]
        if len([v for v in votes.values() if v == n]) > 1:
            continue  # تعادل: لا اقتراح يُقاس
        s = out.setdefault(_bucket(len(ok), n / len(ok)), [0, 0])
        s[1] += 1
        s[0] += int((d.output or {}).get("label") == top)
    return out


def verdict_confidence(db: Session, b, history: dict | None = None) -> dict | None:
    """درجة الثقة في اقتراح المحركات: اتفاقها، ودرجة الدليل عند من اقترح، وسجل قرارات الفريق في حالات مشابهة."""
    votes, ok = _votes([r for r in b.runs if r.task == b.task])
    if not ok:
        return None
    top, n = votes.most_common(1)[0]
    tie = len([v for v in votes.values() if v == n]) > 1
    k = len(ok)
    why: list[str] = []
    if tie:
        return make("confidence", 0.3, [f"المحركات انقسمت بالتساوي: {'، '.join(f'{lab} ({c})' for lab, c in votes.items())}.",
                                        "لا اقتراح واحد، فالدرجة منخفضة. اقرأ تعليل كل محرك وقرّر."], label="درجة الثقة في الاقتراح")
    share = n / k
    prior = 0.55 if k == 1 else 0.35 + 0.5 * share
    if k == 1:
        why.append(f"اقتراح من محرك واحد ({ok[0].engine_name}): لا محرك آخر يراجعه.")
    else:
        why.append(f"اتفق {n} من {k} محركات على «{top}».")
        others = [f"{r.engine_name} قال «{r.output['label']}»" for r in ok if r.output["label"] != top]
        if others:
            why.append("خالفه: " + "، ".join(others) + ".")
    grades = [r.output.get("evidence", "") for r in ok if r.output["label"] == top]
    shift = sum(EVIDENCE_SHIFT.get(g, 0.0) for g in grades) / max(1, len(grades))
    if grades:
        g = Counter(grades).most_common(1)[0][0]
        why.append(f"درجة الدليل عند من اقترحه: «{g}»" + (" (ترفع الدرجة)" if shift > 0 else " (تخفض الدرجة)" if shift < 0 else "") + ".")
    p0 = max(0.05, min(0.95, prior + shift))
    hist = (history if history is not None else verdict_history(db)).get(_bucket(k, share), [0, 0])
    agree, total = hist
    value = (agree + p0 * PRIOR_WEIGHT) / (total + PRIOR_WEIGHT)
    if total:
        why.append(f"سجل فريقكم: في حالات «{BUCKET_AR[_bucket(k, share)]}» السابقة اعتمد الصحفي الحكم المقترح {agree} من {total} مرة.")
    else:
        why.append(f"لا قرارات سابقة لفريقكم في حالات «{BUCKET_AR[_bucket(k, share)]}» بعد.")
    early = total < HISTORY_MIN
    return make("confidence", value, why, label="درجة الثقة في الاقتراح", note=EARLY_NOTE if early else "", early=early)


# ---------- فحوص المختبر ----------

MAP_ONLY = {"ela", "ghost", "noise"}
MAP_ONLY_WHY = ("لا نسبة لهذا الفحص عمدًا: الخريطة أداة نظر. الحواف الحادة والمساحات المسطحة والضغط المتكرر تعطي فروقًا "
                "في صور سليمة تمامًا، فأي رقم آلي هنا يوحي بدقة غير موجودة. انظر إلى منطقة تختلف عن مثيلاتها.")


def for_check(check: str, result: dict | None) -> dict | None:
    """تقدير فحص المختبر إن كان تقديرًا (لا حقيقة مثل البصمة أو البيانات الوصفية)."""
    r = result or {}
    if check == "ai_local" and r.get("score") is not None:
        p = float(r["score"])
        return make("model", p, [
            f"النموذج: {r.get('model', '')}، يعمل على جهازك ولا يرسل الصورة.",
            f"الناتج احتمال أن الصورة مولّدة حسب هذا النموذج: {pct(p)}.",
            "دُرّب النموذج على صور غير صور غرفتكم، وضغط الصورة (واتساب مثلًا) يغيّر رقمه.",
            "استعمله مع البحث العكسي والسياق، لا وحده.",
        ], label="احتمال التوليد حسب النموذج")
    if check == "ai_detect":
        res = [x for x in r.get("results", []) if x.get("score") is not None]
        if not res:
            return None
        avg = sum(float(x["score"]) for x in res) / len(res)
        why = [f"{x['name']}: {pct(float(x['score']))}" for x in res]
        if len(res) > 1:
            why.insert(0, f"متوسط {len(res)} كواشف أضافها المدير.")
            if r.get("disagree"):
                why.append("الكواشف مختلفة في رأيها، فالمتوسط أضعف من أي رقم منفرد. القرار لك.")
        why.append("كل كاشف نموذج مدرَّب على صور غير صور غرفتكم، والضغط يغيّر رقمه.")
        return make("model", avg, why, label="احتمال التوليد حسب النماذج")
    return None


def no_estimate_why(check: str) -> str:
    return MAP_ONLY_WHY if check in MAP_ONLY else ""


# ---------- التشابه ----------

def _shared_words(a: str, b: str, n: int = 6) -> list[str]:
    from marsad.claims.duplicates import _tokens

    common = sorted(_tokens(a) & _tokens(b), key=len, reverse=True)
    return common[:n]


def text_similarity(score: float | None, by: str | None, a: str = "", b: str = "", differs_ar: str = "") -> dict | None:
    """درجة تشابه نص بآخر: بالكلمات أو بالمعنى، مع الكلمات المشتركة وما يختلف."""
    if score is None:
        return None
    why: list[str] = []
    if by == "file":
        return make("similarity", score, ["الملف المرفق هو نفسه (البصمة نفسها) دليل في الشائعة السابقة."])
    if by == "image":
        return make("similarity", score, ["الصورة المرفقة شبيهة بصريًا بصورة في الشائعة السابقة، لا الملف نفسه.",
                                          "قارن الصورتين بعينك قبل أن تقرر."])
    if by == "meaning":
        why.append("قريب بالمعنى حسب نموذج المطابقة بالمعنى، لا بالكلمات: قد تكون الشائعة نفسها بلهجة أو صياغة أخرى.")
    else:
        words = _shared_words(a, b) if a and b else []
        why.append("تشابه في الكلمات" + (f": {'، '.join(words)}" if words else "") + ".")
    if differs_ar:
        why.append(f"لكن يختلفان في: {differs_ar}.")
    why.append("التشابه لا يعني أنها الشائعة نفسها: اقرأ السابقة قبل أن تقرر.")
    return make("similarity", score, why)


def image_similarity(exact: bool, distance: int | None) -> dict:
    """الملف نفسه (البصمة) أو صورة شبيهة (البصمة البصرية)."""
    if exact:
        return make("similarity", 1.0, ["البصمة نفسها (SHA-256): الملف نفسه بالضبط، لم يتغير فيه شيء."])
    d = int(distance or 0)
    return make("similarity", 1 - d / 64, [
        f"البصمة البصرية تختلف في {d} من 64 نقطة: صورة شبيهة جدًا، لا الملف نفسه.",
        "قد تكون الصورة نفسها بعد ضغط أو قص أو تغيير حجم، وقد تكون صورة أخرى للمشهد نفسه.",
        "قارن الصورتين بعينك قبل أن تقرر.",
    ])


# ---------- الحملات المنسّقة ----------

def campaign_confidence(similarity: float | None, accounts: int, span_minutes: float, hidden: int = 0, tier: str = "copy") -> dict:
    """درجة الثقة أن المنشورات حملة منسّقة: تشابه النصوص، وعدد الحسابات، وضيق الوقت، والحروف المخفية."""
    s = float(similarity if similarity is not None else 0.0)
    acc = min(1.0, max(0, accounts - 1) / 5)
    tight = 1.0 if span_minutes <= 30 else 0.7 if span_minutes <= 360 else 0.4
    v = 0.2 + 0.35 * s + 0.25 * acc + 0.2 * tight + (0.05 if hidden else 0.0)
    why = [
        ("صورة واحدة في كل المنشورات." if tier == "image" else f"أدنى تشابه بين المنشورات وأولها {pct(s)}."),
        f"{accounts} حسابات نشرت خلال {round(span_minutes)} دقيقة" + (" (وقت ضيق يرفع الدرجة)." if tight == 1.0 else "."),
    ]
    if hidden:
        why.append(f"{hidden} منشورات فيها حروف مخفية، وهي حيلة للتهرّب من الكشف.")
    why.append("قد ينشر كثيرون الشيء نفسه دون تنسيق، مثل خبر عاجل يتناقله الجميع. افتح الحسابات قبل أن تقرر.")
    return make("confidence", min(0.95, v), why, label="درجة الثقة أنها حملة منسّقة")


# ---------- جدارة التحقق والخطر ----------

def worthiness(check: float, reasons: list[str], learned: dict | None = None, rules: float | None = None) -> dict:
    """درجة الثقة أن الخبر يستحق التحقق: علامات في النص (رقم، تصريح، حدث، مكان…)، ونموذج قرارات المكتب إن كان مفعّلًا."""
    good = [r for r in reasons if r != "رأي لا واقعة"]
    why = [("علامات تجعله قابلًا للتحقق: " + "، ".join(good) + ".") if good else "لا علامة واضحة لواقعة يمكن فحصها."]
    if "رأي لا واقعة" in reasons:
        why.append("يبدو رأيًا لا واقعة، فخُفّضت الدرجة.")
    if learned:
        why.append(f"نموذج «تعلّم من قرارات المكتب»: احتمال {pct(learned['p'])} أن يصير شائعة (وزنه 30%)"
                   + (f"، بسبب كلمات مثل: {'، '.join(learned.get('words', [])[:3])}" if learned.get("words") else "") + ".")
        if rules is not None:
            why.append(f"القواعد وحدها: {pct(rules)} (وزنها 70%).")
    why.append("الدرجة لا تحكم على صحة الخبر، بل على جدارته بالفحص.")
    return make("confidence", check, why, label="درجة الثقة أنه يستحق التحقق")


def harm(value: float, reasons: list[str]) -> dict | None:
    if not value:
        return None
    return make("confidence", value, [("ما يجعله خطرًا لو كان كاذبًا: " + "، ".join(reasons) + ".") if reasons else "",
                                      "تقدير بقواعد ثابتة لكلمات الموضوع، لا حكم على صحته."], label="درجة الخطر المحتمل")


# ---------- فحص الخصوصية ----------

PRIVACY_WEIGHTS = (("دون منصب عام", 0.7), ("اسم بعد", 0.6), ("كنية", 0.55), ("اسم علم شائع", 0.5), ("اسم عائلة", 0.45))


def privacy_name(why: str) -> dict:
    """درجة الثقة أن الكلمة اسم شخص عادي، من نوع العلامة التي وجدتها القاعدة."""
    v = next((w for k, w in PRIVACY_WEIGHTS if k in (why or "")), 0.5)
    return make("confidence", v, [f"العلامة: {why}.", "لم يجد البرنامج قبله منصبًا عامًا ولا سياقًا رسميًا.",
                                  "قاعدة ثابتة لا تعرف الشخص: قرّر أنت هل هو شخصية عامة."],
                label="درجة الثقة أنه اسم شخص عادي")
