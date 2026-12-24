"""سجل التدقيق: كل عملية حساسة تُسجَّل هنا."""

from __future__ import annotations

from sqlalchemy.orm import Session

from marsad.models import AuditLog


def record(db: Session, actor, action: str, target_type: str = "", target_id: str = "",
           before: dict | None = None, after: dict | None = None, ip: str = "") -> None:
    # الحقول بطول أعمدتها: بريد طويل في محاولة دخول خاطئة لا يكسر السجل (PostgreSQL) ولا يملؤه (SQLite)
    db.add(AuditLog(actor_id=getattr(actor, "id", None), action=action[:80], target_type=(target_type or "")[:40],
                    target_id=str(target_id)[:64], before=before, after=after, ip=(ip or "")[:64]))
