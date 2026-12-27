// «حدث جارٍ» على الرئيسية وصفحة الشائعات (r5 #7): ما دام حدث مفتوحًا، سطر واحد يفتح غرفته بضغطة،
// وفيه عدد شائعاته وما ينتظر الاعتماد وما يطابق كلماته ولم يُضف بعد (يُضاف بضغطة، لا وحده).
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { countAr } from "../lib/i18n";

type Ev = { id: number; title: string; kind_ar: string; claims: number; pending: number; suggested: number; link: string };

export function crisisLine(e: Ev): string {
  const parts = [countAr(e.claims, { one: "شائعة", two: "شائعتان", few: "شائعات", many: "شائعة", zero: "لا شائعات بعد", fem: true })];
  if (e.pending) parts.push(`${e.pending} بانتظار الاعتماد`);
  if (e.suggested) parts.push(`${e.suggested} مقترحة للإضافة`);
  return `حدث جارٍ: ${e.title} — ${parts.join("، ")}`;
}

export function CrisisBanner() {
  const [rows, setRows] = useState<Ev[]>([]);
  useEffect(() => { api<{ events: Ev[] }>("/api/crisis/active").then((r) => setRows(r.events)).catch(() => setRows([])); }, []);
  if (!rows.length) return null;
  return (
    <div className="msg warn" role="status" data-crisis-banner style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      {rows.map((e) => (
        <span key={e.id} style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <b style={{ flex: 1 }}>{crisisLine(e)}</b>
          <Link className="btn sm" to={e.link}>افتح غرفة الحدث</Link>
        </span>
      ))}
    </div>
  );
}
