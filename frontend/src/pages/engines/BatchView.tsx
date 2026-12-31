import { useEffect, useState } from "react";
import { api } from "../../api";
import { useCan } from "../../session";
import { fmtDateTimeAr } from "../../lib/i18n";
import type { Batch, EngineT, Item, Output, Run } from "./types";
import { moneyAr, pct, taskName } from "./types";
import { VERDICT_LABELS, isFalseLabel } from "../../lib/verdicts";
import { Estimate } from "../../components/Estimate";

const LABELS = VERDICT_LABELS;
const EVIDENCE = ["قاطع", "مؤشر قوي", "لا يكفي"];
const pillFor = (label?: string) =>
  label === "صحيح" ? "p-ok" : isFalseLabel(label) ? "p-bad" : label === "صحيح جزئيًا" ? "p-warn" : "p-n";
const STATUS: Record<Run["status"], string> = {
  ok: "", error: "لم يُجب هذه المرة. حاول ثانية بعد قليل.",
  invalid: "أجاب بصيغة غير مفهومة، فلم نعتمد جوابه.", limit: "توقف لأنه بلغ حد الإنفاق الشهري.",
};

/** الجواب بكلمات بسيطة: يُستعمل في «جرّب الآن» وفي رأس صفحة النتيجة. الخلاف بين المحركات يظهر دائمًا. */
export function PlainAnswer({ batch }: { batch: Batch }) {
  const ok = batch.runs.filter((r) => r.status === "ok" && r.output);
  const merged = batch.merges.find((m) => m.status === "ok" && m.output)?.output?.final;
  const cmp = batch.comparison;
  const failed = batch.runs.filter((r) => r.status !== "ok");
  if (!ok.length) return <div className="msg err">لم يصل جواب. {failed[0] ? STATUS[failed[0].status] : ""}</div>;
  const out = merged ?? ok[0].output!;
  const split = batch.task === "classify_verdict" && cmp.votes && Object.keys(cmp.votes).length > 1;
  return (
    <div className="as-answer" role="status">
      {batch.task === "classify_verdict" ? (
        <>
          <div className="as-verdict">
            <span>{ok.length > 1 ? "رأي أغلب المحركات:" : "رأي المساعد:"}</span>
            <span className={`pill ${pillFor(cmp.suggested ?? out.label)}`}>{batch.confidence ? `${batch.confidence.band} أنه ` : ""}{cmp.suggested ?? out.label}</span>
            {out.evidence && <span className="mu">قوة الدليل: {out.evidence}</span>}
          </div>
          <Estimate e={batch.confidence} open />
          {out.reasoning && <p><b>لماذا؟</b> {out.reasoning}</p>}
        </>
      ) : batch.task === "summarize" ? <p>{out.summary}</p>
        : <p>وجد المساعد {out.claims?.length ?? 0} من الشائعات. راجعها أدناه واقبل ما تراه صحيحًا.</p>}
      {split && (
        <div className="msg warn as-split">
          <b>المحركات لم تتفق.</b> {Object.entries(cmp.votes!).map(([k, v]) => `${k}: ${v}`).join(" · ")}. راجع جواب كل محرك أدناه؛ القرار لك.
        </div>
      )}
      <span className="mu">هذا اقتراح للاستئناس. لا يُعتمد شيء حتى تقرر أنت.</span>
    </div>
  );
}

function OutputView({ task, out }: { task: string; out: Output }) {
  if (task === "classify_verdict")
    return (
      <>
        <div className="tabs"><span className={`pill ${pillFor(out.label)}`}>{out.label}</span><span className="pill p-n">الدليل: {out.evidence}</span></div>
        <span style={{ fontSize: 13, lineHeight: 1.8 }}>{out.reasoning}</span>
        {!!out.items?.length && <ul style={{ margin: 0, paddingInlineStart: 18, fontSize: 12.5 }}>{out.items.map((i, k) => <li key={k}>{i.type}: {i.value}</li>)}</ul>}
      </>
    );
  if (task === "extract_claims")
    return <ol style={{ margin: 0, paddingInlineStart: 18, fontSize: 13, lineHeight: 1.8 }}>{out.claims?.map((c, k) => <li key={k}>{c.text}{c.speaker && <span className="mu"> — {c.speaker}</span>}</li>)}</ol>;
  return (
    <>
      <span style={{ fontSize: 13, lineHeight: 1.8 }}>{out.summary}</span>
      {!!out.points?.length && <ul style={{ margin: 0, paddingInlineStart: 18, fontSize: 12.5 }}>{out.points.map((p, k) => <li key={k}>{p}</li>)}</ul>}
    </>
  );
}

