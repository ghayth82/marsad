// «الإدارة ← المساعد الذكي ← ما يُسمح له»: قواعد «اسمح / اسأل / امنع» لما يفعله المساعد ووكلاؤه أو يطلقونه.
// آخر قاعدة مطابقة هي التي تحكم. القاعدة المقفلة لا يغيّرها غير مدير البرنامج، ولا تسوّيها «دائمًا لهذا» من الصحفي.
import { useEffect, useState } from "react";
import { api } from "../../api";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";

export type Rule = { action: string; resource: string; effect: "allow" | "ask" | "deny"; locked?: boolean; note?: string;
  action_name?: string; resource_label?: string; effect_name?: string };
type ActionT = { key: string; name: string; resource: string; hint: string; resources: { key: string; label: string }[] };
type Payload = { actions: ActionT[]; effects: { key: string; label: string }[]; base: Rule[]; rules: Rule[]; can_edit: boolean; can_lock: boolean };

const EFFECT_PILL: Record<string, string> = { allow: "p-ok", ask: "p-warn", deny: "p-bad" };

export function AssistantRules() {
  const l = useLoad(() => api<Payload>("/api/assistant/rules"), []);
  const [rules, setRules] = useState<Rule[]>([]);
  const [msg, setMsg] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, submit] = useSubmit();
  const [test, setTest] = useState({ action: "fetch_url", resource: "" });
  const [res, setRes] = useState<string>("");
  useEffect(() => { if (l.data) setRules(l.data.rules); }, [l.data]);
  const d = l.data;
  const act = (k: string) => d?.actions.find((a) => a.key === k);
  const set = (i: number, r: Partial<Rule>) => setRules(rules.map((x, j) => (j === i ? { ...x, ...r } : x)));
  const save = () => submit(async () => {
    try { await api("/api/assistant/rules", { method: "PUT", body: { rules: rules.map(({ action, resource, effect, locked, note }) => ({ action, resource, effect, locked, note })) } });
      setMsg({ k: "ok", t: "حُفظت القواعد، وتسري فورًا على كل طلب." }); await l.reload(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const tryIt = () => submit(async () => {
    try { const r = await api<{ effect_name: string; locked: boolean; rule: Rule; by: string }>("/api/assistant/rules/test", { method: "POST", body: test });
      setRes(`«${r.effect_name}»${r.locked ? " (مقفلة)" : ""} — بقاعدة: ${r.rule.action_name} · ${r.rule.resource_label}${r.by === "base" ? " (أساسية)" : ""}`); }
    catch (x) { setRes((x as Error).message); }
  });
  const label = (r: Rule) => r.resource === "*" ? "الكل" : (act(r.action)?.resources.find((x) => x.key === r.resource)?.label ?? r.resource);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14, maxWidth: 900 }} data-assistant-rules>
      <section className="card">
        <h2>ما يُسمح للمساعد الذكي</h2>
        <span className="mu" style={{ fontSize: 14 }}>
          لكل ما يفعله المساعد أو وكلاء التحقق أو يطلقونه قاعدة: <b>اسمح</b> (دون سؤال)، أو <b>اسأل</b> (بطاقة طلب للصحفي: «مرة واحدة» أو «دائمًا لهذا» أو «ارفض»)،
          أو <b>امنع</b>. آخر قاعدة مطابقة هي التي تحكم، والوكيل لا يتجاوز هذه القواعد أبدًا. المساعد لا يضيف دليلًا دون ضغطة الصحفي مهما كانت القاعدة.
        </span>
        <LoadState l={l} what="القواعد" />
      </section>
      {d && <>
        <section className="card">
          <h2>القواعد الأساسية</h2>
          <span className="mu" style={{ fontSize: 13 }}>آمنة افتراضيًا، وتأتي قبل قواعدك فتغلبها قواعدك.</span>
          <table className="tbl" style={{ width: "100%" }}><thead><tr><th>الفعل</th><th>المورد</th><th>القاعدة</th></tr></thead>
            <tbody>{d.base.map((r, i) => <tr key={i}><td>{r.action_name}</td><td>{r.resource_label}</td><td><span className={`pill ${EFFECT_PILL[r.effect]}`}>{r.effect_name}</span></td></tr>)}</tbody></table>
        </section>
        <section className="card" aria-labelledby="ar-h">
          <h2 id="ar-h">قواعد المدير</h2>
          {!rules.length && <span className="mu">لا قواعد بعد: تعمل القواعد الأساسية وحدها.</span>}
          {rules.map((r, i) => {
            const a = act(r.action);
            const lockedNoEdit = !!r.locked && !d.can_lock;
            return (
              <div key={i} className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "flex-end" }} data-rule-row={i}>
                <label className="fld" style={{ minWidth: 200 }}>الفعل
                  <select className="inp" value={r.action} disabled={!d.can_edit || lockedNoEdit} onChange={(e) => set(i, { action: e.target.value, resource: "*" })}>
                    {d.actions.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}
                  </select></label>
                <ResourcePicker label={a?.resource ?? "المورد"} options={a?.resources ?? []} custom={r.action !== "send_cloud"}
                  value={r.resource} disabled={!d.can_edit || lockedNoEdit} onChange={(v) => set(i, { resource: v })} />
                <label className="fld">القاعدة
                  <select className="inp" value={r.effect} disabled={!d.can_edit || lockedNoEdit} onChange={(e) => set(i, { effect: e.target.value as Rule["effect"] })}>
                    {d.effects.filter((x) => !(r.action === "add_evidence" && x.key === "allow")).map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
                  </select></label>
                <label className="row" style={{ gap: 4 }} title="لا يغيّرها غير مدير البرنامج، ولا تسوّيها «دائمًا لهذا»">
                  <input type="checkbox" checked={!!r.locked} disabled={!d.can_lock} onChange={(e) => set(i, { locked: e.target.checked })} /> مقفلة («لا يغيّرها غير المدير»)</label>
                {d.can_edit && !lockedNoEdit && <>
                  <button type="button" className="btn sm" disabled={i === 0} onClick={() => { const n = [...rules]; [n[i - 1], n[i]] = [n[i], n[i - 1]]; setRules(n); }} aria-label="انقلها إلى أعلى">↑</button>
                  <button type="button" className="btn sm" onClick={() => setRules(rules.filter((_, j) => j !== i))}>احذفها</button></>}
                {a && <span className="mu" style={{ fontSize: 12, flexBasis: "100%" }}>{a.hint} {r.action !== "send_cloud" && `الآن: «${label(r)}».`}</span>}
              </div>);
          })}
          {d.can_edit && <div className="row" style={{ gap: 8 }}>
            <button type="button" className="btn" onClick={() => setRules([...rules, { action: "fetch_url", resource: "*", effect: "ask" }])} data-rule-add>أضف قاعدة</button>
            <button type="button" className="btn pri" disabled={busy} onClick={save} data-rule-save>احفظ القواعد</button>
          </div>}
          {!d.can_edit && <span className="mu">يعدّلها مدير المحركات.</span>}
          {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
          <span className="mu" style={{ fontSize: 12 }}>
            المورد «الكل»، أو مجموعة («المواقع الرسمية الموثّقة» و«المواقع المعروفة» و«الروابط المختصرة»)، أو «نطاق أو نمط آخر…» لموقع واحد أو نمط فيه * يكتبه المدير.
          </span>
        </section>
        <section className="card">
          <h2>جرّب</h2>
          <div className="row" style={{ gap: 6, flexWrap: "wrap", alignItems: "flex-end" }}>
            <label className="fld">الفعل<select className="inp" value={test.action} onChange={(e) => setTest({ ...test, action: e.target.value })}>
              {d.actions.map((x) => <option key={x.key} value={x.key}>{x.name}</option>)}</select></label>
            <label className="fld">المورد<input className="inp" dir="ltr" value={test.resource} onChange={(e) => setTest({ ...test, resource: e.target.value })}
                                                 placeholder={test.action === "send_cloud" ? "سري" : "example.com"} aria-label="المورد للتجربة" /></label>
            <button type="button" className="btn" disabled={busy} onClick={tryIt} data-rule-test>ماذا يحدث؟</button>
          </div>
          {res && <span data-rule-test-result>{res}</span>}
        </section>
      </>}
    </div>
  );
}

