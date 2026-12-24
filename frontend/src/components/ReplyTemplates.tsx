// ردود جاهزة للجمهور من حكم معتمد: نص واتساب، ونص إكس (280 حرفًا)، وبطاقة صورة بأحد الأنماط الثلاثة.
// دون تقييمات ودون أسماء أشخاص عاديين. لا يُنشر شيء من هنا: تنسخ أو تنزّل، والنشر بيدك.
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { draw, type CardData } from "../pages/claims/ClaimTools";

type R = { label: string; whatsapp: string; x: string; x_len: number; link: string; private_people: boolean };
const STYLES = [{ k: "c", ar: "التحقيق" }, { k: "b", ar: "التحريري" }, { k: "a", ar: "الليلي" }] as const;

export function ReplyTemplates({ cid, compact }: { cid: number; compact?: boolean }) {
  const [r, setR] = useState<R | null>(null);
  const [card, setCard] = useState<CardData | null>(null);
  const [style, setStyle] = useState<"a" | "b" | "c">("c");
  const [copied, setCopied] = useState("");
  const cv = useRef<HTMLCanvasElement>(null);
  const probe = useRef<HTMLDivElement>(null);
  useEffect(() => {
    api<R>(`/api/claims/${cid}/replies`).then(setR).catch(() => setR(null));
    api<CardData>(`/api/claims/${cid}/card`).then(setCard).catch(() => setCard(null));
  }, [cid]);
  useEffect(() => {
    if (!card || !cv.current || !probe.current) return;
    const c = cv.current, el = probe.current;
    document.fonts.ready.then(() => draw(c, card, r?.link ?? "", false, el));
  }, [card, style, r]);
  if (!r) return null;
  const copy = async (k: string, t: string) => { try { await navigator.clipboard.writeText(t); setCopied(k); } catch { setCopied(`manual-${k}`); } };
  return (
    <section className="card" aria-labelledby={`rt-h-${cid}`} data-reply-templates>
      <h2 id={`rt-h-${cid}`}>ردود جاهزة للنشر</h2>
      <span className="mu">من الحكم المعتمد. راجعها قبل النشر؛ النشر بيدك.{r.private_people ? " الشائعة تذكر أشخاصًا عاديين، فلا يظهر نصها." : ""}</span>
      <label className="fld">واتساب<textarea className="inp" rows={4} readOnly value={r.whatsapp} /></label>
      <button className="btn sm" onClick={() => copy("wa", r.whatsapp)}>انسخ نص واتساب</button>
      <label className="fld">إكس ({r.x_len} من 280 حرفًا)<textarea className="inp" rows={3} readOnly value={r.x} /></label>
      <button className="btn sm" onClick={() => copy("x", r.x)}>انسخ نص إكس</button>
      {copied && !copied.startsWith("manual") && <div className="msg ok" role="status">نُسخ.</div>}
      {copied.startsWith("manual") && <div className="msg warn" role="status">انسخ النص من المربع يدويًا.</div>}
      {!compact && card && <>
        <div className="seg" role="group" aria-label="نمط البطاقة">
          {STYLES.map((s) => <button key={s.k} className={style === s.k ? "on" : ""} aria-pressed={style === s.k} onClick={() => setStyle(s.k)}>{s.ar}</button>)}
        </div>
        <div ref={probe} className="app" data-pattern={style} data-dark={style === "a" ? "1" : "0"} aria-hidden="true" style={{ display: "none" }} />
        <canvas ref={cv} role="img" aria-label={`بطاقة ${r.label}`} style={{ width: "100%", maxWidth: 320, border: "1px solid var(--bd)", borderRadius: 8, alignSelf: "center" }} />
        <button className="btn sm" onClick={() => { const a = document.createElement("a"); a.download = card.files?.square ?? `بطاقة نتيجة - ادعاء ${cid}.png`; a.href = cv.current!.toDataURL("image/png"); a.click(); }}>نزّل البطاقة</button>
      </>}
    </section>
  );
}
