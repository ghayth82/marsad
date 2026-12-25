"""تجهيل حالة حقيقية قبل أن تصير تمرينًا: أسماء الأشخاص والجهات، الهواتف، أرقام الهوية، البريد، الحسابات، والروابط.

القواعد محلية (دون محرك ولا اتصال)، فقد يفوتها اسم: لذلك لا يُنشر التمرين قبل أن يراجعه المدرّس، وتُبرز له
شاشة المراجعة ما يُشتبه أنه بقي (`leftovers`).
لا يُحفظ أي اسم أصلي مع التمرين؛ يُحفظ عدد ما جُهّل من كل نوع فقط.

المطابقة تجري على نسخة دون حركات (تُوحَّد فيها الهمزات والتاء المربوطة عند البحث)، أما الاستبدال فعلى النص الأصلي:
فتبقى حركات ما لم يُجهَّل كما كتبها صاحبها.
الألقاب والمناصب العامة («العقيد»، «الوزير»، «الناطق باسم») تبقى ظاهرة، ويُستبدل الاسم الشخصي بعدها وحده.
"""

from __future__ import annotations

import re
import unicodedata

from marsad.analysis.core import extract_entities
from marsad.text import normalize_ar

LETTERS = ["أ", "ب", "ج", "د", "هـ", "و", "ز", "ح", "ط", "ي", "ك", "ل", "م", "ن", "س", "ع", "ف", "ص", "ق", "ر"]
PLACEHOLDER = {"person": "الشخص", "org": "الجهة"}
_MARKS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ‌-‏]")
_AR = "ء-ي"
_DIGIT = "[0-9٠-٩۰-۹]"

# ---------- الأرقام والروابط ----------
# هاتف: ‎+962 7 9123 4567 / 0791234567 / ٠٧٩١٢٣٤٥٦٧ / (06) 520-0230. النقطة بعده نهاية جملة لا جزء منه.
PHONE = re.compile(rf"(?<![0-9A-Za-z٠-٩۰-۹+])(?<!{_DIGIT}[.,])(?:\+|00)?(?:{_DIGIT}[\s\-–()]{{0,2}}){{6,15}}{_DIGIT}(?![0-9A-Za-z٠-٩۰-۹])(?![.,]{_DIGIT})")
def _years_run(g: str) -> bool:
    """سلسلة سنوات بين 1990 و2100 بشرطات («الفترة 2019-2020-2021»)."""
    parts = [p for p in re.split(r"\s*[-–/]\s*", g.strip()) if p]
    if len(parts) < 2:
        return False
    tr = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
    try:
        ys = [int(p.translate(tr)) for p in parts]
    except ValueError:
        return False
    return all(len(p) == 4 and 1990 <= y <= 2100 for p, y in zip(parts, ys))


_PHONE_START = re.compile("^\\(?(?:\\+|00|[0٠۰]|962|٩٦٢)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://|www\.)\S+?(?=[.,،؛:!؟?)»\]]*(?:\s|$))", re.I)
# معرّفات تُحذف دائمًا: رقم حساب دولي (IBAN)، جواز سفر بحرف ثم أرقام، رقم بطاقة، لوحة سيارة بعد كلمة تدل عليها
IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?(?![A-Za-z0-9])")
PASSPORT = re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,2}\d{6,9}(?![A-Za-z0-9])")
PLATE = re.compile(rf"(?:لوحة|لوحه|نمرة|نمره|رقم السيارة|رقم السياره|رقم المركبة|رقم المركبه|plate)[^0-9٠-٩\n]{{0,20}}({_DIGIT}{{1,3}}\s*[-–/]\s*{_DIGIT}{{3,6}})", re.I)
HANDLE = re.compile(r"(?<![A-Za-z0-9_@.])@[A-Za-z0-9_.ء-ي]{2,40}")
# الأرقام والمبالغ تبقى: «15000 دينار»، «2019-2020»
_UNIT_AFTER = re.compile(r"^\s*(?:%|٪|دينار|دولار|ريال|يورو|درهم|جنيه|ليرة|شخص|طن|لتر|متر|كيلو|مليون|مليار|ألف|الف)")


def _digits(s: str) -> int:
    return sum(c.isdigit() for c in s)


def _norm(w: str) -> str:
    """توحيد الكلمة للمطابقة، مع حفظ الألف المقصورة في آخرها: «على» حرف و«علي» اسم."""
    n = normalize_ar(w)
    return n[:-1] + "ى" if w.endswith("ى") and n.endswith("ي") else n


