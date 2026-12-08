// دليل الاستخدام داخل البرنامج: لكل قسم ما يفعله وكيف يُقرأ.
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { GLOSSARY } from "../hints/data";
import { SendToMarsadHelp } from "../components/SendToMarsadHelp";
import "../styles/assistant.css";

export const SECTIONS: { id: string; title: string; to?: string; body: string[] }[] = [
  { id: "start", title: "البداية", body: [
    "القائمة فيها ست وجهات: الرئيسية، الأخبار، التحقق، التحقيقات، التقارير، الإعدادات. والدليل من زر «؟» في الأعلى، ويفتح شرح الشاشة التي أنت فيها.",
    "في الرئيسية خانة واحدة: الصق رابطًا أو نصًا أو اسحب ملفًا، فيقترح البرنامج ما تفعله به.",
    "مظهر البرنامج ولغته لك وحدك، وتغيّرهما من «تفضيلاتي».",
    "ترى ما تسمح به أدوارك. إن احتجت شيئًا آخر فاطلبه من مدير البرنامج."] },
  { id: "sources", title: "المصادر والرصد", to: "/sources", body: [
    "الصق رابط موقع أو قناة تيليغرام أو يوتيوب، فيبدأ البرنامج متابعتها وحده.",
    "يحفظ البرنامج نسخة من كل خبر، ويكتشف إن عُدّل أو حُذف لاحقًا.",
    "إن توقف مصدر عن العمل ثلاث مرات يصلك تنبيه، فلا يتوقف شيء دون علمك."] },
  { id: "stories", title: "القصص والأشخاص والجهات", to: "/stories", body: [
    "الأخبار عن الحدث نفسه تُجمع في قصة واحدة: من نشر أولًا، ومن نقل عمّن، وأين تختلف الأرقام.",
    "صفحة كل شخص أو جهة تجمع تصريحاته ووعوده وما تناقض فيه."] },
  { id: "rumors", title: "الشائعات وبطاقة الادّعاء", to: "/rumors", body: [
    "سجّل الادّعاء، وأرفق به الصور والروابط والأدلة من البطاقة نفسها.",
    "الصحفي يقترح الحكم ومحرّر آخر يعتمده. لا حكم «قاطع» دون دليل قاطع.",
    "إن عادت شائعة مكشوفة بكلمات أخرى يصلك تنبيه فوري."] },
  { id: "campaigns", title: "الحملات المنسّقة وعودة الإشاعة", to: "/campaigns", body: [
    "«الحملات المنسّقة» تجمع النص نفسه تقريبًا حين تنشره 3 حسابات أو مواقع مختلفة فأكثر خلال 6 ساعات. ترى النص المشترك، والحسابات، وأول من نشر، وتوقيت النشر على رسم.",
    "المجموعة مؤشر لا حكم: نص وكالة أنباء تنقله المواقع يظهر هنا أيضًا. افحص الحسابات وتاريخها، ثم قرّر: «افتح ادّعاءً منها» أو «فُحصت» أو «ليست حملة».",
    "الفحص تلقائي كل عشر دقائق، وزر «افحص الحملات الآن» يفحص فورًا. المدير يغيّر النافذة وعدد الحسابات من «إعدادات الكشف».",
    "«عودة إشاعة»: إن شابه ادّعاء جديد ادّعاءً حُكم عليه قبل أكثر من 30 يومًا يظهر شريط بالحكم القديم ورابطه في البطاقة وفي الإدخال الذكي، ويصل تنبيه في الجرس. قارن التفاصيل قبل إعادة استعمال الحكم."] },
  { id: "send-to-marsad", title: "أرسل إلى المرصد: من المتصفح والهاتف", to: "/me", body: [
    "أرسل أي صفحة أو رابط أو صورة أو نص تقرؤه إلى المرصد بضغطة، فيصير ادّعاءً جديدًا باسمك والأصل محفوظ معه.",
    "الدخول برمز شخصي تنشئه من «تفضيلاتي». صلاحيته الوحيدة إنشاء ادّعاء، يظهر مرة واحدة، ينتهي بعد المدة التي تختارها، وتلغيه متى شئت."] },
  { id: "labs", title: "المختبرات: فحص الصور والفيديو والصوت", to: "/media-lab", body: [
    "اسحب الملف إلى المختبر. الملفات لا تُرسل إلى أي جهة خارجية.",
    "«قاطع» فقط لشهادة مصدر داخل الصورة (C2PA) من جهة موثوقة، أو نسخة أقدم من التاريخ المدّعى.",
    "بيانات الصورة المخفية وتحليل الضغط مؤشرات لا أدلة قاطعة."] },
  { id: "visual", title: "من أين جاءت الصورة؟ ومتى التُقطت؟", to: "/media-lab", body: [
    "«ابحث عن أصل الصورة» يفتحها في Google Lens وYandex وTinEye وBing. الصورة المحفوظة على جهازك تنسخها أو تنزّلها ثم تلصقها في المحرك بنفسك؛ لا يرسلها البرنامج لأحد.",
    "الفيديو تُستخرج منه لقطات عند كل تغيّر مشهد وعلى فواصل منتظمة، ولكل لقطة البحث نفسه و«أرفقها دليلًا».",
    "«المكان والوقت»: الصق رابط المكان من الخريطة، واختر التاريخ واتجاه الظل وطوله، فتظهر الساعات الممكنة لالتقاط الصورة وتُقارن بالوقت المدّعى. الحساب على جهازك دون إنترنت، ونتيجته مؤشر لا يكفي وحده للحكم."] },
  { id: "cases", title: "التحقيقات", to: "/cases", body: [
    "التحقيق مشفّر ولأعضائه فقط. ارفع الوثائق فيُستخرج نصها والأشخاص والجهات فيها.",
    "اربط كل معلومة في المسودة بدليلها؛ الجملة بلا دليل يظهر تحتها خط.",
    "«سجل من فتح الملف وعدّله» يحفظ كل فتح وتنزيل وتعديل، ويكشف أي عبث فيه."] },
  { id: "ratings", title: "تقييم المواقع", to: "/ratings", body: [
    "داخلي فقط ولا يُنشر. لا يظهر رقم قبل عدد كافٍ من الأخبار، ومع كل رقم دقته والأخبار التي حُسب منها.",
    "للجهة حق الرد، والرد المقبول يُخرج الخبر من الحساب."] },
  { id: "engines", title: "المساعد الذكي", to: "/engines", body: [
    "شغّله واختر: «على جهازي» مجاني ولا يخرج النص، أو «خدمة سحابية» أدق بمفتاح مدفوع.",
    "اقتراحاته للاستئناس. إن اختلفت المحركات يُعرض عليك الخلاف كاملًا، والقرار لك دائمًا.",
    "للخدمة المدفوعة حد إنفاق شهري يوقفها عند بلوغه."] },
  { id: "tools", title: "أدوات التحقق", to: "/tools", body: [
    "«هل تحقق منها أحد قبلي؟» على بطاقة الادّعاء يبحث في مواقع التحقق العالمية وفي سجل البرنامج.",
    "البلاغات، والأرقام الرسمية، والوعود، وتفريغ التسجيلات، وحفظ الصفحات: كل أداة بسطر يشرحها في صفحة «أدوات التحقق».",
    "حفظ الصفحة في «أرشيف الإنترنت» العام اختياري، لأنه يرسل الرابط إلى جهة خارجية."] },
  { id: "org", title: "توزيع العمل والتصحيحات", to: "/tools/workflow", body: [
    "يسند المحرّر الادّعاء إلى صحفي بأولوية (عاجل، مهم، عادي)، فتبدأ مهلة ويصل تنبيه قبل انتهائها.",
    "تعديل حكم معتمد تصحيح: يُكتب سببه ويُحفظ في «سجل التصحيحات».",
    "ربط البرنامج ببرامج أخرى (الواجهة البرمجية) في الإدارة، لقسم التقنية."] },
  { id: "alerts", title: "التنبيهات والتقارير", to: "/reports", body: [
    "التنبيهات في الجرس أعلى الشاشة، وتصلك على تيليغرام إن ربطته من «تفضيلاتي».",
    "الموجز الصباحي والتقرير الأسبوعي يُنشآن وحدهما، وتصدّرهما Word أو PDF أو Excel."] },
  { id: "stats", title: "الإحصاءات", to: "/stats", body: [
    "كل رقم يُنقر فيفتح ما حُسب منه.",
    "«متوسط وقت التحقق» من أول ظهور الادّعاء إلى اعتماد حكمه.",
    "أرقام الفريق داخلية للعمل، تصف حجمه ولا ترتّب الأشخاص."] },
  { id: "training", title: "التدريب", to: "/training", body: [
    "التمرين يُصحَّح فورًا ويظهر الحل النموذجي بعد إجابتك. تصحيح المدرّب يتقدّم على التصحيح الآلي."] },
  { id: "data", title: "البيانات والنسخ الاحتياطي", to: "/admin/settings", body: [
    "كل ملفاتك في مجلد واحد يمكن نقله من الإدارة دون حذف القديم.",
    "نسخة احتياطية تُؤخذ كل يوم، ويمكن الاستعادة منها."] },
];

