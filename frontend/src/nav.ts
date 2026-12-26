// أقسام البرنامج: سبع وجهات في القائمة الجانبية، ولكل وجهة تبويبات فرعية تحت عنوان الصفحة.
// المسارات لم تتغير. التبويب يظهر إن كان للمستخدم أي صلاحية من صلاحياته، والوجهة تظهر إن ظهر أي تبويب فيها.
import type { Access } from "./api";

export type Section = { path: string; ar: string; en: string; any: string[]; icon: string; hidden?: boolean };
export type DestKey = "home" | "training" | "news" | "verify" | "investigate" | "reports" | "settings";
export type Destination = { key: DestKey; ar: string; en: string; icon: string; tabs: string[] };
export type VisibleDestination = Destination & { sections: Section[]; to: string };

const CLAIM_PERMS = ["monitor.view", "claims.create", "verdicts.propose", "verdicts.approve"];

export const SECTIONS: Section[] = [
  { path: "/", ar: "الرئيسية", en: "Home", any: [], icon: "home" },
  { path: "/live", ar: "الرصد", en: "Monitor", any: ["monitor.view"], icon: "live" },
  { path: "/stories", ar: "القصص", en: "Stories", any: ["monitor.view"], icon: "stories" },
  { path: "/sources", ar: "المصادر", en: "Sources", any: ["sources.view"], icon: "sources" },
  { path: "/rumors", ar: "الشائعات", en: "Rumors", any: CLAIM_PERMS, icon: "rumors" },
  { path: "/campaigns", ar: "الحملات المنسّقة", en: "Coordinated campaigns", any: ["monitor.view"], icon: "campaigns" },
  // بطاقة الادّعاء تُفتح من «الشائعات»؛ قائمة /claims تتحول إليها
  { path: "/claims", ar: "الشائعة", en: "Claim", any: ["claims.create", "verdicts.propose", "verdicts.approve"], icon: "claims", hidden: true },
  { path: "/media-lab", ar: "الصور والفيديو", en: "Photos & video", any: ["labs.use"], icon: "media" },
  { path: "/audio-lab", ar: "الصوت", en: "Audio", any: ["labs.use"], icon: "audio" },
  { path: "/tools", ar: "أدوات التحقق", en: "Tools", any: ["claims.create", "monitor.view", "labs.use", "cases.create", "verdicts.propose", "verdicts.approve"], icon: "tools" },
  { path: "/cases", ar: "تحقيقاتي", en: "My investigations", any: ["cases.create"], icon: "cases" },
  { path: "/story-builder", ar: "بناء القصة", en: "Story builder", any: ["stories.write", "stories.approve"], icon: "write" },
  { path: "/entities", ar: "الأشخاص والجهات", en: "People & bodies", any: ["monitor.view"], icon: "entities" },
  { path: "/contacts", ar: "جهات الاتصال", en: "Contacts", any: ["contacts.use"], icon: "contacts" },
  { path: "/foi", ar: "طلبات المعلومات", en: "Info requests", any: ["foi.use"], icon: "foi" },
  { path: "/reports", ar: "التقارير", en: "Reports", any: ["monitor.view"], icon: "reports" },
  { path: "/stats", ar: "الإحصاءات", en: "Statistics", any: ["stats.view"], icon: "stats" },
  { path: "/observatory", ar: "المرصد العام", en: "Public observatory", any: ["monitor.view", "claims.create", "verdicts.propose", "verdicts.approve"], icon: "reports" },
  { path: "/ratings", ar: "تقييم المواقع", en: "Site ratings", any: ["ratings.view", "ratings.configure"], icon: "ratings" },
  { path: "/engines", ar: "المساعد الذكي", en: "AI assistant", any: ["engines.use", "engines.manage"], icon: "engines" },
  { path: "/training", ar: "التدريب", en: "Training", any: ["training.participate", "training.manage"], icon: "training" },
  { path: "/admin", ar: "الإدارة", en: "Admin", any: ["users.manage", "system.manage", "audit.view", "api.manage", "verdicts.approve"], icon: "admin" },  // المحرّر: «الأمان» وحده (الموافقة الثانية)
  { path: "/me", ar: "تفضيلاتي", en: "My preferences", any: [], icon: "admin" },
  { path: "/help", ar: "الدليل", en: "Help", any: [], icon: "help", hidden: true },
  { path: "/search", ar: "البحث", en: "Search", any: [], icon: "help", hidden: true },
  { path: "/share", ar: "أرسل إلى المرصد", en: "Send to Marsad", any: [], icon: "help", hidden: true },
  // قدرات 24 ديسمبر: تُفتح من داخل أقسامها (وضع المهمة من «أدوات التحقق»، الجلسة المباشرة من «الصوت»)
  { path: "/mission", ar: "وضع المهمة", en: "Guided task", any: ["claims.create"], icon: "tools", hidden: true },
  { path: "/live-session", ar: "جلسة مباشرة", en: "Live session", any: ["claims.create", "verdicts.propose", "verdicts.approve"], icon: "audio", hidden: true },
  { path: "/my-day", ar: "ماذا فعلتُ اليوم", en: "My day", any: [], icon: "admin", hidden: true },
  { path: "/first-check", ar: "أول تحقق في 5 دقائق", en: "First check", any: [], icon: "training", hidden: true },
  // أدوات المكتب (J5): تُفتح من «أدوات التحقق»
  { path: "/link-check", ar: "افحص الرابط", en: "Link check", any: CLAIM_PERMS.concat("labs.use"), icon: "tools", hidden: true },
  { path: "/crisis", ar: "حدث جارٍ", en: "Running event", any: ["claims.create", "verdicts.propose", "verdicts.approve"], icon: "tools", hidden: true },
  { path: "/election", ar: "مكتب الانتخابات", en: "Election desk", any: ["claims.create", "verdicts.propose", "verdicts.approve"], icon: "tools", hidden: true },
  { path: "/field", ar: "التقط من الميدان", en: "Field capture", any: ["claims.create", "cases.create"], icon: "tools", hidden: true },
  { path: "/legal", ar: "المخاطر القانونية", en: "Legal risks", any: ["verdicts.approve"], icon: "tools", hidden: true },
  // الوصول والتفاعل وأدوات الصور الإضافية (K6): تُفتح من «أدوات التحقق» و«الصوت»
  { path: "/prebunk", ar: "تنبيه مسبق", en: "Prebunking", any: ["claims.create", "verdicts.propose", "verdicts.approve"], icon: "tools", hidden: true },
  { path: "/lab-tools", ar: "أدوات الصور الإضافية", en: "More image tools", any: ["labs.use"], icon: "media", hidden: true },
  { path: "/audio-sources", ar: "البث الصوتي", en: "Radio and podcasts", any: ["claims.create", "verdicts.propose", "verdicts.approve"], icon: "audio", hidden: true },
];