# ---------- قوائم الأسماء ----------
_GIVEN_M = """محمد أحمد محمود مصطفى علي عمر عثمان خالد خليل إبراهيم اسماعيل إسماعيل يوسف يعقوب موسى عيسى سليمان سلمان داود
حسن حسين حسام حمزة طارق زياد زيد ماهر مازن معاذ معتز منذر مهند نضال نادر ناصر نبيل هاني هشام وائل وليد ياسر ياسين يحيى
بلال جمال جهاد رامي رائد سامي سامر سعد سعيد سيف شادي صالح صلاح عادل عامر عمار عماد عصام غازي غيث فادي فارس فراس فهد فيصل
قاسم كريم كمال لؤي ليث مجدي مراد مالك منصور مؤيد نايف نزار هيثم أنس أسامة أيمن أشرف أكرم أمجد إياد باسم باسل بشار بكر
ثامر جعفر جميل حاتم حازم حمدي خلدون راشد رشيد رياض زكريا سفيان سلامة سليم شريف صخر صهيب ضياء طلال عاطف عبيدة عدنان عزام
علاء عوني غسان فؤاد فتحي قصي لطفي ماجد مأمون محسن مروان مصعب معن مفلح ممدوح منير مهدي نائل نشأت نعيم هادي همام وسام وصفي
يزن أنور إيهاب بسام تامر توفيق ثائر جلال حكم خضر رافع ربيع رضا زهير سالم سمير شاكر صابر صفوان طاهر ظافر عارف عاصم عبيد
عزيز عوض فايز فخري فرج قيس كامل لبيب مخلد مشعل مفيد مهيب ناجي نصر هايل وجدي يونس عبدالله عبدالرحمن عبدالعزيز عبدالكريم
جاد عطا عبدالرحيم عبدالحميد عبدالمجيد عبدالسلام عبدالناصر عبدالفتاح عبدالقادر عبدالحليم عبدالمنعم عبدالإله عبدالباسط عبدالرزاق
عبدالهادي عبدالوهاب عبدالحكيم عبدالغني عبدالرؤوف عبدالجبار عبدالمطلب سلطان تيسير هزاع عودة ضيف نوفل منتصر مجد""".split()
_GIVEN_F = """فاطمة عائشة خديجة مريم زينب سارة سلمى ليلى ليلى هند رنا رانيا رزان رهف ريم ريما رغد رشا روان رولا سناء سهى
سوسن سماح سمر سمية شيماء صفاء عبير عفاف علا غادة غدير فرح لينا لمى لانا ميس مي مها منى ميساء نادية نجلاء نسرين نور نوال
هبة هالة هيا هيفاء وعد ولاء ياسمين أسماء آمنة أريج إسراء آلاء بشرى بيان تسنيم تغريد جمانة حلا حنان دانة دعاء دينا ديما
رحاب رقية رنيم روند زهرة سجى سلام سهير شذى شهد صبا ضحى عرين عهد غدير لبنى لميس مرام ملك منار ميار نهى نورا هديل هدى
وفاء يارا إيمان أمل إيناس جنى جود حنين خلود دلال ربى سديل سيرين عبلة لجين مجد ندى نهلة
ليندا نادين نادين رندة رندا ريتا رنده لارا تالا تولين جوري جوليا ماريا ميرا ميرنا نانسي نتالي ناتالي هيفا هنادي هيام وداد
سوزان سونيا سهام سميرة سلوى سعاد زينة زين رفيف روان رهام رحمة دارين ديالا ديانا تمارا تهاني بتول بسمة براءة آية اية
أروى أسيل أنسام أنوار إسلام إلهام أفنان إخلاص ابتسام اعتماد أحلام آسيا آمال بثينة جميلة جيهان حياة حنان خولة دعد ربا
رجاء رحاب رغدة رولا ريهام زهراء سارا سحر سلمى سمارة شروق شيرين صفية ضياء عائدة عزة عفراء علياء غدير غرام فداء فدوى فريال
فيروز كوثر لطيفة لمياء ليلى مايا منال منيرة مياسة ناديا نجوى نسرين نعمة نهاد هالة هبه وجدان ولاء يسرى يمنى""".split()
_GIVEN_FOREIGN = """جون جورج مايكل ديفيد دافيد بيتر جيمس روبرت توماس ويليام وليام مارك بول ستيفن كريستوفر دانيال أندرو جاك هاري
سارة ماري ماريا آنا آن إيما إليزابيث جينيفر جيسيكا لورا كاثرين إميلي صوفيا أوليفيا كيت لوسي جوليا هيلين
أليكس ألكسندر ريتشارد تشارلز جوزيف دونالد ستيف ستيفاني كيفن براين إدوارد فرانك هنري أنطوان أنطونيو بيار بيير جان
كريستين كارولين نيكول ميشيل ميشال سيلين كلير فرانسوا لويس ماركو باولو لوكا أحمدوف إيفان أولغا ناتاشا تانيا سفيتلانا""".split()
GIVEN = {_norm(w) for w in _GIVEN_M + _GIVEN_F + _GIVEN_FOREIGN}
# أسماء هي كلمات شائعة أيضًا: لا تُعدّ اسمًا وحدها، بل حين يتبعها اسم آخر أو يسبقها لقب
AMBIG = {_norm(w) for w in """باسم أمل نور سلام جميل كريم سعيد منى فرح هدى رحمة عادل أمين حسن صالح فاضل نبيل رشيد عزيز وفاء
إيمان ثامر مجد ملك عهد وعد بيان دعاء ندى ضحى شذى صبا سلامة كامل فايز ناصر سالم منصور مالك قاسم ماجد شاكر صابر طاهر عارف
هادي نصر فرج عوض شريف سليم سامي مفيد ناجي منير ربيع جود جنى حنان دلال حلا زهرة شهد هبة هالة سمر بشرى عبير رضا علا
مي آن جون كيت ماري بول مارك جاك حياة رحمة جميلة زين آية اية إسلام رجاء أحلام آمال براءة نعمة عزة غرام شروق كوثر لطيفة
وداد سحر دعد ضياء فداء حكم أنوار ابتسام إخلاص اعتماد إلهام سلوى سعاد بسمة حنين أمجد""".split()}
FEMALE = {_norm(w) for w in _GIVEN_F} - {_norm(w) for w in _GIVEN_M}
# ألقاب ورتب ومهن تسبق الاسم: تبقى ظاهرة ويُجهَّل ما بعدها («الفريق» خارجها: «ما وجده الفريق أثناء…»)
TITLES = {_norm(w) for w in """العقيد العميد اللواء الرائد النقيب الملازم المقدم الرقيب العريف الجندي الشيخ الشيخة
الدكتور الدكتورة د المهندس المهندسة المحامي المحامية الأستاذ الأستاذة الحاج الحاجة السيد السيدة الآنسة النائب النائبة العين
الكابتن الصحفي الصحفية الناشط الناشطة الإعلامي الإعلامية المواطن المواطنة الطالب الطالبة المعلم المعلمة الطبيب الطبيبة
الممرض الممرضة القاضي القاضية المستشار المستشارة الفنان الفنانة المدون المدونة اللاعب اللاعبة الشاب الشابة الطفل الطفلة
السفير السفيرة الوزير الوزيرة المدير المديرة الرئيس الرئيسة المحافظ الناطق المتحدث""".split()}
ROYAL = {_norm(w) for w in "الملك الملكة الأمير الأميرة ولي".split()}  # الشخصيات العامة العليا تبقى ظاهرة
_KUNYA = {"ابو", "ابي", "ام", "ابا"}
_IBN = {"بن", "ابن", "بنت"}
_PLACES_AFTER_ABU = {_norm(w) for w in "ظبي علندا نصير السوس عيشه".split()}
# كلمات لا تكون جزءًا من اسم (حروف، أفعال القول الشائعة، ظروف)
COMMON = {_norm(w) for w in """في من على إلى الى عن مع أن إن ان قد اليوم أمس يوم الذي التي الذين هذا هذه ذلك تلك وقال قال قالت
وقالت أكد أكدت وأكد بأن و إنه انه لن لا لم ليس ليست ما كما بعد قبل خلال عند منذ حول بشأن ثم أو او بل لكن هو هي هم كان كانت
يكون صرح صرحت أعلن أعلنت نفى نفت نشر نشرت كتب كتبت ذكر ذكرت أضاف أضافت أوضح أوضحت علق علقت رد ردت طلب طلبت أرسل أرسلت
وصل وصلت عبر حسب بحسب نحو أيضا ايضا جدا فقط كل بعض غير عبر عام شهر أسبوع اسبوع ساعة دقيقة مساء صباح ظهر لدى لديه لها له
لدينا لديها لديهم لدينا إنها انها إنهم ونشر وكتب ونقل نقل نقلت تواصل اتصل اتصلنا تواصلنا الذي سابق جديد قديم رسمي رسمية مكتب مكتبه حسابه
آخر اخر أخرى اخرى آخرون نفسه نفسها ذاته ذاتها شارك شاركت شاركها نشرها نشره نشرن أمس امس غدا صباحا مساء الآن الان هنا هناك
واحد واحدة اثنان اثنين اثنتان ثلاث ثلاثة أربع أربعة خمس خمسة ست ستة سبع سبعة ثمان ثمانية تسع تسعة عشر عشرة
عن عند حين بينما كذلك لأن لان فإن وإن ولكن لكنه لكنها إذ إذا اذا لو حتى رغم سوى عبر أي اي أحد احد كلا جميع معظم أكثر""".split()}
# مناصب وصفات تأتي بعد الاسم أو بدله: لا تكون جزءًا من اسم شخص («عبد الله النسور رئيس وزراء سابق»)
ROLE_WORDS = {_norm(w) for w in """رئيس رئيسة وزير وزيرة وزراء الوزراء نائب نائبة نواب مدير مديرة عام عامة سابق سابقة الأسبق الاسبق السابق السابقة
الحالي الحالية حالي أمين امين ناطق متحدث سفير قائد عضو عضوة رئيسا وزيرا مديرا نائبا موظف موظفة مسؤول مسؤولة مسؤولو مستشار مستشارة
صاحب صاحبة مالك مالكة طالب طالبة معلم معلمة طبيب طبيبة مواطن مواطنة شاب شابة رجل امرأة سيدة طفل طفلة والد والدة ابنة""".split()} - {"مالك", "امين"}
# كلمات معرّفة شائعة لا تُعدّ اسم عائلة وحدها
COMMON_DEF = {_norm(w) for w in """الطاقة الصحة التربية التعليم الداخلية الخارجية العمل المالية الإعلام الاعلام الثقافة الزراعة
المياه النقل الاتصالات العدل الأوقاف الشباب السياحة البيئة الصناعة التجارة الدفاع الحكومة الوزارة الوزراء الأمن العام الوطني
الرسمي الرسمية الأول الثاني الثالث الكبير الصغير الجديد القديم الأردنية الأردني المملكة الأسبوع الشهر اليوم الماضي المقبل
الحالي التالي السابق الخبر الرسالة الصورة الفيديو المجموعة الناس المواطنين المستشفيات المدارس الجامعة الشركة
المطعم المحل المصنع المدرسة البيت المنزل السيارة المستشفى الشارع الحي القرية المدينة العمارة الشقة الأرض المزرعة البقالة
الصفحة الحساب الموقع المنشور التسجيل المقطع المقال التقرير القرار البيان الطريق الحادث الحريق السوق الدكان المخبز الفرن
المكتب العيادة الصيدلية الفندق النادي المسجد الكنيسة الملعب الباص التاكسي الشاحنة العائلة العشيرة الجيران الحارة""".split()}
_BISM_PREV = {_norm(w) for w in "حساب صفحة موقع قناة مجموعة منشور رسالة الناطق المتحدث ناطق متحدث حسابا صفحه ينشر نشر تحدث".split()}
# جهات: الكلمة التي تبدأ بها، وما يليها من كلمات معرّفة («مجموعة المناصير»، «جمعية الأمل الخيرية»)
_ORG_HEADS = {_norm(w) for w in """وزارة هيئة مؤسسة شركة جامعة بلدية دائرة مجلس نقابة حزب بنك البنك سلطة مديرية جمعية مركز
مستشفى مدرسة منظمة مجموعة مصنع مطعم فندق عائلة عشيرة قبيلة اتحاد نادي مختبر صيدلية مكتبة""".split()}
_ORG_FREE = {_norm(w) for w in "شركة بنك مطعم فندق مصنع مجموعة صيدلية".split()}  # قد يتبعها اسم غير معرّف: «شركة زين»
_FAMILY_ORGS = {_norm(w) for w in "عائلة عشيرة قبيلة".split()}
_ORG_GENERIC = {_norm(w) for w in "الحكومة الحكومه الديوان المؤسسة".split()}
_FAMILY_HEADS = {"ال"}  # «آل فلان» تُوحَّد «ال» بعد إزالة المد
_LATIN_PARTICLES = {"bin", "ibn", "al", "el", "abu", "de", "da", "van", "von", "der", "la", "le", "di", "du", "bint"}
_LATIN_TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "sir", "captain", "col", "gen", "sheikh"}

