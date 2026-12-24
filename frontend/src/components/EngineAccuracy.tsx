// دقة المحركات حسب المهمة أو اللهجة أو الموضوع: من قرارات الصحفيين مقابل اقتراحات المحركات. للبحث والاستئناس.
import { useEffect, useState } from "react";
import { api } from "../api";
import { ExportMenu } from "./ExportMenu";

type Row = { engine: string; group: string; task: string; agree: number; total: number; rate: number | null };
const BY = { task: "المهمة", dialect: "اللهجة", topic: "الموضوع" } as const;

export function EngineAccuracy() {
  const [by, setBy] = useState<keyof typeof BY>("dialect");
  const [d, setD] = useState<{ rows: Row[]; note: string } | null>(null);
  useEffect(() => { api<{ rows: Row[]; note: string }>(`/api/insights/engine-accuracy?by=${by}`).then(setD).catch(() => setD(null)); }, [by]);
  return (
    <section className="card" aria-labelledby="acc-h" data-engine-accuracy>
      <h2 id="acc-h">دقة المحركات حسب {BY[by]}</h2>
      <div className="seg" role="group" aria-label="التجميع">
        {(Object.keys(BY) as (keyof typeof BY)[]).map((k) => <button key={k} className={by === k ? "on" : ""} aria-pressed={by === k} onClick={() => setBy(k)}>{BY[k]}</button>)}
      </div>
      {d && <span className="mu">{d.note}</span>}
      {d && !d.rows.length && <span className="mu">لا قرارات بعد. تظهر الأرقام حين يقرر الصحفيون في مهام المساعد.</span>}
      {d && !!d.rows.length && <div className="tw"><table><thead><tr><th>المحرك</th><th>{BY[by]}</th><th>الاتفاق</th><th>عدد القرارات</th></tr></thead>
        <tbody>{d.rows.map((r, i) => <tr key={i}><td>{r.engine}</td><td>{r.group}</td><td>{r.rate == null ? "—" : `${Math.round(r.rate * 100)}٪`}</td><td>{r.total}</td></tr>)}</tbody></table></div>}
      <ExportMenu href={`/api/insights/engine-accuracy?by=${by}`} title="دقة المحركات" label="صدّر الجدول (للبحث)" formats={["xlsx", "csv", "docx"]} />
    </section>
  );
}
