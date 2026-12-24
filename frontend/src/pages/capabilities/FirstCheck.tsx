// «أول تحقق في 5 دقائق»: جولة تجريبية للطالب على بطاقة ادّعاء كاملة بمثال جاهز («جرّب بمثال»).
// كل شيء في المتصفح: لا يُسجَّل ادّعاء ولا يُنشر شيء. في النهاية يُحفظ أنه أكملها (تفضيلاته) فلا تُعرض له مرة ثانية.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useSession } from "../../session";

const SAMPLE = {
  message: "⚠️ عاجل: صورة الفيضان في وسط البلد اليوم! الماء وصل للطابق الأول، انشروها ليصل التحذير للجميع 🙏\n(تمت إعادة توجيهه عدة مرات)",
  sentences: [
    { t: "انشروها ليصل التحذير للجميع", ok: false, why: "طلب نشر، لا واقعة تُفحص." },
    { t: "الصورة لفيضان في وسط البلد اليوم، والماء وصل للطابق الأول", ok: true, why: "واقعة محددة بمكان وزمان: يمكن فحصها." },
    { t: "عاجل!", ok: false, why: "كلمة تهويل، لا شائعة." },
  ],
  evidence: [
    { t: "البحث العكسي: الصورة نفسها منشورة في موقع إخباري عام 2019 عن فيضان في بلد آخر", grade: "قاطع", ok: true },
    { t: "تعليقات كثيرة تقول «الله يستر»", grade: "لا يكفي", ok: false },
    { t: "نشرة الطقس اليوم: أمطار خفيفة في العاصمة", grade: "مؤشر قوي", ok: false },
  ],
};
const LABELS = ["صحيح", "صحيح جزئيًا", "مضلل", "مفبرك", "غير مؤكد"];
const STEPS = ["الشائعة", "الأدلة", "شوهدت من قبل؟", "الحكم", "الرد الجاهز"];

