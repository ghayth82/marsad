// محرّر الدروس والمحذوفات: المدير يعدّل الدروس الأصلية ويخفيها ويرجعها، ويضيف دروسًا للجميع؛
// المدرّس يضيف دروسًا لطلاب صفوفه. الحذف إلى «المحذوفات» 30 يومًا. درجات الطلاب لا تتغير بأي من ذلك.
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { fmtDateTimeAr } from "../../lib/i18n";
import { askConfirm } from "../../ui/confirm";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";

type EdRow = { key: string; kind: "builtin" | "custom"; title: string; minutes: number; summary: string; questions: number;
  edited: boolean; hidden: boolean; can_edit: boolean; scope: "all" | "class"; classes: string[]; owner?: string | null };
type EdList = { lessons: EdRow[]; is_admin: boolean; classes: { id: number; name: string }[]; min_questions: number };
export type Variant = { q: string; choices: string[]; answer: number; why: string };
export type Question = { concept: string; variants: Variant[] };
export type LessonData = { title: string; minutes: number; summary: string; explain: string[]; steps: { title: string; text: string }[];
  example: { title: string; material: string; steps: string[]; result: string }; practice: Question[] };
type EdOne = { key: string; kind: "builtin" | "custom"; data: LessonData; hidden: boolean; edited: boolean; scope: "all" | "class"; class_ids: number[] };

const blankVariant = (): Variant => ({ q: "", choices: ["", "", "", ""], answer: 0, why: "" });
const blankQuestion = (): Question => ({ concept: "", variants: [blankVariant(), blankVariant(), blankVariant()] });
export const blankLesson = (): LessonData => ({ title: "", minutes: 10, summary: "", explain: [""], steps: [{ title: "", text: "" }],
  example: { title: "", material: "", steps: [""], result: "" }, practice: [blankQuestion(), blankQuestion(), blankQuestion()] });

/** ما ينقص الدرس قبل حفظه، بكلمات المستخدم. القائمة الفارغة = جاهز. */
export function lessonProblems(d: LessonData, minQ = 3): string[] {
  const out: string[] = [];
  if (!d.title.trim()) out.push("اكتب عنوان الدرس.");
  if (!d.explain.some((p) => p.trim())) out.push("اكتب فقرة شرح واحدة على الأقل.");
  if (!d.example.material.trim()) out.push("اكتب مادة المثال (الخبر أو المنشور الذي يُشرح عليه).");
  if (d.practice.length < minQ) out.push(`الدرس يحتاج ${minQ} أسئلة على الأقل.`);
  d.practice.forEach((q, i) => {
    const vs = q.variants.filter((v) => v.q.trim() || v.choices.some((c) => c.trim()));
    if (!vs.length) out.push(`السؤال ${i + 1}: اكتب صيغة واحدة على الأقل.`);
    vs.forEach((v, k) => {
      const ch = v.choices.map((c) => c.trim());
      if (!v.q.trim()) out.push(`السؤال ${i + 1}، الصيغة ${k + 1}: اكتب نص السؤال.`);
      if (ch.filter(Boolean).length < 2) out.push(`السؤال ${i + 1}، الصيغة ${k + 1}: اكتب خيارين على الأقل.`);
      else if (!ch[v.answer]) out.push(`السؤال ${i + 1}، الصيغة ${k + 1}: الخيار الصحيح فارغ.`);
      if (new Set(ch.filter(Boolean)).size !== ch.filter(Boolean).length) out.push(`السؤال ${i + 1}، الصيغة ${k + 1}: خياران متطابقان.`);
    });
  });
  return out;
}

/** الدرس بالشكل الذي يحفظه الخادم: تُحذف الحقول والخيارات الفارغة ويُعدَّل رقم الجواب على ذلك. */
export function toPayload(d: LessonData): LessonData {
  return {
    ...d,
    explain: d.explain.map((p) => p.trim()).filter(Boolean),
    steps: d.steps.filter((s) => s.title.trim() || s.text.trim()),
    example: { ...d.example, steps: d.example.steps.map((s) => s.trim()).filter(Boolean) },
    practice: d.practice.map((q) => ({
      concept: q.concept.trim(),
      variants: q.variants.filter((v) => v.q.trim() || v.choices.some((c) => c.trim())).map((v) => {
        const keep = v.choices.map((c, j) => ({ c: c.trim(), j })).filter((x) => x.c);
        return { q: v.q.trim(), why: v.why.trim(), choices: keep.map((x) => x.c), answer: Math.max(0, keep.findIndex((x) => x.j === v.answer)) };
      }),
    })),
  };
}

