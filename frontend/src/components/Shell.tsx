import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { DEFAULT_APPEARANCE, type Prefs } from "../api";
import { activeDestination, activeTab, isLearner, navDestinations, sectionTitle } from "../nav";
import { Icon } from "./Icon";
import { HintLayer } from "../hints/HintLayer";
import { PAGE_INTRO } from "../hints/data";
import { Tour } from "./Tour";
import { useSession } from "../session";
import { Frame } from "./Frame";
import { HistoryNav } from "./HistoryNav";
import { ReaderDrawer } from "./Reader";
import { Bell } from "../ui/Bell";
// درج المساعدة يُحمَّل عند فتحه فقط: نص الدليل كله كان في الواجهة الأولى (197 من 200 كيلوبايت) — Q5
const HelpDrawer = lazy(() => import("../pages/Help").then((m) => ({ default: m.HelpDrawer })));
import { UserMenu } from "./UserMenu";
import { ConfirmHost } from "../ui/confirm";
import { PermissionHost } from "../ui/PermissionAsk";
import { AppBanners } from "./AppBanners";
import { OpsBanner } from "./OpsBanner";
import { introVisible } from "../lib/introVisits";
import { SampleBand } from "../pages/newsroom/Widgets";

const COLLAPSE_KEY = "marsad.nav.collapsed";
const PHONE_SLOTS = 5;
const OWN_SEARCH = ["/live", "/search", "/rumors", "/stories", "/entities", "/help", "/sources", "/cases", "/contacts"]; // الهاتف: خمس وجهات في الشريط السفلي، والباقي في «المزيد»

/** «/» يضع المؤشر في البحث، ما لم يكن المستخدم يكتب في حقل. */
function useSlashToSearch(ref: React.RefObject<HTMLInputElement | null>) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target as HTMLElement | null;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      e.preventDefault();
      ref.current?.focus();
      ref.current?.select();
    };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  }, [ref]);
}

/** التبويبات الفرعية: على الشاشة الضيقة تُسحب جانبًا، وحافتها باهتة مع سهم ما دام بعدها المزيد. */
function SubTabs({ sections, tab, label, en }: { sections: { path: string; ar: string; en: string }[]; tab: string | null; label: (x: { ar: string; en: string }) => string; en: boolean }) {
  const ref = useRef<HTMLElement>(null);
  const [more, setMore] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const check = () => setMore(el.scrollWidth - el.clientWidth - Math.abs(el.scrollLeft) > 4);
    check();
    el.addEventListener("scroll", check, { passive: true });
    addEventListener("resize", check);
    const on = el.querySelector<HTMLElement>("a.on");
    on?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    return () => { el.removeEventListener("scroll", check); removeEventListener("resize", check); };
  }, [sections, tab]);
  return (
    <div className={`subtabs-wrap${more ? " has-more" : ""}`}>
      <nav className="subtabs" ref={ref} aria-label={en ? "Sub-sections" : "الأقسام الفرعية"}>
        {sections.map((s) => (
          <Link key={s.path} to={s.path} className={s.path === tab ? "on" : ""} aria-current={s.path === tab ? "page" : undefined}>
            {label(s)}
          </Link>
        ))}
      </nav>
      {more && <button type="button" className="subtabs-more" tabIndex={-1} aria-hidden="true"
        onClick={() => ref.current?.scrollBy({ left: (en ? 1 : -1) * ref.current.clientWidth * 0.7, behavior: "smooth" })}>{en ? "›" : "‹"}</button>}
    </div>
  );
}

/** عنوان اللسان «الصفحة · مرصد التحقق»، وعند الانتقال إلى صفحة أخرى: التركيز إلى عنوانها ويُعلَن لقارئ الشاشة. */
function useRouteAnnounce(title: string, pathname: string, h1: React.RefObject<HTMLHeadingElement | null>) {
  const first = useRef(true);
  const [said, setSaid] = useState("");
  useEffect(() => { document.title = `${title} · مرصد التحقق`; }, [title]);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    setSaid(title);
    // لا نسرق التركيز من حقل وضعت الصفحة المؤشر فيه بنفسها
    const a = document.activeElement as HTMLElement | null;
    const main = document.getElementById("main");
    if (a && a !== document.body && main?.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) return;
    if (document.querySelector('[role="dialog"][aria-modal="true"]')) return;
    h1.current?.focus({ preventScroll: true });
  }, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps
  return said;
}

