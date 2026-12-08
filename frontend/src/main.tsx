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
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ItemPage } from "./components/Reader";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Shell } from "./components/Shell";
import { SECTIONS, visibleSections } from "./nav";
import { Admin } from "./pages/admin/Admin";
import { Engines } from "./pages/engines/Engines";
import { Entities } from "./pages/analysis/Entities";
import { Stories } from "./pages/analysis/Stories";
import { Claims } from "./pages/claims/ClaimCard";
import { Rumors } from "./pages/claims/Rumors";
import { AudioLab } from "./pages/labs/AudioLab";
import { Ratings } from "./pages/ratings/Ratings";
import { Cases } from "./pages/cases/Cases";
import { Help } from "./pages/Help";
import { Reports } from "./pages/reports/Reports";
import { Stats } from "./pages/stats/Stats";
import { Tools } from "./pages/tools/Tools";
import { Training } from "./pages/training/Training";
import { Observatory } from "./pages/observatory/Observatory";
import { Contacts } from "./pages/desk/Contacts";
import { Foi } from "./pages/desk/Foi";
import { StoryBuilder } from "./pages/cases/StoryBuilder";
import { MediaLab } from "./pages/labs/MediaLab";
import { Live } from "./pages/monitor/Live";
import { Sources } from "./pages/monitor/Sources";
import { AcceptInvite, Login, Setup } from "./pages/Auth";
import { Dashboard, Placeholder } from "./pages/Dashboard";
import { Preferences } from "./pages/Preferences";
import { Search } from "./pages/Search";
import { Campaigns } from "./pages/campaigns/Campaigns";
import { Share } from "./pages/Share";
import { registerServiceWorker } from "./pwa";
import { SessionProvider, useSession } from "./session";
import { Forbidden } from "./ui/Forbidden";
import { PageNotFound } from "./ui/LoadState";
import { SessionExpired } from "./components/SessionExpired";

// الأقسام المبنية؛ ما عداها صفحة «قيد البناء» إلى أن يُبنى.
const BUILT = new Set(["/", "/me", "/search", "/admin", "/engines", "/sources", "/live", "/stories", "/entities", "/rumors", "/claims", "/media-lab", "/audio-lab", "/ratings", "/cases", "/story-builder", "/reports", "/stats", "/tools", "/training", "/help", "/campaigns", "/share", "/observatory", "/contacts", "/foi"]);

function Routed() {
  const { me, loading, needsSetup, offline } = useSession();
  const loc = useLocation();
  if (loading) return null;
  if (loc.pathname === "/invite") return <AcceptInvite />;
  // الخادم لا يُجيب: لا شاشة دخول (الجلسة قد تكون سليمة)؛ الشريط العلوي يقول ما يحدث ويعيد المحاولة
  if (!me && offline) return <main className="offline-wait" dir="rtl" style={{ padding: "96px 24px", textAlign: "center", fontFamily: "'Noto Sans Arabic', sans-serif", color: "#5B6673" }}><p>ننتظر الخادم ليُجيب، ثم يفتح البرنامج وحده.</p></main>;
  if (!me) return needsSetup ? <Setup /> : <Login />;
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
        <Route path="training/:id?" element={allowed.has("/training") ? <Training /> : <Forbidden />} />
        <Route path="contacts/:id?" element={allowed.has("/contacts") ? <Contacts /> : <Forbidden />} />
        <Route path="foi" element={allowed.has("/foi") ? <Foi /> : <Forbidden />} />
        <Route path="help" element={<Help />} />
        <Route path="campaigns/:id?" element={allowed.has("/campaigns") ? <Campaigns /> : <Forbidden />} />
        <Route path="share" element={<Share />} />
        <Route path="search" element={<Search />} />
        <Route path="item/:id" element={allowed.has("/live") || allowed.has("/stories") || allowed.has("/entities") ? <ItemPage /> : <Forbidden />} />
        <Route path="ratings/*" element={allowed.has("/ratings") ? <Ratings /> : <Forbidden />} />
        <Route path="claims" element={<Navigate to="/rumors" replace />} />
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
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <Routed />
      </SessionProvider>
    </BrowserRouter>
  </StrictMode>,
);
