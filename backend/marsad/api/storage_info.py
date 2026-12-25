"""«أين ملفاتي؟» لكل مستخدم (قراءة فقط): جذر البيانات ومجلدات المحتوى ووظيفة كل منها.

القائمة من paths.SUBDIRS نفسها، فأي مجلد جديد يظهر هنا تلقائيًا. المجلدات الداخلية (الأرشيف المشتق والسجلات
والرفع المؤقت والنماذج) لا تُعرض: لا يحتاجها الصحفي. لا أعداد ولا أحجام هنا (تلك في «النظام» للمدير).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from marsad.api.deps import current_user
from marsad.models import User

router = APIRouter(prefix="/api/storage", tags=["storage"])

INTERNAL = {"archive", "logs", "uploads", "tmp", "models", "updates"}

# وظيفة كل مجلد بلغة الصحفي. مفتاح بلا وصف هنا يُعرض باسمه وحده (لا يسقط من القائمة).
PURPOSE: dict[str, str] = {
    "monitor": "صفحات الأخبار المؤرشفة وتصدير المصادر",
    "media": "الصور والفيديو التي فحصتها",
    "audio": "التسجيلات الصوتية",
    "cases": "وثائق التحقيقات، مجلد لكل تحقيق",
    "claims": "تصدير الشائعات وتقاريرها",
    "stories": "مسودات القصص بصيغة Word",
    "reports": "الموجز الصباحي والتقرير الأسبوعي وتصدير الإحصاءات والجداول",
    "tools": "الصفحات التي حفظتها قبل أن تُحذف ولقطاتها",
    "training": "جداول درجات الصفوف المصدّرة",
    "foi": "ردود الجهات على طلبات المعلومات ومرفقاتها",
    "legal": "نسخ الإنذارات والشكاوى القانونية (مشفّرة)",
    "backups": "النسخ الاحتياطية اليومية",
    "exports": "ملفات النقل إلى جهاز آخر",
}


def folders() -> list[dict]:
    from marsad.core.paths import SUBDIRS, ensure_storage

    paths = ensure_storage()
    out = []
    for key, name in SUBDIRS.items():
        if key in INTERNAL:
            continue
        d = paths.dirs.get(key)
        out.append({"key": key, "name": d.name if d else name, "purpose": PURPOSE.get(key, ""), "path": str(d) if d else ""})
    return out


@router.get("/where")
def where(_: User = Depends(current_user)):
    from marsad.core.paths import ensure_storage

    paths = ensure_storage()
    return {"root": str(paths.root.resolve()), "folders": folders(),
            "note": "كل ملف تصدّره تُحفظ منه نسخة في مجلد وظيفته، باسم فيه نوعه وعنوانه وتاريخ اليوم."}
