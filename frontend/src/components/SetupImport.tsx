// الإعداد الأول على جهاز أو خادم جديد: «لديك ملف نقل من جهاز سابق؟» يفتحه بدل إنشاء حساب مدير جديد.
// الحسابات وكلمات السر والبيانات والملفات تأتي من الملف؛ بعده يدخل المدير بكلمة سرّه القديمة.
import { useState } from "react";
import { apiForm } from "../api";
import { PasswordInput } from "../ui/PasswordInput";
import { type Job } from "../lib/jobs";
import { type ImportResult } from "../lib/transferImport";
import { waitImport } from "../lib/transferImport";

export function SetupImport({ needCode, code }: { needCode: boolean; code: string }) {
  const [file, setFile] = useState<File | null>(null);
  const [pass, setPass] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    if (!file) return;
    setBusy(true); setMsg(null);
    const form = new FormData();
    form.append("file", file); form.append("passphrase", pass); form.append("setup_code", code.trim());
    try {
      const first = await apiForm<Job<ImportResult>>("/api/setup/import", form);
      const r = await waitImport(first, (t) => setMsg({ ok: true, text: t }));
      setMsg({ ok: true, text: `فُتح ملف النقل (${r.records.toLocaleString("en")} سجل). ادخل الآن بحسابك وكلمة المرور من الجهاز السابق.` + (r.warnings?.length ? ` ${r.warnings.join(" ")}` : "") });
      setTimeout(() => { window.location.href = "/login"; }, 3500);
    } catch (x) { setMsg({ ok: false, text: (x as Error).message }); } finally { setBusy(false); }
  };
  return (
    <details className="setup-import" style={{ marginTop: 8 }}>
      <summary><b>تنقل من جهاز سابق؟ افتح ملف النقل</b></summary>
      <div style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 8 }}>
        <span className="mu" style={{ fontSize: 13 }}>أنشئ «ملف النقل» على الجهاز السابق من «الإدارة ← التخزين والإعدادات»، وافتحه هنا بعبارة مروره بدل إنشاء حساب جديد. تنتقل الحسابات والبيانات والملفات كلها.{needCode ? " اكتب رمز الإعداد أعلاه أولًا." : ""}</span>
        <input type="file" accept=".marsad" aria-label="ملف النقل" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <PasswordInput className="inp" autoComplete="off" value={pass} onChange={(e) => setPass(e.target.value)} placeholder="عبارة مرور ملف النقل" aria-label="عبارة مرور ملف النقل" />
        <button type="button" className="btn" disabled={busy || !file || pass.length < 8 || (needCode && !code.trim())}
          data-why={!file ? "اختر ملف النقل" : pass.length < 8 ? "اكتب عبارة مرور الملف" : "اكتب رمز الإعداد"} onClick={go}>{busy ? "يُفتح…" : "افتح ملف النقل"}</button>
        {msg && <div className={`msg ${msg.ok ? "" : "err"}`} role="status">{msg.text}</div>}
      </div>
    </details>
  );
}
