"""حساسية الشائعة، مشتقة من البيانات نفسها في مكان واحد (r3 #1، r1 #1 — الجولة الرابعة).

كانت المسارات تقرأ مفتاحين في meta («case_id» و«confidential») لا يكتبهما أحد، فلم تُعلَّم أي شائعة «تحقيق» أو «سري»
فعلًا. الآن الحساسية تُحسب من:

- «تحقيق» (case): صفحة محفوظة من تحقيق (Snapshot.case_id)، أو دليل من تحقيق (Evidence.case_id)، أو خطر قانوني مسجّل
  داخل تحقيق (LegalRisk.case_id)، أو المفتاح القديم meta.case_id إن وُجد.
- «سري» (secret): علامة «سرية» يضعها الصحفي على البطاقة (meta.confidential).
- «أشخاص عاديون» (private_people): علامة «يذكر أشخاصًا عاديين» (meta.private_people).
- «تجريبية» (sample): شائعات المساحة التجريبية (meta.sample) — لا تخرج من البرنامج أبدًا: لا شركاء ولا MCP ولا موجز
  ولا صفحة عامة ولا تصدير ClaimReview.

كل من يقرر ما يخرج (قواعد المساعد، الصفحات العامة، الواجهة البرمجية، MCP، الموجز، التصدير، البحث العام، الخطط،
القفل السريع) يسأل هذا الملف وحده.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

KEYS = ("case", "secret", "private_people", "sample")
REASON_AR = {"secret": "معلّمة سرية", "case": "مرتبطة بتحقيق", "private_people": "تذكر أشخاصًا عاديين",
             "sample": "من المساحة التجريبية"}
# ترتيب السبب الذي يُعرض أولًا (الأشد)
_ORDER = ("sample", "case", "secret", "private_people")


def case_links(db: Session, ids: list[int]) -> dict[int, set[int]]:
    """رقم كل تحقيق ترتبط به كل شائعة (من البيانات نفسها)."""
    from marsad.models.claims import Evidence
    from marsad.models.deskx import LegalRisk
    from marsad.models.tools import Snapshot

    out: dict[int, set[int]] = {}
    if not ids:
        return out
    for model in (Evidence, Snapshot, LegalRisk):
        for cid, case in db.execute(select(model.claim_id, model.case_id)
                                    .where(model.claim_id.in_(ids), model.case_id.is_not(None))):
            out.setdefault(cid, set()).add(int(case))
    return out


def flags(db: Session, claims: list) -> dict[int, set[str]]:
    """{رقم الشائعة: {«case»، «secret»، «private_people»، «sample»}} — الفارغة لا تظهر (عامة)."""
    claims = [c for c in claims if c is not None and getattr(c, "id", None) is not None]
    out: dict[int, set[str]] = {}
    for c in claims:
        m = c.meta or {}
        f = set()
        if m.get("confidential"):
            f.add("secret")
        if m.get("private_people"):
            f.add("private_people")
        if m.get("sample"):
            f.add("sample")
        if m.get("case_id"):
            f.add("case")
        if f:
            out[c.id] = f
    for cid in case_links(db, [c.id for c in claims]):
        out.setdefault(cid, set()).add("case")
    return out


def of(db: Session, c) -> set[str]:
    return flags(db, [c]).get(c.id, set())


def resources(db: Session, c) -> list[str]:
    """موارد قاعدة «إرسال نص إلى خدمة سحابية» لهذه الشائعة: تحقيق، سري، أشخاص عاديون، أو «عام».
    (المساحة التجريبية ليست حساسية هنا: نصوصها مختلقة للتدريب.)"""
    f = of(db, c) - {"sample"}
    return [k for k in ("case", "secret", "private_people") if k in f] or ["public"]


def case_id(db: Session, c) -> int | None:
    """أحد التحقيقات المرتبطة (لقاعدة «سبب الإرسال» لمواد التحقيقات)."""
    links = case_links(db, [c.id]).get(c.id) or set()
    legacy = (c.meta or {}).get("case_id")
    if legacy:
        try:
            links.add(int(legacy))
        except (TypeError, ValueError):
            pass
    return min(links) if links else None


def withheld(db: Session, claims: list, *, sample: bool = True, private: bool = True) -> set[int]:
    """ما لا يخرج من البرنامج. sample=False: للقفل السريع (المساحة التجريبية ليست سرًا)."""
    drop = set() if sample else {"sample"}
    if not private:
        drop.add("private_people")
    return {cid for cid, f in flags(db, claims).items() if f - drop}


def reasons(db: Session, claims: list) -> dict[int, str]:
    """السبب الأشد لكل شائعة محجوبة، بكلمات واضحة."""
    out = {}
    for cid, f in flags(db, claims).items():
        for k in _ORDER:
            if k in f:
                out[cid] = REASON_AR[k]
                break
    return out


def sample_ids(db: Session, key: str) -> set[int]:
    """أرقام صفوف المساحة التجريبية المحمّلة الآن (claims، campaigns، items…)."""
    from marsad.newsroom.sample import KEY
    from marsad.rbac.service import get_setting

    s = get_setting(db, KEY, {}) or {}
    return {int(i) for i in ((s.get("ids") or {}).get(key) or [])} if s.get("active") else set()


def is_sample(c) -> bool:
    return bool((c.meta or {}).get("sample"))


def blocks_public(db: Session, c) -> str:
    """سبب منع صفحة عامة أو مخرج علني لهذه الشائعة («» إن لم يمنع شيء). «أشخاص عاديون» لا يمنع: تُستبدل الأسماء."""
    f = of(db, c)
    if "sample" in f:
        return "هذه شائعة من المساحة التجريبية (أحكامها مختلقة للتدريب)، فلا تخرج من البرنامج: لا صفحة عامة ولا شركاء."
    if "case" in f:
        return "الشائعة مرتبطة بتحقيق، فلا تُنشر لها صفحة عامة. افصلها عن التحقيق أولًا إن كان النشر مقصودًا."
    if "secret" in f:
        return "الشائعة معلّمة «سرية»، فلا تُنشر لها صفحة عامة. يرفع المحرّر العلامة من بطاقتها إن كان النشر مقصودًا."
    return ""


# ---------- «القفل السريع» (r3 #3) ----------

def travel_hidden(db: Session, user, claims: list) -> set[int]:
    """أرقام الشائعات التي يخفيها «القفل السريع» عن صاحبه الآن (السرية، والمرتبطة بتحقيق، وما يذكر أشخاصًا عاديين).
    فارغة إن لم يكن القفل مفعّلًا بالإخفاء. المساحة التجريبية ليست سرًا فلا تُخفى."""
    if user is None or not claims:
        return set()
    from marsad.auth.travel import hiding

    if not hiding(db, user):
        return set()
    return withheld(db, claims, sample=False)


def travel_filter_ids(db: Session, user, ids) -> set[int]:
    """مثل travel_hidden لكن من أرقام فقط (نتائج البحث والمشابهة)."""
    from marsad.auth.travel import hiding

    ids = [int(i) for i in ids if i]
    if user is None or not ids or not hiding(db, user):
        return set()
    from marsad.models.claims import Claim

    rows = list(db.scalars(select(Claim).where(Claim.id.in_(ids))))
    return withheld(db, rows, sample=False)
