// «دليل التدريب» الكامل في ملف مستقل يُحمَّل حين يُفتح (نصه نحو 350 كيلوبايت): الواجهة الأولى أخف على هاتف بـ 3G.
// عامل الخدمة يحفظه بعد أول فتح، فيُقرأ دون اتصال.
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api } from "../../api";
import { MdView, inline, parseMd } from "../../lib/markdown";
import { manualFor, normSearch, searchUnits, type ManualUnit } from "../../manual";
import { visiblePermissions } from "../../nav";
import { useSession } from "../../session";

type RoleRow = { key: string; name_ar: string; permissions: string[] };
export const KIT_URL = "/downloads/marsad-training-kit.zip";
const BASIC_KEY = "marsad.manual.basic";

/** كلمات البحث ← تعبير يبرزها في النص (مع التشكيل وأشكال الهمزة). */
export function markFor(q: string): RegExp | undefined {
  const words = normSearch(q).split(/\s+/).filter((w) => w.length > 1);
  if (!words.length) return undefined;
  const one = (w: string) => [...w].map((ch) => {
    const c = ch === "ا" ? "[اأإآ]" : ch === "ه" ? "[هة]" : ch === "ي" ? "[يى]" : ch.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return c + "[\\u064B-\\u0652\\u0640]*";
  }).join("");
  return new RegExp(words.map(one).join("|"), "i");
}

function Unit({ u, mark }: { u: ManualUnit; mark?: RegExp }) {
  const blocks = useMemo(() => parseMd(u.md).slice(1), [u.md]);  // العنوان يُرسم هنا مع شارة المستوى
  return (
    <section className="manual-unit" data-unit={u.id} data-level={u.level}>
      <h3 id={u.id}>{inline(u.title, mark)}{u.level === "advanced" && <span className="pill manual-adv">متقدم</span>}</h3>
      <MdView blocks={blocks} mark={mark} />
    </section>
  );
}

/** «دليل التدريب»: النص الكامل خطوة بخطوة، لدورك أو لأي دور (للمدير)، يُبحث فيه ويُطبع أو يُحفظ PDF.
 * startOnly: «ابدأ هنا: أول يوم» وحده (/help/start). */
