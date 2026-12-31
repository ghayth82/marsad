import { useEffect, useState } from "react";
import { QuickLock } from "../components/QuickLock";
import { PasswordInput } from "../ui/PasswordInput";
import QRCode from "qrcode";
import { useSearchParams } from "react-router-dom";
import { api, DEFAULT_APPEARANCE, type Appearance, type Prefs } from "../api";
import { DASHBOARD_CARDS } from "./Dashboard";
import { useSession } from "../session";
import { countAr, fmtDateAr, fmtDateTimeAr } from "../lib/i18n";
import { ShareTokens } from "../components/ShareTokens";
import { bigModeChanges } from "../components/AppBanners";
import { MyAssistantRules } from "./agents/MyAssistantRules";
import { isLearner } from "../nav";
import { PrefFold } from "../components/PrefFold";

/** الأنماط الثلاثة للواجهة (لوحة التصميم). «أ» داكن دائمًا. */
export const PATTERNS: [Prefs["pattern"], string, string][] = [
  ["c", "ج: مساحة التحقيق", "رمادي هادئ بقائمة داكنة (الافتراضي)"],
  ["b", "ب: تحريري فاتح", "ورقي فاتح بلون أزرق، كصفحة صحيفة"],
  ["a", "أ: غرفة الأخبار الليلية", "داكن دائمًا بلون كهرماني، للعمل الليلي"],
];

/** للمدير: النمط الذي يبدأ به من لم يختر نمطه. */
function DefaultPattern() {
  const { me } = useSession();
  const [v, setV] = useState<string | null>(null);
  const [m, setM] = useState("");
  const admin = !!me && ["users.manage", "system.manage"].some((x) => me.access.effective.includes(x));
  useEffect(() => { if (admin) api<{ pattern: string }>("/api/ui-default").then((r) => setV(r.pattern)).catch(() => setV(null)); }, [admin]);
  if (!admin || v === null) return null;
  return (
    <label className="fld" data-default-pattern>للمدير: النمط الافتراضي لكل مستخدم لم يختر نمطه
      <select className="inp" value={v} onChange={async (e) => {
        const pattern = e.target.value;
        try { await api("/api/admin/ui-default", { method: "PUT", body: { pattern } }); setV(pattern); setM("حُفظ. من اختار نمطه بنفسه يبقى عليه."); }
        catch (x) { setM((x as Error).message); }
      }}>{PATTERNS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select>
      {m && <span className="mu" role="status">{m}</span>}
    </label>
  );
}

const ACCENTS: [Appearance["accent"], string, string][] = [
  ["teal", "أخضر مزرق (الافتراضي)", "#0F766E"], ["blue", "أزرق", "#1F4FD1"], ["indigo", "نيلي", "#4F46E5"],
  ["purple", "بنفسجي", "#7E22CE"], ["graphite", "رمادي داكن", "#334155"],
];

/** الاسم الظاهر: يكتبه المستخدم بنفسه، ويظهر في الشهادة وقوائم الصف وسجل العمل. */
function NameCard() {
  const { me, setMe } = useSession();
  const [name, setName] = useState(me?.full_name ?? "");
  const [m, setM] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  if (!me) return null;
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setM(null); setBusy(true);
    try { setMe(await api<typeof me>("/api/me/name", { method: "PUT", body: { full_name: name } })); setM({ kind: "ok", text: "حُفظ اسمك." }); }
    catch (x) { setM({ kind: "err", text: (x as Error).message }); }
    finally { setBusy(false); }
  };
  return (
    <form className="card" id="name" aria-labelledby="nm-h" onSubmit={save}>
      <h2 id="nm-h">اسمي</h2>
      <span className="mu" style={{ fontSize: 14 }}>{isLearner(me.access, me.preferences.view_as_role)
        ? "اسمك الكامل كما تريد أن يظهر في الشهادة وقوائم الصف وسجل العمل."
        : "اسمك الكامل كما يراه زملاؤك، وفي سجل العمل."}</span>
      {!me.full_name && <div className="msg" role="note">لم تكتب اسمك بعد، فيظهر بدلًا منه جزء من بريدك.</div>}
      <label className="fld">الاسم الكامل<input className="inp" value={name} maxLength={200} autoComplete="name" onChange={(e) => setName(e.target.value)} /></label>
      <button className="btn pri" style={{ alignSelf: "flex-start" }} disabled={busy || name.trim().length < 2 || name.trim() === me.full_name}>{busy ? "يُحفظ…" : "احفظ الاسم"}</button>
      {m && <div className={`msg ${m.kind}`} role="status">{m.text}</div>}
    </form>
  );
}

