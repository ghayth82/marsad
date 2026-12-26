"""قراءة نص الادّعاء كما يُلصق من واتساب وتيليغرام: ما فيه من روابط وأرقام وتواريخ، ومن أرسله ومتى،
ونص نظيف يُحفظ في البطاقة دون «تمت إعادة التوجيه عدة مرات» و«<الصورة مستبعدة>»، ودون بادئة الإنذار في أوله («عاجل جدا 🚨🚨»)
ودعوات إعادة النشر («انشروها قبل ما تنحذف»). الرموز التعبيرية داخل الجملة تبقى (جزء مما قاله المرسل)؛ التوحيد للبحث (norm) يتجاهلها.
النص الأصلي يبقى كما هو في claim.meta["intake"]["original"]."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
LOCAL_TZ = ZoneInfo("Asia/Amman")  # وقت واتساب يُكتب بتوقيت هاتف المرسل؛ نفترض توقيت الأردن
_MARKS = re.compile(r"[‎‏‪-‮⁦-⁩؜﻿]")

MEDIA_NOTE = "إشارة مرفق (فيه وسائط)"
# أسطر وعبارات يضيفها التطبيق لا المرسل
NOISE = [
    (re.compile(r"\*?\s*(forwarded many times|forwarded)\s*\*?", re.I), "علامة إعادة التوجيه"),
    (re.compile(r"\*?\s*(تمت|تم)\s+(إعادة|اعادة)\s+(التوجيه|توجيهها|توجيهه|توجيه\s+هذه\s+الرسالة)(\s+(عدة|عده)\s+مرات|\s+كثيرًا|\s+كثيرا)?\s*\*?"), "علامة إعادة التوجيه"),
    (re.compile(r"\*?\s*(معاد توجيهها|معاد توجيهه|أعيد توجيهها)(\s+(عدة|عده)\s+مرات|\s+كثيرًا|\s+كثيرا)?\s*\*?"), "علامة إعادة التوجيه"),
    (re.compile(r"<\s*(media omitted|image omitted|video omitted|audio omitted|sticker omitted|gif omitted|document omitted)\s*>", re.I), "إشارة وسائط محذوفة"),
    (re.compile(r"<\s*(الصورة|الفيديو|الصوت|الوسائط|الملصق|المستند|ملف الصوت|الرسالة الصوتية)\s+(مستبعدة|مستبعد|غير مضمنة|غير مضمّنة|محذوفة|محذوف)\s*>"), "إشارة وسائط محذوفة"),
    (re.compile(r"\b(image|video|audio|sticker|GIF|document) omitted\b", re.I), "إشارة وسائط محذوفة"),
    (re.compile(r"<\s*attached:[^>]*>", re.I), "إشارة مرفق"),
    # «فيديو مرفق» و«الصورة المرفقة» وصف للرسالة لا جزء من الادّعاء؛ تبقى علامة «فيه وسائط» (r5 #18)
    (re.compile(r"[(\[]?\s*(?:(?:شاهد|شاهدوا)\s+)?(?:ال)?(?:فيديو|صور[ةه]|صور|مقطع|تسجيل|ملف)\s+(?:ال)?(?:مرفق[ةه]?|بالمرفق|في\s+المرفق)\s*[)\]]?"
                r"|[(\[]?\s*(?:مرفق|مرفقة)\s+(?:فيديو|صور[ةه]|صور|مقطع)\s*[)\]]?"), MEDIA_NOTE),
    (re.compile(r"(this message was deleted|تم حذف هذه الرسالة|حُذفت هذه الرسالة)", re.I), "رسالة محذوفة"),
    (re.compile(r"<\s*(this message was edited|تم تعديل هذه الرسالة)\s*>", re.I), "إشارة تعديل"),
]
# رموز تعبيرية وزخارف: تبقى في النص المحفوظ؛ يُختصر تكرار الرمز نفسه أكثر من ثلاث مرات (🔥🔥🔥🔥🔥 ← 🔥🔥🔥)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF⬀-⯿️‍⃣←-⇿⌀-⏿■-◿]+")
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"'«»()\[\]]+|(?<![@\w.])(?:[a-z0-9-]+\.)+(?:com|net|org|jo|news|info|tv|me|sa|ae|eg|ly|io|co)(?:/[^\s<>\"'«»()]*)?", re.I)

# ترويسة واتساب: [12/11/2026, 9:41:05 PM] الاسم: …  |  12/11/2026, 21:41 - الاسم: …  |  [9:41 PM, 12/11/2026] الاسم: …
_D = r"(\d{1,4})[/.\-](\d{1,2})[/.\-](\d{1,4})"
_T = r"(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp]\.?\s?[Mm]\.?|ص|م)?"
WA_HEADERS = [
    re.compile(rf"^\s*\[\s*{_D}\s*[,،]?\s*{_T}\s*\]\s*([^:\n]{{1,60}}?)\s*:\s?", re.M),
    re.compile(rf"^\s*{_D}\s*[,،]?\s*{_T}\s*[-–]\s*([^:\n]{{1,60}}?)\s*:\s?", re.M),
    re.compile(rf"^\s*\[\s*{_T}\s*[,،]\s*{_D}\s*\]\s*([^:\n]{{1,60}}?)\s*:\s?", re.M),
]

_PHONE = re.compile(r"(?<![\d/.:])(?:\+|00)?(?:962[\s-]?)?\(?0?7[789]\)?[\s-]?\d{3}[\s-]?\d{4}(?!\d)"
                    r"|(?<![\d/.:])(?:\+|00)?962[\s-]?0?[2-6][\s-]?\d{3}[\s-]?\d{4}(?!\d)"
                    r"|(?<![\d/.:])0[2-6][\s-]?\d{3}[\s-]?\d{4}(?!\d)"
                    r"|(?<![\d/.:])(?:\+|00)[1-9]\d{0,2}[\s-]?\d{2,4}[\s-]?\d{3,4}[\s-]?\d{3,4}(?!\d)")
MONTHS = {"كانون الثاني": 1, "شباط": 2, "آذار": 3, "اذار": 3, "نيسان": 4, "أيار": 5, "ايار": 5, "حزيران": 6, "تموز": 7, "آب": 8,
          "اب": 8, "أيلول": 9, "ايلول": 9, "تشرين الأول": 10, "تشرين الاول": 10, "تشرين الثاني": 11, "كانون الأول": 12,
          "كانون الاول": 12, "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "مايو": 5, "يونيو": 6, "يوليو": 7,
          "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12}
_MONTH_RX = "|".join(sorted(map(re.escape, MONTHS), key=len, reverse=True))
_DATE_NUM = re.compile(r"(?<![\d:])(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})(?![\d:])|(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_DATE_TXT = re.compile(rf"(?<!\d)(\d{{1,2}})\s+({_MONTH_RX})(?:\s+(?:عام\s+|سنة\s+)?(\d{{4}}))?")


def _ymd(a: int, b: int, c: int) -> tuple[int, int, int] | None:
    """يوم/شهر/سنة (عادة المنطقة)، أو شهر/يوم حين يستحيل الأول، أو سنة-شهر-يوم."""
    if a > 31:
        y, m, d = a, b, c
    else:
        y = c + 2000 if c < 100 else c
        d, m = (a, b) if b <= 12 else (b, a)
    if not (1 <= m <= 12 and 1 <= d <= 31 and 1990 <= y <= 2100):
        return None
    return y, m, d


def _wa_time(g: tuple, order: str) -> datetime | None:
    if order == "dt":
        a, b, c, hh, mm, ss, ampm = g[:7]
    else:
        hh, mm, ss, ampm, a, b, c = g[:7]
    ymd = _ymd(int(a), int(b), int(c))
    if not ymd:
        return None
    h = int(hh)
    if ampm:
        pm = ampm.lower().startswith("p") or ampm == "م"
        h = (h % 12) + (12 if pm else 0)
    try:
        local = datetime(*ymd, h, int(mm), int(ss or 0), tzinfo=LOCAL_TZ)
    except ValueError:
        return None
    return local.astimezone(timezone.utc)


def whatsapp_messages(text: str) -> list[dict]:
    """رسائل منسوخة من واتساب: [{sender، time (UTC)، body}] بترتيبها. قائمة فارغة إن لم يكن النص كذلك."""
    raw = _MARKS.sub("", text)
    t = raw.translate(DIGITS)  # الأرقام العربية الهندية ← لاتينية للمطابقة فقط؛ النص يُقطع من الأصل بالمواضع نفسها
    for i, rx in enumerate(WA_HEADERS):
        heads = list(rx.finditer(t))
        if not heads:
            continue
        out = []
        for n, m in enumerate(heads):
            end = heads[n + 1].start() if n + 1 < len(heads) else len(t)
            g = m.groups()
            sender = g[7].strip()
            out.append({"sender": sender, "time": _wa_time(g, "td" if i == 2 else "dt"), "body": raw[m.end():end].strip()})
        return out
    return []


def extract_links(text: str) -> list[str]:
    out = []
    for m in _URL.finditer(text):
        u = m.group(0).rstrip(".,،؛;:!?)»")
        if u not in out:
            out.append(u)
    return out


def extract_phones(text: str) -> list[str]:
    t = text.translate(DIGITS)
    out = []
    for m in _PHONE.finditer(t):
        p = re.sub(r"[\s\-()]", "", m.group(0))
        if p.startswith("00"):
            p = "+" + p[2:]
        if len(re.sub(r"\D", "", p)) < 8 or p in out:
            continue
        out.append(p)
    return out


def extract_dates(text: str) -> list[str]:
    t = text.translate(DIGITS)
    out = []
    for m in _DATE_NUM.finditer(t):
        ymd = _ymd(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m.group(1) else _ymd(int(m.group(4)), int(m.group(5)), int(m.group(6)))
        if ymd:
            s = "%04d-%02d-%02d" % ymd
            if s not in out:
                out.append(s)
    for m in _DATE_TXT.finditer(t):
        d, mon, y = int(m.group(1)), MONTHS[m.group(2)], m.group(3)
        if 1 <= d <= 31:
            s = f"{int(y):04d}-{mon:02d}-{d:02d}" if y else f"{mon:02d}-{d:02d}"
            if s not in out:
                out.append(s)
    return out


_CUR = (r"دنانير|دينارًا|دينارا|دينار|دولارات|دولارًا|دولارا|دولار|ريالات|ريالًا|ريالا|ريال|دراهم|درهمًا|درهما|درهم|جنيهات|جنيهًا|جنيها|جنيه|"
        r"ليرات|ليرة|يورو|شيكل|شواقل|فلسًا|فلسا|فلس|قرشًا|قرشا|قرش|JOD|JD|USD|EUR|SAR|AED|EGP|\$|€|£")
_NUM = r"\d{1,3}(?:[,٬]\d{3})+(?:[.٫]\d+)?|\d+(?:[.٫]\d+)?"
_SCALE = r"(?:\s*(?:ألف|الف|آلاف|الاف|مليون|ملايين|مليار|مليارات))?"
_AMOUNT = re.compile(rf"(?<![\d.,])(?:(?P<pre>\$|€|£|USD|JOD|JD)\s?(?P<n1>{_NUM})|(?P<n2>{_NUM}){_SCALE}\s*(?P<cur>{_CUR}))(?![\w])".replace(
    "{_SCALE}", _SCALE), re.I)


def extract_amounts(text: str) -> list[str]:
    """المبالغ المذكورة كما تُقرأ: «50 دينار»، «1,000 دولار»، «٥٠ دينارًا» ← «50 دينارًا»، «$20»."""
    t = text.translate(DIGITS).replace("٬", ",").replace("٫", ".")
    out = []
    for m in _AMOUNT.finditer(t):
        s = " ".join(m.group(0).split())
        if s not in out:
            out.append(s)
    return out


def date_display(iso: str) -> str:
    """«2026-12-14» ← «14/12/2026»؛ «12-14» (دون سنة) ← «14/12»."""
    parts = iso.split("-")
    if len(parts) == 3:
        return f"{int(parts[2])}/{int(parts[1])}/{int(parts[0])}"
    if len(parts) == 2:
        return f"{int(parts[1])}/{int(parts[0])}"
    return iso


_CTRL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


# الرموز التعبيرية وعلامات التعجب المزخرفة (‼ ⁉) والأسهم والأشكال
_E = "\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u203C\u2049\u2190-\u21FF\u2300-\u23FF\u25A0-\u25FF\ufe0f\u200d"
# بادئة الإنذار في أول الرسالة («عاجل جدا 🚨🚨»، «🔴 هام:») حين تليها علامة أو رمز، لا حين تكون جزءًا من الجملة («تحذير من منخفض»)
_ALARM = re.compile(rf"^[\s{_E}!:.\-–—|*]*(?:(?:خبر\s+)?عاجل|هام|مهم|ضروري|تنبيه|تحذير|انتبهوا|عاجل\s+وهام)(?:\s+جد[اًا]+)?"
                    rf"[\s]*[{_E}!:.\-–—|*\n]+[\s{_E}!:.\-–—|*]*")
# دعوات رسائل السلسلة لإعادة النشر: ليست جزءًا من الادّعاء
_CTA = [
    re.compile(r"[,،.!]?\s*(?:انشر|شارك|ارسل|أرسل|عمم|وزع|انقل)\w*(?:\s+\S+){0,4}?\s+(?:قبل\s+(?:ما\s+|أن\s+|ان\s+)?"
               r"(?:تنحذف|تحذف|يحذف|ينحذف|الحذف|حذفه\w*|يتم\s+حذف\w*)|(?:ولك|لك|وتؤجر|تؤجر)\w*(?:\s+الأجر|\s+الاجر)?|"
               r"على\s+(?:أوسع|اوسع)\s+نطاق|للجميع|لكل\s+(?:من\s+تحب|معارفك|الناس|المجموعات|الأصدقاء|الاصدقاء)|"
               r"لتعم\s+(?:الفائدة|الفائده)|(?:لأكبر|لاكبر|لأكثر|لاكثر)\s+عدد)[^\n.!؟]*[.!؟]*"),
    # «ولكم الأجر»، «ولكم الأجر والثواب»، «جزاكم الله خيرًا» في آخر الرسالة
    re.compile(r"[,،.!]?\s*(?:ولكم|ولك|لكم)\s+(?:الأجر|الاجر)(?:\s+والثواب)?[^\n.!؟]*[.!؟]*"),
    re.compile(r"[,،.!]?\s*جزاكم\s+الله\s+(?:خيرًا|خيرا|خير)[^\n.!؟]*[.!؟]*"),
    re.compile(r"[,،.!]?\s*(?:أمانة|امانة|امانه)\s+(?:في|ب)\s*(?:رقبتك|ذمتك)\w*[^\n.!؟]*[.!؟]*"),
    re.compile(r"[,،.!]?\s*لا\s+(?:تخلي|تجعل|تخل)\w*\s+(?:الرسالة|الرساله|الخبر)?\s*(?:تقف|توقف)\s+عندك[^\n.!؟]*[.!؟]*"),
    re.compile(r"(?:^|\n|\s)[-–—]*\s*(?:منقول|منقوول|#منقول)\s*[.!]*(?=\s*$|\n)", re.M),
]


def strip_chain(text: str) -> tuple[str, list[str]]:
    """بادئة الإنذار ودعوات إعادة النشر. يُرجع (النص، ما أُزيل). الأصل يبقى في meta["intake"]["original"]."""
    removed = []
    t, n = _ALARM.subn("", text, count=1)
    if n and t.strip():
        removed.append("بادئة إنذار («عاجل»)")
    else:
        t = text
    for rx in _CTA:
        t2, n = rx.subn(" ", t)
        if n and t2.strip():
            t = t2
            if "دعوة لإعادة النشر" not in removed:
                removed.append("دعوة لإعادة النشر")
    return t, removed


def clean_text(text: str) -> tuple[str, list[str]]:
    """النص دون ما يضيفه التطبيق ودون محارف التحكم وبادئة الإنذار ودعوات إعادة النشر. الرموز التعبيرية داخل الجملة تبقى.
    يُرجع (النص، ما أُزيل)."""
    removed: list[str] = []
    t = _MARKS.sub("", text)
    for rx, label in NOISE:
        t, n = rx.subn(" ", t)
        if n and label not in removed:
            removed.append(label)
    t, n = re.subn(r"(([\U0001F000-\U0001FAFF\u2600-\u27BF\u203C\u2049])(?:[\U0001F3FB-\U0001F3FF\ufe0f\u200d]*))\1{3,}", r"\1\1\1", t)
    if n:
        removed.append("تكرار الرموز التعبيرية")
    t = _CTRL.sub("", t)
    t = re.sub(r"([!؟?.…])\1{2,}", r"\1", t)  # «!!!!!» ← «!»
    t = re.sub(r"[*_~]{1,3}([^*_~\n]+)[*_~]{1,3}", r"\1", t)  # تنسيق واتساب *عريض* _مائل_
    # الروابط تُحمى قبل قص دعوات النشر: «انشروها للجميع https://bit.ly/abc» لا تُقطع عند نقطة الرابط فيبقى «ly/abc» (r2 P1-1)
    urls: list[str] = []

    def _hold(m: re.Match) -> str:
        urls.append(m.group(0))
        return f"\ue000{len(urls) - 1}\ue001"

    t = _URL.sub(_hold, t)
    t, more = strip_chain(t.strip())
    removed += more
    if urls:
        kept = {int(i) for i in re.findall("\ue000(\\d+)\ue001", t)}
        t = re.sub("\ue000(\\d+)\ue001", lambda m: urls[int(m.group(1))], t)
        t = re.sub("[\ue000\ue001]", "", t)
        lost = [u for i, u in enumerate(urls) if i not in kept]  # رابط كان داخل دعوة النشر: يبقى رابطًا للمصدر
        if lost:
            t = t.rstrip() + "\n" + " ".join(lost)
    lines = [" ".join(ln.split()) for ln in t.split("\n")]
    # سطر زخرفة فقط (———، ***) يُحذف؛ سطر رموز تعبيرية يبقى
    t = "\n".join(ln for ln in lines if ln and not re.fullmatch(r"[^\w\U0001F000-\U0001FAFF\u2600-\u27BF]+|_+", ln))
    return t.strip(), removed


_DAYS = {"السبت": 5, "الاحد": 6, "الأحد": 6, "الاثنين": 0, "الإثنين": 0, "الثلاثاء": 1, "الاربعاء": 2, "الأربعاء": 2,
         "الخميس": 3, "الجمعة": 4, "الجمعه": 4}
DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
_REL = [  # (النمط، فرق الأيام)
    (r"بعد\s+بكر[اةه]|بعد\s+غد[اٍ]?", 2),
    (r"اول\s+امبارح|أول\s+امبارح|اول\s+امس|أول\s+أمس|قبل\s+امس", -2),
    (r"بكر[اةهى]|باكر|باجر|غد[اًٍ]?|الغد|غدوة|غدوه|tomorrow|bokra|bukra|bokrah|bukrah|bo2ra", 1),
    (r"امبارح|مبارح|امس|أمس|البارح[ةه]|yesterday|embare7|imbare7|mbare7", -1),
    (r"اليوم|النهارد[اةه]|هاليوم|الليل[ةه]|هالليل[ةه]|today|tonight|el ?yom|lyom", 0),
]
_NEXT = r"(?:الجاي|الجاية|الجايه|القادم|القادمة|المقبل|المقبلة|الياي)"
_PREV = r"(?:الماضي|الماضية|اللي\s+فات|السابق)"
# «الغد» و«اليوم» اسمَي صحيفة أو قناة، و«اليوم الوطني»، و«غدٍ أفضل»: ليست تواريخ
_NOT_DATE_BEFORE = re.compile(r"(?:صحيف[ةه]|جريد[ةه]|موقع|قنا[ةه]|اذاع[ةه]|إذاع[ةه]|راديو|تلفزيون|شبك[ةه]|منص[ةه]|مجل[ةه])\s+$")
_NOT_DATE_AFTER = re.compile(r"^\s+(?:الوطني|العالمي|السابع|الدولي|المفتوح|الطبي|العلمي|الرياضي|افضل|أفضل|اجمل|أجمل|"
                             r"المشرق|مشرق|الواعد|واعد|الاردني|الأردني|التالي\s+ل)")
# تشكيل وتطويل يُحذفان قبل البحث، وحروف فارسية وأرقام هندية تُوحَّد حرفًا بحرف، فتبقى المواضع كما هي في النص الأصلي
_REL_SKIP = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640\u200b-\u200f]")
_REL_MAP = str.maketrans({"چ": "ج", "ی": "ي", "ک": "ك", "ھ": "ه", **{chr(0x660 + i): str(i) for i in range(10)},
                          **{chr(0x6F0 + i): str(i) for i in range(10)}})
_NUM_WORDS = {"يوم": 1, "يومين": 2, "يومان": 2, "ساعه": 1, "ساعة": 1, "ساعتين": 2, "ساعتان": 2, "اسبوع": 7, "أسبوع": 7,
              "اسبوعين": 14, "أسبوعين": 14}
_NUM_AR = {"ثلاث": 3, "ثلاثة": 3, "ثلاثه": 3, "اربع": 4, "أربع": 4, "اربعة": 4, "أربعة": 4, "خمس": 5, "خمسة": 5, "ست": 6,
           "ستة": 6, "سبع": 7, "سبعة": 7, "عشر": 10, "عشرة": 10}


def _strip_for_dates(text: str) -> tuple[str, list[int]]:
    """نسخة دون تشكيل وتطويل (بُكرا، بكـــرا ← بكرا) مع موضع كل حرف منها في النص الأصلي."""
    out, pos = [], []
    for i, ch in enumerate(text):
        if _REL_SKIP.match(ch):
            continue
        out.append(ch.translate(_REL_MAP))
        pos.append(i)
    return "".join(out), pos


def relative_dates(text: str, base: datetime | None) -> list[dict]:
    """«بكرا» و«امبارح» و«الخميس الجاي» و«الأسبوع الجاي» و«بعد يومين» و«خلال 48 ساعة» و«الشهر الجاي» و«يوم الأحد»
    محسوبة من وقت الرسالة (بتوقيت الأردن)، فتبقى مفهومة بعد أسبوع:
    [{word, date (سنة-شهر-يوم)، text («الخميس 25/12/2026»)، likely (يوم أسبوع دون «الجاي»: يُرجَّح الأقرب)}].
    لا يُقرأ «صحيفة الغد» و«اليوم السابع» و«اليوم الوطني» و«غدٍ أفضل» تواريخ. الصحفي يرى الكلمة والتاريخ ويؤكدهما."""
    from datetime import timedelta

    if not text:
        return []
    s, pos = _strip_for_dates(text)
    bdt = (base or datetime.now(timezone.utc)).astimezone(LOCAL_TZ)
    b = bdt.date()
    out: list[dict] = []
    taken: list[tuple[int, int]] = []

    def add(m, d, lead="", likely=False, check_ctx=False):
        if any(m.start() < e and m.end() > s0 for s0, e in taken):
            return
        if check_ctx and (_NOT_DATE_BEFORE.search(s[: m.start()]) or _NOT_DATE_AFTER.match(s[m.end():])):
            taken.append((m.start(), m.end()))
            return
        taken.append((m.start(), m.end()))
        raw = text[pos[m.start()]: pos[m.end() - 1] + 1]
        word = re.sub(r"^[وب](?=\S)", "", raw) if raw[:1] in "وب" and raw[1:2] in "اغبأمل" else raw
        lead = ("يُرجَّح " if likely else "") + lead
        out.append({"word": word, "date": d.isoformat(), "text": f"{lead}{DAYS_AR[d.weekday()]} {d.day}/{d.month}/{d.year}",
                    **({"likely": True} if likely else {})})

    days_rx = "|".join(_DAYS)
    for m in re.finditer(rf"(?<!\w)[وب]?(?:يوم\s+)?({days_rx})\s+({_NEXT}|{_PREV})(?!\w)", s):
        wd = _DAYS[m.group(1)]
        if re.fullmatch(_NEXT, m.group(2)):
            delta = (wd - b.weekday()) % 7 or 7
        else:
            delta = -((b.weekday() - wd) % 7 or 7)
        add(m, b + timedelta(days=delta))
    for m in re.finditer(rf"(?<!\w)[وب]?(?:الاسبوع|الأسبوع)\s+({_NEXT})(?!\w)", s):
        add(m, b + timedelta(days=(6 - b.weekday()) % 7 or 7), "الأسبوع الذي يبدأ ")  # الأسبوع في الأردن يبدأ الأحد
    for m in re.finditer(rf"(?<!\w)[وب]?(?:الشهر)\s+({_NEXT})(?!\w)", s):
        first = (b.replace(day=28) + timedelta(days=4)).replace(day=1)
        add(m, first, "الشهر الذي يبدأ ")
    # «بعد يومين»، «بعد ٣ أيام»، «خلال 48 ساعة»، «بعد أسبوع»
    num_words = "|".join(sorted(_NUM_WORDS, key=len, reverse=True))
    for m in re.finditer(rf"(?<!\w)(?:بعد|خلال|في\s+غضون|غضون)\s+(?:(\d{{1,3}}|{'|'.join(_NUM_AR)})\s+)?"
                         rf"(ايام|أيام|يوما|يومًا|يوم|يومين|يومان|ساعات|ساعه|ساعة|ساعتين|ساعتان|اسابيع|أسابيع|{num_words})(?!\w)", s):
        n_raw, unit = m.group(1), m.group(2)
        n = int(n_raw) if n_raw and n_raw.isdigit() else (_NUM_AR.get(n_raw) if n_raw else _NUM_WORDS.get(unit, 1))
        if n is None or (not n_raw and unit not in _NUM_WORDS):
            continue
        if unit.startswith("ساع"):
            d = (bdt + timedelta(hours=n)).date()
        elif unit.startswith(("اسب", "أسب")):
            d = b + timedelta(days=7 * (n if n_raw else _NUM_WORDS[unit] // 7))
        else:
            d = b + timedelta(days=n)
        add(m, d)
    for rx, days in _REL:
        for m in re.finditer(rf"(?<![\w])[وب]?(?:{rx})(?!\w)", s, re.I):
            add(m, b + timedelta(days=days), check_ctx=True)
    # «قبل ساعة» و«قبل 20 دقيقة» و«من ساعتين»: الوقت التقريبي من وقت الرسالة، فيبقى مفهومًا بعد يوم (r5 #18)
    for m in re.finditer(r"(?<!\w)(?:قبل|من)\s+(?:(\d{1,3}|نص|نصف|ربع)\s+)?(ساعه|ساعة|ساعتين|ساعتان|ساعات|دقيقه|دقيقة|دقيقتين|دقائق|دقايق)(?!\w)", s):
        n_raw, unit = m.group(1), m.group(2)
        if n_raw in ("نص", "نصف"):
            mins = 30 if unit.startswith("ساع") else 0
        elif n_raw == "ربع":
            mins = 15 if unit.startswith("ساع") else 0
        else:
            k = int(n_raw) if n_raw else (2 if unit in ("ساعتين", "ساعتان", "دقيقتين") else 1)
            mins = k * 60 if unit.startswith("ساع") else k
        if not mins or mins > 48 * 60:
            continue
        at = bdt - timedelta(minutes=mins)
        if any(m.start() < e and m.end() > s0 for s0, e in taken):
            continue
        taken.append((m.start(), m.end()))
        out.append({"word": text[pos[m.start()]: pos[m.end() - 1] + 1], "date": at.date().isoformat(), "time": at.strftime("%H:%M"),
                    "text": f"نحو {at.hour}:{at.minute:02d} يوم {at.day}/{at.month}/{at.year} بتوقيت عمّان"})
    # يوم أسبوع وحده («يوم الأحد ما في دوام»): الأقرب القادم (أو اليوم نفسه)، ويُعرض «يُرجَّح»
    for m in re.finditer(rf"(?<!\w)(?:[وب]?يوم\s+|[وب]?(?:في|حتى|لغاية|من)\s+(?:يوم\s+)?|[بو])({days_rx})(?!\w)", s):
        wd = _DAYS[m.group(1)]
        add(m, b + timedelta(days=(wd - b.weekday()) % 7), likely=True)
    return out


def parse(text: str) -> dict:
    """كل ما نفهمه من النص الملصوق. clean هو ما يُحفظ نصًا للادّعاء."""
    original = text or ""
    msgs = whatsapp_messages(original)
    body = "\n".join(m["body"] for m in msgs) if msgs else original
    clean, removed = clean_text(body)
    wa = None
    if msgs:
        first = next((m for m in msgs if m["time"]), msgs[0])
        wa = {"sender": first["sender"], "time": first["time"].isoformat() if first["time"] else None,
              "messages": len(msgs), "senders": list(dict.fromkeys(m["sender"] for m in msgs))[:10]}
        removed.insert(0, "ترويسة واتساب (الوقت والمرسل)")
    links = extract_links(clean)
    if links:  # الروابط تُحفظ منفصلة (روابطَ للمصدر)، ولا تبقى داخل جملة الادّعاء؛ الأصل محفوظ كما هو
        clean = strip_links(clean)
        removed.append("الروابط (محفوظة منفصلة)")
    first_seen = next((m["time"] for m in msgs if m["time"]), None)
    # «Forwarded many times» علامة انتشار: تُحذف من النص وتبقى معلومة (لماذا اخترناها، إحصاء المنصات، أولوية التحقق)
    fwd = bool(re.search(r"forwarded many times|(?:التوجيه|توجيهها|توجيهه)\s+(?:عدة|عده)\s+مرات|(?:التوجيه|توجيهها|توجيهه)\s+كثير|"
                         r"معاد توجيهها\s+(?:عدة|عده|كثير)", original, re.I))
    from marsad.text import dialect_tag, is_arabizi

    return {"forwarded_many": fwd, "original": original, "clean": clean, "links": links, "phones": extract_phones(clean),
            "dates": extract_dates(clean), "amounts": extract_amounts(clean), "whatsapp": wa, "removed": removed,
            "relative": relative_dates(clean, first_seen), "first_seen": first_seen,
            "arabizi": is_arabizi(clean), "dialect": dialect_tag(clean),
            "has_media": MEDIA_NOTE in removed or "إشارة وسائط محذوفة" in removed}


_GREETING = re.compile(r"^\s*(?:السلام عليكم(?:\s+ورحمة الله(?:\s+وبركاته)?)?|مرحبا|مساء الخير|صباح الخير|يا جماعة|يا جماعه|"
                       r"يا شباب|اخواني|إخواني|عاجل|هام|مهم|خبر عاجل|بالفيديو|شاهد|متداول)\s*[:،,.!\-–—]*\s*", re.I)
_SHARE_CALL = re.compile(r"(?:انشر(?:وها|وا|ها)?|شارك(?:وها|وا)?|عمم(?:وها|وا)?|ارسل(?:وها)?|أرسل(?:وها)?|وزع(?:وها)?)"
                         r"(?:\s+(?:قبل|لكل|للجميع|لأكبر|حتى|على)\s*[^.!؟\n]*)?", re.I)
_HASHTAG = re.compile(r"#[\w_]+")


def checkable_sentence(text: str) -> str:
    """«جملة قابلة للتحقق» مقترحة من منشور فوضوي (قواعد، دون محرك): دون التحية والبادئة ودعوات النشر والوسوم والرموز
    التعبيرية، وأول جملة فيها فعل أو رقم أو مكان. الصحفي يقبلها أو يعدّلها. فارغة إن لم يتغير شيء يُذكر."""
    t = clean_text(text or "")[0]
    t = strip_links(t)
    t = _EMOJI.sub(" ", _HASHTAG.sub(" ", t))
    for _ in range(3):
        t2 = _GREETING.sub("", t)
        if t2 == t:
            break
        t = t2
    t = _SHARE_CALL.sub(" ", t)
    parts = [" ".join(p.split()).strip(" -–—:،,.!") for p in re.split(r"(?<=[.!؟?])\s+|\n+", t)]
    parts = [p for p in parts if len(p.split()) >= 3]
    if not parts:
        return ""
    from marsad import worthiness

    best = max(parts, key=lambda p: (worthiness.score(p)["score"], -parts.index(p)))
    best = best[:300]
    return best if best and best != " ".join((text or "").split()) else ""


def strip_links(text: str) -> str:
    """النص دون الروابط، بمسافات مرتبة. «شاهد الفيديو: https://… » ← «شاهد الفيديو»."""
    t = _URL.sub(" ", text)
    lines = [" ".join(ln.split()).strip(" :-–—|") for ln in t.split("\n")]
    return "\n".join(ln for ln in lines if ln).strip()


def looks_like_whatsapp(text: str) -> bool:
    return bool(whatsapp_messages(text)) or any(rx.search(text) for rx, _ in NOISE[:3])
