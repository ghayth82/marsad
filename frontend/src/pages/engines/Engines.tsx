// «المساعد الذكي»: شاشة أولى بسيطة لغير التقنيين (مفتاح تشغيل وخياران كبيران وجرّب الآن)،
// ثم «اسأل المساعد». كل ما هو تقني (عدة محركات ودمج، محرك لكل مهمة، العناوين، الأسعار، الدقة، المكتبة)
// تحت «خيارات متقدمة». أي خلاف بين المحركات يُعرض دائمًا والقرار للصحفي.
import { PasswordInput } from "../../ui/PasswordInput";
import { askConfirm } from "../../ui/confirm";
import { useCallback, useEffect, useRef, useState } from "react";
import { Library, ProviderCard, type Catalog, type ProviderInfo } from "./Library";
import { OptionalModels } from "../../components/OptionalModels";
import { EngineAccuracy } from "../../components/EngineAccuracy";
import { Link, Route, Routes, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../../api";
import { useCan } from "../../session";
import { fmtDateAr, fmtDateTimeAr } from "../../lib/i18n";
import { BatchView, PlainAnswer } from "./BatchView";
import type { Batch, EngineT, EnginesPayload } from "./types";
import { setupReason } from "./types";
import { TASKS, money, moneyAr, pct, taskName } from "./types";
import "../../styles/assistant.css";

export function Engines() {
  const can = useCan();
  const [data, setData] = useState<EnginesPayload | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api<EnginesPayload>("/api/engines").then(setData).catch((e) => setErr(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (err) return <div className="msg err">{err}</div>;
  if (!data) return null;
  return (
    <Routes>
      <Route index element={<Home data={data} reload={load} />} />
      <Route path="batch/:id" element={<><Back /><BatchRoute engines={data.engines} /></>} />
      <Route path="library" element={<><Back to="/engines/settings" label="خيارات متقدمة" /><Library reloadEngines={load} /><OptionalModels /></>} />
      {can("engines.manage") && <Route path="settings" element={<><Back /><SettingsPage data={data} reload={load} /></>} />}
    </Routes>
  );
}

function Back({ to = "/engines", label = "المساعد الذكي" }: { to?: string; label?: string }) {
  return <Link className="as-back" to={to}>→ العودة إلى {label}</Link>;
}

function BatchRoute({ engines }: { engines: EngineT[] }) {
  const { id } = useParams();
  return <BatchView key={id} id={Number(id)} engines={engines} />;
}

/** المساعد جاهز إن كان مفعّلًا وفيه محرك يعمل. */
function readyEngine(d: EnginesPayload): EngineT | null {
  const on = d.engines.filter((e) => e.enabled && (e.local || e.has_key || e.provider === "fake"));
  if (!d.settings.enabled || !on.length) return null;
  return on.find((e) => e.id === d.settings.default_engine_id) ?? on[0];
}

function Home({ data, reload }: { data: EnginesPayload; reload: () => Promise<void> }) {
  const can = useCan();
  const manage = can("engines.manage");
  const ready = readyEngine(data);
  return (
    <div className="as-page">
      {manage ? <SetupCard data={data} reload={reload} /> : !ready && (
        <section className="card">
          <h2>المساعد الذكي</h2>
          <div className="empty"><span>{data.settings.enabled
            ? <><span className="pill p-warn">يحتاج إعدادًا</span> المساعد الذكي {setupReason(data.engines)}. يُعدّه مدير البرنامج من هذه الصفحة في دقيقة، ثم يظهر لك هنا.</>
            : "المساعد الذكي متوقف الآن. يشغّله مدير البرنامج من هذه الصفحة متى شاء."} البرنامج كله يعمل دونه.</span></div>
        </section>
      )}
      {ready && <AskCard data={data} />}
      {manage && (
        <div className="as-adv-links">
          <Link className="btn" to="/engines/settings">خيارات متقدمة</Link>
          <span className="mu">عدة محركات معًا، محرك لكل مهمة، الأسعار وحدود الإنفاق، الدقة، وكل النماذج المحلية.</span>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------ الإعداد في خطوة

type Choice = "local" | "cloud";
const CLOUD = [
  { key: "anthropic", name: "Claude" },
  { key: "gemini", name: "Gemini" },
  { key: "openai", name: "OpenAI" },
] as const;
const SAMPLE = {
  claim: "صورة تُظهر طوابير طويلة أمام محطات الوقود صباح اليوم",
  text: "منشور متداول على فيسبوك مع الصورة. البحث العكسي عن الصورة يُظهر أنها نُشرت أول مرة في مارس 2024 في موقع إخباري.",
};

/** خطأ الخادم بنصّيه: المفهوم (detail) والتقني (details). */
async function post<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-Marsad": "1" },
    body: body === undefined ? undefined : JSON.stringify(body) }).catch(() => null);
  if (!r) throw Object.assign(new Error("تعذّر الاتصال بالبرنامج. تأكد أنه يعمل ثم حاول ثانية."), { details: "" });
  const j = await r.json().catch(() => null);
  if (!r.ok) throw Object.assign(new Error(typeof j?.detail === "string" ? j.detail : "تعذّر تنفيذ الطلب. حاول ثانية."), { details: j?.details ?? "" });
  return j as T;
}

function SetupCard({ data, reload }: { data: EnginesPayload; reload: () => Promise<void> }) {
  const ready = readyEngine(data);
  const on = data.settings.enabled;
  const [choice, setChoice] = useState<Choice | null>(ready ? (ready.local ? "local" : "cloud") : null);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [justSet, setJustSet] = useState(false);
  const flip = async () => {
    setMsg(null);
    try { await api("/api/engines/assistant/switch", { method: "PUT", body: { enabled: !on } }); await reload(); }
    catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  };
  const done = async () => { await reload(); setJustSet(true); };
  return (
    <section className="card as-setup" aria-labelledby="as-h">
      <div className="as-head">
        <h2 id="as-h">المساعد الذكي</h2>
        <button className={`as-switch${on ? " on" : ""}`} role="switch" aria-checked={on} aria-label="تشغيل المساعد الذكي" onClick={flip}>
          <span className="as-knob" aria-hidden="true" /><span>{!on ? "متوقف" : ready ? "يعمل" : "يحتاج إعدادًا"}</span>
        </button>
      </div>
      <p className="as-lead">يقترح حكمًا على شائعة، ويستخرج الشائعات من نص، ويلخّص الأخبار. اقتراحاته للاستئناس، <b>والقرار لك دائمًا</b>.</p>
      {msg && <div className={`msg ${msg.kind}`} role="status">{msg.text}</div>}
      {!on ? <span className="mu">المساعد متوقف: لا يُرسل أي نص ولا يعمل أي نموذج. البرنامج كله يعمل دونه.</span> : (<>
        {ready ? <div className="msg ok" role="status">يعمل الآن بـ «{ready.name}» {ready.local ? "على هذا الجهاز" : "عبر خدمة سحابية"}.</div>
          : <div className="msg warn" role="status" data-assistant-state="no-engine"><span className="pill p-warn">يحتاج إعدادًا</span> {setupReason(data.engines)}، فلا يعمل شيء الآن. الخطوة التالية: اختر أدناه «على جهازي» أو «خدمة سحابية».</div>}
        <div className="as-choices" role="radiogroup" aria-label="أين يعمل المساعد؟">
          <button role="radio" aria-checked={choice === "local"} className={`as-choice${choice === "local" ? " on" : ""}`} onClick={() => setChoice("local")}>
            <b>على جهازي (مجاني وخاص)</b>
            <span>النص لا يغادر جهازك ولا يحتاج حسابًا. يُنزَّل مرة واحدة، وأبطأ قليلًا.</span>
          </button>
          <button role="radio" aria-checked={choice === "cloud"} className={`as-choice${choice === "cloud" ? " on" : ""}`} onClick={() => setChoice("cloud")}>
            <b>خدمة سحابية (أدق، بمفتاح مدفوع)</b>
            <span>Claude أو Gemini أو OpenAI بمفتاح من حسابك. أدق وأسرع، ويُرسل النص إلى الشركة.</span>
          </button>
        </div>
        {choice === "local" && <LocalSetup data={data} onDone={done} />}
        {choice === "cloud" && <CloudSetup data={data} onDone={done} />}
        {ready && <TryNow key={ready.id} engineId={ready.id} highlight={justSet} />}
      </>)}
    </section>
  );
}

function LocalSetup({ data, onDone }: { data: EnginesPayload; onDone: () => Promise<void> }) {
  const [c, setC] = useState<Catalog | null>(null);
  const [err, setErr] = useState<{ text: string; details?: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const activating = useRef(false);
  const load = useCallback(() => api<Catalog>("/api/engines/catalog").then(setC).catch((e) => setErr({ text: e.message })), []);
  useEffect(() => { load(); }, [load]);
  const rec = c?.recommended ?? null;
  const m = rec ? c?.local.find((x) => x.id === rec.model) : undefined;
  const st = m?.download.status ?? "";
  const downloading = st === "downloading" || st === "verifying";
  useEffect(() => {
    if (!downloading) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [downloading, load]);
  const activate = useCallback(async (mid: string) => {
    if (activating.current) return;
    activating.current = true; setBusy(true); setErr(null);
    try { await post(`/api/engines/quick/local/${mid}`); await onDone(); await load(); }
    catch (e) { setErr({ text: (e as Error).message, details: (e as { details?: string }).details }); }
    finally { activating.current = false; setBusy(false); }
  }, [onDone, load]);
  // اكتمل التنزيل الذي بدأناه: نفعّل وحدنا
  const started = useRef(false);
  useEffect(() => { if (m && started.current && st === "done" && m.installed && !m.engine_id) activate(m.id); }, [m, st, activate]);
  if (!c) return err ? <div className="msg err">{err.text}</div> : <span className="mu">نفحص جهازك…</span>;
  if (!rec || !m) return <div className="msg warn">لا يوجد نموذج يناسب المساحة الحرة في هذا الجهاز ({c.hardware.disk_free_gb} غيغابايت). حرّر مساحة ثم أعد فتح الصفحة، أو اختر الخدمة السحابية.</div>;
  const active = m.engine_id != null && data.settings.default_engine_id === m.engine_id && data.engines.some((e) => e.id === m.engine_id && e.enabled);
  const gb = (b?: number) => ((b ?? 0) / 2 ** 30).toFixed(1);
  const start = async () => {
    setErr(null); started.current = true;
    try { await post(`/api/engines/local/${m.id}/download`); await load(); }
    catch (e) { setErr({ text: (e as Error).message, details: (e as { details?: string }).details }); }
  };
  return (
    <div className="as-panel" aria-label="المساعد على جهازي">
      <div className="as-rec">
        <span className="mu">المناسب لجهازك ({c.hardware.ram_gb} غيغابايت ذاكرة)</span>
        <b className="as-model">{m.name}</b>
        <span>{rec.why}. حجمه {m.size_gb} غيغابايت، يُنزَّل مرة واحدة. العربية: {m.arabic}.</span>
        <span className="mu">{m.fit.text}.</span>
      </div>
      {!c.hardware.runtime && <div className="msg warn">تشغيل النماذج على الجهاز يعمل في نسخة ويندوز المثبَّتة. يمكنك التنزيل الآن، ويعمل المساعد هناك.</div>}
      {downloading && (
        <div className="as-progress" role="status">
          <progress max={m.download.total} value={m.download.done} aria-label={`تنزيل ${m.name}`} />
          <span>{st === "verifying" ? "نتأكد أن الملف سليم…" : `نُنزّل… ${gb(m.download.done)} من ${gb(m.download.total)} غيغابايت. يمكنك متابعة عملك؛ سيتفعّل وحده عند الانتهاء.`}</span>
        </div>
      )}
      {st === "error" && <div className="msg err">التنزيل لم يكتمل. تأكد من الإنترنت ثم اضغط «نزّل وفعّل» ثانية؛ سيكمل من حيث توقف.<details><summary>تفاصيل</summary>{m.download.error}</details></div>}
      {err && <div className="msg err">{err.text}{err.details && <details><summary>تفاصيل</summary>{err.details}</details>}</div>}
      <div className="as-actions">
        {active ? <span className="pill p-ok">يعمل الآن</span>
          : downloading ? <button className="btn" onClick={() => api(`/api/engines/local/${m.id}/cancel`, { method: "POST" }).then(load)}>أوقف التنزيل</button>
          : m.installed ? <button className="btn pri big" disabled={busy} onClick={() => activate(m.id)}>{busy ? "نفعّله…" : "فعّل"}</button>
          : !m.mirrored ? <span className="mu">هذا النموذج غير متاح للتنزيل في هذه النسخة.</span>
          : <button className="btn pri big" onClick={start}>نزّل وفعّل ({m.size_gb} غيغابايت)</button>}
      </div>
    </div>
  );
}

function CloudSetup({ data, onDone }: { data: EnginesPayload; onDone: () => Promise<void> }) {
  const [info, setInfo] = useState<Record<string, ProviderInfo>>({});
  useEffect(() => { api<{ providers: Record<string, ProviderInfo> }>("/api/engines/catalog").then((c) => setInfo(c.providers)).catch(() => {}); }, []);
  const current = data.engines.find((e) => e.id === data.settings.default_engine_id && !e.local);
  const [provider, setProvider] = useState<string>(current && CLOUD.some((x) => x.key === current.provider) ? current.provider : "anthropic");
  const [key, setKey] = useState("");
  const [state, setState] = useState<{ kind: "idle" | "busy" | "ok" | "err"; text?: string; details?: string }>({ kind: "idle" });
  const check = async (k = key) => {
    if (!k.trim()) return;
    setState({ kind: "busy" });
    try {
      const r = await post<{ model: string; model_label: string }>("/api/engines/quick/cloud", { provider, api_key: k.trim() });
      setKey("");
      setState({ kind: "ok", text: `المفتاح يعمل. اخترنا لك «${r.model_label}»، وحدّ إنفاق شهري ${data.settings.default_limit_usd} دولارًا يتوقف عنده المساعد ويصلك تنبيه.` });
      await onDone();
    } catch (e) { setState({ kind: "err", text: (e as Error).message, details: (e as { details?: string }).details }); }
  };
  const p = info[provider];
  const name = CLOUD.find((x) => x.key === provider)?.name;
  return (
    <div className="as-panel" aria-label="المساعد عبر خدمة سحابية">
      <div className="seg" role="radiogroup" aria-label="الخدمة">
        {CLOUD.map((x) => <button key={x.key} role="radio" aria-checked={provider === x.key} className={provider === x.key ? "on" : ""} onClick={() => { setProvider(x.key); setState({ kind: "idle" }); }}>{x.name}</button>)}
      </div>
      {current?.provider === provider && <span className="mu">مفعّل الآن بمفتاح ينتهي بـ {current.key_hint}. الصق مفتاحًا جديدًا لتغييره.</span>}
      <label className="fld">مفتاح {name}
        <PasswordInput className="inp" dir="ltr" autoComplete="off" value={key} placeholder="الصق المفتاح هنا"
          onChange={(e) => setKey(e.target.value)}
          onPaste={(e) => { const t = e.clipboardData.getData("text"); if (t.trim()) { e.preventDefault(); setKey(t.trim()); check(t); } }} />
      </label>
      <span className="mu">
        {p?.key_url && <a href={p.key_url} target="_blank" rel="noreferrer">من أين أحصل على المفتاح؟ ↗</a>}
        {" "}المفتاح يُحفظ مشفّرًا على هذا الجهاز ولا يظهر مرة أخرى. {p?.privacy ? `${p.privacy}.` : ""}
      </span>
      {provider === "gemini" && <div className="msg warn">في الفئة المجانية من Gemini قد تستعمل Google النصوص لتحسين خدماتها. لا ترسل عبرها وثائق حساسة.</div>}
      {state.kind === "busy" && <div className="msg" role="status">نتحقق من المفتاح ونختار نموذجًا مناسبًا…</div>}
      {state.kind === "ok" && <div className="msg ok" role="status">{state.text}</div>}
      {state.kind === "err" && <div className="msg err" role="alert">{state.text}{state.details && <details><summary>تفاصيل</summary><span dir="ltr">{state.details}</span></details>}</div>}
      <div className="as-actions"><button className="btn pri big" disabled={!key.trim() || state.kind === "busy"} onClick={() => check()}>تحقق وفعّل</button></div>
    </div>
  );
}

/** «جرّب الآن»: ادّعاء مثال، وجواب بكلمات بسيطة. */
function TryNow({ engineId, highlight }: { engineId: number; highlight: boolean }) {
  const [b, setB] = useState<Batch | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setErr(""); setB(null); setBusy(true);
    try {
      const r = await api<{ batch_id: number }>("/api/engines/runs", { method: "POST", body: { task: "classify_verdict", input: SAMPLE, mode: "single", engine_ids: [engineId] } });
      for (let i = 0; i < 600; i++) {
        const x = await api<Batch>(`/api/engines/batches/${r.batch_id}`);
        setB(x);
        if (x.status === "done") break;
        await new Promise((ok) => setTimeout(ok, 1000));
      }
    } catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  return (
    <div className={`as-try${highlight ? " hl" : ""}`}>
      <div className="as-try-head">
        <span><b>جرّب الآن</b> <span className="mu">بشائعة مثال: «{SAMPLE.claim}»</span></span>
        <button className="btn pri" disabled={busy} onClick={go}>{busy ? "المساعد يفكر…" : "جرّب الآن"}</button>
      </div>
      {err && <div className="msg err">{err}</div>}
      {b?.status === "done" && <PlainAnswer batch={b} />}
    </div>
  );
}

// ------------------------------------------------------------ اسأل المساعد

function AskCard({ data }: { data: EnginesPayload }) {
  const nav = useNavigate();
  const can = useCan();
  const st = data.settings;
  const enabled = data.engines.filter((e) => e.enabled);
  const [task, setTask] = useState<string>("classify_verdict");
  const [claim, setClaim] = useState("");
  const [text, setText] = useState("");
  const [compare, setCompare] = useState(st.mode === "multi" && enabled.length >= 2);
  const [est, setEst] = useState<{ max_total_usd: number; engines: { name: string; would_exceed: boolean }[] } | null>(null);
  const [err, setErr] = useState("");
  const [recent, setRecent] = useState<{ id: number; task: string; preview: string; created_at: string; mode: string }[]>([]);
  useEffect(() => { api<typeof recent>("/api/engines/batches").then(setRecent).catch(() => {}); }, []);
  const multiIds = st.multi_engine_ids.filter((i) => enabled.some((e) => e.id === i));
  const body = () => compare
    ? { task, input: task === "classify_verdict" ? { claim, text } : { text }, mode: "multi",
        engine_ids: multiIds.length >= 2 ? multiIds : enabled.map((e) => e.id), merge_engine_id: st.merge_engine_id }
    : { task, input: task === "classify_verdict" ? { claim, text } : { text }, mode: "single",
        engine_ids: st.task_engines[task] || st.default_engine_id ? undefined : enabled.slice(0, 1).map((e) => e.id) };
  const go = async () => {
    setErr("");
    try { const r = await api<{ batch_id: number }>("/api/engines/runs", { method: "POST", body: body() }); nav(`/engines/batch/${r.batch_id}`); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="cols">
      <div className="grow">
        <section className="card" aria-labelledby="ask-h">
          <h2 id="ask-h">اسأل المساعد</h2>
          <div className="seg as-tasks" role="radiogroup" aria-label="ماذا تريد؟">
            {TASKS.map((t) => <button key={t.key} role="radio" aria-checked={task === t.key} className={task === t.key ? "on" : ""} onClick={() => setTask(t.key)}>{t.name}</button>)}
          </div>
          {task === "classify_verdict" && <label className="fld">الشائعة<input className="inp" value={claim} onChange={(e) => setClaim(e.target.value)} placeholder="اكتب الشائعة كما يتداولها الناس" /></label>}
          <label className="fld">{task === "classify_verdict" ? "النص أو الأدلة المتاحة" : "النص"}
            <textarea className="inp" rows={6} style={{ height: "auto", padding: 10, lineHeight: 1.8 }} value={text} onChange={(e) => setText(e.target.value)}
              placeholder={task === "classify_verdict" ? "الصق المنشور وما وجدته من أدلة" : "الصق النص هنا"} />
          </label>
          {enabled.length >= 2 && (
            <label className="chk"><input type="checkbox" checked={compare} onChange={(e) => { setCompare(e.target.checked); setEst(null); }} />
              قارن عدة محركات <span className="mu">— يسأل أكثر من محرك ويعرض لك أين اتفقوا وأين اختلفوا</span></label>
          )}
          {est && can("engines.manage") && (
            <div className={`msg ${est.engines.some((x) => x.would_exceed) ? "err" : "ok"}`}>
              أقصى كلفة متوقعة لهذا السؤال: {moneyAr(est.max_total_usd)}.
              {est.engines.filter((x) => x.would_exceed).map((x) => <div key={x.name}>«{x.name}» بلغ حد إنفاقه الشهري ولن يعمل.</div>)}
            </div>
          )}
          {err && <div className="msg err">{err}</div>}
          <div className="tabs">
            <button className="btn pri big" disabled={!(text.trim() || claim.trim())} onClick={go}>اسأل المساعد</button>
            {compare && can("engines.manage") && <button className="btn" onClick={async () => { try { setEst(await api("/api/engines/estimate", { method: "POST", body: body() })); } catch (e) { setErr((e as Error).message); } }}>كم سيكلف؟</button>}
          </div>
          <span className="mu">الاقتراح للاستئناس. لا يُعتمد شيء حتى تقرر أنت.</span>
        </section>
      </div>
      <div className="side">
        <section className="card">
          <h2>أسئلتك الأخيرة</h2>
          {!recent.length && <span className="mu">لا شيء بعد.</span>}
          {recent.slice(0, 12).map((r) => (
            <div key={r.id} className="row">
              <span className="f"><Link to={`/engines/batch/${r.id}`} className="clamp2">{r.preview || taskName(r.task)}</Link>
                <span className="mu">{taskName(r.task)}{r.mode === "multi" ? " · مقارنة" : ""} · {fmtDateTimeAr(r.created_at)}</span></span>
            </div>
          ))}
        </section>
      </div>
    </div>
  );
}

// ------------------------------------------------------------ خيارات متقدمة

const PRESETS: Record<string, { provider: string; name: string; model: string; base_url?: string; price_in?: number; price_out?: number; note?: string }> = {
  claude: { provider: "anthropic", name: "Claude", model: "" },
  gemini: { provider: "gemini", name: "Gemini Flash", model: "", note: "انتبه: الطبقة المجانية من Gemini قد تستخدم الطلبات لتحسين منتجات Google. لا ترسل عبرها وثائق حساسة." },
  openai: { provider: "openai", name: "OpenAI", model: "" },
  ollama: { provider: "ollama", name: "Qwen محلي", model: "", base_url: "http://127.0.0.1:11434/v1", note: "يعمل على جهازك عبر برنامج Ollama؛ النص لا يغادر الجهاز. شغّل Ollama ثم اجلب النماذج المحمّلة فيه." },
  compatible: { provider: "openai_compatible", name: "", model: "", base_url: "" },
};
type Draft = { id?: number; name: string; provider: string; model: string; base_url: string; api_key: string; price_in: string; price_out: string; monthly_limit_usd: string; enabled: boolean; note?: string;
  /** catalog: ملأتها «قائمة الأسعار العامة»؛ manual: أدخلها المدير (تغلب دائمًا) */
  price_source?: string; price_date?: string; context?: number | null; output?: number | null };
const emptyDraft: Draft = { name: "", provider: "anthropic", model: "", base_url: "", api_key: "", price_in: "", price_out: "", monthly_limit_usd: "", enabled: true };
type CatalogRow = { name: string; in: number | null; out: number | null; context: number | null; output: number | null; date: string; knowledge?: string };
const tokensAr = (n?: number | null) => (n ? (n >= 1_000_000 ? `${(Math.round(n / 100_000) / 10).toLocaleString("ar")} مليون رمز` : `${Math.round(n / 1000).toLocaleString("ar")} ألف رمز`) : "");

/** سطر مصدر السعر: «من قائمة الأسعار العامة، بتاريخ …» أو «أدخلها المدير». */
export function PriceSource({ source, date }: { source?: string; date?: string }) {
  if (source === "catalog") return <span className="mu" style={{ fontSize: 12 }} data-price-source="catalog">من قائمة الأسعار العامة، بتاريخ {fmtDateAr(date)}</span>;
  if (source === "manual") return <span className="mu" style={{ fontSize: 12 }} data-price-source="manual">أدخلها المدير</span>;
  return null;
}

type PriceInfo = { date: string; fetched: boolean; models: number; url: string; default_url: string; source: { commit?: string; license?: string; url?: string } };

/** «قائمة الأسعار العامة»: أسعار النماذج وحدودها من models.dev. نسخة مضمّنة، وتحديثها بضغطة المدير فقط. */
function PriceList() {
  const can = useCan();
  const [p, setP] = useState<PriceInfo | null>(null);
  const [url, setUrl] = useState("");
  const [msg, setMsg] = useState<{ kind: "ok" | "err" | "warn"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<PriceInfo>("/api/engines/prices").then((x) => { setP(x); setUrl(x.url); }).catch(() => {}); }, []);
  if (!p) return null;
  const sys = can("system.manage");
  const refresh = async () => {
    setBusy(true); setMsg(null);
    try {
      const x = await api<PriceInfo>("/api/engines/prices/refresh", { method: "POST", body: { url } });
      setP(x); setMsg({ kind: "ok", text: `حُدّثت قائمة الأسعار: ${x.models.toLocaleString("ar")} نموذجًا، بتاريخ ${fmtDateAr(x.date)}.` });
    } catch (e) {
      const d = (e as ApiError).data as { catalog?: PriceInfo } | undefined;
      if (d?.catalog) setP(d.catalog);
      setMsg({ kind: "warn", text: (e as Error).message });
    } finally { setBusy(false); }
  };
  return (
    <section className="card" data-price-list>
      <h2>قائمة الأسعار العامة</h2>
      <span className="mu">حين تختار نموذجًا يُملأ سعره وحدّ النص الذي يقبله من هذه القائمة، وما تكتبه أنت يغلب. يحمل البرنامج نسخة منها فيعمل دون إنترنت.</span>
      <span>{p.fetched ? "نسخة حدّثها المدير" : "النسخة المضمّنة مع البرنامج"}: {p.models.toLocaleString("ar")} نموذجًا، بتاريخ {fmtDateAr(p.date)}.
        <span className="mu" style={{ fontSize: 12 }}> المصدر: models.dev (رخصة MIT).</span></span>
      {sys ? (
        <form onSubmit={(e) => { e.preventDefault(); refresh(); }} style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <label className="fld">عنوان القائمة<input className="inp" dir="ltr" value={url} onChange={(e) => setUrl(e.target.value)} placeholder={p.default_url} /></label>
          <div className="tabs">
            <button className="btn sm pri" disabled={busy} data-price-refresh>{busy ? "نجلب القائمة…" : "حدّث قائمة الأسعار"}</button>
            {p.fetched && <button type="button" className="btn sm" disabled={busy} onClick={async () => { const x = await api<PriceInfo>("/api/engines/prices/reset", { method: "POST" }); setP(x); setMsg({ kind: "ok", text: "عدنا إلى القائمة المضمّنة مع البرنامج." }); }}>العودة إلى القائمة المضمّنة</button>}
          </div>
          <span className="mu" style={{ fontSize: 12 }}>لا يتصل البرنامج بهذا العنوان إلا حين تضغط الزر، ولا يرسل أي بيانات عنك أو عن مؤسستك.</span>
        </form>
      ) : <span className="mu" style={{ fontSize: 12 }}>يحدّثها مدير النظام.</span>}
      {msg && <div className={`msg ${msg.kind}`} role="status">{msg.text}</div>}
    </section>
  );
}

function SettingsPage({ data, reload }: { data: EnginesPayload; reload: () => Promise<void> }) {
  const money_ok = useCan()("engines.manage");  // الكلفة والإنفاق لمن يدير المحركات فقط
  const [params] = useSearchParams();
  const [info, setInfo] = useState<Record<string, ProviderInfo>>({});
  useEffect(() => { api<{ providers: Record<string, ProviderInfo> }>("/api/engines/catalog").then((c) => setInfo(c.providers)).catch(() => {}); }, []);
  const st = data.settings;
  const [draft, setDraft] = useState<Draft | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [tests, setTests] = useState<Record<number, string>>({});
  const [models, setModels] = useState<{ id: string; label: string }[]>([]);
  const [modelsErr, setModelsErr] = useState("");
  const [loadingModels, setLoadingModels] = useState(false);
  const openDraft = (d: Draft | null) => { setDraft(d); setModels([]); setModelsErr(""); };
  // اختيار نموذج: سعره وحدوده من «قائمة الأسعار العامة» (ما أدخله المدير يبقى)
  const lookupKey = draft ? `${draft.provider}|${draft.model}|${draft.base_url}` : "";
  useEffect(() => {
    if (!draft || !draft.model || draft.provider === "ollama" || draft.provider === "local" || draft.provider === "fake") return;
    const t = window.setTimeout(() => {
      api<{ found: boolean; model: CatalogRow | null }>(`/api/engines/prices/lookup?provider=${encodeURIComponent(draft.provider)}&model=${encodeURIComponent(draft.model)}&base_url=${encodeURIComponent(draft.base_url)}`)
        .then((r) => setDraft((d) => {
          if (!d || `${d.provider}|${d.model}|${d.base_url}` !== lookupKey) return d;
          if (!r.found || !r.model) return { ...d, context: null, output: null, ...(d.price_source === "catalog" ? { price_in: "", price_out: "", price_source: "" } : {}) };
          const m = r.model;
          const fill = d.price_source !== "manual" || (!d.price_in && !d.price_out);
          return { ...d, context: m.context, output: m.output,
            ...(fill && m.in !== null && m.out !== null ? { price_in: String(m.in), price_out: String(m.out), price_source: "catalog", price_date: m.date } : {}) };
        })).catch(() => {});
    }, 400);
    return () => window.clearTimeout(t);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lookupKey]);
  // «أضف هذا المحرك» من المكتبة يفتح النموذج مملوءًا بالمزوّد المختار
  const preset = params.get("preset");
  useEffect(() => {
    const p = preset ? PRESETS[preset] : undefined;
    if (p) setDraft({ ...emptyDraft, ...p, base_url: p.base_url ?? "", price_in: p.price_in?.toString() ?? "", price_out: p.price_out?.toString() ?? "" });
  }, [preset]);
  const fetchModels = async () => {
    if (!draft) return;
    setModelsErr(""); setLoadingModels(true);
    try {
      const r = await api<{ models: { id: string; label: string }[] }>("/api/engines/models", { method: "POST",
        body: { provider: draft.provider, api_key: draft.api_key || null, base_url: draft.base_url, engine_id: draft.id ?? null } });
      setModels(r.models);
      if (!draft.model && r.models.length) setDraft({ ...draft, model: r.models[0].id });
    } catch (e) { setModelsErr((e as Error).message); setModels([]); }
    finally { setLoadingModels(false); }
  };
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    try { await fn(); await reload(); setMsg({ kind: "ok", text: ok }); } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  };
  const save = (c: Partial<typeof st>) => run(() => api("/api/engines/settings/current", { method: "PUT", body: c }), "حُفظ الإعداد.");
  const role = (e: EngineT) => [
    st.mode === "single" && st.default_engine_id === e.id && "الأساسي",
    st.mode === "multi" && st.multi_engine_ids.includes(e.id) && "مشارك في المقارنة",
    st.merge_engine_id === e.id && "يدمج الأجوبة",
    Object.entries(st.task_engines).filter(([, id]) => id === e.id).map(([k]) => taskName(k)).join("، "),
  ].filter(Boolean).join(" + ") || "—";
  const numOrNull = (s: string) => (s.trim() === "" ? null : Number(s));
  const submit = () => draft && run(async () => {
    const body = { name: draft.name, provider: draft.provider, model: draft.model, base_url: draft.base_url, enabled: draft.enabled,
      price_in: numOrNull(draft.price_in), price_out: numOrNull(draft.price_out), monthly_limit_usd: numOrNull(draft.monthly_limit_usd),
      price_source: draft.price_source === "catalog" ? "catalog" : "manual",
      ...(draft.api_key ? { api_key: draft.api_key } : {}) };
    await api(draft.id ? `/api/engines/${draft.id}` : "/api/engines", { method: draft.id ? "PUT" : "POST", body });
    openDraft(null);
  }, "حُفظ المحرك. المفتاح محفوظ مشفّرًا ولا يظهر مرة أخرى.");

  return (
    <div className="cols">
      <div className="grow">
        <section className="card">
          <h2>خيارات متقدمة</h2>
          <span className="mu">لمن يدير المساعد: عدة محركات معًا، محرك لكل مهمة، العناوين والمزوّدات المتوافقة، الأسعار وحدود الإنفاق. الإعداد العادي لا يحتاج شيئًا من هنا.</span>
          <div className="tabs"><Link className="btn sm" to="/engines/library">مكتبة المحركات</Link></div>
        </section>
        {msg && <div className={`msg ${msg.kind}`} role="status">{msg.text}</div>}
        <section className="card">
          <h2>وضع التشغيل</h2>
          <div className="seg" role="group" aria-label="وضع التشغيل">
            <button className={st.mode === "single" ? "on" : ""} aria-pressed={st.mode === "single"} onClick={() => save({ mode: "single" })}>محرك واحد</button>
            <button className={st.mode === "multi" ? "on" : ""} aria-pressed={st.mode === "multi"} onClick={() => save({ mode: "multi" })}>عدة محركات + دمج</button>
          </div>
          <span className="mu">في «عدة محركات» يجيب كل محرك وحده، ثم يقترح محرك الدمج جوابًا واحدًا. أي خلاف، صغيرًا أو كبيرًا، يُعرض عليك والقرار لك.</span>
        </section>
        <section className="card">
          <h2>المحركات</h2>
          <div className="tw"><table>
            <thead><tr><th>المحرك</th><th>النوع</th><th>الحالة</th>{money_ok && <th>الإنفاق هذا الشهر</th>}<th>اتفاقه مع قراراتكم</th><th>دوره</th><th></th></tr></thead>
            <tbody>{data.engines.map((e) => (
              <tr key={e.id}>
                <td><b>{e.name}</b><br /><span className="mu" dir="ltr">{e.model}</span>
                  {money_ok && !e.local && <><br /><PriceSource source={e.price_source} date={e.price_date} /></>}</td>
                <td>{e.local ? "على الجهاز · مجاني" : "سحابي"}</td>
                <td>{!e.enabled ? <span className="pill p-n">متوقف</span> : !e.local && !e.has_key ? <span className="pill p-warn">ينقصه المفتاح</span> : <span className="pill p-ok">جاهز</span>}
                  {tests[e.id] && <><br /><span className="mu">{tests[e.id]}</span></>}</td>
                {money_ok && <td>{e.local ? "مجاني" : `${money(e.spent_usd)} من ${money(e.effective_limit_usd)}`}</td>}
                <td>{pct(e.agreement)}{e.decisions ? <span className="mu"> ({e.decisions})</span> : null}</td>
                <td>{role(e)}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <button className="btn sm" onClick={() => openDraft({ id: e.id, name: e.name, provider: e.provider, model: e.model, base_url: e.base_url, api_key: "", price_in: e.price_in?.toString() ?? "", price_out: e.price_out?.toString() ?? "", monthly_limit_usd: e.monthly_limit_usd?.toString() ?? "", enabled: e.enabled, price_source: e.price_source || (e.price_in != null ? "manual" : ""), price_date: e.price_date, context: e.limits?.context, output: e.limits?.output })}>تعديل</button>{" "}
                  <button className="btn sm" onClick={async () => { const r = await api<{ ok: boolean; error?: string; model_version?: string }>(`/api/engines/${e.id}/test`, { method: "POST" }); setTests({ ...tests, [e.id]: r.ok ? `يعمل · ${r.model_version}` : r.error ?? "لم يعمل" }); }}>اختبار</button>
                </td>
              </tr>))}
            </tbody>
          </table></div>
        </section>
        <section className="card">
          <h2>الأدوار</h2>
          <div className="g4">
            <label className="fld">المحرك الأساسي (محرك واحد)
              <select className="inp" value={st.default_engine_id ?? ""} onChange={(e) => save({ default_engine_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">—</option>{data.engines.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
              </select></label>
            <label className="fld">محرك الدمج
              <select className="inp" value={st.merge_engine_id ?? ""} onChange={(e) => save({ merge_engine_id: e.target.value ? Number(e.target.value) : null })}>
                <option value="">دون دمج</option>{data.engines.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
              </select></label>
            <label className="fld">حد الإنفاق الشهري لكل محرك مدفوع (دولار)
              <input className="inp" type="number" min={0} step="1" defaultValue={st.default_limit_usd} onBlur={(e) => save({ default_limit_usd: Number(e.target.value) })} /></label>
          </div>
          <fieldset style={{ border: "none", padding: 0, margin: 0 }}><legend className="mu">المحركات التي تُسأل معًا في «عدة محركات»</legend>
            <div className="tabs">{data.engines.map((e) => (
              <label key={e.id} className="chk"><input type="checkbox" checked={st.multi_engine_ids.includes(e.id)}
                onChange={(x) => save({ multi_engine_ids: x.target.checked ? [...st.multi_engine_ids, e.id] : st.multi_engine_ids.filter((i) => i !== e.id) })} />{e.name}</label>
            ))}</div>
          </fieldset>
          <fieldset style={{ border: "none", padding: 0, margin: 0 }}><legend className="mu">محرك لكل مهمة (فارغ = الأساسي)</legend>
            <div className="g4">{TASKS.map((t) => (
              <label key={t.key} className="fld">{t.short}
                <select className="inp" value={st.task_engines[t.key] ?? ""} onChange={(e) => {
                  const next = { ...st.task_engines };
                  if (e.target.value) next[t.key] = Number(e.target.value); else delete next[t.key];
                  save({ task_engines: next });
                }}>
                  <option value="">الأساسي</option>{data.engines.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
                </select></label>
            ))}</div>
          </fieldset>
          <span className="mu">عند بلوغ الحد يتوقف المحرك المدفوع ويصلك تنبيه، وتستمر المحركات التي على الجهاز.</span>
        </section>
        {!!data.accuracy.length && (
          <section className="card">
            <h2>دقة المحركات حسب المهمة</h2>
            <span className="mu">كم مرة وافق اقتراح المحرك قراركم النهائي. للاستئناس لا للقرار.</span>
            <div className="tw"><table><thead><tr><th>المحرك</th><th>المهمة</th><th>الاتفاق</th><th>عدد القرارات</th></tr></thead>
              <tbody>{data.accuracy.map((a, i) => <tr key={i}><td>{a.engine}</td><td>{taskName(a.task)}</td><td>{pct(a.rate)}</td><td>{a.total}</td></tr>)}</tbody></table></div>
          </section>
        )}
        <EngineAccuracy />
      </div>
      <div className="side">
        <section className="card">
          <h2>{draft?.id ? "تعديل محرك" : "إضافة محرك"}</h2>
          {!draft ? (<>
            <span className="mu">قبل الاختيار: «مكتبة المحركات» تشرح كل محرك ومتطلباته وكلفته، وفيها النماذج المجانية التي تعمل على الجهاز.</span>
            <div className="tabs">
              {Object.entries({ claude: "Claude", gemini: "Gemini", openai: "OpenAI", ollama: "برنامج Ollama", compatible: "مزوّد متوافق" }).map(([k, l]) => (
                <button key={k} className="btn sm" onClick={() => { const p = PRESETS[k]; openDraft({ ...emptyDraft, ...p, base_url: p.base_url ?? "", price_in: p.price_in?.toString() ?? "", price_out: p.price_out?.toString() ?? "" }); }}>{l}</button>
              ))}
            </div></>
          ) : (
            <form onSubmit={(e) => { e.preventDefault(); submit(); }} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {info[draft.provider] && !draft.id && <ProviderCard p={info[draft.provider]} compact />}
              {draft.note && <div className="msg warn">{draft.note}</div>}
              <label className="fld">الاسم<input className="inp" required value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label>
              {(draft.provider === "openai_compatible" || draft.provider === "ollama") && (
                <label className="fld">عنوان الخدمة<input className="inp" dir="ltr" required value={draft.base_url} onChange={(e) => setDraft({ ...draft, base_url: e.target.value })} placeholder="https://…/v1" /></label>
              )}
              {draft.provider !== "ollama" && (
                <label className="fld">المفتاح {draft.id && <span className="mu">(اتركه فارغًا لإبقاء الحالي)</span>}
                  <PasswordInput className="inp" dir="ltr" autoComplete="off" value={draft.api_key} onChange={(e) => setDraft({ ...draft, api_key: e.target.value })} /></label>
              )}
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                <button type="button" className="btn sm" disabled={loadingModels || (draft.provider !== "ollama" && !draft.api_key && !draft.id)} onClick={fetchModels}>
                  {loadingModels ? "نجلب القائمة…" : "اعرض النماذج المتاحة لهذا المفتاح"}
                </button>
                {modelsErr && <div className="msg err">{modelsErr}</div>}
                {models.length > 0 ? (
                  <label className="fld">النموذج ({models.length})
                    <select className="inp" dir="ltr" value={draft.model} onChange={(e) => setDraft({ ...draft, model: e.target.value })}>
                      {!models.some((m) => m.id === draft.model) && draft.model && <option value={draft.model}>{draft.model}</option>}
                      {models.map((m) => <option key={m.id} value={m.id}>{m.label === m.id ? m.id : `${m.label} — ${m.id}`}</option>)}
                    </select>
                  </label>
                ) : (
                  <label className="fld">اسم النموذج <span className="mu">اعرض القائمة أو اكتبه</span>
                    <input className="inp" dir="ltr" required value={draft.model} onChange={(e) => setDraft({ ...draft, model: e.target.value })} /></label>
                )}
              </div>
              {draft.provider !== "ollama" && (
                <div className="g4" style={{ gridTemplateColumns: "1fr 1fr" }}>
                  <label className="fld">سعر المُدخل (دولار لكل مليون رمز)<input className="inp" type="number" min={0} step="any" value={draft.price_in} onChange={(e) => setDraft({ ...draft, price_in: e.target.value, price_source: "manual" })} /></label>
                  <label className="fld">سعر الناتج<input className="inp" type="number" min={0} step="any" value={draft.price_out} onChange={(e) => setDraft({ ...draft, price_out: e.target.value, price_source: "manual" })} /></label>
                </div>
              )}
              {draft.provider !== "ollama" && <PriceSource source={draft.price_source} date={draft.price_date} />}
              {draft.provider !== "ollama" && !!draft.context && <span className="mu" style={{ fontSize: 12 }} data-context-limit>يقبل هذا النموذج نصًا حتى {tokensAr(draft.context)}{draft.output ? `، ويكتب حتى ${tokensAr(draft.output)}` : ""}. النص الأطول لا يُرسل إليه.</span>}
              {draft.provider !== "ollama" && <label className="fld">حد الإنفاق الشهري (دولار) <span className="mu">فارغ = الافتراضي</span><input className="inp" type="number" min={0} step="any" value={draft.monthly_limit_usd} onChange={(e) => setDraft({ ...draft, monthly_limit_usd: e.target.value })} /></label>}
              <label className="chk"><input type="checkbox" checked={draft.enabled} onChange={(e) => setDraft({ ...draft, enabled: e.target.checked })} />يعمل</label>
              <div className="tabs">
                <button className="btn pri">حفظ</button>
                <button type="button" className="btn" onClick={() => openDraft(null)}>إلغاء</button>
                {draft.id && <button type="button" className="btn danger" onClick={async () => { if (await askConfirm({ message: `حذف «${draft.name}»؟ تبقى الأجوبة السابقة محفوظة.`, ok: "احذف المحرك", danger: true })) run(async () => { await api(`/api/engines/${draft.id}`, { method: "DELETE" }); openDraft(null); }, "حُذف المحرك."); }}>حذف</button>}
              </div>
            </form>
          )}
          <span className="mu">المفاتيح تُحفظ مشفّرة، ولا تُكتب في أي محادثة.</span>
        </section>
        <PriceList />
      </div>
    </div>
  );
}
