// «الإدارة» الجديدة (E5، قرار غيث): صفحة أولى «يحتاج انتباهك»، وسبع مجموعات بصفحات فرعية، و«المزايا»، و«الإعداد الأول».
// هذا السجل هو المرجع الوحيد: القائمة الجانبية، وقائمة الهاتف، والبحث في كل إعداد، و«إعدادات مرتبطة»، وتحويل الروابط القديمة.
// لا إعداد أُزيل: كل بطاقة كانت في صفحة قديمة لها هنا صفحة جديدة (انظر LEGACY).
import { normAr, searchTerms } from "../../lib/arabic";

export type Can = (p: string) => boolean;
export type GroupKey = "team" | "assistant" | "public" | "connect" | "security" | "data" | "system";
export type Group = { key: GroupKey; title: string; desc: string };
export type AdminPage = {
  id: string;            // «group/page»: المسار تحت /admin/
  group: GroupKey;
  title: string;
  desc: string;          // سطر واحد: ما في الصفحة
  ok: (can: Can) => boolean;
  settings: string[];    // كل إعداد وبطاقة في الصفحة باسمه الظاهر (للبحث)
  related?: string[];    // «إعدادات مرتبطة»: معرّفات صفحات أخرى أو مسارات خارج الإدارة
};

const any = (...p: string[]) => (can: Can) => p.some((x) => can(x));
const NEWSROOM = any("users.manage", "system.manage", "verdicts.approve", "stats.team");
const ADMIN = any("users.manage", "system.manage");

export const GROUPS: Group[] = [
  { key: "team", title: "الفريق والأدوار", desc: "الزملاء وأدوارهم، ومن يعتمد الأحكام، والمكاتب والمناوبات وتدريب الفريق." },
  { key: "assistant", title: "المساعد الذكي", desc: "ما يُسمح للمساعد، ووكلاء التحقق، وقاموس الترجمة، وجودة العربية، وأدوات المختبر." },
  { key: "public", title: "النشر والجمهور", desc: "الصفحات العامة، والشفافية، والسياسة التحريرية، وملف الاعتماد، والأثر، ومواعيد التقارير." },
  { key: "connect", title: "الربط والشركاء", desc: "البرامج الأخرى وMCP، والمراصد الشريكة، والتحالف، والممولون، والخدمات الخارجية." },
  { key: "security", title: "الأمان والخصوصية", desc: "الموافقة الثانية، والدخول والجلسات، وحماية البيانات الشخصية، وسجل العمليات." },
  { key: "data", title: "البيانات والنسخ", desc: "مكان الحفظ، والنسخ الاحتياطي، والنقل، والبيانات التجريبية، وحزمة الخروج." },
  { key: "system", title: "النظام والتحديثات", desc: "صحة النظام بلغة بسيطة، والتحديث، والاتصال، والجهاز." },
];

