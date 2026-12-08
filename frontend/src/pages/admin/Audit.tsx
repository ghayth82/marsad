// سجل العمليات بلغة مفهومة: اسم العملية، من فعلها باسمه، على ماذا بكلمات، والتفاصيل قائمة مقروءة تُفتح عند الحاجة.
import { useEffect, useState } from "react";
import { api } from "../../api";
import { countAr, fmtDateTimeAr } from "../../lib/i18n";
import { DateField } from "../../ui/DateField";
import { useCan } from "../../session";

type Detail = { key: string; label: string; before: string | null; after: string | null };
export type AuditRow = { id: number; at: string; actor_id: number | null; actor: string; action: string; action_ar: string;
  target: string; details: Detail[]; ip: string };
type Meta = { actions: { key: string; label: string }[]; groups: { key: string; label: string }[]; people: { id: number; name: string }[] };

const OPS = { one: "عملية", two: "عمليتان", few: "عمليات", many: "عملية", fem: true };

/** سطر التفصيل: «الحكم: مضلل ← مفبرك»، أو القيمة وحدها حين لا قيمة سابقة. */
export function detailText(d: Detail): string {
  const b = d.before && d.before !== "—" ? d.before : null;
  const a = d.after && d.after !== "—" ? d.after : null;
  if (b && a && b !== a) return `${d.label}: ${b} ← ${a}`;
  if (a) return `${d.label}: ${a}`;
  if (b) return `${d.label}: كان ${b}`;
  return d.label;
}

export function Audit() {
  const can = useCan();
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [f, setF] = useState({ actor_id: "", action: "", start: "", end: "" });
  const [err, setErr] = useState("");
  const reversed = !!(f.start && f.end && f.start > f.end);
  const qs = () => new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  useEffect(() => { api<Meta>("/api/admin/audit/meta").then(setMeta).catch(() => setMeta(null)); }, []);
  useEffect(() => {
    if (reversed) return;
    setErr("");
    api<AuditRow[]>(`/api/admin/audit?${qs()}`).then(setRows).catch((e) => { setRows([]); setErr((e as Error).message); });
  }, [f.actor_id, f.action, f.start, f.end]);  // eslint-disable-line react-hooks/exhaustive-deps
  const any = Object.values(f).some(Boolean);
  return (
    <section className="card">
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <h2 style={{ margin: 0 }}>سجل العمليات</h2>
        {can("data.export") && (
          <span style={{ display: "flex", gap: 6 }}>
            <a className="btn sm" href={`/api/admin/audit/export?fmt=xlsx&${qs()}`} download>تصدير Excel</a>
            <a className="btn sm" href={`/api/admin/audit/export?fmt=print&${qs()}`} target="_blank" rel="noreferrer">طباعة</a>
          </span>
        )}
      </div>
      <span className="mu">كل عملية حساسة مسجّلة هنا ولا تُعدَّل ولا تُحذف: من فعلها، ومتى، وعلى ماذا، وما تغيّر.</span>
      <div className="audit-filters" style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
        <label className="fld" style={{ flex: "1 1 160px" }}>الشخص
          <select className="inp" value={f.actor_id} onChange={(e) => setF({ ...f, actor_id: e.target.value })}>
            <option value="">الجميع</option>
            {meta?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select></label>
        <label className="fld" style={{ flex: "1 1 200px" }}>نوع العملية
          <select className="inp" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })}>
            <option value="">كل العمليات</option>
            {meta && <optgroup label="مجموعات">{meta.groups.map((g) => <option key={g.key} value={g.key}>{g.label}</option>)}</optgroup>}
            {meta && <optgroup label="عملية محددة">{meta.actions.map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}</optgroup>}
          </select></label>
        <DateField label="من" value={f.start} onChange={(v) => setF({ ...f, start: v })} />
        <DateField label="إلى (يشمل اليوم كله)" value={f.end} onChange={(v) => setF({ ...f, end: v })} />
        {any && <button className="btn sm" onClick={() => setF({ actor_id: "", action: "", start: "", end: "" })}>امسح التصفية</button>}
      </div>
      {reversed && <div className="msg err" role="alert">تاريخ «إلى» قبل تاريخ «من». بدّل التاريخين لتظهر النتائج.</div>}
      {err && <div className="msg err" role="alert">{err}</div>}
      {rows && !reversed && <span className="mu" role="status">{countAr(rows.length, { ...OPS, zero: any ? "لا عمليات تطابق التصفية" : "لا عمليات بعد" })}{rows.length >= 200 ? " (الأحدث؛ ضيّق الفترة لترى أقدم)" : ""}</span>}
      <div className="tw">
        <table>
          <thead><tr><th>الوقت</th><th>العملية</th><th>من</th><th>على ماذا</th><th>التفاصيل</th></tr></thead>
          <tbody>
            {(reversed ? [] : rows ?? []).map((r) => (
              <tr key={r.id}>
                <td style={{ whiteSpace: "nowrap" }}>{fmtDateTimeAr(r.at)}</td>
                <td>{r.action_ar}</td>
                <td>{r.actor}</td>
                <td>{r.target || "—"}</td>
                <td>
                  {!r.details.length ? <span className="mu">—</span> : r.details.length === 1 ? <span>{detailText(r.details[0])}</span> : (
                    <details>
                      <summary style={{ cursor: "pointer" }}>{detailText(r.details[0])} <span className="mu">(الكل: {countAr(r.details.length, { one: "تفصيل", two: "تفصيلان", few: "تفاصيل", many: "تفصيلًا" })})</span></summary>
                      <ul style={{ margin: "4px 0", paddingInlineStart: 18 }}>{r.details.map((d) => <li key={d.key}>{detailText(d)}</li>)}</ul>
                    </details>
                  )}
                  {r.ip && <div className="mu" style={{ fontSize: 11 }}>من جهاز <span dir="ltr">{r.ip}</span></div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
