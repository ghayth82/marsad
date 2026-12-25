// «دليل التدريب» الكامل في ملف مستقل يُحمَّل حين يُفتح (نصه نحو 350 كيلوبايت): الواجهة الأولى أخف على هاتف بـ 3G.
// عامل الخدمة يحفظه بعد أول فتح، فيُقرأ دون اتصال.
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { MdView, parseMd } from "../../lib/markdown";
import { manualFor } from "../../manual";
import { visiblePermissions } from "../../nav";
import { useSession } from "../../session";

type RoleRow = { key: string; name_ar: string; permissions: string[] };

/** «دليل التدريب»: النص الكامل خطوة بخطوة، لدورك أو لأي دور (للمدير)، يُطبع أو يُحفظ PDF. */
export function Manual() {
  const { me } = useSession();
  const [roles, setRoles] = useState<RoleRow[] | null>(null);
  const isAdmin = !!me && ["users.manage", "system.manage"].some((p) => me.access.effective.includes(p));
  const [who, setWho] = useState<string>("me");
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
  const parts = useMemo(() => manualFor(perms).map((p) => ({ ...p, blocks: parseMd(p.md) })), [perms]);
  if (!me) return null;
  const choices: [string, string][] = [["me", "ما أستطيعه أنا"],
    ...((isAdmin && roles ? roles : me.access.roles.filter((r) => r.active)).map((r) => [r.key, `دور ${r.name_ar}`] as [string, string])),
    ...(isAdmin ? [["all", "الدليل كاملًا"] as [string, string]] : [])];
  const label = choices.find(([k]) => k === who)?.[1] ?? "";
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }} data-manual>
      <section className="card no-print">
        <h2>دليل التدريب</h2>
        <span className="mu">كل وظيفة خطوة بخطوة، بنص الأزرار كما تراه، مع «ما الذي تراه» وتمرين. يظهر لك ما يخص الدور المختار وحده. اطبعه أو احفظه PDF من زر الطباعة.</span>
        <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}>
          <label className="fld" style={{ minWidth: 220 }}>الدليل لـ
            <select className="inp" value={who} onChange={(e) => setWho(e.target.value)}>{choices.map(([k, t]) => <option key={k} value={k}>{t}</option>)}</select></label>
          <button type="button" className="btn pri" onClick={() => window.print()}>اطبع الدليل / احفظه PDF</button>
          <Link className="btn" to="/help">الدليل المختصر والمهام</Link>
        </div>
        <nav aria-label="فهرس دليل التدريب"><ol className="manual-toc">{parts.map((p) => <li key={p.key}><a href={`#${p.id}`}>{p.title}</a></li>)}</ol></nav>
      </section>
      <article className="card manual" dir="rtl" lang="ar">
        <p className="mu" style={{ margin: 0 }}>دليل التدريب الكامل — {label}. الأوقات كلها بتوقيت عمّان.</p>
        {parts.map((p) => <section key={p.key} id={p.id}><MdView blocks={p.blocks} /></section>)}
      </article>
    </div>
  );
}