export const PAGES: AdminPage[] = [
  // ---------- الفريق والأدوار ----------
  { id: "team/users", group: "team", title: "المستخدمون", desc: "ادعُ زميلًا، وغيّر أدواره، أو أوقف حسابه.", ok: any("users.manage"),
    settings: ["المستخدمون", "إضافة مستخدم", "إنشاء ودعوة", "رابط الدعوة", "الاسم", "البريد", "الأدوار", "صلاحيات فردية فوق الأدوار", "إيقاف حساب", "نقل الشائعات من حساب موقوف"],
    related: ["team/roles", "security/login", "team/approval"] },
  { id: "team/roles", group: "team", title: "الأدوار", desc: "ما يستطيعه كل دور، ودور جديد.", ok: any("users.manage"),
    settings: ["الأدوار", "دور جديد", "صلاحيات:", "صلاحيات الدور", "الوصف"], related: ["team/users"] },
  { id: "team/approval", group: "team", title: "قواعد الاعتماد", desc: "قاعدة «المراجعة الثنائية»: من يعتمد الحكم غير كاتبه.", ok: any("users.manage"),
    settings: ["قاعدة «المراجعة الثنائية»", "المراجعة الثنائية", "اعتماد ذاتي", "أعمل وحدي"], related: ["public/policy", "security/second"] },
  { id: "team/country", group: "team", title: "بلد غرفة الأخبار", desc: "الأماكن والمواسم والجهات الرسمية وهيئة الانتخابات.", ok: NEWSROOM,
    settings: ["بلد غرفة الأخبار", "البلد", "أكمل حزمة البلد", "الأماكن", "اسم هيئة الانتخابات", "حزم البلدان", "مصادر البداية لهذا البلد"], related: ["admin/setup"] },
  { id: "team/desks", group: "team", title: "المكاتب", desc: "تقسيم الفريق إلى مكاتب بمواضيع ولغات.", ok: NEWSROOM,
    settings: ["المكاتب", "مكتب جديد", "المواضيع (بفاصلة)", "اللغة"], related: ["team/shifts"] },
  { id: "team/shifts", group: "team", title: "المناوبات", desc: "من يناوب الآن، والجدول الأسبوعي، والإجازات.", ok: NEWSROOM,
    settings: ["المناوبات", "المناوب الآن", "الجدول الأسبوعي", "الإجازات", "أضف مناوبة أو إجازة", "فجوة في المناوبة"], related: ["team/desks"] },
  { id: "team/training", group: "team", title: "تدريب الفريق", desc: "مسار الصحفي ومسار المحرّر وفترة التجربة.", ok: NEWSROOM,
    settings: ["تدريب الفريق على منهجيتنا", "مسار الصحفي", "مسار المحرّر", "رقم شهادة", "فترة التجربة"], related: ["public/policy", "/training"] },

  // ---------- المساعد الذكي ----------
  { id: "assistant/rules", group: "assistant", title: "ما يُسمح للمساعد", desc: "«اسمح» أو «اسأل» أو «امنع» لكل فعل.", ok: any("engines.manage"),
    settings: ["ما يُسمح للمساعد الذكي", "القواعد الأساسية", "قواعد المدير", "جرّب", "الفعل", "المورد", "القاعدة", "اسمح", "اسأل", "امنع", "الإرسال السحابي"],
    related: ["/engines", "assistant/agents", "security/cloud"] },
  { id: "assistant/agents", group: "assistant", title: "وكلاء التحقق", desc: "وكلاء في ملفات نصية، وإعدادات «خطة تحقق».", ok: any("engines.manage"),
    settings: ["وكلاء التحقق", "وكيل جديد", "إعدادات خطة التحقق", "الوكيل الافتراضي للخطط", "أقصى عدد للخطوات (1–12)", "مفاتيح الأدوات", "استورد ملف ‎.md", "ملف الوكيل"],
    related: ["assistant/rules", "/engines"] },
  { id: "assistant/glossary", group: "assistant", title: "قاموس المصطلحات", desc: "المصطلحات التي تلتزم بها الترجمة وتحويل العربيزي.", ok: any("system.manage", "verdicts.approve"),
    settings: ["قاموس المصطلحات", "قاموس الترجمة", "مقترحات تنتظر الاعتماد", "المصطلحات المعتمدة", "قواعد مضمّنة", "أضف مصطلحًا", "اقترح مصطلحًا", "ملف القاموس", "العربيزي"],
    related: ["assistant/quality"] },
  { id: "assistant/quality", group: "assistant", title: "جودة التحليل العربي", desc: "كم تفهم القواعد العربية والعامية، بالأرقام.", ok: any("system.manage"),
    settings: ["جودة التحليل العربي", "أمثلة غرفة الأخبار", "دقة القواعد", "حد المطابقة بالمعنى", "تعلّم من قرارات المكتب", "كلمات عامية", "أرشيف منصات التحقق", "اللهجات"],
    related: ["assistant/semantic", "assistant/glossary"] },
  { id: "assistant/semantic", group: "assistant", title: "المطابقة بالمعنى", desc: "ربط الشائعات بالمعنى رغم اختلاف اللهجة والصياغة.", ok: ADMIN,
    settings: ["المطابقة بالمعنى (اللهجات والصياغات المختلفة)", "النموذج", "حد التشابه", "فهرس المعنى"], related: ["assistant/quality"] },
  { id: "assistant/lab", group: "assistant", title: "أدوات المختبر", desc: "الأدوات الاختيارية للصور والصوت، وجهات شهادة المصدر.", ok: any("system.manage"),
    settings: ["أدوات المختبر الاختيارية", "الجهات الموثوقة لشهادة المصدر (C2PA)", "أضف جهة توقيع (شهادة PEM)", "C2PA", "نماذج اختيارية"],
    related: ["/media-lab", "/audio-lab"] },

  // ---------- النشر والجمهور ----------
  { id: "public/pages", group: "public", title: "الصفحات العامة والطقس", desc: "عنوان الصفحات العامة ومصدر «طقس ذلك اليوم».", ok: ADMIN,
    settings: ["الصفحات العامة", "عنوان الصفحات العامة", "أرقام رسمية مسموحة في النص العام", "طقس ذلك اليوم: المصدر", "Open-Meteo", "Copernicus", "مفتاح Copernicus (من صفحة حسابك المجاني في Climate Data Store)"],
    related: ["public/transparency", "admin/features"] },
  { id: "public/transparency", group: "public", title: "صفحة الشفافية", desc: "منهجيتكم وتعريف الأحكام وسياسة التصحيح.", ok: ADMIN,
    settings: ["صفحة الشفافية", "اسم الجهة في ClaimReview", "تعريف الأحكام", "ما يفحصه المقيّمون (IFCN وEFCSN)", "الشكل القانوني", "من يتحكم بالقرار التحريري", "المحتوى الممول والإعلانات", "عدم انحياز الموظفين", "رابط الشكوى إلى الشبكة"],
    related: ["public/accreditation", "public/policy"] },
  { id: "public/policy", group: "public", title: "السياسة التحريرية", desc: "كل قاعدة تحريرية يطبقها البرنامج مع سببها.", ok: NEWSROOM,
    settings: ["السياسة التحريرية كما يطبقها البرنامج", "فترة التجربة للصحفي الجديد", "منهجية التحقق (من إعداداتكم)", "سياسة التصحيح (من إعداداتكم)", "آخر التغييرات", "مهلة العاجل (ساعات)", "صدّر مستند Word"],
    related: ["team/approval", "public/transparency"] },
  { id: "public/accreditation", group: "public", title: "ملف الاعتماد", desc: "ما تطلبه IFCN وEFCSN بأرقامكم.", ok: NEWSROOM,
    settings: ["ملف الاعتماد (IFCN وEFCSN)", "الإنتاج الشهري لكل لغة", "جودة التحققات المنشورة", "اكتمال صفحة الشفافية", "عيّنة عشوائية", "توازن الاختيار (داخلي)"],
    related: ["public/transparency"] },
  { id: "public/impact", group: "public", title: "الأثر والأهداف", desc: "الأهداف وتقرير الإدارة الشهري.", ok: NEWSROOM,
    settings: ["الأثر والأهداف", "الأهداف", "تقرير الإدارة الشهري", "مقارنة بالفترة السابقة", "طريقة الحساب"], related: ["connect/projects", "/stats"] },
  { id: "public/reports", group: "public", title: "مواعيد التقارير", desc: "الموجز الصباحي والتقرير الأسبوعي.", ok: any("system.manage"),
    settings: ["مواعيد التقارير", "الموجز الصباحي", "التقرير الأسبوعي", "الساعة"], related: ["/reports", "connect/services"] },

  // ---------- الربط والشركاء ----------
  { id: "connect/api", group: "connect", title: "ربط برامج أخرى", desc: "رموز الوصول وإشعارات Webhook والتوثيق.", ok: any("api.manage"),
    settings: ["رموز الوصول", "رمز جديد", "إشعار برنامج آخر تلقائيًا (Webhook)", "Webhook جديد", "التوثيق", "ما يخرج إلى الشركاء", "من أي رمز خرج هذا؟", "حد يومي للشائعات المرسلة", "عناوين مسموحة (اختياري)", "ينتهي بعد (يوم)"],
    related: ["connect/mcp", "connect/partners"] },
  { id: "connect/mcp", group: "connect", title: "أدوات الذكاء الاصطناعي (MCP)", desc: "اسأل المرصد من Claude أو opencode.", ok: any("api.manage"),
    settings: ["أدوات الذكاء الاصطناعي (MCP)", "رموز MCP", "إعداد جاهز للنسخ", "جرّب الآن", "اسم الرمز", "لمن؟"], related: ["connect/api"] },
  { id: "connect/partners", group: "connect", title: "المراصد الشريكة", desc: "أحكام الشركاء، وموجز أحكامكم لهم.", ok: ADMIN,
    settings: ["موجز أحكامنا للمراصد الشريكة", "تغيّرت أحكام الشريك", "مراصد شريكة نستقبل أحكامها", "اسم المرصد", "رابط موجزه (اختياري)", "رمزه (إن أعطاك واحدًا)", "اسم الشريك الذي ستعطيه رمزًا"],
    related: ["connect/coalition", "assistant/semantic"] },
  { id: "connect/coalition", group: "connect", title: "التحالف", desc: "تبادل الأحكام مع غرف أخبار متحالفة بملف.", ok: NEWSROOM,
    settings: ["وضع التحالف", "أحكام الشركاء", "ملف التحالف", "استورد ملف تحالف من شريك", "الشريك"], related: ["connect/partners"] },
  { id: "connect/projects", group: "connect", title: "المشاريع والمنح", desc: "مشاريع الممولين ووسم الشائعات بها.", ok: NEWSROOM,
    settings: ["المشاريع والمنح", "اسم المشروع", "الممول", "الفترة", "الوسوم (بفاصلة)", "المانحون"], related: ["public/impact"] },
  { id: "connect/services", group: "connect", title: "الخدمات الخارجية", desc: "موصلات التواصل، وتيليغرام، و«هل تحقق منها أحد قبلي؟».", ok: any("system.manage"),
    settings: ["موصلات التواصل", "تنبيهات تيليغرام", "بوت التنبيهات", "«هل تحقق منها أحد قبلي؟»", "مفتاح Google Fact Check", "فيسبوك", "يوتيوب", "إكس"],
    related: ["security/privacy", "public/reports"] },

  // ---------- الأمان والخصوصية ----------
  { id: "security/second", group: "security", title: "الموافقة الثانية", desc: "ما ينتظر موافقة شخص ثانٍ، ومن رأى ماذا، وسلامة السجل.", ok: any("users.manage", "system.manage", "verdicts.approve"),
    settings: ["طلبات تنتظر موافقة ثانية", "الموافقة الثانية", "من رأى ماذا (آخر 7 أيام)", "سلامة سجل العمليات", "آخر الطلبات"], related: ["security/audit"] },
  { id: "security/login", group: "security", title: "الدخول والجلسات", desc: "التحقق بخطوتين الإلزامي، وإنهاء الجلسة بعد عدم النشاط.", ok: any("users.manage"),
    settings: ["التحقق بخطوتين الإلزامي", "إنهاء الجلسة بعد عدم النشاط", "للجميع (بالدقائق)", "أقصر للأدوار المؤشّرة (بالدقائق)"], related: ["team/users"] },
  { id: "security/privacy", group: "security", title: "حماية البيانات الشخصية", desc: "طلبات أصحاب البيانات، ومدد الاحتفاظ، وخطة التسرّب، وأرقام المرسلين.", ok: ADMIN,
    settings: ["طلبات أصحاب البيانات", "مدد الاحتفاظ", "خطة التعامل مع التسرّب", "مسؤول حماية البيانات وسجل المعالجة", "أرقام مرسلي رسائل واتساب الملصوقة", "رؤية أرقام المرسلين", "الرد على من يبلّغ عبر تيليغرام", "دقة قواعد الخصوصية", "مدة الرد على الطلبات (يومًا)"],
    related: ["security/cloud", "security/audit"] },
  { id: "security/cloud", group: "security", title: "التحقيقات والخدمات السحابية", desc: "هل تُرسل مواد التحقيقات إلى خدمة سحابية.", ok: any("system.manage"),
    settings: ["بيانات التحقيقات والخدمات السحابية", "إرسال مواد التحقيقات إلى خدمة سحابية"], related: ["assistant/rules", "security/privacy"] },
  { id: "security/audit", group: "security", title: "سجل العمليات", desc: "من فعل ماذا ومتى. لا يُمحى.", ok: any("audit.view"),
    settings: ["سجل العمليات", "الشخص", "نوع العملية", "صدّر السجل"], related: ["security/second"] },

  // ---------- البيانات والنسخ ----------
  { id: "data/storage", group: "data", title: "التخزين", desc: "مكان البيانات والنسخ، و«أين ملفاتي؟».", ok: any("system.manage"),
    settings: ["التخزين", "مجلد البيانات الجديد", "مجلد النسخ الاحتياطي (قرص خارجي مثلًا)", "أين ملفاتي؟", "تشفير وثائق التحقيقات", "التخزين والإعدادات"], related: ["data/backup", "system/health"] },
  { id: "data/backup", group: "data", title: "النسخ الاحتياطي", desc: "باقات النسخ ومكانها وموعدها، والاسترداد.", ok: any("system.manage"),
    settings: ["باقات النسخ الاحتياطي", "الاسترداد", "صحة النسخ الاحتياطية", "نسخ الإصدار السابق", "اسم الباقة", "الموعد", "مكان الحفظ", "عبارة المرور", "عدد النسخ المحفوظة", "اختبر الاسترداد", "نسخة خارج الخادم"],
    related: ["data/storage", "data/transfer"] },
  { id: "data/transfer", group: "data", title: "ملف النقل", desc: "انقل البرنامج كله إلى جهاز أو خادم آخر.", ok: any("system.manage"),
    settings: ["ملف النقل", "استورد ملف نقل"], related: ["data/backup", "data/exit"] },
  { id: "data/sanctions", group: "data", title: "قوائم العقوبات", desc: "استيراد قوائم العقوبات لمطابقة الأسماء.", ok: any("system.manage"),
    settings: ["قوائم العقوبات"], related: ["/entities"] },
  { id: "data/sample", group: "data", title: "البيانات التجريبية", desc: "جرّب البرنامج على 40 شائعة مخترعة، ثم أزلها.", ok: NEWSROOM,
    settings: ["جرّب على بيانات تجريبية", "حمّل المساحة التجريبية", "أزل البيانات التجريبية وعُد إلى البرنامج الحقيقي", "مساحة تجريبية"], related: ["admin/setup"] },
  { id: "data/exit", group: "data", title: "حزمة الخروج", desc: "كل بياناتكم في ملف واحد إن أغلقتم أو انتقلتم.", ok: NEWSROOM,
    settings: ["حزمة الخروج", "اكتب العبارة كما هي", "عبارة مرور (اختيارية، 8 أحرف على الأقل)"], related: ["data/transfer"] },

  // ---------- النظام والتحديثات ----------
  { id: "system/health", group: "system", title: "صحة النظام", desc: "ما يحتاج إصلاحًا وكيف، والتفاصيل التقنية مطوية.", ok: any("system.manage"),
    settings: ["صحة النظام", "ما يحتاج إصلاحًا", "تفاصيل تقنية", "أبطأ الطلبات", "العامل والذاكرة", "فهرس البحث", "ملف التشخيص", "أكبر الجداول والفهارس", "قاعدة البيانات", "القاعدة والأقراص"],
    related: ["system/updates", "data/backup"] },
  { id: "system/updates", group: "system", title: "التحديث والجهاز", desc: "الإصدار والتحديث، والاتصال، والصيانة الليلية، والجهاز.", ok: any("system.manage"),
    settings: ["الإصدار والتحديث", "تحديث من ملف", "تحقّق من وجود إصدار جديد (اختياري)", "رابط قناة الإصدارات (latest.json)", "البصمة المنشورة (SHA-256)", "الاتصال واستهلاك البيانات", "اتصال محدود (إنترنت الهاتف أو باقة)", "الصيانة الليلية", "الجهاز", "ورقة الاسترداد", "نسخة خارج الخادم", "اسحب نسخة الخادم", "شهادة الخادم الداخلية"],
    related: ["system/health"] },
];

