"""العربية في النصوص التي يكتبها الخادم: العدد والمعدود، واسم المنطقة الزمنية، والتاريخ يوم/شهر/سنة.

نظير `frontend/src/lib/i18n.ts` (countAr): القاعدة نفسها في الواجهة والخادم.
0 «لا مصادر»، 1 «مصدر واحد»، 2 «مصدران»، 3–10 «3 مصادر»، 11–99 «11 مصدرًا»، 100 «100 مصدر»، 103 «103 مصادر»، 111 «111 مصدرًا».
"""

from __future__ import annotations

from datetime import date, datetime

# المفرد، المثنى، الجمع (3–10)، المفرد المنصوب (11–99)، مؤنث؟
W: dict[str, tuple[str, str, str, str, bool]] = {
    "item": ("خبر", "خبران", "أخبار", "خبرًا", False),  # ما يُرصد: «خبر» في لغة الصحفي
    "news": ("خبر", "خبران", "أخبار", "خبرًا", False),
    "source": ("مصدر", "مصدران", "مصادر", "مصدرًا", False),
    "claim": ("شائعة", "شائعتان", "شائعات", "شائعة", True),  # «الشائعة» في كل الشاشات (24 ديسمبر)؛ المفتاح كما هو
    "verdict": ("حكم", "حكمان", "أحكام", "حكمًا", False),
    "day": ("يوم", "يومان", "أيام", "يومًا", False),
    "hour": ("ساعة", "ساعتان", "ساعات", "ساعة", True),
    "minute": ("دقيقة", "دقيقتان", "دقائق", "دقيقة", True),
    "month": ("شهر", "شهران", "أشهر", "شهرًا", False),
    "year": ("سنة", "سنتان", "سنوات", "سنة", True),
    "row": ("صف", "صفان", "صفوف", "صفًا", False),
    "post": ("منشور", "منشوران", "منشورات", "منشورًا", False),
    "alert": ("تنبيه", "تنبيهان", "تنبيهات", "تنبيهًا", False),
    "file": ("ملف", "ملفان", "ملفات", "ملفًا", False),
    "story": ("قصة", "قصتان", "قصص", "قصة", True),
    "outlet": ("جهة", "جهتان", "جهات", "جهة", True),
    "case": ("تحقيق", "تحقيقان", "تحقيقات", "تحقيقًا", False),
    "user": ("مستخدم", "مستخدمان", "مستخدمين", "مستخدمًا", False),
    "time": ("مرة", "مرتان", "مرات", "مرة", True),
    "word": ("كلمة", "كلمتان", "كلمات", "كلمة", True),
    "result": ("نتيجة", "نتيجتان", "نتائج", "نتيجة", True),
    "evidence": ("دليل", "دليلان", "أدلة", "دليلًا", False),
}


ACCOUNT = ("حساب", "حسابان", "حسابات", "حسابًا", False)
RECORD = ("سجل", "سجلان", "سجلات", "سجلًا", False)
LINK = ("رابط", "رابطان", "روابط", "رابطًا", False)
PAGE = ("صفحة", "صفحتان", "صفحات", "صفحة", True)
ENTITY = ("اسم", "اسمان", "أسماء", "اسمًا", False)


def _num(n: int) -> str:
    return f"{n:,}"


def count_ar(n: int | float | None, forms: str | tuple, zero: str | None = None, genitive: bool = False) -> str:
    """العدد مع معدوده بصيغته الصحيحة. forms: اسم من W أو (مفرد، مثنى، جمع، منصوب، مؤنث).
    genitive=True بعد حرف جر أو ظرف («خلال ساعتين»، «منذ يومين»): المثنى بالياء."""
    if n is None:
        return ""
    one, two, few, many, fem = W[forms] if isinstance(forms, str) else forms
    a = abs(int(n))
    if a == 0:
        return zero if zero is not None else f"لا {few}"
    if a == 1:
        return f"{one} {'واحدة' if fem else 'واحد'}"
    if a == 2:
        return two[:-2] + "ين" if genitive and two.endswith("ان") else two
    if a <= 10:
        return f"{_num(int(n))} {few}"
    if a < 100:
        return f"{_num(int(n))} {many}"
    r = a % 100
    if r in (0, 1, 2):
        return f"{_num(int(n))} {one}"
    if r <= 10:
        return f"{_num(int(n))} {few}"
    return f"{_num(int(n))} {many}"


