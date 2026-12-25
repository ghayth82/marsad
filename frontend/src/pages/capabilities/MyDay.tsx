// «ماذا فعلتُ اليوم»: ما عملتَ عليه اليوم من سجل العمليات (ادّعاءات، أدلة، أحكام)، وسجل تسليم للمناوبة التالية.
import { DateField } from "../../ui/DateField";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { countAr, fmtDateAr } from "../../lib/i18n";
import { LoadState, useLoad } from "../../ui/LoadState";

type Day = { date: string; total: number; claims: number; groups: { key: string; label: string; items: { at: string; label: string; target: string; link: string }[] }[] };

const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export function MyDay() {
  // «اليوم» يحدده الخادم بتوقيت غرفة الأخبار، لا بتوقيت جهاز المستخدم (قد يختلفان قرب منتصف الليل أو في السفر)
  const [date, setDate] = useState("");
  const [today, setToday] = useState("");
  const l = useLoad(() => api<Day>(date ? `/api/me/day?date=${date}` : "/api/me/day"), [date], { keep: true });
  const d = l.data;
  useEffect(() => { if (d && !date) { setToday(d.date); setDate(d.date); } }, [d, date]);
  return (
    <section className="card" aria-labelledby="day-h" data-my-day style={{ maxWidth: 860 }}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <h2 id="day-h" style={{ flex: 1 }}>ماذا فعلتُ اليوم</h2>
        <DateField label="اليوم" hideLabel compact style={{ width: 190 }} value={date} max={today || isoDay(new Date())} onChange={(v) => v && setDate(v)} />
        <ExportMenu href="/api/me/day" params={{ date }} title="سجل التسليم" label="سجل التسليم للمناوبة" formats={["docx", "print", "text"]} />
      </div>
      <LoadState l={l} what="سجل اليوم" />
      {d && <span className="mu">{fmtDateAr(d.date)} · {countAr(d.total, { one: "عمل واحد", two: "عملان", few: "أعمال", many: "عملًا", zero: "لا أعمال" })} · {countAr(d.claims, { one: "شائعة", two: "شائعتان", few: "شائعات", many: "شائعة", zero: "لا شائعات" })}</span>}
      {d && !d.groups.length && <span className="mu">لا شيء مسجّل في هذا اليوم.</span>}
      {d?.groups.map((g) => (
        <div key={g.key}>
          <h3>{g.label} ({g.items.length})</h3>
          {g.items.map((x, i) => (
            <div key={i} className="row"><span className="mu" dir="ltr" style={{ minWidth: 48 }}>{x.at}</span>
              <span className="f">{x.label}{x.target ? <span className="mu"> · {x.link ? <Link to={x.link}>{x.target}</Link> : x.target}</span> : null}</span></div>
          ))}
        </div>
      ))}
    </section>
  );
}