export const DESTINATIONS: Destination[] = [
  { key: "home", ar: "الرئيسية", en: "Home", icon: "home", tabs: ["/"] },
  { key: "news", ar: "الأخبار", en: "News", icon: "live", tabs: ["/live", "/stories", "/sources"] },
  { key: "verify", ar: "التحقق", en: "Verify", icon: "rumors", tabs: ["/rumors", "/campaigns", "/media-lab", "/audio-lab", "/tools"] },
  { key: "investigate", ar: "التحقيقات", en: "Investigations", icon: "cases", tabs: ["/cases", "/story-builder", "/entities", "/contacts", "/foi"] },
  { key: "reports", ar: "التقارير", en: "Reports", icon: "reports", tabs: ["/reports", "/observatory", "/stats", "/ratings"] },
  { key: "settings", ar: "الإعدادات", en: "Settings", icon: "admin", tabs: ["/engines", "/training", "/admin", "/me"] },
];

/** الصلاحيات التي تحكم ما يظهر: كلها، أو صلاحيات دور واحد عند «عرض الواجهة كـ». */
export function visiblePermissions(access: Access, viewAsRole: string | null): Set<string> {
  const effective = new Set(access.effective);
  if (!viewAsRole) return effective;
  const role = access.roles.find((r) => r.key === viewAsRole && r.active);
  if (!role) return effective;
  // صلاحيات الدور المختار فقط، ولا يتجاوز ما يملكه فعلًا (السحب الفردي يبقى ساريًا)
  return new Set(role.permissions.filter((p) => effective.has(p)));
}

/** كل الشاشات التي يحق للمستخدم فتحها (للمسارات)، بما فيها ما لا يظهر في القائمة. */
export function visibleSections(access: Access, viewAsRole: string | null): Section[] {
  const perms = visiblePermissions(access, viewAsRole);
  const off = new Set(access.features_hidden ?? []);  // «الإدارة ← المزايا» (E5): الميزة المطفأة تختفي من القائمة والمسارات
  return SECTIONS.filter((s) => !off.has(s.path) && (s.any.length === 0 || s.any.some((p) => perms.has(p))));
}

/** التبويبات الظاهرة (دون الشاشات التي تُفتح من داخل قسم آخر). */
export function navSections(access: Access, viewAsRole: string | null): Section[] {
  return visibleSections(access, viewAsRole).filter((x) => !x.hidden);
}

// صلاحيات العمل الصحفي: من لا يملك أيًا منها ويملك التدريب فهو متدرّب أو مدرّس، فيصير «التدريب» وجهة رئيسية له
const NEWSROOM_PERMS = ["monitor.view", "sources.view", "claims.create", "verdicts.propose", "verdicts.approve", "labs.use", "cases.create",
  "stories.write", "stories.approve", "ratings.view", "stats.view", "engines.use", "engines.manage", "users.manage", "system.manage"];
const TRAINING_PERMS = ["training.participate", "training.manage", "classes.teach"];