/** صفحات خارج المجموعات: الأولى و«الإعداد الأول» و«المزايا». */
export const SPECIAL: AdminPage[] = [
  { id: "admin/setup", group: "system", title: "الإعداد الأول", desc: "سبع خطوات قصيرة، وفحوص الجاهزية العشرة.", ok: ADMIN,
    settings: ["الإعداد الأول", "إعداد البرنامج لغرفة أخبارك", "اسم غرفة الأخبار", "رابط موقعكم (اختياري)", "نسخة على قرص آخر", "عبارة مرور النسخ", "من يعتمد الأحكام", "المصادر المقترحة", "سياستكم التحريرية (اختياري)", "فحوص الجاهزية", "جاهزية غرفة الأخبار"] },
  { id: "admin/features", group: "system", title: "المزايا", desc: "أطفئ ما لا تستعمله غرفة أخبارك؛ تعود متى شئت ببياناتها.", ok: any("users.manage", "system.manage", "audit.view", "api.manage", "verdicts.approve", "engines.manage"),
    settings: ["المزايا", "أطفئ", "شغّل", "التحقيقات", "التدريب والصفوف", "الصفحات العامة", "المرصد العام والنشرات", "الحملات المنسّقة", "حدث جارٍ", "مكتب الانتخابات", "الميدان", "الجلسة المباشرة", "التنبيه المسبق", "البث الصوتي", "تقييم المواقع", "وكلاء التحقق وخطة التحقق", "المراصد الشريكة والموجز", "ربط برامج أخرى", "المكاتب والمشاريع والمنح", "التحالف"] },
];

