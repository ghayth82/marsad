import "@fontsource/noto-naskh-arabic/400.css";
import "@fontsource/noto-naskh-arabic/700.css";
import "@fontsource/noto-sans-arabic/400.css";
import "@fontsource/noto-sans-arabic/600.css";
import "@fontsource/noto-sans-arabic/700.css";
import "@fontsource/readex-pro/400.css";
import "@fontsource/readex-pro/600.css";
import "@fontsource/readex-pro/700.css";
import "@fontsource/ibm-plex-sans-arabic/400.css";
import "@fontsource/ibm-plex-sans-arabic/600.css";
import "@fontsource/ibm-plex-sans-arabic/700.css";
import "./theme.css";
import "./styles/onboarding.css";
import { StrictMode, Suspense, lazy, useMemo, useState, type ComponentType } from "react";
import { createRoot } from "react-dom/client";
import { ItemPage } from "./components/Reader";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Shell } from "./components/Shell";
import { ALIASES, SECTIONS, visibleSections } from "./nav";
import { AcceptInvite, Login, Setup } from "./pages/Auth";
import { JoinInvite } from "./pages/training/JoinInvite";
import { Dashboard, Placeholder } from "./pages/Dashboard";
import { registerServiceWorker } from "./pwa";
import { SessionProvider, useSession } from "./session";
import { Forbidden } from "./ui/Forbidden";
import { PageNotFound } from "./ui/LoadState";
import { SessionExpired } from "./components/SessionExpired";
import { ErrorBoundary } from "./ui/ErrorBoundary";
import { installPreloadRecovery, withRetry } from "./lib/chunkRetry";
import { saveData } from "./lib/netsave";
import { offlineAllowed } from "./lib/offlineIdentity";
import { NeedsConnection } from "./components/OpsBanner";
import { installExternalLinks } from "./lib/externalLinks";

installExternalLinks();

