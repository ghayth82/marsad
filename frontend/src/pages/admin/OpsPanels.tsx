// «صحة النظام» (K4): الإصدار والتحديث (من ملف وقناة الإصدارات)، الاتصال واستهلاك البيانات، الصيانة الليلية، الجهاز،
// النسخة خارج الخادم، وورقة الاسترداد.
import { useEffect, useState } from "react";
import { api, apiForm } from "../../api";
import { withJob } from "../../lib/jobs";
import { agoAr, durationAr, fmtDateTimeAr, sizeAr } from "../../lib/i18n";
import { PasswordInput } from "../../ui/PasswordInput";
import { useSubmit } from "../../ui/LoadState";
import { askConfirm } from "../../ui/confirm";

type Inspect = { file: string; sha256: string; fingerprint: string; version: string; current: string; notes: string; signed: boolean;
  fingerprint_ok: boolean; ok: boolean; problems: string[]; channel_fingerprint?: string; channel_match?: boolean };
type Ops = {
  net: { offline: boolean; offline_since: string | null; last_outage: { from: string; to: string } | null; metered: boolean; metered_mode: string;
    metered_modes: Record<string, string>; usage: { day_ar: string; month_ar: string }; clock: { bad: boolean; text: string; skew_s: number | null } };
  maintenance: { last: string | null; tasks: { id: string; name: string; at: string | null; ok: boolean | null; message: string }[]; failed: string[] };
  updates: { version: { version: string; commit: string; built_at: string; label: string }; mode: string;
    active: { state?: string; version?: string; previous_version?: string; reason?: string; staged_at?: string };
    public_keys: number; builtin_keys?: number; channel: { url: string; checked_at: string | null; error: string; latest: { version: string; notes?: string; page?: string } | null; available: boolean } };
  device: { app_memory: { bytes: number | null; total: number | null }; uptime_s: number; unclean_shutdown: string | null;
    disks: { label: string; path: string; free: number | null; kind: string }[]; crashes: { count?: number; last?: string };
    snapshots?: { name: string; bytes: number; rollback_point: boolean }[]; startup_s?: number | null };
  offsite: { serve: { enabled: boolean; created_at: string | null; last_pull_at: string | null };
    pull: { url: string; has_token: boolean; has_ca: boolean; last_ok_at: string | null; last_error: string; last_bytes: number | null; folder: string; postponed?: string } };
  recovery: { applies: boolean; printed_at: string | null };
};

const DISK: Record<string, string> = { ssd: "SSD", hdd: "قرص HDD (أبطأ)", unknown: "غير معروف" };

