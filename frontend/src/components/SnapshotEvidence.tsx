// نسخة الصفحة المؤرشفة دليلًا: تنزيلها حزمة WACZ (تُفتح في ReplayWeb.page)، وختمها زمنيًا (RFC 3161) إن فعّل المدير جهة الختم.
import { useEffect, useState } from "react";
import { api } from "../api";

type Stamp = { id: number; ref_id: number; text: string; download: string };
let stampsCfg: Promise<boolean> | null = null;
const tsaOn = () => (stampsCfg ??= api<{ tsa: boolean }>("/api/labs/tools").then((t) => t.tsa).catch(() => false));

/** أختام لقائمة نسخ دفعة واحدة. */
export function useStamps(ids: number[]): [Record<number, Stamp>, (s: Stamp) => void] {
  const [m, setM] = useState<Record<number, Stamp>>({});
  const key = ids.join(",");
  useEffect(() => {
    if (!key) return;
    api<{ stamps: Stamp[] }>(`/api/labs/stamps?kind=snapshot&ids=${key}`).then((r) => setM(Object.fromEntries(r.stamps.map((s) => [s.ref_id, s])))).catch(() => {});
  }, [key]);
  return [m, (s) => setM((x) => ({ ...x, [s.ref_id]: s }))];
}

export function SnapshotEvidence({ id, stamp, onStamp, write }: { id: number; stamp?: Stamp; onStamp: (s: Stamp) => void; write: boolean }) {
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { tsaOn().then(setOn); }, []);
  return (
    <>
      <a className="btn sm" href={`/api/labs/snapshots/${id}/wacz`} title="حزمة أرشيف ويب قياسية تُفتح في ReplayWeb.page">حزمة الأرشيف (WACZ)</a>
      {stamp ? <a className="btn sm" href={stamp.download} title="رمز الختم الزمني (يُتحقق منه بـ openssl ts -verify)">{stamp.text}</a>
        : on && write && <button type="button" className="btn sm" disabled={busy} onClick={async () => {
          setBusy(true); setErr("");
          try { onStamp(await api<Stamp>("/api/labs/stamp", { method: "POST", body: { kind: "snapshot", id } })); }
          catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
        }}>{busy ? "يُختم…" : "اختمها زمنيًا"}</button>}
      {err && <span className="msg err" style={{ fontSize: 12 }}>{err}</span>}
    </>
  );
}
