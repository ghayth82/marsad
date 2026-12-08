"""اسم الجهة الظاهر على التقارير والصفحات العامة والشهادات: مصدر واحد لكل مكان.

القاعدة (CLAUDE.md): لا يظهر اسم جامعة مؤتة أو معهد الإعلام الأردني على أي مخرج، ولو كتبه المدير اسمًا للجهة.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

BRAND = "مرصد التحقق"
BLOCKED_ORG = re.compile(r"مؤت[ةه]|mu.?tah|معهد\s*ال[إأا]علام\s*ال[أا]ردني|jordan\s*media\s*institute", re.I)


def clean_org(name: str | None) -> str:
    """الاسم بعد التنقية: فارغ إن كان محظورًا."""
    org = (name or "").strip()
    return "" if BLOCKED_ORG.search(org) else org


def org_display_name(db: Session, fallback: str = BRAND) -> str:
    """اسم الجهة كما كتبه المدير في الإعدادات، أو «مرصد التحقق» إن لم يُكتب أو كان محظورًا."""
    from marsad.rbac.service import get_setting

    return clean_org(get_setting(db, "org.name", "") or "") or fallback
