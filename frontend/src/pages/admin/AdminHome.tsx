// «الإدارة ← يحتاج انتباهك» (E5): أول ما يراه المدير. بطاقات حالة (عمر النسخة، خطوات الإعداد، ما ينتظر الاعتماد،
// مقترحات القاموس، التحديث، مشكلات صحة النظام) كل منها بزر إلى مكان إصلاحه، ثم المجموعات السبع.
import { Link } from "react-router-dom";
import { api } from "../../api";
import { LoadState, useLoad } from "../../ui/LoadState";
import { GROUPS, type AdminPage } from "./registry";

type Card = { key: string; level: "ok" | "warn" | "err"; title: string; text: string; to: string; action: string; count?: number; more?: string[] };
type Attention = { cards: Card[]; features_off: { key: string; name: string }[]; can_features: boolean };

const LEVEL = { err: "يحتاج إصلاحًا", warn: "انتبه", ok: "بخير" } as const;

export function AdminHome({ pages, phone }: { pages: AdminPage[]; phone: boolean }) {
  const l = useLoad(() => api<Attention>("/api/admin/attention"), []);
  const d = l.data;
  const need = d ? d.cards.filter((c) => c.level !== "ok") : [];
  return (
    <div className="adm-page" data-admin-page="home">
      <section className="card" aria-labelledby="att-h" data-attention>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <h2 id="att-h" style={{ flex: 1, margin: 0 }}>يحتاج انتباهك</h2>
          {d && <span className={`pill ${need.length ? "p-warn" : "p-ok"}`}>{need.length ? `${need.length} يحتاج نظرة` : "كل شيء بخير"}</span>}
        </div>
        <LoadState l={l} what="ما يحتاج انتباهك" />
        {d && !d.cards.length && <span className="mu">لا شيء يخصك هنا الآن.</span>}
        {d && (
          <div className="adm-cards">
            {d.cards.map((c) => (
              <article key={c.key} className={`adm-card lv-${c.level}`} data-att={c.key} aria-label={c.title}>
                <div className="row" style={{ gap: 6 }}>
                  <b className="f">{c.title}</b>
                  <span className={`pill ${c.level === "ok" ? "p-ok" : c.level === "err" ? "p-bad" : "p-warn"}`}>{LEVEL[c.level]}</span>
                </div>
                <span>{c.text}</span>
                {c.more && c.more.length > 0 && <ul className="mu" style={{ margin: 0, paddingInlineStart: 18, fontSize: 14 }}>{c.more.map((m) => <li key={m}>{m}</li>)}</ul>}
                <div><Link className={`btn sm${c.level === "ok" ? "" : " pri"}`} to={c.to}>{c.action}</Link></div>
              </article>
            ))}
          </div>
        )}
        {d && d.features_off.length > 0 && (
          <span className="mu" data-features-off>مطفأة الآن: {d.features_off.map((f) => `«${f.name}»`).join("، ")}. <Link to="/admin/features">المزايا</Link></span>
        )}
      </section>
      <section className="card" aria-labelledby="grp-h">
        <h2 id="grp-h">{phone ? "أقسام الإدارة" : "المجموعات"}</h2>
        {!phone && <span className="mu">كل إعداد في مكان واحد. لا تعرف أين؟ اكتب اسمه في «ابحث في الإعدادات» أعلاه.</span>}
        <GroupList pages={pages} />
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <Link className="btn sm" to="/admin/setup">الإعداد الأول</Link>
          <Link className="btn sm" to="/admin/features">المزايا</Link>
        </div>
      </section>
    </div>
  );
}

/** قائمة الهاتف (والصفحة الأولى): المجموعات، ولكل مجموعة صفحاتها. */
export function GroupList({ pages }: { pages: AdminPage[] }) {
  return (
    <nav className="adm-drill" aria-label="مجموعات الإدارة">
      {GROUPS.map((g) => {
        const sub = pages.filter((p) => p.group === g.key);
        if (!sub.length) return null;
        return (
          <Link key={g.key} to={`/admin/${g.key}`} className="adm-drill-row" data-group={g.key}>
            <span className="f"><b>{g.title}</b><br /><span className="mu">{sub.map((p) => p.title).join("، ")}</span></span>
            <span aria-hidden="true">‹</span>
          </Link>
        );
      })}
    </nav>
  );
}