// الصفحات الثقيلة تُحمَّل حين تُفتح أول مرة (ملفات منفصلة)، فتفتح الواجهة أسرع. بعد هدوء الصفحة تُجلب كلها في الخلفية
// ليحفظها عامل الخدمة فتعمل دون شبكة كما كانت.
const PAGES = {
  Admin: () => import("./pages/admin/Admin").then((m) => ({ default: m.Admin as ComponentType })),
  Engines: () => import("./pages/engines/Engines").then((m) => ({ default: m.Engines as ComponentType })),
  AudioLab: () => import("./pages/labs/AudioLab").then((m) => ({ default: m.AudioLab as ComponentType })),
  Ratings: () => import("./pages/ratings/Ratings").then((m) => ({ default: m.Ratings as ComponentType })),
  Cases: () => import("./pages/cases/Cases").then((m) => ({ default: m.Cases as ComponentType })),
  Reports: () => import("./pages/reports/Reports").then((m) => ({ default: m.Reports as ComponentType })),
  Stats: () => import("./pages/stats/Stats").then((m) => ({ default: m.Stats as ComponentType })),
  Tools: () => import("./pages/tools/Tools").then((m) => ({ default: m.Tools as ComponentType })),
  Training: () => import("./pages/training/Training").then((m) => ({ default: m.Training as ComponentType })),
  Observatory: () => import("./pages/observatory/Observatory").then((m) => ({ default: m.Observatory as ComponentType })),
  Contacts: () => import("./pages/desk/Contacts").then((m) => ({ default: m.Contacts as ComponentType })),
  Foi: () => import("./pages/desk/Foi").then((m) => ({ default: m.Foi as ComponentType })),
  StoryBuilder: () => import("./pages/cases/StoryBuilder").then((m) => ({ default: m.StoryBuilder as ComponentType })),
  MediaLab: () => import("./pages/labs/MediaLab").then((m) => ({ default: m.MediaLab as ComponentType })),
  Campaigns: () => import("./pages/campaigns/Campaigns").then((m) => ({ default: m.Campaigns as ComponentType })),
  Entities: () => import("./pages/analysis/Entities").then((m) => ({ default: m.Entities as ComponentType })),
  Stories: () => import("./pages/analysis/Stories").then((m) => ({ default: m.Stories as ComponentType })),
  Claims: () => import("./pages/claims/ClaimCard").then((m) => ({ default: m.Claims as ComponentType })),
  Rumors: () => import("./pages/claims/Rumors").then((m) => ({ default: m.Rumors as ComponentType })),
  Live: () => import("./pages/monitor/Live").then((m) => ({ default: m.Live as ComponentType })),
  Sources: () => import("./pages/monitor/Sources").then((m) => ({ default: m.Sources as ComponentType })),
  Preferences: () => import("./pages/Preferences").then((m) => ({ default: m.Preferences as ComponentType })),
  Search: () => import("./pages/Search").then((m) => ({ default: m.Search as ComponentType })),
  Share: () => import("./pages/Share").then((m) => ({ default: m.Share as ComponentType })),
  Mission: () => import("./pages/capabilities/Mission").then((m) => ({ default: m.Mission as ComponentType })),
  LiveSessions: () => import("./pages/capabilities/LiveSession").then((m) => ({ default: m.LiveSessions as ComponentType })),
  MyDay: () => import("./pages/capabilities/MyDay").then((m) => ({ default: m.MyDay as ComponentType })),
  FirstCheck: () => import("./pages/capabilities/FirstCheck").then((m) => ({ default: m.FirstCheck as ComponentType })),
  Help: () => import("./pages/Help").then((m) => ({ default: m.Help as ComponentType })),  // الدليل ليس في الواجهة الأولى
  // أدوات المكتب (J5)
  LinkCheck: () => import("./pages/deskx/DeskTools").then((m) => ({ default: m.LinkCheck as ComponentType })),
  Crisis: () => import("./pages/deskx/DeskTools").then((m) => ({ default: m.Crisis as ComponentType })),
  Election: () => import("./pages/deskx/DeskTools").then((m) => ({ default: m.Election as ComponentType })),
  Field: () => import("./pages/deskx/DeskTools").then((m) => ({ default: m.Field as ComponentType })),
  LegalRegister: () => import("./pages/deskx/DeskTools").then((m) => ({ default: m.LegalRegister as ComponentType })),
  // الوصول والتفاعل وأدوات الصور الإضافية (K6)
  Prebunks: () => import("./pages/reach/Reach").then((m) => ({ default: m.Prebunks as ComponentType })),
  LabTools: () => import("./pages/reach/Reach").then((m) => ({ default: m.LabTools as ComponentType })),
  AudioSources: () => import("./pages/reach/Reach").then((m) => ({ default: m.AudioSources as ComponentType })),
};
function page(name: keyof typeof PAGES) {
  // ملف لم يصل يُطلب مرتين أخريين، ثم «تعذّر تحميل هذه الصفحة — أعد المحاولة» بدل شاشة بيضاء (K4)
  return function Page() {
    const [n, setN] = useState(0);
    const C = useMemo(() => lazy(() => withRetry(PAGES[name])), [n]);
    return <ErrorBoundary onRetry={() => setN((x) => x + 1)}><Suspense fallback={<span className="mu" role="status">يُحمَّل…</span>}><C /></Suspense></ErrorBoundary>;
  };
}
const Admin = page("Admin");
const Engines = page("Engines");
const AudioLab = page("AudioLab");
const Ratings = page("Ratings");
const Cases = page("Cases");
const Reports = page("Reports");
const Stats = page("Stats");
const Tools = page("Tools");
const Training = page("Training");
const Observatory = page("Observatory");
const Contacts = page("Contacts");
const Foi = page("Foi");
const StoryBuilder = page("StoryBuilder");
const MediaLab = page("MediaLab");
const Campaigns = page("Campaigns");
const Entities = page("Entities");
const Stories = page("Stories");
const Claims = page("Claims");
const Rumors = page("Rumors");
const Live = page("Live");
const Sources = page("Sources");
const Preferences = page("Preferences");
const Search = page("Search");
const Share = page("Share");
const Mission = page("Mission");
const LiveSessions = page("LiveSessions");
const MyDay = page("MyDay");
const FirstCheck = page("FirstCheck");
const Help = page("Help");
const Prebunks = page("Prebunks"), LabTools = page("LabTools"), AudioSources = page("AudioSources");  // K6
const LinkCheck = page("LinkCheck"), Crisis = page("Crisis"), Election = page("Election"), Field = page("Field"), LegalRegister = page("LegalRegister");
function prefetchPages() {
  if (saveData()) return;  // «وفّر البيانات» في الهاتف، أو «اتصال محدود»: الصفحات تُجلب حين تُفتح فقط
  const go = () => Object.values(PAGES).forEach((load) => { load().catch(() => {}); });
  const idle = (window as unknown as { requestIdleCallback?: (f: () => void) => void }).requestIdleCallback;
  setTimeout(() => (idle ? idle(go) : go()), 4000);
}

