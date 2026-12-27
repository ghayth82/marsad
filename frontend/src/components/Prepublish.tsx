// «قبل النشر»: قائمة تذكير على الادّعاء قبل اعتماد حكمه، وعلى مسودة القصة قبل تصديرها.
// لا تمنع شيئًا منعًا صارمًا: تنبّه، وتطلب «أكملتُ القائمة» أو «تجاوز مع سبب» حسب إعداد المدير.
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api";
import { countAr, fmtDateTimeAr, W } from "../lib/i18n";
import { useCan } from "../session";
import { useSubmit } from "../ui/LoadState";
import "../styles/desk.css";

type Hint = { item: string; text: string; values?: string[] };
type Item = { key: string; label: string; hint: string; done: boolean; by: string; at: string | null; hints: Hint[]; na?: string };
export type Check = {
  kind: string; target_id: number; mode: "confirm" | "warn"; disclaimer: string; items: Item[]; other_hints: Hint[]; hint_count: number;
  outcome: "" | "completed" | "override"; stale: boolean; reason: string; decided_by: string; decided_at: string | null; ready: boolean;
  history: { at: string; by_name: string; what: string }[];
  can_edit_items?: boolean; can_override?: boolean;
};
type Kind = "claim" | "draft";
const EVT = "marsad:prepublish";
/** حالة القائمة بعد كل تحميل أو تعديل: {kind, id, ready} (خطوات البطاقة، وزوال تنبيه «قبل الاعتماد…»). */
export const PREPUBLISH_STATE = "marsad:prepublish-state";
/** يفتح القائمة ويمرّر إليها ويضع المؤشر على أول بند لم يُعلَّم (شريط الهاتف، «اعتماد» قبل إكمالها). */
export function openPrepublish(kind: Kind, id: number) { window.dispatchEvent(new CustomEvent(EVT, { detail: { kind, id } })); }

/** البنود ذات التنبيهات الآلية أولًا، ثم البقية بترتيبها. */
export function orderItems<T extends { hints: unknown[] }>(items: T[]): T[] {
  return [...items.filter((i) => i.hints.length), ...items.filter((i) => !i.hints.length)];
}
const WHAT: Record<Kind, string> = { claim: "الاعتماد", draft: "التصدير" };

/** هل يُكمَل الإجراء (اعتماد أو تصدير)؟ إن لم تكتمل القائمة في وضع «اطلب» تُبرز اللوحة ويُعاد السبب. خطأ الشبكة لا يمنع. */
export async function prepublishGate(kind: Kind, id: number): Promise<{ ok: boolean; message: string }> {
  try {
    const c = await api<Check>(`/api/prepublish/${kind}/${id}`);
    if (c.ready) return { ok: true, message: "" };
    window.dispatchEvent(new CustomEvent(EVT, { detail: { kind, id } }));
    return { ok: false, message: gateMessage(kind, c.stale) };
  } catch {
    return { ok: true, message: "" };
  }
}

/** الخادم رفض الاعتماد أو التصدير (409 prepublish_required): تُبرز القائمة. يعيد true إن كان هذا هو السبب. */
export function prepublishRefused(x: unknown, kind: Kind, id: number): boolean {
  const d = (x as { status?: number; data?: Record<string, unknown> | null })?.data;
  if ((x as { status?: number })?.status !== 409 || !d?.prepublish_required) return false;
  window.dispatchEvent(new CustomEvent(EVT, { detail: { kind, id } }));
  return true;
}

export function gateMessage(kind: Kind, stale = false): string {
  return `قبل ${WHAT[kind]}: ${stale ? "تغيّر النص بعد إكمال قائمة «قبل النشر»، فراجعها من جديد، ثم" : "راجع قائمة «قبل النشر»، ثم"} اضغط «أكملتُ القائمة» أو «تجاوز مع سبب».`;
}

/** رابط تصدير يمر بالقائمة أولًا: إن لم تكتمل يُبرزها ويقول السبب، وإلا ينزّل الملف. */
export function gatedDownload(kind: Kind, id: number, href: string, onBlocked: (msg: string) => void) {
  return async (e: React.MouseEvent) => {
    e.preventDefault();
    const g = await prepublishGate(kind, id);
    if (!g.ok) { onBlocked(g.message); return; }
    const a = document.createElement("a");
    a.href = href; a.download = ""; document.body.appendChild(a); a.click(); a.remove();
  };
}


