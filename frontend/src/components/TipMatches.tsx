// «يطابق حكمًا سابقًا»: البلاغ يشبه ادّعاءً له حكم معتمد. الرد الجاهز يُراجع ويُعدَّل، ولا يُرسل إلا بضغطة المحرّر.
// حكم المرصد الشريك يظهر للاستئناس فقط، ولا يُرسل باسمنا.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

type Match = { kind: "ours" | "partner"; claim_id?: number; partner?: string; verdict: string; text: string; score: number; by: string;
  banner: string; reply?: string; link?: string; url?: string };

export function TipMatches({ tipId, count, canReply, onSent }: { tipId: number; count: number; canReply: boolean; onSent: () => void }) {
  const [ms, setMs] = useState<Match[] | null>(null);
  const [text, setText] = useState<Record<number, string>>({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!count) return;
    api<{ matches: Match[] }>(`/api/tips/${tipId}/matches`).then((r) => {
      setMs(r.matches);
      setText(Object.fromEntries(r.matches.filter((m) => m.kind === "ours").map((m) => [m.claim_id!, m.reply ?? ""])));
    }).catch(() => setMs(null));
  }, [tipId, count]);
  if (!count || !ms?.length) return null;
  return (
    <div className="msg warn" role="status" data-tip-match style={{ marginTop: 6 }}>
      {ms.map((m, i) => m.kind === "ours" ? (
        <div key={i} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <b>{m.banner}</b>
          <span dir="auto">«{m.text}»</span>
          <label className="fld">الرد الجاهز (راجعه قبل الإرسال)
            <textarea className="inp" rows={5} value={text[m.claim_id!] ?? ""} onChange={(e) => setText({ ...text, [m.claim_id!]: e.target.value })} /></label>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            <button className="btn sm pri" disabled={busy || !canReply} onClick={async () => {
              setBusy(true); setErr("");
              try { await api(`/api/tips/${tipId}/reply-match`, { method: "POST", body: { claim_id: m.claim_id, text: text[m.claim_id!] } }); onSent(); }
              catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
            }}>أرسل الرد لصاحب البلاغ</button>
            <Link className="btn sm" to={m.link!}>افتح الشائعة #{m.claim_id}</Link>
            {!canReply && <span className="mu">لا يمكن الرد: مُحي معرّف المحادثة بعد 90 يومًا.</span>}
          </div>
        </div>
      ) : (
        <div key={i}><b>{m.banner}</b> <span dir="auto">«{m.text}»</span> {m.url && <a href={m.url} target="_blank" rel="noreferrer noopener">مقال الشريك</a>}</div>
      ))}
      {err && <div className="msg err" role="alert">{err}</div>}
    </div>
  );
}
