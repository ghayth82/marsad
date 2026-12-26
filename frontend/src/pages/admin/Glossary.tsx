// «قاموس المصطلحات»: ما لا يُترجم، والمصطلح المفضّل، وتوجيهات الأسلوب، تُرسل مع الترجمة والعربيزي.
// المحرّر يقترح من لوحة الترجمة، ومن يعتمد الأحكام أو المدير يعتمد هنا. يُستورد ويُصدَّر ملفًا (Markdown أو CSV).
import { useCallback, useEffect, useState } from "react";
import { api } from "../../api";
import { askConfirm } from "../../ui/confirm";

type Term = { warning?: string; id: number; kind: string; kind_ar: string; source_lang: string; target_lang: string; source_term: string; target_term: string;
  note: string; status: string; status_ar: string; builtin: false };
type Builtin = { id: string; kind: string; kind_ar: string; source_term: string; target_term: string; enabled: boolean };
type Data = { terms: Term[]; builtin: Builtin[]; langs: Record<string, string>; pending: number; can_approve: boolean };
type Form = { id?: number; kind: string; source_lang: string; target_lang: string; source_term: string; target_term: string; note: string };
const EMPTY: Form = { kind: "prefer", source_lang: "en", target_lang: "ar", source_term: "", target_term: "", note: "" };
const KIND_HINT: Record<string, string> = {
  keep: "يبقى كما هو في الترجمة (اسم منصة، اختصار، اسم حساب).",
  prefer: "حين يظهر المصطلح في الأصل يُكتب بالصيغة المعتمدة في الترجمة.",
  style: "جملة قصيرة يلتزم بها المساعد في كل ترجمة لهذا الزوج من اللغات.",
};

