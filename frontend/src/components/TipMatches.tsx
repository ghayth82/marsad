// «يطابق حكمًا سابقًا»: البلاغ يشبه ادّعاءً له حكم معتمد. الرد الجاهز يُراجع ويُعدَّل، ولا يُرسل إلا بضغطة المحرّر.
// حكم المرصد الشريك يظهر للاستئناس فقط، ولا يُرسل باسمنا.
import { Estimate, type Est } from "./Estimate";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";

type Match = { kind: "ours" | "partner"; claim_id?: number; partner?: string; verdict: string; text: string; score: number; by: string;
  banner: string; reply?: string; link?: string; url?: string; age_text?: string; diffs?: string[]; needs_confirm?: boolean; confirm_text?: string; estimate?: Est | null };

export function TipMatches({ tipId, count, canReply, onSent }: { tipId: number; count: number; canReply: boolean; onSent: () => void }) {
  const [ms, setMs] = useState<Match[] | null>(null);
  const [text, setText] = useState<Record<number, string>>({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState<Record<number, boolean>>({});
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
          <Estimate e={m.estimate} compact />
          {m.needs_confirm && <div className="msg err" data-stale>
            <b>{m.age_text}</b>{m.diffs?.length ? " — وفي البلاغ وقائع مختلفة:" : "."}
            {m.diffs?.map((x) => <div key={x}>{x}</div>)}
            <span className="mu">قد يكون حدثًا جديدًا صيغ ليشبه حكمًا قديمًا. تحقّق قبل أن ترد باسم المؤسسة.</span>
            <label className="chk"><input type="checkbox" checked={!!ok[m.claim_id!]} onChange={(e) => setOk({ ...ok, [m.claim_id!]: e.target.checked })} />{m.confirm_text}</label>
          </div>}
          <label className="fld">الرد الجاهز (راجعه قبل الإرسال)
            <textarea className="inp" rows={5} value={text[m.claim_id!] ?? ""} onChange={(e) => setText({ ...text, [m.claim_id!]: e.target.value })} /></label>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            <button className="btn sm pri" disabled={busy || !canReply || (!!m.needs_confirm && !ok[m.claim_id!])} onClick={async () => {
              setBusy(true); setErr("");
              try { await api(`/api/tips/${tipId}/reply-match`, { method: "POST", body: { claim_id: m.claim_id, text: text[m.claim_id!], confirmed: !!ok[m.claim_id!] } }); onSent(); }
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
