// أدوات المدرّس في الحصة: رمز الانضمام على شاشة العرض مع رمز QR، دعوة قائمة بريد دفعة واحدة (لصقًا أو من ملف CSV)
// مع تصدير الروابط CSV أو قصاصات مطبوعة بـ QR لكل طالب، و«لوحة الحصة»: من انضم، ومن سلّم، ونسبة كل حكم دون أسماء.
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { api } from "../../api";
import { countAr } from "../../lib/i18n";
import { askConfirm } from "../../ui/confirm";
import { useDialog } from "../../ui/useDialog";
import { useSubmit } from "../../ui/LoadState";

const STUDENTS = { one: "طالب", two: "طالبان", few: "طلاب", many: "طالبًا", zero: "لا طلاب" };
const EMAILS = { one: "بريد", two: "بريدان", few: "عناوين بريد", many: "عنوان بريد", zero: "لا بريد" };

/** عناوين البريد من نص ملصوق أو ملف CSV (أي عمود، أي فاصل)، دون تكرار. */
export function parseEmails(text: string): { email: string; name: string }[] {
  const out = new Map<string, { email: string; name: string }>();
  for (const line of (text || "").split(/\r?\n/)) {
    const cells = line.split(/[,;\t]/).map((c) => c.trim().replace(/^"|"$/g, ""));
    const e = cells.find((c) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(c));
    if (e) {
      const key = e.toLowerCase();
      const name = cells.find((c) => c && c !== e && !/@/.test(c) && /[\u0600-\u06FFA-Za-z]/.test(c) && !/^(email|البريد|الاسم|name)$/i.test(c)) ?? "";
      if (!out.has(key)) out.set(key, { email: key, name });
    } else {
      for (const m of line.matchAll(/[^\s@,;<>"]+@[^\s@,;<>"]+\.[^\s@,;<>"]+/g)) {
        const key = m[0].toLowerCase();
        if (!out.has(key)) out.set(key, { email: key, name: "" });
      }
    }
  }
  return [...out.values()];
}

export function useQr(text: string, size = 512): string {
  const [src, setSrc] = useState("");
  useEffect(() => {
    if (!text) { setSrc(""); return; }
    QRCode.toDataURL(text, { margin: 1, width: size, errorCorrectionLevel: "M" }).then(setSrc).catch(() => setSrc(""));
  }, [text, size]);
  return src;
}

/** «اعرض للصف»: الرمز بخط كبير ورمز QR يفتح صفحة الانضمام، بملء الشاشة لجهاز العرض. */
export function ShowToClass({ code, name, onClose }: { code: string; name: string; onClose: () => void }) {
  const url = `${location.origin}/training/classes?code=${encodeURIComponent(code)}`;
  const src = useQr(url, 640);
  const box = useDialog<HTMLDivElement>(onClose);
  useEffect(() => { box.current?.requestFullscreen?.().catch(() => {}); return () => { if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {}); }; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div ref={box} className="class-show" role="dialog" aria-modal="true" aria-label={`رمز الانضمام إلى ${name}`} data-show-class>
      <h2 style={{ margin: 0, fontSize: 28 }}>{name}</h2>
      <span style={{ fontSize: 22 }}>ادخل «تعلّم ← الصفوف» واكتب رمز الانضمام، أو امسح الرمز بهاتفك:</span>
      <div className="code" aria-label={`الرمز ${code.split("").join(" ")}`}>{code}</div>
      {src && <img src={src} alt="رمز QR لصفحة الانضمام" />}
      <button type="button" className="btn pri" onClick={onClose}>إغلاق (Esc)</button>
    </div>
  );
}

type Sent = { email: string; name: string; status: string; link: string; error?: string };

/** دعوة قائمة: يُلصق البريد أو يُرفع ملف CSV من شؤون الطلاب، ثم تُصدَّر الروابط أو تُطبع قصاصات بـ QR. */
export function BulkInvite({ cid, className, onDone }: { cid: number; className: string; onDone: () => unknown }) {
  const [text, setText] = useState("");
  const [rows, setRows] = useState<Sent[]>([]);
  const [busy, guard] = useSubmit();
  const [prog, setProg] = useState("");
  const list = parseEmails(text);
  const send = () => guard(async () => {
    if (list.length > 10 && !(await askConfirm({ message: `ستُسجَّل ${countAr(list.length, EMAILS)} دعوات. البرنامج لا يرسل بريدًا: تُرسل الروابط أنت.`, ok: "سجّل الدعوات" }))) return;
    const out: Sent[] = [];
    for (const [i, x] of list.entries()) {
      setProg(`${i + 1} من ${list.length}`);
      try {
        const r = await api<{ invite: { link?: string; status_ar: string } }>(`/api/classroom/classes/${cid}/invite`, { method: "POST", body: { email: x.email, full_name: x.name } });
        out.push({ ...x, status: r.invite.status_ar, link: r.invite.link ? location.origin + r.invite.link : "" });
      } catch (e) { out.push({ ...x, status: "تعذّرت", link: "", error: (e as Error).message }); }
    }
    setRows(out); setProg(""); setText("");
    await onDone();
  });
  const csv = () => {
    const esc = (v: string) => `"${v.replace(/"/g, '""')}"`;
    const body = "\ufeff" + ["البريد,الاسم,الحالة,الرابط", ...rows.map((r) => [r.email, r.name, r.status, r.link].map(esc).join(","))].join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([body], { type: "text/csv;charset=utf-8" }));
    a.download = `دعوات - ${className}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  };
  const slips = async () => {
    const w = window.open("", "_blank");
    if (!w) return;
    const items = await Promise.all(rows.filter((r) => r.link).map(async (r) => ({ ...r, qr: await QRCode.toDataURL(r.link, { margin: 1, width: 220 }) })));
    const esc = (v: string) => v.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]!));
    w.document.write(`<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8"><title>قصاصات الدعوة — ${esc(className)}</title>
<style>body{font-family:system-ui,'Noto Sans Arabic',sans-serif;margin:12mm}.s{display:inline-flex;gap:10px;align-items:center;width:46%;margin:1%;padding:8px;border:1px dashed #888;break-inside:avoid;vertical-align:top}
.s img{width:30mm;height:30mm}.s small{direction:ltr;display:block;word-break:break-all;color:#444}</style>
${items.map((r) => `<div class="s"><img src="${r.qr}" alt=""><div><b>${esc(r.name || r.email)}</b><br>صف «${esc(className)}»<br>امسح الرمز أو افتح الرابط لتفعيل حسابك والانضمام.<small>${esc(r.link)}</small></div></div>`).join("")}
<script>setTimeout(()=>print(),300)</script></html>`);
    w.document.close();
  };
  return (
    <section className="card" aria-labelledby="bi-h" data-bulk-invite>
      <h2 id="bi-h">ادعُ قائمة طلاب</h2>
      <span className="mu" style={{ fontSize: 14 }}>الصق عناوين البريد (سطر لكل طالب، ويجوز معه الاسم بفاصلة)، أو ارفع ملف CSV من شؤون الطلاب. لا يُضاف أحد دون موافقته، والبرنامج لا يرسل بريدًا.</span>
      <textarea className="inp" rows={5} dir="auto" value={text} onChange={(e) => setText(e.target.value)} aria-label="قائمة عناوين الطلاب" placeholder={"ghayth@example.com, غيث\nstudent@example.com"} />
      <label className="btn sm" tabIndex={0} role="button" style={{ alignSelf: "flex-start", cursor: "pointer" }}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.currentTarget.querySelector("input")?.click(); } }}>اختر ملف CSV
        <input type="file" className="sr" tabIndex={-1} accept=".csv,.txt,text/csv,text/plain" aria-label="ملف CSV بعناوين الطلاب"
          onChange={async (e) => { const f = e.target.files?.[0]; const body = f && f.size < 2_000_000 ? await f.text() : ""; if (body) setText((t) => (t ? t + "\n" : "") + body); e.target.value = ""; }} />
      </label>
      {!!text.trim() && <span className="mu">{list.length ? `وُجد ${countAr(list.length, EMAILS)}.` : "لم يُوجد بريد صحيح بعد."}</span>}
      <button type="button" className="btn pri" disabled={busy || !list.length} onClick={send}>{busy ? `تُسجَّل الدعوات… ${prog}` : "سجّل الدعوات"}</button>
      {!!rows.length && <>
        <div className="msg ok" role="status">سُجّلت {countAr(rows.filter((r) => !r.error).length, EMAILS)}{rows.some((r) => r.error) ? `، وتعذّر ${countAr(rows.filter((r) => r.error).length, EMAILS)}` : ""}. أرسل الروابط بنفسك.</div>
        <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
          <button type="button" className="btn sm" onClick={csv}>نزّل الروابط (CSV)</button>
          <button type="button" className="btn sm" disabled={!rows.some((r) => r.link)} onClick={slips}>اطبع قصاصات بـ QR</button>
        </div>
        {rows.filter((r) => r.error).map((r) => <span key={r.email} className="mu" style={{ fontSize: 13 }} dir="auto">{r.email}: {r.error}</span>)}
      </>}
    </section>
  );
}

type Board = { students: number; joined: { name: string; joined_at: string | null; activated: boolean }[]; assignments: { id: number; title: string }[];
  assignment: null | { id: number; title: string; exercises: number; submitted: string[]; waiting: string[]; answers: number; labels: Record<string, number>;
    solution_shown: boolean; correct: string[] } };

/** «لوحة الحصة»: تتحدّث كل 10 ثوانٍ. نسب الأحكام دون أسماء، تُعرض على الصف دون إحراج أحد. */
export function ClassBoard({ cid }: { cid: number }) {
  const [aid, setAid] = useState<number | null>(null);
  const [b, setB] = useState<Board | null>(null);
  const [err, setErr] = useState("");
  const [hideNames, setHideNames] = useState(false);
  const [busy, guard] = useSubmit();
  const load = () => api<Board>(`/api/classroom/classes/${cid}/board${aid ? `?aid=${aid}` : ""}`).then((x) => { setB(x); setErr(""); }).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); const t = setInterval(load, 10000); return () => clearInterval(t); }, [cid, aid]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!b) return err ? <div className="msg err" role="alert">{err}</div> : <span className="mu" role="status">يُحمَّل…</span>;
  const a = b.assignment;
  const total = a ? Object.values(a.labels).reduce((x, y) => x + y, 0) : 0;
  return (
    <section className="card" aria-labelledby="bd-h" data-class-board>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <h2 id="bd-h" style={{ flex: 1 }}>لوحة الحصة</h2>
        <label className="chk"><input type="checkbox" checked={hideNames} onChange={(e) => setHideNames(e.target.checked)} />أخفِ الأسماء (للعرض على الصف)</label>
        <button type="button" className="btn sm" onClick={load}>تحديث</button>
      </div>
      <span className="mu">تتحدّث وحدها كل 10 ثوانٍ. انضم {countAr(b.joined.length, STUDENTS)}.</span>
      {!hideNames && !!b.joined.length && <span className="mu" style={{ fontSize: 14 }}>{b.joined.map((j) => j.name).join("، ")}</span>}
      {!b.assignments.length && <span className="mu">لا واجب منشور بعد. انشر واجبًا لتظهر هنا الإجابات.</span>}
      {!!b.assignments.length && <label className="fld" style={{ maxWidth: 420 }}>الواجب الحالي
        <select className="inp" value={a?.id ?? ""} onChange={(e) => setAid(Number(e.target.value))}>
          {b.assignments.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select></label>}
      {a && <>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <span className="pill p-ok">سلّم {countAr(a.submitted.length, STUDENTS)}</span>
          <span className="pill p-n">لم يسلّم {countAr(a.waiting.length, STUDENTS)}</span>
        </div>
        {!hideNames && a.waiting.length > 0 && <span className="mu" style={{ fontSize: 14 }}>لم يسلّم بعد: {a.waiting.join("، ")}</span>}
        <h3 style={{ margin: "8px 0 0" }}>ما اختاره الطلاب (دون أسماء)</h3>
        {!total && <span className="mu">لا إجابات بعد.</span>}
        <div className="board-bars" role="list">
          {Object.entries(a.labels).sort((x, y) => y[1] - x[1]).map(([k, v]) => (
            <div key={k} className="board-bar" role="listitem" aria-label={`${k}: ${Math.round((100 * v) / total)}٪`}>
              <b>{k}{a.solution_shown && a.correct.includes(k) ? " ✓" : ""}</b>
              <span className="t"><span className="b" style={{ display: "block", width: `${Math.round((100 * v) / total)}%` }} /></span>
              <span>{Math.round((100 * v) / total)}٪</span>
            </div>
          ))}
        </div>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          {!a.solution_shown
            ? <button type="button" className="btn pri" disabled={busy} onClick={() => guard(async () => {
              if (!(await askConfirm({ title: "اكشف الحل للجميع", message: "يظهر الحل النموذجي لكل من سلّم، وتُقفل إجابته فلا يعدّلها. من لم يسلّم يراه حين يسلّم. الدرجات لا تتغير.", ok: "اكشف الحل" }))) return;
              await api(`/api/classroom/assignments/${a.id}/solution`, { method: "POST", body: { reveal: true } }); await load();
            })}>اكشف الحل للجميع</button>
            : <span className="msg ok" role="status">كُشف الحل لمن سلّم{a.correct.length ? `: ${a.correct.join("، ")}` : ""}.</span>}
        </div>
      </>}
    </section>
  );
}