// الأقسام المبنية؛ ما عداها صفحة «قيد البناء» إلى أن يُبنى.
const BUILT = new Set(["/", "/me", "/search", "/admin", "/engines", "/sources", "/live", "/stories", "/entities", "/rumors", "/claims", "/media-lab", "/audio-lab", "/ratings", "/cases", "/story-builder", "/reports", "/stats", "/tools", "/training", "/help", "/campaigns", "/share", "/observatory", "/contacts", "/foi", "/mission", "/live-session", "/my-day", "/first-check"]);

function Routed() {
  const { me, loading, needsSetup, offline } = useSession();
  const loc = useLocation();
  if (loading) return null;
  if (loc.pathname === "/invite") return <AcceptInvite />;
  if (loc.pathname === "/join") return <JoinInvite />;
  // الخادم لا يُجيب: لا شاشة دخول (الجلسة قد تكون سليمة)؛ الشريط العلوي يقول ما يحدث ويعيد المحاولة
  if (!me && offline) return <main className="offline-wait" dir="rtl" style={{ padding: "96px 24px", textAlign: "center", fontFamily: "'Noto Sans Arabic', sans-serif", color: "#5B6673" }}><p>ننتظر الخادم ليُجيب، ثم يفتح البرنامج وحده.</p></main>;
  if (!me) return needsSetup ? <Setup /> : <Login />;
  // دون اتصال بهوية محفوظة على الجهاز: «التقط من الميدان» والدليل فقط، وكل ما عداهما «يحتاج اتصالًا»
  if (me.offline_identity && !offlineAllowed(loc.pathname)) return <Routes><Route element={<Shell />}><Route path="*" element={<NeedsConnection />} /></Route></Routes>;
  const allowed = new Set(visibleSections(me.access, null).map((s) => s.path));
  return (
    <>
    <SessionExpired />
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="me" element={<Preferences />} />
        <Route path="admin/*" element={allowed.has("/admin") ? <Admin /> : <Forbidden />} />
        <Route path="engines/*" element={allowed.has("/engines") ? <Engines /> : <Forbidden />} />
        <Route path="sources" element={allowed.has("/sources") ? <Sources /> : <Forbidden />} />
        <Route path="live" element={allowed.has("/live") ? <Live /> : <Forbidden />} />
        <Route path="stories/*" element={allowed.has("/stories") ? <Stories /> : <Forbidden />} />
        <Route path="entities/*" element={allowed.has("/entities") ? <Entities /> : <Forbidden />} />
        <Route path="rumors" element={allowed.has("/rumors") ? <Rumors /> : <Forbidden />} />
        <Route path="media-lab/:id?" element={allowed.has("/media-lab") ? <MediaLab /> : <Forbidden />} />
        <Route path="audio-lab/:id?" element={allowed.has("/audio-lab") ? <AudioLab /> : <Forbidden />} />
        <Route path="cases/*" element={allowed.has("/cases") || allowed.has("/story-builder") ? <Cases /> : <Forbidden />} />
        <Route path="story-builder/:id?" element={allowed.has("/story-builder") || allowed.has("/cases") ? <StoryBuilder /> : <Forbidden />} />
        <Route path="reports/:id?" element={allowed.has("/reports") ? <Reports /> : <Forbidden />} />
        <Route path="tools/*" element={allowed.has("/tools") ? <Tools /> : <Forbidden />} />
        <Route path="stats" element={allowed.has("/stats") ? <Stats /> : <Forbidden />} />
        <Route path="observatory/*" element={allowed.has("/observatory") ? <Observatory /> : <Forbidden />} />
        <Route path="training/*" element={allowed.has("/training") ? <Training /> : <Forbidden />} />
        <Route path="contacts/:id?" element={allowed.has("/contacts") ? <Contacts /> : <Forbidden />} />
        <Route path="foi" element={allowed.has("/foi") ? <Foi /> : <Forbidden />} />
        <Route path="help/*" element={<Help />} />
        <Route path="campaigns/:id?" element={allowed.has("/campaigns") ? <Campaigns /> : <Forbidden />} />
        <Route path="share" element={<Share />} />
        <Route path="mission" element={allowed.has("/mission") ? <Mission /> : <Forbidden />} />
        <Route path="live-session/:id?" element={allowed.has("/live-session") ? <LiveSessions /> : <Forbidden />} />
        <Route path="my-day" element={<MyDay />} />
        <Route path="first-check" element={<FirstCheck />} />
        <Route path="link-check" element={allowed.has("/link-check") ? <LinkCheck /> : <Forbidden />} />
        <Route path="crisis/:id?" element={allowed.has("/crisis") ? <Crisis /> : <Forbidden />} />
        <Route path="election/:id?" element={allowed.has("/election") ? <Election /> : <Forbidden />} />
        <Route path="field" element={allowed.has("/field") ? <Field /> : <Forbidden />} />
        <Route path="legal" element={allowed.has("/legal") ? <LegalRegister /> : <Forbidden />} />
        <Route path="prebunk" element={allowed.has("/prebunk") ? <Prebunks /> : <Forbidden />} />
        <Route path="lab-tools/:tool?" element={allowed.has("/lab-tools") ? <LabTools /> : <Forbidden />} />
        <Route path="audio-sources" element={allowed.has("/audio-sources") ? <AudioSources /> : <Forbidden />} />
        <Route path="search" element={<Search />} />
        <Route path="item/:id" element={allowed.has("/live") || allowed.has("/stories") || allowed.has("/entities") ? <ItemPage /> : <Forbidden />} />
        <Route path="ratings/*" element={allowed.has("/ratings") ? <Ratings /> : <Forbidden />} />
        <Route path="claims" element={<Navigate to="/rumors" replace />} />
        {Object.entries(ALIASES).map(([from, to]) => <Route key={from} path={from.slice(1)} element={<Navigate to={to} replace />} />)}
        <Route path="claims/*" element={allowed.has("/claims") || allowed.has("/rumors") ? <Claims /> : <Forbidden />} />
        {SECTIONS.filter((s) => !BUILT.has(s.path)).map((s) => (
          <Route key={s.path} path={s.path.slice(1) + "/*"} element={allowed.has(s.path) ? <Placeholder title={s.ar} /> : <Forbidden />} />
        ))}
        <Route path="*" element={<PageNotFound />} />
      </Route>
    </Routes>
    </>
  );
}

registerServiceWorker();
installPreloadRecovery();
prefetchPages();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <Routed />
      </SessionProvider>
    </BrowserRouter>
  </StrictMode>,
);
