import { useEffect, useState, type FormEvent } from "react";
import { PasswordInput } from "../ui/PasswordInput";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, type Me } from "../api";
import { DEFAULT_FRAME, Frame } from "../components/Frame";
import { useSession } from "../session";
import { SetupImport } from "../components/SetupImport";

function AuthCard({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <Frame prefs={DEFAULT_FRAME}>
      <div className="center">
        <div className="card auth">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <span className="logo" aria-hidden="true" style={{ margin: 0 }}>م</span>
            <div><h2 style={{ fontSize: 18 }}>{title}</h2>{sub && <span className="mu">{sub}</span>}</div>
          </div>
          {children}
        </div>
      </div>
    </Frame>
  );
}

type Errs = Record<string, string>;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** فحص الحقول بالعربية قبل الإرسال (بدل رسائل المتصفح الإنجليزية). */
function checks(f: Record<string, string>, need: { email?: boolean; password?: boolean; newPassword?: boolean; confirm?: boolean }): Errs {
  const e: Errs = {};
  if (need.email) {
    if (!f.email.trim()) e.email = "اكتب بريدك الإلكتروني.";
    else if (!EMAIL.test(f.email.trim())) e.email = "البريد غير صحيح. اكتبه هكذا: name@example.com";
  }
  if (need.password && !f.password) e.password = "اكتب كلمة المرور.";
  if (need.newPassword) {
    if (!f.password) e.password = "اختر كلمة مرور.";
    else if (f.password.length < 10) e.password = `كلمة المرور قصيرة: ${f.password.length} من 10 أحرف على الأقل. أضف كلمات أو أرقامًا.`;
  }
  if (need.confirm && f.password && f.confirm !== f.password) e.confirm = f.confirm ? "كلمتا المرور غير متطابقتين. أعد كتابة التأكيد." : "أعد كتابة كلمة المرور للتأكيد.";
  return e;
}

function FieldErr({ id, errs }: { id: string; errs: Errs }) {
  return errs[id] ? <span id={`err-${id}`} className="field-err" role="alert">{errs[id]}</span> : null;
}

const inv = (id: string, errs: Errs) => (errs[id] ? { "aria-invalid": true as const, "aria-describedby": `err-${id}` } : {});

function useSubmit(fn: () => Promise<void>, validate: () => Errs = () => ({})) {
  const [err, setErr] = useState("");
  const [errs, setErrs] = useState<Errs>({});
  const [busy, setBusy] = useState(false);
  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErr("");
    const v = validate();
    setErrs(v);
    if (Object.keys(v).length) {
      (e.currentTarget as HTMLFormElement).querySelector<HTMLElement>(`[name="${Object.keys(v)[0]}"]`)?.focus();
      return;
    }
    setBusy(true);
    try { await fn(); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
  };
  return { err, errs, busy, onSubmit };
}

export function Setup() {
  const { setMe } = useSession();
  const nav = useNavigate();
  const [f, setF] = useState({ full_name: "", email: "", password: "", confirm: "", setup_code: "" });
  // على الخادم: رمز الإعداد الذي طبعه أمر التثبيت (فلا يُنشئ حساب المدير أول من يصل)
  const [needCode, setNeedCode] = useState(false);
  useEffect(() => { api<{ setup_code_required?: boolean }>("/api/setup").then((s) => setNeedCode(!!s.setup_code_required)).catch(() => {}); }, []);
  const { err, errs, busy, onSubmit } = useSubmit(async () => {
    setMe(await api<Me>("/api/setup", { method: "POST", body: { full_name: f.full_name, email: f.email.trim(), password: f.password, setup_code: f.setup_code.trim() } }));
    nav("/?welcome=1");
  }, () => checks(f, { email: true, newPassword: true, confirm: true }));
  return (
    <AuthCard title="مرحبًا بك في مرصد التحقق" sub="أنشئ حساب المدير لتبدأ">
      <form noValidate onSubmit={onSubmit} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <label className="fld">الاسم<input className="inp" name="full_name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} autoComplete="name" /></label>
        <label className="fld">البريد<input className="inp" name="email" type="email" required dir="ltr" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} autoComplete="email" {...inv("email", errs)} /><FieldErr id="email" errs={errs} /></label>
        <label className="fld">كلمة المرور (10 أحرف على الأقل)<PasswordInput className="inp" name="password" required minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" {...inv("password", errs)} /><FieldErr id="password" errs={errs} /></label>
        <label className="fld">تأكيد كلمة المرور<PasswordInput className="inp" name="confirm" required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} autoComplete="new-password" {...inv("confirm", errs)} /><FieldErr id="confirm" errs={errs} /></label>
        {needCode && (
          <label className="fld">رمز الإعداد
            <input className="inp" name="setup_code" required dir="ltr" autoComplete="off" spellCheck={false} placeholder="XXXX-XXXX-XXXX-XXXX"
              value={f.setup_code} onChange={(e) => setF({ ...f, setup_code: e.target.value })} />
            <span className="mu" style={{ fontSize: 13 }}>رمز لمرة واحدة طبعه أمر التثبيت على الخادم في آخر سطوره، فلا يُنشئ حساب المدير غيرك. نسيته؟ اكتب على الخادم: <b dir="ltr">marsad setup-code</b></span>
          </label>)}
        {err && <div className="msg err" role="alert">{err}</div>}
        <button className="btn pri" disabled={busy}>إنشاء حساب المدير</button>
      </form>
      <SetupImport needCode={needCode} code={f.setup_code} />
    </AuthCard>
  );
}

