// «ابدأ من هنا»: خطوات للمستخدم الجديد تُشطب حين يُنجزها هو نفسه (لا حين يُنجزها زميله)، و«ماذا تريد أن تفعل؟» يوصلك إلى الشاشة الصحيحة.
import { useFeatures } from "../lib/features";
import { Icon } from "./Icon";
import { useEffect, useState } from "react";
import { DATA_CHANGED } from "../lib/events";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useCan, useSession } from "../session";

type G = { sources: number; items: number; claims: number; media: number };
const KEY = "marsad.getstarted.hidden";

export function GetStarted({ onTour }: { onTour: () => void }) {
  const can = useCan();
  const { me } = useSession();
  const key = `${KEY}.${me?.id ?? 0}`;  // لكل مستخدم على الجهاز نفسه
  const [g, setG] = useState<G | null>(null);
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(key) === "1"; } catch { return false; } });
  useEffect(() => {
    const load = () => api<G>("/api/me/getting-started").then(setG).catch(() => {});
    load();
    addEventListener(DATA_CHANGED, load);
    return () => removeEventListener(DATA_CHANGED, load);
  }, []);
  if (!g || hidden) return null;
  const steps = [
    can("sources.manage") && { done: g.sources > 0, text: "أضف أول مصدر تتابعه", to: "/sources", go: "أضف مصدرًا" },
    can("monitor.view") && { done: g.items > 0, text: "اقرأ أول خبر مرصود (اضغط أي خبر في «الرصد»)", to: "/live", go: "افتح الرصد" },
    can("claims.create") && { done: g.claims > 0, text: "سجّل أول شائعة", to: "/rumors", go: "سجّل شائعة" },
    can("labs.use") && { done: g.media > 0, text: "افحص أول صورة أو فيديو", to: "/media-lab", go: "افحص صورة" },
  ].filter(Boolean) as { done: boolean; text: string; to: string; go: string }[];
  if (!steps.length || steps.every((s) => s.done)) return null;
  const hide = () => { try { localStorage.setItem(key, "1"); } catch { /* */ } setHidden(true); };
  return (
    <section className="card start-card" aria-labelledby="gs-h">
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <h2 id="gs-h" style={{ flex: 1 }} data-hint="خطوات البداية. تختفي البطاقة حين تنجزها كلها.">ابدأ من هنا</h2>
        <button className="btn sm" onClick={onTour} data-hint="جولة قصيرة تعرّفك بالبرنامج في دقيقة.">جولة تعريفية</button>
        <button className="btn sm" onClick={hide} data-hint="أخفِ هذه البطاقة. الجولة تبقى متاحة من «الدليل».">إخفاء</button>
      </div>
      {steps.map((s, k) => (
        <div key={s.to} className="row">
          <span className={`pill ${s.done ? "p-ok" : "p-n"}`} aria-hidden="true">{s.done ? "✓" : k + 1}</span>
          <span className="f" style={s.done ? { textDecoration: "line-through", color: "var(--mu)" } : undefined}>{s.text}</span>
          {!s.done && <Link className="btn sm pri" to={s.to}>{s.go}</Link>}
        </div>
      ))}
    </section>
  );
}

// «ماذا تريد أن تفعل؟» مع خطوات «ابدأ من هنا» في بطاقة واحدة: ✓ على ما أنجزه المستخدم بنفسه. من لم يكمل البداية
// (أو اختار «أفضّل الخطوات المرقّمة») تفتح له بطاقات التحقق والحفظ «وضع المهمة» خطوة بخطوة.
const GOALS: { perm: string; icon: string; text: string; to: string; mission?: string; start?: keyof G }[] = [
  { perm: "claims.create", icon: "rumors", text: "أتحقق من خبر أو شائعة", to: "/rumors", mission: "whatsapp", start: "claims" },
  { perm: "labs.use", icon: "media", text: "أتحقق من صورة أو فيديو", to: "/media-lab", mission: "image", start: "media" },
  { perm: "monitor.view", icon: "archive", text: "أحفظ صفحة قبل أن تُحذف", to: "/tools/archive", mission: "archive" },
  { perm: "sources.manage", icon: "sources", text: "أتابع موقعًا أو قناة", to: "/sources", start: "sources" },
  { perm: "monitor.view", icon: "live", text: "أقرأ آخر الأخبار", to: "/live", start: "items" },
  { perm: "labs.use", icon: "audio", text: "أتحقق من تسجيل صوتي", to: "/audio-lab" },
  { perm: "monitor.view", icon: "entities", text: "أبحث عن شخص أو جهة", to: "/entities" },
  { perm: "cases.create", icon: "cases", text: "أعمل على تحقيق", to: "/cases" },
];