/** نص زر «أكملتُ القائمة» حين لا يُضغط بعد: ما بقي ظاهرًا لا في تلميح فقط. */
export function remainingText(done: number, total: number): string {
  return `علّم البنود كلها أولًا (${done} من ${total})`;
}

/** بعد الاعتماد: سجل مختصر للقراءة فقط (من أكمل القائمة أو تجاوزها ومتى، ومن علّم كل بند). */
export function PrepublishRecord({ kind, id }: { kind: Kind; id: number }) {
  const can = useCan();
  const allowed = canChecklist(can, kind);
  const [c, setC] = useState<Check | null>(null);
  useEffect(() => { if (allowed) api<Check>(`/api/prepublish/${kind}/${id}`).then(setC).catch(() => setC(null)); }, [kind, id, allowed]);
  if (!c) return null;
  const applicable = c.items.filter((i) => !i.na);  // ما ينطبق وحده، كما في كل مكان (r2 P2-5)
  const done = applicable.filter((i) => i.done).length;
  return (
    <section className="prepub ready" aria-label="سجل قائمة قبل النشر" data-prepublish-record={kind}>
      <div className="desk-head">
        <h3 style={{ flex: 1 }}>قبل النشر</h3>
        {c.outcome === "completed" ? <span className="pill p-ok">أُكملت</span> : c.outcome === "override" ? <span className="pill p-warn">تُجووزت بسبب</span>
          : <span className="pill p-n">{done} من {applicable.length}</span>}
      </div>
      <span className="mu" style={{ fontSize: 13 }}>
        {c.outcome ? `${c.outcome === "completed" ? "أكملها" : "تجاوزها"} ${c.decided_by} · ${fmtDateTimeAr(c.decided_at)}${c.reason ? ` — السبب: ${c.reason}` : ""}` : "لم تُستعمل القائمة قبل اعتماد هذا الحكم."}
      </span>
      {done > 0 && (
        <details><summary className="mu">من علّم كل بند</summary>
          {c.items.map((i) => <div key={i.key} className="mu" style={{ fontSize: 13 }}>{i.done ? "✓" : "—"} {i.label}{i.done && i.by ? ` — ${i.by} · ${fmtDateTimeAr(i.at)}` : ""}</div>)}
        </details>
      )}
    </section>
  );
}

/** القائمة لمن يعمل على الشائعات أو المسودات وحده؛ الباحث (قراءة فقط) لا يرى قطعة «لا تملك» داخل البطاقة (r1 #11). */
function canChecklist(can: (p: string) => boolean, kind: Kind): boolean {
  return kind !== "claim" || can("claims.create") || can("verdicts.propose") || can("verdicts.approve");
}

/** startClosed: مطويّة دائمًا حتى تُفتح (في صندوق العمل: «راجعتُها كلها» فوقها، وعدد التنبيهات ظاهر في رأسها). */
export function PrepublishPanel(props: { kind: Kind; id: number; title?: string; collapsed?: boolean; startClosed?: boolean }) {
  const can = useCan();
  return canChecklist(can, props.kind) ? <PrepublishPanelBody {...props} /> : null;
}

