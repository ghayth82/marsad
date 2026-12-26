// «الإدارة ← جودة التحليل العربي» (K3): فحص القواعد العربية على عيّنة مكتوبة باليد وأمثلة غرفة الأخبار، دون شبكة.
// المدير يرى الأرقام وتاريخها، ويحذف الأمثلة، ويحسب حد المعنى للنموذج المثبّت ويطبّقه، ويشغّل «تعلّم من قرارات المكتب»،
// ويضيف كلمات عامية جديدة. لا يتغير شيء وحده.
import { useEffect, useState } from "react";
import { api } from "../../api";
import { countAr, fmtDateTimeAr } from "../../lib/i18n";

type Row = { task: string; name: string; primary: number | null; baseline: number | null; skipped?: string; detail: Record<string, unknown> };
type Hist = { id: number; at: string; examples: number; primary: Record<string, number | null> };
type Ov = { tasks: Record<string, string>; history: Hist[]; examples: Record<string, number>; example_tasks: string[];
  semantic: { enabled: boolean; model: string; threshold: number; model_threshold: number; threshold_custom: boolean; ready: boolean; reason: string; query_prompt: string };
  desk_learning: { on: boolean; trained: boolean; labels: number; min_labels: number; ready: boolean; positives: number; negatives: number; trained_at: string | null;
    top_words: [string, number][] };
  archive: { total: number; by_outlet: Record<string, number> }; regions: string[];
  rules: { rule: string; kept: number; overruled: number; n: number; kept_pct: number | null; by_dialect: Record<string, string> }[]; baseline: Record<string, { primary: number | null }> };
type Ex = { id: number; task: string; text: string; expected: Record<string, unknown>; note: string; at: string };
type Cal = { ok: boolean; reason?: string; model?: string; current?: number; proposed?: number; at?: { P: number; R: number }; cases?: number };
type Word = { word: string; claims: number; news: number };

const EXAMPLES = { one: "مثال", two: "مثالان", few: "أمثلة", many: "مثالًا" };
const WORDS = { one: "كلمة", two: "كلمتان", few: "كلمات", many: "كلمة", fem: true };
const LABELS = { one: "مثال", two: "مثالان", few: "أمثلة", many: "مثالًا" };

function Detail({ d }: { d: Record<string, unknown> }) {
  const p = (x: unknown) => (x && typeof x === "object" ? x as Record<string, number> : null);
  const parts: string[] = [];
  if (d.P != null) parts.push(`الدقة ${d.P}٪ · الاسترجاع ${d.R}٪`);
  if (d.acc != null) parts.push(`الصحيح ${d.acc}٪`);
  for (const [k, l] of [["intake", "الإدخال"], ["alert", "تنبيه الرصد"], ["suggest", "اقتراح الرصد"]] as const) {
    const x = p(d[k]); if (x) parts.push(`${l}: ${x.P}٪ / ${x.R}٪`);
  }
  if (d.traps_fired) parts.push(`فخاخ أخطأت: ${d.traps_fired}`);
  if (d.removed) parts.push(`حُذف ${d.removed} · بقي ${d.kept}`);
  if (d.posts_grouped) parts.push(`جُمع ${d.posts_grouped} · مجموعات خاطئة ${d.false_groups}`);
  if (d.mean_CER != null) parts.push(`نسبة خطأ الحروف ${d.mean_CER}`);
  const by = d.by_dialect as Record<string, string> | undefined;
  return <span className="mu" style={{ fontSize: 12 }}>{parts.join(" · ")}{by ? ` · حسب اللهجة: ${Object.entries(by).map(([k, v]) => `${k} ${v}`).join("، ")}` : ""}</span>;
}