export function Preferences() {
  const { me, savePrefs, logout, refresh, setMe } = useSession();
  const [params] = useSearchParams();
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  if (!me) return null;
  const p = me.preferences;

  const save = async (c: Partial<Prefs>) => {
    setMsg(null);
    try { await savePrefs(c); setMsg({ kind: "ok", text: "حُفظ. يتبعك هذا الاختيار إلى أي جهاز تدخل منه." }); }
    catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  };
  const a = { ...DEFAULT_APPEARANCE, ...(p.appearance ?? {}) };
  // تغيير المظهر أو الوضع لا يفرض نمطًا: النمط اختيار مستقل للمستخدم
  const ap = (c: Partial<Appearance>) => save({ appearance: c as Appearance });
  const reset = async () => {
    const prefs = await api<Prefs>("/api/me/preferences", { method: "DELETE" });
    setMe({ ...me, preferences: prefs });
    setMsg({ kind: "ok", text: "عادت واجهتك إلى ما حدده المدير لدورك." });
  };
  // بطاقات الرئيسية لما يستطيعه الدور فقط
  const perms = new Set(me.access.effective);
  const CARD_NEEDS: Record<string, string[]> = {
    engine_costs: ["engines.manage"], pending_approvals: ["verdicts.approve", "stories.approve", "ratings.approve"],
    my_cases: ["cases.create", "stories.write", "stories.approve"], training: ["training.participate", "training.manage"],
    my_tasks: ["claims.create", "verdicts.propose", "cases.create"], sources_status: ["sources.view", "sources.manage"],
    new_rumors: ["claims.create", "verdicts.approve", "monitor.view"], rising_stories: ["monitor.view"], daily_brief: ["monitor.view"],
  };
  const usable = (k: string) => !CARD_NEEDS[k] || CARD_NEEDS[k].some((x) => perms.has(x));
  const toggleCard = (k: string) =>
    save({ dashboard: p.dashboard.includes(k) ? p.dashboard.filter((x) => x !== k) : [...p.dashboard, k] });
  const move = (k: string, d: -1 | 1) => {
    const arr = [...p.dashboard];
    const i = arr.indexOf(k), j = i + d;
    if (j < 0 || j >= arr.length) return;
    [arr[i], arr[j]] = [arr[j], arr[i]];
    save({ dashboard: arr });
  };

  return (
    <div className="cols">
      <div className="grow">
        {params.get("welcome") && <div className="msg ok">أهلًا بك. اختر مظهر واجهتك؛ يمكنك تغييره متى شئت من هنا.</div>}
        {msg && <div className={`msg ${msg.kind}`} role="status">{msg.text}</div>}
        <NameCard />
        {/* أقسام تُطوى (r2 P3-7): الصفحة كانت 7000 بكسل على الهاتف */}
        <PrefFold k="look" title="المظهر" hint="الخط والألوان والنمط و«واجهة كبيرة وبسيطة»" defaultOpen={!!params.get("welcome")}>
        <section className="card" aria-labelledby="ap-h">
          <h2 id="ap-h">مظهر الواجهة</h2>
          <span className="mu">يخصك وحدك، ويتبعك إلى أي جهاز تدخل منه. يتغير المثال أدناه فورًا.</span>
          <div className="ap-sample" aria-label="مثال">
            <b style={{ fontSize: "calc(18px * var(--read-scale,1))" }}>وزير الطاقة: لا رفع لأسعار المحروقات هذا الشهر</b>
            <p className="reader-text" style={{ margin: "6px 0 0", maxWidth: "var(--read-width)" }}>
              أكد وزير الطاقة في مؤتمر صحفي اليوم أن الحكومة لن ترفع أسعار المحروقات خلال تشرين الثاني، وأن اللجنة ستراجع الأسعار العالمية مطلع الشهر المقبل. (نص تجريبي)
            </p>
            <div style={{ display: "flex", gap: 6, marginTop: 8 }}><button className="btn sm pri" type="button">زر رئيسي</button><a href="#ap-h">رابط</a></div>
          </div>
          <div className="g4">
            <label className="fld">نمط الواجهة
              <select className="inp" aria-label="نمط الواجهة" value={p.pattern} data-pattern-select
                onChange={(e) => save({ pattern: e.target.value as Prefs["pattern"], ...(e.target.value === "a" && p.theme === "light" ? { theme: "system" as const } : {}) })}>
                {PATTERNS.map(([k, t]) => <option key={k} value={k}>{t}</option>)}
              </select>
              <span className="mu">{PATTERNS.find(([k]) => k === p.pattern)?.[2]}</span>
            </label>
            <label className="fld">الوضع
              <select className="inp" aria-label="الوضع" value={p.pattern === "a" && p.theme === "system" ? "dark" : p.theme} onChange={(e) => save({ theme: e.target.value as Prefs["theme"] })}>
                <option value="light">فاتح</option>
                <option value="dark">داكن</option>
                <option value="system">حسب جهازي (يتبع إعداد ويندوز)</option>
              </select>
            </label>
            <label className="fld">اللغة
              <select className="inp" aria-label="اللغة" value={p.language} onChange={(e) => save({ language: e.target.value as Prefs["language"] })}>
                <option value="ar">العربية</option>
                <option value="en">English (القوائم فقط — تجريبي)</option>
              </select>
              {p.language === "en" && <span className="mu">الترجمة الإنجليزية تشمل القوائم والعناوين فقط؛ محتوى الصفحات يبقى بالعربية.</span>}
            </label>
            <DefaultPattern />
          </div>
          <label className="chk" data-big-pref><input type="checkbox" checked={!!a.big}
            onChange={(e) => save(bigModeChanges(e.target.checked) as unknown as Partial<Prefs>)} />
            <span><b>واجهة كبيرة وبسيطة</b>: خط أكبر (130٪)، عربية ميسّرة، تباين عالٍ، أزرار أكبر، وتُطوى اللوحات الثانوية. تجده أيضًا في قائمة حسابك أعلى الصفحة.</span></label>
          <label className="chk" data-guided-pref><input type="checkbox" checked={!!p.guided} onChange={(e) => save({ guided: e.target.checked })} />
            <span><b>أفضّل الخطوات المرقّمة</b>: بطاقات «ماذا تريد أن تفعل؟» في الرئيسية تفتح «وضع المهمة» خطوة بخطوة.</span></label>

          <h3>الخط</h3>
          <div className="g4">
            <label className="fld">حجم خط الواجهة كلها: {Math.round(p.font_scale * 100)}٪
              <input type="range" aria-label="حجم خط الواجهة" min={0.8} max={1.6} step={0.05} value={p.font_scale} onChange={(e) => save({ font_scale: Number(e.target.value) })} />
            </label>
            <label className="fld">نوع الخط
              <select className="inp" aria-label="نوع الخط" value={a.font} onChange={(e) => ap({ font: e.target.value as Appearance["font"] })}>
                <option value="noto">نوتو سانس: واضح للعمل اليومي</option>
                <option value="naskh">نوتو نسخ: خط الصحف والكتب</option>
                <option value="plex">بلكس: عصري ومضغوط</option>
                <option value="readex">ريدكس: عريض وسهل على الشاشات</option>
              </select>
            </label>
            <label className="fld">تباعد الأسطر في النصوص
              <select className="inp" aria-label="تباعد الأسطر" value={a.leading} onChange={(e) => ap({ leading: e.target.value as Appearance["leading"] })}>
                <option value="normal">عادي</option>
                <option value="comfy">مريح</option>
                <option value="wide">واسع</option>
              </select>
            </label>
          </div>

          <h3>قراءة الأخبار</h3>
          <div className="g4">
            <label className="fld">حجم نص الخبر وحده: {Math.round(a.read_scale * 100)}٪
              <input type="range" aria-label="حجم نص الخبر" min={0.8} max={1.8} step={0.05} value={a.read_scale} onChange={(e) => ap({ read_scale: Number(e.target.value) })} />
              <span className="mu">يكبّر الخبر في القارئ دون تكبير القوائم والأزرار.</span>
            </label>
            <label className="fld">عرض عمود الخبر (في ملء الشاشة والصفحة المستقلة)
              <select className="inp" aria-label="عرض عمود الخبر" value={a.read_width} onChange={(e) => ap({ read_width: e.target.value as Appearance["read_width"] })}>
                <option value="narrow">ضيق: أسطر قصيرة أريح للعين</option>
                <option value="medium">متوسط</option>
                <option value="full">بعرض الشاشة</option>
              </select>
            </label>
          </div>

          <h3>الألوان</h3>
          <div className="g4">
            <div className="fld">لون الأزرار والروابط
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }} role="group" aria-label="لون التمييز">
                {ACCENTS.map(([k, label, color]) => (
                  <button key={k} type="button" className="swatch" style={{ background: color }} aria-pressed={a.accent === k}
                    title={label} aria-label={label} onClick={() => ap({ accent: k })} />
                ))}
              </div>
              <span className="mu">الأخضر والبرتقالي والأحمر محجوزة لمعنى «يعمل» و«تنبيه» و«خطأ».</span>
            </div>
            <label className="chk"><input type="checkbox" aria-label="تباين عالٍ" checked={a.contrast} onChange={(e) => ap({ contrast: e.target.checked })} />تباين عالٍ: نص أغمق وحدود أوضح (للشاشات الضعيفة أو لمن يحتاج وضوحًا أكبر)</label>
          </div>

          <h3>المساعدة</h3>
          <div className="g4">
            <label className="chk"><input type="checkbox" aria-label="التلميحات" checked={a.hints} onChange={(e) => ap({ hints: e.target.checked })} />التلميحات: شرح قصير لكل زر وعنوان عند الوقوف عليه، وسطر تعريف أعلى كل صفحة (زر المصباح في الأعلى يفعل الشيء نفسه)</label>
            <label className="chk" data-easy-toggle><input type="checkbox" aria-label="وضع العربية الميسّرة" checked={!!a.easy} onChange={(e) => ap({ easy: e.target.checked })} />وضع العربية الميسّرة: تلميحات أقصر بجملة واحدة، وتُخفى كل «تفاصيل فنية» (البصمات وأسماء النماذج وبيانات الملفات) في البرنامج كله</label>
            <label className="chk" data-blur-graphic><input type="checkbox" checked={a.blur_graphic !== false} onChange={(e) => ap({ blur_graphic: e.target.checked })} />اعرض الصور القاسية مموّهة دائمًا: ما عُلّم «محتوى قاسٍ» يظهر مموّهًا ورماديًا وصوته مكتوم حتى تضغطه</label>
            <label className="fld" style={{ maxWidth: 360 }}>ذكّرني بأخذ استراحة بعد (دقائق مع محتوى قاسٍ، 0 = لا)
              <input className="inp" type="number" min={0} max={240} value={a.break_minutes ?? 0} onChange={(e) => ap({ break_minutes: Math.max(0, Math.min(240, Number(e.target.value) || 0)) })} /></label>
            <div><a className="btn" href="/?tour=1">أعد الجولة التعريفية</a></div>
          </div>

          <h3>أخرى</h3>
          <div className="g4">
            <label className="fld">كثافة العرض
              <select className="inp" aria-label="كثافة العرض" value={a.density} onChange={(e) => ap({ density: e.target.value as Appearance["density"] })}>
                <option value="comfortable">مريح: مسافات أوسع</option>
                <option value="compact">مضغوط: عناصر أكثر في الشاشة</option>
              </select>
            </label>
          </div>
          <div><button className="btn" type="button" onClick={async () => {
            const d = await api<{ pattern: Prefs["pattern"] }>("/api/ui-default").catch(() => ({ pattern: "c" as const }));
            save({ theme: "system", pattern: d.pattern, font_scale: 1, appearance: { ...DEFAULT_APPEARANCE, big: false } });
          }}>إرجاع المظهر الافتراضي</button></div>
        </section>

        </PrefFold>
        <PrefFold k="home" title="الرئيسية" hint="البطاقات التي تظهر لك وترتيبها">
        <section className="card">
          <h2>لوحتي الرئيسية</h2>
          <span className="mu">اختر البطاقات التي تظهر لك ورتّبها.</span>
          {p.dashboard.filter(usable).map((k, i, shown) => (
            <div className="row" key={k}>
              <span className="f">{DASHBOARD_CARDS[k] ?? k}</span>
              <button className="btn sm" disabled={i === 0} onClick={() => move(k, -1)} aria-label="أعلى">↑</button>
              <button className="btn sm" disabled={i === shown.length - 1} onClick={() => move(k, 1)} aria-label="أسفل">↓</button>
              <button className="btn sm" onClick={() => toggleCard(k)}>إخفاء</button>
            </div>
          ))}
          <div className="tabs">
            {Object.entries(DASHBOARD_CARDS).filter(([k]) => !p.dashboard.includes(k) && usable(k)).map(([k, label]) => (
              <button key={k} className="btn sm" onClick={() => toggleCard(k)}>+ {label}</button>
            ))}
          </div>
        </section>

        </PrefFold>
        <PrefFold k="alerts" title="التنبيهات" hint="داخل البرنامج وتيليغرام، وساعات الهدوء، وما تتابعه">
        <section className="card">
          <h2>التنبيهات</h2>
          <div className="tabs">
            {([["in_app", "داخل البرنامج"], ["telegram", "تيليغرام"]] as const).map(([k, l]) => (
              <label key={k} className="chk">
                <input type="checkbox" checked={p.alerts.channels.includes(k)}
                  onChange={(e) => save({ alerts: { ...p.alerts, channels: e.target.checked ? [...p.alerts.channels, k] : p.alerts.channels.filter((x) => x !== k) } })} />
                {l}
              </label>
            ))}
            <label className="chk">
              <input type="checkbox" checked={p.alerts.urgent_only} onChange={(e) => save({ alerts: { ...p.alerts, urgent_only: e.target.checked } })} />
              العاجل فقط
            </label>
          </div>
          <label className="chk">
            <input type="checkbox" checked={!!p.alerts.quiet_hours} onChange={(e) => save({ alerts: { ...p.alerts, quiet_hours: e.target.checked ? [22, 7] : null } })} />
            ساعات هدوء من 22:00 إلى 07:00 (إلا الشائعات العاجلة)
          </label>
          <TelegramLink />
          <label className="fld">مواضيع وكيانات أتابعها (تنبيه عند ظهورها، مفصولة بفاصلة)
            <input className="inp" defaultValue={[...(p.follows.topics ?? []), ...(p.follows.entities ?? [])].join("، ")} aria-label="ما أتابعه"
                   onBlur={(e) => save({ follows: { ...p.follows, topics: e.target.value.split(/[،,]/).map((x) => x.trim()).filter(Boolean), entities: [] } })} />
          </label>
        </section>
        </PrefFold>
        <div><button className="btn" onClick={reset}>إرجاع واجهتي إلى قالب دوري</button></div>
      </div>

      <div className="side">
        <section className="card">
          <h2>أدواري وصلاحياتي</h2>
          {me.access.roles.map((r) => (
            <div className="row" key={r.key}>
              <span className="f">{r.name_ar}{r.expires_at && <span className="mu"> · حتى {fmtDateAr(r.expires_at)}</span>}</span>
              {!r.active && <span className="pill p-n">منتهٍ</span>}
            </div>
          ))}
          <details>
            <summary className="mu">ما أستطيع فعله ({me.access.effective.length})</summary>
            <ul style={{ margin: "8px 0", paddingInlineStart: 18, fontSize: 13 }}>
              {me.access.effective.map((x) => <li key={x}>{me.permission_labels[x] ?? x}</li>)}
            </ul>
          </details>
        </section>
        <PrefFold k="files" title="ملفاتي" hint="أين تُحفظ الملفات والتصديرات" hashes={["#files"]}><WhereFiles /></PrefFold>
        <PrefFold k="security" title="الأمان" hint="كلمة المرور، والتحقق بخطوتين، والجلسات، وما سمحت به للمساعد" hashes={["#security", "#sessions", "#tokens"]}>
          <MyAssistantRules />
          <Security onChange={refresh} />
          <Sessions />
          <ShareTokens />
        </PrefFold>
        <About />
        <button className="btn" onClick={logout}>تسجيل الخروج</button>
      </div>
    </div>
  );
}