export function OpsPanels() {
  const [o, setO] = useState<Ops | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, guard] = useSubmit();
  const load = () => api<Ops>("/api/admin/ops").then(setO).catch((e) => setMsg((e as Error).message));
  useEffect(() => { load(); }, []);
  if (!o) return null;
  const run = (fn: () => Promise<unknown>, ok: string) => guard(async () => {
    setMsg("");
    try { await fn(); setMsg(ok); } catch (e) { setMsg((e as Error).message); }
    load();
  });
  const server = o.updates.mode === "server";
  return (
    <>
      {msg && <div className="msg" role="status">{msg}</div>}
      <UpdatePanel o={o} reload={load} />
      <section className="card" aria-label="الاتصال واستهلاك البيانات" data-ops-net>
        <h2>الاتصال واستهلاك البيانات</h2>
        <div className="row"><span className="f">الإنترنت على جهاز البرنامج</span>
          <span className={`pill ${o.net.offline ? "p-warn" : "p-ok"}`}>{o.net.offline ? `دون إنترنت منذ ${fmtDateTimeAr(o.net.offline_since)}` : "متصل"}</span></div>
        {o.net.last_outage && <div className="row"><span className="f mu">آخر انقطاع</span><span className="mu">{fmtDateTimeAr(o.net.last_outage.from)} ← {fmtDateTimeAr(o.net.last_outage.to)}</span></div>}
        <div className="row"><span className="f">ما قرأه الرصد من الإنترنت</span><b>اليوم {o.net.usage.day_ar} · هذا الشهر {o.net.usage.month_ar}</b></div>
        <label className="fld" style={{ maxWidth: 360 }}>اتصال محدود (إنترنت الهاتف أو باقة)
          <select className="inp" value={o.net.metered_mode} disabled={busy}
            onChange={(e) => run(() => api("/api/admin/ops/metered", { method: "PUT", body: { mode: e.target.value } }), "حُفظ.")}>
            {Object.entries(o.net.metered_modes).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></label>
        <span className="mu" style={{ fontSize: 12 }}>حين يعمل ({o.net.metered ? "يعمل الآن" : "لا يعمل الآن"}): لا يُعاد فحص الأخبار إلا المرتبطة بشائعة أو تحقيق، وتُفحص المصادر أبطأ أربع مرات، ولا تُنزَّل النماذج، ولا تُجلب صفحات الواجهة مسبقًا. «تلقائي» يسأل ويندوز إن كان الاتصال محدودًا.</span>
        {o.net.clock.bad && <div className="msg err">{o.net.clock.text}</div>}
      </section>
      <section className="card" aria-label="الصيانة الليلية" data-ops-maintenance>
        <h2>الصيانة الليلية</h2>
        <span className="mu" style={{ fontSize: 12 }}>تعمل كل ليلة؛ وإن كان الجهاز مطفأً فبعد عشر دقائق من فتحه. آخر صيانة: {o.maintenance.last ? fmtDateTimeAr(o.maintenance.last) : "لم تعمل بعد"}.</span>
        {o.maintenance.tasks.map((t) => (
          <div className="row" key={t.id}><span className="f">{t.name}{t.message ? <><br /><span className="mu">{t.message}</span></> : null}</span>
            <span className={`pill ${t.ok === false ? "p-bad" : t.at ? "p-ok" : "p-n"}`}>{t.at ? `${t.ok === false ? "فشلت" : "تمت"} ${agoAr(t.at)}` : "لم تعمل بعد"}</span></div>
        ))}
        <button className="btn sm" disabled={busy} onClick={() => run(async () => {
          await withJob(await api("/api/admin/ops/maintenance/run", { method: "POST" }), () => setMsg("تعمل الصيانة…"));
        }, "انتهت الصيانة.")}>شغّل الصيانة الآن</button>
      </section>
      <section className="card" aria-label="الجهاز" data-ops-device>
        <h2>الجهاز</h2>
        <div className="row"><span className="f">البرنامج كله يستهلك</span>
          <b>{o.device.app_memory.bytes ? `${sizeAr(o.device.app_memory.bytes)} من ${sizeAr(o.device.app_memory.total ?? 0)}` : "غير معروف"}</b></div>
        {o.device.disks.map((d) => <div className="row" key={d.label}><span className="f">قرص {d.label}</span><span>{DISK[d.kind] ?? d.kind} · {d.free != null ? `${sizeAr(d.free)} حرة` : "غير متاح"}</span></div>)}
        <div className="row"><span className="f">يعمل منذ</span><span>{durationAr(o.device.uptime_s / 3600)}</span></div>
        {o.device.unclean_shutdown && <div className="row"><span className="f">آخر إطفاء غير سليم (انقطاع الكهرباء)</span><span className="mu" dir="ltr">{o.device.unclean_shutdown}</span></div>}
        {o.device.startup_s != null && <div className="row" data-ops-startup><span className="f">بدء البرنامج آخر مرة</span><span>{Math.round(o.device.startup_s)} ث</span></div>}
        {!!o.device.snapshots?.length && (() => {
          const snaps = o.device.snapshots ?? [];
          const old = snaps.filter((x) => !x.rollback_point);
          return <div className="row" data-ops-snapshots style={{ flexWrap: "wrap", gap: 8 }}>
            <span className="f">نسخ قاعدة البيانات من التحديثات</span>
            <span>{snaps.length} · {sizeAr(snaps.reduce((a, x) => a + x.bytes, 0))}{snaps.some((x) => x.rollback_point) ? " (منها نقطة الرجوع الحالية)" : ""}</span>
            {!!old.length && <button className="btn sm" disabled={busy} onClick={async () => {
              if (!await askConfirm({ title: "أفرغ المساحة", ok: "احذف النسخ القديمة", danger: true,
                message: `تُحذف ${old.length === 1 ? "نسخة واحدة" : `${old.length} نسخ`} من قاعدة البيانات أُخذت قبل تحديثات سابقة (${sizeAr(old.reduce((a, x) => a + x.bytes, 0))}). تبقى نقطة الرجوع الحالية، فيبقى «ارجع إلى الإصدار السابق» ممكنًا.` })) return;
              run(() => api("/api/admin/ops/snapshots/prune", { method: "POST" }), "أُفرغت المساحة: بقيت نقطة الرجوع الحالية.");
            }}>أفرغ المساحة</button>}
          </div>;
        })()}
        {!!o.device.crashes.count && <div className="row"><span className="f">توقف الخادم الداخلي وأُعيد تشغيله</span><span>{o.device.crashes.count}{o.device.crashes.last ? ` · آخرها ${fmtDateTimeAr(o.device.crashes.last)}` : ""}</span></div>}
      </section>
      <OffsitePanel o={o} server={server} reload={load} />
      {o.recovery.applies && <RecoveryPanel printed={o.recovery.printed_at} reload={load} />}
    </>
  );
}

