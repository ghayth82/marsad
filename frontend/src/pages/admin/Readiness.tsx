// «الإدارة ← الإعداد الأول» (E5): سبع خطوات اختيارية بعد إنشاء حساب المدير، ثم «فحوص الجاهزية» العشرة في الصفحة نفسها:
// كل فحص بسطر يقول ما ينقص وزر يصلحه. لا يُفعَّل شيء وحده. عدد الخطوات واحد في الشريط والصفحة والدليل (r1 #14).
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import type { Readiness } from "../../components/AppBanners";
import { useSubmit } from "../../ui/LoadState";

export const STEPS = ["اسم غرفة الأخبار", "نسخة على قرص آخر", "عبارة مرور النسخ", "من يعتمد الأحكام", "المصادر المقترحة", "بلد غرفة الأخبار", "سياستكم التحريرية (اختياري)"];

export function SetupWizard({ r, reload }: { r: Readiness; reload: () => unknown }) {
  const [i, setI] = useState(0);
  const [f, setF] = useState({ name: "", url: "" });
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const ok = (k: string) => !!r.checks.find((c) => c.key === k)?.ok;
  const run = (fn: () => Promise<unknown>, t: string) => guard(async () => {
    setM(null);
    try { await fn(); setM({ k: "ok", t }); await reload(); } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const ack = (key: string, t: string) => run(() => api("/api/onboarding/ack", { method: "POST", body: { key } }), t);
  const next = () => { setM(null); setI(Math.min(i + 1, STEPS.length - 1)); };
  const done = r.steps ? r.steps.map((x) => x.done) : ["newsroom", "backup_offdisk", "passphrase_saved", "approvers", "sources", "country", "policy"].map(ok);
  const [country, setCountry] = useState<{ code: string; choices: { code: string; name: string; complete: boolean }[] } | null>(null);
  useEffect(() => { if (i === 5 && !country) api<{ code: string; choices: { code: string; name: string; complete: boolean }[] }>("/api/newsroom/country").then(setCountry).catch(() => {}); }, [i, country]);
  return (
    <section className="card" id="setup" aria-labelledby="wz-h" data-setup-wizard>
      <h2 id="wz-h">إعداد البرنامج لغرفة أخبارك</h2>
      <span className="mu">سبع خطوات قصيرة، كلها اختيارية{r.steps ? ` (تمّ منها ${r.steps_done ?? 0})` : ""}. تخطَّ ما لا تحتاجه الآن؛ تبقى هنا في «الإدارة ← الإعداد الأول» لتعود إليها.</span>
      <ol className="chips" style={{ listStyle: "none", padding: 0, display: "flex", gap: 6, flexWrap: "wrap" }} aria-label="خطوات الإعداد">
        {STEPS.map((s, k) => <li key={s}><button type="button" className={`chip${k === i ? " on" : ""}`} aria-current={k === i ? "step" : undefined}
          onClick={() => { setM(null); setI(k); }}>{done[k] ? "✓ " : `${k + 1}. `}{s}<span className="sr-only">{done[k] ? ": تمّ" : ""}</span></button></li>)}
      </ol>
      {i === 0 && <div className="fld" data-step="newsroom">
        <b>اسم غرفة الأخبار ورابط موقعها</b>
        <span className="mu">يظهر على بطاقة النتيجة والردود الجاهزة والتقارير وصفحة الشفافية، بدل اسم محايد.</span>
        <label className="fld">الاسم<input className="inp" value={f.name} maxLength={200} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="مثل: غرفة أخبار الشمال" /></label>
        <label className="fld">رابط موقعكم (اختياري)<input className="inp" dir="ltr" value={f.url} maxLength={500} onChange={(e) => setF({ ...f, url: e.target.value })} placeholder="https://" /></label>
        <div className="row" style={{ gap: 8 }}>
          <button className="btn pri" disabled={busy || f.name.trim().length < 2} onClick={() => run(() => api("/api/onboarding/newsroom", { method: "POST", body: f }), "حُفظ اسم غرفة الأخبار.")}>احفظ</button>
          <button className="btn" onClick={next}>تخطَّ</button>
        </div>
      </div>}
      {i === 1 && <div className="fld" data-step="backup">
        <b>نسخة احتياطية على قرص آخر</b>
        <span className="mu">النسخة اليومية تُحفظ الآن على قرص البيانات نفسه. إن تعطّل القرص ضاعت البيانات ونسخها معًا. اختر مجلدًا على قرص خارجي أو USB في «التخزين ← مجلد النسخ الاحتياطي»، ثم خذ نسخة الآن.</span>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <Link className="btn pri" to="/admin/data/storage">اختر مجلد النسخ</Link>
          <button className="btn" disabled={busy} onClick={() => run(() => api("/api/admin/backup/packages/daily/run", { method: "POST" }), "بدأت النسخة الآن. نتيجتها في «النسخ الاحتياطي».")}>انسخ الآن</button>
          <button className="btn" onClick={next}>تخطَّ</button>
        </div>
      </div>}
      {i === 2 && <div className="fld" data-step="passphrase">
        <b>عبارة مرور النسخ</b>
        <span className="mu">النسخة اليومية مشفّرة بعبارة وضعها البرنامج. على هذا الجهاز لا تحتاجها؛ لفتح النسخ على جهاز آخر (بعد عطل هذا الجهاز) تحتاجها. اعرضها بكلمة مرورك واكتبها على ورقة أو في خزنة كلمات المرور.</span>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <Link className="btn" to="/admin/data/backup">اعرض عبارة المرور</Link>
          <button className="btn pri" disabled={busy || ok("passphrase_saved")} onClick={() => ack("passphrase_saved", "سُجّل أنك حفظتها خارج الجهاز.")}>حفظتها خارج الجهاز</button>
          <button className="btn" onClick={next}>تخطَّ</button>
        </div>
      </div>}
      {i === 3 && <div className="fld" data-step="approvers">
        <b>من يعتمد الأحكام؟</b>
        <span className="mu">الأفضل أن يعتمد الحكم محرّر غير كاتبه. ادعُ محرّرًا ثانيًا، أو اختر «أعمل وحدي»: تعتمد عملك بنفسك، ويُكتب «اعتماد ذاتي» على الحكم وفي سجل العمليات.</span>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <Link className="btn pri" to="/admin/team/users">ادعُ محرّرًا</Link>
          <button className="btn" disabled={busy} onClick={() => ack("solo", "سُجّل: تعمل وحدك، ويُكتب «اعتماد ذاتي» على أحكامك.")}>أعمل وحدي</button>
          <button className="btn" onClick={next}>تخطَّ</button>
        </div>
      </div>}
      {i === 4 && <div className="fld" data-step="sources">
        <b>المصادر المقترحة</b>
        <span className="mu">50 مصدرًا أردنيًا وعربيًا ودوليًا ومنصات تحقق. تعدّلها أو توقف ما لا تريده لاحقًا.</span>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button className="btn pri" disabled={busy || ok("sources")} onClick={() => run(() => api("/api/sources/seed", { method: "POST" }), "أُضيفت المصادر المقترحة.")}>أضف القائمة المقترحة (50)</button>
          <Link className="btn" to="/sources">أضف مصادري بنفسي</Link>
        </div>
      </div>}
      {i === 5 && <div className="fld" data-step="country">
        <b>بلد غرفة الأخبار</b>
        <span className="mu">يحدد الأماكن والمواسم والجهات الرسمية وهيئة الانتخابات. الأردن الحزمة الكاملة؛ غيره قالب تكمله لاحقًا من «الإدارة ← الفريق والأدوار ← بلد غرفة الأخبار».</span>
        <select className="inp" style={{ maxWidth: 260 }} aria-label="البلد" value={country?.code ?? "jo"} disabled={busy || !country}
          onChange={(e) => { const code = e.target.value; run(async () => { await api("/api/newsroom/country", { method: "PUT", body: { code } }); setCountry(country && { ...country, code }); }, "حُفظ البلد، وأُضيفت مواسمه وجهاته الرسمية."); }}>
          {country?.choices.map((c) => <option key={c.code} value={c.code}>{c.name}{c.complete ? "" : " (قالب)"}</option>)}
        </select>
        <div className="row" style={{ gap: 8 }}><button className="btn" onClick={next}>التالي</button>
          <Link className="btn" to="/admin/data/sample">جرّب على بيانات تجريبية أولًا</Link></div>
      </div>}
      {i === 6 && <div className="fld" data-step="policy">
        <b>سياستكم التحريرية (اختياري)</b>
        <span className="mu">صفحة واحدة تجمع كل قاعدة تحريرية يطبقها البرنامج (المراجعة الثنائية، المهل، الاعتراضات، «قبل النشر»، الرد على المبلّغين)، مع سببها، وتصدّرها مستند Word، ومنها نص المنهجية لصفحة الشفافية.</span>
        <div className="row" style={{ gap: 8 }}><Link className="btn pri" to="/admin/public/policy" onClick={() => { api("/api/onboarding/ack", { method: "POST", body: { key: "policy_seen" } }).catch(() => {}); }}>افتح «السياسة التحريرية»</Link>
          <button className="btn" disabled={busy || done[6]} onClick={() => ack("policy_seen", "سُجّلت الخطوة السابعة.")}>رأيتها</button></div>
      </div>}
      {m && <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap", borderTop: "1px solid var(--bd)", paddingTop: 8 }}>
        <button className="btn sm pri" disabled={busy} onClick={() => ack("wizard_done", "انتهى الإعداد. تجد الفحوص كلها في «فحوص الجاهزية» أدناه.")}>انتهيت</button>
        <button className="btn sm" disabled={busy} onClick={() => ack("wizard_skipped", "أُخفي الإعداد. تعود إليه من «فحوص الجاهزية» أدناه.")}>لاحقًا</button>
      </div>
    </section>
  );
}

/** «فحوص الجاهزية» (كانت «جاهزية غرفة الأخبار»): فحوص بزر إصلاح لكل منها، وشريط أحمر ما دام شيء ناقصًا. */
export function ReadinessPanel({ always = false }: { always?: boolean } = {}) {
  const [r, setR] = useState<Readiness | null>(null);
  const [err, setErr] = useState("");
  const [busy, guard] = useSubmit();
  const load = () => api<Readiness>("/api/onboarding/readiness").then((x) => { setR(x); setErr(""); }).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); }, []);
  if (!r) return err ? <div className="msg err" role="alert">{err}</div> : null;
  const missing = r.checks.filter((c) => !c.ok);
  return (
    <>
      {(always || r.wizard_open) && <SetupWizard r={r} reload={load} />}
      <section className="card" aria-labelledby="rd-h" data-readiness>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <h2 id="rd-h" style={{ flex: 1 }}>فحوص الجاهزية</h2>
          <span className={`pill ${missing.length ? "p-warn" : "p-ok"}`}>{r.done} من {r.total} فحوص</span>
        </div>
        {missing.length > 0 && <div className="msg err" role="alert">{missing.length === 1 ? "ينقص شيء واحد" : `تنقص ${missing.length} أشياء`} لتعمل غرفة الأخبار بأمان. ابدأ بالأعلى.</div>}
        {[...missing, ...r.checks.filter((c) => c.ok)].map((c) => (
          <div key={c.key} className="row" style={{ flexWrap: "wrap" }} data-check={c.key}>
            <span className={`pill ${c.ok ? "p-ok" : "p-warn"}`} aria-hidden="true">{c.ok ? "✓" : "!"}</span>
            <span className="f"><b>{c.title}</b><span className="sr-only">{c.ok ? ": جاهز" : ": ناقص"}</span><br /><span className="mu" style={{ fontSize: 14 }}>{c.detail}</span></span>
            {!c.ok && <Link className="btn sm" to={c.fix}>{c.fix_label}</Link>}
            {!c.ok && c.ack && <button className="btn sm" disabled={busy} onClick={() => guard(async () => {
              await api("/api/onboarding/ack", { method: "POST", body: { key: c.ack } }); await load();
            })}>{c.ack === "solo" ? "أعمل وحدي" : "حفظتها خارج الجهاز"}</button>}
          </div>
        ))}
        {!always && !r.wizard_open && <button className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => guard(async () => {
          await api("/api/onboarding/ack", { method: "POST", body: { key: "wizard_skipped", value: false } });
          await api("/api/onboarding/ack", { method: "POST", body: { key: "wizard_done", value: false } }); await load();
        })}>افتح خطوات الإعداد الأول</button>}
      </section>
    </>
  );
}
