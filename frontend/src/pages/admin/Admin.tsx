// «الإدارة» (E5، قرار غيث 26 ديسمبر): «يحتاج انتباهك» أولًا، ثم سبع مجموعات بصفحات فرعية، و«الإعداد الأول» و«المزايا».
// على الحاسوب: قائمة جانبية بعناوين المجموعات. على الهاتف: قائمة تنزل خطوة خطوة (المجموعة ← الصفحة) بدل 17 زرًا.
// البحث يجد كل إعداد باسمه في أي صفحة. لا إعداد أُزيل، وكل رابط قديم يتحوّل إلى مكانه الجديد (registry.ts: LEGACY).
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import "../../styles/admin.css";
import { Forbidden } from "../../ui/Forbidden";
import { useCan, useSession } from "../../session";
import { ApiAccess } from "./ApiAccess";
import { Audit } from "./Audit";
import { BackupPage } from "./BackupPage";
import { Glossary } from "./Glossary";
import { C2paTrust, LabToolsAdmin } from "./LabTools";
import { McpAccess } from "./McpAccess";
import { Partners, SemanticPanel } from "./Partners";
import { Privacy } from "./Privacy";
import { Quality } from "./Quality";
import { IdlePolicy, TransferImport } from "./Reliability";
import { Roles } from "./Roles";
import { Security } from "./Security";
import {
  FactCheckKey, FilesCard, FourEyes, Privacy as CloudPrivacy, ReportSchedule, Sanctions, SecurityPolicy, SocialProviders,
  StorageCard, SystemHealth, TelegramBot, Transfer, UpdatesPage,
} from "./System";
import { Transparency } from "./Transparency";
import { Users } from "./Users";
import { DeskAdmin } from "../deskx/Admin";
import { AssistantRules } from "../agents/AssistantRules";
import { AgentsAdmin } from "../agents/AgentsAdmin";
import {
  Accreditation, Coalition, CountryCard, Desks, Exit, ImpactTab, Policy, Projects, SampleCard, Shifts, Training as TeamTraining,
} from "../newsroom/Newsroom";
import { AdminHome } from "./AdminHome";
import { Features } from "./Features";
import { SetupPage } from "./SetupPage";
import {
  GROUPS, type AdminPage, type GroupKey, legacyTarget, pageById, pageHref, searchSettings, SPECIAL, visiblePages,
} from "./registry";

const col = (...x: ReactNode[]) => <div className="cols"><div className="grow">{x}</div></div>;
const ELEMENTS: Record<string, () => ReactNode> = {
  "team/users": () => <Users />,
  "team/roles": () => <Roles />,
  "team/approval": () => col(<FourEyes key="fe" />),
  "team/country": () => <CountryCard />,
  "team/desks": () => <Desks />,
  "team/shifts": () => <Shifts />,
  "team/training": () => <TeamTraining />,
  "assistant/rules": () => <AssistantRules />,
  "assistant/agents": () => <AgentsAdmin />,
  "assistant/glossary": () => <Glossary />,
  "assistant/quality": () => <Quality />,
  "assistant/semantic": () => <SemanticPanel />,
  "assistant/lab": () => col(<C2paTrust key="c2" />, <LabToolsAdmin key="lt" />),
  "public/pages": () => <DeskAdmin />,
  "public/transparency": () => <Transparency />,
  "public/policy": () => <Policy />,
  "public/accreditation": () => <Accreditation />,
  "public/impact": () => <ImpactTab />,
  "public/reports": () => col(<ReportSchedule key="rs" />),
  "connect/api": () => <ApiAccess />,
  "connect/mcp": () => <McpAccess />,
  "connect/partners": () => <Partners />,
  "connect/coalition": () => <Coalition />,
  "connect/projects": () => <Projects />,
  "connect/services": () => col(<SocialProviders key="sp" />, <TelegramBot key="tb" />, <FactCheckKey key="fc" />),
  "security/second": () => <Security />,
  "security/login": () => col(<SecurityPolicy key="sp" />, <IdlePolicy key="ip" />),
  "security/privacy": () => <Privacy />,
  "security/cloud": () => col(<CloudPrivacy key="cp" />),
  "security/audit": () => <Audit />,
  "data/storage": () => col(<StorageCard key="st" />, <FilesCard key="fc" />),
  "data/backup": () => <BackupPage />,
  "data/transfer": () => col(<Transfer key="tr" />, <TransferImport key="ti" />),
  "data/sanctions": () => col(<Sanctions key="sa" />),
  "data/sample": () => <SampleCard />,
  "data/exit": () => <Exit />,
  "system/health": () => <SystemHealth />,
  "system/updates": () => <UpdatesPage />,
};

const ADMIN_PERMS = ["users.manage", "system.manage", "audit.view", "api.manage", "verdicts.approve", "engines.manage"];