export function BatchView({ id, engines }: { id: number; engines: EngineT[] }) {
  const manage = useCan()("engines.manage");
  const [b, setB] = useState<Batch | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const x = await api<Batch>(`/api/engines/batches/${id}`);
        if (stop) return;
        setB(x);
        if (x.status !== "done") setTimeout(tick, 1500);
      } catch (e) { setErr((e as Error).message); }
    };
    tick();
    return () => { stop = true; };
  }, [id]);

  if (err) return <div className="msg err">{err}</div>;
  if (!b) return null;
  const cmp = b.comparison;
  const running = b.status !== "done";

  return (
    <div className="cols">
      <div className="grow">
        <section className="card">
          <h2>{taskName(b.task)} <span className="mu">· {b.mode === "multi" ? "مقارنة عدة محركات" : "المساعد"} · {fmtDateTimeAr(b.created_at)}
            {manage && b.total_cost_usd != null && <> · الكلفة: {moneyAr(b.total_cost_usd)}</>}</span></h2>
          {b.input.claim && <div><span className="mu">الشائعة</span><br /><b>«{b.input.claim}»</b></div>}
          {b.input.text && <details><summary className="mu">النص الذي قرأه المساعد</summary><p style={{ whiteSpace: "pre-wrap", fontSize: 13 }}>{b.input.text}</p></details>}
          {running && <div className="msg warn" role="status">المساعد يقرأ ويفكر… قد يأخذ دقيقة على الجهاز.
            {(b.waiting ?? []).map((w) => <div key={w.engine} data-waiting={w.engine}><b>{w.engine}:</b> {w.text}</div>)}</div>}
          {!running && <PlainAnswer batch={b} />}
          {!running && cmp.votes && b.runs.length > 1 && (
            <div className="tabs" aria-label="الاتفاق">
              {Object.entries(cmp.votes).map(([k, v]) => <span key={k} className={`pill ${pillFor(k)}`}>{k}: {v}</span>)}
              <span className="pill p-n">الاتفاق {pct(cmp.agreement)}</span>
              {cmp.disagreement === "none" && <span className="pill p-ok">اتفاق في الحكم</span>}
              {/* أي حكم مختلف خلاف في الحكم نفسه، لا «بسيط»: يُعرض على الصحفي ويقرّر */}
              {cmp.disagreement === "minor" && <span className="pill p-warn">خلاف في الحكم (الأغلبية لحكم واحد)</span>}
              {cmp.disagreement === "major" && <span className="pill p-bad">خلاف في الحكم (لا أغلبية)</span>}
            </div>
          )}
        </section>

        <h2 style={{ margin: "4px 0 0", fontSize: 15 }}>{b.runs.length > 1 ? "جواب كل محرك جنبًا إلى جنب" : "جواب المساعد كاملًا"}</h2>
        <div className="g4">
          {b.runs.map((r) => (
            <section key={r.id} className="card">
              <h3>{r.engine}</h3>
              {r.status === "ok" && r.output ? <OutputView task={b.task} out={r.output} />
                : <div className="msg err">{STATUS[r.status]}{r.error && <details><summary>تفاصيل</summary>{r.error}</details>}</div>}
              {!!r.glossary_text && <div className="msg warn" style={{ fontSize: 12.5 }} data-glossary-violations={r.glossary?.length}>{r.glossary_text}: {r.glossary?.slice(0, 4).map((v) => `«${v.term}»`).join("، ")}</div>}
              <span className="mu" style={{ fontSize: 12 }}>أجاب في {(r.duration_ms / 1000).toFixed(1)} ثانية{r.retries_text ? <span data-retries={r.attempts}> · {r.retries_text}</span> : null}{manage && r.cost_usd != null ? ` · ${moneyAr(r.cost_usd)}` : ""}</span>
              {manage && <details className="mu tech" style={{ fontSize: 11 }}><summary>تفاصيل تقنية</summary><span dir="ltr">{r.model_version || r.model} · {r.prompt} · {r.input_tokens}+{r.output_tokens}</span></details>}
            </section>
          ))}
          {b.merges.map((m) => (
            <section key={`m${m.id}`} className="card" style={{ borderColor: "var(--ac)" }}>
              <h3>مسودة الدمج <span className="mu">· جواب واحد يجمع الأجوبة، اقترحه {m.engine}</span></h3>
              {m.status === "ok" && m.output ? (
                <>
                  <OutputView task={b.task} out={m.output.final} />
                  {!!m.output.attribution.length && <div className="mu" style={{ fontSize: 12 }}>
                    {m.output.attribution.map((a, k) => <div key={k}>• {a.point} <span className="pill p-ac">{a.engines.join("، ")}</span></div>)}
                  </div>}
                </>
              ) : <div className="msg err">لم يكتمل الدمج. أجوبة المحركات أعلاه كاملة.<details><summary>تفاصيل</summary>{m.error}</details></div>}
            </section>
          ))}
        </div>

        {b.merges.some((m) => m.output?.disagreements.length) && (
          <section className="card">
            <h2>أين اختلفت المحركات</h2>
            {b.merges.flatMap((m) => (m.output?.disagreements ?? []).map((d, k) => (
              <div className="row" key={`${m.id}-${k}`}>
                <span className="f"><b>{d.topic}</b><br />{Object.entries(d.positions).map(([e, v]) => <span key={e} className="mu">{e}: {v}<br /></span>)}
                  <span>المقترح: {d.suggested} — {d.why}</span></span>
              </div>
            )))}
          </section>
        )}
        {!running && b.mode === "multi" && <Remerge batch={b} engines={engines} onDone={setB} />}
      </div>
      <div className="side">{!running && <Decision batch={b} onDone={setB} />}</div>
    </div>
  );
}

