// من يفتح الصفحة نفسها الآن: نبضة كل 8 ثوانٍ (الخادم ينسى من غاب 20 ثانية)، و«يكتب» لمن يحرّر، ومغادرة الصفحة تُبلَّغ فورًا.
import { useEffect, useState } from "react";
import { api } from "../api";
import { visibleInterval } from "../lib/visible";

export function Presence({ path, editing = false }: { path: string; editing?: boolean }) {
  const [others, setOthers] = useState<{ user_id: number; name: string; editing: boolean }[]>([]);
  useEffect(() => {
    let alive = true;
    const beat = () => api<{ others: typeof others }>("/api/presence", { method: "POST", body: { path, editing } })
      .then((r) => alive && setOthers(r.others)).catch(() => {});
    const stop = visibleInterval(beat, 8000);  // الصفحة مخفية: لا نبضات (K4)
    return () => { alive = false; stop(); };
  }, [path, editing]);
  useEffect(() => () => { api(`/api/presence?path=${encodeURIComponent(path)}`, { method: "DELETE" }).catch(() => {}); }, [path]);
  if (!others.length) return null;
  return (
    <div className="msg" role="status" aria-label="الحاضرون" style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
      <span>يعمل هنا الآن:</span>
      {others.map((o) => <span key={o.user_id} className={`pill ${o.editing ? "p-warn" : "p-ac"}`}>{o.name}{o.editing ? " · يكتب" : ""}</span>)}
    </div>
  );
}