# المناطق الزمنية الشائعة باسم المدينة بالعربية؛ غيرها يُعرض باسمه كما هو.
TZ_AR = {
    "Asia/Amman": "عمّان", "Asia/Riyadh": "الرياض", "Asia/Dubai": "دبي", "Asia/Qatar": "الدوحة", "Asia/Kuwait": "الكويت",
    "Asia/Bahrain": "المنامة", "Asia/Muscat": "مسقط", "Asia/Baghdad": "بغداد", "Asia/Damascus": "دمشق", "Asia/Beirut": "بيروت",
    "Asia/Jerusalem": "القدس", "Asia/Gaza": "غزة", "Asia/Hebron": "الخليل", "Asia/Aden": "عدن", "Asia/Tehran": "طهران",
    "Europe/Istanbul": "إسطنبول", "Africa/Cairo": "القاهرة", "Africa/Khartoum": "الخرطوم", "Africa/Tripoli": "طرابلس",
    "Africa/Tunis": "تونس", "Africa/Algiers": "الجزائر", "Africa/Casablanca": "الدار البيضاء", "Africa/Nouakchott": "نواكشوط",
    "Europe/London": "لندن", "Europe/Paris": "باريس", "Europe/Berlin": "برلين", "America/New_York": "نيويورك",
    "UTC": "غرينتش", "Etc/UTC": "غرينتش", "GMT": "غرينتش",
}


def tz_ar(zone: str | None) -> str:
    """«Asia/Amman» ← «عمّان». غير المعروف يبقى باسمه."""
    z = str(zone or "").strip()
    return TZ_AR.get(z, z)


# البرامج التنفيذية والنصوص البرمجية لا تُقبل في أي مكان يرفع ملفات (حماية الجهاز وزملائك).
EXEC_EXT = {".exe", ".msi", ".bat", ".cmd", ".com", ".scr", ".pif", ".dll", ".sys", ".cpl", ".msc", ".jar", ".apk", ".app",
            ".dmg", ".pkg", ".deb", ".rpm", ".sh", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".lnk",
            ".reg", ".elf", ".bin", ".run"}
EXEC_MESSAGE = "هذا برنامج تنفيذي، ولا يُقبل حمايةً لجهازك وزملائك. إن كان دليلًا، اضغطه في ملف ZIP بكلمة مرور وأخبر المسؤول التقني."


def is_executable(raw: bytes, filename: str) -> bool:
    """برنامج يعمل على الجهاز (بالامتداد أو بأول بايتات الملف: MZ لويندوز، ELF للينكس، Mach-O لماك)."""
    from pathlib import Path

    if Path(filename or "").suffix.lower() in EXEC_EXT:
        return True
    h = raw[:4]
    return h[:2] == b"MZ" or h == b"\x7fELF" or h in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


def size_ar(n: int | float) -> str:
    """حجم الملف بأسلوب واحد: «8 كيلوبايت»، «35 ميغابايت»، «1.2 غيغابايت»."""
    n = float(n or 0)
    if n <= 0:  # «لا شيء» لا «1 كيلوبايت» حين لم يُستعمل شيء (r1 #16)
        return "لا شيء"
    if n < 1024 * 1024:
        return f"{max(1, round(n / 1024))} كيلوبايت"
    if n < 1024 ** 3:
        mb = n / 1024 / 1024
        return f"{mb:.1f}".rstrip("0").rstrip(".") + " ميغابايت" if mb < 10 else f"{round(mb)} ميغابايت"
    return f"{n / 1024 ** 3:.1f}".rstrip("0").rstrip(".") + " غيغابايت"


def duration_ar(hours: float | None) -> str:
    """مدة بكلمات: «أقل من دقيقة»، «6 دقائق»، «3 ساعات»، «يومان». لا كسور عشرية أمام القارئ."""
    if hours is None:
        return "—"
    mins = hours * 60
    if mins < 1:
        return "أقل من دقيقة"
    if mins < 59.5:
        return count_ar(round(mins), "minute")
    if hours < 47.5:
        return count_ar(round(hours), "hour")
    return count_ar(round(hours / 24), "day")


def date_ar(d: datetime | date | None) -> str:
    """«8/12/2026» (يوم/شهر/سنة)."""
    return f"{d.day}/{d.month}/{d.year}" if d else ""
