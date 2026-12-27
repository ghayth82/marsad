// على بطاقة الشائعة (Q2، الجولة الرابعة): «تشبه #N» و«ادمج الشائعتين» و«فكّ الدمج» (E2)، والروايات الأخرى، وسجل النشر (r5 #9).
// الدمج لا يحذف شيئًا، والخلاف بين الحكمين يُعرض على المحرّر والقرار له، ولا يُختار حكم آليًا.
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api";
import { countAr, fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { useCan } from "../../session";
import { DateField } from "../../ui/DateField";

type Desc = { id: number; text: string; status_ar: string; owner: string; owner_role: string; verdict: string | null; verdict_status: string | null; link: string };
type Version = { text: string; links: string[]; source: string; at: string; from_claim?: number };
type Merge = { id: number; survivor_id: number; merged_id: number; at: string; by: string; undone_at: string | null; can_unmerge: boolean; until: string;
  moved: Record<string, number> };
export type EditorialView = { merged_into?: number | null; similar_to?: (Desc & { score?: number; how?: string }) | null; versions?: Version[];
  merges?: Merge[]; can_merge?: boolean; publications?: PubView };
type Opt = { verdict_id: number; claim_id: number; label: string; grade: string; status: string; status_ar: string; explanation: string; author: string };

/** الشائعة المدموجة تُفتح من الباقية: رابطها القديم يحوّل إليها مع سطر يقول ذلك. */
export function MergedRedirect({ c }: { c: { id: number } & EditorialView }) {
  const nav = useNavigate();
  useEffect(() => {
    if (c.merged_into) nav(`/claims/${c.merged_into}`, { replace: true, state: { notice: `دُمجت الشائعة #${c.id} في هذه؛ كل ما كان فيها انتقل إليها.` } });
  }, [c.merged_into, c.id, nav]);
  return null;
}

/** نافذة الدمج: ما سينتقل، وخلاف الحكمين إن وُجد (اختر الحكم الذي يبقى، أو اتركهما للمعتمد إن كانا مقترحين). */
export function MergeBox({ survivor, other, onDone, onClose }: { survivor: number; other: number; onDone: () => void; onClose: () => void }) {
  const [pv, setPv] = useState<{ survivor: Desc; merged: Desc; conflict: Opt[]; can_leave: boolean; moves: Record<string, number>; unmerge_days: number } | null>(null);
  const [keep, setKeep] = useState<number | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api<typeof pv>(`/api/claims/${survivor}/merge-preview?other_id=${other}`).then(setPv).catch((e) => setErr((e as Error).message));
  }, [survivor, other]);
  const go = async (leave = false) => {
    setBusy(true); setErr("");
    try {
      await api(`/api/claims/${survivor}/merge`, { method: "POST", body: { other_id: other, ...(keep ? { keep_verdict_id: keep } : {}), leave_pending: leave } });
      onDone();
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  if (!pv) return err ? <div className="msg err" role="alert">{err}</div> : <span className="mu">يُحضَّر الدمج…</span>;
  const conflict = pv.conflict.length > 0;
  return (
    <div className="card" data-merge-box style={{ borderColor: "var(--warn, #B45309)" }}>
      <h3>ادمج الشائعتين</h3>
      <span className="mu">تبقى #{pv.survivor.id} «{pv.survivor.text.slice(0, 90)}»، وتنتقل إليها #{pv.merged.id}: {countAr(pv.moves.evidence, { one: "دليل", two: "دليلان", few: "أدلة", many: "دليلًا", zero: "لا أدلة" })}،
        {" "}{countAr(pv.moves.verdicts, { one: "حكم", two: "حكمان", few: "أحكام", many: "حكمًا", zero: "لا أحكام" })}، ونصها رواية أخرى. لا يُحذف شيء، ورابط #{pv.merged.id} يحوّل إلى الباقية.
        {" "}يُفكّ الدمج خلال {countAr(pv.unmerge_days, { one: "يوم", two: "يومين", few: "أيام", many: "يومًا" })}.</span>
      {conflict && <div className="msg warn" role="alert" data-merge-conflict>
        <b>الحكمان مختلفان. القرار لك:</b>
        {pv.conflict.map((o) => (
          <label key={o.verdict_id} className="row" style={{ gap: 8 }}>
            <input type="radio" name="keep" checked={keep === o.verdict_id} onChange={() => setKeep(o.verdict_id)} />
            <span className="f">#{o.claim_id}: <b>{o.label} · {o.grade}</b> ({o.status_ar}{o.author ? ` — ${o.author}` : ""})<br /><span className="mu">{o.explanation}</span></span>
          </label>))}
        <span className="mu">ما لم تختره يصير «مستبدَلًا» ويبقى في السجل.</span>
      </div>}
      {err && <div className="msg err" role="alert">{err}</div>}
      <div className="smart-actions">
        <button type="button" className="btn pri" disabled={busy || (conflict && !keep)} onClick={() => go(false)} data-merge-go>
          {conflict ? "ادمج وأبقِ الحكم المختار" : "ادمج الشائعتين"}</button>
        {conflict && pv.can_leave && <button type="button" className="btn" disabled={busy} onClick={() => go(true)} data-merge-leave>ادمج واترك الحكمين للمعتمد</button>}
        <button type="button" className="btn" onClick={onClose}>تراجع</button>
      </div>
    </div>
  );
}

/** «تشبه #N» والروايات وسجل الدمج، في رأس البطاقة. */
export function DuplicatePanels({ c, onDone }: { c: { id: number } & EditorialView; onDone: () => void }) {
  const can = useCan();
  const nav = useNavigate();
  const [merging, setMerging] = useState<number | null>(null);
  const [otherId, setOtherId] = useState("");
  const [err, setErr] = useState("");
  const sim = c.similar_to;
  const editor = !!c.can_merge && can("verdicts.approve");
  const undo = async (m: Merge) => {
    setErr("");
    try { await api(`/api/claim-merges/${m.id}/undo`, { method: "POST" }); onDone(); } catch (e) { setErr((e as Error).message); }
  };
  const notSame = async () => { try { await api(`/api/claims/${c.id}/similar-to`, { method: "DELETE" }); onDone(); } catch (e) { setErr((e as Error).message); } };
  const live = (c.merges ?? []).filter((m) => !m.undone_at);
  return (
    <>
      <MergedRedirect c={c} />
      {sim && <div className="msg warn" role="status" data-similar-to>
        <b>تشبه الشائعة <Link to={sim.link}>#{sim.id}</Link></b> <span dir="auto">«{sim.text.slice(0, 140)}»</span>
        <span className="mu"> · {sim.status_ar}{sim.owner ? ` · ${sim.owner_role} ${sim.owner}` : ""}{sim.verdict ? ` · ${sim.verdict_status === "approved" ? "الحكم" : "حكم مقترح"}: ${sim.verdict}` : ""}
          {sim.how === "auto" ? " · علّمها البرنامج لتشابه النص" : ""}</span>
        {editor ? <div className="smart-actions">
          <button type="button" className="btn sm pri" onClick={() => setMerging(sim.id)} data-merge-open>ادمج الشائعتين</button>
          <button type="button" className="btn sm" onClick={notSame}>ليست الشائعة نفسها</button>
        </div> : <span className="mu"> يدمجهما المحرّر إن كانتا شائعة واحدة.</span>}
      </div>}
      {merging && <MergeBox survivor={merging} other={c.id} onClose={() => setMerging(null)}
        onDone={() => { const s = merging; setMerging(null); nav(`/claims/${s}`, { state: { notice: `دُمجت الشائعة #${c.id} في #${s}.` } }); }} />}
      {(c.versions?.length ?? 0) > 0 && <details className="card" data-versions>
        <summary><b>روايات أخرى ({c.versions!.length})</b> <span className="mu">الصيغ الأخرى للشائعة نفسها، بروابطها ومصادرها</span></summary>
        {c.versions!.map((v, i) => <div key={i} className="row"><span className="f" dir="auto">«{v.text}»<br />
          <span className="mu">{fmtDateTimeAr(v.at)}{v.source ? ` · ${v.source}` : ""}{v.links.map((u) => <> · <a key={u} href={u} target="_blank" rel="noreferrer noopener">الرابط</a></>)}</span></span></div>)}
      </details>}
      {live.map((m) => (
        <div key={m.id} className="msg" role="status" data-merge-row>
          {m.survivor_id === c.id ? <>دُمجت فيها الشائعة #{m.merged_id}</> : <>دُمجت هذه في #{m.survivor_id}</>} · {fmtDateAr(m.at)}{m.by ? ` · ${m.by}` : ""}
          {editor && m.can_unmerge && <> · <button type="button" className="btn sm" onClick={() => undo(m)} data-unmerge>فكّ الدمج</button>
            <span className="mu"> (حتى {fmtDateAr(m.until)})</span></>}
        </div>))}
      {editor && !sim && <details data-merge-any>
        <summary className="mu">ادمج شائعة أخرى في هذه</summary>
        <div className="smart-actions">
          <input className="inp" style={{ width: 140 }} inputMode="numeric" value={otherId} onChange={(e) => setOtherId(e.target.value.replace(/\D/g, ""))}
            placeholder="رقم الشائعة" aria-label="رقم الشائعة التي تُدمج في هذه" />
          <button type="button" className="btn sm" disabled={!otherId || otherId === String(c.id)} onClick={() => setMerging(-Number(otherId))}>راجع الدمج</button>
        </div>
      </details>}
      {merging !== null && merging < 0 && <MergeBox survivor={c.id} other={-merging} onClose={() => setMerging(null)} onDone={() => { setMerging(null); onDone(); }} />}
      {err && <div className="msg err" role="alert">{err}</div>}
    </>
  );
}

// ---------- سجل النشر ----------

type PubRow = { id: number; channel: string; channel_ar: string; url: string; note: string; at: string; by: string; verdict_id: number | null };
export type PubView = { rows: PubRow[]; channels: Record<string, string>; stale: (PubRow & { old_label: string })[]; stale_line?: string; first_at: string | null };

const nowLocal = () => { const d = new Date(); d.setSeconds(0, 0); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };
const datePart = (v: string) => v.slice(0, 10);
const timePart = (v: string) => v.slice(11, 16);

/** نموذج «سجّلتُ النشر»: القناة والرابط (اختياري لواتساب والتلفزيون والإذاعة) والوقت («الآن» مقترحًا). */
export function PublishForm({ cid, channel = "site", updateOf, onDone, compact }: { cid: number; channel?: string; updateOf?: number; onDone: (v: PubView) => void; compact?: boolean }) {
  const [f, setF] = useState({ channel, url: "", at: nowLocal(), note: "" });
  const [chs, setChs] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<PubView>(`/api/claims/${cid}/publications`).then((v) => setChs(v.channels)).catch(() => {}); }, [cid]);
  const save = async () => {
    setBusy(true); setErr("");
    try {
      const v = await api<PubView>(`/api/claims/${cid}/publications`, { method: "POST", body: {
        channel: f.channel, url: f.url.trim(), note: f.note, at: new Date(f.at).toISOString(), ...(updateOf ? { update_of: updateOf } : {}) } });
      onDone(v);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <div className="smart-actions" data-publish-form style={{ alignItems: "flex-end" }}>
      <label className="fld">القناة<select className="inp" value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })} aria-label="قناة النشر">
        {Object.entries(chs).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
      <label className="fld" style={{ flex: 1, minWidth: 180 }}>الرابط{f.channel === "site" ? "" : " (اختياري)"}
        <input className="inp" dir="ltr" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} placeholder="https://" aria-label="رابط ما نُشر" /></label>
      {!compact && <>
        <DateField label="يوم النشر" value={datePart(f.at)} onChange={(v) => setF({ ...f, at: `${v || datePart(nowLocal())}T${timePart(f.at)}` })} compact />
        <label className="fld">الساعة<input className="inp" type="time" dir="ltr" value={timePart(f.at)} style={{ width: 110 }}
          onChange={(e) => setF({ ...f, at: `${datePart(f.at)}T${e.target.value || "00:00"}` })} aria-label="ساعة النشر" /></label></>}
      <button type="button" className="btn sm pri" disabled={busy} onClick={save} data-publish-save>سجّلتُ النشر</button>
      {err && <div className="msg err" role="alert" style={{ flexBasis: "100%" }}>{err}</div>}
    </div>
  );
}