export function Help() {
  const [q, setQ] = useState("");
  const [params, setParams] = useSearchParams();
  const topic = params.get("topic");
  const [all, setAll] = useState(false);
  // زر «؟» يفتح الدليل على قسم الشاشة التي كان فيها المستخدم وحده أولًا
  const current = SECTIONS.find((s) => s.id === topic) ?? SECTIONS[0];
  useEffect(() => { setAll(false); window.scrollTo({ top: 0 }); }, [topic]);
  const query = q.trim();
  const shown = query ? SECTIONS.filter((s) => (s.title + s.body.join(" ")).includes(query)) : all ? SECTIONS : [current];
  const gloss = Object.entries(GLOSSARY).filter(([k, v]) => !query || (k + v).includes(query));
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <section className="card">
        <h2>دليل الاستخدام</h2>
        <input className="inp" value={q} onChange={(e) => setQ(e.target.value)} placeholder="ابحث في الدليل" aria-label="ابحث في الدليل" />
        <nav className="hp-index" aria-label="أقسام الدليل">
          {SECTIONS.map((s) => <button key={s.id} className={!query && !all && current.id === s.id ? "on" : ""} aria-current={!query && !all && current.id === s.id ? "page" : undefined}
            onClick={() => { setQ(""); setParams({ topic: s.id }); }}>{s.title}</button>)}
          <button className={all && !query ? "on" : ""} onClick={() => { setQ(""); setAll(true); }}>كل الأقسام</button>
        </nav>
        <span className="mu">قف على أي زر أو عنوان ليظهر شرحه. زر المصباح في الأعلى يخفي التلميحات ويظهرها. <Link to="/?tour=1" data-hint="جولة قصيرة تعرّفك بالبرنامج في دقيقة.">أعد الجولة التعريفية</Link></span>
      </section>
      {shown.map((s) => (
        <section key={s.id} id={s.id} className="card">
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}><h2 style={{ flex: 1 }}>{s.title}</h2>{s.to && <Link className="btn sm" to={s.to}>افتح القسم</Link>}</div>
          <ul className="hp-steps">{s.body.map((b) => <li key={b}>{b}</li>)}</ul>
          {s.id === "send-to-marsad" && <SendToMarsadHelp />}
        </section>
      ))}
      {!shown.length && <span className="mu">لا نتيجة. جرّب كلمة أخرى، أو اختر قسمًا من الأعلى.</span>}
      <section id="glossary" className="card">
        <h2>قاموس المصطلحات</h2>
        <span className="mu">كلمات قد تقابلها، بلغة بسيطة.</span>
        <dl className="hp-gloss">
          {gloss.map(([k, v]) => (<span key={k} style={{ display: "contents" }}><dt>{k}</dt><dd>{v}</dd></span>))}
        </dl>
      </section>
    </div>
  );
}

/** «؟»: شرح الشاشة الحالية في لوحة جانبية فوقها، دون مغادرتها، ورابط للدليل كاملًا. */
export function HelpDrawer({ topic, onClose }: { topic: string; onClose: () => void }) {
  const s = SECTIONS.find((x) => x.id === topic) ?? SECTIONS[0];
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    box.current?.focus();
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="help-drawer-back" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <aside ref={box} className="help-drawer" role="dialog" aria-modal="true" aria-labelledby="hd-title" tabIndex={-1}>
        <div className="help-drawer-head">
          <h2 id="hd-title">{s.title}</h2>
          <button type="button" className="btn sm" onClick={onClose} aria-label="إغلاق الشرح">إغلاق</button>
        </div>
        <ul className="hp-steps">{s.body.map((b) => <li key={b}>{b}</li>)}</ul>
        <div className="help-drawer-foot">
          <Link className="btn sm pri" to={`/help?topic=${s.id}`} onClick={onClose}>افتح الدليل كاملًا</Link>
          <Link className="btn sm" to="/?tour=1" onClick={onClose}>الجولة التعريفية</Link>
        </div>
      </aside>
    </div>
  );
}
