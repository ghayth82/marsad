// «قاموس المصطلحات» في الترجمة والعربيزي: تنبيه بما لم يحترمه المساعد (يُعرض ولا يُصحَّح وحده)، و«اقترح مصطلحًا».
import { useState } from "react";
import { api } from "../api";

export type GlossaryViolation = { kind: string; term: string; expected: string; why: string };

export function GlossaryNote({ items, text }: { items?: GlossaryViolation[]; text?: string }) {
  if (!items?.length || !text) return null;
  return (
    <div className="msg warn" role="status" data-glossary-violations={items.length}>
      <b>{text}</b>
      <ul style={{ margin: "4px 0", paddingInlineStart: 18, fontSize: 13 }}>
        {items.slice(0, 8).map((v, k) => (
          <li key={k}><span dir="auto">«{v.term}»</span>{v.kind === "prefer" ? <> ← المفضّل: <span dir="auto">«{v.expected}»</span></> : null} — {v.why}</li>
        ))}
      </ul>
      <span className="mu" style={{ fontSize: 12 }}>لم نصحّح شيئًا وحدنا. راجع النص وعدّله إن رأيت ذلك.</span>
    </div>
  );
}

const LANGS: [string, string][] = [["en", "الإنجليزية"], ["fr", "الفرنسية"], ["ar", "العربية"], ["arabizi", "العربيزي"], ["*", "أي لغة"]];

/** «اقترح مصطلحًا»: يصل إلى من يعتمد الأحكام ليعتمده، فيُرسل بعدها مع كل ترجمة تخصه. */
export function GlossaryPropose({ sourceLang = "en", targetLang = "ar" }: { sourceLang?: string; targetLang?: string }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ kind: "prefer", source_lang: sourceLang || "en", target_lang: targetLang || "ar", source_term: "", target_term: "" });
  const [msg, setMsg] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  if (!open) return (
    <span style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
      <button type="button" className="btn sm" onClick={() => { setOpen(true); setMsg(null); }} data-glossary-propose>اقترح مصطلحًا للقاموس</button>
      {msg && <span className={`msg ${msg.k === "ok" ? "ok" : "err"}`} role="status">{msg.t}</span>}
    </span>
  );
  const save = async () => {
    try {
      const r = await api<{ status: string }>("/api/glossary", { method: "POST", body: f });
      setMsg({ k: "ok", t: r.status === "approved" ? "أُضيف إلى القاموس واعتُمد." : "أُرسل الاقتراح؛ يُستعمل بعد أن يعتمده المحرّر." });
      setOpen(false); setF({ ...f, source_term: "", target_term: "" });
    } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  };
  return (
    <form className="desk-form" onSubmit={(e) => { e.preventDefault(); save(); }} data-glossary-form>
      <label className="fld">النوع
        <select className="inp" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          <option value="prefer">المصطلح المفضّل</option><option value="keep">لا يُترجم</option><option value="style">توجيه أسلوبي</option>
        </select></label>
      <span style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        <label className="fld">من<select className="inp" value={f.source_lang} onChange={(e) => setF({ ...f, source_lang: e.target.value })}>
          {LANGS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="fld">إلى<select className="inp" value={f.target_lang} onChange={(e) => setF({ ...f, target_lang: e.target.value })}>
          {LANGS.filter(([k]) => k !== "arabizi").map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      </span>
      {f.kind !== "style" && <label className="fld">{f.kind === "keep" ? "المصطلح الذي لا يُترجم" : "المصطلح في الأصل"}
        <input className="inp" dir="auto" value={f.source_term} maxLength={300} onChange={(e) => setF({ ...f, source_term: e.target.value })} /></label>}
      {f.kind !== "keep" && <label className="fld">{f.kind === "style" ? "التوجيه" : "المصطلح المفضّل"}
        <input className="inp" dir="auto" value={f.target_term} maxLength={300} onChange={(e) => setF({ ...f, target_term: e.target.value })} /></label>}
      <span style={{ display: "flex", gap: 6 }}>
        <button className="btn sm pri">أرسل الاقتراح</button>
        <button type="button" className="btn sm" onClick={() => setOpen(false)}>إلغاء</button>
      </span>
      {msg && <span className={`msg ${msg.k === "ok" ? "ok" : "err"}`} role="status">{msg.t}</span>}
    </form>
  );
}
