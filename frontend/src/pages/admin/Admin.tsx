import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { ApiAccess } from "./ApiAccess";
import { Audit } from "./Audit";
import { Forbidden } from "../../ui/Forbidden";
import { useCan } from "../../session";
import { Roles } from "./Roles";
import { BackupPage } from "./BackupPage";
import { Settings, SystemHealth } from "./System";
import { Transparency } from "./Transparency";
import { Users } from "./Users";
import { Privacy } from "./Privacy";
import { Partners } from "./Partners";
import { Security } from "./Security";
import { DeskAdmin } from "../deskx/Admin";
import { Newsroom } from "../newsroom/Newsroom";
import { Quality } from "./Quality";
import { AssistantRules } from "../agents/AssistantRules";
import { AgentsAdmin } from "../agents/AgentsAdmin";
import { Glossary } from "./Glossary";

export function Admin() {
  const can = useCan();
  const tabs = [
    { to: "users", label: "المستخدمون", ok: can("users.manage") },
    { to: "roles", label: "الأدوار", ok: can("users.manage") },
    { to: "settings", label: "التخزين والإعدادات", ok: can("system.manage") || can("users.manage") },
    { to: "backup", label: "النسخ الاحتياطي", ok: can("system.manage") },
    { to: "health", label: "صحة النظام", ok: can("system.manage") },
    { to: "audit", label: "سجل العمليات", ok: can("audit.view") },
    { to: "api", label: "ربط برامج أخرى", ok: can("api.manage") },
    { to: "transparency", label: "صفحة الشفافية", ok: can("users.manage") || can("system.manage") },
    { to: "privacy", label: "حماية البيانات الشخصية", ok: can("users.manage") || can("system.manage") },
    { to: "partners", label: "المراصد الشريكة والمطابقة", ok: can("users.manage") || can("system.manage") },
    { to: "public", label: "الصفحات العامة والطقس", ok: can("users.manage") || can("system.manage") },
    { to: "newsroom", label: "غرفة الأخبار", ok: can("users.manage") || can("system.manage") || can("verdicts.approve") || can("stats.team") },
    { to: "security", label: "الأمان", ok: can("users.manage") || can("system.manage") || can("verdicts.approve") },
    { to: "quality", label: "جودة التحليل العربي", ok: can("system.manage") },
    { to: "assistant", label: "المساعد الذكي", ok: can("engines.manage") },
    { to: "agents", label: "وكلاء التحقق", ok: can("engines.manage") },
    { to: "glossary", label: "قاموس المصطلحات", ok: can("system.manage") || can("verdicts.approve") },
  ].filter((t) => t.ok);
  if (!tabs.length) return <Forbidden />;
  return (
    <>
      <nav className="tabs" aria-label="أقسام الإدارة">
        {tabs.map((t) => <NavLink key={t.to} to={`/admin/${t.to}`} className={({ isActive }) => (isActive ? "on" : "")}>{t.label}</NavLink>)}
      </nav>
      <Routes>
        <Route index element={<Navigate to={`/admin/${tabs[0].to}`} replace />} />
        <Route path="users" element={can("users.manage") ? <Users /> : <Forbidden />} />
        <Route path="roles" element={can("users.manage") ? <Roles /> : <Forbidden />} />
        <Route path="settings" element={<Settings />} />
        <Route path="backup" element={can("system.manage") ? <BackupPage /> : <Forbidden />} />
        <Route path="health" element={can("system.manage") ? <SystemHealth /> : <Forbidden />} />
        <Route path="audit" element={can("audit.view") ? <Audit /> : <Forbidden />} />
        <Route path="api" element={can("api.manage") ? <ApiAccess /> : <Forbidden />} />
        <Route path="transparency" element={can("users.manage") || can("system.manage") ? <Transparency /> : <Forbidden />} />
        <Route path="privacy" element={can("users.manage") || can("system.manage") ? <Privacy /> : <Forbidden />} />
        <Route path="public" element={can("users.manage") || can("system.manage") ? <DeskAdmin /> : <Forbidden />} />
        <Route path="newsroom/*" element={can("users.manage") || can("system.manage") || can("verdicts.approve") || can("stats.team") ? <Newsroom /> : <Forbidden />} />
        <Route path="partners" element={can("users.manage") || can("system.manage") ? <Partners /> : <Forbidden />} />
        <Route path="quality" element={can("system.manage") ? <Quality /> : <Forbidden />} />
        <Route path="assistant" element={can("engines.manage") ? <AssistantRules /> : <Forbidden />} />
        <Route path="agents" element={can("engines.manage") ? <AgentsAdmin /> : <Forbidden />} />
        <Route path="glossary" element={can("system.manage") || can("verdicts.approve") ? <Glossary /> : <Forbidden />} />
        <Route path="security" element={can("users.manage") || can("system.manage") || can("verdicts.approve") ? <Security /> : <Forbidden />} />
        <Route path="*" element={<Navigate to={`/admin/${tabs[0].to}`} replace />} />
      </Routes>
    </>
  );
}
