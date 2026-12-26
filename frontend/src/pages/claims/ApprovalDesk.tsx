// «مكتب الاعتماد»: كل حكم ينتظر المحرّر في صف واحد، ومعه ملخص الأدلة وتنبيهات «قبل النشر» والشرح.
// لوحة المفاتيح: ↓/↑ (أو J/K) للتنقل، A للاعتماد، R للرفض، Enter لفتح البطاقة. تُقرأ المفاتيح بموضعها (event.code)
// فتعمل والتخطيط العربي مفعّل (ش/ق/ت/ن). يعمل على الهاتف بالأزرار نفسها، ولا يظهر سطر المفاتيح على اللمس.
import { useEffect, useRef, useState } from "react";
import { PREPUBLISH_STATE, PrepublishPanel } from "../../components/Prepublish";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../../api";
import { agoAr, countAr, durationAr, fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { Forbidden } from "../../ui/Forbidden";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import { labelPill } from "./Rumors";
import { labelFull } from "./Standards";
import { approveHowwe, WillPublish } from "./WillPublish";
import "../../styles/claims-standards.css";
import "../../styles/card-ui.css";

type Prop = { id: number; label: string; sublabel: string; evidence_grade: string; explanation: string; author: string; self: boolean; created_at: string | null;
  no_new_evidence?: boolean; no_evidence?: boolean; blocked?: string };
type Row = {
  age_from?: string | null; reach?: { appearances: number; outlets: number; tips: number };
  previous?: { label: string; sublabel: string; evidence_grade: string; explanation: string; approved_at: string | null } | null;
  correction_reason?: string;
  id: number; text: string; speaker: string; priority: string; due_at: string | null; assignee: string; disagreement: boolean; proposals: Prop[];
  evidence: { count: number; grades: Record<string, number>; top: { title: string; note: string; grade: string; kind: string; url: string }[] };
  prepublish: { ready: boolean; outcome: string; hint_count: number; done: number; total: number; hints: string[] } | null;
};
const PRI: Record<string, string> = { urgent: "عاجل", high: "مهم", normal: "عادي" };

/** نقل التحديد بلوحة المفاتيح، دون الخروج عن حدود القائمة. `key` اسم المفتاح أو موضعه (KeyJ…). */
export function moveSel(cur: number, key: string, n: number): number {
  if (!n) return 0;
  if (key === "ArrowDown" || key === "j" || key === "KeyJ") return Math.min(n - 1, cur + 1);
  if (key === "ArrowUp" || key === "k" || key === "KeyK") return Math.max(0, cur - 1);
  return cur;
}

/** أمر المكتب من ضغطة مفتاح بموضعها لا بحرفها: A يعتمد ولو كان التخطيط العربي مفعّلًا (الحرف «ش»). */
export function deskKey(e: { code?: string; key: string }): "approve" | "reject" | "open" | "down" | "up" | null {
  const c = e.code || "";
  if (c === "KeyA" || e.key === "a" || e.key === "A") return "approve";
  if (c === "KeyR" || e.key === "r" || e.key === "R") return "reject";
  if (e.key === "Enter") return "open";
  if (e.key === "ArrowDown" || c === "KeyJ" || e.key === "j") return "down";
  if (e.key === "ArrowUp" || c === "KeyK" || e.key === "k") return "up";
  return null;
}

/** سطر المهلة والانتشار: «منذ 3 ساعات · 4 ظهورات في 3 مواقع · بلاغان من الجمهور · المهلة بعد 40 دقيقة». */
export function deskFacts(r: Pick<Row, "age_from" | "reach" | "due_at">, now = Date.now()): string[] {
  const out: string[] = [];
  if (r.age_from) out.push(agoAr(r.age_from, now));
  const rc = r.reach;
  // الصيغ مجرّدة: countAr يضيف «واحد» بنفسه (r2 P1-3)
  if (rc && rc.appearances) out.push(`${countAr(rc.appearances, { one: "ظهور", two: "ظهوران", few: "ظهورات", many: "ظهورًا" })}${rc.outlets ? ` في ${countAr(rc.outlets, { one: "موقع", two: "موقعين", few: "مواقع", many: "موقعًا" })}` : ""}`);
  if (rc && rc.tips) out.push(`${countAr(rc.tips, { one: "بلاغ", two: "بلاغان", few: "بلاغات", many: "بلاغًا" })} من الجمهور`);
  if (r.due_at) {
    const h = (new Date(r.due_at).getTime() - now) / 3600000;
    out.push(h >= 0 ? `المهلة بعد ${durationAr(h)}` : `تجاوز المهلة منذ ${durationAr(-h)}`);
  }
  return out;
}

export function ApprovalDesk() {
  const can = useCan();
  const [sort, setSort] = useState("sla");
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [openPP, setOpenPP] = useState<number | null>(null);
  const [withHow, setWithHow] = useState<Record<number, boolean>>({});
  const l = useLoad(() => api<{ rows: Row[]; count: number }>(`/api/claims/approval-desk?sort=${sort}`), [sort]);
  const [sel, setSel] = useState(0);
  const [rejecting, setRejecting] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [msg, setMsg] = useState<{ k: string; t: string; id?: number } | null>(null);
  const [busy, submit] = useSubmit();
  const nav = useNavigate();
  const refs = useRef<(HTMLElement | null)[]>([]);
  const rows = l.data?.rows ?? [];
  // أُكملت القائمة في اللوحة المفتوحة هنا: يُحدَّث الصف فيُتاح «اعتماد» دون مغادرة المكتب
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent).detail as { kind: string; id: number; ready: boolean };
      if (d.kind === "claim" && d.ready && rows.some((r) => r.id === d.id && r.prepublish && !r.prepublish.ready)) l.reload();
    };
    addEventListener(PREPUBLISH_STATE, on);
    return () => removeEventListener(PREPUBLISH_STATE, on);
  });
  const approve = (r: Row, p: Prop) => submit(async () => {
    setMsg(null);
    try {
      await api(`/api/claims/${r.id}/approve`, { method: "POST", body: { approve: true, verdict_id: p.id, resolve_others: true, note: (notes[p.id] ?? "").trim() } });
      const how = withHow[p.id] ? await approveHowwe(r.id, true) : null;
      setMsg({ k: how && !how.ok ? "warn" : "ok", t: `اعتُمد «${labelFull(p)}» على «${r.text.slice(0, 60)}».${how ? ` ${how.text}` : ""}` }); await l.reload();
    } catch (x) {
      const pp = x instanceof ApiError && (x.data as { prepublish_required?: boolean } | null)?.prepublish_required;
      if (pp) setOpenPP(r.id);
      setMsg({ k: "err", t: pp ? "قائمة «قبل النشر» لم تكتمل لهذه الشائعة. أكملها هنا أو تجاوزها بسبب." : (x as Error).message, id: r.id });
    }
  });
  // «راجعتُها كلها»: ضغطة واحدة تعلّم ما ينطبق من «قبل النشر» وتُكملها باسمك، فيُتاح «اعتماد» وA
  const reviewAll = (r: Row) => submit(async () => {
    setMsg(null);
    try { await api(`/api/prepublish/claim/${r.id}/review-all`, { method: "POST" }); await l.reload(); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message, id: r.id }); }
  });
  const reject = (r: Row, p: Prop) => submit(async () => {
    setMsg(null);
    try {
      await api(`/api/claims/${r.id}/approve`, { method: "POST", body: { approve: false, verdict_id: p.id, note: reason.trim() } });
      setRejecting(null); setReason(""); setMsg({ k: "ok", t: "رُفض الاقتراح وأُعيد إلى كاتبه مع سببك." }); await l.reload();
    } catch (x) { setMsg({ k: "err", t: (x as Error).message, id: r.id }); }
  });
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      if (e.ctrlKey || e.metaKey || e.altKey || !rows.length) return;
      const r = rows[Math.min(sel, rows.length - 1)];
      const k = deskKey(e);
      if (k === "down" || k === "up") {
        e.preventDefault();
        const n = moveSel(sel, k === "down" ? "ArrowDown" : "ArrowUp", rows.length);
        setSel(n); refs.current[n]?.scrollIntoView?.({ block: "nearest" }); refs.current[n]?.focus({ preventScroll: true });
      } else if (k === "approve" && r.proposals.length === 1 && r.prepublish?.ready !== false && !r.proposals[0].blocked && !r.proposals[0].no_new_evidence) { e.preventDefault(); approve(r, r.proposals[0]); }
      else if (k === "reject" && r.proposals.length === 1) { e.preventDefault(); setRejecting(`p${r.proposals[0].id}`); }
      else if (k === "open") nav(`/claims/${r.id}`);
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  });
  if (!can("verdicts.approve")) return <Forbidden />;
  if (!l.data) return <LoadState l={l} what="مكتب الاعتماد" />;
  return (
    <div className="desk-page" data-approval-desk>
      <section className="card">
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>مكتب الاعتماد</h2>
          <span className="pill p-n">{countAr(rows.length, { one: "حكم ينتظر", two: "حكمان ينتظران", few: "أحكام تنتظر", many: "حكمًا ينتظر", zero: "لا أحكام تنتظر" })}</span>
          <Link className="btn sm" to="/rumors">الشائعات</Link>
        </div>
        <label className="fld" style={{ maxWidth: 260 }}>الترتيب
          <select className="inp" value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="sla">المهلة أولًا ثم الأولوية</option>
            <option value="reach">الأوسع انتشارًا أولًا</option>
            <option value="oldest">الأقدم ظهورًا أولًا</option>
          </select></label>
        <span className="mu kbd-hint" data-kbd-hint>لوحة المفاتيح (تعمل بالتخطيط العربي أيضًا): ↓ ↑ للتنقل، A للاعتماد، R للرفض، Enter لفتح البطاقة.</span>
        {msg && !msg.id && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
      </section>
      {!rows.length && <section className="card empty"><span>لا أحكام تنتظر اعتمادك الآن.</span></section>}
      {rows.map((r, i) => (
        <article key={r.id} ref={(el) => { refs.current[i] = el; }} tabIndex={-1} className={`card desk-row${i === sel ? " sel" : ""}`}
          aria-label={`شائعة ${r.id}`} data-desk-row={r.id} onClick={() => setSel(i)}>
          <div className="desk-claim">
            <Link to={`/claims/${r.id}`} className="desk-title" dir="auto">«{r.text}»</Link>
            <span className="mu" style={{ fontSize: 13 }}>
              {[r.speaker && `القائل: ${r.speaker}`, PRI[r.priority] && `الأولوية: ${PRI[r.priority]}`, r.assignee && `المُسند إليه: ${r.assignee}`,
                r.due_at && `المهلة: ${fmtDateTimeAr(r.due_at)}`].filter(Boolean).join(" · ")}
            </span>
            {deskFacts(r).length > 0 && <span style={{ fontSize: 14 }} data-desk-facts>{deskFacts(r).join(" · ")}</span>}
          </div>
          <div className="desk-cols">
            <div className="desk-col" aria-label="الأدلة">
              <b>الأدلة ({r.evidence.count})</b>
              <span className="mu" style={{ fontSize: 13 }}>{Object.entries(r.evidence.grades).map(([g, n]) => `${g}: ${n}`).join(" · ") || "لا أدلة"}</span>
              {r.evidence.top.map((e, k) => (
                <span key={k} style={{ fontSize: 14 }} dir="auto">{e.grade && <span className={`pill ${e.grade === "قاطع" ? "p-ok" : e.grade === "مؤشر قوي" ? "p-warn" : "p-n"}`}>{e.grade}</span>} {e.title}{e.note ? ` — ${e.note}` : ""}</span>
              ))}
            </div>
            <div className="desk-col" aria-label="الاقتراح">
              {r.disagreement && <div className="msg warn" role="status"><b>الاقتراحات مختلفة — القرار لك.</b> اختر واحدًا؛ تصير البقية «مستبدَلة».</div>}
              {r.proposals.map((p) => (
                <div key={p.id} className="desk-prop" data-proposal={p.id}>
                  {r.previous && <div className="msg warn" role="note" data-desk-diff>
                    <b>تصحيح لحكم معتمد:</b> كان «{labelFull(r.previous)}» · {r.previous.evidence_grade}{r.previous.approved_at ? ` (${fmtDateTimeAr(r.previous.approved_at)})` : ""}
                    {" ← "}يصير «{labelFull(p)}» · {p.evidence_grade}{r.correction_reason ? <><br />السبب: {r.correction_reason}</> : null}</div>}
                  {p.no_new_evidence && <div className="msg warn" role="note">لم يُضف دليل منذ الحكم السابق. لاعتماد التصحيح دونه اكتب السبب.</div>}
                  {p.no_evidence && !p.no_new_evidence && <span className="mu" style={{ fontSize: 13 }}>لا دليل مرفقًا بهذه الشائعة.</span>}
                  <span><span className={`pill ${labelPill(p.label)}`}>{labelFull(p)}</span> · {p.evidence_grade}</span>
                  <span style={{ fontSize: 14 }} dir="auto">{p.explanation}</span>
                  <span className="mu" style={{ fontSize: 12 }}>صاحب الاقتراح: {p.author || "—"}{p.self ? " (أنت)" : ""}{p.created_at ? ` · ${fmtDateTimeAr(p.created_at)}` : ""}</span>
                  {p.self && !p.blocked && <span style={{ fontSize: 13 }}><span className="pill p-warn" data-self-approved title="اعتمادك له «اعتماد ذاتي»: يُكتب على الحكم وفي السجل والتصدير">اعتماد ذاتي</span>
                    <span className="mu"> يُكتب على الحكم وفي السجل والتصدير</span></span>}
                  {p.no_new_evidence && <input className="inp" value={notes[p.id] ?? ""} onChange={(e) => setNotes({ ...notes, [p.id]: e.target.value })}
                    placeholder="لماذا تعتمد التصحيح دون دليل جديد؟ (يُحفظ مع اسمك)" aria-label="سبب اعتماد التصحيح دون دليل جديد" />}
                  <WillPublish cid={r.id} vid={p.id} withHow={!!withHow[p.id]} setWithHow={(v) => setWithHow({ ...withHow, [p.id]: v })} />
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {p.blocked && <span className="mu" style={{ fontSize: 13 }} role="note">{p.blocked}</span>}
                    <button className="btn sm pri" disabled={busy || !!p.blocked || r.prepublish?.ready === false || (!!p.no_new_evidence && (notes[p.id] ?? "").trim().length < 5)} onClick={() => approve(r, p)}>{r.proposals.length > 1 ? "اعتمد هذا" : "اعتماد"}</button>
                    <button className="btn sm" disabled={busy} onClick={() => setRejecting(rejecting === `p${p.id}` ? null : `p${p.id}`)}>ارفض الاقتراح وأعده للكاتب</button>
                  </div>
                  {rejecting === `p${p.id}` && (
                    <form onSubmit={(e) => { e.preventDefault(); if (reason.trim().length >= 3) reject(r, p); }} style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      <input className="inp" autoFocus style={{ flex: "1 1 200px" }} value={reason} onChange={(e) => setReason(e.target.value)}
                        placeholder="سبب الرفض (يصل إلى كاتبه)" aria-label="سبب رفض الاقتراح" />
                      <button className="btn sm danger" disabled={busy || reason.trim().length < 3}>تأكيد الرفض</button>
                    </form>
                  )}
                </div>
              ))}
            </div>
            <div className="desk-col" aria-label="قبل النشر">
              <b>قبل النشر</b>
              {!r.prepublish ? <span className="mu">—</span> : <>
                <span>{r.prepublish.outcome === "completed" ? <span className="pill p-ok">أُكملت</span> : r.prepublish.outcome === "override" ? <span className="pill p-warn">تُجووزت بسبب</span>
                  : <span className="pill p-n">{r.prepublish.done} من {r.prepublish.total}</span>}</span>
                {r.prepublish.hints.map((h, k) => <span key={k} className="prepub-hint" role="note">⚠ {h}</span>)}
                {!r.prepublish.ready && (
                  <label className="chk review-all" data-review-all={r.id}>
                    <input type="checkbox" checked={false} disabled={busy} onChange={(e) => { if (e.target.checked) reviewAll(r); }} />
                    <span><b>راجعتُها كلها</b> <span className="mu" style={{ fontSize: 13 }}>تُعلَّم البنود باسمك وتكتمل القائمة</span></span></label>)}
                {!r.prepublish.ready && openPP !== r.id && <button type="button" className="btn sm" onClick={() => setOpenPP(r.id)}>افتح البنود واحدًا واحدًا</button>}
              </>}
              {openPP === r.id && <PrepublishPanel kind="claim" id={r.id} />}
            </div>
          </div>
          {msg && msg.id === r.id && <div className={`msg ${msg.k}`} role="alert">{msg.t}</div>}
        </article>
      ))}
    </div>
  );
}
