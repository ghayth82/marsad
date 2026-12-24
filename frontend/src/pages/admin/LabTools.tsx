// «أدوات المختبر» في الإدارة: قائمة ثقة شهادات المصدر (C2PA)، والأدوات الاختيارية (كلها مطفأة حتى يفعّلها المدير).
import { PasswordInput } from "../../ui/PasswordInput";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { fmtDateAr } from "../../lib/i18n";

type Anchor = { fingerprint: string; name: string; org: string; country: string; expires: string; source: "default" | "admin"; active: boolean };
type Trust = { anchors: Anchor[]; use_default: boolean; updated_at: string; active: number; source_url: string };
type Tools = { ytdlp: boolean; ytdlp_installed: boolean; tsa: boolean; tsa_url: string; detectors: { id: string; name: string; url: string; has_key: boolean }[] };

export function C2paTrust() {
  const [t, setT] = useState<Trust | null>(null);
  const [pem, setPem] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);
  useEffect(() => { api<Trust>("/api/labs/c2pa/trust").then(setT).catch((x) => setMsg({ ok: false, text: (x as Error).message })); }, []);
  const go = async (fn: () => Promise<Trust>, ok: string) => {
    setBusy(true); setMsg(null);
    try { setT(await fn()); setMsg({ ok: true, text: ok }); } catch (x) { setMsg({ ok: false, text: (x as Error).message }); } finally { setBusy(false); }
  };
  if (!t) return <section className="card"><h2>الجهات الموثوقة لشهادة المصدر (C2PA)</h2>{msg && <div className="msg err">{msg.text}</div>}</section>;
  const shown = all ? t.anchors : t.anchors.slice(0, 8);
  return (
    <section className="card" aria-label="الجهات الموثوقة لشهادة المصدر" data-c2pa-trust>
      <h2>الجهات الموثوقة لشهادة المصدر (C2PA)</h2>
      <span className="mu" style={{ fontSize: 13 }}>
        صورة عليها «شهادة مصدر» موقّعة من جهة في هذه القائمة (كاميرا أو هاتف أو وكالة) تصل إلى «دليل قاطع» على مصدرها.
        القائمة الرسمية من تحالف C2PA مضمَّنة في البرنامج{t.updated_at ? `، وحُدّثت ${fmtDateAr(t.updated_at)}` : ""}. الفعّال الآن: {t.active}.
      </span>
      {shown.map((a) => (
        <div key={a.fingerprint} className="row" data-anchor={a.fingerprint.slice(0, 12)}>
          <span className="f"><b dir="auto">{a.org || a.name}</b>{a.org && a.name !== a.org ? <span className="mu"> · {a.name}</span> : null}
            <br /><span className="mu" style={{ fontSize: 12 }}>{a.source === "admin" ? "أضافها المدير" : "من القائمة الرسمية"} · تنتهي {a.expires.split("-").reverse().map(Number).join("/")}</span></span>
          {a.active
            ? <button type="button" className="btn sm" disabled={busy} onClick={() => go(() => api<Trust>(`/api/labs/c2pa/trust/${a.fingerprint}`, { method: "DELETE" }), "أُزيلت من القائمة.")}>أزل</button>
            : <button type="button" className="btn sm" disabled={busy} onClick={() => go(() => api<Trust>(`/api/labs/c2pa/trust/${a.fingerprint}/restore`, { method: "POST" }), "أُعيدت إلى القائمة.")}>أعدها</button>}
        </div>
      ))}
      {t.anchors.length > 8 && <button type="button" className="btn sm" onClick={() => setAll(!all)}>{all ? "اعرض أقل" : `اعرض الكل (${t.anchors.length})`}</button>}
      <details>
        <summary className="mu" style={{ cursor: "pointer" }}>أضف جهة توقيع (شهادة PEM)</summary>
        <textarea className="inp" dir="ltr" rows={4} value={pem} onChange={(e) => setPem(e.target.value)} placeholder="-----BEGIN CERTIFICATE-----" aria-label="شهادة الجهة" />
        <button type="button" className="btn sm pri" disabled={busy || pem.trim().length < 20}
          onClick={() => go(() => api<Trust>("/api/labs/c2pa/trust", { method: "POST", body: { pem } }), "أُضيفت الجهة.").then(() => setPem(""))}>أضف</button>
      </details>
      <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy}
        onClick={() => go(() => api<Trust>("/api/labs/c2pa/trust-update", { method: "POST" }), "حُدّثت القائمة الرسمية.")}>حدّث القائمة الرسمية من مصدرها</button>
      {msg && <div className={`msg ${msg.ok ? "ok" : "err"}`} role="status">{msg.text}</div>}
    </section>
  );
}

