import { C2paTrust, LabToolsAdmin } from "./LabTools";
import { OpsPanels } from "./OpsPanels";  // الإصدار والتحديث والاتصال والصيانة والجهاز (K4)
import { PasswordInput } from "../../ui/PasswordInput";
import { askConfirm } from "../../ui/confirm";
import { type Job, withJob } from "../../lib/jobs";
import { useEffect, useState } from "react";
import { api, apiForm } from "../../api";
import { W, agoCount, countAr, fmtDateTimeAr, sizeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { HealthMore, type HealthSignals, HealthWarnings, IdlePolicy, TransferImport } from "./Reliability";

// داخل برنامج سطح المكتب: نافذة اختيار مجلد وإعادة تشغيل فورية
type TauriBridge = { core: { invoke: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T> } };
export const tauri = (): TauriBridge | undefined => (window as unknown as { __TAURI__?: TauriBridge }).__TAURI__;

type Disk = { path: string; free_gb: number; total_gb: number; label?: string };
type Storage = {
  data_dir: string; backup_dir: string; restart_required: boolean; data_path?: string; backup_path?: string;
  pending: { data_dir: string | null; backup_dir: string | null; move_data: boolean; requested_by: string; requested_at: string } | null;
  last_error: { message: string; at: string } | null;
  history: { from: { data_dir: string }; to: { data_dir: string }; requested_by: string; applied_at: string }[];
  host: { data: Disk; backups: Disk; drives: Disk[]; backup_fallback: boolean; warnings: string[] } | null;
};

export function Settings() {
  const can = useCan();
  return (
    <div className="cols">
      <div className="grow">{can("system.manage") && <><StorageCard /><FilesCard /></>}</div>
      <div className="side">{can("users.manage") && <><FourEyes /><SecurityPolicy /><IdlePolicy /></>}{can("system.manage") && <><Privacy /><Transfer /><TransferImport /><TelegramBot /><FactCheckKey /><ReportSchedule /><Sanctions /></>}</div>
      {can("system.manage") && <div className="grow"><SocialProviders /><C2paTrust /><LabToolsAdmin /></div>}
    </div>
  );
}

export function FourEyes() {
  const [on, setOn] = useState<boolean | null>(null);
  const [approvers, setApprovers] = useState<number | null>(null);
  useEffect(() => { api<{ enabled: boolean; approvers?: number }>("/api/admin/settings/four-eyes").then((r) => { setOn(r.enabled); setApprovers(r.approvers ?? null); }); }, []);
  return (
    <section className="card">
      <h2>قاعدة «المراجعة الثنائية»</h2>
      <span className="mu">إن فُعّلت: من كتب الحكم أو المسودة أو التقييم لا يعتمده بنفسه، حتى لو كان محرّرًا أيضًا. مفعّلة افتراضيًا في كل تثبيت جديد.</span>
      {on && approvers !== null && approvers <= 1 && <div className="msg warn">يملك صلاحية الاعتماد الآن شخص واحد فقط، فيُسمح له باعتماد عمله مع تنبيه صريح في كل مرة. أضِف محرّرًا ثانيًا لتعمل القاعدة كاملة.</div>}
      <label className="chk">
        <input type="checkbox" checked={!!on} disabled={on === null}
          onChange={async (e) => { const r = await api<{ enabled: boolean }>("/api/admin/settings/four-eyes", { method: "PUT", body: { enabled: e.target.checked } }); setOn(r.enabled); }} />
        مفعّلة
      </label>
    </section>
  );
}

export function StorageCard() {
  const [st, setSt] = useState<Storage | null>(null);
  const [f, setF] = useState({ data_dir: "", backup_dir: "", move_data: true });
  const [err, setErr] = useState("");
  const load = () => api<Storage>("/api/admin/storage").then(setSt).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  if (!st) return <section className="card"><h2>التخزين</h2>{err && <div className="msg err">{err}</div>}</section>;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr("");
    try {
      setSt(await api<Storage>("/api/admin/storage", { method: "POST", body: { data_dir: f.data_dir || null, backup_dir: f.backup_dir === "" ? null : f.backup_dir, move_data: f.move_data } }));
    } catch (x) { setErr((x as Error).message); }
  };

  return (
    <section className="card">
      <h2>التخزين</h2>
      <div className="row"><span className="f">مجلد البيانات<br /><code dir="ltr">{st.host?.data.path ?? st.data_path ?? st.data_dir}</code></span>{st.host && <span className="pill p-n">{st.host.data.free_gb} غيغابايت فارغة</span>}</div>
      <div className="row"><span className="f">النسخ الاحتياطي<br /><code dir="ltr">{st.host?.backups.path ?? st.backup_path ?? (st.backup_dir || "النسخ الاحتياطي (داخل مجلد البيانات)")}</code></span>{st.host && <span className="pill p-n">{st.host.backups.free_gb} غيغابايت فارغة</span>}</div>
      {st.host?.backup_fallback && <div className="msg warn">قرص النسخ الاحتياطي غير موصول؛ تُحفظ النسخ مؤقتًا داخل مجلد البيانات.</div>}
      {st.last_error && <div className="msg err">لم يُطبَّق آخر تغيير: {st.last_error.message}</div>}
      {st.pending ? (
        <div className="msg warn" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <span>تغيير معلّق إلى <code dir="ltr">{st.pending.data_dir ?? st.pending.backup_dir}</code> ({st.pending.move_data ? "مع نقل البيانات" : "مجلد جديد فارغ"}). يُطبَّق عند إعادة تشغيل البرنامج، ولا يُحذف المجلد القديم.</span>
          <div className="tabs">
            {tauri() && <button className="btn sm pri" onClick={() => tauri()!.core.invoke("restart_services")}>أعد التشغيل الآن وطبّق التغيير</button>}
            <button className="btn sm" onClick={async () => setSt(await api<Storage>("/api/admin/storage/pending", { method: "DELETE" }))}>إلغاء الطلب</button>
          </div>
        </div>
      ) : (
        <form onSubmit={submit} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <h3>تغيير المكان</h3>
          {!!st.host?.drives.length && (
            <div className="tabs">
              {st.host.drives.map((d) => (
                <button type="button" key={d.path} className="btn sm" onClick={() => setF({ ...f, data_dir: d.path.replace(/[\\/]$/, "") + (d.path.includes("\\") ? "\\Marsad" : "/marsad") })}>
                  {d.label ? `${d.label} ` : ""}<span dir="ltr">{d.path}</span> · {d.free_gb} غ.ب فارغة
                </button>
              ))}
            </div>
          )}
          <label className="fld">مجلد البيانات الجديد<input className="inp" dir="ltr" value={f.data_dir} onChange={(e) => setF({ ...f, data_dir: e.target.value })} placeholder="D:\Marsad" /></label>
          {tauri() && <div><button type="button" className="btn sm" onClick={async () => { const d = await tauri()!.core.invoke<string | null>("pick_folder"); if (d) setF({ ...f, data_dir: d }); }}>اختيار مجلد…</button></div>}
          <label className="chk"><input type="checkbox" checked={f.move_data} onChange={(e) => setF({ ...f, move_data: e.target.checked })} />انقل بياناتي الحالية إليه</label>
          <label className="fld">مجلد النسخ الاحتياطي (قرص خارجي مثلًا)<input className="inp" dir="ltr" value={f.backup_dir} onChange={(e) => setF({ ...f, backup_dir: e.target.value })} placeholder="E:\MarsadBackups" /></label>
          {err && <div className="msg err">{err}</div>}
          <button className="btn pri" disabled={!f.data_dir && !f.backup_dir}>طلب التغيير</button>
        </form>
      )}
      {!!st.history.length && (
        <details><summary className="mu">سجل التغييرات ({st.history.length})</summary>
          {st.history.map((h, i) => <div key={i} className="row mu"><span dir="ltr">{h.from.data_dir} → {h.to.data_dir}</span><span>{h.requested_by} · {h.applied_at.slice(0, 10)}</span></div>)}
        </details>
      )}
    </section>
  );
}