function Remerge({ batch, engines, onDone }: { batch: Batch; engines: EngineT[]; onDone: (b: Batch) => void }) {
  const [eid, setEid] = useState<number | "">("");
  const [err, setErr] = useState("");
  return (
    <section className="card">
      <h3>ادمج الأجوبة بمحرك آخر</h3>
      <span className="mu">الأجوبة الأصلية تبقى كما هي، وتظهر المسودتان جنبًا إلى جنب.</span>
      <div className="tabs">
        <select className="inp" style={{ width: "auto" }} value={eid} onChange={(e) => setEid(e.target.value ? Number(e.target.value) : "")} aria-label="محرك الدمج">
          <option value="">اختر محرك الدمج…</option>
          {engines.filter((e) => e.enabled).map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
        </select>
        <button className="btn" disabled={!eid} onClick={async () => {
          setErr("");
          try { onDone(await api<Batch>(`/api/engines/batches/${batch.id}/merge`, { method: "POST", body: { merge_engine_id: eid } })); }
          catch (e) { setErr((e as Error).message); }
        }}>دمج</button>
      </div>
      {err && <div className="msg err">{err}</div>}
    </section>
  );
}

function Decision({ batch, onDone }: { batch: Batch; onDone: (b: Batch) => void }) {
  const d = batch.decision?.output;
  const [label, setLabel] = useState(d?.label ?? "");
  const [evidence, setEvidence] = useState(d?.evidence ?? "");
  const [reasoning, setReasoning] = useState(d?.reasoning ?? "");
  const [summary, setSummary] = useState(d?.summary ?? batch.merges.at(-1)?.output?.final.summary ?? "");
  const items: Item[] = batch.comparison.items ?? [];
  const [accepted, setAccepted] = useState<Record<number, boolean | undefined>>({});
  const [note, setNote] = useState(batch.decision?.note ?? "");
  const [err, setErr] = useState("");
  const [ok, setOk] = useState(false);
  const [editing, setEditing] = useState(!batch.decision);  // بعد الاعتماد: قراءة فقط حتى «عدّل القرار»

  const submit = async () => {
    setErr(""); setOk(false);
    let output: Output;
    if (batch.task === "classify_verdict") {
      const kept = items.filter((_, i) => accepted[i]).map((it) => ({ type: it.data.type ?? "", value: it.data.value ?? it.text }));
      output = { label, evidence, reasoning, items: kept };
    } else if (batch.task === "extract_claims") {
      output = { claims: items.filter((_, i) => accepted[i]).map((it) => ({ text: it.text, speaker: it.data.speaker ?? "", type: it.data.type ?? "" })) };
    } else output = { summary, points: batch.merges.at(-1)?.output?.final.points ?? [] };
    try {
      onDone(await api<Batch>(`/api/engines/batches/${batch.id}/decision`, { method: "POST", body: { output, source: "manual", note } }));
      setOk(true); setEditing(false);
    } catch (e) { setErr((e as Error).message); }
  };

  return (
    <>
      {!!items.length && (
        <section className="card">
          <h2>ما وجده المساعد — اقبل أو ارفض كل عنصر</h2>
          {items.map((it, i) => (
            <div key={i} className="row">
              <span className="f">{it.text}<br /><span className={`pill ${it.agreed ? "p-ac" : "p-warn"}`}>{it.agreed ? `اتفق عليه ${it.share}` : `ذكره محرك واحد فقط: ${it.engines[0]}`}</span></span>
              <div className="seg" role="group" aria-label={`قرار العنصر ${i + 1}`}>
                <button className={accepted[i] === true ? "on" : ""} aria-pressed={accepted[i] === true} onClick={() => setAccepted({ ...accepted, [i]: true })}>قبول</button>
                <button className={accepted[i] === false ? "on" : ""} aria-pressed={accepted[i] === false} onClick={() => setAccepted({ ...accepted, [i]: false })}>رفض</button>
              </div>
            </div>
          ))}
        </section>
      )}
      <section className="card">
        <h2>قرار الصحفي</h2>
        <span className="mu">الاقتراحات للاستئناس. القرار لك وحدك.</span>
        <fieldset disabled={!editing} style={{ border: "none", padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: 10 }}>
        {batch.task === "classify_verdict" && (
          <>
            <label className="fld">الحكم
              <select className="inp" value={label} onChange={(e) => setLabel(e.target.value)}>
                <option value="">اختر…</option>{LABELS.map((l) => <option key={l}>{l}</option>)}
              </select>
            </label>
            {batch.comparison.suggested && <span className="mu">اقتراح المحركات: {batch.comparison.suggested}{batch.runs.length > 1 ? ` (اتفق عليه ${pct(batch.comparison.agreement)})` : ""}</span>}
            <label className="fld">درجة الدليل
              <select className="inp" value={evidence} onChange={(e) => setEvidence(e.target.value)}>
                <option value="">اختر…</option>{EVIDENCE.map((l) => <option key={l}>{l}</option>)}
              </select>
            </label>
            <label className="fld">الشرح<textarea className="inp" rows={4} style={{ height: "auto", padding: 10 }} value={reasoning} onChange={(e) => setReasoning(e.target.value)} /></label>
          </>
        )}
        {batch.task === "summarize" && (
          <label className="fld">الملخص المعتمد<textarea className="inp" rows={6} style={{ height: "auto", padding: 10 }} value={summary} onChange={(e) => setSummary(e.target.value)} /></label>
        )}
        <label className="fld">ملاحظة<input className="inp" value={note} onChange={(e) => setNote(e.target.value)} /></label>
        </fieldset>
        {err && <div className="msg err">{err}</div>}
        {ok && <div className="msg ok" role="status">اعتُمد، وسُجّل اسمك ووقت الاعتماد في سجل العمليات.</div>}
        {batch.decision && !ok && <div className="msg ok">اعتُمد في {fmtDateTimeAr(batch.decision.decided_at)}</div>}
        {editing ? <>
          <button className="btn pri" disabled={batch.task === "classify_verdict" && (!label || !evidence)} onClick={submit}>اعتماد</button>
          <span className="mu">سيُسجَّل اسمك ووقت الاعتماد في سجل العمليات.</span>
        </> : <button className="btn" style={{ alignSelf: "flex-start" }} onClick={() => { setOk(false); setEditing(true); }}>عدّل القرار</button>}
      </section>
    </>
  );
}
