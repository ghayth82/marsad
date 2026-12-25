// تقرير الأثر للممول (K5 N8): مقارنة بالفترة السابقة، خدمة الجمهور، التدريب، الأهداف، و«ملخص للممول».
// أعداد فقط دون بيانات شخصية؛ كل رقم برابط إلى مكانه.
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { LoadState, useLoad } from "../../ui/LoadState";

export type ImpactRow = { key: string; label: string; value: number | null; display: string; link: string; previous: number | null;
  previous_display: string; delta: number | null; delta_pct: number | null };
export type Target = { key: string; label: string; target: number; value: number | null; ok: boolean | null; ratio: number | null };
type Res = { rows: ImpactRow[]; targets: Target[]; method: string; projects: { id: number; name: string }[]; missed_twice: string[] };

const sign = (d: number | null) => (d == null ? "" : d > 0 ? `+${d}` : `${d}`);

export function deltaText(r: Pick<ImpactRow, "delta" | "delta_pct">): string {
  if (r.delta == null) return "—";
  if (r.delta === 0) return "دون تغيير";
  return `${sign(r.delta)}${r.delta_pct != null ? ` (${sign(r.delta_pct)}٪)` : ""}`;
}

export function TargetBars({ targets }: { targets: Target[] }) {
  if (!targets.length) return <span className="mu">لا أهداف مضبوطة. يضبطها المدير من «الإدارة ← غرفة الأخبار ← الأثر والأهداف».</span>;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }} data-targets>
      {targets.map((t) => (
        <div key={t.key}>
          <span>{t.label}: <b>{t.value ?? "—"}</b> من {t.target} {t.ok ? <span className="pill p-ok">تحقق</span> : t.ok === false ? <span className="pill p-warn">لم يتحقق</span> : null}</span>
          <div role="progressbar" aria-label={t.label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((t.ratio ?? 0) * 100)}
            style={{ height: 8, background: "var(--bd)", borderRadius: 4, overflow: "hidden" }}>
            <div style={{ width: `${Math.round((t.ratio ?? 0) * 100)}%`, height: "100%", background: t.ok ? "var(--ok)" : "var(--warn)" }} />
          </div>
        </div>
      ))}
      <span className="mu" style={{ fontSize: 12 }}>الأهداف داخلية للفريق كله، ولا ترتّب الأشخاص.</span>
    </div>
  );
}

export function ImpactTable({ rows }: { rows: ImpactRow[] }) {
  return (
    <div className="tw"><table data-impact-compare>
      <thead><tr><th>المؤشر</th><th>هذه الفترة</th><th>الفترة السابقة</th><th>الفرق</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.key}><td>{r.link ? <Link to={r.link}>{r.label}</Link> : r.label}</td><td>{r.display}</td><td>{r.previous_display}</td><td dir="auto">{deltaText(r)}</td></tr>
      ))}</tbody>
    </table></div>
  );
}

export function ImpactMore({ qs, canExport, project }: { qs: string; canExport?: boolean; project?: number }) {
  const params = new URLSearchParams(qs);
  if (project) params.set("project", String(project));
  const l = useLoad(() => api<Res>(`/api/newsroom/impact?${params}`), [params.toString()]);
  if (!l.data) return <LoadState l={l} what="المقارنة بالفترة السابقة" />;
  const d = l.data;
  return (
    <>
      <section className="card" data-impact-more>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <h2 style={{ flex: 1 }}>مقارنة بالفترة السابقة</h2>
          <ExportMenu href="/api/newsroom/impact/export" title="ملخص للممول" label="ملخص للممول" params={Object.fromEntries(params)}
            formats={canExport === false ? ["print", "text"] : ["docx", "print", "xlsx", "text"]} />
        </div>
        <span className="mu">خدمة الجمهور (البلاغات والاعتراضات والصفحات العامة)، والتصحيحات، والتدريب، ولغة كل تحقق، مع الفرق عن الفترة نفسها قبلها.</span>
        <ImpactTable rows={d.rows} />
      </section>
      <section className="card"><h2>الأهداف</h2><TargetBars targets={d.targets} />
        {d.missed_twice.length > 0 && <div className="msg warn" role="note">لم تتحقق شهرين متتاليين: {d.missed_twice.join("، ")}</div>}
      </section>
      <section className="card"><h2>طريقة الحساب</h2><span className="mu">{d.method}</span></section>
    </>
  );
}