/** «حول البرنامج»: رقم الإصدار لكل مستخدم، ليكتبه في جدول الفحص أو في بلاغ عطل. */
function About() {
  const [v, setV] = useState("");
  useEffect(() => {
    api<{ version?: string }>("/api/ops/status").then((r) => setV(r.version ?? "")).catch(() => setV(""));
  }, []);
  return (
    <section className="card" id="about" aria-labelledby="about-h">
      <h2 id="about-h">حول البرنامج</h2>
      <div className="row"><span className="f">مرصد التحقق</span><span>{v ? `الإصدار ${v}` : "…"}</span></div>
    </section>
  );
}

type Where = { root: string; note: string; folders: { key: string; name: string; purpose: string; path: string }[] };

/** «أين ملفاتي؟» لكل مستخدم: جذر البيانات ومجلد كل وظيفة، من قائمة مجلدات البرنامج نفسها. */
function WhereFiles() {
  const [w, setW] = useState<Where | null>(null);
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState("");
  useEffect(() => {
    api<Where>("/api/storage/where").then(setW).catch((e) => setErr((e as Error).message));
  }, []);
  useEffect(() => {
    if (w && window.location.hash === "#files") document.getElementById("files")?.scrollIntoView({ block: "start" });
  }, [w]);
  const copy = async (t: string) => {
    try { await navigator.clipboard.writeText(t); setCopied(t); } catch { setCopied(""); }
  };
  return (
    <section className="card" id="files" aria-labelledby="files-h">
      <h2 id="files-h">أين ملفاتي؟</h2>
      {err && <div className="msg err">{err}</div>}
      {!w && !err && <p className="mu">يُحمَّل…</p>}
      {w && (
        <>
          <p className="mu" style={{ margin: "0 0 6px" }}>{w.note}</p>
          <div className="row">
            <span className="f">مجلد البيانات<br /><bdi className="mu path-ltr" dir="ltr">{w.root}</bdi></span>
            <button type="button" className="btn sm" onClick={() => copy(w.root)}>{copied === w.root ? "نُسخ" : "انسخ"}</button>
          </div>
          {w.folders.map((f) => (
            <div className="row" key={f.key}>
              <span className="f"><b>{f.name}</b>{f.purpose && <><br /><span className="mu">{f.purpose}</span></>}</span>
              <button type="button" className="btn sm" onClick={() => copy(f.path)} aria-label={`انسخ مسار ${f.name}`}>{copied === f.path ? "نُسخ" : "انسخ المسار"}</button>
            </div>
          ))}
        </>
      )}
    </section>
  );
}