function usePhone() {
  const q = "(max-width: 720px)";
  const [phone, setPhone] = useState(() => !!window.matchMedia?.(q).matches);
  useEffect(() => {
    const m = window.matchMedia?.(q);
    if (!m) return;
    const on = () => setPhone(m.matches);
    m.addEventListener?.("change", on);
    return () => m.removeEventListener?.("change", on);
  }, []);
  return phone;
}

export function useAdminPages() {
  const can = useCan();
  const { me } = useSession();
  const hidden = me?.access.features_hidden ?? [];
  const pages = visiblePages(can, hidden);
  const special = SPECIAL.filter((p) => p.ok(can));
  return { can, pages, special, hidden };
}

export function Admin() {
  const { can, pages, special } = useAdminPages();
  const phone = usePhone();
  if (!ADMIN_PERMS.some((p) => can(p))) return <Forbidden what="الإدارة" />;
  return (
    <div className="adm" data-admin>
      {!phone && <Sidebar pages={pages} special={special} />}
      <div className="adm-main">
        <SettingsSearch pages={[...special, ...pages]} />
        <Routes>
          <Route index element={<AdminHome pages={pages} phone={phone} />} />
          <Route path="setup" element={special.some((p) => p.id === "admin/setup") ? <Framed id="admin/setup"><SetupPage /></Framed> : <Forbidden what="الإعداد الأول" />} />
          <Route path="features" element={<Framed id="admin/features"><Features /></Framed>} />
          <Route path=":group" element={<GroupIndex pages={pages} phone={phone} />} />
          <Route path=":group/:page/*" element={<PageHost pages={pages} />} />
        </Routes>
      </div>
    </div>
  );
}

function Sidebar({ pages, special }: { pages: AdminPage[]; special: AdminPage[] }) {
  return (
    <nav className="adm-side" aria-label="أقسام الإدارة">
      <NavLink end to="/admin" className={({ isActive }) => (isActive ? "on" : "")}>يحتاج انتباهك</NavLink>
      {special.map((p) => <NavLink key={p.id} to={pageHref(p.id)} className={({ isActive }) => (isActive ? "on" : "")}>{p.title}</NavLink>)}
      {GROUPS.map((g) => {
        const sub = pages.filter((p) => p.group === g.key);
        if (!sub.length) return null;
        return (
          <div className="adm-grp" key={g.key} role="group" aria-labelledby={`adm-g-${g.key}`}>
            <div className="adm-grp-h" id={`adm-g-${g.key}`}>{g.title}</div>
            {sub.map((p) => <NavLink key={p.id} to={pageHref(p.id)} className={({ isActive }) => (isActive ? "on" : "")}>{p.title}</NavLink>)}
          </div>
        );
      })}
    </nav>
  );
}

function GroupIndex({ pages, phone }: { pages: AdminPage[]; phone: boolean }) {
  const { group = "" } = useParams();
  const loc = useLocation();
  const g = GROUPS.find((x) => x.key === group);
  if (!g) {
    const to = legacyTarget(group, loc.hash);
    return <Navigate to={to ?? "/admin"} replace />;
  }
  const sub = pages.filter((p) => p.group === g.key);
  if (!sub.length) return <Forbidden what={g.title} />;
  if (!phone) return <Navigate to={`${pageHref(sub[0].id)}${loc.search}`} replace />;
  return (
    <section className="card" aria-labelledby="adm-gh">
      <Link to="/admin" className="adm-back">› الإدارة</Link>
      <h2 id="adm-gh">{g.title}</h2>
      <span className="mu">{g.desc}</span>
      <div className="adm-drill">
        {sub.map((p) => (
          <Link key={p.id} to={pageHref(p.id)} className="adm-drill-row" data-page={p.id}>
            <span className="f"><b>{p.title}</b><br /><span className="mu">{p.desc}</span></span><span aria-hidden="true">‹</span>
          </Link>
        ))}
      </div>
    </section>
  );
}

function PageHost({ pages }: { pages: AdminPage[] }) {
  const { group = "", page = "", "*": tail = "" } = useParams();
  const loc = useLocation();
  const { me } = useSession();
  const id = `${group}/${page}`;
  if (!GROUPS.some((g) => g.key === group)) {
    const to = legacyTarget([group, page, tail].filter(Boolean).join("/"), loc.hash);
    return <Navigate to={to ?? "/admin"} replace />;
  }
  const def = pageById(id);
  if (!def || !ELEMENTS[id]) return <Navigate to={`/admin/${group}`} replace />;
  if ((me?.access.features_hidden ?? []).includes(`/admin/${id}`)) return <FeatureOffNote title={def.title} />;
  if (!pages.some((p) => p.id === id)) return <Forbidden what={def.title} />;
  return <Framed id={id}>{ELEMENTS[id]()}</Framed>;
}

function FeatureOffNote({ title }: { title: string }) {
  return (
    <section className="card" role="status" data-feature-off>
      <h2>«{title}» مطفأة</h2>
      <span className="mu">أطفأها المدير من «الإدارة ← المزايا». بياناتها محفوظة كما هي، وتعود متى أُعيد تشغيلها.</span>
      <div><Link className="btn sm" to="/admin/features">المزايا</Link></div>
    </section>
  );
}