function UpdatePanel({ o, reload }: { o: Ops; reload: () => void }) {
  const u = o.updates;
  const [file, setFile] = useState<File | null>(null);
  const [fp, setFp] = useState("");
  const [info, setInfo] = useState<Inspect | null>(null);
  const [pw, setPw] = useState("");
  const [msg, setMsg] = useState("");
  const [url, setUrl] = useState(u.channel.url);
  const [keys, setKeys] = useState("");
  const [tpw, setTpw] = useState(""); // كلمة المرور لتغيير القناة أو مفتاح التوقيع (r3 #9)
  const [busy, guard] = useSubmit();
  type Pending = { pending_approval?: boolean; message?: string };
  const inspect = () => guard(async () => {
    if (!file) return;
    setMsg("يُفحص الملف…"); setInfo(null);
    const f = new FormData(); f.append("file", file); f.append("fingerprint", fp);
    try { setInfo(await apiForm<Inspect>("/api/admin/updates/inspect", f)); setMsg(""); } catch (e) { setMsg((e as Error).message); }
  });
  const apply = () => guard(async () => {
    if (!info) return;
    try {
      await withJob(await api("/api/admin/updates/apply", { method: "POST", body: { file: info.file, fingerprint: fp, password: pw } }),
        () => setMsg("نسخة أمان من بياناتك ثم فكّ التحديث… لا تطفئ الجهاز."), 1500);
      setMsg("جاهز. أعد تشغيل البرنامج (من الأيقونة بجانب الساعة ← «إعادة التشغيل») ليعمل الإصدار الجديد. إن لم يبدأ يرجع البرنامج وحده إلى السابق.");
      setPw(""); setInfo(null); reload();
    } catch (e) { setMsg((e as Error).message); }
  });
  const rollback = () => guard(async () => {
    try { await api("/api/admin/updates/rollback", { method: "POST", body: { password: pw } }); setPw("");
      setMsg("عند إعادة التشغيل يعمل الإصدار السابق، وتُسترد نسخة الأمان التي أُخذت قبل التحديث. القاعدة الحالية تُحفظ جانبًا ولا تُحذف."); reload();
    } catch (e) { setMsg((e as Error).message); }
  });
  const saveChannel = () => guard(async () => {
    try { const r = await api<Pending>("/api/admin/updates/channel", { method: "PUT", body: { url, password: tpw } }); setTpw("");
      setMsg(r?.pending_approval ? r.message ?? "" : url ? "حُفظ. يُتحقق مرة في اليوم." : "أُوقف التحقق."); reload(); }
    catch (e) { setMsg((e as Error).message); }
  });
  const check = () => guard(async () => {
    try { const r = await api<Ops["updates"]>("/api/admin/updates/check", { method: "POST" });
      setMsg(r.channel.error ? `تعذّر التحقق: ${r.channel.error}` : r.channel.available ? `إصدار جديد متاح: ${r.channel.latest?.version}` : "لديك أحدث إصدار."); reload();
    } catch (e) { setMsg((e as Error).message); }
  });
  const saveKeys = () => guard(async () => {
    try { const r = await api<Pending>("/api/admin/updates/keys", { method: "PUT", body: { keys: keys.split(/\s+/).filter(Boolean), password: tpw } }); setKeys(""); setTpw("");
      setMsg(r?.pending_approval ? r.message ?? "" : "حُفظ المفتاح العام: لا يُقبل بعد الآن إلا ملف تحديث موقّع به."); reload(); }
    catch (e) { setMsg((e as Error).message); }
  });
  const st = u.active.state;
  return (
    <section className="card" id="update" aria-label="الإصدار والتحديث" data-ops-update>
      <h2>الإصدار والتحديث</h2>
      <div className="row"><span className="f">الإصدار الحالي</span><b dir="ltr">{u.version.label}</b></div>
      {st === "pending" && <div className="msg warn">تحديث {u.active.version} جاهز: أعد تشغيل البرنامج ليعمل.</div>}
      {st === "failed" && <div className="msg err">لم يبدأ الإصدار {u.active.version} فرجع البرنامج إلى {u.active.previous_version}. {u.active.reason ?? ""}</div>}
      {st === "rollback" && <div className="msg warn">طُلب الرجوع إلى {u.active.previous_version}: أعد تشغيل البرنامج.</div>}
      {st === "superseded" && <div className="msg" role="status" data-update-superseded>ثُبّت إصدار أحدث من التحديث {u.active.version} الذي طُبّق من ملف، فيعمل الإصدار المثبَّت. بقي مجلد ذلك التحديث للسجل ولا يُستعمل.</div>}
      {u.mode === "server" ? (
        <span className="mu">على الخادم يُحدَّث البرنامج بالأمر <code dir="ltr">sudo marsad update</code>: نسخة احتياطية، ثم الإصدار الجديد، ثم انتظار جاهزيته، ورجوع تلقائي إن لم يبدأ.</span>
      ) : (
        <>
          <h3>تحديث من ملف</h3>
          <span className="mu" style={{ fontSize: 12 }}>نزّل ملف التحديث (‎.marsad-update) مرة واحدة وانقله بذاكرة USB إلى كل حاسوب. قارن بصمته بالبصمة المنشورة مع الإصدار والصقها هنا.</span>
          <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="btn">اختر ملف التحديث<input type="file" hidden accept=".marsad-update" aria-label="ملف التحديث"
              onChange={(e) => { setFile(e.target.files?.[0] ?? null); setInfo(null); }} /></label>
            {file && <span className="mu">{file.name} · {sizeAr(file.size)}</span>}
            <label className="fld" style={{ minWidth: 280 }}>البصمة المنشورة (SHA-256)<input className="inp" dir="ltr" value={fp} onChange={(e) => setFp(e.target.value)} placeholder="3f2a 9c41 …" /></label>
            <button className="btn sm pri" disabled={!file || busy} onClick={inspect}>افحص الملف</button>
          </div>
          {info && (
            <div className={`msg ${info.ok ? "ok" : "err"}`} role="status" data-update-inspect>
              الإصدار {info.version} (الحالي {info.current}). بصمة الملف: <bdi dir="ltr" style={{ userSelect: "all" }}>{info.fingerprint}</bdi>
              {info.signed && <> · <b>موقّع بالمفتاح المضبوط</b></>}{info.fingerprint_ok && <> · <b>البصمة مطابقة</b></>}
              {info.channel_fingerprint && <><br /><span data-update-channel-fp>البصمة في قناة الإصدارات: <bdi dir="ltr">{info.channel_fingerprint}</bdi>{info.channel_match ? " (تطابق الملف)" : " (لا تطابق الملف)"}. القناة وحدها لا تكفي: قارنها بالبصمة المنشورة في مكان آخر قبل لصقها.</span></>}
              {info.notes && <><br />{info.notes}</>}
              {info.problems.map((p) => <div key={p}>{p}</div>)}
            </div>
          )}
          {info?.ok && (
            <form className="row" onSubmit={(e) => { e.preventDefault(); apply(); }} style={{ gap: 8 }}>
              <label className="fld f">كلمة مرورك<PasswordInput className="inp" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
              <button className="btn pri" disabled={!pw || busy}>طبّق التحديث (نسخة أمان أولًا)</button>
            </form>
          )}
          {(st === "pending" || st === "active") && (
            <form className="row" onSubmit={(e) => { e.preventDefault(); rollback(); }} style={{ gap: 8 }}>
              <label className="fld f">كلمة مرورك (للرجوع)<PasswordInput className="inp" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
              <button className="btn" disabled={!pw || busy}>ارجع إلى الإصدار السابق</button>
            </form>
          )}
        </>
      )}
      <h3>تحقّق من وجود إصدار جديد (اختياري)</h3>
      <span className="mu" style={{ fontSize: 12 }}>متوقف ما دام الرابط فارغًا. القناة عامة فيها ملفات التثبيت فقط؛ الطلب لا يحمل اسم غرفة الأخبار ولا رقم الجهاز ولا أي بيانات.</span>
      <div className="row" style={{ gap: 8, alignItems: "flex-end", flexWrap: "wrap" }}>
        <label className="fld f" style={{ minWidth: 280 }}>رابط قناة الإصدارات (latest.json)<input className="inp" dir="ltr" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…/latest.json" /></label>
        {url !== u.channel.url && <label className="fld" style={{ minWidth: 180 }}>كلمة مرورك<PasswordInput className="inp" autoComplete="current-password" value={tpw} onChange={(e) => setTpw(e.target.value)} data-trust-password /></label>}
        <button className="btn sm" disabled={busy || url === u.channel.url || !tpw} onClick={saveChannel}>احفظ</button>
        <button className="btn sm" disabled={busy || !u.channel.url} onClick={check}>تحقّق الآن</button>
      </div>
      {u.channel.checked_at && <span className="mu">آخر تحقق: {fmtDateTimeAr(u.channel.checked_at)}{u.channel.available ? ` · متاح ${u.channel.latest?.version}` : u.channel.error ? ` · ${u.channel.error}` : " · لديك أحدث إصدار"}</span>}
      <details><summary>التوقيع (للمسؤول التقني)</summary>
        <span className="mu" style={{ fontSize: 12 }}>{u.public_keys ? `مفاتيح عامة مضبوطة: ${u.public_keys}. لا يُقبل إلا ملف موقّع بأحدها.` : "لا مفتاح عامًا: يُقبل الملف بمطابقة بصمته المنشورة."} المفتاح الخاص لا يدخل البرنامج أبدًا.</span>
        <div className="row" style={{ gap: 8 }}><input className="inp f" dir="ltr" value={keys} onChange={(e) => setKeys(e.target.value)} placeholder="المفتاح العام Ed25519 (base64)" aria-label="المفتاح العام" />
          {keys.trim() && <label className="fld" style={{ minWidth: 160 }}>كلمة مرورك<PasswordInput className="inp" autoComplete="current-password" value={tpw} onChange={(e) => setTpw(e.target.value)} /></label>}
          <button className="btn sm" disabled={busy || !keys.trim() || !tpw} onClick={saveKeys}>احفظ المفتاح</button></div>
        <span className="mu" style={{ fontSize: 12 }}>تغيير المفتاح أو القناة يحتاج كلمة مرورك، ويصل تنبيه إلى المديرين والمحرّرين (وموافقة ثانية إن فعّلها المدير).{u.builtin_keys ? ` مفتاح مضمّن مع البرنامج: ${u.builtin_keys} (لا يُزال من هنا).` : ""}</span>
      </details>
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}

function OffsitePanel({ o, server, reload }: { o: Ops; server: boolean; reload: () => void }) {
  const p = o.offsite.pull;
  const [url, setUrl] = useState(p.url);
  const [token, setToken] = useState("");
  const [ca, setCa] = useState("");
  const [shown, setShown] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, guard] = useSubmit();
  const act = (fn: () => Promise<unknown>) => guard(async () => { setMsg(""); try { await fn(); } catch (e) { setMsg((e as Error).message); } reload(); });
  return (
    <section className="card" aria-label="نسخة خارج الخادم" data-ops-offsite>
      <h2>{server ? "نسخة خارج الخادم" : "اسحب نسخة الخادم"}</h2>
      {server ? (
        <>
          <span className="mu" style={{ fontSize: 12 }}>إن تعطّل قرص الخادم أو حذفه المزوّد ضاع كل شيء. حاسوب غرفة الأخبار يسحب النسخة اليومية (مشفّرة، ومعها الملفات) كل يوم حين يكون متصلًا، دون خدمة مدفوعة.</span>
          <div className="row"><span className="f">آخر سحب</span><b>{o.offsite.serve.last_pull_at ? fmtDateTimeAr(o.offsite.serve.last_pull_at) : "لم يُسحب بعد"}</b></div>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn sm pri" disabled={busy} onClick={() => act(async () => setShown((await api<{ token: string }>("/api/admin/offsite/serve/token", { method: "POST" })).token))}>
              {o.offsite.serve.enabled ? "رمز سحب جديد (يُبطل القديم)" : "أنشئ رمز السحب"}</button>
            {o.offsite.serve.enabled && <button className="btn sm" disabled={busy} onClick={() => act(() => api("/api/admin/offsite/serve/token", { method: "DELETE" }))}>أوقف السحب</button>}
          </div>
          {shown && <div className="msg ok" role="status">رمز السحب (يظهر الآن مرة واحدة): <b dir="ltr" style={{ userSelect: "all" }}>{shown}</b><br />اكتبه في حاسوب غرفة الأخبار: «صحة النظام ← اسحب نسخة الخادم».</div>}
        </>
      ) : (
        <>
          <span className="mu" style={{ fontSize: 12 }}>إن كان لغرفة الأخبار خادم: هذا الحاسوب ينزّل نسخته اليومية المشفّرة مرة في اليوم (الجديد فقط، ويستأنف ما انقطع)، ويبقي آخر 7 نسخ في: <bdi dir="ltr">{p.folder}</bdi></span>
          <div className="row"><span className="f">آخر سحب ناجح</span><b>{p.last_ok_at ? `${fmtDateTimeAr(p.last_ok_at)}${p.last_bytes ? ` · ${sizeAr(p.last_bytes)} جديدة` : ""}` : "لم يُسحب بعد"}</b></div>
          {p.last_error && <div className="msg warn">{p.last_error}</div>}
          {p.postponed && <div className="msg" role="status" data-offsite-postponed>{p.postponed}</div>}
          <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="fld f" style={{ minWidth: 240 }}>عنوان الخادم<input className="inp" dir="ltr" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://marsad.example.org" /></label>
            <label className="fld f" style={{ minWidth: 200 }}>رمز السحب{p.has_token ? " (محفوظ)" : ""}<PasswordInput className="inp" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} /></label>
          </div>
          <details><summary>شهادة الخادم الداخلية (إن كانت «internal»)</summary>
            <textarea className="inp" dir="ltr" rows={3} value={ca} onChange={(e) => setCa(e.target.value)} placeholder="-----BEGIN CERTIFICATE-----" aria-label="شهادة الخادم" /></details>
          <div className="row" style={{ gap: 8 }}>
            <button className="btn sm" disabled={busy} onClick={() => act(() => api("/api/admin/offsite/pull", { method: "PUT", body: { url, token: token || null, ca_pem: ca || null } }).then(() => { setToken(""); setMsg("حُفظ."); }))}>احفظ</button>
            <button className="btn sm pri" disabled={busy || !p.has_token} onClick={() => act(async () => {
              const r = await withJob<{ bytes: number }>(await api("/api/admin/offsite/pull/run", { method: "POST" }), () => setMsg("يُسحب…"));
              setMsg(`انتهى السحب: ${sizeAr(r.bytes)} جديدة.`);
            })}>اسحب الآن</button>
          </div>
        </>
      )}
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}

