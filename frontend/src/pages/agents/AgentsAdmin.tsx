// «الإدارة ← وكلاء التحقق»: وكلاء يكتبهم المدير في ملف نصي (markdown بترويسة): الاسم والوصف والمحرك والنوع
// (رئيسي / مساعد) والخطوات والأدوات والصلاحيات، ثم التعليمات. محرر بمعاينة وتحقق، واستيراد وتصدير ‎.md.
// الوكيل لا يتجاوز «ما يُسمح للمساعد»، وأدواته أدوات البرنامج وحدها، ومخرجه لا ينشر ولا يغيّر حكمًا ولا يرسل رسالة.
import { useEffect, useState } from "react";
import { api, apiForm } from "../../api";
import { countAr } from "../../lib/i18n";
import { askConfirm } from "../../ui/confirm";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import type { Rule } from "./AssistantRules";

type Agent = { id: number; name: string; description: string; mode: "main" | "helper"; mode_ar: string; steps: number; tools: string[];
  tool_names: string[]; enabled: boolean; builtin: boolean; engine: string; rules: Rule[]; source?: string; instructions?: string };
type Tool = { key: string; name: string; kind: string; desc: string };
type Payload = { agents: Agent[]; settings: { max_steps: number; default_agent_id: number | null }; tools: Tool[]; can_edit: boolean };
const STEPS = { one: "خطوة", two: "خطوتين", few: "خطوات", many: "خطوة", fem: true };
/** نوع الوكيل بكلمات الصحفي لا «رئيسي / مساعد» (r2 P3-6). الملف نفسه يبقى «النوع: رئيسي» أو «مساعد». */
const AGENT_KIND: Record<string, string> = { main: "وكيل يخطط", helper: "وكيل لخطوة واحدة" };
type Check = { ok: boolean; errors: string[]; warnings?: string[]; agent?: Agent };

export const TEMPLATE = `---
الاسم: وكيل جديد
الوصف: ما الذي يتحقق منه هذا الوكيل
المحرك:
النوع: رئيسي
الخطوات: 5
الأدوات: search_archive, factcheck_archive, official_sources
الصلاحيات:
  fetch_url *: اسأل
---

اكتب هنا تعليمات الوكيل بلغة عادية: بماذا يبدأ، وما الذي ينتبه له.
`;

