// «ماذا فعلتُ اليوم»: ما عملتَ عليه اليوم من سجل العمليات (ادّعاءات، أدلة، أحكام)، وسجل تسليم للمناوبة التالية.
import { DateField } from "../../ui/DateField";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { ExportMenu } from "../../components/ExportMenu";
import { countAr, fmtDateAr } from "../../lib/i18n";
import { LoadState, useLoad } from "../../ui/LoadState";

type Day = { date: string; total: number; claims: number; open?: string[]; groups: { key: string; label: string; items: { at: string; label: string; target: string; link: string }[] }[] };

const isoDay = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export function MyDay() {
  // «اليوم» يحدده الخادم بتوقيت غرفة الأخبار، لا بتوقيت جهاز المستخدم (قد يختلفان قرب منتصف الليل أو في السفر)
  const [date, setDate] = useState("");
  const [today, setToday] = useState("");
  const [note, setNote] = useState("");
  const l = useLoad(() => api<Day>(date ? `/api/me/day?date=${date}` : "/api/me/day"), [date], { keep: true });
  const d = l.data;
  useEffect(() => { if (d && !date) { setToday(d.date); setDate(d.date); } }, [d, date]);
  return (
    <section className="card" aria-labelledby="day-h" data-my-day style={{ maxWidth: 860 }}>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <h2 id="day-h" style={{ flex: 1 }}>ماذا فعلتُ اليوم</h2>
        <DateField label="اليوم" hideLabel compact style={{ width: 190 }} value={date} max={today || isoDay(new Date())} onChange={(v) => v && setDate(v)} />
        <ExportMenu href="/api/me/day" params={{ date, note }} title="سجل التسليم" label="سجل التسليم للمناوبة" formats={["docx", "print", "text"]} />
      </div>
      <LoadState l={l} what="سجل اليوم" />
      {d && <span className="mu">{fmtDateAr(d.date)} · {countAr(d.total, { one: "عمل واحد", two: "عملان", few: "أعمال", many: "عملًا", zero: "لا أعمال" })} · {countAr(d.claims, { one: "شائعة", two: "شائعتان", few: "شائعات", many: "شائعة", zero: "لا شائعات" })}</span>}
      {d && !d.groups.length && <span className="mu">لا شيء مسجّل في هذا اليوم.</span>}
      <HandoffBox open={d?.open ?? []} note={note} setNote={setNote} />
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

/** «للمناوبة التالية»: ما بقي مفتوحًا باسمك فعلًا، وملاحظتك، و«سلّم المناوبة» فيصل التسليم إلى المناوب التالي حتى يضغط «استلمتُ» (K5 B9/N4). */
function HandoffBox({ open, note, setNote }: { open: string[]; note: string; setNote: (v: string) => void }) {
  const [to, setTo] = useState("");
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const people = useLoad(() => api<{ people: { id: number; name: string }[] }>("/api/newsroom/handoffs"), []);
  return (
    <div data-handoff>
      <h3>للمناوبة التالية</h3>
      {open.length ? <ul style={{ margin: 0 }}>{open.map((x, i) => <li key={i}>{x}</li>)}</ul>
        : <span className="mu">لا شيء مفتوح باسمك: لا شائعات مُسندة، ولا اقتراحات تنتظر، ولا اعتراضات أو بلاغات تنتظر ردك.</span>}
      <label className="fld">ملاحظة للمناوب التالي<textarea className="inp" rows={2} style={{ height: "auto" }} dir="auto" value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <select className="inp" style={{ width: 220 }} aria-label="إلى" value={to} onChange={(e) => setTo(e.target.value)}>
          <option value="">إلى المناوب التالي</option>{people.data?.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
        <button type="button" className="btn sm pri" onClick={async () => {
          setMsg(null);
          try { await api("/api/newsroom/handoffs", { method: "POST", body: { note, to_user_id: to ? Number(to) : null } }); setMsg({ k: "ok", t: "سُلّمت المناوبة. تبقى في الرئيسية عند المستلِم حتى يضغط «استلمتُ»." }); }
          catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
        }}>سلّم المناوبة</button>
      </div>
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </div>
  );
}