export function Glossary() {
  const [d, setD] = useState<Data | null>(null);
  const [f, setF] = useState<Form>(EMPTY);
  const [msg, setMsg] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [imp, setImp] = useState<string | null>(null);
  const [sugg, setSugg] = useState<Form[] | null>(null);
  const load = useCallback(() => api<Data>("/api/glossary").then(setD).catch((e) => setMsg({ k: "err", t: (e as Error).message })), []);
  useEffect(() => { load(); }, [load]);
  if (!d) return msg ? <div className="msg err">{msg.t}</div> : null;
  const lang = (k: string) => d.langs[k] ?? k;
  const act = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    try { await fn(); await load(); setMsg({ k: "ok", t: ok }); } catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  };
  const save = () => act(async () => {
    const body = { kind: f.kind, source_lang: f.source_lang, target_lang: f.target_lang, source_term: f.source_term, target_term: f.target_term, note: f.note };
    await api(f.id ? `/api/glossary/${f.id}` : "/api/glossary", { method: f.id ? "PUT" : "POST", body });
    setF(EMPTY);
  }, f.id ? "عُدّل المدخل." : d.can_approve ? "أُضيف إلى القاموس واعتُمد." : "أُرسل الاقتراح؛ يُستعمل بعد اعتماده.");
  const pending = d.terms.filter((t) => t.status === "proposed");
  const approved = d.terms.filter((t) => t.status === "approved");
  const download = (format: string) => { window.location.href = `/api/glossary/export?format=${format}`; };
  const LangSel = ({ v, on, label, noArabizi }: { v: string; on: (x: string) => void; label: string; noArabizi?: boolean }) => (
    <label className="fld">{label}<select className="inp" value={v} onChange={(e) => on(e.target.value)}>
      {Object.entries(d.langs).filter(([k]) => !(noArabizi && k === "arabizi")).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>);
  return (
    <div className="cols" data-glossary-admin>
      <div className="grow">
        <section className="card">
          <h2>قاموس المصطلحات</h2>
          <span className="mu">يرسل المساعد الذكي مع كل ترجمة (وتحويل عربيزي) المصطلحات المعتمدة التي تظهر في النص وحدها، فتبقى التعليمات قصيرة.
            بعد الجواب يظهر للصحفي ما لم يحترمه المساعد، مثل «لم تُحترم 2 من مصطلحات القاموس»، ولا نصحّح شيئًا وحدنا.</span>
          {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
        </section>
        {!!pending.length && (
          <section className="card" data-glossary-pending>
            <h2>مقترحات تنتظر الاعتماد ({pending.length.toLocaleString("ar")})</h2>
            {pending.map((t) => (
              <div className="row" key={t.id}>
                <span className="f"><span className="pill p-warn">{t.kind_ar}</span> <b dir="auto">{t.source_term}</b>{t.target_term && <> ← <b dir="auto">{t.target_term}</b></>}
                  <span className="mu"> · {lang(t.source_lang)} ← {lang(t.target_lang)}</span>
                  {t.kind === "style" && <span className="msg warn" style={{ display: "block", fontSize: 12, marginTop: 4 }} data-glossary-style-warning>
                    <b>تعليمات للمساعد:</b> {t.warning || "هذا التوجيه يدخل تعليمات المساعد الذكي في كل ترجمة. اقرأه كاملًا قبل اعتماده."}</span>}</span>
                {d.can_approve && <>
                  <button className="btn sm pri" onClick={() => act(() => api(`/api/glossary/${t.id}/approve`, { method: "POST" }), "اعتُمد المصطلح.")}>اعتمد</button>
                  <button className="btn sm" onClick={() => act(() => api(`/api/glossary/${t.id}/reject`, { method: "POST" }), "رُفض الاقتراح.")}>ارفض</button>
                </>}
              </div>
            ))}
          </section>
        )}
        <section className="card">
          <h2>المصطلحات المعتمدة ({approved.length.toLocaleString("ar")})</h2>
          {!approved.length && <span className="mu">لا مصطلحات بعد. أضف أولها من النموذج، أو استورد ملف قاموس.</span>}
          {!!approved.length && <div className="tw"><table>
            <thead><tr><th>النوع</th><th>في الأصل</th><th>في الترجمة</th><th>اللغتان</th><th></th></tr></thead>
            <tbody>{approved.map((t) => (
              <tr key={t.id}>
                <td>{t.kind_ar}</td>
                <td dir="auto">{t.source_term || "—"}</td>
                <td dir="auto">{t.kind === "keep" ? <span className="mu">كما هو</span> : t.target_term}</td>
                <td>{lang(t.source_lang)} ← {lang(t.target_lang)}</td>
                <td style={{ whiteSpace: "nowrap" }}>{d.can_approve && <>
                  <button className="btn sm" onClick={() => setF({ id: t.id, kind: t.kind, source_lang: t.source_lang, target_lang: t.target_lang, source_term: t.source_term, target_term: t.target_term, note: t.note })}>تعديل</button>{" "}
                  <button className="btn sm danger" onClick={async () => { if (await askConfirm({ message: `حذف «${t.source_term || t.target_term}» من القاموس؟`, ok: "احذف", danger: true })) act(() => api(`/api/glossary/${t.id}`, { method: "DELETE" }), "حُذف المدخل."); }}>حذف</button>
                </>}</td>
              </tr>))}</tbody>
          </table></div>}
        </section>
        <section className="card" data-glossary-builtin>
          <h2>قواعد مضمّنة</h2>
          <span className="mu">تعمل دائمًا ما لم توقفها: ما يظهر من هذه في الأصل يُنقل كما هو.</span>
          {d.builtin.map((b) => (
            <label key={b.id} className="chk">
              <input type="checkbox" checked={b.enabled} disabled={!d.can_approve}
                onChange={(e) => act(() => api(`/api/glossary/builtin/${encodeURIComponent(b.id)}`, { method: "PUT", body: { enabled: e.target.checked } }), e.target.checked ? "شُغّلت القاعدة." : "أُوقفت القاعدة.")} />
              {b.kind === "keep" ? `لا يُترجم: ${b.source_term}` : `توجيه: ${b.target_term}`}
            </label>
          ))}
        </section>
      </div>
      <div className="side">
        <section className="card">
          <h2>{f.id ? "تعديل مدخل" : d.can_approve ? "أضف مصطلحًا" : "اقترح مصطلحًا"}</h2>
          <form onSubmit={(e) => { e.preventDefault(); save(); }} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <label className="fld">النوع<select className="inp" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              <option value="prefer">المصطلح المفضّل</option><option value="keep">لا يُترجم</option><option value="style">توجيه أسلوبي</option></select></label>
            <span className="mu" style={{ fontSize: 12 }}>{KIND_HINT[f.kind]}</span>
            <div className="g4" style={{ gridTemplateColumns: "1fr 1fr" }}>
              <LangSel v={f.source_lang} on={(x) => setF({ ...f, source_lang: x })} label="لغة الأصل" />
              <LangSel v={f.target_lang} on={(x) => setF({ ...f, target_lang: x })} label="لغة الترجمة" noArabizi />
            </div>
            {f.kind !== "style" && <label className="fld">{f.kind === "keep" ? "المصطلح الذي لا يُترجم" : "المصطلح في الأصل"}
              <input className="inp" dir="auto" value={f.source_term} maxLength={300} onChange={(e) => setF({ ...f, source_term: e.target.value })} /></label>}
            {f.kind !== "keep" && <label className="fld">{f.kind === "style" ? "التوجيه" : "المصطلح المفضّل"}
              <input className="inp" dir="auto" value={f.target_term} maxLength={300} onChange={(e) => setF({ ...f, target_term: e.target.value })} /></label>}
            <label className="fld">ملاحظة <span className="mu">(اختيارية)</span><input className="inp" value={f.note} maxLength={500} onChange={(e) => setF({ ...f, note: e.target.value })} /></label>
            <div className="tabs"><button className="btn pri">{f.id ? "احفظ" : d.can_approve ? "أضف" : "أرسل الاقتراح"}</button>
              {f.id && <button type="button" className="btn" onClick={() => setF(EMPTY)}>إلغاء</button>}</div>
          </form>
        </section>
        <section className="card">
          <h2>ملف القاموس</h2>
          <span className="mu">ملف Markdown بأقسام «لا يُترجم» و«المصطلح المفضّل» (جدول) و«توجيهات الأسلوب»، أو CSV. يقرأ أيضًا ملفات القاموس بصيغة opencode.</span>
          <div className="tabs">
            <button className="btn sm" onClick={() => download("md")}>صدّر (Markdown)</button>
            <button className="btn sm" onClick={() => download("csv")}>صدّر (CSV)</button>
            <button className="btn sm" onClick={() => setImp(imp === null ? "" : null)}>استورد ملفًا</button>
          </div>
          {imp !== null && (
            <form onSubmit={(e) => { e.preventDefault(); act(async () => {
              const r = await api<{ added: number; skipped: number; errors: string[]; approved: boolean }>("/api/glossary/import", { method: "POST", body: { text: imp } });
              setImp(null);
              if (r.errors.length) throw new Error(`أُضيف ${r.added}، وتُخطّي ${r.skipped} مكررًا. أخطاء: ${r.errors.join("؛ ")}`);
            }, "استُورد الملف."); }} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              <input type="file" accept=".md,.csv,.txt" aria-label="ملف القاموس" onChange={async (e) => { const file = e.target.files?.[0]; if (file) setImp(await file.text()); }} />
              <textarea className="inp" rows={6} dir="auto" aria-label="نص ملف القاموس" value={imp} onChange={(e) => setImp(e.target.value)} placeholder="## لا يُترجم&#10;- `WhatsApp`" />
              <button className="btn sm pri" disabled={!imp.trim()}>استورد</button>
              {!d.can_approve && <span className="mu" style={{ fontSize: 12 }}>ما تستورده يصير اقتراحات تنتظر الاعتماد.</span>}
            </form>
          )}
          {d.can_approve && <button className="btn sm" onClick={async () => { const r = await api<{ suggestions: Form[] }>("/api/glossary/prefill"); setSugg(r.suggestions); }}>أسماء الجهات الرسمية من بيانات البرنامج</button>}
          {sugg !== null && (sugg.length
            ? <div className="msg" role="status">{sugg.length.toLocaleString("ar")} اسمًا بلغتين. <button className="btn sm pri" onClick={() => act(async () => {
                const text = ["kind,source_lang,target_lang,source_term,target_term,note", ...sugg.map((x) => [x.kind, x.source_lang, x.target_lang, x.source_term, x.target_term, x.note].map((v) => `"${(v ?? "").replace(/"/g, '""')}"`).join(","))].join("\n");
                await api("/api/glossary/import", { method: "POST", body: { text } }); setSugg(null);
              }, "أُضيفت أسماء الجهات.")}>أضفها</button></div>
            : <div className="mu" role="status">لا جهة في بيانات البرنامج لها اسم عربي وإنجليزي معًا بعد. أضف ما تحتاجه هنا يدويًا.</div>)}
        </section>
      </div>
    </div>
  );
}
