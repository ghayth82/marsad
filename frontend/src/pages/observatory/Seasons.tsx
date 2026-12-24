// المواسم (التحذير المبكر): قواعد يعدّلها المحرر — متى يأتي الموسم، وموضوعاته، والكلمات التي يُراقب ذكرها في الرصد.
import { askConfirm } from "../../ui/confirm";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { countAr, fmtDateAr, W } from "../../lib/i18n";
import { DateField } from "../../ui/DateField";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";
import "../../styles/observatory.css";

export type Win = { type: "months" | "month_edges" | "hijri" | "dates"; months?: number[]; before?: number; after?: number;
  days?: [number, number, number][]; ranges?: { from: string; to: string }[] };
export type Rule = { id: number; name: string; window: Win; when: string; topics: string[]; keywords: string[]; active: boolean;
  seeded: boolean; this_week?: string[]; now?: boolean; mentions?: { recent: number; baseline: number; rising: boolean } };
type ListT = { rules: Rule[]; types: Record<string, string>; months: string[]; hijri_months: string[]; topics: string[]; can_edit: boolean; today: string };
type Msg = { k: string; t: string } | null;

const EMPTY: Omit<Rule, "id" | "when" | "seeded"> = { name: "", window: { type: "months", months: [] }, topics: [], keywords: [], active: true };

/** نص الكلمات المفصولة بفواصل ← قائمة نظيفة بلا تكرار. */
export function splitWords(s: string): string[] {
  return [...new Set(s.split(/[,،\n]/).map((x) => x.trim()).filter(Boolean))];
}

