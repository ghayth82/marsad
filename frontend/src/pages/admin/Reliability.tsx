// الموثوقية في الإدارة: إنهاء الجلسة بعد عدم النشاط، فتح «ملف النقل»، وإشارات «صحة النظام» (التنبيهات بما يُفعل،
// الطوابير، العالق، الذاكرة، نمو القاعدة، فهرس البحث، تجربة الاسترداد، وملف التشخيص).
import { useEffect, useState } from "react";
import { api, apiForm } from "../../api";
import { PasswordInput } from "../../ui/PasswordInput";
import { askConfirm } from "../../ui/confirm";
import { type Job, withJob } from "../../lib/jobs";
import { type ImportResult, waitImport } from "../../lib/transferImport";
import { W, agoCount, countAr, fmtDateTimeAr, sizeAr } from "../../lib/i18n";

type Idle = { minutes: number; privileged_minutes: number; privileged_roles: string[]; absolute_hours: number };

/** مدة عدم النشاط قبل إنهاء الجلسة، وأقصر لأدوار حساسة. */
export function IdlePolicy() {
  const [st, setSt] = useState<Idle | null>(null);
  const [roles, setRoles] = useState<{ key: string; name_ar: string }[]>([]);
  const [msg, setMsg] = useState("");
  useEffect(() => {
    api<Idle>("/api/admin/settings/session").then(setSt).catch(() => {});
    api<{ key: string; name_ar: string }[]>("/api/admin/roles").then(setRoles).catch(() => {});
  }, []);
  if (!st) return null;
  const save = async (next: Idle) => {
    setMsg("");
    try { setSt(await api<Idle>("/api/admin/settings/session", { method: "PUT", body: next })); setMsg("حُفظ."); }
    catch (x) { setMsg((x as Error).message); }
  };
  const toggle = (k: string) => save({ ...st, privileged_roles: st.privileged_roles.includes(k) ? st.privileged_roles.filter((x) => x !== k) : [...st.privileged_roles, k] });
  return (
    <section className="card" aria-label="إنهاء الجلسة بعد عدم النشاط">
      <h2>إنهاء الجلسة بعد عدم النشاط</h2>
      <span className="mu" style={{ fontSize: 12 }}>على جهاز مشترك في غرفة الأخبار: إن لم يكتب المستخدم أو يضغط شيئًا طوال المدة تنتهي جلسته، ويدخل من جديد دون أن يضيع ما كتبه في الصفحة. الصفحة المفتوحة وحدها لا تُبقي الجلسة. 0 = لا تنتهي إلا بعد {countAr(st.absolute_hours, W.hour)} من الدخول.</span>
      <label className="fld">للجميع (بالدقائق)
        <input className="inp" type="number" min={0} max={1440} aria-label="مدة عدم النشاط للجميع" defaultValue={st.minutes}
          onBlur={(e) => Number(e.target.value) !== st.minutes && save({ ...st, minutes: Number(e.target.value) })} /></label>
      <label className="fld">أقصر للأدوار المؤشّرة (بالدقائق)
        <input className="inp" type="number" min={0} max={1440} aria-label="مدة عدم النشاط للأدوار الحساسة" defaultValue={st.privileged_minutes}
          onBlur={(e) => Number(e.target.value) !== st.privileged_minutes && save({ ...st, privileged_minutes: Number(e.target.value) })} /></label>
      {roles.map((r) => (
        <label className="chk" key={r.key}><input type="checkbox" checked={st.privileged_roles.includes(r.key)} onChange={() => toggle(r.key)} />{r.name_ar}</label>
      ))}
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}

/** فتح ملف نقل يستبدل كل البيانات الحالية (بعد نسخة أمان كاملة). على جهاز جديد يُفتح من شاشة الإعداد الأول. */
export function TransferImport() {
  const [file, setFile] = useState<File | null>(null);
  const [f, setF] = useState({ passphrase: "", password: "", confirm: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    if (!file) return;
    if (!(await askConfirm({ title: "استبدال كل البيانات", message: "كل ما في البرنامج الآن (الحسابات والشائعات والتحقيقات والإعدادات) يُستبدل بما في الملف. تُؤخذ نسخة أمان كاملة أولًا، وتنتهي كل الجلسات فيدخل الجميع بحسابات الملف.", ok: "استبدل", danger: true }))) return;
    setBusy(true); setMsg(null);
    const form = new FormData();
    form.append("file", file); form.append("passphrase", f.passphrase); form.append("password", f.password); form.append("confirm", f.confirm);
    try {
      const first = await apiForm<Job<ImportResult> & { safety_copy: string }>("/api/admin/transfer/import", form);
      const r = await waitImport(first, (t) => setMsg({ ok: true, text: t }));
      setMsg({ ok: true, text: `فُتح ملف النقل: ${countAr(r.records, { one: "سجل", two: "سجلان", few: "سجلات", many: "سجلًا" })} و${countAr(r.files, W.file)} (من نسخة ${fmtDateTimeAr(r.from)}). نسخة الأمان قبله: ${first.safety_copy}. ادخل من جديد بحسابك في الملف.` });
      setTimeout(() => { window.location.href = "/login"; }, 4000);
    } catch (x) { setMsg({ ok: false, text: (x as Error).message }); } finally { setBusy(false); }
  };
  return (
    <details className="card" aria-label="فتح ملف نقل">
      <summary><b>فتح ملف نقل هنا</b> <span className="mu" style={{ fontSize: 12 }}>(يستبدل كل البيانات)</span></summary>
      <span className="mu" style={{ fontSize: 12 }}>على جهاز جديد: افتح الملف من شاشة الإعداد الأول قبل إنشاء أي حساب. هنا لاستبدال كل ما في هذا البرنامج بما في الملف، بعد نسخة أمان كاملة. الملف الأكبر من 640 ميغابايت يُفتح بالأمر في «الدليل».</span>
      <input type="file" accept=".marsad" aria-label="ملف النقل" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <PasswordInput className="inp" autoComplete="off" value={f.passphrase} onChange={(e) => setF({ ...f, passphrase: e.target.value })} placeholder="عبارة مرور الملف" aria-label="عبارة مرور ملف النقل للفتح" />
      <PasswordInput className="inp" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} placeholder="كلمة مرورك" aria-label="كلمة مرورك" />
      <input className="inp" value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} placeholder="اكتب «استبدل» للتأكيد" aria-label="تأكيد الاستبدال" />
      <button className="btn sm" disabled={busy || !file || f.passphrase.length < 8 || !f.password || f.confirm.trim() !== "استبدل"}
        data-why={!file ? "اختر ملف النقل" : f.passphrase.length < 8 ? "اكتب عبارة مرور الملف" : !f.password ? "اكتب كلمة مرورك" : "اكتب «استبدل»"} onClick={go}>
        {busy ? "يُفتح…" : "افتح الملف واستبدل"}</button>
      {msg && <div className={`msg ${msg.ok ? "" : "err"}`} role="status">{msg.text}</div>}
    </details>
  );
}