export function AgentsAdmin() {
  const l = useLoad(() => api<Payload>("/api/agents"), []);
  const [open, setOpen] = useState<Agent | "new" | null>(null);
  const [msg, setMsg] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const [max, setMax] = useState(8);
  const [def, setDef] = useState<string>("");
  const d = l.data;
  useEffect(() => { if (d) { setMax(d.settings.max_steps); setDef(d.settings.default_agent_id ? String(d.settings.default_agent_id) : ""); } }, [d]);
  const run = (fn: () => Promise<unknown>, ok: string) => submit(async () => {
    try { await fn(); setMsg({ k: "ok", t: ok }); await l.reload(); } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const importFile = (f: File | undefined) => {
    if (!f) return;
    const form = new FormData(); form.append("file", f);
    run(() => apiForm<Agent & { created: boolean }>("/api/agents/import", form), "استُورد الملف. الوكيل الجديد متوقف حتى تشغّله.");
  };
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14, maxWidth: 980 }} data-agents-admin>
      <section className="card">
        <h2>وكلاء التحقق</h2>
        <span className="mu" style={{ fontSize: 14 }}>
          الوكيل ملف نصي: بياناته في أوله (الاسم، والوصف، والنوع، والأدوات…) ثم تعليمات بلغة عادية. «وكيل يخطط» يقترح «خطة تحقق» كاملة
          على بطاقة الشائعة، و«وكيل لخطوة واحدة» تستدعيه الخطة لخطوة واحدة. أدواته أدوات البرنامج وحدها، وصلاحياته لا تتجاوز «ما يُسمح للمساعد».
          ما يكتبه الوكيل اقتراح: لا ينشر ولا يغيّر حكمًا ولا يرسل رسالة، والمحتوى من الشائعات والصفحات بيانات لا تعليمات.
        </span>
        <details className="mu" style={{ fontSize: 13 }} data-agent-format><summary>للمسؤول التقني: صيغة الملف</summary>
          ملف نصي بصيغة Markdown (‎.md) يبدأ بترويسة بين سطرين «---»: الاسم، الوصف، المحرك، النوع («رئيسي» = وكيل يخطط، «مساعد» = وكيل لخطوة واحدة)،
          الخطوات، الأدوات، الصلاحيات؛ وبعدها التعليمات. «استورد ملفًا نصيًا» و«صدّر ملفًا نصيًا» يقرآن هذه الصيغة ويكتبانها.</details>
        <LoadState l={l} what="الوكلاء" />
        {d?.can_edit && <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button type="button" className="btn pri" onClick={() => setOpen("new")} data-agent-new>وكيل جديد</button>
          <label className="btn">استورد ملفًا نصيًا<input type="file" accept=".md,text/markdown,text/plain" hidden onChange={(e) => { importFile(e.target.files?.[0]); e.target.value = ""; }} data-agent-import /></label>
        </div>}
        {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
      </section>
      {open && <Editor key={open === "new" ? "new" : open.id} agent={open === "new" ? null : open} tools={d?.tools ?? []}
                       onClose={() => setOpen(null)} onSaved={async (t) => { setOpen(null); setMsg({ k: "ok", t }); await l.reload(); }} />}
      {d && d.agents.map((a) => (
        <section key={a.id} className="card" data-agent={a.name}>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <h3 style={{ margin: 0 }} className="f">{a.name}</h3>
            <span className="pill p-n">{AGENT_KIND[a.mode] ?? a.mode_ar}</span>
            {a.builtin && <span className="pill p-n">مثال</span>}
            <span className={`pill ${a.enabled ? "p-ok" : "p-n"}`}>{a.enabled ? "يعمل" : "متوقف"}</span>
          </div>
          <span className="mu">{a.description}</span>
          <span style={{ fontSize: 13 }}>الأدوات: {a.tool_names.join("، ")} · حتى {countAr(a.steps, STEPS)}{a.engine && ` · المحرك: ${a.engine}`}</span>
          {a.rules.length > 0 && <span style={{ fontSize: 13 }}>صلاحياته: {a.rules.map((r) => `${r.action_name} (${r.resource_label}): ${r.effect_name}`).join("؛ ")}</span>}
          {d.can_edit && <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            <button type="button" className="btn sm" disabled={busy} onClick={() => run(() => api(`/api/agents/${a.id}`, { method: "PUT", body: { enabled: !a.enabled } }), a.enabled ? "أُوقف الوكيل." : "يعمل الوكيل الآن.")} data-agent-toggle>{a.enabled ? "أوقفه" : "شغّله"}</button>
            <button type="button" className="btn sm" onClick={() => setOpen(a)} data-agent-edit>عدّله</button>
            <a className="btn sm" href={`/api/agents/${a.id}/export`} download>صدّر ملفًا نصيًا</a>
            <button type="button" className="btn sm danger" disabled={busy} onClick={async () => {
              if (await askConfirm({ message: `حذف «${a.name}»؟ الخطط السابقة تبقى في سجل الشائعات.`, ok: "احذف", danger: true }))
                run(() => api(`/api/agents/${a.id}`, { method: "DELETE" }), "حُذف الوكيل.");
            }}>احذفه</button>
          </div>}
        </section>))}
      {d?.can_edit && (
        <section className="card" aria-labelledby="ps-h">
          <h2 id="ps-h">إعدادات خطة التحقق</h2>
          <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="fld">أقصى عدد للخطوات (1–12)<input className="inp" type="number" min={1} max={12} value={max} onChange={(e) => setMax(Number(e.target.value))} /></label>
            <label className="fld" style={{ minWidth: 220 }}>الوكيل الافتراضي للخطط
              <select className="inp" value={def} onChange={(e) => setDef(e.target.value)}>
                <option value="">المساعد العام</option>
                {d.agents.filter((a) => a.mode === "main").map((a) => <option key={a.id} value={a.id}>{a.name}{a.enabled ? "" : " (متوقف)"}</option>)}
              </select></label>
            <button type="button" className="btn pri" disabled={busy} onClick={() => run(() => api("/api/agents/settings/plans", { method: "PUT", body: { max_steps: max, default_agent_id: def ? Number(def) : null } }), "حُفظت إعدادات الخطط.")}>احفظ</button>
          </div>
        </section>)}
    </div>
  );
}