/** إطار كل صفحة: من أين أنا (والرجوع على الهاتف)، والعنوان، ثم الصفحة، ثم «إعدادات مرتبطة». */
function Framed({ id, children }: { id: string; children: ReactNode }) {
  const { pages, special, hidden } = useAdminPages();
  const def = pageById(id)!;
  const g = GROUPS.find((x) => x.key === def.group);
  const special_ = id.startsWith("admin/");
  const seen = new Set([...pages, ...special].map((p) => p.id));
  const related = (def.related ?? []).filter((r) => (r.startsWith("/") ? !hidden.includes(r) : seen.has(r)));
  useFind();
  return (
    <div className="adm-page" data-admin-page={id}>
      <div className="adm-crumb">
        <Link to="/admin" className="adm-back">› الإدارة</Link>
        {!special_ && g && <> <span aria-hidden="true">/</span> <Link to={`/admin/${g.key}`} className="adm-back adm-gl">{g.title}</Link></>}
      </div>
      <div className="adm-title"><b>{def.title}</b> <span className="mu">{def.desc}</span></div>
      <div className="adm-body">{children}</div>
      {related.length > 0 && (
        <nav className="adm-related" aria-label="إعدادات مرتبطة">
          <span className="mu">إعدادات مرتبطة:</span>
          {related.map((r) => {
            const p = r.startsWith("/") ? null : pageById(r);
            const label = p ? p.title : OUTSIDE[r] ?? r;
            return <Link key={r} className="chip" to={pageHref(r)}>{label}</Link>;
          })}
        </nav>
      )}
    </div>
  );
}

const OUTSIDE: Record<string, string> = {
  "/engines": "المحركات (المساعد الذكي)", "/training": "التدريب", "/media-lab": "الصور والفيديو", "/audio-lab": "الصوت",
  "/stats": "الإحصاءات", "/reports": "التقارير", "/entities": "الأشخاص والجهات",
};

/** «?find=…» من البحث: تُبرز البطاقة أو الحقل الذي يحمل الاسم وتمرّر إليه. المحتوى يُحمَّل لاحقًا، فيُعاد البحث قليلًا. */
function useFind() {
  const loc = useLocation();
  const nav = useNavigate();
  useEffect(() => {
    const want = new URLSearchParams(loc.search).get("find");
    if (!want) return;
    let tries = 0;
    let found: Element | null = null;
    const t = window.setInterval(() => {
      tries += 1;
      const els = Array.from(document.querySelectorAll(".adm-body h2, .adm-body h3, .adm-body summary, .adm-body label, .adm-body legend, .adm-body b"));
      found = els.find((e) => (e.textContent ?? "").includes(want)) ?? null;
      if (found || tries > 25) {
        window.clearInterval(t);
        if (found) {
          const card = found.closest("section, details, .card") ?? found;
          card.scrollIntoView?.({ block: "center" });
          card.classList.add("adm-found");
          (found as HTMLElement).setAttribute?.("data-found", "1");
          window.setTimeout(() => card.classList.remove("adm-found"), 4000);
        }
        nav({ pathname: loc.pathname, hash: loc.hash }, { replace: true });
      }
    }, 150);
    return () => window.clearInterval(t);
  }, [loc.search]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** «ابحث في الإعدادات»: كل اسم إعداد في كل صفحة، لا العناوين وحدها. */
function SettingsSearch({ pages }: { pages: AdminPage[] }) {
  const [q, setQ] = useState("");
  const nav = useNavigate();
  const hits = useMemo(() => searchSettings(q, pages), [q, pages]);
  const go = (p: AdminPage, label: string) => {
    setQ("");
    nav(`${pageHref(p.id)}${label !== p.title ? `?find=${encodeURIComponent(label)}` : ""}`);
  };
  return (
    <div className="adm-search" role="search">
      <input className="inp" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="ابحث في الإعدادات: «تيليغرام»، «الطقس»…"
        aria-label="ابحث في الإعدادات" aria-controls="adm-hits" aria-expanded={!!q.trim()}
        onKeyDown={(e) => { if (e.key === "Enter" && hits[0]) go(hits[0].page, hits[0].label); if (e.key === "Escape") setQ(""); }} />
      {q.trim().length > 1 && (
        <ul id="adm-hits" className="adm-hits" aria-label="نتائج البحث في الإعدادات">
          {!hits.length && <li className="mu" style={{ padding: 8 }}>لا إعداد بهذا الاسم. جرّب كلمة أخرى.</li>}
          {hits.map((h) => (
            <li key={`${h.page.id}:${h.label}`}>
              <button type="button" onClick={() => go(h.page, h.label)} data-hit={h.page.id}>
                <b>{h.label}</b><span className="mu"> — {h.group}{h.label !== h.page.title ? ` ← ${h.page.title}` : ""}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export type { GroupKey };
