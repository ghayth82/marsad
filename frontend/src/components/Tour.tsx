// الجولة التعريفية: محطات قصيرة عند أول دخول، بحسب ما يستطيعه المستخدم فعلًا (لا نطلب من الصحفي إضافة مصادر لا يملك إضافتها).
// تُتخطّى في أي لحظة، وتُعاد من «الدليل» أو «تفضيلاتي».
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { Prefs } from "../api";
import { useCan, useSession } from "../session";
import { countAr } from "../lib/i18n";
import { useDialog } from "../ui/useDialog";
import { isLearner } from "../nav";
import { bigModeChanges } from "./AppBanners";

type Stop = { title: string; text: string; to?: string; go?: string; big?: boolean };
type Can = (p: string) => boolean;

/** المحطات بحسب صلاحيات المستخدم. المحطة الأولى والأخيرة للجميع، وما بينهما مرقّم بترتيبه.
 * firstRun: أول دخول (بعد إنشاء الحساب أو قبول الدعوة) بلا «جديد في البرنامج»، فكل شيء جديد عليه أصلًا.
 * phone: المحطة الأخيرة تصف ما على الهاتف («المزيد» أسفل الشاشة) لا أزرار الشريط العلوي. */
export function tourStops(can: Can, opts: { firstRun?: boolean; phone?: boolean; learner?: boolean } = {}): Stop[] {
  const mid: Stop[] = [];
  if (can("sources.manage")) {
    mid.push({ title: "أضف مصادرك", text: "من «الأخبار ← المصادر» الصق رابط موقع أو قناة، والبرنامج يتولى الباقي. أو أضف القائمة المقترحة (50 مصدرًا) بضغطة.", to: "/sources", go: "افتح المصادر" });
  } else if (can("sources.view")) {
    mid.push({ title: "مصادر الفريق", text: "في «الأخبار ← المصادر» ترى المواقع والقنوات التي يتابعها فريقك. إضافتها لمن يدير المصادر: اطلب من المحرّر أو المدير إضافة ما تحتاجه.", to: "/sources", go: "افتح المصادر" });
  }
  if (can("monitor.view")) {
    mid.push({ title: "تابع الأخبار", text: "في «الأخبار ← الرصد» تظهر الأخبار أولًا بأول. اضغط أي خبر لتقرأه بجانب القائمة، وترى إن عدّله الموقع أو حذفه بعد نشره.", to: "/live", go: "افتح الرصد" });
  }
  if (can("claims.create")) {
    mid.push({ title: "تحقّق", text: "سجّل الجملة المشكوك فيها في «التحقق ← الشائعات»، أو اضغط «تحقق من هذا الخبر» وأنت تقرأ. وافحص أي صورة أو فيديو أو تسجيل من تبويبات «التحقق».", to: "/rumors", go: "افتح الشائعات" });
  } else if (can("labs.use")) {
    mid.push({ title: "افحص الصور والتسجيلات", text: "من «التحقق» افحص أي صورة أو فيديو أو تسجيل صوتي: متى التُقط، وهل عُدّل، وهل ظهر من قبل.", to: "/media-lab", go: "افتح الفحص" });
  }
  if (can("cases.create")) {
    mid.push({ title: "اعمل على تحقيق", text: "في «التحقيقات» ملف مغلق لفريقك: وثائقه وأشخاصه وتواريخه وأمواله في مكان واحد.", to: "/cases", go: "افتح التحقيقات" });
  }
  if (can("training.participate") && !can("monitor.view")) {
    mid.push({ title: "تعلّم", text: "في «تعلّم» دروس قصيرة وتمارين مصحّحة تتعلم بها التحقق خطوة خطوة.", to: "/training", go: "افتح «تعلّم»" });
  }
  const numbered = mid.slice(0, 4); // ترقيم واحد فقط: «الخطوة 2 من 6» فوق العنوان
  // المدير: ما يُعدّه مرة واحدة للفريق كله
  const admin: Stop[] = [];
  if (can("users.manage") && can("engines.manage")) {
    admin.push({ title: "فعّل المساعد الذكي (اختياري)", text: "في «الإعدادات ← المساعد الذكي» اختر خدمة (مجانية على الجهاز أو بمفتاح)، فيقترح أحكامًا ويلخّص الأخبار. البرنامج يعمل كاملًا بدونه، والقرار للصحفي دائمًا.", to: "/engines", go: "افتح المساعد الذكي" });
  }
  if (can("users.manage") && can("data.export")) {
    admin.push({ title: "صدّر أي قائمة من زر «تصدير»", text: "في رأس كل قائمة زر «تصدير»: Excel أو Word أو PDF أو نص للنسخ، مع الفترة التي تختارها. نسخة من كل تصدير تُحفظ في مجلدها.", to: "/reports", go: "افتح التقارير" });
  }
  // «جديد»: ما أُضيف أخيرًا ولا يجده المستخدم وحده، بحسب صلاحياته. لا يظهر في أول دخول
  const news: string[] = [];
  if (!opts.firstRun) {
    if (can("claims.create")) news.push("«أرسل إلى المرصد» من هاتفك أو إضافة المتصفح: ما تراه يصل إلى الإدخال الذكي");
    if (can("monitor.view")) news.push("«الحملات المنسّقة» و«المرصد العام» (النشرة الأسبوعية وخريطة الشائعات والمواسم)");
    if (can("contacts.use") || can("foi.use")) news.push("«جهات الاتصال» و«طلبات المعلومات» في «التحقيقات»");
    if (can("training.participate") || can("training.manage")) news.push("«تعلّم»: دروس قصيرة وتمارين وصفوف");
    // الجولة الرابعة (27 ديسمبر): ما تغيّر في بطاقة الشائعة ومكتب الاعتماد وخطة التحقق
    if (can("claims.create") || can("verdicts.propose")) news.push("صندوق واحد في أعلى بطاقة الشائعة يتغيّر بحالتها: «اقترح الحكم» ثم «بانتظار الاعتماد» ثم «شارك الحكم»، وبقية الأدوات تحت «المزيد»");
    if (can("verdicts.approve")) news.push("الاعتماد بضغطتين: «راجعتُها كلها» ثم «اعتماد»، وترى «ما سيُنشر» قبل أن تعتمد");
    if (can("claims.create")) news.push("«خطة تحقق» على بطاقة الشائعة، و«خطة أساسية دون مساعد» حين لا يكون المساعد جاهزًا");
    if (can("engines.manage")) news.push("«وكلاء التحقق» و«مصطلحات الترجمة» وقراءة الأحكام من أدوات الذكاء الاصطناعي (MCP)");
  }
  const fresh: Stop[] = news.length ? [{ title: "جديد في البرنامج", text: news.join("؛ ") + ". تجد شرح كل واحدة في «الدليل».", to: "/help", go: "افتح الدليل" }] : [];
  const help: Stop = opts.phone
    ? { title: "المساعدة معك دائمًا", text: "الشريط أسفل الشاشة فيه الوجهات، وتحت عنوان كل صفحة تبويباتها (اسحبها جانبًا لترى بقيتها). في «المزيد» تجد «شرح هذه الشاشة» و«التلميحات» التي تعرّف كل شاشة بسطر، وتخفيها متى شئت. الجرس يجمع تنبيهاتك، والبحث في الأعلى يبحث في كل شيء." }
    : { title: "المساعدة معك دائمًا", text: "القائمة على الجانب فيها وجهات قليلة، وتحت عنوان كل صفحة تبويباتها. زر المصباح في الأعلى يُظهر سطرًا يعرّف كل شاشة وشرحًا قصيرًا عند الوقوف على الأزرار، ويخفيه متى شئت. زر «؟» يشرح الشاشة التي أنت فيها، والجرس يجمع تنبيهاتك، والبحث في الأعلى يبحث في كل شيء (اضغط / للوصول إليه)." };
  const total = numbered.length + admin.length + fresh.length + 3;
  const stops = countAr(total, { one: "محطة", two: "محطتين", few: "محطات", many: "محطة", fem: true });
  // المتدرّب لا يرى الرصد: الترحيب يقول ما يفعله هو
  const intro = opts.learner
    ? `هنا تتعلّم التحقق بأمثلة حقيقية مُجهّلة: دروس قصيرة وتمارين وصفوف، ودرجاتك وشهادتك. هذه جولة من ${stops} قصيرة، في دقيقة واحدة.`
    : `البرنامج يتابع المواقع والقنوات التي يختارها فريقك، ويحفظ ما تنشره، ويساعدك في التحقق من الأخبار والصور والتسجيلات. هذه جولة من ${stops} قصيرة، في دقيقة واحدة.`;
  const bigStop: Stop = { title: "هل تفضّل خطًا أكبر؟", text: "«واجهة كبيرة وبسيطة» تكبّر الخط والأزرار، وتجعل العربية أبسط والألوان أوضح، وتطوي اللوحات الثانوية. تشغّلها وتوقفها من قائمة حسابك أعلى الصفحة أو من «تفضيلاتي».", big: true };
  return [
    { title: "أهلًا بك في مرصد التحقق", text: intro },
    ...numbered,
    ...admin,
    ...fresh,
    bigStop,
    help,
  ];
}