_TOKEN = re.compile(rf"[{_AR}]+|[A-Za-z][A-Za-z'’\-]*")
_PROCLITIC = ("وب", "ول", "وك", "فب", "فل", "و", "ف", "ب", "ل", "ك")


def _strip(text: str) -> tuple[str, list[int]]:
    """النص دون حركات وتطويل (وبتوحيد NFKC)، مع موضع كل حرف في الأصل."""
    out, idx = [], []
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKC", ch):
            if not _MARKS.match(c):
                out.append(c)
                idx.append(i)
    return "".join(out), idx


def prep(text: str) -> str:
    return _strip(text or "")[0]


def _base(n: str) -> str:
    """الكلمة الموحّدة دون حرف عطف أو جر ملتصق، إن كانت بعده اسمًا معروفًا أو لقبًا أو كلمة جهة: «وسامي»، «للعقيد»، «لشركة»."""
    known = GIVEN | TITLES | _ORG_HEADS | _KUNYA | _IBN
    if n in known:
        return n
    for p in _PROCLITIC:
        if n.startswith(p) and len(n) - len(p) >= 2:
            rest = n[len(p):]
            if rest in known:
                return rest
            if rest.startswith("ل") and ("ا" + rest) in known:  # «للعقيد» = ل + «العقيد»
                return "ا" + rest
    if n.startswith("لل") and ("ا" + n[1:]) in known:
        return "ا" + n[1:]
    return n


def _is_def(n: str) -> bool:
    return n.startswith("ال") and len(n) > 3


def _verbish(n: str) -> bool:
    """كلمة نكرة تبدو فعلًا («يعمل»، «تقول»، «سيصل»، «شاركها»، «نشروا») فلا تدخل الاسم."""
    if n in GIVEN:
        return False
    if (n[:1] in ("ي", "ت", "ن") and len(n) <= 6) or n.startswith(("سي", "ست", "سن")):
        return True
    # ماضٍ متصل بضمير أو واو الجماعة: «شاركها»، «نشرهم»، «كتبوا»، «قالتا»
    return len(n) >= 4 and n.endswith(("ها", "هم", "هن", "وا", "تا", "كم", "تم", "تن"))


# أسماء مركّبة: «نور الدين»، «صلاح الدين»، «عطا الله»؛ و«بني/آل» تسبق اسم العائلة: «بني عطا»، «آل الشريف»
_COMPOUND_TAIL = {"الدين", "الله"}
_TRIBE = {"بني", "بنو", "ال"}


class _Tok:
    __slots__ = ("s", "e", "w", "n", "b", "latin")

    def __init__(self, m: re.Match):
        self.s, self.e, self.w = m.start(), m.end(), m.group(0)
        self.latin = self.w[0].isascii()
        self.n = self.w.lower() if self.latin else _norm(self.w)
        self.b = self.n if self.latin else _base(self.n)


def _tokens(s: str) -> list[_Tok]:
    return [_Tok(m) for m in _TOKEN.finditer(s)]


def _adjacent(s: str, a: _Tok, b: _Tok) -> bool:
    """كلمتان متتاليتان بمسافة فقط (لا فاصلة ولا نقطة بينهما)."""
    return s[a.e:b.s].strip() == "" and "\n" not in s[a.e:b.s]