export function LessonEditorList() {
  const l = useLoad(() => api<EdList>("/api/classroom/lesson-editor"), []);
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const act = (path: string, body: unknown, ok: string, method = "POST") => guard(async () => {
    setM(null);
    try { await api(path, { method, body }); setM({ k: "ok", t: ok }); await l.reload(); }
    catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const d = l.data;
  return (
    <div className="cols">
      <section className="card grow" aria-labelledby="le-h" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <span className="mu"><Link to="/training/lessons">الدروس</Link> › تعديل الدروس</span>
        <h2 id="le-h">تعديل الدروس</h2>
        <span className="mu">{d?.is_admin
          ? "عدّل أي درس أو أخفِه، أو أضف درسًا جديدًا لكل المتدرّبين أو لصفوف بعينها. الدروس الأصلية لا تُحذف: تُخفى، وتعود إلى نسختها الأولى بضغطة."
          : "أضف دروسًا لا يراها إلا طلاب صفوفك، وعدّلها أو احذفها متى شئت."} درجات الطلاب السابقة تبقى كما هي.</span>
        <div className="row" style={{ gap: 8 }}>
          <Link className="btn pri" to="/training/lessons/manage/new">+ درس جديد</Link>
          <Link className="btn" to="/training/trash">المحذوفات</Link>
        </div>
        <LoadState l={l} what="الدروس" />
        {m && <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div>}
        {d && (
          <table className="tbl" aria-label="الدروس">
            <thead><tr><th>الدرس</th><th>لمن</th><th>الحالة</th><th>ما تستطيع فعله</th></tr></thead>
            <tbody>
              {d.lessons.map((r) => (
                <tr key={r.key}>
                  <td><b>{r.title}</b><br /><span className="mu" style={{ fontSize: 13 }}>{r.questions} أسئلة · {r.minutes} دقيقة{r.kind === "builtin" ? " · درس أصلي" : r.owner ? ` · كتبه ${r.owner}` : ""}</span></td>
                  <td>{r.scope === "all" ? "كل المتدرّبين" : r.classes.join("، ")}</td>
                  <td>{r.hidden ? <span className="pill p-n">مخفي</span> : <span className="pill p-ok">ظاهر</span>}{r.edited && <span className="pill p-warn">معدَّل</span>}</td>
                  <td>
                    {r.can_edit && <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                      <Link className="btn sm" to={`/training/lessons/manage/${r.key}`}>عدّل</Link>
                      <button type="button" className="btn sm" disabled={busy}
                        onClick={() => act(`/api/classroom/lesson-editor/${r.key}/hide`, { hidden: !r.hidden }, r.hidden ? "ظهر الدرس للطلاب." : "أُخفي الدرس عن الطلاب. درجاتهم فيه محفوظة.")}>
                        {r.hidden ? "أظهره" : "أخفِه"}</button>
                      {r.kind === "builtin" && r.edited && <button type="button" className="btn sm" disabled={busy} onClick={async () => {
                        if (!(await askConfirm({ title: "إرجاع الدرس الأصلي", ok: "أرجعه", message: `يعود «${r.title}» كما كان أول مرة، ويُلغى كل تعديل عليه. درجات الطلاب تبقى.` }))) return;
                        act(`/api/classroom/lesson-editor/${r.key}/reset`, {}, "عاد الدرس إلى نسخته الأصلية.");
                      }}>أرجع النسخة الأصلية</button>}
                      {r.kind === "custom" && <button type="button" className="btn sm danger" disabled={busy} onClick={async () => {
                        if (!(await askConfirm({ title: "حذف الدرس", danger: true, ok: "احذف الدرس", message: `يختفي «${r.title}» عن الطلاب. يبقى 30 يومًا في «المحذوفات» وتستطيع استرجاعه، ثم يُحذف نهائيًا.` }))) return;
                        act(`/api/classroom/lesson-editor/${r.key}`, undefined, "نُقل الدرس إلى المحذوفات.", "DELETE");
                      }}>احذف</button>}
                    </div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}

export function LessonEditorForm() {
  const { key = "new" } = useParams();
  const isNew = key === "new";
  const nav = useNavigate();
  const meta = useLoad(() => api<EdList>("/api/classroom/lesson-editor"), []);
  const one = useLoad(() => (isNew ? Promise.resolve(null) : api<EdOne>(`/api/classroom/lesson-editor/${key}`)), [key]);
  const [d, setD] = useState<LessonData>(blankLesson());
  const [scope, setScope] = useState<"all" | "class">("class");
  const [ids, setIds] = useState<number[]>([]);
  const [err, setErr] = useState<string[]>([]);
  const [busy, guard] = useSubmit();
  useEffect(() => {
    if (one.data) {
      const x = one.data.data;
      setD({ ...blankLesson(), ...x, explain: x.explain?.length ? x.explain : [""], steps: x.steps?.length ? x.steps : [{ title: "", text: "" }],
        example: { ...blankLesson().example, ...x.example, steps: x.example?.steps?.length ? x.example.steps : [""] },
        practice: x.practice.map((q) => ({ concept: q.concept ?? "", variants: q.variants.map((v) => ({ ...v, why: v.why ?? "", choices: [...v.choices, "", "", "", ""].slice(0, Math.max(4, v.choices.length)) })) })) });
      setScope(one.data.scope); setIds(one.data.class_ids);
    }
  }, [one.data]);
  useEffect(() => { if (meta.data?.is_admin && isNew) setScope("all"); }, [meta.data?.is_admin]);
  const builtin = one.data?.kind === "builtin";
  const minQ = meta.data?.min_questions ?? 3;
  const setQ = (i: number, q: Question) => setD({ ...d, practice: d.practice.map((x, j) => (j === i ? q : x)) });
  const setV = (i: number, k: number, v: Partial<Variant>) => setQ(i, { ...d.practice[i], variants: d.practice[i].variants.map((x, j) => (j === k ? { ...x, ...v } : x)) });
  const save = () => guard(async () => {
    const probs = lessonProblems(d, minQ);
    if (!builtin && scope === "class" && !ids.length) probs.push("اختر صفًا واحدًا على الأقل ليظهر الدرس لطلابه.");
    setErr(probs);
    if (probs.length) return;
    const body = { data: toPayload(d), scope, class_ids: ids };
    try {
      if (isNew) await api("/api/classroom/lesson-editor", { method: "POST", body });
      else await api(`/api/classroom/lesson-editor/${key}`, { method: "PUT", body });
      nav("/training/lessons/manage");
    } catch (x) { setErr([(x as Error).message]); }
  });
  if (!isNew && !one.data) return <LoadState l={one} what="الدرس" />;
  return (
    <form className="cols" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <section className="card grow" aria-labelledby="lf-h" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <span className="mu"><Link to="/training/lessons/manage">تعديل الدروس</Link> › {isNew ? "درس جديد" : d.title || "درس"}</span>
        <h2 id="lf-h">{isNew ? "درس جديد" : builtin ? "تعديل درس أصلي" : "تعديل الدرس"}</h2>
        {builtin && <span className="mu">تعديلك يظهر لكل المتدرّبين. الملف الأصلي لا يتغير، وتستطيع إرجاعه من «تعديل الدروس ← أرجع النسخة الأصلية».</span>}

        <fieldset className="fs"><legend>١. عن الدرس</legend>
          <label className="fld">العنوان<input className="inp" value={d.title} maxLength={200} onChange={(e) => setD({ ...d, title: e.target.value })} placeholder="مثال: التحقق من الأرقام في الأخبار المحلية" /></label>
          <label className="fld">ملخص من سطر واحد (يظهر في قائمة الدروس)<input className="inp" value={d.summary} maxLength={500} onChange={(e) => setD({ ...d, summary: e.target.value })} /></label>
          <label className="fld" style={{ maxWidth: 200 }}>المدة بالدقائق<input className="inp" type="number" min={1} max={240} value={d.minutes} onChange={(e) => setD({ ...d, minutes: Number(e.target.value) || 10 })} /></label>
        </fieldset>

        <fieldset className="fs"><legend>٢. الشرح</legend>
          {d.explain.map((p, i) => (
            <div key={i} className="row" style={{ gap: 6, alignItems: "flex-start" }}>
              <label className="fld f">فقرة {i + 1}<textarea className="inp" rows={3} value={p} onChange={(e) => setD({ ...d, explain: d.explain.map((x, j) => (j === i ? e.target.value : x)) })} /></label>
              {d.explain.length > 1 && <button type="button" className="btn sm" aria-label={`احذف الفقرة ${i + 1}`} onClick={() => setD({ ...d, explain: d.explain.filter((_, j) => j !== i) })}>احذف</button>}
            </div>
          ))}
          <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setD({ ...d, explain: [...d.explain, ""] })}>+ فقرة</button>
        </fieldset>

        <fieldset className="fs"><legend>٣. الخطوات (اختياري)</legend>
          {d.steps.map((s, i) => (
            <div key={i} className="row" style={{ gap: 6, alignItems: "flex-end", flexWrap: "wrap" }}>
              <label className="fld" style={{ flex: "1 1 180px" }}>الخطوة {i + 1}<input className="inp" value={s.title} onChange={(e) => setD({ ...d, steps: d.steps.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)) })} /></label>
              <label className="fld" style={{ flex: "3 1 280px" }}>شرحها<input className="inp" value={s.text} onChange={(e) => setD({ ...d, steps: d.steps.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)) })} /></label>
              <button type="button" className="btn sm" aria-label={`احذف الخطوة ${i + 1}`} onClick={() => setD({ ...d, steps: d.steps.filter((_, j) => j !== i) })}>احذف</button>
            </div>
          ))}
          <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setD({ ...d, steps: [...d.steps, { title: "", text: "" }] })}>+ خطوة</button>
        </fieldset>

        <fieldset className="fs"><legend>٤. مثال محلول</legend>
          <label className="fld">عنوان المثال<input className="inp" value={d.example.title} onChange={(e) => setD({ ...d, example: { ...d.example, title: e.target.value } })} /></label>
          <label className="fld">المادة (الخبر أو المنشور كما تداوله الناس)<textarea className="inp" rows={3} value={d.example.material} onChange={(e) => setD({ ...d, example: { ...d.example, material: e.target.value } })} /></label>
          {d.example.steps.map((s, i) => (
            <div key={i} className="row" style={{ gap: 6, alignItems: "flex-end" }}>
              <label className="fld f">خطوة الحل {i + 1}<input className="inp" value={s} onChange={(e) => setD({ ...d, example: { ...d.example, steps: d.example.steps.map((x, j) => (j === i ? e.target.value : x)) } })} /></label>
              <button type="button" className="btn sm" aria-label={`احذف خطوة الحل ${i + 1}`} onClick={() => setD({ ...d, example: { ...d.example, steps: d.example.steps.filter((_, j) => j !== i) } })}>احذف</button>
            </div>
          ))}
          <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setD({ ...d, example: { ...d.example, steps: [...d.example.steps, ""] } })}>+ خطوة حل</button>
          <label className="fld">النتيجة<input className="inp" value={d.example.result} onChange={(e) => setD({ ...d, example: { ...d.example, result: e.target.value } })} placeholder="مثال: الحكم: مضلل، لأن…" /></label>
        </fieldset>

        <fieldset className="fs"><legend>٥. الأسئلة</legend>
          <span className="mu" style={{ fontSize: 14 }}>{minQ} أسئلة على الأقل. لكل سؤال ثلاث صيغ: يرى كل طالب صيغة، ومن يعيد الدرس يرى صيغة أخرى. اختر الخيار الصحيح بالدائرة بجانبه.</span>
          {d.practice.map((q, i) => (
            <details key={i} className="q-edit" open={i === 0}>
              <summary><b>السؤال {i + 1}</b>{q.concept ? `: ${q.concept}` : ""}</summary>
              <label className="fld">الفكرة التي يختبرها<input className="inp" value={q.concept} onChange={(e) => setQ(i, { ...q, concept: e.target.value })} placeholder="مثال: البحث عن المصدر الأصلي للرقم" /></label>
              {q.variants.map((v, k) => (
                <fieldset key={k} className="fs inner"><legend>الصيغة {k + 1}</legend>
                  <label className="fld">نص السؤال<input className="inp" value={v.q} onChange={(e) => setV(i, k, { q: e.target.value })} /></label>
                  {v.choices.map((c, j) => (
                    <div key={j} className="row" style={{ gap: 6, alignItems: "center" }}>
                      <input type="radio" name={`ans-${i}-${k}`} checked={v.answer === j} onChange={() => setV(i, k, { answer: j })} aria-label={`الخيار ${j + 1} هو الصحيح`} />
                      <input className="inp f" value={c} placeholder={`الخيار ${j + 1}`} aria-label={`الخيار ${j + 1}`}
                        onChange={(e) => setV(i, k, { choices: v.choices.map((x, jj) => (jj === j ? e.target.value : x)) })} />
                    </div>
                  ))}
                  <label className="fld">لماذا هذا هو الجواب (يظهر للطالب بعد إجابته)<input className="inp" value={v.why} onChange={(e) => setV(i, k, { why: e.target.value })} /></label>
                </fieldset>
              ))}
              {d.practice.length > minQ && <button type="button" className="btn sm danger" onClick={() => setD({ ...d, practice: d.practice.filter((_, j) => j !== i) })}>احذف هذا السؤال</button>}
            </details>
          ))}
          <button type="button" className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setD({ ...d, practice: [...d.practice, blankQuestion()] })}>+ سؤال</button>
        </fieldset>

        {!builtin && meta.data && (
          <fieldset className="fs"><legend>٦. لمن يظهر الدرس</legend>
            {meta.data.is_admin && <label className="chk"><input type="radio" name="scope" checked={scope === "all"} onChange={() => setScope("all")} /><span>كل المتدرّبين</span></label>}
            <label className="chk"><input type="radio" name="scope" checked={scope === "class"} onChange={() => setScope("class")} /><span>طلاب صفوف بعينها</span></label>
            {scope === "class" && (meta.data.classes.length ? meta.data.classes.map((c) => (
              <label key={c.id} className="chk" style={{ marginInlineStart: 24 }}><input type="checkbox" checked={ids.includes(c.id)}
                onChange={(e) => setIds(e.target.checked ? [...ids, c.id] : ids.filter((x) => x !== c.id))} /><span>{c.name}</span></label>
            )) : <span className="mu">لا صفوف لك بعد. أنشئ صفًا من «الصفوف» أولًا.</span>)}
          </fieldset>
        )}

        {err.length > 0 && <div className="msg err" role="alert"><b>قبل الحفظ:</b><ul style={{ margin: 0 }}>{err.map((x) => <li key={x}>{x}</li>)}</ul></div>}
        <div className="row" style={{ gap: 8 }}>
          <button className="btn pri" disabled={busy}>{busy ? "يُحفظ…" : isNew ? "احفظ الدرس" : "احفظ التعديل"}</button>
          <Link className="btn" to="/training/lessons/manage">تراجع</Link>
        </div>
      </section>
    </form>
  );
}

type TrashItem = { kind: "class" | "assignment" | "exercise" | "lesson"; kind_ar: string; id: number; title: string; deleted_at: string; purge_at: string; deleted_by: string | null };

export function Trash() {
  const l = useLoad(() => api<{ items: TrashItem[]; keep_days: number }>("/api/classroom/trash"), []);
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const restore = (x: TrashItem) => guard(async () => {
    setM(null);
    try {
      const r = await api<{ with_assignments: number }>(`/api/classroom/trash/${x.kind}/${x.id}/restore`, { method: "POST" });
      setM({ k: "ok", t: `استُرجع ${x.kind_ar} «${x.title}»${r.with_assignments ? ` مع ${r.with_assignments} من واجباته` : ""}.` }); await l.reload();
    } catch (e) { setM({ k: "err", t: (e as Error).message }); }
  });
  const rows = l.data?.items ?? [];
  return (
    <section className="card" aria-labelledby="tr-h" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
      <h2 id="tr-h">المحذوفات</h2>
      <span className="mu">ما حذفته من الصفوف والواجبات والتمارين والدروس يبقى هنا {l.data?.keep_days ?? 30} يومًا، ثم يُحذف نهائيًا. الصف يعود مع واجباته ودرجاتها.</span>
      <LoadState l={l} what="المحذوفات" />
      {m && <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div>}
      {l.data && !rows.length && <span className="mu">لا شيء في المحذوفات.</span>}
      {rows.length > 0 && (
        <table className="tbl" aria-label="المحذوفات">
          <thead><tr><th>النوع</th><th>الاسم</th><th>حُذف</th><th>يُحذف نهائيًا</th><th /></tr></thead>
          <tbody>{rows.map((x) => (
            <tr key={`${x.kind}-${x.id}`}>
              <td>{x.kind_ar}</td><td><b>{x.title}</b></td>
              <td>{fmtDateTimeAr(x.deleted_at)}{x.deleted_by ? ` · ${x.deleted_by}` : ""}</td>
              <td>{fmtDateTimeAr(x.purge_at)}</td>
              <td><button type="button" className="btn sm" disabled={busy} onClick={() => restore(x)}>استرجع</button></td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </section>
  );
}