export function Tour({ onClose, firstRun, phone }: { onClose: () => void; firstRun?: boolean; phone?: boolean }) {
  const { me, savePrefs } = useSession();
  const can = useCan();
  const nav = useNavigate();
  const [i, setI] = useState(0);
  const finish = () => { savePrefs({ tour_done: true } as Partial<Prefs>); onClose(); };
  const box = useDialog<HTMLDivElement>(finish);  // Esc يغلق الجولة (كـ«تخطَّ»)، والتركيز يبقى داخلها ثم يعود
  if (!me) return null;
  const learner = isLearner(me.access, me.preferences.view_as_role);
  const bigOn = !!me.preferences.appearance?.big;
  const stops = tourStops(can, { firstRun, phone, learner });
  const s = stops[Math.min(i, stops.length - 1)];
  const last = i >= stops.length - 1;
  return (
    <div className="tour-back" role="dialog" aria-modal="true" aria-labelledby="tour-h">
      <div className="tour-card" ref={box} tabIndex={-1}>
        <span className="mu">الخطوة {i + 1} من {stops.length}</span>
        <h2 id="tour-h" style={{ margin: 0 }}>{s.title}</h2>
        <p style={{ margin: 0, lineHeight: 1.9 }}>{s.text}</p>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          {i > 0 && <button className="btn" onClick={() => setI(i - 1)}>السابق</button>}
          {!last && <button className="btn pri" onClick={() => setI(i + 1)}>التالي</button>}
          {s.big && <button className="btn" data-tour-big onClick={() => { void savePrefs(bigModeChanges(!bigOn) as unknown as Partial<Prefs>); }}>{bigOn ? "✓ الواجهة كبيرة (أعدها عادية)" : "نعم، كبّر الواجهة"}</button>}
          {last && <button className="btn pri" onClick={finish}>{learner ? "ابدأ التعلّم" : "ابدأ العمل"}</button>}
          {s.to && <button className="btn" onClick={() => { finish(); nav(s.to!); }}>{s.go}</button>}
          <span style={{ flex: 1 }} />
          {!last && <button className="linkish" onClick={finish}>تخطَّ الجولة</button>}
        </div>
      </div>
    </div>
  );
}
