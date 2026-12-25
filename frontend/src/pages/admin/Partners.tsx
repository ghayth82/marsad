// «المراصد الشريكة» و«المطابقة بالمعنى»: إعدادات المدير.
// - الموجز الصادر: أحكامنا المعتمدة المنشورة فقط، مطفأ افتراضيًا، برمز يعطيه المدير للشريك بنفسه.
// - الموجزات الواردة: أحكام الشركاء تظهر «حكم من مرصد شريك» ولا تصير حكمًا لنا.
import { PasswordInput } from "../../ui/PasswordInput";
import { askConfirm } from "../../ui/confirm";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, apiForm } from "../../api";
import { countAr, fmtDateTimeAr, W } from "../../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";

type Feed = { id: number; name: string; url: string; has_token: boolean; enabled: boolean; count: number; last_fetched_at: string | null; last_status: string; pending?: number };
type OutTok = { id: string; name: string; created_at: string | null; last_used_at: string | null; pulls: number; revoked: boolean; legacy: boolean };
type Change = { id: number; feed_id: number; partner: string; text: string; label: string; new_label: string; at: string; url: string };
type Fed = { outgoing: { enabled: boolean; has_token: boolean; path: string; count: number | null; explain: string; tokens?: OutTok[] }; feeds: Feed[]; pending?: Change[] };