export function Shell() {
  const { me, savePrefs } = useSession();
  const loc = useLocation();
  const nav = useNavigate();
  const [tour, setTour] = useState(false);
  const [more, setMore] = useState(false);
  const [help, setHelp] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [phone, setPhone] = useState(() => !!window.matchMedia?.("(max-width: 720px)").matches);
  useEffect(() => {
    const m = window.matchMedia?.("(max-width: 720px)");
    if (!m) return;
    const on = () => setPhone(m.matches);
    m.addEventListener?.("change", on);
    return () => m.removeEventListener?.("change", on);
  }, []);
  const [collapsed, setCollapsed] = useState(() => { try { return localStorage.getItem(COLLAPSE_KEY) === "1"; } catch { return false; } });
  const search = useRef<HTMLInputElement>(null);
  const h1 = useRef<HTMLHeadingElement>(null);
  useSlashToSearch(search);
  const announced = useRouteAnnounce(sectionTitle(loc.pathname, me?.preferences.language === "en"), loc.pathname, h1);
  const welcome = new URLSearchParams(loc.search).has("welcome") || new URLSearchParams(loc.search).has("tour");
  const tourDone = me?.preferences.tour_done;
  // الجولة تُفتح وحدها بعد إنشاء الحساب أو قبول الدعوة، أو بطلبها (?tour=1)
  useEffect(() => { if (welcome && (!tourDone || new URLSearchParams(loc.search).has("tour"))) setTour(true); }, [welcome, tourDone]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setMore(false); setSearchOpen(false); }, [loc.pathname]);
  // البحث في الشريط يعرض ما كُتب حين نكون في صفحة النتائج
  useEffect(() => {
    if (search.current && loc.pathname === "/search") search.current.value = new URLSearchParams(loc.search).get("q") ?? "";
  }, [loc.pathname, loc.search]);
  if (!me) return null;
  const p = me.preferences;
  const en = p.language === "en";
  const dests = navDestinations(me.access, p.view_as_role);
  const ap = { ...DEFAULT_APPEARANCE, ...(p.appearance ?? {}) };
  const setAp = (c: Partial<typeof ap>) => savePrefs({ appearance: c } as unknown as Partial<Prefs>);
  const intro = PAGE_INTRO.find(([path]) => (path === "/" ? loc.pathname === "/" : loc.pathname.startsWith(path)));
  const tab = activeTab(loc.pathname);
  // صفحات لها خانة بحثها: على الهاتف يُطوى البحث العام إلى زر، فلا تظهر خانتا بحث فوق بعضهما
  const ownSearch = OWN_SEARCH.some((x) => loc.pathname === x || loc.pathname.startsWith(x + "/"));
  const destKey = activeDestination(loc.pathname, dests)?.key;
  const dest = dests.find((d) => d.key === destKey);
  const activeRoles = me.access.roles.filter((r) => r.active);
  const dark = p.theme === "dark" || (p.theme === "system" && (p.pattern === "a" || !!window.matchMedia?.("(prefers-color-scheme: dark)").matches));
  const toggleCollapse = () => {
    const v = !collapsed;
    setCollapsed(v);
    try { localStorage.setItem(COLLAPSE_KEY, v ? "1" : "0"); } catch { /* */ }
  };
  const label = (x: { ar: string; en: string }) => (en ? x.en : x.ar);

  return (
    <Frame prefs={p}>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        {en ? "Skip to content" : "تخطَّ إلى المحتوى"}
      </a>
      <nav className={`nav${collapsed ? " collapsed" : ""}`} aria-label={en ? "Sections" : "الأقسام"}>
        <div className="nav-head">
          <span className="logo" aria-hidden="true">{en ? "M" : "م"}</span>
          <button className="nav-fold" onClick={toggleCollapse} aria-pressed={collapsed}
            aria-label={collapsed ? (en ? "Expand menu" : "وسّع القائمة") : (en ? "Collapse menu" : "اطوِ القائمة")}
            title={collapsed ? (en ? "Expand menu" : "وسّع القائمة") : (en ? "Collapse menu" : "اطوِ القائمة لتتسع الصفحة")}>
            <span aria-hidden="true">{collapsed ? "«" : "»"}</span>
          </button>
        </div>
        {dests.map((d, i) => {
          const on = d.key === destKey;
          return (
            <Link key={d.key} to={d.to} className={`${on ? "on" : ""}${i >= PHONE_SLOTS ? " phone-more" : ""}`} aria-current={on ? "page" : undefined}
              title={collapsed ? label(d) : undefined}>
              <span className="nav-ic"><Icon name={d.icon} /></span><span className="nav-tx">{label(d)}</span>
            </Link>
          );
        })}
        <button className={`nav-more${more ? " on" : ""}`} onClick={() => setMore(!more)} aria-expanded={more} aria-label={en ? "More" : "المزيد"}>
          <span className="nav-ic" aria-hidden="true">⋯</span><span className="nav-more-tx">{en ? "More" : "المزيد"}</span>
        </button>
      </nav>
      {more && (
        <div className="more-sheet" role="dialog" aria-label={en ? "More" : "المزيد"} onClick={(e) => { if (e.target === e.currentTarget) setMore(false); }}>
          <div className="more-card">
            {dests.slice(PHONE_SLOTS).map((d) => (
              <div key={d.key} className="more-group">
                <b>{label(d)}</b>
                {d.sections.map((s) => <Link key={s.path} to={s.path} className="goal">{label(s)}</Link>)}
              </div>
            ))}
            <div className="more-group">
              <b>{en ? "Help" : "المساعدة"}</b>
              <button type="button" className="goal" onClick={() => { setMore(false); setHelp(true); }}>{en ? "Help for this screen" : "شرح هذه الشاشة"}</button>
              <button type="button" className="goal" aria-pressed={ap.hints} onClick={() => setAp({ hints: !ap.hints })}>
                {ap.hints ? (en ? "Hide hints" : "إخفاء التلميحات") : (en ? "Show hints" : "إظهار التلميحات")}</button>
              {!dests.slice(PHONE_SLOTS).some((d) => d.sections.some((x) => x.path === "/me")) &&
                <Link to="/me" className="goal">{en ? "My preferences" : "تفضيلاتي"}</Link>}
            </div>
            <button className="btn" onClick={() => setMore(false)}>{en ? "Close" : "إغلاق"}</button>
          </div>
        </div>
      )}
      {help && <Suspense fallback={null}><HelpDrawer topic={intro?.[2] ?? "start"} path={loc.pathname} onClose={() => setHelp(false)} /></Suspense>}
      <div className="main">
        <header className="top">
          <HistoryNav en={en} />
          <div className="top-title">
            <span className="crumb">{dest && dest.key !== "home" ? label(dest) : me.full_name || me.email}</span>
            <h1 ref={h1} tabIndex={-1}>{sectionTitle(loc.pathname, en)}</h1>
          </div>
          {phone && ownSearch && !searchOpen && <button type="button" className="mode-btn" aria-label={en ? "Search everything" : "ابحث في كل شيء"}
            title={en ? "Search everything" : "ابحث في كل شيء"} onClick={() => { setSearchOpen(true); setTimeout(() => search.current?.focus(), 0); }}><Icon name="search" /></button>}
          <form role="search" className="top-search" hidden={phone && ownSearch && !searchOpen} onSubmit={(e) => {
            e.preventDefault();
            const q = String(new FormData(e.currentTarget).get("q") ?? "").trim();
            if (q) nav(`/search?q=${encodeURIComponent(q)}`);
          }}>
            <input ref={search} className="search" name="q" type="search" defaultValue=""
              placeholder={phone ? (en ? "Search everything…" : "ابحث في كل شيء…") : (en ? "Search everything… ( / )" : "ابحث في كل شيء… (اضغط /)")} aria-label={en ? "Search" : "بحث"} aria-keyshortcuts="/" />
          </form>
          {activeRoles.length > 1 && (
            <label className="chk view-as" style={{ fontWeight: 600 }}>
              <span>{en ? "View as" : "عرض كـ"}</span>
              <select className="inp" style={{ height: 36, width: "auto" }} value={p.view_as_role ?? ""}
                onChange={(e) => savePrefs({ view_as_role: e.target.value || null })}>
                <option value="">{en ? "All my roles" : "كل أدواري"}</option>
                {activeRoles.map((r) => <option key={r.key} value={r.key}>{r.name_ar}</option>)}
              </select>
            </label>
          )}
          <Bell en={en} />
          <button className={`mode-btn hide-phone${ap.hints ? " on" : ""}`} onClick={() => setAp({ hints: !ap.hints })} aria-pressed={ap.hints}
            aria-label={en ? "Hints" : "التلميحات"} title={ap.hints ? (en ? "Hide hints" : "إخفاء التلميحات") : (en ? "Show hints" : "إظهار التلميحات: سطر يعرّف كل شاشة، وشرح قصير عند الوقوف على الأزرار")}><Icon name="hint" /></button>
          <button className="mode-btn" onClick={() => setHelp(true)} aria-haspopup="dialog" aria-expanded={help} aria-label={en ? "Help for this screen" : "شرح هذه الشاشة"}
            title={en ? "Help for this screen" : "شرح هذه الشاشة من الدليل"}>؟</button>
          <button className="mode-btn hide-phone" onClick={() => savePrefs({ theme: dark ? "light" : "dark" })}
            title={dark ? (en ? "Switch to light" : "التبديل إلى الفاتح") : (en ? "Switch to dark" : "التبديل إلى الداكن")}
            aria-label={dark ? (en ? "Light mode" : "الوضع الفاتح") : (en ? "Dark mode" : "الوضع الداكن")}>{dark ? "☀" : "☾"}</button>
          <UserMenu />
        </header>
        {dest && dest.sections.length > 1 && <SubTabs sections={dest.sections} tab={tab} label={label} en={en} />}
        <div className="sr-only" aria-live="polite" aria-atomic="true">{announced}</div>
        <main className="body" id="main" tabIndex={-1}>
          <SampleBand />
          <AppBanners />
          <OpsBanner />
          {ap.hints && intro && introVisible(intro[0]) && <p className="page-intro">{loc.pathname === "/" && isLearner(me.access, p.view_as_role)
            ? "صفحتك الرئيسية: دروسك وتمارينك وصفوفك، وما ينتظرك منها الآن." : intro[1]}</p>}
          <Outlet />
          <ReaderDrawer />
        </main>
      </div>
      <HintLayer on={ap.hints} />
      <ConfirmHost />
      <PermissionHost />
      {tour && <Tour onClose={() => setTour(false)} firstRun={!tourDone && !new URLSearchParams(loc.search).has("tour")} phone={phone} />}
    </Frame>
  );
}