export function FirstCheck() {
  const { me, savePrefs } = useSession();
  const [step, setStep] = useState(0);
  const [pick, setPick] = useState<number | null>(null);
  const [ev, setEv] = useState<number | null>(null);
  const [label, setLabel] = useState("");
  const [start] = useState(() => Date.now());
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const secs = Math.max(0, 300 - Math.floor((now - start) / 1000));
  const left = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
  const right = label === "مضلل" || label === "مفبرك";
  const reply = `*مضلل*: صورة «فيضان وسط البلد اليوم» قديمة.\nالصورة منشورة عام 2019 عن فيضان في بلد آخر (وجدناها بالبحث العكسي)، ونشرة الطقس اليوم لا تذكر فيضانًا.`;
  const finish = () => { if (me && !me.preferences.first_check_done) void savePrefs({ first_check_done: true }); setStep(5); };
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14, maxWidth: 820 }} data-first-check>
      <section className="card">
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>أول تحقق في 5 دقائق</h2>
          <span className="pill p-n" aria-label="الوقت المتبقي">{step < 5 ? `⏱ ${left}` : "انتهيت"}</span>
        </div>
        <span className="mu">مثال جاهز يمرّ بأقسام بطاقة الشائعة كلها. تجربة فقط: لا تُحفظ شائعة ولا يُنشر شيء.</span>
        <ol className="chips" style={{ listStyle: "none", padding: 0, display: "flex", gap: 6, flexWrap: "wrap" }} aria-label="الخطوات">
          {STEPS.map((s, i) => <li key={s} className={`chip${i === step ? " on" : ""}`} aria-current={i === step ? "step" : undefined}>{i + 1}. {s}</li>)}
        </ol>
      </section>

      {step === 0 && <section className="card" data-fc-step="1">
        <h3>1. ما الادّعاء المراد التحقق منه؟</h3>
        <div className="share-text" dir="auto">{SAMPLE.message}</div>
        <span className="mu">اختر الجملة التي فيها واقعة يمكن التحقق منها:</span>
        {SAMPLE.sentences.map((s, i) => <label key={i} className="chk"><input type="radio" name="fc-claim" checked={pick === i} onChange={() => setPick(i)} />{s.t}</label>)}
        {pick !== null && <div className={`msg ${SAMPLE.sentences[pick].ok ? "ok" : "warn"}`} role="status">{SAMPLE.sentences[pick].why}</div>}
        <button className="btn pri" disabled={pick === null || !SAMPLE.sentences[pick].ok} onClick={() => setStep(1)}>التالي: الأدلة</button>
      </section>}

      {step === 1 && <section className="card" data-fc-step="2">
        <h3>2. أي دليل يحسم الأمر؟</h3>
        <span className="mu">في البطاقة الحقيقية تضيف الأدلة من «الصور والفيديو» و«الأرشفة» والروابط، ولكل دليل درجة.</span>
        {SAMPLE.evidence.map((e, i) => <label key={i} className="chk"><input type="radio" name="fc-ev" checked={ev === i} onChange={() => setEv(i)} />{e.t} <span className="pill p-n">{e.grade}</span></label>)}
        {ev !== null && <div className={`msg ${SAMPLE.evidence[ev].ok ? "ok" : "warn"}`} role="status">{SAMPLE.evidence[ev].ok ? "صحيح: الصورة نفسها أقدم من الحدث المزعوم، وهذا دليل قاطع." : "هذا لا يحسم: ابحث عن دليل يثبت أصل الصورة."}</div>}
        <button className="btn pri" disabled={ev === null || !SAMPLE.evidence[ev].ok} onClick={() => setStep(2)}>التالي</button>
      </section>}

      {step === 2 && <section className="card" data-fc-step="3">
        <h3>3. هل رأيناها من قبل؟</h3>
        <div className="msg warn" role="status"><b>شوهدت من قبل: هذه الصورة شبيهة جدًا بصورة هي دليل في الشائعة #12 (حكمها: مفبرك)</b>
          <p style={{ margin: "4px 0" }}>«صورة فيضان في الزرقاء» — قبل سنة.</p></div>
        <span className="mu">حين تعود الصورة نفسها بقصة جديدة، يُظهر البرنامج هذا الشريط وحده. القرار لك: افتح الشائعة القديمة وقارن.</span>
        <button className="btn pri" onClick={() => setStep(3)}>التالي: الحكم</button>
      </section>}

      {step === 3 && <section className="card" data-fc-step="4">
        <h3>4. ما الحكم؟</h3>
        <div className="seg" role="group" aria-label="الحكم">{LABELS.map((l) => <button key={l} className={label === l ? "on" : ""} aria-pressed={label === l} onClick={() => setLabel(l)}>{l}</button>)}</div>
        {label && <div className={`msg ${right ? "ok" : "warn"}`} role="status">{right ? "صحيح: الصورة حقيقية لكنها من حدث آخر، فنُشرت بسياق مضلل. (يقبل كثيرون «مفبرك» أيضًا؛ في الواقع يناقش المحرّر الفرق.)" : "راجع الدليل: الصورة قديمة ومن مكان آخر."}</div>}
        <span className="mu">في العمل الحقيقي: الحكم مسودة حتى يعتمده محرّر غير كاتبه (المراجعة الثنائية).</span>
        <button className="btn pri" disabled={!right} onClick={() => setStep(4)}>التالي: الرد</button>
      </section>}

      {step === 4 && <section className="card" data-fc-step="5">
        <h3>5. الرد الجاهز</h3>
        <span className="mu">بعد الاعتماد يجهّز البرنامج ردًا قصيرًا: الحكم وسبب في سطر والرابط.</span>
        <div className="share-text" dir="auto">{reply}</div>
        <button className="btn pri" onClick={finish}>أنهيت التجربة</button>
      </section>}

      {step === 5 && <section className="card" data-fc-step="done">
        <div className="msg ok" role="status">أحسنت! أكملت أول تحقق: شائعة، دليل قاطع، «شوهدت من قبل»، حكم، ورد جاهز.</div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <Link className="btn pri" to="/training">إلى الدروس والتمارين</Link>
          <button className="btn" onClick={() => { setStep(0); setPick(null); setEv(null); setLabel(""); }}>أعد التجربة</button>
        </div>
      </section>}
    </div>
  );
}
