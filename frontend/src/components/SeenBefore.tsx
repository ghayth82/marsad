// «شوهدت من قبل»: الملف نفسه (أو صورة شبيهة جدًا، أو نص يشبهه) دليل في شائعة سجّلناها من قبل، برابطها وحكمها.
// الشبه البصري مؤشر يحتاج نظر الصحفي؛ التطابق التام يعني أنه الملف نفسه. القرار للصحفي.
import { Link } from "react-router-dom";

export type SeenMatch = { claim_id: number; text: string; verdict: string | null; verdict_status: string | null; exact: boolean;
  distance: number; link: string; banner: string; score?: number };

export function SeenBefore({ matches, compact }: { matches?: SeenMatch[] | null; compact?: boolean }) {
  if (!matches?.length) return null;
  const [m, ...more] = matches;
  return (
    <div className="msg warn seen-before" role="status" data-seen-before>
      <b>شوهدت من قبل: {m.banner}</b>
      {!compact && <p style={{ margin: "4px 0" }} dir="auto">«{m.text}»</p>}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
        <Link className="btn sm pri" to={m.link}>افتح الشائعة #{m.claim_id}</Link>
        {more.map((x) => <Link key={x.claim_id} className="btn sm" to={x.link}>الشائعة #{x.claim_id}{x.verdict ? ` (${x.verdict})` : ""}</Link>)}
      </div>
      {!m.exact && <span className="mu" style={{ display: "block", marginTop: 4, fontSize: 12 }}>
        {m.score != null ? "تشابه في النص لا تطابق: اقرأ الشائعة السابقة قبل أن تقرر." : "شبه بصري لا تطابق تام: قارن الصورتين بعينك قبل أن تقرر."}</span>}
    </div>
  );
}