export function Partners() {
  const l = useLoad(() => api<Fed>("/api/federation"), []);
  const [token, setToken] = useState("");
  const [tokName, setTokName] = useState("");
  const [f, setF] = useState({ name: "", url: "", token: "" });
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, run] = useSubmit();
  const d = l.data;
  const out = (enabled: boolean, new_token = false) => run(async () => {
    try { const r = await api<{ token: string | null }>("/api/federation/outgoing", { method: "PUT", body: { enabled, new_token, partner: tokName } }); setToken(r.token ?? ""); l.reload(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const addTok = (e: React.FormEvent) => { e.preventDefault(); run(async () => {
    try { const r = await api<{ token: string }>("/api/federation/outgoing/tokens", { method: "POST", body: { name: tokName } }); setToken(r.token); setTokName(""); l.reload(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  }); };
  const decide = (id: number, accept: boolean) => run(async () => {
    try { await api(`/api/federation/changes/${id}`, { method: "POST", body: { accept } }); l.reload(); } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const add = (e: React.FormEvent) => {
    e.preventDefault();
    run(async () => {
      try { const r = await api<Feed & { result: { error?: string } | null }>("/api/federation/feeds", { method: "POST", body: f });
        setMsg(r.result?.error ? { k: "warn", t: `أُضيف، لكن ${r.result.error}` } : { k: "ok", t: "أُضيف الشريك." }); setF({ name: "", url: "", token: "" }); l.reload(); }
      catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
    });
  };
  const imp = (id: number, file?: File) => run(async () => {
    try {
      const fd = new FormData(); if (file) fd.append("file", file);
      await apiForm(`/api/federation/feeds/${id}/import`, fd); setMsg({ k: "ok", t: "استُورد." }); l.reload();
    } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <SemanticPanel />
      <LoadState l={l} what="المراصد الشريكة" />
      {d && <>
        <section className="card" aria-labelledby="out-h">
          <h2 id="out-h">موجز أحكامنا للمراصد الشريكة</h2>
          <span className="mu">{d.outgoing.explain}</span>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <span className={`pill ${d.outgoing.enabled ? "p-ok" : "p-n"}`}>{d.outgoing.enabled ? `مفتوح · ${countAr(d.outgoing.count ?? 0, W.verdict)}` : "مطفأ"}</span>
            {d.outgoing.enabled ? <button className="btn sm" disabled={busy} onClick={() => out(false)}>أطفئ الموجز</button>
              : <button className="btn sm pri" disabled={busy} onClick={() => out(true)}>افتح الموجز</button>}
          </div>
          {d.outgoing.enabled && <form className="row" style={{ gap: 8, flexWrap: "wrap" }} onSubmit={addTok} data-out-token>
            <label className="fld">اسم الشريك الذي ستعطيه رمزًا<input className="inp" required minLength={2} value={tokName} onChange={(e) => setTokName(e.target.value)} /></label>
            <button className="btn sm" disabled={busy}>رمز جديد لهذا الشريك</button>
          </form>}
          {(d.outgoing.tokens ?? []).map((t) => (
            <div key={t.id} className="row" style={{ flexWrap: "wrap" }}>
              <span className="f"><b>{t.name}</b><span className="mu">{t.created_at ? ` · أُنشئ ${fmtDateTimeAr(t.created_at)}` : ""} · {t.last_used_at ? `آخر سحب: ${fmtDateTimeAr(t.last_used_at)} · ${countAr(t.pulls, { one: "مرة", two: "مرتان", few: "مرات", many: "مرة", fem: true })}` : "لم يسحب بعد"}</span></span>
              <span className={`pill ${t.revoked ? "p-n" : "p-ok"}`}>{t.revoked ? "ملغى" : "فعّال"}</span>
              {!t.revoked && <button className="btn sm danger" disabled={busy} onClick={async () => { if (await askConfirm({ message: `إلغاء رمز «${t.name}»؟ يتوقف هذا الشريك وحده عن سحب الموجز.`, ok: "ألغِ الرمز", danger: true })) run(async () => { await api(`/api/federation/outgoing/tokens/${t.id}`, { method: "DELETE" }); l.reload(); }); }}>ألغِ رمزه</button>}
            </div>
          ))}
          {token && <div className="msg warn" role="status">الرمز يظهر مرة واحدة: انسخه وأعطه للشريك بنفسك. العنوان: <bdi dir="ltr">{location.origin}{d.outgoing.path}</bdi> · الرمز: <bdi dir="ltr">{token}</bdi>
            <br />يرسله الشريك في الترويسة <bdi dir="ltr">Authorization: Bearer</bdi>، لا في الرابط.
            {/^(localhost|127\.|\[::1\])/.test(location.hostname) && <><br />هذا عنوان جهازك المحلي، ولا يصل إليه الشريك من الإنترنت. أعطه عنوان خادمكم (مثل https://marsad.example.org) بعد نقل البرنامج إلى خادم.</>}</div>}
        </section>
        {!!d.pending?.length && <section className="card" aria-labelledby="chg-h" data-partner-changes>
          <h2 id="chg-h">تغيّرت أحكام الشريك</h2>
          <span className="mu">غيّر الشريك هذه الأحكام دون إشعار تصحيح. يبقى الحكم السابق ظاهرًا حتى تقرر: اقبل الحكم الجديد أو ارفضه.</span>
          {d.pending.map((c) => (
            <div key={c.id} className="row" style={{ flexWrap: "wrap", alignItems: "flex-start" }}>
              <span className="f"><b>{c.partner}</b> · {c.text}<br /><span className="mu">من «{c.label || "بلا وصف"}» إلى «{c.new_label || "بلا وصف"}» · {fmtDateTimeAr(c.at)}</span>
                {c.url && <> · <a dir="ltr" href={c.url} target="_blank" rel="noreferrer noopener">مقاله</a></>}</span>
              <button className="btn sm" disabled={busy} onClick={() => decide(c.id, true)}>اقبل الحكم الجديد</button>
              <button className="btn sm" disabled={busy} onClick={() => decide(c.id, false)}>ارفضه</button>
            </div>
          ))}
        </section>}
        <section className="card" aria-labelledby="in-h">
          <h2 id="in-h">مراصد شريكة نستقبل أحكامها</h2>
          <form onSubmit={add} style={{ display: "grid", gap: 8, gridTemplateColumns: "repeat(auto-fit,minmax(200px,1fr))" }}>
            <label className="fld">اسم المرصد<input className="inp" required minLength={2} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
            <label className="fld">رابط موجزه (اختياري)<input className="inp" dir="ltr" value={f.url} placeholder="https://" onChange={(e) => setF({ ...f, url: e.target.value })} /></label>
            <label className="fld">رمزه (إن أعطاك واحدًا)<PasswordInput className="inp" dir="ltr" autoComplete="off" value={f.token} onChange={(e) => setF({ ...f, token: e.target.value })} /></label>
            <div><button className="btn pri" disabled={busy}>أضف الشريك</button></div>
          </form>
          {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
          {!d.feeds.length && <span className="mu">لا شركاء بعد. أحكامهم تظهر في «شوهدت من قبل» ومطابقة البلاغات بعلامة «حكم من مرصد شريك».</span>}
          {d.feeds.map((p) => (
            <div key={p.id} className="row" style={{ flexWrap: "wrap" }}>
              <span className="f"><b>{p.name}</b><span className="mu"> · {p.count} حكمًا{p.last_fetched_at ? ` · آخر تحديث ${fmtDateTimeAr(p.last_fetched_at)}` : ""}{p.last_status ? ` · ${p.last_status}` : ""}</span>
                {!!p.pending && <span className="pill p-warn">{p.pending} ينتظر مراجعتك</span>}</span>
              {p.url ? <button className="btn sm" disabled={busy} onClick={() => imp(p.id)}>حدّث الآن</button>
                : <label className="btn sm">استورد ملفًا<input type="file" accept=".json,application/json" hidden onChange={(e) => e.target.files?.[0] && imp(p.id, e.target.files[0])} /></label>}
              <button className="btn sm" disabled={busy} onClick={() => run(async () => { await api(`/api/federation/feeds/${p.id}`, { method: "PATCH", body: { enabled: !p.enabled } }); l.reload(); })}>{p.enabled ? "أوقف" : "شغّل"}</button>
              <button className="btn sm" disabled={busy} onClick={async () => { if (await askConfirm({ message: `حذف «${p.name}» وأحكامه المستوردة؟`, ok: "احذف المرصد الشريك", danger: true })) run(async () => { await api(`/api/federation/feeds/${p.id}`, { method: "DELETE" }); l.reload(); }); }}>احذف</button>
            </div>
          ))}
        </section>
      </>}
    </div>
  );
}

type Sem = { enabled: boolean; model: string; threshold: number; ready: boolean; reason: string; explain: string; external: boolean;
  vectors: { claim: number; partner: number }; models: { id: string; name: string; size_gb: number; installed: boolean; mirrored: boolean }[] };

/** «المطابقة بالمعنى»: مفتاح المدير وشرحه، ونموذجها. التنزيل من «المساعد الذكي». */
export function SemanticPanel() {
  const l = useLoad(() => api<Sem>("/api/semantic"), []);
  const [busy, run] = useSubmit();
  const [err, setErr] = useState("");
  const s = l.data;
  const save = (body: Partial<Sem>) => run(async () => { setErr(""); try { l.setData(await api<Sem>("/api/semantic", { method: "PUT", body })); } catch (x) { setErr((x as Error).message); } });
  if (!s) return <LoadState l={l} what="المطابقة بالمعنى" />;
  return (
    <section className="card" aria-labelledby="sem-h" data-semantic>
      <h2 id="sem-h">المطابقة بالمعنى (اللهجات والصياغات المختلفة)</h2>
      <span className="mu">{s.explain}</span>
      <label className="chk"><input type="checkbox" checked={s.enabled} disabled={busy} onChange={(e) => save({ enabled: e.target.checked })} />شغّل المطابقة بالمعنى</label>
      <label className="fld">النموذج<select className="inp" value={s.model} disabled={busy} onChange={(e) => save({ model: e.target.value })}>
        {s.models.map((m) => <option key={m.id} value={m.id}>{m.name} ({Math.round(m.size_gb * 1000)} ميغابايت){m.installed ? " · منزَّل" : ""}</option>)}</select></label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <span className={`pill ${s.ready ? "p-ok" : "p-n"}`}>{s.ready ? `تعمل · المفهرس: ${countAr(s.vectors.claim, W.claim)}` : s.reason}</span>
        {s.enabled && !s.ready && !s.external && <Link className="btn sm" to="/engines/library#optional">نزّله من «مكتبة المحركات»</Link>}
        {s.ready && <button className="btn sm" disabled={busy} onClick={() => run(async () => { l.setData(await api<Sem>("/api/semantic/index", { method: "POST" })); })}>فهرس الآن</button>}
      </div>
      <ThresholdField value={s.threshold} busy={busy} onSave={(threshold) => save({ threshold })} />
      {err && <div className="msg err" role="alert">{err}</div>}
    </section>
  );
}

/** حد التشابه بالمعنى: أعلى = تطابقات أقل وأدق، أدنى = تطابقات أكثر وفيها ما لا يشبه حقًا. */
function ThresholdField({ value, busy, onSave }: { value: number; busy: boolean; onSave: (v: number) => void }) {
  const [v, setV] = useState(value);
  useEffect(() => { setV(value); }, [value]);
  return (
    <div className="fld" data-threshold>
      <label htmlFor="sem-thr">حد التشابه: {Math.round(v * 100)}٪</label>
      <input id="sem-thr" type="range" min={0.5} max={0.99} step={0.01} value={v} disabled={busy} onChange={(e) => setV(Number(e.target.value))} />
      <span className="mu" style={{ fontSize: 13 }}>الافتراضي حد النموذج المعايَر (75٪ لـ EmbeddingGemma، و68٪ لـ BGE-M3)، و«احسب أفضل حد لهذا النموذج» في «جودة التحليل العربي». ارفعه إن ظهرت تطابقات لا تشبه الشائعة حقًا، واخفضه إن فاتتك صياغات قريبة. يُعرض كل تطابق عليك، والقرار لك.</span>
      <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy || Math.abs(v - value) < 0.005} onClick={() => onSave(Math.round(v * 100) / 100)}>احفظ الحد</button>
    </div>
  );
}