/** متدرّب أو مدرّس فقط (لا عمل صحفي): رئيسيته عن التدريب، والتدريب وجهة رئيسية لا تبويبًا تحت «الإعدادات». */
export function isLearner(access: Access, viewAsRole: string | null): boolean {
  const perms = visiblePermissions(access, viewAsRole);
  return TRAINING_PERMS.some((p) => perms.has(p)) && !NEWSROOM_PERMS.some((p) => perms.has(p));
}

// «تعلّم»: الدروس والصفوف والتمارين وجهة مستقلة لكل من يملك التدريب (لا تبويبًا مخفيًا تحت «الإعدادات»)
const TRAINING_DEST: Destination = { key: "training", ar: "تعلّم", en: "Learn", icon: "training", tabs: ["/training"] };

/** الوجهات الظاهرة في القائمة، ولكل وجهة تبويباتها المسموحة وأول تبويب يُفتح عند اختيارها. */
export function navDestinations(access: Access, viewAsRole: string | null): VisibleDestination[] {
  const byPath = new Map(navSections(access, viewAsRole).map((s) => [s.path, s]));
  const learner = isLearner(access, viewAsRole);
  const rest = DESTINATIONS.slice(1).map((d) => ({ ...d, tabs: d.tabs.filter((t) => t !== "/training") }));
  // المتدرّب والمدرّس: «تعلّم» بعد الرئيسية؛ الصحفي وغيره: قبل «الإعدادات»
  const list = !byPath.has("/training") ? DESTINATIONS
    : learner ? [DESTINATIONS[0], TRAINING_DEST, ...rest]
      : [DESTINATIONS[0], ...rest.slice(0, -1), TRAINING_DEST, rest[rest.length - 1]];
  return list.map((d) => {
    const sections = d.tabs.map((p) => byPath.get(p)).filter((s): s is Section => !!s);
    return { ...d, sections, to: sections[0]?.path ?? "/" };
  }).filter((d) => d.sections.length > 0);
}

const startsWith = (pathname: string, p: string) => pathname === p || pathname.startsWith(p + "/");

/** التبويب النشط لهذا المسار. بطاقة الادّعاء تتبع «الشائعات»، والمادة المفتوحة في صفحة تتبع «الرصد». */
export function activeTab(pathname: string): string {
  if (pathname === "/") return "/";
  if (startsWith(pathname, "/claims")) return "/rumors";
  if (startsWith(pathname, "/item")) return "/live";
  if (startsWith(pathname, "/tools/transcripts")) return "/audio-lab";  // تفريغ التسجيلات تحت «الصوت»
  if (startsWith(pathname, "/live-session") || startsWith(pathname, "/audio-sources")) return "/audio-lab";
  if (startsWith(pathname, "/lab-tools")) return "/media-lab";
  if (startsWith(pathname, "/prebunk")) return "/tools";
  if (startsWith(pathname, "/mission")) return "/tools";
  if (["/link-check", "/crisis", "/election", "/field", "/legal"].some((p) => startsWith(pathname, p))) return "/tools";
  if (startsWith(pathname, "/my-day")) return "/me";
  if (startsWith(pathname, "/first-check")) return "/training";
  const s = SECTIONS.find((x) => x.path !== "/" && startsWith(pathname, x.path));
  return s?.path ?? "";
}

/** الوجهة التي ينتمي إليها المسار (أو لا شيء: الدليل والبحث). إن أُعطيت الوجهات الظاهرة فمنها (التدريب وجهة للمتدرّب). */
export function activeDestination(pathname: string, visible?: Destination[]): Destination | undefined {
  const tab = activeTab(pathname);
  return (visible ?? DESTINATIONS).find((d) => d.tabs.includes(tab)) ?? DESTINATIONS.find((d) => d.tabs.includes(tab));
}

export function sectionTitle(pathname: string, en: boolean): string {
  if (startsWith(pathname, "/claims/desk")) return en ? "Approval desk" : "مكتب الاعتماد";
  const tab = activeTab(pathname);
  const s = SECTIONS.find((x) => x.path === (startsWith(pathname, "/claims") ? "/claims" : tab))
    ?? (startsWith(pathname, "/help") ? SECTIONS.find((x) => x.path === "/help") : undefined)
    ?? (startsWith(pathname, "/search") ? SECTIONS.find((x) => x.path === "/search") : undefined);
  if (!s) return pathname === "/" || pathname === "" ? (en ? "Home" : "الرئيسية") : (en ? "Page not found" : "الصفحة غير موجودة");
  return en ? s.en : s.ar;
}

/** روابط قديمة أو متوقعة تُحوَّل إلى مكانها بدل «الصفحة غير موجودة». */
export const ALIASES: Record<string, string> = {
  "/learn": "/training", "/lessons": "/training", "/classes": "/training/classes",
  "/media": "/media-lab", "/visual-lab": "/media-lab", "/images": "/media-lab", "/audio": "/audio-lab",
  "/settings": "/me", "/preferences": "/me", "/guide": "/help", "/manual": "/help/manual",
};