function RecoveryPanel({ printed, reload }: { printed: string | null; reload: () => void }) {
  const [pw, setPw] = useState("");
  const [sheet, setSheet] = useState<{ text: string; file_name: string; how: string } | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, guard] = useSubmit();
  const show = () => guard(async () => {
    try { setSheet(await api("/api/admin/ops/recovery-sheet", { method: "POST", body: { password: pw } })); setPw(""); reload(); }
    catch (e) { setMsg((e as Error).message); }
  });
  const save = () => {
    if (!sheet) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([sheet.text], { type: "text/plain;charset=utf-8" }));
    a.download = sheet.file_name; a.click(); URL.revokeObjectURL(a.href);
  };
  return (
    <section className="card" aria-label="ورقة الاسترداد" data-ops-recovery>
      <h2>ورقة الاسترداد</h2>
      <span className="mu" style={{ fontSize: 12 }}>مفتاح التشفير وكلمة مرور القاعدة محفوظان في مجلد إعدادات ويندوز، لا في مجلد البيانات. إن أُعيد تثبيت ويندوز ضاعا، ولا تُفتح بياناتك دونهما. اطبع الورقة مرة واحدة واحفظها خارج الحاسوب. {printed ? `آخر طباعة: ${fmtDateTimeAr(printed)}.` : "لم تُطبع بعد."}</span>
      {!sheet && (
        <form className="row" onSubmit={(e) => { e.preventDefault(); show(); }} style={{ gap: 8 }}>
          <label className="fld f">كلمة مرورك<PasswordInput className="inp" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
          <button className="btn pri" disabled={!pw || busy}>اعرض ورقة الاسترداد</button>
        </form>
      )}
      {sheet && (
        <div className="msg ok" role="status">
          <pre dir="ltr" style={{ whiteSpace: "pre-wrap", userSelect: "all", margin: 0 }}>{sheet.text}</pre>
          <p>{sheet.how}</p>
          <div className="row" style={{ gap: 8 }}><button className="btn sm pri" onClick={() => window.print()}>اطبعها</button>
            <button className="btn sm" onClick={save}>احفظها ملفًا (على ذاكرة USB لا على الحاسوب)</button>
            <button className="btn sm" onClick={() => setSheet(null)}>حفظتها</button></div>
        </div>
      )}
      {msg && <div className="msg" role="status">{msg}</div>}
    </section>
  );
}
