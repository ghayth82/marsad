// بطاقة «يحتاج قرارك» في الرئيسية للمحرّر والمدير: أحكام تنتظر اعتماده، اقتراحات مختلفة على ادّعاء واحد،
// ومهام تجاوزت مهلتها. كل سطر رابط إلى مكانه. الخلاف يُعرض كما هو والقرار للصحفي.
// تُركَّب في Dashboard.tsx (ربطها هناك عند فريق الرئيسية).
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { countAr, fmtDateTimeAr } from "../lib/i18n";
import { useCan } from "../session";

type Row = { id: number; text: string; link: string; labels?: string[]; assignee?: string; priority_ar?: string; due_at?: string };
type D = { pending: Row[]; disagreements: Row[]; overdue: Row[]; orphaned?: Row[]; total: number };
const ITEM = { one: "أمر", two: "أمران", few: "أمور", many: "أمرًا" };

export function NeedsDecision() {
  const can = useCan();
  const [d, setD] = useState<D | null>(null);
  const allowed = can("verdicts.approve");
  useEffect(() => { if (allowed) api<D>("/api/workflow/decisions").then(setD).catch(() => setD(null)); }, [allowed]);
  if (!allowed || !d) return null;
  const sec = (title: string, rows: Row[], extra: (r: Row) => string) => !!rows.length && (
    <div>
      <h3 style={{ margin: "6px 0", fontSize: 15 }}>{title} <span className="mu">({rows.length})</span></h3>
      {rows.slice(0, 5).map((r) => (
        <div className="row" key={r.id}><span className="f"><Link to={r.link}>{r.text}</Link><br /><span className="mu">{extra(r)}</span></span></div>
      ))}
    </div>
  );
  return (
    <section className="card" aria-label="يحتاج قرارك">
      <h2>يحتاج قرارك</h2>
      {!d.total ? <span className="mu">لا شيء ينتظرك الآن.</span> : <span className="mu">{countAr(d.total, ITEM)} بانتظارك.</span>}
      {(d.pending.length + d.disagreements.length) > 0 && <Link className="btn sm pri" style={{ alignSelf: "flex-start" }} to="/claims/desk">افتح مكتب الاعتماد</Link>}
      {sec("اقتراحات مختلفة على شائعة واحدة", d.disagreements, (r) => `المقترح: ${(r.labels ?? []).join(" / ")} — اختر واحدًا`)}
      {sec("أحكام بانتظار اعتمادك", d.pending, (r) => `المقترح: ${(r.labels ?? []).join(" / ")}`)}
      {sec("مُسندة لحساب موقوف", d.orphaned ?? [], (r) => `${r.assignee || ""} موقوف — انقلها من «الإدارة ← المستخدمون» أو من لوحة سير العمل`)}
      {sec("تجاوزت مهلتها", d.overdue, (r) => `${r.assignee || "غير مُسند"} · ${r.priority_ar ?? ""} · المهلة ${r.due_at ? fmtDateTimeAr(r.due_at) : ""}`)}
    </section>
  );
}