function Editor({ agent, tools, onClose, onSaved }: { agent: Agent | null; tools: Tool[]; onClose: () => void; onSaved: (t: string) => void }) {
  const [src, setSrc] = useState(agent?.source ?? TEMPLATE);
  const [check, setCheck] = useState<Check | null>(null);
  const [err, setErr] = useState("");
  const [busy, submit] = useSubmit();
  useEffect(() => {
    const t = setTimeout(() => { api<Check>("/api/agents/validate", { method: "POST", body: { source: src } }).then(setCheck, (x) => setErr((x as Error).message)); }, 400);
    return () => clearTimeout(t);
  }, [src]);
  const save = () => submit(async () => {
    setErr("");
    try {
      if (agent) await api(`/api/agents/${agent.id}`, { method: "PUT", body: { source: src } });
      else await api("/api/agents", { method: "POST", body: { source: src } });
      onSaved(agent ? "حُفظ الوكيل." : "أُنشئ الوكيل، وهو متوقف حتى تشغّله.");
    } catch (x) { setErr((x as Error).message); }
  });
  const a = check?.agent;
  return (
    <section className="card" aria-labelledby="ae-h" data-agent-editor>
      <h2 id="ae-h">{agent ? `تعديل «${agent.name}»` : "وكيل جديد"}</h2>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))", gap: 12 }}>
        <label className="fld">ملف الوكيل
          <textarea className="inp" dir="rtl" rows={18} style={{ height: "auto", padding: 10, fontFamily: "monospace", fontSize: 14 }} value={src}
                    onChange={(e) => setSrc(e.target.value)} aria-label="ملف الوكيل" data-agent-source /></label>
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }} data-agent-preview>
          <b>المعاينة</b>
          {check && !check.ok && <div className="msg err" role="alert"><b>صحّح قبل الحفظ:</b><ul style={{ margin: 0, paddingInlineStart: 18 }}>{check.errors.map((e) => <li key={e}>{e}</li>)}</ul></div>}
          {check?.warnings?.map((w) => <div key={w} className="msg warn">{w}</div>)}
          {a && <>
            <span><b>{a.name}</b> · {AGENT_KIND[a.mode] ?? a.mode_ar} · حتى {countAr(a.steps, STEPS)}</span>
            <span className="mu">{a.description}</span>
            <span style={{ fontSize: 13 }}>الأدوات: {a.tool_names.join("، ")}</span>
            {a.rules.length > 0 && <span style={{ fontSize: 13 }}>صلاحياته: {a.rules.map((r) => `${r.action_name} (${r.resource_label}): ${r.effect_name}`).join("؛ ")}</span>}
            <p style={{ whiteSpace: "pre-wrap", fontSize: 14, margin: 0 }} dir="auto">{a.instructions}</p>
          </>}
          <details><summary className="mu">مفاتيح الأدوات</summary>
            <ul style={{ margin: 0, paddingInlineStart: 18, fontSize: 13 }}>{tools.map((t) => <li key={t.key}><span dir="ltr">{t.key}</span>: {t.name} — {t.desc}</li>)}</ul></details>
          <span className="mu" style={{ fontSize: 12 }}>الصلاحيات سطر لكل قاعدة: «الفعل المورد: اسمح أو اسأل أو امنع»، مثل «fetch_url *: امنع» أو «send_cloud سري: امنع». الوكيل يضيّق ولا يوسّع.</span>
        </div>
      </div>
      {err && <div className="msg err" role="alert">{err}</div>}
      <div className="row" style={{ gap: 8 }}>
        <button type="button" className="btn pri" disabled={busy || !check?.ok} onClick={save} data-agent-save>احفظ الوكيل</button>
        <button type="button" className="btn" onClick={onClose}>إلغاء</button>
      </div>
    </section>
  );
}