/** إلى أين تأخذ البطاقة: «وضع المهمة» لمن لم يكمل البداية أو يفضّل الخطوات المرقّمة (ولمن يسجّل الشائعات). */
export function goalTarget(g: { to: string; mission?: string }, guided: boolean, canMission: boolean): string {
  return g.mission && guided && canMission ? `/mission?job=${g.mission}` : g.to;
}

export function Goals({ onTour }: { onTour?: () => void }) {
  const can = useCan();
  const { shown } = useFeatures();
  const { me } = useSession();
  const key = `${KEY}.${me?.id ?? 0}`;
  const [g, setG] = useState<G | null>(null);
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(key) === "1"; } catch { return false; } });
  useEffect(() => {
    const load = () => api<G>("/api/me/getting-started").then(setG).catch(() => {});
    load();
    addEventListener(DATA_CHANGED, load);
    return () => removeEventListener(DATA_CHANGED, load);
  }, []);
  const goals = GOALS.filter((x) => can(x.perm) && shown(x.to));  // «المزايا»: المطفأ لا يُقترح
  if (!goals.length) return null;
  const startList = goals.filter((x) => x.start);
  const startDone = !!g && startList.every((x) => (g[x.start!] ?? 0) > 0);
  const guided = !!me?.preferences.guided || (!!g && !startDone);
  const showStart = !!g && !startDone && !hidden && startList.length > 0;
  const hide = () => { try { localStorage.setItem(key, "1"); } catch { /* */ } setHidden(true); };
  return (
    <section className="card" aria-labelledby="goals-h" data-goals>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
        <h2 id="goals-h" style={{ flex: 1 }} data-hint="اختر ما تريد فعله فيأخذك البرنامج إلى الشاشة المناسبة.">ماذا تريد أن تفعل؟</h2>
        {onTour && <button className="btn sm" onClick={onTour} data-hint="جولة قصيرة تعرّفك بالبرنامج في دقيقة.">جولة تعريفية</button>}
        {showStart && <button className="btn sm" onClick={hide} data-hint="أخفِ علامات البداية. الجولة تبقى متاحة من «الدليل».">أخفِ علامات البداية</button>}
      </div>
      {showStart && <span className="mu" data-start>ابدأ من هنا: علامة ✓ على كل خطوة تنجزها بنفسك. {guided && can("claims.create") ? "بطاقات التحقق تأخذك خطوة بخطوة في «وضع المهمة»." : ""}</span>}
      {showStart && g && g.claims === 0 && (can("users.manage") || can("system.manage")) && (  // r2 P2-8: التجربة على بيانات مخترعة من الرئيسية الفارغة
        <span className="mu" data-try-sample>تريد أن ترى البرنامج ممتلئًا قبل عملكم الحقيقي؟ <Link to="/admin/data/sample">جرّب على بيانات تجريبية</Link></span>)}
      <div className="goal-grid">
        {goals.map((x) => {
          const done = showStart && x.start && g ? (g[x.start] ?? 0) > 0 : false;
          return (
            <Link key={x.text} className={`goal${done ? " done" : ""}`} to={goalTarget(x, guided, can("claims.create"))}>
              <Icon name={x.icon} />{x.text}{done && <span className="pill p-ok" style={{ marginInlineStart: "auto" }}>✓<span className="sr-only"> تمّ</span></span>}
            </Link>
          );
        })}
      </div>
    </section>
  );
}
