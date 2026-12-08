"""اسم الجهة الظاهر على التقارير والصفحات العامة والشهادات: مصدر واحد لكل مكان.

القاعدة (CLAUDE.md): لا يظهر اسم جامعة مؤتة أو معهد الإعلام الأردني على أي مخرج، ولو كتبه المدير اسمًا للجهة.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

BRAND = "مرصد التحقق"
BLOCKED_ORG = re.compile(r"مؤت[ةه]|mu.?tah|معهد\s*ال[إأا]علام\s*ال[أا]ردني|jordan\s*media\s*institute", re.I)


def _norm(t: str) -> str:
    """توحيد للمقارنة: دون حركات وتطويل، والهمزات ألفًا، والتاء المربوطة هاءً، والألف المقصورة ياءً، وأحرف صغيرة."""
    t = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", t or "")
    t = re.sub(r"[إأآٱ]", "ا", t).replace("ؤ", "و").replace("ئ", "ي").replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"[^\w]+", " ", t.lower()).strip()


def is_blocked(name: str | None) -> bool:
    """اسم جامعة مؤتة أو معهد الإعلام الأردني بأي صيغة: الهمزات، ترتيب الكلمات، والاختصارات الإنجليزية."""
    raw = name or ""
    if BLOCKED_ORG.search(raw):
        return True
    n = _norm(raw)
    words = set(n.split())
    if re.search(r"جامعه\s*(ال)?موته|\bmou?\W?tah\b|\bmu\W?tah\b", n):
        return True
    if "معهد" in n and re.search(r"اعلام", n) and re.search(r"اردن", n):
        return True  # «المعهد الأردني للإعلام»، «معهد الاعلام الاردني»
    if "jordan" in words and "media" in words and any(w.startswith("inst") for w in words):
        return True  # "Jordan Media Inst."، "Institute of Jordan Media"
    return "jmi" in words


def clean_org(name: str | None) -> str:
    """الاسم بعد التنقية: فارغ إن كان محظورًا."""
    org = (name or "").strip()
    return "" if is_blocked(org) else org


def org_display_name(db: Session, fallback: str = BRAND) -> str:
    """اسم الجهة كما كتبه المدير في الإعدادات، أو «مرصد التحقق» إن لم يُكتب أو كان محظورًا."""
    from marsad.rbac.service import get_setting

    return clean_org(get_setting(db, "org.name", "") or "") or fallback