def _take_person(s: str, toks: list[_Tok], i: int, first_any: bool = False) -> int:
    """يمتد الاسم من الكلمة i: الاسم الأول (أو المركّب «عبد الله» و«نور الدين»، أو الكنية «أبو أحمد»)، ثم اسم الأب والجد،
    و«بن/ابن» وما بعدها، و«أبو/بني/آل فلان» عائلةً، ثم اسم العائلة المعرّف أو النكرة غير الفعلية.
    يقف عند الأفعال والحروف وكلمات المناصب، فلا يأكل كلمة ليست من الاسم. يُرجع نهاية الاسم (حصريًا)، أو i إن لم يكن اسمًا."""
    n = len(toks)

    def nxt(k):
        return k + 1 < n and not toks[k + 1].latin and _adjacent(s, toks[k], toks[k + 1])

    def tribe(k):  # «بني عطا»، «آل الشريف» عند الكلمة k
        w = toks[k]
        return (w.n in ("بني", "بنو") or (w.n == "ال" and s[w.s:w.e] == "آل")) and nxt(k) and toks[k + 1].n not in COMMON

    t = toks[i]
    if t.latin or t.n in COMMON or t.n in ROLE_WORDS and t.b not in GIVEN:
        return i
    if t.n == "باسم" and i and toks[i - 1].n in _BISM_PREV:
        return i  # «حساب باسم فادي»: «باسم» هنا «بـ + اسم» لا اسم علم
    j = i
    if t.b == "عبد" and nxt(j):
        j += 1
    elif t.b in _KUNYA:
        if not nxt(j) or toks[j + 1].n in COMMON or toks[j + 1].n in _PLACES_AFTER_ABU:
            return i
        if t.b == "ام" and toks[j + 1].n not in GIVEN:
            return i  # «صحيح أم خطأ»: «أم» هنا حرف
        j += 1
    elif _is_def(t.n) and not first_any and t.b not in GIVEN:
        return i
    elif not first_any and t.b not in GIVEN:
        return i
    if nxt(j) and toks[j + 1].n in _COMPOUND_TAIL and t.b not in _KUNYA:
        j += 1  # «نور الدين»، «عطا الله»: الاسم الأول كلمتان
    parts = j - i + 1
    while nxt(j) and parts < 6:
        w = toks[j + 1]
        if w.n != w.b and w.n.startswith("و") and w.b in GIVEN:
            break  # «نادين وجود»: الواو عطف لاسم ثانٍ، لا جزء من الاسم
        if tribe(j + 1):
            j += 2  # «بني عطا» اسم العائلة وبه ينتهي الاسم
            break
        if w.n in COMMON or w.n in TITLES or w.n in _ORG_HEADS or w.n in ROYAL or (w.n in ROLE_WORDS and w.n not in GIVEN):
            break
        if w.n in _IBN and nxt(j + 1):
            j += 2
            if toks[j].n == "عبد" and nxt(j):
                j += 1
            parts += 2
            continue
        if w.n in ("ابو", "ابي") and nxt(j + 1) and toks[j + 2].n not in COMMON and not _verbish(toks[j + 2].n):
            j += 2  # «يزن أبو رمان»: الكنية هنا اسم العائلة، وبها ينتهي الاسم
            break
        if w.n == "عبد" and nxt(j + 1):
            j += 2
            parts += 2
            continue
        if w.n in _COMPOUND_TAIL:
            j += 1  # «محمد نور الدين»
            parts += 1
            continue
        if w.n in GIVEN:
            j += 1
            parts += 1
            continue
        if w.n.startswith(("لل", "بال", "وال", "فال", "كال")) or (t.b in _KUNYA and not _is_def(w.n)):
            break
        if _is_def(w.n):
            if w.n in COMMON_DEF:
                break
            j += 1
            break  # بعد اسم العائلة المعرّف ينتهي الاسم
        if len(w.n) >= 3 and not _verbish(w.n) and not (j == i and t.b in AMBIG and not first_any):
            j += 1  # اسم عائلة نكرة («أونيل»، «غزالة») ينهي الاسم؛ لا بعد اسم هو كلمة شائعة («أمل كبير»)
        break
    if j == i and t.b in GIVEN and t.b in AMBIG and not first_any:
        return i  # «أمل» وحدها كلمة لا اسم
    if j == i and t.b in _KUNYA:
        return i
    return j + 1


def _take_latin(s: str, toks: list[_Tok], i: int) -> int:
    """اسم بحروف لاتينية: كلمتان أو أكثر تبدأ كل منهما بحرف كبير (O'Neil، bin، al- بينها)، أو كلمة بعد Mr/Dr."""
    n = len(toks)
    t = toks[i]
    if not t.latin:
        return i
    titled = t.n.rstrip(".") in _LATIN_TITLES
    k = i + 1 if titled else i
    j = k
    caps = 0
    while j < n and toks[j].latin and (j == k or _adjacent(s, toks[j - 1], toks[j]) or s[toks[j - 1].e:toks[j].s] in (". ", ".")):
        w = toks[j].w
        if w[0].isupper() and any(c.islower() for c in w):
            caps += 1
            j += 1
        elif w.lower().rstrip("-") in _LATIN_PARTICLES and j + 1 < n and toks[j + 1].latin:
            j += 1
        else:
            break
    while j > k and toks[j - 1].w.lower().rstrip("-") in _LATIN_PARTICLES:
        j -= 1
    if caps >= 2 or (titled and caps >= 1):
        return j
    return i


# جهات عامة (وزارات وهيئات ودوائر ومجالس وبلديات وجامعات ونقابات): لا تُجهَّل في الحالات التدريبية، فهي ليست أشخاصًا عاديين
# (قرار 24 ديسمبر). تُجهَّل الجهات الخاصة التي قد تدل على أفراد: الشركات والمطاعم والعائلات والمستشفيات والمدارس وغيرها.
PUBLIC_ORG_HEADS = {_norm(w) for w in """وزارة وزاره هيئة دائرة مجلس بلدية أمانة امانة سلطة مديرية نقابة حزب جامعة محافظة
مؤسسة البنك اتحاد""".split()}
_LATIN_ORG = {"corp", "corp.", "inc", "inc.", "ltd", "ltd.", "llc", "co", "co.", "company", "group", "bank", "university", "ministry",
              "news", "agency", "foundation", "association", "institute", "network", "tv", "media", "press", "times", "post"}
# أسماء الشخصيات العامة العليا تبقى ولو جاءت دون لقب
_ROYAL_NAMES = [_norm(x) for x in ("عبدالله الثاني", "عبد الله الثاني", "الحسين بن طلال", "الحسين بن عبدالله", "الحسين بن عبد الله",
                                     "رانيا العبدالله", "الحسن بن طلال")]


def _royal_at(s: str, toks: list[_Tok], i: int) -> int:
    """نهاية اسم ملكي يبدأ عند الكلمة i (حصريًا)، أو i."""
    for name in _ROYAL_NAMES:
        ws = name.split()
        if i + len(ws) <= len(toks) and all(toks[i + k].b == ws[k] or toks[i + k].n == ws[k] for k in range(len(ws))):
            end = i + len(ws)
            while end < len(toks) and toks[end].n in _IBN | {"الحسين", "طلال", "عبدالله", "الثاني"} and _adjacent(s, toks[end - 1], toks[end]):
                end += 1
            return end
    return i


_OFFICE = {_norm(w) for w in "وزير وزيرة مدير مديرة رئيس رئيسة محافظ سفير سفيرة أمين نائب نائبة قائد مساعد".split()}