/** «سجل النشر» في تبويب «النشر»: أين ومتى خرج الحكم، وما يحتاج تحديثًا بعد التصحيح. */
export function PublicationLog({ cid, initial }: { cid: number; initial?: PubView }) {
  const can = useCan();
  const [v, setV] = useState<PubView | null>(initial ?? null);
  const [adding, setAdding] = useState<{ channel: string; updateOf?: number } | null>(null);
  useEffect(() => { if (!initial) api<PubView>(`/api/claims/${cid}/publications`).then(setV).catch(() => setV(null)); }, [cid, initial]);
  useEffect(() => {  // نسخ الرد أو تنزيل البطاقة في مكان آخر من البطاقة يحدّث السجل
    const on = () => api<PubView>(`/api/claims/${cid}/publications`).then(setV).catch(() => {});
    addEventListener("marsad:published", on);
    return () => removeEventListener("marsad:published", on);
  }, [cid]);
  if (!v) return null;
  const remove = async (id: number) => { try { setV(await api<PubView>(`/api/claims/${cid}/publications/${id}`, { method: "DELETE" })); } catch { /* يبقى السطر */ } };
  return (
    <section className="card" data-publication-log>
      <h2>سجل النشر</h2>
      <span className="mu">متى وأين نُشر الحكم. منه «زمن النشر» في الإحصاءات، وبعد التصحيح تعرف أين تحدّث.</span>
      {v.stale_line && <div className="msg warn" role="alert" data-stale-channels><b>{v.stale_line}</b>
        <div className="smart-actions">{v.stale.map((s) => <button key={s.id} type="button" className="btn sm" onClick={() => setAdding({ channel: s.channel, updateOf: s.id })}>
          سجّل تحديث {s.channel_ar}</button>)}</div></div>}
      {!v.rows.length && <span className="mu">لم يُسجَّل نشر بعد.</span>}
      {v.rows.map((r) => <div key={r.id} className="row"><span className="f"><b>{r.channel_ar}</b> · {fmtDateTimeAr(r.at)}{r.by ? ` · ${r.by}` : ""}
        {r.url && <> · <a href={r.url} target="_blank" rel="noreferrer noopener" dir="ltr">{r.url.replace(/^https?:\/\//, "").slice(0, 50)}</a></>}</span>
        {can("verdicts.approve") && <button type="button" className="btn sm" onClick={() => remove(r.id)} aria-label={`احذف سطر ${r.channel_ar}`}>احذف</button>}</div>)}
      {adding ? <PublishForm cid={cid} channel={adding.channel} updateOf={adding.updateOf} onDone={(x) => { setV(x); setAdding(null); }} />
        : <button type="button" className="btn sm" onClick={() => setAdding({ channel: "site" })} data-publish-add>+ سجّل نشرًا</button>}
    </section>
  );
}

const COPY_CHANNEL: Record<string, string> = { whatsapp: "whatsapp", x: "x", square: "other", story: "instagram", share: "other" };

/** بعد «انسخ نص واتساب» أو «نزّل البطاقة»: «هل نشرته؟» بالقناة والوقت «الآن» مقترحين، بضغطة. */
export function PublishPrompt({ cid, kinds }: { cid: number; kinds: string[] }) {
  const [what, setWhat] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent).detail as { cid: number; what: string };
      if (d.cid === cid && kinds.includes(d.what)) { setWhat(d.what); setDone(false); }
    };
    addEventListener("marsad:copied", on);
    return () => removeEventListener("marsad:copied", on);
  }, [cid, kinds]);
  if (!what) return null;
  if (done) return <div className="msg ok" role="status">سُجّل النشر. تراه في «النشر ← سجل النشر».</div>;
  return (
    <div className="msg" role="status" data-publish-prompt>
      <b>هل نشرته؟ سجّل النشر ليُحسب «زمن النشر» وتعرف أين تحدّثه إن صُحّح الحكم.</b>
      <PublishForm cid={cid} channel={COPY_CHANNEL[what] ?? "other"} compact onDone={() => { setDone(true); dispatchEvent(new Event("marsad:published")); }} />
      <button type="button" className="btn sm" onClick={() => setWhat(null)}>ليس الآن</button>
    </div>
  );
}
