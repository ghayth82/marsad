"""الوضع التدريبي: تمارين تحقق بتصحيح آلي، والحل النموذجي يُعرض بعد الإجابة فقط. تصحيح المدرّب يتقدّم على الآلي."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.engines.prompts import EVIDENCE_GRADES, VERDICT_LABELS
from marsad.models import User
from marsad.models.reports import Exercise, Submission
import re

from marsad.text import normalize_ar

WEIGHTS = {"label": 50, "grade": 25, "reasoning": 25}
MIN_REASONING_WORDS = 8  # أقصر من هذا لا يُصحَّح التعليل آليًا («رسمي اتصال عكسي» ليست تعليلًا)
HINT_COST = 5  # نقاط تُخصم من 100 عن كل دليل يكشفه الطالب قبل أن يجيب
EVIDENCE_HEAD = "ما وجده الفريق أثناء التحقق:"

# تمارين أولى بمواد مصطنعة (أسماء وجهات خيالية)، يضيف المدرّب غيرها بمواد حقيقية.
SEED = [
    {"title": "صورة «فيضان اليوم» في وسط المدينة", "level": "مبتدئ",
     "instructions": "منشور متداول يقول إن الصورة التُقطت صباح اليوم. اقرأ المادة كما انتشرت، واكشف الأدلة عند الحاجة، ثم احكم.",
     "material": {"text": "منشور على صفحة «أخبار المدينة الآن» (اليوم 09:10): «شاهد الفيضان الذي أغرق شارع السوق صباح اليوم!» مع صورة لشارع غارق بالمياه.",
                  "evidence": ["نتيجة المختبر: البصمة الإدراكية للصورة تطابق صورة في أرشيفنا رُصدت قبل أربع سنوات على موقع إخباري، بفرق 3 من 64.",
                               "البيانات الوصفية للصورة محذوفة، ولا توقيع محتوى (C2PA).",
                               "نشرة الأرصاد اليوم: لا أمطار في المدينة منذ أسبوعين."]},
     "answer": {"label": "مضلل", "grade": "قاطع", "key_points": ["نسخة أقدم من الصورة|نسخة أقدم|قبل أربع سنوات|منشورة من قبل|في الأرشيف",
                                                                  "نشرة الأرصاد تنفي المطر|الأرصاد|لا أمطار|لم تمطر",
                                                                  "غياب البيانات الوصفية لا يكفي|البيانات الوصفية|بيانات الصورة"],
                "explanation": "الصورة حقيقية لكنها قديمة: نسخة أقدم في الأرشيف قبل التاريخ المدّعى (دليل قاطع)، ونشرة الأرصاد تنفي أمطار اليوم. "
                               "غياب البيانات الوصفية لا يدل على شيء وحده."}},
    {"title": "تصريح منسوب إلى «وزير الموارد» في مملكة خيالية", "level": "متوسط",
     "instructions": "اقتباس ينتشر على المنصات. هل قاله الوزير؟ اكشف الأدلة عند الحاجة.",
     "material": {"text": "منشور متداول: «قال وزير الموارد سليم الفارس إن المياه ستُقطع عن كل المحافظات لمدة شهر».",
                  "evidence": ["البحث في الرصد: لا موقع إخباري ولا حساب رسمي نشر التصريح.",
                               "أقدم ظهور للتصريح حساب أُنشئ قبل يومين، ونشرته 6 حسابات بالنص نفسه خلال 20 دقيقة.",
                               "بيان الوزارة الرسمي (اليوم 11:00): «لا صحة لما نُسب إلى الوزير، ولا انقطاع مخطط للمياه»."]},
     "answer": {"label": "مفبرك", "grade": "قاطع", "key_points": ["نفي رسمي من الوزارة|بيان الوزارة|نفت|لا صحة|بيان رسمي",
                                                                  "لا أصل في المصادر|لم ينشر|لا موقع|لا أثر",
                                                                  "نشر منسّق من حسابات حديثة|حسابات حديثة|بالنص نفسه|منسق|حملة"],
                "explanation": "لا أصل للتصريح في أي مصدر موثوق، والوزارة نفته ببيان رسمي (قاطع). انتشاره بنص واحد من حسابات حديثة مؤشر على حملة منسّقة."}},
    {"title": "نسبة البطالة «30٪»", "level": "متوسط",
     "instructions": "عنوان في موقع إخباري. قارن بالرقم الرسمي.",
     "material": {"text": "عنوان: «البطالة تقفز إلى 30٪ هذا العام».",
                  "evidence": ["دائرة الإحصاءات (الربع الأخير): البطالة العامة 22٪، وبين الشباب 31٪.",
                               "متن الخبر ينقل رقم الشباب دون أن يذكر أنه خاص بفئة عمرية."]},
     "answer": {"label": "مضلل", "grade": "مؤشر قوي", "key_points": ["الرقم يخص الشباب|الشباب|فئة عمرية|فئة واحدة",
                                                                       "الرقم العام 22٪|22",
                                                                       "العنوان عمّم الرقم|عمم|تعميم|على الجميع"],
                "explanation": "الرقم حقيقي لكنه لفئة الشباب (31٪)، والعنوان نقله إلى الجميع (22٪). الحكم «مضلل»: رقم حقيقي في فئة غير فئته. "
                               "(«صحيح جزئيًا» يأخذ نصف درجة الحكم.)"}},
]
_OLD_SEED_LABELS = {"نسبة البطالة «30٪»": "صحيح جزئيًا"}


def split_material(material: dict | None) -> tuple[str, list[str]]:
    """المادة كما انتشرت، والأدلة منفصلة عنها (تُكشف خطوة بعد خطوة أو تلميحًا يكلّف نقاطًا).
    التمارين القديمة كانت تضع «ما وجده الفريق» و«نتيجة المختبر» في النص نفسه: تُفصل هنا."""
    m = material or {}
    text = str(m.get("text") or "")
    ev = [str(x).strip() for x in (m.get("evidence") or []) if str(x).strip()]
    if EVIDENCE_HEAD in text:
        text, _, rest = text.partition(EVIDENCE_HEAD)
        ev = [x.lstrip("•- ").strip() for x in rest.split("\n") if x.strip()] + ev
    elif not ev and "\n\n" in text:
        parts = [x.strip() for x in text.split("\n\n") if x.strip()]
        found = [x for x in parts[1:] if re.match(r"^(?:نتيجة المختبر|البحث في الرصد|بيان|نشرة|دائرة|المتن|الأرصاد)", x)]
        if found:
            ev = found
            text = "\n\n".join(x for x in parts if x not in found)
    return text.strip(), ev


def seed(db: Session) -> int:
    # المحذوف يُعدّ أيضًا: من حذف التمارين الجاهزة كلها لا تعود إليه وحدها
    if db.scalar(select(func.count()).select_from(Exercise).execution_options(include_deleted=True)):
        _refresh_seed(db)
        return 0
    for e in SEED:
        db.add(Exercise(**e))
    db.flush()
    return len(SEED)


def _refresh_seed(db: Session) -> None:
    """التمارين الجاهزة القديمة كما هي (لم يعدّلها أحد): تأخذ الصيغة الجديدة (الأدلة منفصلة، وسلم الأحكام الموحد)."""
    for e in SEED:
        old = db.scalar(select(Exercise).where(Exercise.title == e["title"], Exercise.created_by.is_(None)))
        if old is None or (old.material or {}).get("evidence"):
            continue
        want = _OLD_SEED_LABELS.get(e["title"])
        if want and (old.answer or {}).get("label") not in (want, e["answer"]["label"]):
            continue  # عدّل المدرّب حله: لا يُمس
        old.material, old.answer, old.instructions = e["material"], e["answer"], e["instructions"]


def validate_answer(a: dict) -> dict:
    if a.get("label") not in VERDICT_LABELS or a.get("grade") not in EVIDENCE_GRADES:
        raise ValueError("اختر الحكم ودرجة الدليل من القائمة")
    kp = [k.strip() for k in a.get("key_points", []) if k.strip()]
    return {"label": a["label"], "grade": a["grade"], "key_points": kp, "explanation": (a.get("explanation") or "").strip()}


_FUNCTION = {normalize_ar(w) for w in """في من على الى إلى عن مع أن إن ان لأن لان لم لن لا ما قد ثم كما بعد قبل التي الذي الذين هذا هذه
ذلك تلك هو هي هم كان كانت أي اي حتى عند منذ خلال بين لكن بل أو او إذ إذا اذا لذلك لهذا بسبب حين""".split()}
_WORD = re.compile(r"[ء-ي]+|[A-Za-z]+|\d+")
_PRE = r"(?:و|ف)?(?:ب|ل|ك)?(?:ال|لل)?"
_SUF = r"(?:ه|ها|هم|ات|ين|ون|ان|ي|ية|يه)?"


def _alt_rx(alt: str) -> re.Pattern | None:
    n = normalize_ar(alt)
    if not n:
        return None
    words = [w[2:] if w.startswith("ال") and len(w) > 4 else w for w in n.split()]
    body = r"\s+".join((r"(?:ال)?" if i else "") + re.escape(w) + (_SUF if i < len(words) - 1 else "") for i, w in enumerate(words))
    return re.compile(rf"(?<![ء-يa-z0-9]){_PRE}{body}{_SUF}(?![ء-يa-z0-9])")


def _stem(w: str) -> str:
    """جذع تقريبي للمقارنة: دون «و/ف» و«ب/ل/ك» و«ال» في أوله، ودون اللواحق الشائعة في آخره."""
    if len(w) > 3 and w[0] in "وف":
        w = w[1:]
    if len(w) > 3 and w[0] in "بلك":
        w = w[1:]
    if len(w) > 4 and w.startswith("ال"):
        w = w[2:]
    for suf in ("ات", "ين", "ون", "ها", "هم", "ه", "ة", "ي"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            w = w[: -len(suf)]
            break
    return w


def _overlap_hit(alt: str, stems: set[str]) -> int:
    """صياغة أخرى للنقطة نفسها: أكثر كلماتها المعنوية (دون الحروف) مذكورة بجذورها. يُرجع عدد ما طابق، أو 0."""
    content = [_stem(w) for w in _WORD.findall(normalize_ar(alt)) if w not in _FUNCTION and len(w) >= 3]
    if len(content) < 2:
        return 0
    n = sum(1 for c in content if c in stems)
    return n if n >= max(2, -(-len(content) * 6 // 10)) else 0


def reasoning_score(reasoning: str, key_points: list[str]) -> tuple[float, list[str], str]:
    """نسبة نقاط التعليل المذكورة (0–1)، والنقاط المذكورة، وملاحظة. التعليل يحتاج جملة حقيقية: أقل من ثماني كلمات،
    أو كلمات مفتاحية مرصوصة دون كلام بينها، لا يأخذ شيئًا من التصحيح الآلي (ويراه المدرّس)."""
    text = normalize_ar(reasoning or "")
    words = _WORD.findall(text)
    if not key_points:
        return 0.0, [], ""
    if len(words) < MIN_REASONING_WORDS:
        return 0.0, [], "التعليل قصير جدًا: اكتب جملتين تشرح فيهما ما وجدته ولماذا يدعم حكمك."
    if len(set(words)) < 0.5 * len(words):
        return 0.0, [], "التعليل يكرر الكلمات نفسها. اكتب جملًا تربط ما وجدته بالحكم."
    # الجملة الحقيقية فيها روابط وحروف («في»، «لأن»، «و…»، «بـ…») وعلامات ترقيم؛ الكلمات المفتاحية المرصوصة تخلو منها
    links = sum(1 for w in words if w in _FUNCTION or (len(w) > 3 and w[0] in "وف" and w[1:] not in _FUNCTION)
                or (len(w) > 3 and w[0] in "بلك" and (w[1:].startswith("ال") or w[1] == "ا")))
    links += len(re.findall(r"[،,.؛;:]", reasoning or ""))
    if links < max(2, round(0.12 * len(words))):
        return 0.0, [], "التعليل كلمات متفرقة لا جمل. اكتب جملًا تربط ما وجدته بالحكم."
    hit, covered = [], 0
    stems = {_stem(w) for w in words}
    for p in key_points:
        alts = [a for a in p.split("|") if a.strip()]
        found = 0
        for alt in alts:
            rx = _alt_rx(alt)
            m = rx.search(text) if rx else None
            if m:
                found = len(m.group(0).split())
                break
        if not found:  # الجملة تقول النقطة بكلمات أخرى («الأمطار» لا «المطر»، «أقدم بأربع سنوات» لا «قبل أربع سنوات»)
            found = max((_overlap_hit(a, stems) for a in alts), default=0)
        if found:
            hit.append(p)
            covered += found
    if hit and covered / max(1, len(words)) > 0.6:
        return 0.0, [], "التعليل كلمات مفتاحية دون شرح. اكتب جملًا تربط ما وجدته بالحكم."
    return len(hit) / len(key_points), hit, ""


def grade(ex: Exercise, response: dict, hints: int = 0) -> tuple[float, dict]:
    """الحكم 50 (ونصفها للحكم المجاور: «صحيح جزئيًا» و«مضلل»)، درجة الدليل 25، التعليل 25 بشرط جملة حقيقية،
    ويُخصم 5 عن كل دليل كشفه الطالب تلميحًا قبل أن يجيب."""
    from marsad.classroom.glossary import verdict_credit

    ans = ex.answer
    fb: dict = {}
    score = 0.0
    credit = verdict_credit(response.get("label"), ans["label"])
    score += WEIGHTS["label"] * credit
    if credit == 1:
        fb["label"] = "أصبت في الحكم."
    elif credit:
        fb["label"] = f"اخترت «{response.get('label')}»، والأدق «{ans['label']}». الحكمان متجاوران، فلك نصف درجة الحكم."
    else:
        fb["label"] = f"اخترت الحكم «{response.get('label') or '—'}»، والصحيح «{ans['label']}»."
    if response.get("grade") == ans["grade"]:
        score += WEIGHTS["grade"]
        fb["grade"] = "أصبت في درجة الدليل."
    else:
        fb["grade"] = f"درجة الدليل «{response.get('grade') or '—'}» والصحيحة «{ans['grade']}»."
    pts = ans.get("key_points") or []
    share, hit, note = reasoning_score(response.get("reasoning", ""), pts)
    if pts:
        score += WEIGHTS["reasoning"] * share
    fb["reasoning"] = note or f"ذكرت {len(hit)} من {len(pts)} نقاط أساسية في التعليل."
    fb["missed"] = [p.split("|")[0] for p in pts if p not in hit]
    if hints:
        score = max(0.0, score - HINT_COST * hints)
        fb["hints"] = f"كشفت {hints} من الأدلة قبل أن تجيب: خُصمت {HINT_COST * hints} نقاط."
    return round(score, 1), fb


def hints_used(db: Session, user_id: int, exercise_id: int, context: str, ref_id: int = 0) -> int:
    from marsad.models.classroom import HintUse

    h = db.scalar(select(HintUse).where(HintUse.user_id == user_id, HintUse.exercise_id == exercise_id, HintUse.context == context,
                                        HintUse.ref_id == ref_id))
    return h.n if h else 0


def open_hint(db: Session, user_id: int, ex: Exercise, context: str, ref_id: int = 0) -> tuple[int, list[str]]:
    """يكشف الدليل التالي للطالب (تلميح يكلّف نقاطًا) ويُرجع عدد ما كشفه والأدلة المكشوفة."""
    from marsad.db import utcnow
    from marsad.models.classroom import HintUse

    _t, ev = split_material(ex.material)
    h = db.scalar(select(HintUse).where(HintUse.user_id == user_id, HintUse.exercise_id == ex.id, HintUse.context == context,
                                        HintUse.ref_id == ref_id))
    if h is None:
        h = HintUse(user_id=user_id, exercise_id=ex.id, context=context, ref_id=ref_id, n=0)
        db.add(h)
    if h.n < len(ev):
        h.n += 1
    h.updated_at = utcnow()
    db.flush()
    return h.n, ev[:h.n]


def submit(db: Session, user: User, ex: Exercise, response: dict) -> Submission:
    n = db.scalar(select(func.count()).select_from(Submission).where(Submission.exercise_id == ex.id, Submission.user_id == user.id)) or 0
    score, fb = grade(ex, response, hints_used(db, user.id, ex.id, "practice") if n == 0 else 0)
    s = Submission(exercise_id=ex.id, user_id=user.id, attempt=n + 1, response=response, score=score, feedback=fb)
    db.add(s)
    db.flush()
    return s


def final_score(s: Submission) -> float:
    return s.trainer_score if s.trainer_score is not None else s.score
