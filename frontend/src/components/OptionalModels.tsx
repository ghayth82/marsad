// نماذج اختيارية صغيرة مجانية في «المساعد الذكي»: «المعنى» (مطابقة الشائعة بلهجة أو كلمات أخرى) و«تفريغ الكلام»
// (الجلسة المباشرة). تُنزَّل من نسخ البرنامج ببصمتها، وتعمل على الجهاز وحده، ولا تُشترى.
import { useEffect, useState } from "react";
import { api } from "../api";
import { useCan } from "../session";

type M = { id: string; name: string; family: string; size_gb: number; license: string; license_note: string; arabic: string; strengths: string;
  limits: string; mirrored: boolean; installed: boolean; download: { status?: string; done?: number; total?: number; error?: string } };
type D = { embedding: M[]; speech: M[]; semantic: { enabled: boolean; ready: boolean; reason: string }; transcription: { available: boolean; reason: string };
  whisper_binary: boolean; llama_binary: boolean };

export function OptionalModels() {
  const can = useCan();
  const [d, setD] = useState<D | null>(null);
  const [err, setErr] = useState("");
  const load = () => api<D>("/api/optional-models").then(setD).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (!d || ![...d.embedding, ...d.speech].some((m) => m.download.status === "downloading" || m.download.status === "verifying")) return;
    const t = setInterval(load, 1500); return () => clearInterval(t);
  }, [d]);
  const hasData = !!d;
  useEffect(() => { if (hasData && location.hash === "#optional") document.getElementById("optional")?.scrollIntoView?.({ block: "start" }); }, [hasData]);
  if (err) return <div className="msg err">{err}</div>;
  if (!d) return null;
  const act = async (path: string, method = "POST") => { setErr(""); try { await api(path, { method }); await load(); } catch (e) { setErr((e as Error).message); } };
  const card = (m: M) => {
    const st = m.download.status;
    const pct = m.download.total ? Math.round(100 * (m.download.done ?? 0) / m.download.total) : 0;
    return (
      <div key={m.id} className="row" style={{ flexWrap: "wrap" }} data-optional-model={m.id}>
        <span className="f"><b>{m.name}</b> <span className="mu">· {Math.round(m.size_gb * 1000)} ميغابايت · العربية: {m.arabic} · {m.license}</span>
          <span className="mu" style={{ display: "block" }}>{m.strengths} {m.limits}</span></span>
        {m.installed ? <span className="pill p-ok">منزَّل</span>
          : st === "downloading" || st === "verifying" ? <span className="pill p-warn">{st === "verifying" ? "يُتحقق من البصمة…" : `يُنزَّل ${pct}٪`}</span>
          : !m.mirrored ? <span className="pill p-n">لم يُنسخ بعد إلى حساب البرنامج</span> : null}
        {can("engines.manage") && !m.installed && m.mirrored && st !== "downloading" && st !== "verifying" &&
          <button className="btn sm pri" onClick={() => act(`/api/engines/local/${m.id}/download`)}>نزّل (مجاني)</button>}
        {can("engines.manage") && m.installed && <button className="btn sm" onClick={() => act(`/api/engines/local/${m.id}`, "DELETE")}>احذف من القرص</button>}
        {m.download.error && <span className="msg err" style={{ flexBasis: "100%" }}>{m.download.error}</span>}
      </div>
    );
  };
  return (
    <section className="card" id="optional" aria-labelledby="opt-h" data-optional-models>
      <h2 id="opt-h">نماذج مساعدة صغيرة (اختيارية ومجانية)</h2>
      <span className="mu">تعمل على هذا الجهاز وحده ولا يخرج منها نص. البرنامج يعمل كاملًا دونها: المطابقة بالكلمات، والتفريغ بمحركات «صوتي» أو بالكتابة.</span>
      <h3>المطابقة بالمعنى</h3>
      <span className="mu">تلتقط الشائعة نفسها بلهجة أخرى. {d.semantic.enabled ? (d.semantic.ready ? "تعمل الآن." : d.semantic.reason) : "يشغّلها المدير من «الإدارة ← المراصد الشريكة والمطابقة» بعد التنزيل."}</span>
      {d.embedding.map(card)}
      {!d.llama_binary && <span className="mu">تشغيلها يحتاج محرك llama.cpp المضمَّن في نسخة ويندوز المثبَّتة.</span>}
      <h3>تفريغ الكلام (الجلسة المباشرة)</h3>
      <span className="mu">{d.transcription.available ? "التفريغ متاح الآن." : d.transcription.reason}</span>
      {d.speech.map(card)}
      {!d.whisper_binary && <span className="mu">تشغيله يحتاج برنامج whisper.cpp المضمَّن في نسخة ويندوز المثبَّتة.</span>}
    </section>
  );
}