const CUSTOM = "__custom__";

/** المورد بأسماء عربية: «الكل» والمجموعات، و«نطاق أو نمط آخر…» يفتح خانة نمط للمتقدمين (r6 #19). */
export function ResourcePicker({ label, options, value, custom, disabled, onChange }: {
  label: string; options: { key: string; label: string }[]; value: string; custom: boolean; disabled: boolean; onChange: (v: string) => void;
}) {
  const known = value === "*" || options.some((o) => o.key === value);
  const [open, setOpen] = useState(!known);
  const typing = custom && (open || !known);
  return (
    <label className="fld" style={{ minWidth: 180 }}>{label}
      <select className="inp" value={typing ? CUSTOM : value} disabled={disabled} aria-label={label}
        onChange={(e) => { const v = e.target.value; if (v === CUSTOM) { setOpen(true); if (known) onChange(""); } else { setOpen(false); onChange(v); } }}>
        <option value="*">الكل</option>
        {options.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
        {custom && <option value={CUSTOM}>نطاق أو نمط آخر…</option>}
      </select>
      {typing && <input className="inp" dir="ltr" value={value} disabled={disabled} placeholder="news.example.org أو *.gov.jo" aria-label="النطاق أو النمط"
        onChange={(e) => onChange(e.target.value)} />}
    </label>
  );
}
