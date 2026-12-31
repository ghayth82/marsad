// كل تقدير في البرنامج: نسبة باسمها الصادق («احتمال حسب النموذج»، «درجة التشابه»، «درجة الثقة») وسطور «لماذا؟».
// لا حكم مطلق: الكلمة تُكتب مع نسبتها، والقرار للصحفي.

export type Est = { kind: "model" | "similarity" | "confidence"; label: string; value: number; pct: number; band: string;
  why: string[]; note?: string; early?: boolean };

/** نص قصير للنسبة: «درجة الثقة في الاقتراح 72% (مرجّح)». */
export function estimateText(e: Est): string {
  return `${e.label} ${e.pct}% (${e.band})`;
}

export function Estimate({ e, open, compact }: { e?: Est | null; open?: boolean; compact?: boolean }) {
  if (!e) return null;
  const tone = e.value >= 0.6 ? "hi" : e.value >= 0.4 ? "mid" : "lo";
  return (
    <div className={`est est-${tone}${compact ? " est-c" : ""}`} data-estimate={e.kind} data-pct={e.pct}>
      <div className="est-head">
        <span className="est-l">{e.label}</span>
        <b className="est-v">{e.pct}%</b>
        <span className="est-b">{e.band}</span>
        {e.early && <span className="est-early" title={e.note}>تقدير أولي</span>}
      </div>
      <div className="est-bar" aria-hidden="true"><i style={{ width: `${e.pct}%` }} /></div>
      {e.why.length > 0 && (
        <details className="est-why" open={open}>
          <summary>لماذا {e.pct}%؟</summary>
          <ul>{e.why.map((w, i) => <li key={i}>{w}</li>)}</ul>
          {e.note && <p className="mu">{e.note}</p>}
        </details>
      )}
    </div>
  );
}

/** فحص لا يعطي نسبة عمدًا (خرائط النظر): يقول لماذا. */
export function NoEstimate({ why }: { why?: string }) {
  if (!why) return null;
  return <details className="est-why est-none"><summary>لماذا لا نسبة؟</summary><p>{why}</p></details>;
}