export type HealthSignals = {
  mode?: string;
  memory?: { rss: number | null; available: number | null; total: number | null };
  queues?: { queue: string; waiting: number; oldest_wait_s: number; running: number; longest_s: number; longest_task: string | null }[] | null;
  stuck?: { backups: { id: string; name: string; since: string | null; stale: boolean }[]; jobs_running: number; jobs_stale: number };
  growth?: { week_bytes: number | null; since?: string | null; samples: number };
  search?: { available: boolean; reachable: boolean | null; kinds?: { kind: string; label: string; db: number; index: number | null; lag: number | null }[];
    last?: { at: string; ok: boolean; message?: string } | null };
  backups?: { packages: { id: string; name: string; last_drill_ok_at?: string | null; last_drill_ok?: boolean | null; scheduled: boolean }[] };
  warnings?: { level: "err" | "warn"; text: string; fix: string }[];
};

const QUEUE_AR: Record<string, string> = { fast: "النبضة والتنبيهات", monitor: "فحص المصادر", system: "النسخ والتقييم والمرصد" };
const mins = (s: number) => agoCount(Math.max(1, Math.round(s / 60)), W.minute);

/** التنبيهات أعلى صفحة «صحة النظام»: المشكلة وما يُفعل لها. */
export function HealthWarnings({ h }: { h: HealthSignals }) {
  if (!h.warnings?.length) return <div className="msg ok" role="status">لا مشكلات ظاهرة الآن.</div>;
  return <>{h.warnings.map((w, i) => (
    <div key={i} className={`msg ${w.level === "err" ? "err" : "warn"}`} role="alert" data-health-warning>
      <b>{w.text}</b><br /><span>ما العمل: {w.fix}</span>
    </div>
  ))}</>;
}

