// «سرعة الاستجابة» في الإحصاءات: الوسيط من أول ظهور إلى اعتماد الحكم، بحسب الأولوية والموضوع والمنصة وعضو الفريق.
import { api } from "../../api";
import { durationAr } from "../../lib/i18n";
import { LoadState, useLoad } from "../../ui/LoadState";

type Row = { label: string; n: number; median_h: number | null; fastest_h: number | null; slowest_h: number | null; publisher_corrected?: number };
type T = { overall: Row & { median_text: string }; by_priority: Row[]; by_topic: Row[]; by_platform: Row[]; by_member: Row[];
  urgent_sla: { n: number; in_sla: number; pct: number | null; rule: string }; note: string };

function Table({ title, rows, extra }: { title: string; rows: Row[]; extra?: boolean }) {
  if (!rows.length) return null;
  return (
    <section className="card">
      <h3>{title}</h3>
      <div className="tw"><table>
        <thead><tr><th>البند</th><th>الأحكام</th><th>الوسيط</th><th>الأسرع</th><th>الأبطأ</th>{extra && <th>صحّحه ناشره</th>}</tr></thead>
        <tbody>{rows.map((r) => <tr key={r.label}><td>{r.label}</td><td>{r.n}</td><td>{durationAr(r.median_h)}</td><td>{durationAr(r.fastest_h)}</td><td>{durationAr(r.slowest_h)}</td>
          {extra && <td>{r.publisher_corrected ?? 0}</td>}</tr>)}</tbody>
      </table></div>
    </section>
  );
}

export function Turnaround({ qs }: { qs: string }) {
  const l = useLoad(() => api<T>(`/api/stats/turnaround?${qs}`), [qs], { keep: true });
  const t = l.data;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }} data-turnaround>
      <LoadState l={l} what="سرعة الاستجابة" />
      {t && <>
        <section className="card">
          <h2>سرعة الاستجابة</h2>
          <span className="mu">{t.note}</span>
          <b>الوسيط من أول ظهور الشائعة إلى اعتماد حكمها: {t.overall.n ? t.overall.median_text : "لا أحكام في الفترة"}</b>
          {t.urgent_sla.n > 0 && <span>الشائعات العاجلة ضمن المهلة: {t.urgent_sla.in_sla} من {t.urgent_sla.n} ({t.urgent_sla.pct}٪) — {t.urgent_sla.rule}</span>}
        </section>
        <Table title="بحسب الأولوية" rows={t.by_priority} />
        <Table title="بحسب الموضوع" rows={t.by_topic} extra />
        <Table title="بحسب المنصة" rows={t.by_platform} />
        <Table title="بحسب عضو الفريق" rows={t.by_member} />
      </>}
    </div>
  );
}
