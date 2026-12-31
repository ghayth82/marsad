// «شوهدت من قبل»: الملف نفسه (أو صورة شبيهة جدًا، أو نص يشبهه) دليل في شائعة سجّلناها من قبل، برابطها وحكمها.
// الشبه البصري مؤشر يحتاج نظر الصحفي؛ التطابق التام يعني أنه الملف نفسه. القرار للصحفي.
import { Estimate, type Est } from "./Estimate";
import { Link } from "react-router-dom";

export type SeenMatch = { claim_id: number; text: string; verdict: string | null; verdict_status: string | null; exact: boolean;
  distance: number; link: string; banner: string; score?: number; by?: string; estimate?: Est | null };
// حكم من مرصد شريك (أرشيف الأحكام المشترك): ليس حكمًا لنا، برابط مقال الشريك
export type PartnerMatch = { kind: "partner"; partner_id: number; partner: string; text: string; verdict: string; url: string; banner: string; by?: string };

export function PartnerSeen({ matches }: { matches: PartnerMatch[] }) {
  if (!matches.length) return null;
  return (
    <div className="msg info" role="status" data-partner-seen>
      {matches.map((p) => (
        <div key={p.partner_id} style={{ marginBottom: 4 }}>
          <b>{p.banner}</b>
          <p style={{ margin: "2px 0" }} dir="auto">«{p.text}»{p.by === "meaning" ? " (قريب بالمعنى)" : ""}</p>
          {p.url && <a className="btn sm" href={p.url} target="_blank" rel="noreferrer noopener">مقال الشريك</a>}
        </div>
      ))}
    </div>
  );
}

export function SeenBefore({ matches: all, compact }: { matches?: (SeenMatch | PartnerMatch)[] | null; compact?: boolean }) {
  const partners = (all ?? []).filter((x): x is PartnerMatch => (x as PartnerMatch).kind === "partner");
  const matches = (all ?? []).filter((x): x is SeenMatch => (x as PartnerMatch).kind !== "partner");
  if (!matches.length) return partners.length && !compact ? <PartnerSeen matches={partners} /> : null;
  const [m, ...more] = matches;
  return (
    <>
    <div className="msg warn seen-before" role="status" data-seen-before>
      <b>شوهدت من قبل: {m.banner}</b>
      {!compact && <p style={{ margin: "4px 0" }} dir="auto">«{m.text}»</p>}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
        <Link className="btn sm pri" to={m.link}>افتح الشائعة #{m.claim_id}</Link>
        {more.map((x) => <Link key={x.claim_id} className="btn sm" to={x.link}>الشائعة #{x.claim_id}{x.verdict ? ` (${x.verdict})` : ""}</Link>)}
      </div>
      <Estimate e={m.estimate} compact />
      {!m.exact && <span className="mu" style={{ display: "block", marginTop: 4, fontSize: 12 }}>
        {m.score != null ? (m.by === "meaning" ? "قريب بالمعنى لا بالكلمات (ربما بلهجة أخرى): اقرأ الشائعة السابقة قبل أن تقرر." : "تشابه في النص لا تطابق: اقرأ الشائعة السابقة قبل أن تقرر.") : "شبه بصري لا تطابق تام: قارن الصورتين بعينك قبل أن تقرر."}</span>}
    </div>
    {!compact && <PartnerSeen matches={partners} />}
    </>
  );
}
