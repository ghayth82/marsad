"""إدراج إعداد أو تحديثه في جملة واحدة (INSERT … ON CONFLICT DO UPDATE) في PostgreSQL وSQLite.

«db.get ثم db.add» يتسابق فيه عمّال يعملون معًا (أربعة فحوص مصادر تكتب «net.state» أول مرة): الثاني يجد المفتاح مكررًا.
الجملة الواحدة لا تتسابق. والكائن المحمَّل في الجلسة نفسها يُحدَّث أيضًا، فلا يقرأ db.get بعدها قيمة قديمة."""

from __future__ import annotations

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified, set_committed_value

from marsad.models import SystemSetting
from marsad.db import utcnow


def upsert(db: Session, key: str, value) -> None:
    pending = next((o for o in db.new if isinstance(o, SystemSetting) and o.key == key), None)
    if pending is not None:  # أُضيف في هذه الجلسة ولم يُحفظ بعد
        pending.value = value
        return
    loaded = db.identity_map.get(db.identity_key(SystemSetting, key)) if hasattr(db, "identity_map") else None
    if loaded is not None and loaded in db.dirty:  # عُدّل في الجلسة نفسها: يُكمل المسار المعتاد
        loaded.value = value
        flag_modified(loaded, "value")
        return
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:  # قاعدة أخرى: المسار القديم
        row = db.get(SystemSetting, key)
        if row is None:
            db.add(SystemSetting(key=key, value=value))
            db.flush()
        else:
            row.value = value
            flag_modified(row, "value")
        return
    now = utcnow()
    stmt = insert(SystemSetting).values(key=key, value=value, updated_at=now)
    stmt = stmt.on_conflict_do_update(index_elements=[SystemSetting.key], set_={"value": stmt.excluded.value, "updated_at": now})
    db.execute(stmt)
    if loaded is not None:
        set_committed_value(loaded, "value", value)