export const pageHref = (id: string) => (id.startsWith("/") ? id : id.startsWith("admin/") ? `/${id}` : `/admin/${id}`);
const ALL = [...PAGES, ...SPECIAL];
export const pageById = (id: string) => ALL.find((p) => p.id === id);

/** الصفحات الظاهرة لهذا المستخدم: بصلاحيته، ودون صفحات مزايا مطفأة. */
export function visiblePages(can: Can, hidden: string[] = []): AdminPage[] {
  return PAGES.filter((p) => p.ok(can) && !hidden.includes(`/admin/${p.id}`));
}

/** الروابط القديمة ← مكانها الجديد. لا رابط قديم ينكسر. */
export const LEGACY: Record<string, string> = {
  users: "team/users", roles: "team/roles", settings: "data/storage", backup: "data/backup", health: "system/health",
  audit: "security/audit", api: "connect/api", transparency: "public/transparency", privacy: "security/privacy",
  partners: "connect/partners", public: "public/pages", newsroom: "data/sample", quality: "assistant/quality",
  agents: "assistant/agents", glossary: "assistant/glossary",
  "newsroom/policy": "public/policy", "newsroom/accreditation": "public/accreditation", "newsroom/impact": "public/impact",
  "newsroom/projects": "connect/projects", "newsroom/desks": "team/desks", "newsroom/shifts": "team/shifts",
  "newsroom/training": "team/training", "newsroom/coalition": "connect/coalition", "newsroom/exit": "data/exit",
};
/** روابط قديمة بعلامة (#): «أكمل الإعداد» و«التحقق بخطوتين» و«التحديث». */
export const LEGACY_HASH: Record<string, string> = {
  "health#setup": "admin/setup", "settings#two-step": "security/login", "health#update": "system/updates",
};