export function Quality() {
  const [ov, setOv] = useState<Ov | null>(null);
  const [rows, setRows] = useState<Row[] | null>(null);
  const [gate, setGate] = useState<string[]>([]);
  const [ex, setEx] = useState<Ex[]>([]);
  const [cal, setCal] = useState<Cal | null>(null);
  const [words, setWords] = useState<Word[] | null>(null);
  const [nw, setNw] = useState({ word: "", msa: "", region: "شامية" });
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [ocr, setOcr] = useState(false);
  const load = () => { api<Ov>("/api/admin/quality").then(setOv).catch((e) => setMsg({ k: "err", t: e.message })); api<Ex[]>("/api/admin/quality/examples").then(setEx).catch(() => {}); };
  useEffect(load, []);
  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    setBusy(true); setMsg(null);
    try { await fn(); if (ok) setMsg({ k: "ok", t: ok }); load(); } catch (e) { setMsg({ k: "err", t: (e as Error).message }); } finally { setBusy(false); }
  };
  const run = () => act(async () => { const r = await api<{ rows: Row[]; gate: string[] }>("/api/admin/quality/run", { method: "POST", body: { ocr } }); setRows(r.rows); setGate(r.gate); });
  if (!ov) return <section className="card"><h2>جودة التحليل العربي</h2>{msg ? <div className={`msg ${msg.k}`}>{msg.t}</div> : <span className="mu">يحمّل…</span>}</section>;
  const last = ov.history[0];
  const shown: Row[] = rows ?? (last ? Object.entries(last.primary).map(([k, v]) => ({ task: k, name: ov.tasks[k] ?? k, primary: v, baseline: ov.baseline?.[k]?.primary ?? null, detail: {} })) : []);
  const s = ov.semantic;
  const dl = ov.desk_learning;
  return (<>
    <section className="card" data-quality>
      <h2>جودة التحليل العربي</h2>
      <span className="mu">يفحص قواعد البرنامج العربية (المطابقة، التواريخ، الأجدر بالتحقق، الخصوصية، الأسماء، المواضيع، الحملات، التصريحات، قراءة الصور) على عيّنة مكتوبة باليد بالفصحى والشامية والخليجية والمصرية والعربيزي، وعلى أمثلة غرفة الأخبار. يعمل على هذا الجهاز دون إنترنت، ولا يغيّر شيئًا.</span>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <button className="btn pri" disabled={busy} onClick={run} data-run-eval>{busy ? "يفحص…" : "شغّل الفحص"}</button>
        <label className="chk"><input type="checkbox" checked={ocr} onChange={(e) => setOcr(e.target.checked)} />مع قراءة الصور (أبطأ)</label>
        <span className="mu">{countAr(Object.values(ov.examples).reduce((a, b) => a + b, 0), { ...EXAMPLES, zero: "لا أمثلة من غرفة الأخبار بعد" })}</span>
        {last && <span className="mu">آخر فحص: {fmtDateTimeAr(last.at)}</span>}
      </div>
      {msg && <div className={`msg ${msg.k}`} role={msg.k === "err" ? "alert" : "status"}>{msg.t}</div>}
      {gate.length > 0 && <div className="msg warn" role="status">نزل رقم أكثر من 3 نقاط عن الأساس: {gate.join("؛ ")}</div>}
      {shown.length > 0 && (
        <div className="tw"><table className="tbl">
          <thead><tr><th>المهمة</th><th>الرقم (من 100)</th><th>الأساس</th><th>التفاصيل</th></tr></thead>
          <tbody>{shown.map((r) => (
            <tr key={r.task} data-task={r.task}><td>{r.name}</td><td>{r.skipped ? "—" : r.primary ?? "—"}</td><td>{r.baseline ?? "—"}</td>
              <td>{r.skipped ? <span className="mu">{r.skipped}</span> : <Detail d={r.detail} />}</td></tr>))}</tbody>
        </table></div>
      )}
      {ov.history.length > 1 && (<>
        <h3>السجل</h3>
        {ov.history.slice(0, 8).map((h) => (
          <div key={h.id} className="row"><span className="f mu" style={{ fontSize: 12 }}>{fmtDateTimeAr(h.at)} · {countAr(h.examples, { ...LABELS, zero: "دون أمثلة" })}</span>
            <span className="mu" style={{ fontSize: 12 }}>{Object.entries(h.primary).filter(([, v]) => v != null).map(([k, v]) => `${ov.tasks[k] ?? k}: ${v}`).join(" · ")}</span></div>))}
      </>)}
    </section>

    <section className="card" data-examples>
      <h2>أمثلة غرفة الأخبار</h2>
      <span className="mu">يضيفها الصحفيون بزر «أضف كمثال للفحص» حين يرون خطأ (تاريخ، مطابقة، موضوع…). تُحفظ هنا بعد حذف الأرقام والأسماء الخاصة. احذف ما لا تريده.</span>
      {!ex.length && <span className="mu">لا أمثلة بعد.</span>}
      {ex.slice(0, 50).map((x) => (
        <div key={x.id} className="row"><span className="f"><span className="pill p-n">{ov.tasks[x.task] ?? x.task}</span> {x.text}
          {x.note && <span className="mu" style={{ display: "block", fontSize: 12 }}>{x.note}</span>}</span>
          <button className="btn sm" disabled={busy} onClick={() => act(() => api(`/api/admin/quality/examples/${x.id}`, { method: "DELETE" }), "حُذف المثال.")}>احذف</button></div>))}
    </section>

    <section className="card" data-rule-precision>
      <h2>دقة القواعد</h2>
      <span className="mu">في آخر 90 يومًا: كم مرة أبقى الصحفيون اقتراح كل قاعدة وكم مرة غيّروه، وحسب نوع العربية. أعداد فقط. قاعدة يُغيَّر اقتراحها كثيرًا تحتاج مراجعة؛ لا يتغير شيء وحده.</span>
      {!(ov.rules ?? []).length && <span className="mu">لا قرارات كافية بعد.</span>}
      {(ov.rules ?? []).map((r) => (
        <div key={r.rule} className="row"><span className="f">{r.rule}<br /><span className="mu" style={{ fontSize: 12 }}>
          أُبقي {r.kept} من {r.n}{Object.keys(r.by_dialect).length ? ` · حسب اللهجة: ${Object.entries(r.by_dialect).map(([k, v]) => `${k} ${v}`).join("، ")}` : ""}</span></span>
          {r.kept_pct != null && <span className={`pill ${r.kept_pct >= 70 ? "p-ok" : "p-warn"}`}>أُبقي {r.kept_pct}٪</span>}</div>))}
    </section>

    <section className="card" data-semantic-threshold>
      <h2>حد المطابقة بالمعنى</h2>
      <span className="mu">لكل نموذج معنى حد معايَر: نحو 0.75 لـ EmbeddingGemma (مع بادئته «task: sentence similarity») ونحو 0.68 لـ BGE-M3. «احسب أفضل حد» يطابق العيّنة بالنموذج المثبّت ويقترح حدًا يحفظ الدقة 90٪ فأكثر. أنت تطبّقه.</span>
      <span>النموذج: <b>{s.model}</b> · الحد الآن: <b>{s.threshold}</b> {s.threshold_custom ? "(اخترته أنت)" : "(حد النموذج)"}{!s.ready && <span className="mu"> · {s.reason}</span>}</span>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="btn sm" disabled={busy || !s.ready} onClick={() => act(async () => setCal(await api<Cal>("/api/admin/quality/calibrate", { method: "POST" })))}>احسب أفضل حد لهذا النموذج</button>
        {s.threshold_custom && <button className="btn sm" disabled={busy} onClick={() => act(() => api("/api/admin/quality/threshold", { method: "POST", body: { reset: true } }), "رجع الحد إلى حد النموذج.")}>ارجع إلى حد النموذج</button>}
      </div>
      {cal && (cal.ok ? <div className="msg" role="status">الحد المقترح <b>{cal.proposed}</b> (الدقة {cal.at?.P}٪، الاسترجاع {cal.at?.R}٪ على {cal.cases} حالة).
        <button className="btn sm pri" disabled={busy} onClick={() => act(() => api("/api/admin/quality/threshold", { method: "POST", body: { threshold: cal.proposed } }), "طُبّق الحد الجديد.")}>طبّق هذا الحد</button></div>
        : <div className="msg warn">{cal.reason}</div>)}
    </section>

    <section className="card" data-desk-learning>
      <h2>تعلّم من قرارات المكتب</h2>
      <span className="mu">نموذج صغير على هذا الجهاز يتعلّم من قرارات مكتبكم: الخبر الذي صار شائعة مثال موجب، والخبر الذي مرّ دون أن يصير شائعة مثال سالب. يُخلط بالقواعد (30٪) في «الأجدر بالتحقق» وتظهر أقوى كلماته سببًا. يعمل بعد {countAr(dl.min_labels, LABELS)} على الأقل. تُحفظ أوزان كلمات وأعداد فقط، لا نصوص.</span>
      <span>{dl.on ? "مشغّل" : "مطفأ"} · {countAr(dl.labels, { ...LABELS, zero: "لا أمثلة بعد" })}{dl.trained_at ? ` · آخر تدريب ${fmtDateTimeAr(dl.trained_at)}` : ""}{dl.on && !dl.ready ? " · لا يعمل بعد: الأمثلة أقل من الحد" : ""}</span>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="btn sm" disabled={busy} onClick={() => act(() => api("/api/admin/quality/desk-learning", { method: "POST", body: { on: !dl.on } }), dl.on ? "أُطفئ." : "شُغّل.")}>{dl.on ? "أطفئه" : "شغّله"}</button>
        <button className="btn sm" disabled={busy} onClick={() => act(() => api("/api/admin/quality/desk-learning", { method: "POST", body: { train: true } }), "دُرّب من قرارات المكتب.")}>درّبه الآن</button>
        {dl.trained && <button className="btn sm" disabled={busy} onClick={() => act(() => api("/api/admin/quality/desk-learning", { method: "POST", body: { reset: true } }), "مُسح ما تعلّمه.")}>ابدأ من جديد</button>}
      </div>
      {dl.top_words.length > 0 && <span className="mu" style={{ fontSize: 12 }}>أقوى الكلمات: {dl.top_words.map(([w]) => w).join("، ")}</span>}
    </section>

    <section className="card" data-dialect-words>
      <h2>كلمات عامية</h2>
      <span className="mu">القاموس المضمّن يعرف الشامية والخليجية والمصرية الشائعة. أضف كلمة ومقابلها الفصيح فتستعملها المطابقة والبحث والحملات والأجدر بالتحقق.</span>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <input className="inp" style={{ width: 140 }} value={nw.word} onChange={(e) => setNw({ ...nw, word: e.target.value })} placeholder="الكلمة العامية" aria-label="الكلمة العامية" />
        <input className="inp" style={{ width: 140 }} value={nw.msa} onChange={(e) => setNw({ ...nw, msa: e.target.value })} placeholder="مقابلها الفصيح" aria-label="مقابلها الفصيح" />
        <select className="inp" style={{ width: 120 }} value={nw.region} onChange={(e) => setNw({ ...nw, region: e.target.value })} aria-label="المنطقة">
          {ov.regions.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
        <button className="btn sm" disabled={busy || !nw.word.trim()} onClick={() => act(() => api("/api/admin/quality/dialect", { method: "POST", body: nw }), `أُضيفت «${nw.word}».`)}>أضف</button>
        <button className="btn sm" disabled={busy} onClick={() => act(async () => setWords((await api<{ words: Word[] }>("/api/admin/quality/dialect-suggestions")).words))}>كلمات عامية جديدة؟</button>
      </div>
      {words && (words.length ? <span className="mu">{countAr(words.length, WORDS)} تتكرر في الشائعات ولا تكاد تظهر في الأخبار: {words.map((w) => w.word).join("، ")}. اختر منها ما تعرف معناه وأضفه.</span>
        : <span className="mu">لا كلمات جديدة متكررة الآن.</span>)}
    </section>

    <section className="card" data-fc-archive-stats>
      <h2>أرشيف منصات التحقق</h2>
      <span className="mu">أحكام المنصات التي نرصدها (نوعها «منصة تحقق») تُحفظ هنا من علامة ClaimReview في صفحاتها، أو من العنوان والفقرة الأولى. تظهر في «هل تحقق منها أحد قبلي؟» و«شوهدت من قبل» باسم المنصة وتاريخها. داخلي فقط، ولا يُعاد نشره باسمنا.</span>
      <span>{countAr(ov.archive.total, { one: "حكم", two: "حكمان", few: "أحكام", many: "حكمًا", zero: "لا أحكام بعد" })}{Object.keys(ov.archive.by_outlet).length > 0 ? `: ${Object.entries(ov.archive.by_outlet).map(([k, v]) => `${k} ${v}`).join("، ")}` : ""}</span>
    </section>
  </>);
}
