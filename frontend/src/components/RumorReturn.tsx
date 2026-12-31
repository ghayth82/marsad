// «عودة شائعة»: ادّعاء أو نص يشبه ادّعاءً اعتُمد حكمه قبل أكثر من 30 يومًا. شريط تنبيه برابط التحقق السابق، والقرار للصحفي.
import { Estimate, type Est } from "./Estimate";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { countAr, fmtDateAr, W } from "../lib/i18n";
import { useCan } from "../session";

export type ReturnMatch = { claim_id: number; text: string; label: string; evidence_grade: string; explanation: string; approved_at: string;
  age_days: number; score: number; link: string; estimate?: Est | null };

/** نص الشريط: «يشبه ادّعاءً حُكم عليه قبل 45 يومًا (مفبرك)». */
export function returnTitle(m: ReturnMatch): string {
  return `يشبه شائعة حُكم عليها قبل ${countAr(m.age_days, W.day)} (${m.label})`;
}

export function RumorReturn({ claimId, text }: { claimId?: number; text?: string }) {
  const [matches, setMatches] = useState<ReturnMatch[]>([]);
  const [note, setNote] = useState("");
  const can = useCan();
  // الطلب لمن يملك صلاحية الادّعاءات فقط (لا طلبات مرفوضة في الخلفية لمتدرّب أو مدرّس)
  const allowed = ["monitor.view", "claims.create", "verdicts.propose", "verdicts.approve"].some((p) => can(p));
  useEffect(() => {
    setMatches([]);
    const t = (text ?? "").trim();
    if (!allowed || (claimId == null && t.length < 15)) return;
    let live = true;
    const run = () => api<{ matches: ReturnMatch[]; note: string }>("/api/campaigns/rumor-return", { method: "POST", body: claimId != null ? { claim_id: claimId } : { text: t.slice(0, 20000) } })
      .then((r) => { if (live) { setMatches(r.matches); setNote(r.note); } }).catch(() => {});
    const h = setTimeout(run, claimId != null ? 0 : 500);
    return () => { live = false; clearTimeout(h); };
  }, [claimId, text, allowed]);
  if (!matches.length) return null;
  const m = matches[0];
  return (
    <div className="msg warn rumor-return" role="status" data-rumor-return>
      <b>عودة شائعة؟ {returnTitle(m)}</b>
      <p style={{ margin: "4px 0" }}>«{m.text}»</p>
      <Estimate e={m.estimate} compact />
      <span className="mu">الحكم السابق: {m.label} · {m.evidence_grade} · اعتُمد {fmtDateAr(m.approved_at)}. {m.explanation && <>«{m.explanation.slice(0, 200)}»</>}</span>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 6 }}>
        <Link className="btn sm pri" to={m.link}>افتح التحقق السابق</Link>
        {matches.slice(1).map((x) => <Link key={x.claim_id} className="btn sm" to={x.link}>{returnTitle(x)}</Link>)}
      </div>
      <span className="mu" style={{ display: "block", marginTop: 4 }}>{note} القرار لك.</span>
    </div>
  );
}