export function Manual({ startOnly = false }: { startOnly?: boolean }) {
  const { me } = useSession();
  const loc = useLocation();
  const [roles, setRoles] = useState<RoleRow[] | null>(null);
  const isAdmin = !!me && ["users.manage", "system.manage"].some((p) => me.access.effective.includes(p));
  const [who, setWho] = useState<string>("me");
  const [basic, setBasic] = useState<boolean>(() => { try { return localStorage.getItem(BASIC_KEY) !== "0"; } catch { return true; } });
  const [q, setQ] = useState(() => new URLSearchParams(loc.search).get("q") ?? "");
  const [missing, setMissing] = useState(false);
  const [far, setFar] = useState(false);  // «إلى الأعلى» يظهر بعد أن ينزل القارئ شاشتين
  useEffect(() => {
    const on = () => setFar(scrollY > 1200);
    addEventListener("scroll", on, { passive: true });
    return () => removeEventListener("scroll", on);
  }, []);
  useEffect(() => {
    if (isAdmin) api<RoleRow[] | { roles: RoleRow[] }>("/api/admin/roles").then((r) => setRoles(Array.isArray(r) ? r : r.roles)).catch(() => setRoles(null));
  }, [isAdmin]);
  const perms = useMemo<Set<string> | null>(() => {
    if (!me) return new Set();
    if (who === "all") return null;
    if (who === "me") return visiblePermissions(me.access, me.preferences.view_as_role);
    const r = roles?.find((x) => x.key === who) ?? me.access.roles.find((x) => x.key === who);
    return new Set(r?.permissions ?? []);
  }, [me, who, roles]);
  const searching = q.trim().length > 1;
  // «؟ ← الخطوات بالتفصيل» يفتح /help/manual#الوحدة: وحدة متقدمة تُعرض ولو كان «الأساسي فقط» مؤشّرًا (حتى يغيّره القارئ)
  const target = decodeURIComponent(loc.hash.replace(/^#/, ""));
  const targetUnit = useMemo(() => (target ? manualFor(perms).flatMap((p) => p.units).find((x) => x.id === target) : undefined), [perms, target]);
  const [ack, setAck] = useState("");
  const basicNow = basic && !(targetUnit?.level === "advanced" && ack !== target);
  // البحث يشمل الوحدات المتقدمة أيضًا: «الأساسي فقط» لا يخفي نتيجة بحث
  const parts = useMemo(() => {
    const all = manualFor(perms, { basicOnly: basicNow && !searching });
    return startOnly ? all.filter((p) => p.key === "start") : all;
  }, [perms, basicNow, searching, startOnly]);
  const hits = useMemo(() => (searching ? searchUnits(parts, q) : null), [parts, q, searching]);
  const mark = useMemo(() => (searching ? markFor(q) : undefined), [q, searching]);
  const toggleBasic = (v: boolean) => { setAck(target); setBasic(v); try { localStorage.setItem(BASIC_KEY, v ? "1" : "0"); } catch { /* */ } };

  // الوحدة التي ليست في دليل الدور المختار تُقال؛ الموجودة يُنزل إليها
  useEffect(() => {
    if (!target || startOnly) return;
    setMissing(!targetUnit && target.startsWith("m-") && !target.startsWith("m-sec-"));
    const t = setTimeout(() => document.getElementById(target)?.scrollIntoView?.({ block: "start" }), 0);
    return () => clearTimeout(t);
  }, [target, targetUnit, startOnly, basicNow]);

  if (!me) return null;
  const choices: [string, string][] = [["me", "ما أستطيعه أنا"],
    ...((isAdmin && roles ? roles : me.access.roles.filter((r) => r.active)).map((r) => [r.key, `دور ${r.name_ar}`] as [string, string])),
    ...(isAdmin ? [["all", "الدليل كاملًا"] as [string, string]] : [])];
  const label = choices.find(([k]) => k === who)?.[1] ?? "";
  const shown = parts.map((p) => ({ ...p, units: hits ? p.units.filter((u) => hits.has(u.id)) : p.units }))
    .filter((p) => !hits || p.units.length);
  const count = hits ? hits.size : parts.reduce((n, p) => n + p.units.length, 0);
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-manual>
      <section className="card no-print">
        <h2>{startOnly ? "ابدأ هنا: أول يوم" : "دليل التدريب"}</h2>
        <span className="mu">{startOnly
          ? "صفحة واحدة لكل دور تكفي ليومك الأول. اطبعها أو احفظها PDF."
          : "كل وظيفة خطوة بخطوة، بنص الأزرار كما تراه، مع «ما الذي تراه» وتمرين. يظهر لك ما يخص الدور المختار وحده. ابحث بكلمة، أو اطبعه أو احفظه PDF."}</span>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
          <label className="fld" style={{ minWidth: 220 }}>الدليل لـ
            <select className="inp" value={who} onChange={(e) => setWho(e.target.value)}>{choices.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
          {!startOnly && <label className="row" style={{ gap: 6 }}><input type="checkbox" checked={basicNow} onChange={(e) => toggleBasic(e.target.checked)} data-basic-only />
            الأساسي فقط</label>}
          <button type="button" className="btn pri" onClick={() => window.print()}>{startOnly ? "اطبع «ابدأ هنا»" : "اطبع الدليل / احفظه PDF"}</button>
          <a className="btn" href={KIT_URL} download data-kit>نزّل حزمة التدريب</a>
          {startOnly ? <Link className="btn" to="/help/manual">دليل التدريب الكامل</Link> : <Link className="btn" to="/help/start">ابدأ هنا: أول يوم</Link>}
          <Link className="btn" to="/help">الدليل المختصر والمهام</Link>
        </div>
        {!startOnly && <label className="fld" style={{ maxWidth: 520 }}>ابحث في الدليل
          <input className="inp" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="مثل: النسخة الاحتياطية، عربيزي، رمز الإعداد" data-manual-search /></label>}
        {searching && <span className="mu" role="status" data-manual-count>{count ? `${count} ${count === 1 ? "وحدة تطابق" : count === 2 ? "وحدتان تطابقان" : "وحدات تطابق"} «${q.trim()}»` : `لا وحدة تطابق «${q.trim()}» في دليل ${label}.`}</span>}
        {!searching && basicNow && !startOnly && <span className="mu" style={{ fontSize: 13 }}>الوحدات «المتقدمة» مخفية. أزل «الأساسي فقط» لتراها، أو ابحث: البحث يشملها.</span>}
        {missing && <div className="msg warn" role="status">الوحدة التي فتحتها ليست في دليل «{label}». اختر دورًا آخر في «الدليل لـ»، أو افتح «الدليل المختصر».</div>}
        {!searching && <nav aria-label="فهرس دليل التدريب"><ol className="manual-toc">{shown.map((p) => <li key={p.key}><a href={`#${p.id}`}>{p.title}</a></li>)}</ol></nav>}
      </section>
      <article className="card manual" dir="rtl" lang="ar">
        <p className="mu" style={{ margin: 0 }}>{startOnly ? "ابدأ هنا" : "دليل التدريب الكامل"} — {label}{basicNow && !searching && !startOnly ? " · الأساسي فقط" : ""}. الأوقات كلها بتوقيت عمّان.</p>
        {shown.map((p) => (
          <section key={p.key} id={p.id}>
            <MdView blocks={parseMd(hits ? (p.head.match(/^##.*$/m)?.[0] ?? "") : p.head)} mark={mark} />
            {p.units.map((u) => <Unit key={u.id} u={u} mark={mark} />)}
          </section>
        ))}
      </article>
      {far && <a href="#main" className="btn manual-top no-print" onClick={(e) => { e.preventDefault(); scrollTo({ top: 0, behavior: "smooth" }); }}>إلى الأعلى</a>}
    </div>
  );
}