function PrepublishPanelBody({ kind, id, title = "قبل النشر", collapsed = false, startClosed = false }: { kind: Kind; id: number; title?: string; collapsed?: boolean; startClosed?: boolean }) {
  const can = useCan();
  const [c, setC] = useState<Check | null>(null);
  const [err, setErr] = useState("");
  const [attn, setAttn] = useState(false);
  const [open, setOpen] = useState<boolean | null>(null);
  const [overriding, setOverriding] = useState(false);
  const [reason, setReason] = useState("");
  const [editing, setEditing] = useState(false);
  const [busy, submit] = useSubmit();
  const box = useRef<HTMLElement>(null);
  const [narrow, setNarrow] = useState(() => typeof matchMedia === "function" && matchMedia("(max-width: 640px)").matches);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const mq = matchMedia("(max-width: 640px)");
    const on = () => setNarrow(mq.matches);
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  const publish = (x: Check) => window.dispatchEvent(new CustomEvent(PREPUBLISH_STATE, { detail: { kind, id, ready: x.ready } }));
  const load = useCallback(() => api<Check>(`/api/prepublish/${kind}/${id}`).then((x) => { setC(x); setErr(""); publish(x); return x; })
    .catch((x) => { setErr((x as Error).message); return null; }), [kind, id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent).detail as { kind: string; id: number };
      if (d.kind !== kind || d.id !== id) return;
      setOpen(true); setAttn(true);
      box.current?.scrollIntoView?.({ block: "center", behavior: "smooth" });
      // المؤشر على أول بند لم يُعلَّم، فيكمل الصحفي من حيث توقف
      load().then(() => setTimeout(() => box.current?.querySelector<HTMLInputElement>("input[type=checkbox]:not(:checked)")?.focus({ preventScroll: true }), 60));
      setTimeout(() => setAttn(false), 4000);
    };
    addEventListener(EVT, on);
    return () => removeEventListener(EVT, on);
  }, [kind, id, load]);
  const post = (path: string, body?: unknown) => submit(async () => {
    setErr("");
    await queue.current;  // ما بقي من علامات في الطريق يُحفظ أولًا
    try { const x = await api<Check>(`/api/prepublish/${kind}/${id}/${path}`, { method: "POST", body }); setC(x); publish(x); return true; }
    catch (x) { setErr((x as Error).message); return false; }
  });
  // العلامات تُطبَّق فورًا وتُحفظ بالترتيب في طابور: لا تُعطَّل الخانات أثناء الحفظ، فلا تضيع ضغطة سريعة (B-3)
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const inflight = useRef(0);
  const [saved, setSaved] = useState<Record<string, "saving" | "saved" | "error">>({});
  const tick = (key: string, done: boolean) => {
    setC((cur) => cur && { ...cur, items: cur.items.map((i) => (i.key === key ? { ...i, done } : i)) });
    setSaved((m) => ({ ...m, [key]: "saving" }));
    inflight.current += 1;
    queue.current = queue.current.then(async () => {
      try {
        const x = await api<Check>(`/api/prepublish/${kind}/${id}/tick`, { method: "POST", body: { key, done } });
        setSaved((m) => ({ ...m, [key]: "saved" }));
        if (inflight.current === 1) { setC(x); publish(x); }  // آخر علامة في الطابور: الحالة كما في الخادم
      } catch (x) {
        setSaved((m) => ({ ...m, [key]: "error" }));
        setErr(`لم تُحفظ علامة بند: ${(x as Error).message}`);
        load();
      } finally { inflight.current -= 1; }
    });
  };
  if (!c) return err ? <div className="msg warn">تعذّر تحميل قائمة «قبل النشر»: {err}</div> : null;
  const applicable = c.items.filter((i) => !i.na);
  const allDone = applicable.every((i) => i.done);
  const doneN = applicable.filter((i) => i.done).length;
  const state = c.outcome === "completed" ? <span className="pill p-ok">أُكملت</span>
    : c.outcome === "override" ? <span className="pill p-warn">تُجووزت بسبب</span>
      : <span className="pill p-n">{doneN} من {applicable.length}</span>;
  // مطوية على البطاقة ما لم تكن فيها تنبيهات آلية؛ وتنفتح وحدها حين يُطلب إكمالها قبل الاعتماد
  const isOpen = open ?? (startClosed ? false : collapsed ? c.hint_count > 0 && !c.ready : !c.ready);
  // البنود ذات التنبيهات أولًا وتُعلَّم واحدًا واحدًا (لا «علّم الكل»)؛ على الهاتف تُطوى البنود بلا تنبيهات.
  // بنود لا تنطبق على هذا المحتوى (لا قاصر، لا صور…) تُجمع في «لا ينطبق» ولا تُطلب، وتبقى ظاهرة يمكن تعليمها
  const ordered = orderItems(applicable);
  const flagged = ordered.filter((i) => i.hints.length);
  const plain = ordered.filter((i) => !i.hints.length);
  const na = c.items.filter((i) => i.na);
  const row = (i: Item) => (
    <div key={i.key} className="prepub-item" data-item={i.key} data-flagged={i.hints.length ? "1" : "0"} data-na={i.na ? "1" : "0"}>
      <label><input type="checkbox" checked={i.done} onChange={(e) => tick(i.key, e.target.checked)} />
        <span>{i.label}{i.hint && <span className="mu" style={{ display: "block", fontWeight: 400, fontSize: 14 }}>{i.hint}</span>}
          {i.na && <span className="mu" style={{ display: "block", fontWeight: 400, fontSize: 13 }}>لا ينطبق: {i.na}</span>}</span></label>
      <span className="mu" style={{ fontSize: 12, marginInlineStart: 28 }} aria-live="polite" data-saved={saved[i.key] ?? ""}>
        {saved[i.key] === "saving" ? "يُحفظ…" : saved[i.key] === "error" ? "لم يُحفظ" : saved[i.key] === "saved" ? "حُفظ" : ""}
        {i.done && i.by && saved[i.key] !== "saving" ? `${saved[i.key] ? " · " : ""}علّمه ${i.by} · ${fmtDateTimeAr(i.at)}` : ""}</span>
      {i.hints.map((h, k) => <div key={k} className="prepub-hint" role="note">⚠ {h.text}</div>)}
    </div>
  );
  return (
    <section ref={box} className={`prepub${c.ready && c.outcome ? " ready" : ""}${attn ? " attn" : ""}`} aria-labelledby={`pp-${kind}-${id}`} data-prepublish={kind}>
      <div className="desk-head">
        <h3 id={`pp-${kind}-${id}`} style={{ flex: 1 }}>{title} {c.hint_count > 0 && <span className="pill p-warn" title="تنبيهات آلية">{countAr(c.hint_count, W.alert)}</span>}</h3>
        {state}
        <button type="button" className="btn sm" onClick={() => setOpen(!isOpen)} aria-expanded={isOpen}>{isOpen ? "طيّ" : "افتح القائمة"}</button>
      </div>
      <span className="prepub-disclaimer">{c.disclaimer} {c.mode === "confirm" ? `يُطلب قبل ${WHAT[kind]} أن تؤكد إكمالها أو تتجاوزها بسبب.` : "للتذكير فقط."}</span>
      {c.stale && <div className="msg warn" role="status">تغيّر النص بعد إكمال القائمة؛ راجعها من جديد.</div>}
      {c.outcome && <span className="mu" style={{ fontSize: 13 }}>{c.outcome === "completed" ? "أكملها" : "تجاوزها"} {c.decided_by} · {fmtDateTimeAr(c.decided_at)}{c.reason && ` — السبب: ${c.reason}`}</span>}
      {isOpen && !editing && <>
        {flagged.map(row)}
        {narrow && flagged.length > 0 && plain.length > 0
          ? <details className="prepub-rest" open={plain.some((i) => !i.done) && !flagged.some((i) => !i.done)}>
              <summary>{`بنود بلا تنبيهات (${plain.filter((i) => i.done).length} من ${plain.length})`}</summary>{plain.map(row)}</details>
          : plain.map(row)}
        {na.length > 0 && <details className="prepub-rest" data-prepublish-na>
          <summary>{`لا ينطبق على هذا المحتوى (سُجّل آليًا): ${na.length}`}</summary>{na.map(row)}</details>}
        {c.other_hints.map((h, k) => <div key={k} className="prepub-hint" role="note">⚠ {h.text}</div>)}
        {err && <div className="msg err" role="alert">{err}</div>}
        {!allDone && !overriding && <span className="mu" style={{ fontSize: 13 }} data-remaining>{remainingText(doneN, applicable.length)}، ثم اضغط «أكملتُ القائمة».</span>}
        {!overriding ? (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn sm pri" disabled={busy || !allDone || c.outcome === "completed"} onClick={() => post("complete")}>أكملتُ القائمة</button>
            {(c.can_override ?? true) && <button type="button" className="btn sm" disabled={busy} onClick={() => setOverriding(true)}>تجاوز مع سبب</button>}
            {(c.can_edit_items ?? can("users.manage")) && <button type="button" className="btn sm" onClick={() => setEditing(true)}>تعديل البنود</button>}
          </div>
        ) : (
          <form className="desk-form" onSubmit={async (e) => { e.preventDefault(); if (await post("override", { reason })) { setOverriding(false); setReason(""); } }}>
            <label className="fld">لماذا تتجاوز القائمة؟ (يُحفظ مع اسمك)<textarea className="inp" rows={2} required value={reason} onChange={(e) => setReason(e.target.value)}
              placeholder="مثال: خبر عاجل، راجعه المحرّر المناوب شفهيًا" /></label>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn sm pri" disabled={busy || reason.trim().length < 5}>تجاوز</button>
              <button type="button" className="btn sm" onClick={() => setOverriding(false)}>إلغاء</button>
            </div>
          </form>
        )}
        {!!c.history.length && <details><summary className="mu">من علّم ماذا</summary>
          {c.history.slice().reverse().map((h, k) => <div key={k} className="mu" style={{ fontSize: 13 }}>{h.what} — {h.by_name} · {fmtDateTimeAr(h.at)}</div>)}</details>}
      </>}
      {editing && <ItemsEditor onDone={() => { setEditing(false); load(); }} />}
    </section>
  );
}