export function Seasons() {
  const l = useLoad(() => api<ListT>("/api/observatory/seasons"), [], { keep: true });
  const [edit, setEdit] = useState<(Omit<Rule, "id" | "when" | "seeded"> & { id?: number }) | null>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, submit] = useSubmit();
  const [ver, setVer] = useState(0);
  const reload = () => { setVer((v) => v + 1); return l.reload(); };
  const d = l.data;
  if (!d) return <LoadState l={l} what="المواسم" />;
  const remove = (r: Rule) => submit(async () => {
    if (!(await askConfirm({ message: `حذف قاعدة «${r.name}»؟`, ok: "احذف القاعدة", danger: true }))) return;
    try { await api(`/api/observatory/seasons/${r.id}`, { method: "DELETE" }); setMsg({ k: "ok", t: "حُذفت القاعدة." }); reload(); }
    catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  });
  const scan = () => submit(async () => {
    try { const r = await api<{ alerts: number }>("/api/observatory/seasons/scan", { method: "POST" });
      setMsg({ k: "ok", t: r.alerts ? `صدر ${countAr(r.alerts, W.alert)}. تجده في الجرس.` : "لا ارتفاع لافت في ذكر المواسم الآن." }); reload(); }
    catch (e) { setMsg({ k: "err", t: (e as Error).message }); }
  });
  return (
    <div className="cols">
      <div className="grow">
        <section className="card" aria-labelledby="ss-h">
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <h2 id="ss-h" style={{ flex: 1 }}>المواسم والتحذير المبكر</h2>
            {d.can_edit && <button className="btn sm" onClick={scan} disabled={busy}>افحص الرصد الآن</button>}
            {d.can_edit && <button className="btn sm pri" onClick={() => setEdit({ ...EMPTY })} disabled={!!edit}>قاعدة جديدة</button>}
          </div>
          <span className="mu">لكل موسم شائعاته المتكررة. يذكّرك البرنامج في الرئيسية بما يُتوقع هذا الأسبوع ومعه شائعات المواسم السابقة وأحكامها، وينبّهك حين يرتفع ذكر كلمات الموسم في الرصد عن معدّله المعتاد.</span>
          {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
          {edit && <RuleForm d={d} value={edit} onCancel={() => setEdit(null)} onSaved={(t) => { setEdit(null); setMsg({ k: "ok", t }); reload(); }} />}
          <ul className="ob-rules">
            {d.rules.map((r) => (
              <li key={r.id} className={r.active ? "" : "off"}>
                <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  <b style={{ flex: 1 }}>{r.name}</b>
                  {!r.active && <span className="pill p-n">متوقفة</span>}
                  {r.active && r.now && <span className="pill p-warn">جارٍ الآن</span>}
                  {r.active && !r.now && !!r.this_week?.length && <span className="pill p-ac">يبدأ {fmtDateAr(`${r.this_week[0]}T00:00:00`)}</span>}
                  {r.mentions?.rising && <span className="pill p-bad">ارتفع ذكره في الرصد</span>}
                </div>
                <span className="mu">متى: {r.when}</span>
                {r.topics.length > 0 && <span className="mu">الموضوعات: {r.topics.join("، ")}</span>}
                <span className="mu">الكلمات: {r.keywords.join("، ")}</span>
                {r.mentions && <span className="mu">في الرصد: {countAr(r.mentions.recent, W.item)} في آخر 24 ساعة{r.mentions.baseline ? `، والمعتاد نحو ${r.mentions.baseline} يوميًا.` : "، ولم تُذكر تقريبًا في الأسبوعين السابقين."}</span>}
                {d.can_edit && (
                  <div style={{ display: "flex", gap: 6 }}>
                    <button className="btn sm" onClick={() => setEdit({ id: r.id, name: r.name, window: r.window, topics: r.topics, keywords: r.keywords, active: r.active })} disabled={!!edit}>تعديل</button>
                    <button className="btn sm danger" onClick={() => remove(r)} disabled={busy}>حذف</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
          {!d.rules.length && <span className="mu">لا قواعد. أضف قاعدة جديدة.</span>}
          {!d.can_edit && <span className="mu">تعديل القواعد للمحرّر.</span>}
        </section>
      </div>
      <div className="side"><ExpectedCard full key={ver} /></div>
    </div>
  );
}

function RuleForm({ d, value, onCancel, onSaved }: { d: ListT; value: Omit<Rule, "id" | "when" | "seeded"> & { id?: number }; onCancel: () => void; onSaved: (t: string) => void }) {
  const [r, setR] = useState(value);
  const [words, setWords] = useState(value.keywords.join("، "));
  const [err, setErr] = useState("");
  const [busy, submit] = useSubmit();
  const w = r.window;
  const setW = (p: Partial<Win>) => setR({ ...r, window: { ...w, ...p } });
  const toggle = (list: number[] | undefined, m: number) => (list ?? []).includes(m) ? (list ?? []).filter((x) => x !== m) : [...(list ?? []), m];
  const ranges = w.ranges ?? [];
  return (
    <form className="ob-form" aria-label={r.id ? "تعديل القاعدة" : "قاعدة جديدة"} onSubmit={(e) => {
      e.preventDefault(); setErr("");
      submit(async () => {
        try {
          const body = { ...r, keywords: splitWords(words) };
          await api(r.id ? `/api/observatory/seasons/${r.id}` : "/api/observatory/seasons", { method: r.id ? "PUT" : "POST", body });
          onSaved(r.id ? "حُفظت القاعدة." : "أُضيفت القاعدة.");
        } catch (x) { setErr((x as Error).message); }
      });
    }}>
      <label className="fld">اسم الموسم<input className="inp" value={r.name} onChange={(e) => setR({ ...r, name: e.target.value })} placeholder="مثل: التوجيهي" required /></label>
      <label className="fld">متى يأتي؟
        <select className="inp" value={w.type} onChange={(e) => setR({ ...r, window: { type: e.target.value as Win["type"], ranges: w.ranges,
          ...(e.target.value === "month_edges" ? { before: 3, after: 3 } : e.target.value === "hijri" ? { months: [], days: [] } : { months: [] }) } })}>
          {Object.entries(d.types).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select></label>
      {w.type === "months" && (
        <fieldset className="ob-months"><legend>الأشهر</legend>
          {d.months.map((m, i) => <label key={i} className="chk"><input type="checkbox" checked={(w.months ?? []).includes(i + 1)} onChange={() => setW({ months: toggle(w.months, i + 1) })} />{m}</label>)}
        </fieldset>
      )}
      {w.type === "month_edges" && (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <label className="fld" style={{ flex: "1 1 140px" }}>أيام من آخر الشهر<input className="inp" type="number" min={0} max={15} value={w.before ?? 3} onChange={(e) => setW({ before: Number(e.target.value) })} /></label>
          <label className="fld" style={{ flex: "1 1 140px" }}>أيام من أول الشهر<input className="inp" type="number" min={0} max={15} value={w.after ?? 3} onChange={(e) => setW({ after: Number(e.target.value) })} /></label>
        </div>
      )}
      {w.type === "hijri" && (
        <>
          <fieldset className="ob-months"><legend>أشهر هجرية كاملة</legend>
            {d.hijri_months.map((m, i) => <label key={i} className="chk"><input type="checkbox" checked={(w.months ?? []).includes(i + 1)} onChange={() => setW({ months: toggle(w.months, i + 1) })} />{m}</label>)}
          </fieldset>
          <fieldset className="ob-days"><legend>أيام من شهر هجري (مثل العيد)</legend>
            {(w.days ?? []).map((x, k) => (
              <div key={k} style={{ display: "flex", gap: 6, alignItems: "flex-end", flexWrap: "wrap" }}>
                <label className="fld">الشهر<select className="inp" value={x[0]} onChange={(e) => setW({ days: (w.days ?? []).map((y, j) => (j === k ? [Number(e.target.value), y[1], y[2]] : y)) })}>
                  {d.hijri_months.map((m, i) => <option key={i} value={i + 1}>{m}</option>)}</select></label>
                <label className="fld">من يوم<input className="inp" type="number" min={1} max={30} value={x[1]} style={{ width: 80 }} onChange={(e) => setW({ days: (w.days ?? []).map((y, j) => (j === k ? [y[0], Number(e.target.value), y[2]] : y)) })} /></label>
                <label className="fld">إلى يوم<input className="inp" type="number" min={1} max={30} value={x[2]} style={{ width: 80 }} onChange={(e) => setW({ days: (w.days ?? []).map((y, j) => (j === k ? [y[0], y[1], Number(e.target.value)] : y)) })} /></label>
                <button type="button" className="btn sm" onClick={() => setW({ days: (w.days ?? []).filter((_, j) => j !== k) })}>إزالة</button>
              </div>
            ))}
            <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setW({ days: [...(w.days ?? []), [10, 1, 3]] })}>إضافة أيام</button>
            <span className="mu">الحساب الهجري تقريبي وقد يختلف يومًا أو يومين عن الرؤية؛ أضف التواريخ الدقيقة لكل سنة أدناه إن أردت.</span>
          </fieldset>
        </>
      )}
      <fieldset className="ob-days"><legend>تواريخ يحددها المحرّر{w.type === "dates" ? "" : " (اختياري)"}</legend>
        {ranges.map((x, k) => (
          <div key={k} style={{ display: "flex", gap: 6, alignItems: "flex-end", flexWrap: "wrap" }}>
            <DateField label="من" value={x.from} onChange={(v) => setW({ ranges: ranges.map((y, j) => (j === k ? { ...y, from: v } : y)) })} />
            <DateField label="إلى" value={x.to} min={x.from} onChange={(v) => setW({ ranges: ranges.map((y, j) => (j === k ? { ...y, to: v } : y)) })} />
            <button type="button" className="btn sm" onClick={() => setW({ ranges: ranges.filter((_, j) => j !== k) })}>إزالة</button>
          </div>
        ))}
        <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setW({ ranges: [...ranges, { from: "", to: "" }] })}>إضافة فترة</button>
      </fieldset>
      <fieldset className="ob-months"><legend>الموضوعات</legend>
        {d.topics.map((t) => <label key={t} className="chk"><input type="checkbox" checked={r.topics.includes(t)} onChange={() => setR({ ...r, topics: r.topics.includes(t) ? r.topics.filter((x) => x !== t) : [...r.topics, t] })} />{t}</label>)}
      </fieldset>
      <label className="fld">الكلمات التي يُراقب ذكرها في الرصد (افصل بينها بفاصلة)
        <textarea className="inp" rows={2} value={words} onChange={(e) => setWords(e.target.value)} style={{ height: "auto", padding: 10 }} placeholder="توجيهي، نتائج التوجيهي" /></label>
      <label className="chk"><input type="checkbox" checked={r.active} onChange={(e) => setR({ ...r, active: e.target.checked })} />القاعدة مفعّلة</label>
      {err && <div className="msg err" role="alert">{err}</div>}
      <div style={{ display: "flex", gap: 6 }}>
        <button className="btn pri" disabled={busy}>{busy ? "يحفظ…" : "حفظ"}</button>
        <button type="button" className="btn" onClick={onCancel}>إلغاء</button>
      </div>
    </form>
  );
}

type Expected = { today: string; seasons: (Rule & { starts: string; past: { id: number; text: string; label: string; date: string; link: string }[] })[] };

/** «متوقع هذا الأسبوع»: في الرئيسية (مختصرة) وفي صفحة المواسم. لا شيء يظهر في الرئيسية إن لم يكن موسم قريب. */
export function ExpectedCard({ full = false }: { full?: boolean }) {
  const l = useLoad(() => api<Expected>("/api/observatory/seasons/expected"), []);
  const d = l.data;
  if (!d) return full ? <section className="card"><h2>متوقع هذا الأسبوع</h2><LoadState l={l} what="المواسم" /></section> : null;
  if (!full && !d.seasons.length) return null;
  // الرئيسية: المواسم التي لا شائعات محكومة منها تُطوى في سطر واحد، ولا يظهر لها صف فارغ
  const shown = full ? d.seasons : d.seasons.filter((s) => s.past.length > 0 || s.mentions?.rising);
  const quiet = full ? [] : d.seasons.filter((s) => !shown.includes(s));
  const SEASONS = { one: "موسم قادم", two: "موسمان قادمان", few: "مواسم قادمة", many: "موسمًا قادمًا" };
  return (
    <section className={`card ob-expected${shown.length ? "" : " ob-quiet"}`} aria-labelledby="ex-h" data-card="expected_week">
      <h2 id="ex-h">متوقع هذا الأسبوع</h2>
      {!d.seasons.length && <span className="mu">لا مواسم متوقعة في الأيام السبعة القادمة.</span>}
      {quiet.length > 0 && <span className="mu" data-quiet-seasons>{countAr(quiet.length, SEASONS)}: {quiet.map((s) => s.name).join("، ")}{shown.length ? "" : ". لا شائعات محكومة منها في السجل بعد."}</span>}
      {shown.map((s) => (
        <div key={s.id} className="ob-season">
          <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
            <b style={{ flex: 1 }}>{s.name}</b>
            <span className={`pill ${s.now ? "p-warn" : "p-ac"}`}>{s.now ? "جارٍ الآن" : `من ${fmtDateAr(`${s.starts}T00:00:00`)}`}</span>
            {s.mentions?.rising && <span className="pill p-bad">بدأ الحديث عنه</span>}
          </div>
          {s.past.length > 0 ? (
            <>
              <span className="mu">شائعات من الموسم نفسه سابقًا:</span>
              {s.past.slice(0, full ? 5 : 3).map((p) => (
                <div key={p.id} className="row"><Link className="f" to={p.link}>{p.text}</Link><span className="pill p-n">{p.label}</span></div>
              ))}
            </>
          ) : <span className="mu">لا شائعات محكومة من هذا الموسم في السجل بعد.</span>}
        </div>
      ))}
      {!full && <Link to="/observatory/seasons">كل المواسم</Link>}
    </section>
  );
}