function Security({ onChange }: { onChange: () => Promise<void> }) {
  const { me } = useSession();
  const [qr, setQr] = useState<{ img: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState({ old: "", new: "" });
  // إعادة الربط أو الإيقاف: كلمة المرور ورمز من التطبيق الحالي (الجلسة وحدها لا تكفي)
  const [guard, setGuard] = useState<{ mode: "rebind" | "off"; password: string; code: string } | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const run = async (fn: () => Promise<void>, ok: string) => {
    setMsg(null);
    try { await fn(); if (ok) setMsg({ kind: "ok", text: ok }); } catch (e) { setMsg({ kind: "err", text: (e as Error).message }); }
  };
  const startBind = (body?: { password: string; code: string }) => run(async () => {
    const { otpauth_uri } = await api<{ otpauth_uri: string }>("/api/me/totp/start", { method: "POST", body: body ?? {} });
    setQr({ uri: otpauth_uri, img: await QRCode.toDataURL(otpauth_uri, { margin: 1, width: 360 }) });
    setGuard(null);
  }, "");
  return (
    <section className="card" id="security" aria-labelledby="sec-h">
      <h2 id="sec-h">الأمان</h2>
      {msg && <div className={`msg ${msg.kind}`} role="status">{msg.text}</div>}
      {me?.totp_required && !me.totp_enabled && <div className="msg warn" role="alert">المدير جعل التحقق بخطوتين إلزاميًا لدورك. فعّله الآن من هنا.</div>}
      {qr ? (
        <>
          <span className="mu">امسح الرمز بتطبيق المصادقة في هاتفك، ثم أدخل الرقم الذي يظهر.{me?.totp_enabled ? " التطبيق الحالي يبقى يعمل حتى تؤكد الجديد." : ""}</span>
          <img src={qr.img} alt="رمز QR للتحقق بخطوتين" width={180} height={180} style={{ background: "#fff", padding: 6, borderRadius: 8 }} />
          <label className="fld">الرمز<input className="inp" dir="ltr" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} /></label>
          <button className="btn pri" onClick={() => run(async () => { await api("/api/me/totp/confirm", { method: "POST", body: { code } }); setQr(null); setCode(""); await onChange(); }, "فُعّل التحقق بخطوتين.")}>تأكيد</button>
        </>
      ) : me?.totp_enabled ? (
        <>
          <span className="pill p-ok">التحقق بخطوتين مفعّل</span>
          {!guard && <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button className="btn sm" onClick={() => setGuard({ mode: "rebind", password: "", code: "" })}>ربطه بهاتف آخر</button>
            {!me.totp_required && <button className="btn sm" onClick={() => setGuard({ mode: "off", password: "", code: "" })}>إيقافه</button>}
          </div>}
          {guard && (
            <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={(e) => {
              e.preventDefault();
              if (guard.mode === "rebind") startBind({ password: guard.password, code: guard.code });
              else run(async () => { await api("/api/me/totp/disable", { method: "POST", body: { password: guard.password, code: guard.code } }); setGuard(null); await onChange(); }, "أُوقف التحقق بخطوتين. يصلك تنبيه بذلك.");
            }}>
              <span className="mu">{guard.mode === "rebind" ? "لربط هاتف آخر" : "لإيقاف التحقق بخطوتين"}: اكتب كلمة مرورك والرقم الظاهر الآن في تطبيقك الحالي.</span>
              <label className="fld">كلمة المرور<PasswordInput className="inp" required value={guard.password} autoComplete="current-password" onChange={(e) => setGuard({ ...guard, password: e.target.value })} /></label>
              <label className="fld">الرمز من التطبيق الحالي<input className="inp" dir="ltr" inputMode="numeric" required value={guard.code} autoComplete="one-time-code" onChange={(e) => setGuard({ ...guard, code: e.target.value })} /></label>
              <div style={{ display: "flex", gap: 6 }}>
                <button className="btn sm pri">{guard.mode === "rebind" ? "تابع" : "أوقف التحقق بخطوتين"}</button>
                <button type="button" className="btn sm" onClick={() => setGuard(null)}>إلغاء</button>
              </div>
              <span className="mu" style={{ fontSize: 13 }}>ضاع هاتفك؟ اطلب من المدير إيقافه لك من «الإدارة ← المستخدمون».</span>
            </form>
          )}
        </>
      ) : (
        <button className="btn" onClick={() => startBind()}>تفعيل التحقق بخطوتين</button>
      )}
      <form style={{ display: "flex", flexDirection: "column", gap: 8 }} onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/api/me/password", { method: "POST", body: pw }); setPw({ old: "", new: "" }); }, "تغيّرت كلمة المرور، وأُنهيت جلساتك على الأجهزة الأخرى."); }}>
        <h3>تغيير كلمة المرور</h3>
        <label className="fld">الحالية<PasswordInput className="inp" required value={pw.old} onChange={(e) => setPw({ ...pw, old: e.target.value })} autoComplete="current-password" /></label>
        <label className="fld">الجديدة<PasswordInput className="inp" required minLength={10} value={pw.new} onChange={(e) => setPw({ ...pw, new: e.target.value })} autoComplete="new-password" /></label>
        <button className="btn">حفظ</button>
      </form>
    </section>
  );
}

