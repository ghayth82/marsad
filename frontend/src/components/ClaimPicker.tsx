// اختيار ادّعاء بالبحث في نصه أو من آخر الادّعاءات، بدل كتابة رقمه.
import { useEffect, useId, useState } from "react";
import { api } from "../api";
import { fmtDateAr } from "../lib/i18n";
import "../styles/evidence.css";

export type PickedClaim = { id: number; text: string };
type Row = { id: number; text: string; created_at?: string; first_seen_at?: string | null };

export function ClaimPicker({ value, onChange, label = "الادّعاء" }: { value: PickedClaim | null; onChange: (c: PickedClaim | null) => void; label?: string }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<Row[]>([]);
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState("");
  const listId = useId();
  useEffect(() => {
    if (value || !open) return;
    let live = true;
    const t = setTimeout(() => {
      api<Row[]>(`/api/claims?limit=8${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}`)
        .then((r) => { if (live) { setRows(r); setErr(""); } })
        .catch((x) => { if (live) setErr((x as Error).message); });
    }, q ? 250 : 0);
    return () => { live = false; clearTimeout(t); };
  }, [q, open, value]);

  if (value) {
    return (
      <div className="picker">
        <span className="mu" style={{ fontSize: 13, fontWeight: 600 }}>{label}</span>
        <div className="chosen" aria-label="الادّعاء المختار">
          <span className="clamp2">«{value.text}»</span>
          <button type="button" className="btn sm" onClick={() => { onChange(null); setQ(""); setOpen(true); }}>تغيير</button>
        </div>
      </div>
    );
  }
  return (
    <div className="picker">
      <label className="fld">{label}
        <input className="inp" role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" value={q}
               placeholder="اختر الادّعاء… (اكتب كلمة من نصه)" aria-label="اختر الادّعاء"
               onFocus={() => setOpen(true)} onChange={(e) => { setQ(e.target.value); setOpen(true); }}
               onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }} />
      </label>
      {open && (
        <div className="opts" role="listbox" id={listId} aria-label="الادّعاءات">
          {!q.trim() && rows.length > 0 && <span className="mu" style={{ padding: "6px 10px", fontSize: 12 }}>آخر الادّعاءات</span>}
          {rows.map((r) => (
            <button type="button" key={r.id} role="option" aria-selected={false} className="opt"
                    onClick={() => { onChange({ id: r.id, text: r.text }); setOpen(false); }}>
              <span className="clamp2">{r.text}</span>
              {(r.first_seen_at || r.created_at) && <span className="mu" style={{ fontSize: 12 }}>{fmtDateAr(r.first_seen_at || r.created_at)}</span>}
            </button>
          ))}
          {!rows.length && !err && <span className="mu" style={{ padding: 10 }}>{q.trim() ? "لا ادّعاء بهذا النص." : "لا ادّعاءات بعد. سجّل الادّعاء أولًا من «الشائعات»."}</span>}
          {err && <span className="msg err">{err}</span>}
        </div>
      )}
    </div>
  );
}