export function Login() {
  const { setMe } = useSession();
  const [f, setF] = useState({ email: "", password: "", totp: "" });
  const [needTotp, setNeedTotp] = useState(false);
  const { err, errs, busy, onSubmit } = useSubmit(async () => {
    try {
      setMe(await api<Me>("/api/auth/login", { method: "POST", body: { ...f, email: f.email.trim(), totp: f.totp || null } }));
    } catch (e) {
      if ((e as Error).message.includes("رمز التحقق")) setNeedTotp(true);
      throw e;
    }
  }, () => checks(f, { email: true, password: true }));
  return (
    <AuthCard title="تسجيل الدخول" sub="مرصد التحقق">
      <form noValidate onSubmit={onSubmit} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <label className="fld">البريد<input className="inp" name="email" type="email" required dir="ltr" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} autoComplete="username" {...inv("email", errs)} /><FieldErr id="email" errs={errs} /></label>
        <label className="fld">كلمة المرور<PasswordInput className="inp" name="password" required value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="current-password" {...inv("password", errs)} /><FieldErr id="password" errs={errs} /></label>
        {needTotp && (
          <label className="fld">رمز التحقق بخطوتين<input className="inp" inputMode="numeric" dir="ltr" autoFocus value={f.totp} onChange={(e) => setF({ ...f, totp: e.target.value })} autoComplete="one-time-code" /></label>
        )}
        {err && <div className="msg err" role="alert">{err}</div>}
        <button className="btn pri" disabled={busy}>دخول</button>
        <span className="mu" style={{ fontSize: 14 }} data-forgot>نسيت كلمة المرور؟ اطلب من مدير البرنامج «إعادة تعيين كلمة المرور»، فيعطيك رابطًا جديدًا تختار به كلمة مرور أخرى.</span>
      </form>
    </AuthCard>
  );
}

export function AcceptInvite() {
  const { setMe } = useSession();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [f, setF] = useState({ full_name: "", password: "", confirm: "", totp: "" });
  const [needTotp, setNeedTotp] = useState(false);
  // «يظهر في الشهادة وقوائم الصف» للمتدرّب وحده؛ الزميل الصحفي لا شهادة له ولا صف
  const [learner, setLearner] = useState(false);
  useEffect(() => {
    const t = params.get("token");
    if (t) api<{ learner: boolean; full_name?: string }>("/api/invite/info", { method: "POST", body: { token: t } }).then((r) => {
      setLearner(!!r.learner);
      if (r.full_name) setF((cur) => (cur.full_name ? cur : { ...cur, full_name: r.full_name! }));  // الاسم الذي كتبه المدير
    }).catch(() => {});
  }, [params]);
  const { err, errs, busy, onSubmit } = useSubmit(async () => {
    try {
      setMe(await api<Me>("/api/invite/accept", { method: "POST", body: { token: params.get("token") ?? "", password: f.password, full_name: f.full_name, totp: f.totp || null } }));
    } catch (e) {
      if ((e as Error).message.includes("رمز التحقق")) setNeedTotp(true);
      throw e;
    }
    nav("/?welcome=1");
  }, () => checks(f, { newPassword: true, confirm: true }));
  return (
    <AuthCard title="قبول الدعوة" sub="اختر كلمة مرورك لتبدأ">
      <form noValidate onSubmit={onSubmit} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <label className="fld">{learner ? "اسمك الكامل (يظهر في الشهادة وقوائم الصف)" : "اسمك الكامل (يراه زملاؤك)"}<input className="inp" name="full_name" value={f.full_name} maxLength={200} autoComplete="name" onChange={(e) => setF({ ...f, full_name: e.target.value })} /></label>
        <label className="fld">كلمة المرور (10 أحرف على الأقل)<PasswordInput className="inp" name="password" required minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" {...inv("password", errs)} /><FieldErr id="password" errs={errs} /></label>
        <label className="fld">تأكيد كلمة المرور<PasswordInput className="inp" name="confirm" required value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} autoComplete="new-password" {...inv("confirm", errs)} /><FieldErr id="confirm" errs={errs} /></label>
        {needTotp && (
          <label className="fld">رمز التحقق بخطوتين (من تطبيقك)<input className="inp" inputMode="numeric" dir="ltr" autoFocus value={f.totp} onChange={(e) => setF({ ...f, totp: e.target.value })} autoComplete="one-time-code" /></label>
        )}
        {err && <div className="msg err" role="alert">{err}</div>}
        <button className="btn pri" disabled={busy}>متابعة</button>
      </form>
    </AuthCard>
  );
}