export function LabToolsAdmin() {
  const [t, setT] = useState<Tools | null>(null);
  const [tsa, setTsa] = useState("");
  const [det, setDet] = useState({ name: "", url: "", key: "", field: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { api<Tools>("/api/labs/tools").then((x) => { setT(x); setTsa(x.tsa_url); }).catch(() => {}); }, []);
  const save = async (body: Record<string, unknown>, ok: string) => {
    setMsg(null);
    try { const x = await api<Tools>("/api/labs/tools", { method: "PUT", body }); setT(x); setTsa(x.tsa_url); setMsg({ ok: true, text: ok }); }
    catch (e) { setMsg({ ok: false, text: (e as Error).message }); }
  };
  if (!t) return null;
  return (
    <section className="card" aria-label="أدوات المختبر الاختيارية" data-lab-tools>
      <h2>أدوات المختبر الاختيارية</h2>
      <span className="mu" style={{ fontSize: 13 }}>كلها مطفأة حتى تفعّلها. البرنامج لا يشترك في أي خدمة مدفوعة: المفتاح الذي تضيفه حسابك أنت.</span>

      <label style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
        <input type="checkbox" checked={t.ytdlp} onChange={(e) => save({ ytdlp: e.target.checked }, e.target.checked ? "فُعّل جلب الفيديو من المنصات." : "أُطفئ جلب الفيديو.")} />
        <span><b>جلب الفيديو من المنصات</b> (يوتيوب، X، تيك توك…) لاستخراج لقطاته.
          <br /><span className="mu" style={{ fontSize: 12 }}>{t.ytdlp_installed ? "أداة yt-dlp مثبتة." : "أداة yt-dlp غير مثبتة على هذا الجهاز: يظهر الزر حين تُثبَّت."} شروط بعض المنصات تقيّد تنزيل المحتوى؛ للتحقق الصحفي فقط.</span></span>
      </label>

      <form onSubmit={(e) => { e.preventDefault(); save({ tsa_url: tsa }, tsa ? "حُفظت جهة الختم الزمني." : "أُطفئ الختم الزمني."); }} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <b>الختم الزمني الموثوق (RFC 3161)</b>
        <span className="mu" style={{ fontSize: 12 }}>يثبت أن نسخة الصفحة أو الملف كانت موجودة في وقت معيّن. جهات مجانية موجودة، مثل https://freetsa.org/tsr. اتركه فارغًا لإطفائه.</span>
        <div style={{ display: "flex", gap: 6 }}>
          <input className="inp" dir="ltr" style={{ flex: 1 }} value={tsa} onChange={(e) => setTsa(e.target.value)} placeholder="https://freetsa.org/tsr" aria-label="رابط جهة الختم الزمني" />
          <button className="btn sm">احفظ</button>
        </div>
      </form>

      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <b>كاشف توليد الصور (موصل)</b>
        <span className="mu" style={{ fontSize: 12 }}>يرسل الصورة إلى الخدمة بضغطة من الصحفي فقط. النتيجة «مؤشر» دائمًا، وإن اختلف كاشفان يُعرض الخلاف والقرار للصحفي.</span>
        {t.detectors.map((d) => (
          <div key={d.id} className="row"><span className="f"><b>{d.name}</b> <span className="mu" dir="ltr">{d.url}</span>{d.has_key ? "" : " · بلا مفتاح"}</span>
            <button type="button" className="btn sm" onClick={() => save({ remove_detector: d.id }, "أُزيل الكاشف.")}>أزل</button></div>
        ))}
        <form onSubmit={(e) => { e.preventDefault(); save({ detector: det }, "أُضيف الكاشف.").then(() => setDet({ name: "", url: "", key: "", field: "" })); }}
          style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          <input className="inp" style={{ flex: "1 1 120px" }} value={det.name} onChange={(e) => setDet({ ...det, name: e.target.value })} placeholder="الاسم" aria-label="اسم الكاشف" />
          <input className="inp" dir="ltr" style={{ flex: "2 1 200px" }} value={det.url} onChange={(e) => setDet({ ...det, url: e.target.value })} placeholder="https://…" aria-label="رابط الكاشف" />
          <PasswordInput className="inp" dir="ltr" style={{ flex: "1 1 140px" }} value={det.key} onChange={(e) => setDet({ ...det, key: e.target.value })} placeholder="المفتاح" aria-label="مفتاح الكاشف" autoComplete="off" />
          <input className="inp" dir="ltr" style={{ flex: "1 1 120px" }} value={det.field} onChange={(e) => setDet({ ...det, field: e.target.value })} placeholder="حقل النسبة (اختياري)" aria-label="حقل النسبة" />
          <button className="btn sm" disabled={!det.name.trim() || !det.url.trim() || !det.key.trim()}>أضف</button>
        </form>
      </div>
      <span className="mu" style={{ fontSize: 12 }}>تصدير نسخ الصفحات المحفوظة بصيغة WACZ متاح دائمًا من «الأرشيف».</span>
      {msg && <div className={`msg ${msg.ok ? "ok" : "err"}`} role="status">{msg.text}</div>}
    </section>
  );
}