type Settings = { items: { key: string; label: string; hint: string }[]; mode: string; modes: Record<string, string> };

/** للمدير: بنود القائمة وطريقة عملها. */
export function ItemsEditor({ onDone }: { onDone: () => void }) {
  const [s, setS] = useState<Settings | null>(null);
  const [err, setErr] = useState("");
  const [busy, submit] = useSubmit();
  useEffect(() => { api<Settings>("/api/prepublish/settings").then(setS).catch((x) => setErr((x as Error).message)); }, []);
  if (!s) return err ? <div className="msg err">{err}</div> : <span className="mu">جارٍ التحميل…</span>;
  const set = (i: number, k: "label" | "hint", v: string) => setS({ ...s, items: s.items.map((x, j) => (j === i ? { ...x, [k]: v } : x)) });
  const save = (path: string, method: string, body?: unknown) => submit(async () => {
    setErr("");
    try { await api(path, { method, body }); onDone(); } catch (x) { setErr((x as Error).message); }
  });
  return (
    <div className="desk-form" aria-label="تعديل بنود القائمة">
      <b>بنود قائمة «قبل النشر» (لكل المستخدمين)</b>
      {s.items.map((it, i) => (
        <div key={i} className="method-row">
          <input className="inp" aria-label={`البند ${i + 1}`} value={it.label} onChange={(e) => set(i, "label", e.target.value)} style={{ flex: "1 1 160px" }} />
          <input className="inp" aria-label={`شرح البند ${i + 1}`} value={it.hint} onChange={(e) => set(i, "hint", e.target.value)} placeholder="شرح قصير" style={{ flex: "2 1 220px" }} />
          <button type="button" className="btn sm" aria-label={`احذف البند ${i + 1}`} onClick={() => setS({ ...s, items: s.items.filter((_, j) => j !== i) })}>✕</button>
        </div>
      ))}
      <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setS({ ...s, items: [...s.items, { key: "", label: "", hint: "" }] })}>أضف بندًا</button>
      <fieldset style={{ border: 0, padding: 0, margin: 0 }}><legend className="mu">طريقة العمل</legend>
        {Object.entries(s.modes).map(([k, ar]) => <label key={k} style={{ display: "flex", gap: 8, alignItems: "center" }}><input type="radio" name="pp-mode" checked={s.mode === k} onChange={() => setS({ ...s, mode: k })} />{ar}</label>)}
      </fieldset>
      {err && <div className="msg err" role="alert">{err}</div>}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button type="button" className="btn sm pri" disabled={busy} onClick={() => save("/api/prepublish/settings", "PUT", { items: s.items, mode: s.mode })}>حفظ البنود</button>
        <button type="button" className="btn sm" disabled={busy} onClick={() => save("/api/prepublish/settings/reset", "POST")}>أعد البنود الأصلية</button>
        <button type="button" className="btn sm" onClick={onDone}>إلغاء</button>
      </div>
    </div>
  );
}