def _title_before(s: str, toks: list[_Tok], i: int) -> str:
    """اللقب أو المنصب قبل الاسم: «الدكتور فراس» ← الدكتور؛ «وزير الصحة فراس» ← وزير."""
    if i and toks[i - 1].b in TITLES and _adjacent(s, toks[i - 1], toks[i]):
        return toks[i - 1].b
    for k in range(i - 1, max(-1, i - 4), -1):
        if not _adjacent(s, toks[k], toks[k + 1]):
            break
        if toks[k].b in _OFFICE:
            return "ال" + toks[k].b
        if not _is_def(toks[k].n):
            break
    return ""


def _find(text: str) -> list[tuple[str, str, str]]:
    """(النوع، الاسم كما كُتب دون حركات، اللقب الذي سبقه أو فارغ) من نص واحد، بالقواعد."""
    s = prep(text)
    toks = _tokens(s)
    out: list[tuple[str, str, str]] = []
    last_person_end = -1  # موضع آخر كلمة من آخر اسم شخص: «ليندا ونادين وجود» أسماء متعاطفة
    public_spans: list[str] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        end = i
        if t.latin:
            end = _take_latin(s, toks, i)
            if end > i:
                st = i + 1 if t.n.rstrip(".") in _LATIN_TITLES else i
                ws = [toks[k].n for k in range(st, end)]
                kind = "org" if ws[-1] in _LATIN_ORG or (end < len(toks) and toks[end].latin and toks[end].n in _LATIN_ORG) else "person"
                if kind == "org" and end < len(toks) and toks[end].n in _LATIN_ORG and ws[-1] not in _LATIN_ORG:
                    end += 1
                out.append((kind, s[toks[st].s:toks[end - 1].e], t.n.rstrip(".") if st > i else ""))
                last_person_end = end - 1 if kind == "person" else -1
                i = end
                continue
            i += 1
            continue
        r_end = _royal_at(s, toks, i)
        if r_end > i:
            i = r_end
            continue
        # لقب أو رتبة: الاسم بعده (ولو لم يكن في قائمة الأسماء)
        if t.b in TITLES and i + 1 < len(toks) and _adjacent(s, t, toks[i + 1]):
            k = i + 1
            # «المتحدث باسم وزارة …» و«الناطق الرسمي»: المنصب لا يتبعه اسم مباشرة
            end = (_take_person(s, toks, k, first_any=True)
                   if toks[k].n not in COMMON and toks[k].n != "باسم" and not _is_def(toks[k].n) and toks[k].n not in ROLE_WORDS else k)
            if end > k:
                out.append(("person", s[toks[k].s:toks[end - 1].e], t.b))
                last_person_end = end - 1
                i = end
                continue
        # جهة
        if t.b in _ORG_HEADS and i + 1 < len(toks) and _adjacent(s, t, toks[i + 1]) and not toks[i + 1].latin:
            j = i + 1
            words = 0
            while j < len(toks) and words < 4 and not toks[j].latin and _adjacent(s, toks[j - 1], toks[j]):
                w = toks[j]
                if w.n in ROYAL and j + 1 < len(toks) and not toks[j + 1].latin and _adjacent(s, w, toks[j + 1]):
                    j += 2  # «مستشفى الأمير حمزة»
                    words += 2
                    continue
                if w.n in COMMON or w.n in TITLES or w.n in ROYAL or (w.n in COMMON_DEF and t.b not in PUBLIC_ORG_HEADS) or (words and t.b in _FAMILY_ORGS):
                    break  # «عائلة الطراونة الخبر»: العائلة كلمة واحدة، و«الخبر» ليس من الاسم
                if _is_def(w.n) or w.n.startswith(("وال", "لل")) and words or (words == 0 and t.b in _ORG_FREE and not _verbish(w.n)):
                    j += 1
                    words += 1
                    continue
                break
            if words:
                start = t.s + (len(t.w) - len(t.b) if t.b != t.n and len(t.b) < len(t.w) else 0)
                if t.b not in PUBLIC_ORG_HEADS:
                    out.append(("org", s[start:toks[j - 1].e], ""))
                else:  # الجهات العامة تبقى ظاهرة
                    public_spans.append(normalize_ar(s[start:toks[j - 1].e]))
                i = j
                last_person_end = -1
                continue
        # آل فلان (عائلة)
        if t.n == "ال" and i + 1 < len(toks) and _adjacent(s, t, toks[i + 1]) and s[t.s:t.e] == "آل":
            out.append(("org", s[t.s:toks[i + 1].e], ""))
            i += 2
            continue
        if t.b in ROYAL:  # «الملك عبدالله الثاني»: الشخصيات العامة العليا تبقى، ولا يُعدّ ما بعدها اسمًا مجهولًا
            r0 = i
            i += 1
            while i < len(toks) and not toks[i].latin and toks[i].n not in COMMON and _adjacent(s, toks[i - 1], toks[i]) and i - r0 < 5:
                i += 1
            continue
        # اسم معطوف على اسم قبله: «ليندا ونادين وجود»، «سامي وأمل»
        coord = (last_person_end == i - 1 and t.n != t.b and t.n.startswith("و") and t.b in GIVEN and i > 0
                 and s[toks[i - 1].e:t.s].strip() in ("", "،", ","))
        end = _take_person(s, toks, i, first_any=coord)
        if end > i:
            st = t.s + (len(t.w) - len(t.b) if t.b != t.n and len(t.b) < len(t.w) else 0)
            title = _title_before(s, toks, i)
            out.append(("person", s[st:toks[end - 1].e], title))
            last_person_end = end - 1
            i = end
            continue
        # «فلان بن فلان» ولو لم يكن الاسم الأول في القائمة
        if (i + 2 < len(toks) and toks[i + 1].n in _IBN and not _is_def(t.n) and t.n not in COMMON and not toks[i + 2].latin
                and _adjacent(s, t, toks[i + 1]) and _adjacent(s, toks[i + 1], toks[i + 2])):
            end = _take_person(s, toks, i, first_any=True)
            if end > i + 2:
                out.append(("person", s[t.s:toks[end - 1].e], ""))
                last_person_end = end - 1
                i = end
                continue
        i += 1
    for e in extract_entities(s):  # قواعد التحليل العامة تكمّل (الجهات خاصة)
        name = e["name"]
        first = normalize_ar(name.split()[0])
        if first in ROYAL or e["kind"] not in ("person", "org"):
            continue
        if e["kind"] == "person":
            ws = name.split()
            if not ws[0].startswith("ال") and normalize_ar("ال" + ws[0]) in TITLES:
                continue  # «وزير الطاقة»، «مدير التربية»: منصب يبقى ظاهرًا
            while ws and normalize_ar(ws[0]) in TITLES:
                ws = ws[1:]
            if not ws or normalize_ar(ws[0]) in COMMON or ws[0] == "باسم" or any(normalize_ar(w) in _ORG_HEADS for w in ws) or re.match(r"^(وزير|وزيرة|رئيس|رئيسة|مدير|مديرة|محافظ|أمين|امين|الناطق|المتحدث|سفير|قائد)$", ws[0]):
                continue  # «وزير الطاقة»: منصب يبقى ظاهرًا
            if any(_norm(w) in ROLE_WORDS and _norm(w) not in GIVEN for w in ws) or any(_norm(w) in COMMON for w in ws):
                continue  # «وزراء سابق»: صفة ومنصب لا اسم
            if _royal_at(s, _tokens(" ".join(ws)), 0) > 0:
                continue
            name = " ".join(ws)
            nk = _key(name)
            if any(k0 == "person" and (nk.startswith(_key(n0) + " ") or _key(n0).startswith(nk + " ")) for k0, n0, _t in out):
                continue  # امتداد لاسم وجدته القواعد («مهند شحادة كذب»): القواعد أدق في حدود الاسم
        else:
            ws = name.split()
            while len(ws) > 1 and (_norm(ws[-1]) in TITLES or _norm(ws[-1]) in ROYAL or _norm(ws[-1]) in COMMON):
                ws = ws[:-1]  # «وزارة الصحة الدكتور …»: اللقب بداية اسم شخص لا جزء من الجهة
            name = " ".join(ws)
            if normalize_ar(name) in _ORG_GENERIC or len(ws) < 2 and not name.startswith("ال"):
                continue
            if (_base(_norm(ws[0])) in PUBLIC_ORG_HEADS or normalize_ar(ws[0]) in ("الوزاره", "الهيئه", "الحكومه", "الجامعه")
                    or any(normalize_ar(name) in p for p in public_spans)):
                continue  # جهة عامة تبقى
        out.append((e["kind"], name, ""))
    return out