/** بقية الإشارات: الطوابير، العالق، الذاكرة، نمو القاعدة، فهرس البحث، وتجربة الاسترداد، وملف التشخيص. */
export function HealthMore({ h, reload, diag = true }: { h: HealthSignals; reload: () => void; diag?: boolean }) {
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const rebuild = async () => {
    setBusy(true); setMsg("");
    try {
      const first = await api<Job<{ ok?: boolean; rebuilt?: Record<string, number>; skipped?: string }>>("/api/admin/search/rebuild", { method: "POST" });
      const r = await withJob(first, () => setMsg("يُعاد بناء الفهرس في الخلفية…"));
      setMsg(r.skipped || (r.ok ? "أُعيد بناء فهرس البحث." : "تعذّر الوصول إلى محرك البحث."));
      reload();
    } catch (x) { setMsg((x as Error).message); } finally { setBusy(false); }
  };
  const daily = h.backups?.packages.find((p) => p.id === "daily") ?? h.backups?.packages.find((p) => p.scheduled);
  return (
    <>
      <section className="card" aria-label="العامل والذاكرة">
        <h2>العامل والذاكرة</h2>
        {h.queues === null || h.queues === undefined
          ? <span className="mu" style={{ fontSize: 12 }}>الطوابير تظهر على PostgreSQL (برنامج الجهاز والخادم).</span>
          : !h.queues.length ? <div className="row"><span className="f">الطوابير</span><b>لا مهام تنتظر</b></div>
          : h.queues.map((q) => (
            <div className="row" key={q.queue}><span className="f">{QUEUE_AR[q.queue] ?? q.queue}</span>
              <b>{q.waiting ? `${q.waiting} تنتظر (أقدمها منذ ${mins(q.oldest_wait_s)})` : "لا شيء ينتظر"}{q.running ? ` · تعمل الآن: ${q.longest_task ?? ""} منذ ${mins(q.longest_s)}` : ""}</b></div>
          ))}
        {h.stuck && (h.stuck.backups.length > 0 || h.stuck.jobs_running > 0) && (
          <div className="row"><span className="f">تعمل الآن</span>
            <b>{h.stuck.backups.map((b) => `${b.name}${b.stale ? " (توقفت)" : ""}`).join("، ")}{h.stuck.jobs_running ? ` ${countAr(h.stuck.jobs_running, { one: "مهمة", two: "مهمتان", few: "مهام", many: "مهمة", fem: true })}` : ""}{h.stuck.jobs_stale ? ` (منها ${h.stuck.jobs_stale} انقطعت)` : ""}</b></div>
        )}
        {h.memory?.rss != null && <div className="row"><span className="f">ذاكرة البرنامج</span><b>{sizeAr(h.memory.rss)}{h.memory.available != null ? ` · المتاح في الجهاز ${sizeAr(h.memory.available)}` : ""}</b></div>}
        {h.growth && <div className="row"><span className="f">نمو القاعدة</span><b>{h.growth.week_bytes != null ? `${h.growth.week_bytes >= 0 ? "+" : ""}${sizeAr(Math.abs(h.growth.week_bytes))} خلال أسبوع` : "يظهر بعد أيام من القياس"}</b></div>}
        {daily && <div className="row"><span className="f">آخر استرداد تجريبي ناجح</span><b>{daily.last_drill_ok_at ? fmtDateTimeAr(daily.last_drill_ok_at) : "لم يُجرَّب بعد (من «النسخ الاحتياطي»)"}</b></div>}
      </section>
      <section className="card" aria-label="فهرس البحث">
        <h2>فهرس البحث</h2>
        {!h.search?.available ? <span className="mu">البحث يعمل من قاعدة البيانات مباشرة على هذا التثبيت.</span> : <>
          {h.search.reachable === false && <div className="msg warn">محرك البحث لا يجيب الآن.</div>}
          {h.search.kinds?.map((k) => (
            <div className="row" key={k.kind}><span className="f">{k.label}</span>
              <b>{k.index == null ? "—" : `${k.index.toLocaleString("en")} من ${k.db.toLocaleString("en")}`}{k.lag ? ` · ينقصه ${k.lag.toLocaleString("en")}` : ""}</b></div>
          ))}
          {h.search.last && <span className="mu" style={{ fontSize: 12 }}>آخر توفيق: {fmtDateTimeAr(h.search.last.at)}{h.search.last.ok ? "" : ` (${h.search.last.message ?? "لم ينجح"})`}. يجري وحده كل ليلة.</span>}
          <button className="btn sm" disabled={busy} onClick={rebuild}>{busy ? "يُعاد البناء…" : "أعد بناء الفهرس"}</button>
        </>}
        {msg && <div className="msg" role="status">{msg}</div>}
      </section>
      {diag && <section className="card" aria-label="ملف التشخيص">
        <h2>ملف التشخيص</h2>
        <span className="mu" style={{ fontSize: 12 }}>لمن يساعدك في عطل: آخر جزء من سجلات التشغيل (بلا أرقام هواتف ولا بريد)، والإصدار، وهذه الصفحة. لا يحوي شائعات ولا أخبارًا ولا جهات اتصال.</span>
        <a className="btn sm" href="/api/admin/system-health/diagnostics" download>نزّل ملف التشخيص</a>
      </section>}
    </>
  );
}