/** أين يذهب رابط قديم (أو لا شيء إن لم يكن قديمًا). rest: ما بعد /admin/ ، hash: مع #. */
export function legacyTarget(rest: string, hash = ""): string | null {
  const r = rest.replace(/\/+$/, "");
  const h = hash.replace(/^#/, "");
  if (h && LEGACY_HASH[`${r}#${h}`]) return pageHref(LEGACY_HASH[`${r}#${h}`]);
  if (LEGACY[r]) return pageHref(LEGACY[r]);
  // «/admin/users/5» وأمثالها: الجزء الأول قديم والباقي يُحمل كما هو
  const [first, ...tail] = r.split("/");
  if (first !== "newsroom" && LEGACY[first] && tail.length) return `${pageHref(LEGACY[first])}/${tail.join("/")}`;
  return null;
}

export type Hit = { page: AdminPage; label: string; group: string };

/** البحث في كل إعداد في كل صفحة (لا العناوين وحدها). عربي مطبّع: الهمزات والتاء المربوطة والتشكيل لا تمنع التطابق. */
export function searchSettings(q: string, pages: AdminPage[]): Hit[] {
  const words = searchTerms(q).filter((w) => w.length > 1);
  if (!words.length) return [];
  const gname = (k: GroupKey) => GROUPS.find((g) => g.key === k)?.title ?? "";
  const hits: (Hit & { score: number })[] = [];
  for (const p of pages) {
    const cands = [p.title, ...p.settings];
    let best: { label: string; score: number } | null = null;
    for (const label of cands) {
      const n = normAr(label);
      if (words.every((w) => n.includes(w))) {
        const score = (label === p.title ? 0 : 1) + (n.startsWith(words[0]) ? 0 : 0.5);
        if (!best || score < best.score) best = { label, score };
      }
    }
    if (!best) {
      const hay = normAr([p.title, p.desc, gname(p.group), ...p.settings].join(" "));
      if (words.every((w) => hay.includes(w))) best = { label: p.title, score: 3 };
    }
    if (best) hits.push({ page: p, label: best.label, group: p.id.startsWith("admin/") ? "الإدارة" : gname(p.group), score: best.score });
  }
  return hits.sort((a, b) => a.score - b.score).slice(0, 12).map(({ score: _s, ...h }) => h);
}
