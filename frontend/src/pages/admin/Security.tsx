// «الأمان»: الموافقة الثانية على العمليات الحساسة، وطلبات تنتظر موافقتك، وموجز «من رأى ماذا»، وسلامة سجل العمليات.
import { useState } from "react";
import { api } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { useCan } from "../../session";

type Req = { id: number; action: string; action_ar: string; summary: string; reason: string; status: string; requested_by: string;
  requested_by_id: number | null; decided_by: string; created_at: string; decided_at: string | null };
type Digest = { days: number; total: number; by_person: { name: string; actions: Record<string, number> }[];
  rows: { at: string; who: string; action: string; target: string }[] };
type Sec = { second_approver: Record<string, boolean>; actions: Record<string, string>; pending: Req[]; recent: Req[]; digest: Digest;
  audit_head: { id?: number; hash?: string; at?: string }; me: number };
type Verify = { ok: boolean; checked: number; pending: number; message: string };

const ST: Record<string, string> = { pending: "ينتظر", approved: "وافق عليه شخص ثانٍ", rejected: "مرفوض", done: "نُفّذ" };

export function Security() {
  const can = useCan();
  const l = useLoad(() => api<Sec>("/api/admin/security"), []);
  const [busy, run] = useSubmit();
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [ver, setVer] = useState<Verify | null>(null);
  const d = l.data;
  if (!d) return <LoadState l={l} what="الأمان" />;
  const toggle = (k: string, v: boolean) => run(async () => {
    try {
      const r = await api<{ pending_approval?: boolean; message?: string }>("/api/admin/security/second-approver", { method: "PUT", body: { value: { [k]: v } } });
      setMsg(r.pending_approval ? { k: "warn", t: r.message ?? "ينتظر موافقة شخص ثانٍ." } : { k: "ok", t: "حُفظ." });
      l.reload();
    } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  const decide = (id: number, approve: boolean) => run(async () => {
    try { await api(`/api/admin/security/approvals/${id}`, { method: "POST", body: { approve } }); setMsg({ k: "ok", t: approve ? "وافقت. يعيد صاحب الطلب العملية فتُنفَّذ." : "رُفض الطلب." }); l.reload(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  });
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-security>
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
      <section className="card" aria-labelledby="pend-h">
        <h2 id="pend-h">طلبات تنتظر موافقة ثانية</h2>
        {!d.pending.length && <span className="mu">لا طلبات تنتظر.</span>}
        {d.pending.map((r) => (
          <div key={r.id} className="row" style={{ flexWrap: "wrap" }}>
            <span className="f"><b>{r.summary}</b><br /><span className="mu">طلبه {r.requested_by} · {fmtDateTimeAr(r.created_at)}{r.reason ? ` · السبب: ${r.reason}` : ""}</span></span>
            {r.requested_by_id === d.me ? <span className="mu">طلبك: ينتظر شخصًا ثانيًا</span> : <>
              <button className="btn sm pri" disabled={busy} onClick={() => decide(r.id, true)}>وافق</button>
              <button className="btn sm" disabled={busy} onClick={() => decide(r.id, false)}>ارفض</button></>}
          </div>
        ))}
      </section>
      <section className="card" aria-labelledby="two-h">
        <h2 id="two-h">الموافقة الثانية</h2>
        <span className="mu">كل عملية حساسة يصل تنبيه بها إلى بقية المدراء والمحرّرين. وإن فعّلت الموافقة الثانية لعملية، لا تُنفَّذ حتى يوافق عليها شخص ثانٍ، ثم يعيدها صاحبها خلال يوم. إطفاء الموافقة الثانية نفسه يحتاج موافقة ثانية.</span>
        {Object.entries(d.actions).map(([k, ar]) => (
          <label key={k} className="chk"><input type="checkbox" checked={!!d.second_approver[k]} disabled={busy || !can("system.manage")} onChange={(e) => toggle(k, e.target.checked)} />{ar} تحتاج موافقة شخص ثانٍ</label>
        ))}
      </section>
      <section className="card" aria-labelledby="dg-h">
        <h2 id="dg-h">من رأى ماذا (آخر 7 أيام)</h2>
        {!d.digest.total && <span className="mu">لا عمليات حساسة في الأيام السبعة الأخيرة.</span>}
        {d.digest.by_person.map((p) => (
          <div key={p.name} className="row"><span className="f"><b>{p.name}</b>: {Object.entries(p.actions).map(([a, n]) => `${a} (${n})`).join("، ")}</span></div>
        ))}
        {!!d.digest.rows.length && <details><summary>التفاصيل</summary>
          {d.digest.rows.map((r, i) => <div key={i} className="row" style={{ fontSize: 13 }}><span className="f">{fmtDateTimeAr(r.at)} · {r.who} · {r.action}</span></div>)}
        </details>}
      </section>
      <section className="card" aria-labelledby="au-h">
        <h2 id="au-h">سلامة سجل العمليات</h2>
        <span className="mu">كل سطر في السجل مختوم ببصمة تتسلسل مع ما قبله: من يعدّل سطرًا أو يحذفه من القاعدة مباشرة يكسر السلسلة. رأس السجل يُكتب في كل نسخة احتياطية.</span>
        {d.audit_head.hash && <span className="mu">رأس السجل: السطر {d.audit_head.id} · <bdi dir="ltr">{d.audit_head.hash.slice(0, 16)}…</bdi></span>}
        {can("system.manage") && <button className="btn sm" style={{ alignSelf: "flex-start" }} disabled={busy} onClick={() => run(async () => { setVer(await api<Verify>("/api/admin/security/audit-verify", { method: "POST" })); })}>تحقق من سلامة السجل</button>}
        {ver && <div className={`msg ${ver.ok ? "ok" : "err"}`} role="status">{ver.message}</div>}
      </section>
      {!!d.recent.length && <section className="card" aria-labelledby="rc-h">
        <h2 id="rc-h">آخر الطلبات</h2>
        {d.recent.map((r) => <div key={r.id} className="row"><span className="f">{r.summary} · <span className="mu">{r.requested_by}{r.decided_by ? ` ← ${r.decided_by}` : ""}</span></span><span className="pill p-n">{ST[r.status] ?? r.status}</span></div>)}
      </section>}
    </div>
  );
}