def find_names(text: str) -> list[tuple[str, str]]:
    """(النوع، الاسم كما كُتب دون حركات) من نص واحد، بالقواعد. لا تُرجع الألقاب، بل الاسم الذي بعدها."""
    return [(k, n) for k, n, _t in _find(text)]


def _flex(word: str) -> str:
    """نمط كلمة يتسامح مع الهمزات والتاء المربوطة والألف المقصورة."""
    out = []
    for c in word:
        if c in "اأإآ":
            out.append("[اأإآ]")
        elif c in "ةه":
            out.append("[ةه]")
        elif c in "ىي":
            out.append("[ىي]")
        else:
            out.append(re.escape(c))
    return "".join(out)


def _pattern(name: str) -> re.Pattern:
    """الكلمات بمسافة أو أكثر (و«عبد الله» = «عبدالله»)، وقد يلتصق بها حرف عطف أو جر: «والخرابشة»، «للخرابشة»، «وJohn».
    المجموعة الأولى ما قبل الاسم ويُحفظ، فيصير «للخرابشة» ← «ل«الشخص (أ)»»."""
    words = name.split()
    if words[0][0].isascii():
        body = r"\s+".join(re.escape(w) for w in words)
        return re.compile(rf"(?<![A-Za-z{_AR}])((?:[وفبلك])?)" + body + r"(?![A-Za-z])")
    def body(ws):
        parts = []
        k = 0
        while k < len(ws):
            w = ws[k]
            m = re.match(r"^(عبد|أبو|ابو)(ال.+)$", w)
            if m:
                parts.append(_flex(m.group(1)) + r"\s?" + _flex(m.group(2)))
            elif w == "عبد" and k + 1 < len(ws):
                parts.append(_flex(w) + r"\s?" + _flex(ws[k + 1]))
                k += 1
            else:
                parts.append(_flex(w))
            k += 1
        return r"\s+".join(parts)

    first = words[0]
    if first.startswith("ال") and len(first) > 3:
        # «للخرابشة»: «ل» (محفوظة) + «لخرابشة» (تُستبدل)، فيصير «ل«الشخص (أ)»»
        head = rf"(?:((?:[وف])?(?:[بك])?){body(words)}|((?:[وف])?ل){body([first[1:], *words[1:]])})"
        return re.compile(rf"(?<![{_AR}])" + head + rf"(?![{_AR}])")
    return re.compile(rf"(?<![{_AR}])((?:[وف])?(?:[بلك])?)" + body(words) + rf"(?![{_AR}])")


def _key(name: str) -> str:
    n = normalize_ar(name)
    return re.sub(r"(?<![ء-ي])(عبد|ابو|ابي) (?=ال)", r"\1", n)


def _aliases(kind: str, name: str, persons: list[str]) -> list[str]:
    """اسم العائلة وحده («الخرابشة»، «أبو غزالة»، «Smith»)، والاسم الأول وحده إن لم يشاركه فيه غيره."""
    out = []
    ws = name.split()
    if kind != "person" or len(ws) < 2:
        return out
    last = normalize_ar(ws[-1])
    if ws[0][0].isascii():
        if len(ws[-1]) >= 3:
            out.append(ws[-1])
        return out
    if len(ws) >= 3 and normalize_ar(ws[-2]) in ("ابو", "ابي"):
        out.append(" ".join(ws[-2:]))
    elif (_is_def(last) and len(last) > 4 and last not in COMMON_DEF) or (not _is_def(last) and last not in GIVEN and len(last) >= 4
                                                                          and normalize_ar(ws[-2]) not in _IBN):
        out.append(ws[-1])
    f = normalize_ar(ws[0])
    if f in GIVEN and f not in AMBIG and f not in _KUNYA and sum(1 for p in persons if normalize_ar(p.split()[0]) == f) == 1:
        out.append(ws[0])
    return out


def collect_names(texts: list[str], extra: list[tuple[str, str]] = ()) -> list[tuple[str, str, str]]:
    """(النوع، الاسم، مفتاح صاحبه) من القواعد ومن المعروف سلفًا (المتحدث، الكيانات المرتبطة). الأطول أولًا.
    الاسم الواحد له نوع واحد: إن عُدّ مرة شخصًا ومرة جهة، فالجهة لما بدأ بكلمة جهة، والشخص لغيره.
    الاسم الأول وحده يتبع الاسم الكامل إلا إن سبقهما لقبان مختلفان («الدكتور فراس» غير «الوزير فراس الهواري»)."""
    found: dict[str, tuple[str, str]] = {}
    titles: dict[str, set] = {}

    def add(kind: str, name: str, title: str = ""):
        name = " ".join(prep(name).split()).strip(" .،,:؛")
        k = _key(name)
        if len(k.replace(" ", "")) < 3 or kind not in PLACEHOLDER or k in COMMON or k in TITLES:
            return
        if title:
            titles.setdefault(k, set()).add(title)
        if k in found and found[k][0] != kind:
            head = k.split()[0]
            kind = "org" if head in _ORG_HEADS or head in ("ال",) else "person"
            found[k] = (kind, found[k][1])
            return
        found.setdefault(k, (kind, name))

    for kind, name in extra:
        if name and name.strip():
            for k2, n2, t2 in _find(name) or [(kind, name, "")]:
                add(k2 if k2 == kind else kind, n2, t2)
    for t in texts:
        for kind, name, title in _find(t or ""):
            add(kind, name, title)

    def competing(a: str, b: str) -> bool:
        ta, tb = titles.get(a, set()), titles.get(b, set())
        return bool(ta and tb and not ta & tb)

    # إن وُجد «عامر السرطاوي» فلا حاجة لـ«عامر» وحدها جهةً أو شخصًا مستقلًا: يصير اسمًا مستعارًا للأطول
    persons = [n for kd, n in found.values() if kd == "person"]
    out: list[tuple[str, str, str]] = [(kd, n, k) for k, (kd, n) in found.items()]
    known = set(found)
    for k, (kd, n) in list(found.items()):
        for al in _aliases(kd, n, persons):
            ak = _key(al)
            if ak in known:
                if ak in found and competing(ak, k):
                    continue  # لقبان مختلفان: شخصان مختلفان
                # اسم موجود مستقلًا وهو جزء من اسم أطول: يتبع صاحبه
                out = [(a, b, k if c == ak else c) for a, b, c in out]
            else:
                known.add(ak)
                out.append((kd, al, k))
    # الأسماء القصيرة المستقلة التي هي بداية/نهاية اسم أطول تتبعه («فراس الهواري» ← «الهواري» إن جاءت وحدها)
    keys = {k for _a, _b, k in out}
    final = []
    for kd, n, owner in out:
        if owner == _key(n):
            longer = [k for k in keys if k != owner and (k.endswith(" " + owner) or k.startswith(owner + " ")) and found.get(k, ("",))[0] == kd
                      and not competing(owner, k)]
            if longer and kd == "person":
                owner = sorted(longer, key=len)[0]
        final.append((kd, n, owner))
    return sorted(final, key=lambda x: -len(x[1]))