type Sess = { id: number; device: string; ip: string; created_at: string; last_seen_at: string; current: boolean };
type SecRow = { at: string; action: string; action_ar: string; ip: string; by_me: boolean };

/** «الجلسات والأجهزة»: أين أنت مسجّل الدخول الآن، وإنهاء جلسة أو كل الجلسات الأخرى، وسجل الأمان الخاص بك. */
function Sessions() {
  const [rows, setRows] = useState<Sess[] | null>(null);
  const [log, setLog] = useState<SecRow[] | null>(null);
  const [msg, setMsg] = useState("");
  const load = () => api<Sess[]>("/api/me/sessions").then(setRows).catch((e) => setMsg((e as Error).message));
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (rows && window.location.hash === "#sessions") document.getElementById("sessions")?.scrollIntoView({ block: "start" });
  }, [rows]);
  const end = async (id: number) => { await api(`/api/me/sessions/${id}`, { method: "DELETE" }); setMsg("أُنهيت الجلسة؛ يحتاج ذلك الجهاز إلى الدخول من جديد."); load(); };
  const others = async () => { const r = await api<{ ended: number }>("/api/me/sessions/end-others", { method: "POST" }); setMsg(r.ended ? `أُنهيت ${countAr(r.ended, { one: "جلسة", two: "جلستان", few: "جلسات", many: "جلسة", fem: true })}.` : "لا جلسات أخرى."); load(); };
  return (
    <section className="card" id="sessions" aria-labelledby="ses-h">
      <h2 id="ses-h">الجلسات والأجهزة</h2>
      <span className="mu">الأجهزة التي دخلت منها إلى حسابك الآن. يصلك تنبيه عند الدخول من جهاز جديد، وعند محاولات دخول خاطئة كثيرة.</span>
      {msg && <div className="msg" role="status">{msg}</div>}
      {rows?.map((s) => (
        <div className="row" key={s.id} data-session={s.id}>
          <span className="f"><b>{s.device}</b>{s.current && <span className="pill p-ok"> هذا الجهاز</span>}<br />
            <span className="mu">فُتحت {fmtDateTimeAr(s.created_at)} · آخر نشاط {fmtDateTimeAr(s.last_seen_at)}{s.ip ? <> · <bdi dir="ltr">{s.ip}</bdi></> : null}</span></span>
          {!s.current && <button className="btn sm" onClick={() => end(s.id)}>أنهِ الجلسة</button>}
        </div>
      ))}
      {rows && rows.length > 1 && <div><button className="btn sm" onClick={others}>أنهِ كل الجلسات الأخرى</button></div>}
      <QuickLock />
      <details onToggle={(e) => { if ((e.target as HTMLDetailsElement).open && !log) api<SecRow[]>("/api/me/security-log").then(setLog).catch(() => setLog([])); }}>
        <summary className="mu" style={{ cursor: "pointer" }}>سجل الأمان الخاص بي</summary>
        {log && !log.length && <p className="mu">لا شيء بعد.</p>}
        {log?.map((r, i) => (
          <div className="row" key={i}><span className="f">{r.action_ar}{!r.by_me && <span className="mu"> (بيد المدير أو البرنامج)</span>}<br />
            <span className="mu">{fmtDateTimeAr(r.at)}{r.ip ? <> · <bdi dir="ltr">{r.ip}</bdi></> : null}</span></span></div>
        ))}
      </details>
    </section>
  );
}

