// ردود جاهزة للجمهور من حكم معتمد: نص واتساب ونص إكس (280 حرفًا)، من القالب الواحد للمخارج العامة في الخادم:
// الحقيقة أولًا، ثم ما يُتداول قصيرًا، ثم إشعار التصحيح واسم الجهة ورابط المقال. دون أرقام هواتف وأسماء أشخاص عاديين.
// لا يُنشر شيء من هنا: تنسخ، والنشر بيدك. البطاقة الصورة في «بطاقة النتيجة للنشر» فوق.
import { useEffect, useState } from "react";
import { api } from "../api";
import { OutHints, PrivacyGate, noteCopied, type PublicPrivacy } from "./PublicOut";
import { PublishPrompt } from "../pages/claims/DuplicatesPanels";

const REPLY_KINDS = ["whatsapp", "x"];

type R = { label: string; whatsapp: string; x: string; x_len: number; link: string; link_hint?: string; org_setup?: string;
  private_people: boolean; privacy?: PublicPrivacy };

export function ReplyTemplates({ cid, compact }: { cid: number; compact?: boolean }) {
  const [r, setR] = useState<R | null>(null);
  const [copied, setCopied] = useState("");
  const load = () => api<R>(`/api/claims/${cid}/replies`).then(setR).catch(() => setR(null));
  useEffect(() => { load(); }, [cid]);  // eslint-disable-line react-hooks/exhaustive-deps
  if (!r) return null;
  const blocked = !!r.privacy?.needs_review;
  const copy = async (k: string, t: string) => {
    try { await navigator.clipboard.writeText(t); setCopied(k); } catch { setCopied(`manual-${k}`); }
    noteCopied(cid, k === "wa" ? "whatsapp" : "x");
  };
  return (
    <section className="card" aria-labelledby={`rt-h-${cid}`} data-reply-templates>
      <h2 id={`rt-h-${cid}`}>ردود جاهزة للنشر</h2>
      <span className="mu">الحقيقة أولًا، ثم ما يُتداول باختصار. الأرقام والحسابات تُحذف دائمًا. راجعها قبل النشر؛ النشر بيدك.</span>
      {r.privacy && <PrivacyGate cid={cid} p={r.privacy} onChange={() => load()} />}
      <OutHints orgSetup={compact ? "" : r.org_setup} linkHint={r.link_hint} />
      <label className="fld">واتساب<textarea className="inp" rows={5} readOnly value={r.whatsapp} /></label>
      <button className="btn sm" disabled={blocked} onClick={() => copy("wa", r.whatsapp)}>انسخ نص واتساب</button>
      <label className="fld">إكس ({r.x_len} من 280 حرفًا)<textarea className="inp" rows={3} readOnly value={r.x} /></label>
      <button className="btn sm" disabled={blocked} onClick={() => copy("x", r.x)}>انسخ نص إكس</button>
      {blocked && <span className="mu" data-copy-blocked>النسخ بعد «راجعتُ الخصوصية».</span>}
      {copied && !copied.startsWith("manual") && <div className="msg ok" role="status">نُسخ.</div>}
      {copied.startsWith("manual") && <div className="msg warn" role="status">انسخ النص من المربع يدويًا.</div>}
      <PublishPrompt cid={cid} kinds={REPLY_KINDS} />
    </section>
  );
}