def _ministry(org_name: str) -> str | None:
    m = re.match(r"^(?:وزارة|وزاره)\s+(.+)$", org_name)
    return m.group(1) if m else None


def label_for(n: int) -> str:
    """الحرف للبديل رقم n (من 0): «أ»…«ر»، ثم «أ أ»، «أ ب»… فلا تظهر أرقام في النص العربي."""
    if n < len(LETTERS):
        return LETTERS[n]
    q, r = divmod(n, len(LETTERS))
    return f"{label_for(q - 1)} {LETTERS[r]}"


_OTHER = re.compile(r"^\s+(?:آخر|اخر|أخرى|اخرى|ثانٍ|ثان|ثاني)(?![ء-ي])")


class Anonymizer:
    """يحفظ لكل اسم بديلًا واحدًا في كل نصوص الحالة، فيبقى «الشخص (أ)» الشخص نفسه في المادة والحل.
    البدائل تُعطى بترتيب الظهور في النصوص."""

    def __init__(self, names: list[tuple]):
        self.names = [(n[0], n[1], n[2] if len(n) > 2 else _key(n[1])) for n in names]
        # «وزير الصحة» يأخذ بديل «وزارة الصحة»: «وزير «الجهة (أ)»»
        extra = []
        for kind, name, owner in self.names:
            port = _ministry(name) if kind == "org" else None
            if port:
                extra.append(("portfolio", port, owner))
        self.names += extra
        self.names.sort(key=lambda x: -len(x[1]))
        self._pats = [(k, n, o, _pattern(n)) for k, n, o in self.names]
        self.map: dict[str, str] = {}
        self.counts = {"person": 0, "org": 0, "phone": 0, "id": 0, "email": 0, "handle": 0, "link": 0}
        self._used = {"person": 0, "org": 0}
        self._handles: dict[str, str] = {}

    def _for(self, kind: str, owner: str) -> str:
        if owner not in self.map:
            n = self._used[kind]
            letter = label_for(n)
            self.map[owner] = f"«{PLACEHOLDER[kind]} ({letter})»"
            self._used[kind] += 1
            self.counts[kind] += 1
        return self.map[owner]

    def __call__(self, text: str) -> str:
        if not text:
            return ""
        s, idx = _strip(text)
        spans: list[tuple[int, int, object]] = []  # (بداية، نهاية، بديل أو (النوع، المالك، البادئة))

        def free(a: int, b: int) -> bool:
            return all(b <= x or a >= y for x, y, _r in spans)

        for m in URL.finditer(s):
            spans.append((m.start(), m.end(), ("link", "[رابط محذوف]")))
        for m in EMAIL.finditer(s):
            if free(m.start(), m.end()):
                spans.append((m.start(), m.end(), ("email", "[بريد محذوف]")))
        for m in HANDLE.finditer(s):
            if free(m.start(), m.end()):
                spans.append((m.start(), m.end(), ("handle", m.group(0))))
        for m in IBAN.finditer(s):
            if free(m.start(), m.end()) and sum(c.isdigit() for c in m.group(0)) >= 8:
                spans.append((m.start(), m.end(), ("id", "[رقم حساب محذوف]")))
        for m in PASSPORT.finditer(s):
            if free(m.start(), m.end()):
                spans.append((m.start(), m.end(), ("id", "[رقم محذوف]")))
        for m in PLATE.finditer(s):
            if free(m.start(1), m.end(1)):
                spans.append((m.start(1), m.end(1), ("id", "[رقم لوحة محذوف]")))
        for m in PHONE.finditer(s):
            g = m.group(0).rstrip(" -–(")
            a, b = m.start(), m.start() + len(g)
            if ")" in g and g.count("(") < g.count(")"):
                if a > 0 and s[a - 1] == "(":
                    a -= 1  # «(202) 555-0147»: القوس الأول جزء من الرقم
                    g = "(" + g
                else:
                    b -= 1
                    g = g[:-1]
            if not free(a, b) or _digits(g) < 7 or _UNIT_AFTER.match(s[b:]) or re.fullmatch(rf"{_DIGIT}{{4}}\s*[-–]\s*{_DIGIT}{{4}}", g):
                continue
            if _years_run(g):  # «2019-2020-2021»: سنوات متتالية لا رقم هاتف
                continue
            latin_ctx = re.search(r"(?:call|phone|tel|mobile|whatsapp|contact|at)\W*$", s[max(0, a - 20):a], re.I)
            if (_PHONE_START.match(g.strip()) and _digits(g) >= 9) or (latin_ctx and _digits(g) >= 7):
                spans.append((a, b, ("phone", "[رقم هاتف محذوف]")))
            elif _digits(g) >= 9 or (_digits(g) >= 7 and re.search(r"(?:هاتف|جوال|موبايل|خلوي|رقم|اتصال|واتس)\S*\s*:?\s*$", s[max(0, a - 25):a])):
                kind = "phone" if re.search(r"(?:هاتف|جوال|موبايل|خلوي|اتصال|واتس)", s[max(0, a - 25):a]) else "id"
                spans.append((a, b, (kind, "[رقم هاتف محذوف]" if kind == "phone" else "[رقم محذوف]")))
        for kind, name, owner, pat in self._pats:
            for m in pat.finditer(s):
                pre = next((g for g in m.groups() if g is not None), "")
                a = m.start() + len(pre)
                if kind == "portfolio":
                    if not re.search(r"(?:وزير|وزيرة)\s+$", s[max(0, a - 8):a]):
                        continue
                if free(a, m.end()):
                    if kind == "person" and len(name.split()) == 1 and _OTHER.match(s[m.end():]):
                        owner = f"{owner}#{a}"  # «محمد آخر»: شخص ثانٍ بالاسم نفسه، فله بديل غير بديل الأول
                    spans.append((a, m.end(), ("name", kind, owner, pre)))
        spans.sort()
        out, pos = [], 0
        for a, b, r in spans:
            oa = idx[a]
            ob = idx[b - 1] + 1
            while ob < len(text) and _MARKS.match(text[ob]):
                ob += 1  # حركة الحرف الأخير جزء من الاسم
            out.append(text[pos:oa])
            out.append(self._replace(r))
            pos = ob
        out.append(text[pos:])
        return "".join(out)

    def _replace(self, r) -> str:
        if r[0] == "name":
            _n, kind, owner, pre = r
            lab = self._for("org" if kind == "portfolio" else kind, owner)
            # «للخرابشة»: «لل» صارت «ل» قبل البديل؛ البادئة الأخرى («و»، «ب») محفوظة في النص قبل الموضع
            return lab
        kind, rep = r
        if kind == "handle":
            if rep not in self._handles:
                self._handles[rep] = f"@حساب_{len(self._handles) + 1}"
                self.counts["handle"] += 1
            return self._handles[rep]
        self.counts[kind] += 1
        return rep