function TelegramLink() {
  const [st, setSt] = useState<{ configured: boolean; username: string | null; linked: boolean } | null>(null);
  const [code, setCode] = useState<{ code: string; link: string | null } | null>(null);
  const [msg, setMsg] = useState("");
  const load = () => api<typeof st>("/api/alerts/telegram").then(setSt).catch(() => {});
  useEffect(() => { load(); }, []);
  if (!st) return null;
  if (!st.configured) return <span className="mu" style={{ fontSize: 12 }}>تنبيهات تيليغرام تعمل حين يضيف المدير بوت البرنامج.</span>;
  const check = async () => {
    try { const r = await api<{ linked: boolean; note?: string }>("/api/alerts/telegram/check", { method: "POST" }); setMsg(r.linked ? "رُبط حسابك." : r.note ?? ""); load(); }
    catch (x) { setMsg((x as Error).message); }
  };
  return (
    <div className="row" aria-label="ربط تيليغرام">
      {st.linked ? (
        <><span className="f">تيليغرام مربوط ({"@" + st.username})</span>
          <button className="btn sm" onClick={() => api("/api/alerts/test", { method: "POST" }).then(() => setMsg("أُرسل تنبيه تجريبي."))}>تنبيه تجريبي</button>
          <button className="btn sm" onClick={() => api("/api/alerts/telegram/link", { method: "DELETE" }).then(load)}>فك الربط</button></>
      ) : code ? (
        <><span className="f">افتح {code.link ? <a href={code.link} target="_blank" rel="noreferrer noopener">البوت</a> : "البوت"} واضغط «ابدأ» (أو أرسل <b dir="ltr">/start {code.code}</b>)، ثم:</span>
          <button className="btn sm" onClick={check}>تحقّق</button></>
      ) : <button className="btn sm" onClick={() => api<typeof code>("/api/alerts/telegram/link", { method: "POST" }).then(setCode)}>اربط تيليغرام</button>}
      {msg && <span className="mu" role="status">{msg}</span>}
    </div>
  );
}