/** قوائم العقوبات والأشخاص ذوي النفوذ لمطابقة أسماء القضايا. */
type Folders = { root: string; encrypt_case_files: boolean; reorganizing: boolean; auto_backed_up: string[];
  folders: { key: string; name: string; purpose: string; path: string; files: number; bytes: number }[] };

const size = (b: number) => (b ? sizeAr(b) : "فارغ");

/** «أين ملفاتي؟»: مجلد لكل وظيفة باسمه العربي، وعدد ملفاته وحجمه، وخيار تشفير وثائق التحقيقات. */
export function FilesCard() {
  const [d, setD] = useState<Folders | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api<Folders>("/api/admin/storage/folders").then(setD).catch((e) => setMsg(e.message));
  useEffect(() => { load(); }, []);
  if (!d) return <section className="card"><h2>أين ملفاتي؟</h2>{msg && <div className="msg err">{msg}</div>}</section>;
  const toggle = async (on: boolean) => {
    if (!(await askConfirm({ title: on ? "تشفير وثائق التحقيقات" : "فك تشفير وثائق التحقيقات", message: on
      ? "ستُشفَّر ملفات وثائق التحقيقات كلها على القرص. تبقى أسماؤها مفهومة، لكنها لن تُفتح من ويندوز مباشرة، بل من داخل البرنامج فقط."
      : "سيُفك تشفير ملفات وثائق التحقيقات كلها، فتُفتح من ويندوز مباشرة ويقرؤها كل من يصل إلى هذا الجهاز.", ok: on ? "شفّرها" : "فكّ التشفير", danger: !on }))) return;
    setBusy(true); setMsg("");
    try {
      const r = await api<{ converted: number }>("/api/admin/storage/case-encryption", { method: "PUT", body: { on } });
      setMsg(`${on ? "فُعّل التشفير" : "أُلغي التشفير"}. حُوّل منها: ${r.converted}.`); await load();
    } catch (x) { setMsg((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <section className="card">
      <h2>أين ملفاتي؟</h2>
      <span className="mu">كل الملفات داخل مجلد البيانات، في مجلد لكل وظيفة. اسم كل ملف: النوع أو المصدر، ثم عنوان مختصر، ثم 8 خانات من بصمته، ثم التاريخ.</span>
      {d.reorganizing && <div className="msg warn">يُعاد ترتيب ملفات الإصدار السابق بأسمائها الجديدة في الخلفية. قد يستغرق ذلك دقائق.</div>}
      {d.folders.map((f) => (
        <div className="row" key={f.key}>
          <span className="f"><b>{f.name}</b><br /><span className="mu">{f.purpose}</span><br /><code dir="ltr" style={{ fontSize: 12 }}>{f.path}</code></span>
          <span className="pill p-n">{f.files ? `${countAr(f.files, W.file)} · ${size(f.bytes)}` : "فارغ"}</span>
        </div>
      ))}
      {(() => {
        const missing = d.folders.filter((x) => !["backups", "exports"].includes(x.key) && !d.auto_backed_up.includes(x.key));
        return missing.length > 0 && <div className="msg warn">لا تُنسخ تلقائيًا: {missing.map((x) => x.name).join("، ")}. أضفها إلى «النسخة اليومية» أو باقة أخرى من صفحة <a href="/admin/data/backup">«النسخ الاحتياطي»</a>.</div>;
      })()}
      <h3>وثائق التحقيقات</h3>
      <label className="chk"><input type="checkbox" aria-label="تشفير وثائق التحقيقات" checked={d.encrypt_case_files} disabled={busy} onChange={(e) => toggle(e.target.checked)} />
        تشفير ملفات وثائق التحقيقات على القرص</label>
      <span className="mu">{d.encrypt_case_files
        ? "مفعّل: الأسماء مفهومة، والملفات لا تُفتح إلا من داخل البرنامج. من يصل إلى الجهاز يرى الأسماء ولا يقرأ المحتوى."
        : "غير مفعّل (الافتراضي): الوثائق تُفتح من ويندوز مباشرة، ويقرؤها كل من يصل إلى هذا الجهاز."}</span>
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}

export function Sanctions() {
  const [name, setName] = useState("OpenSanctions");
  const [file, setFile] = useState<File | null>(null);
  const [msg, setMsg] = useState("");
  const go = async (e: React.FormEvent) => {
    e.preventDefault(); setMsg("");
    const f = new FormData(); f.append("list_name", name); f.append("file", file!);
    try {
      const r = await withJob(await apiForm<{ entries: number } | Job<{ entries: number }>>("/api/sanctions/import?background=1", f), setMsg);
      setMsg(`استُورد ${countAr(r.entries, { one: "اسم", two: "اسمان", few: "أسماء", many: "اسمًا" })} (جهات وأشخاص).`);
    }
    catch (x) { setMsg((x as Error).message); }
  };
  return (
    <form className="card" onSubmit={go} style={{ display: "flex", flexDirection: "column", gap: 8 }} aria-label="قوائم العقوبات">
      <h2>قوائم العقوبات</h2>
      <span className="mu" style={{ fontSize: 12 }}>ملف OpenSanctions «targets.simple.csv» (مجاني للاستخدام غير التجاري) أو CSV بعمود name. استيراد قائمة بالاسم نفسه يستبدلها.</span>
      <input className="inp" value={name} onChange={(e) => setName(e.target.value)} aria-label="اسم القائمة" />
      <input type="file" accept=".csv,.tsv,.txt,.xlsx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} aria-label="ملف القائمة" />
      <button className="btn" disabled={!file || !name.trim()}>استيراد</button>
      {msg && <div className="msg" role="status">{msg}</div>}
    </form>
  );
}

type Platform = { platform: string; ar: string; provider: string | null; masked: Record<string, string>; fields: Record<string, string[]>; sources: number };
const FIELD_AR: Record<string, string> = { access_token: "رمز الوصول (Access token)", ig_user_id: "معرّف حساب إنستغرام التجاري", bearer_token: "Bearer token",
  client_key: "Client key", client_secret: "Client secret", api_token: "مفتاح Apify" };

/** موصلات فيسبوك وإنستغرام وX وتيك توك: مبنية، وتعمل حين يُضاف مفتاح مزوّد أو وصول بحثي. */
export function SocialProviders() {
  const [d, setD] = useState<{ platforms: Platform[]; providers: Record<string, string>; note: string } | null>(null);
  const load = () => api<typeof d>("/api/social/providers").then(setD);
  useEffect(() => { load(); }, []);
  if (!d) return null;
  return (
    <section className="card" aria-label="موصلات التواصل">
      <h2>موصلات التواصل</h2>
      <span className="mu" style={{ fontSize: 12 }}>{d.note}</span>
      {d.platforms.map((p) => <PlatformRow key={p.platform} p={p} providers={d.providers} reload={load} />)}
    </section>
  );
}

function PlatformRow({ p, providers, reload }: { p: Platform; providers: Record<string, string>; reload: () => void }) {
  const [prov, setProv] = useState(p.provider ?? "");
  const [creds, setCreds] = useState<Record<string, string>>({});
  const [handle, setHandle] = useState("");
  const [msg, setMsg] = useState("");
  const save = async () => {
    setMsg("");
    try { await api(`/api/social/providers/${p.platform}`, { method: "PUT", body: { provider: prov || null, credentials: creds } }); setCreds({}); setMsg(prov ? "حُفظ؛ المفتاح مشفّر." : "أُوقف الموصل."); reload(); }
    catch (x) { setMsg((x as Error).message); }
  };
  const test = async () => {
    const r = await api<{ ok: boolean; count?: number; error?: string }>(`/api/social/providers/${p.platform}/test`, { method: "POST", body: { handle } });
    setMsg(r.ok ? `يعمل: ${countAr(r.count ?? 0, W.post)} من @${handle}` : r.error ?? "تعذّر");
  };
  return (
    <div className="row" style={{ flexDirection: "column", alignItems: "stretch" }} data-platform={p.platform}>
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <b style={{ flex: 1 }}>{p.ar}</b>
        <span className="mu" style={{ fontSize: 12 }}>{countAr(p.sources, W.source)}</span>
        <span className={`pill ${p.provider ? "p-ok" : "p-warn"}`}>{p.provider ? providers[p.provider] : "ينتظر مزوّدًا"}</span>
      </div>
      <select className="inp" value={prov} onChange={(e) => setProv(e.target.value)} aria-label={`مزوّد ${p.ar}`}>
        <option value="">دون مزوّد</option>{Object.entries(providers).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      {prov && p.fields[prov].map((f) => (
        <PasswordInput key={f} className="inp" dir="ltr" autoComplete="off" value={creds[f] ?? ""} onChange={(e) => setCreds({ ...creds, [f]: e.target.value })}
               placeholder={p.provider === prov && p.masked[f] ? `${FIELD_AR[f]} · محفوظ ${p.masked[f]}` : FIELD_AR[f]} aria-label={`${FIELD_AR[f]} ${p.ar}`} />
      ))}
      <div style={{ display: "flex", gap: 6 }}>
        <button className="btn sm" onClick={save}>حفظ</button>
        {p.provider && <><input className="inp" dir="ltr" style={{ width: 160, height: 32 }} value={handle} onChange={(e) => setHandle(e.target.value)} placeholder="اسم حساب للتجربة" aria-label={`حساب تجربة ${p.ar}`} />
          <button className="btn sm" disabled={!handle} onClick={test}>جرّب</button></>}
      </div>
      {msg && <div className="msg" role="status">{msg}</div>}
    </div>
  );
}

/** بوت تيليغرام للتنبيهات: يُنشأ عبر @BotFather ويُلصق رمزه هنا. */
export function TelegramBot() {
  const [st, setSt] = useState<{ configured: boolean; username: string | null; masked: string | null } | null>(null);
  const [token, setToken] = useState("");
  const [msg, setMsg] = useState("");
  const load = () => api<typeof st>("/api/alerts/telegram").then(setSt);
  useEffect(() => { load(); }, []);
  const save = async (t: string | null) => {
    setMsg("");
    try { const r = await api<{ bot: string | null }>("/api/alerts/telegram/bot", { method: "PUT", body: { token: t } }); setToken(""); setMsg(r.bot ? `البوت يعمل: @${r.bot}. يربط كل زميل حسابه من «تفضيلاتي».` : "أُزيل البوت، وتوقفت تنبيهات تيليغرام."); load(); }
    catch (x) { setMsg((x as Error).message); }
  };
  if (!st) return null;
  return (
    <section className="card" aria-label="بوت التنبيهات">
      <h2>تنبيهات تيليغرام</h2>
      {st.configured ? <span>البوت: <b dir="ltr">@{st.username}</b> <span className="mu">({st.masked})</span></span>
        : <span className="mu" style={{ fontSize: 12 }}>أنشئ بوتًا من @BotFather في تيليغرام والصق رمزه هنا. يربط كل مستخدم حسابه من «تفضيلاتي».</span>}
      <PasswordInput className="inp" dir="ltr" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder="رمز البوت" aria-label="رمز البوت" />
      <div style={{ display: "flex", gap: 6 }}>
        <button className="btn sm" disabled={!token.trim()} onClick={() => save(token)}>حفظ وفحص</button>
        {st.configured && <button className="btn sm" onClick={() => save(null)}>إزالة</button>}
      </div>
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}

export function FactCheckKey() {
  const [st, setSt] = useState<{ configured: boolean; masked: string | null } | null>(null);
  const [key, setKey] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => { api<typeof st>("/api/tools/factcheck").then(setSt); }, []);
  const save = async (k: string | null) => { setMsg(""); try { setSt(await api("/api/tools/factcheck/key", { method: "PUT", body: { key: k } })); setKey(""); setMsg(k ? "حُفظ المفتاح وجرّبناه: يعمل." : "أُزيل المفتاح. يبحث البرنامج الآن في سجله فقط."); } catch (x) { setMsg((x as Error).message); } };
  if (!st) return null;
  return (
    <section className="card" aria-label="مفتاح Google Fact Check">
      <h2>«هل تحقق منها أحد قبلي؟»</h2>
      {st.configured ? <span>مفعّل <span className="mu">({st.masked})</span></span>
        : <span className="mu" style={{ fontSize: 12 }}>يبحث في مواقع التحقق العالمية عن الشائعة نفسها. يحتاج مفتاحًا مجانيًا من Google (اطلبه من قسم التقنية: Google Cloud Console ← «Fact Check Tools API» ← مفتاح). بدونه يبحث البرنامج في سجله فقط.</span>}
      <PasswordInput className="inp" dir="ltr" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder="مفتاح API" aria-label="مفتاح Google Fact Check" />
      <div style={{ display: "flex", gap: 6 }}>
        <button className="btn sm" disabled={!key.trim()} onClick={() => save(key)}>حفظ وفحص</button>
        {st.configured && <button className="btn sm" onClick={() => save(null)}>إزالة</button>}
      </div>
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}

export function ReportSchedule() {
  const [s, setS] = useState<{ morning: string; weekly: string; weekly_day: number; enabled: boolean } | null>(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { api<{ schedule: typeof s }>("/api/reports").then((r) => setS(r.schedule)).catch(() => {}); }, []);
  if (!s) return null;
  const days = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"];
  const save = async () => { try { await api("/api/reports-schedule", { method: "PUT", body: s }); setMsg("حُفظت المواعيد."); } catch (x) { setMsg((x as Error).message); } };
  return (
    <section className="card" aria-label="مواعيد التقارير">
      <h2>مواعيد التقارير</h2>
      <label className="fld">الموجز الصباحي<input className="inp" type="time" value={s.morning} onChange={(e) => setS({ ...s, morning: e.target.value })} /></label>
      <div style={{ display: "flex", gap: 6 }}>
        <label className="fld">التقرير الأسبوعي<select className="inp" value={s.weekly_day} onChange={(e) => setS({ ...s, weekly_day: Number(e.target.value) })}>{days.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></label>
        <label className="fld">الساعة<input className="inp" type="time" value={s.weekly} onChange={(e) => setS({ ...s, weekly: e.target.value })} /></label>
      </div>
      <label className="chk"><input type="checkbox" checked={s.enabled} onChange={(e) => setS({ ...s, enabled: e.target.checked })} /> الإنشاء التلقائي</label>
      <button className="btn sm" onClick={save}>حفظ</button>
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}

/** ملف النقل: كل البيانات والملفات في ملف واحد محمي بعبارة مرور، للانتقال إلى خادم أو جهاز آخر. */
export function Transfer() {
  const [pass, setPass] = useState("");
  const [busy, setBusy] = useState(false);
  const [r, setR] = useState<{ name: string; path: string; size: number; records: number; files: number; note?: string } | null>(null);
  const [got, setGot] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    setBusy(true); setErr(""); setR(null);
    try { setGot(false); setR(await api<NonNullable<typeof r>>("/api/admin/transfer/export", { method: "POST", body: { passphrase: pass } })); setPass(""); }
    catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  return (
    <section className="card" aria-label="ملف النقل">
      <h2>ملف النقل</h2>
      <span className="mu" style={{ fontSize: 12 }}>للانتقال إلى خادم أو جهاز آخر: كل الحسابات والمواد والأحكام والقضايا والتفضيلات والملفات في ملف واحد مشفّر كله بعبارة المرور. احفظ العبارة؛ دونها لا يُفتح الملف. يُحذف الملف من الخادم بعد تنزيله (أو بعد 24 ساعة إن لم يُنزَّل).</span>
      <details><summary className="mu" style={{ fontSize: 12, cursor: "pointer" }}>للمختصين: فتح الملف على الخادم الجديد</summary>
        <span className="mu" style={{ fontSize: 12 }}>على الخادم الجديد، قبل إنشاء أول حساب: <b dir="ltr">marsad import الملف</b></span></details>
      <PasswordInput className="inp" autoComplete="new-password" value={pass} onChange={(e) => setPass(e.target.value)} placeholder="عبارة مرور (8 أحرف على الأقل)" aria-label="عبارة مرور ملف النقل" />
      <button className="btn sm" disabled={busy || pass.length < 8} onClick={go}>{busy ? "يجري التصدير…" : "أنشئ ملف النقل"}</button>
      {err && <div className="msg err">{err}</div>}
      {r && !got && <div className="msg" role="status">{countAr(r.records, { one: "سجل", two: "سجلان", few: "سجلات", many: "سجلًا" })} و{countAr(r.files, W.file)} ({sizeAr(r.size)}) · <a href={`/api/admin/transfer/${r.name}`} onClick={() => setTimeout(() => setGot(true), 1500)}>تنزيل</a><br /><span className="mu" style={{ fontSize: 12 }}>{r.note}</span></div>}
      {r && got && <div className="msg ok" role="status">حُذف ملف النقل من الخادم بعد تنزيله. احفظ نسختك في مكان آمن.</div>}
    </section>
  );
}

/** النسخ الاحتياطي: يومي تلقائيًا (الساعة 03:23)، ونسخة فورية، واستعادة بتأكيد مكتوب ونسخة أمان قبلها. */
export function Backups() {
  const [rows, setRows] = useState<{ name: string; size: number; at: string }[]>([]);
  const [sel, setSel] = useState("");
  const [confirm, setConfirm] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api<typeof rows>("/api/admin/backups").then(setRows).catch(() => {});
  useEffect(() => { load(); }, []);
  const run = async (f: () => Promise<string>) => { setBusy(true); setMsg(""); try { setMsg(await f()); load(); } catch (x) { setMsg((x as Error).message); } finally { setBusy(false); } };
  if (!rows.length) return null;  // لا نسخ من الإصدار السابق
  return (
    <section className="card" aria-label="النسخ الاحتياطي">
      <h2>نسخ الإصدار السابق</h2>
      <span className="mu" style={{ fontSize: 12 }}>نسخ قاعدة البيانات التي أخذها البرنامج قبل أن تصير «النسخة اليومية» باقة قابلة للتعديل. تستطيع استعادة إحداها كاملة.</span>
      {rows.length > 0 && (
        <>
          <select className="inp" value={sel} onChange={(e) => setSel(e.target.value)} aria-label="النسخة">
            <option value="">اختر نسخة للاستعادة…</option>
            {rows.map((r) => <option key={r.name} value={r.name}>{fmtDateTimeAr(r.at)} · {sizeAr(r.size)}</option>)}
          </select>
          {sel && <>
            <input className="inp" value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder="اكتب «استعادة» للتأكيد" aria-label="تأكيد الاستعادة" />
            <button className="btn sm" disabled={busy || confirm.trim() !== "استعادة"} onClick={() => run(async () => {
              const r = await api<{ records: number; safety_copy: string }>("/api/admin/backups/restore", { method: "POST", body: { name: sel, confirm } });
              return `استُعيد ${countAr(r.records, { one: "سجل", two: "سجلان", few: "سجلات", many: "سجلًا", zero: "لا سجلات" })}. نسخة الأمان قبلها: ${r.safety_copy}`;
            })}>استعادة</button>
          </>}
        </>
      )}
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}

/** سياسة اختيارية: أدوار يلزم أصحابها التحقق بخطوتين، ومن لم يفعّله منهم بعد. */
export function SecurityPolicy() {
  const [st, setSt] = useState<{ require_2fa_roles: string[]; missing: { id: number; email: string; full_name: string }[] } | null>(null);
  const [roles, setRoles] = useState<{ key: string; name_ar: string }[]>([]);
  useEffect(() => {
    api<typeof st>("/api/admin/settings/security").then(setSt).catch(() => {});
    api<{ key: string; name_ar: string }[]>("/api/admin/roles").then(setRoles).catch(() => {});
  }, []);
  if (!st) return null;
  const toggle = async (k: string) => {
    const want = st.require_2fa_roles.includes(k) ? st.require_2fa_roles.filter((x) => x !== k) : [...st.require_2fa_roles, k];
    setSt(await api<NonNullable<typeof st>>("/api/admin/settings/security", { method: "PUT", body: { roles: want } }));
  };
  return (
    <section className="card" aria-label="التحقق بخطوتين الإلزامي">
      <h2>التحقق بخطوتين الإلزامي</h2>
      <span className="mu" style={{ fontSize: 12 }}>اختياري: أصحاب الأدوار المؤشّرة لا يستطيعون إيقافه، ويرون تنبيهًا حتى يفعّلوه. المدير والمحرّر خيار جيد.</span>
      {roles.map((r) => (
        <label className="chk" key={r.key}><input type="checkbox" checked={st.require_2fa_roles.includes(r.key)} onChange={() => toggle(r.key)} />{r.name_ar}</label>
      ))}
      {st.missing.length > 0 && <div className="msg warn" role="status">لم يفعّله بعد: {st.missing.map((u) => u.full_name || u.email).join("، ")}</div>}
    </section>
  );
}

/** قانون حماية البيانات الشخصية: بيانات التحقيقات لا تخرج إلى خدمات الذكاء الاصطناعي السحابية إلا بإذن وسبب. */
export function Privacy() {
  const [on, setOn] = useState<boolean | null>(null);
  useEffect(() => { api<{ block_cloud_case_data: boolean }>("/api/admin/settings/privacy").then((r) => setOn(r.block_cloud_case_data)).catch(() => {}); }, []);
  if (on === null) return null;
  return (
    <section className="card" aria-label="بيانات التحقيقات والخدمات السحابية">
      <h2>بيانات التحقيقات والخدمات السحابية</h2>
      <label className="chk">
        <input type="checkbox" checked={on} onChange={async (e) => { const r = await api<{ block_cloud_case_data: boolean }>("/api/admin/settings/privacy", { method: "PUT", body: { block_cloud_case_data: e.target.checked } }); setOn(r.block_cloud_case_data); }} />
        لا تُرسل بيانات التحقيقات إلى خدمات سحابية
      </label>
      <span className="mu" style={{ fontSize: 12 }}>{on
        ? "مفعّل (موصى به): ما يأتي من تحقيق يعالجه النموذج المحلي على هذا الجهاز وحده. إن لم يوجد نموذج محلي يُطلب تفعيله."
        : "موقوف: يُسأل الصحفي قبل كل إرسال إلى خدمة سحابية، ويكتب السبب، ويُحفظ في سجل العمليات."}</span>
    </section>
  );
}

type Health = {
  dialect: string; db_bytes: number | null; indexes: { name: string; table: string; bytes: number }[];
  tables: { name: string; bytes: number }[]; queue: { waiting: number; oldest_wait_s: number } | null;
  worker_heartbeat: string | null; worker_age_s?: number | null;
  disks: { label: string; path: string; free: number | null; total: number | null }[];
  slowest: { route: string; count: number; p95_ms: number; max_ms: number }[]; error?: string;
} & HealthSignals;

/** «صحة النظام» للمدير (E5، r2 P2-7): بلغة بسيطة أولًا — هل البرنامج بخير وما الذي يحتاج إصلاحًا وكيف —
 * والتفاصيل التقنية (أبطأ الطلبات، الفهارس، الطوابير، فهرس البحث) مطوية تحت «تفاصيل تقنية». الإعداد الأول صار صفحة وحده،
 * والتحديث والاتصال والجهاز في «التحديث والجهاز». */
export function SystemHealth() {
  const [h, setH] = useState<Health | null>(null);
  const [err, setErr] = useState("");
  const load = () => api<Health>("/api/admin/system-health").then(setH).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); }, []);
  if (!h) return <section className="card"><h2>صحة النظام</h2>{err ? <div className="msg err">{err}</div> : <p className="mu">يُحمَّل…</p>}</section>;
  const worker = h.worker_age_s == null ? "لم يعمل بعد" : h.worker_age_s < 180 ? "يعمل" : `متوقف منذ ${agoCount(Math.round(h.worker_age_s / 60), W.minute)}`;
  const slow = h.slowest.filter((r) => !r.route.includes("{path:path}"));
  return (
    <div className="cols">
      <div className="grow">
        <section className="card" aria-label="صحة النظام" data-health-plain>
          <h2>صحة النظام</h2>
          <span className="mu" style={{ fontSize: 14 }}>هل البرنامج بخير، وما الذي يحتاج إصلاحًا وكيف.</span>
          <h3 style={{ margin: "4px 0 0" }}>ما يحتاج إصلاحًا</h3>
          <HealthWarnings h={h} />
          {h.error && <div className="msg warn">{h.error}</div>}
          <div className="row"><span className="f">المهام في الخلفية (الرصد والنسخ والتنبيهات)</span><span className={`pill ${h.worker_age_s != null && h.worker_age_s < 180 ? "p-ok" : "p-warn"}`}>{worker}</span></div>
          {h.queue && <div className="row"><span className="f">مهام تنتظر</span><b>{h.queue.waiting}{h.queue.waiting ? ` (أقدمها منذ ${agoCount(Math.max(1, Math.round(h.queue.oldest_wait_s / 60)), W.minute)})` : ""}</b></div>}
          {h.disks.map((d) => (
            <div className="row" key={d.label}><span className="f">المساحة الحرة: {d.label}</span>
              <b>{d.free != null ? `${sizeAr(d.free)} من ${sizeAr(d.total ?? 0)}` : "غير متاح"}</b></div>
          ))}
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <button className="btn sm" onClick={load}>تحديث</button>
            <a className="btn sm" href="/api/admin/system-health/diagnostics" download>نزّل ملف التشخيص</a>
            <span className="mu" style={{ fontSize: 13 }}>أرسله لمن يساعدك في عطل؛ لا يحوي شائعات ولا جهات اتصال.</span>
          </div>
        </section>
        <details className="card" data-tech>
          <summary><b>تفاصيل تقنية</b> <span className="mu">(للمسؤول التقني)</span></summary>
          <div style={{ display: "flex", flexDirection: "column", gap: 14, marginTop: 10 }}>
            <section className="card" aria-label="القاعدة والأقراص">
              <h2>القاعدة والأقراص</h2>
              <div className="row"><span className="f">قاعدة البيانات</span><b>{h.db_bytes != null ? sizeAr(h.db_bytes) : "—"}</b></div>
              {h.disks.map((d) => (
                <div className="row" key={d.label}><span className="f">{d.label}<br /><bdi className="mu" dir="ltr" style={{ fontSize: 12 }}>{d.path}</bdi></span>
                  <b>{d.free != null ? `${sizeAr(d.free)} حرة من ${sizeAr(d.total ?? 0)}` : "غير متاح"}</b></div>
              ))}
            </section>
            <section className="card" aria-label="أبطأ الطلبات">
              <h2>أبطأ الطلبات (آخر 24 ساعة)</h2>
              <span className="mu" style={{ fontSize: 12 }}>منذ آخر تشغيل للبرنامج. «95٪» تعني أن 95 من كل 100 طلب أسرع من هذا الرقم.</span>
              {!slow.length && <p className="mu">لا طلبات بعد.</p>}
              {slow.map((r) => (
                <div className="row" key={r.route}><span className="f"><code dir="ltr" style={{ fontSize: 12 }}>{r.route}</code><br /><span className="mu">{countAr(r.count, { one: "طلب", two: "طلبان", few: "طلبات", many: "طلبًا" })}</span></span>
                  <b>{r.p95_ms} مللي ثانية (الأبطأ {r.max_ms})</b></div>
              ))}
            </section>
            <HealthMore h={h} reload={load} diag={false} />
            {h.indexes.length > 0 && (
              <section className="card" aria-label="أكبر الجداول والفهارس">
                <h2>أكبر الجداول والفهارس</h2>
                {h.tables.map((t) => <div className="row" key={t.name}><code className="f" dir="ltr">{t.name}</code><span>{sizeAr(t.bytes)}</span></div>)}
                <h3>الفهارس</h3>
                {h.indexes.map((t) => <div className="row" key={t.name}><code className="f" dir="ltr" style={{ fontSize: 12 }}>{t.name}</code><span>{sizeAr(t.bytes)}</span></div>)}
              </section>
            )}
          </div>
        </details>
      </div>
    </div>
  );
}

/** «التحديث والجهاز»: الإصدار والتحديث، والاتصال، والصيانة الليلية، والجهاز، وورقة الاسترداد (كانت أسفل «صحة النظام»). */
export function UpdatesPage() {
  return <div className="cols"><div className="grow"><OpsPanels /></div></div>;
}