def short_title(text: str, words: int = 10, limit: int = 120) -> str:
    """عنوان مختصر يُقطع عند نهاية جملة أو كلمة، مع «…» إن قُطع."""
    t = " ".join((text or "").split())
    m = re.match(r"^(.{8,%d}?[.!؟?])(?:\s|$)" % limit, t)
    if m and len(m.group(1).split()) <= words + 4:
        return m.group(1).rstrip(".")
    ws = t.split()
    cut = " ".join(ws[:words])
    while len(cut) > limit and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    cut = cut.rstrip("،,:؛-— ")
    return cut + ("…" if len(cut) < len(t) else "")


# ---------- ما يُشتبه أنه بقي (لشاشة المراجعة) ----------

def leftovers(text: str) -> list[dict]:
    """مواضع في النص المُجهّل تستحق نظرة المدرّس: كلمة لاتينية بحرف كبير، كنية «أبو/أم»، اسم علم شائع،
    لقب يتبعه كلام، رقم طويل، حساب أو رابط. المواضع على النص كما هو (بحركاته)."""
    s, idx = _strip(text or "")
    toks = _tokens(s)
    hits: list[tuple[int, int, str]] = []
    inside = [(m.start(), m.end()) for m in re.finditer(r"«[^»]{0,40}»|\[[^\]]{0,30}\]|@حساب_\d+", s)]

    def add(a, b, why):
        if not any(x <= a < y for x, y in inside) and not any(a < y and b > x for x, y, _w in hits):
            hits.append((a, b, why))

    for m in re.finditer(r"https?://\S+|www\.\S+|@\w{2,}|[\w.+-]+@[\w-]+\.\w+", s):
        add(m.start(), m.end(), "رابط أو حساب أو بريد")
    for m in re.finditer(rf"{_DIGIT}(?:[\s\-]?{_DIGIT}){{6,}}", s):
        if not _UNIT_AFTER.match(s[m.end():]):
            add(m.start(), m.end(), "رقم طويل قد يكون هاتفًا أو هوية")
    # كلمة ملاصقة لبديل: بقية اسم لم يُجهَّل كله («الشخص (أ)» عطا، آلاء بني «الشخص (أ)»)
    for m in re.finditer(r"«(?:الشخص|الجهة) \([^)]{1,8}\)»", s):
        after = re.match(r"\s([ء-ي]{2,})", s[m.end():m.end() + 30])
        if after:
            w = after.group(1)
            n = _norm(w)
            if n not in COMMON and n not in ROLE_WORDS and not _verbish(n) and n not in TITLES and not n.startswith(("وال", "بال", "لل")) \
                    and (not _is_def(n) or n not in COMMON_DEF):
                add(m.end() + 1, m.end() + 1 + len(w), "كلمة بعد بديل قد تكون بقية الاسم")
        before = re.search(r"([ء-ي]{2,})\s(?:بني|بنو|أبو|ابو|بن|بنت|آل)?\s?$", s[max(0, m.start() - 30):m.start()])
        if before:
            seg_start = max(0, m.start() - 30) + before.start()
            seg = s[seg_start:m.start()].rstrip()
            n = _norm(before.group(1))
            if _base(n) in GIVEN or re.search(r"(?:بني|بنو|أبو|ابو|بن|بنت|آل)$", seg):
                add(seg_start, seg_start + len(seg), "كلمة قبل بديل قد تكون بقية الاسم")
    for i, t in enumerate(toks):
        if t.latin:
            if t.w[0].isupper() and any(c.islower() for c in t.w):
                add(t.s, t.e, "كلمة بحروف لاتينية قد تكون اسمًا")
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) and _adjacent(s, t, toks[i + 1]) else None
        ts = t.s + (len(t.w) - len(t.b) if t.b != t.n and len(t.b) < len(t.w) else 0)  # دون «و» الملتصقة
        if t.b in _KUNYA and nxt and not nxt.latin and nxt.n not in COMMON and nxt.n not in _PLACES_AFTER_ABU and t.b != "ام":
            add(ts, nxt.e, "كنية قد تدل على شخص")
        elif t.n in ("بني", "بنو") and nxt and not nxt.latin and nxt.n not in COMMON:
            add(ts, nxt.e, "اسم عائلة قد يدل على شخص")
        elif t.b == "ام" and nxt and nxt.b in GIVEN:
            add(ts, nxt.e, "كنية قد تدل على شخص")
        elif t.b in GIVEN and t.b not in AMBIG and t.n not in COMMON:
            add(ts, t.e, "اسم علم شائع")
        elif t.b in TITLES - {normalize_ar(x) for x in ("الوزير", "الوزيرة", "المدير", "المديرة", "الرئيس", "الرئيسة", "المحافظ", "الناطق", "المتحدث")} \
                and nxt and not nxt.latin and nxt.n not in COMMON and not _is_def(nxt.n):
            add(nxt.s, nxt.e, "كلمة بعد لقب قد تكون اسمًا")
        elif t.n == "ال" and s[t.s:t.e] == "آل" and nxt:
            add(t.s, nxt.e, "اسم عائلة")
    out = []
    for a, b, why in sorted(hits):
        oa, ob = idx[a], idx[b - 1] + 1
        while ob < len(text) and _MARKS.match(text[ob]):
            ob += 1
        out.append({"start": oa, "end": ob, "text": text[oa:ob], "why": why})
    return out


SUMMARY_NAMES = {"person": "اسم شخص", "org": "اسم جهة", "phone": "رقم هاتف", "id": "رقم هوية أو رقم طويل", "email": "بريد",
                 "handle": "حساب", "link": "رابط"}


def summary_ar(counts: dict) -> str:
    parts = [f"{SUMMARY_NAMES.get(k, k)}: {v}" for k, v in counts.items() if v and k in SUMMARY_NAMES]
    return "، ".join(parts) if parts else "لم يُعثر على أسماء أو أرقام لتجهيلها"
