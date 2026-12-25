// «القفل السريع» (وضع السفر): عند الحدود أو تحت الضغط. يقفل دفتر المصادر، ويخرجك من كل الأجهزة،
// ويخفي تحقيقاتك والشائعات الحساسة حتى ترفعه برمز الرجوع أو برمز استرداد الدفتر.
import { useEffect, useState } from "react";
import { api } from "../api";
import { askConfirm } from "../ui/confirm";

type St = { locked: boolean; hide: boolean; locked_at: string | null; prepared: boolean; has_vault_code: boolean };

export function QuickLock() {
  const [st, setSt] = useState<St | null>(null);
  const [hide, setHide] = useState(true);
  const [code, setCode] = useState("");
  const [shown, setShown] = useState("");
  const [done, setDone] = useState("");
  const [msg, setMsg] = useState<{ k: string; t: string } | null>(null);
  const load = () => api<St>("/api/me/quick-lock").then(setSt).catch(() => setSt(null));
  useEffect(() => { load(); }, []);
  if (!st) return null;
  if (done) return (
    <div className="card" style={{ padding: 12 }} data-quick-lock>
      <div className="msg warn" role="status">قُفل دفترك وخرجت من كل الأجهزة. رمز الرجوع يظهر الآن مرة واحدة، احفظه بعيدًا عن هذا الجهاز: <bdi dir="ltr"><b>{done}</b></bdi></div>
      <button className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => window.location.assign("/")}>حفظته، انتقل إلى الدخول</button>
    </div>
  );
  const prepare = async () => {
    try { const r = await api<St & { code: string }>("/api/me/quick-lock/prepare", { method: "POST" }); setShown(r.code); setSt(r); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  };
  const lock = async () => {
    if (!(await askConfirm({ message: "قفل سريع الآن؟ يُقفل دفتر مصادرك وتخرج من كل الأجهزة، وتحتاج رمز الرجوع لترى ما أخفيته.", ok: "اقفل الآن", danger: true }))) return;
    try {
      const r = await api<{ code: string | null; message: string }>("/api/me/quick-lock", { method: "POST", body: { hide } });
      if (r.code) { setDone(r.code); return; }
      window.location.assign("/");
    } catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  };
  const release = async (e: React.FormEvent) => {
    e.preventDefault();
    try { const r = await api<St & { message: string }>("/api/me/quick-lock/release", { method: "POST", body: { code } }); setMsg({ k: "ok", t: r.message }); setCode(""); setSt(r); }
    catch (x) { setMsg({ k: "err", t: (x as Error).message }); }
  };
  return (
    <div className="card" style={{ padding: 12 }} data-quick-lock aria-labelledby="ql-h">
      <h3 id="ql-h" style={{ margin: 0 }}>القفل السريع (للسفر أو تحت الضغط)</h3>
      {st.locked ? <>
        <div className="msg warn" role="status">القفل السريع مفعّل{st.hide ? ": تحقيقاتك والشائعات الحساسة مخفية، ودفتر مصادرك مقفل." : ": دفتر مصادرك مقفل."}</div>
        <form className="row" style={{ gap: 6, flexWrap: "wrap" }} onSubmit={release}>
          <label className="fld">رمز الرجوع أو رمز استرداد الدفتر<input className="inp" dir="ltr" autoComplete="off" required minLength={6} value={code} onChange={(e) => setCode(e.target.value)} /></label>
          <button className="btn sm pri">ارفع القفل</button>
        </form>
      </> : <>
        <span className="mu">ضغطة واحدة: يُقفل دفتر مصادرك، وتخرج من كل الأجهزة، وتختفي تحقيقاتك والشائعات الحساسة عن حسابك حتى ترفع القفل برمز الرجوع. لا يُحذف شيء.</span>
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button className="btn sm" onClick={prepare}>{st.prepared ? "رمز رجوع جديد" : "جهّز رمز الرجوع"}</button>
          <span className="mu">{st.prepared ? "رمز الرجوع جاهز." : "جهّزه قبل السفر واحفظه بعيدًا عن الجهاز (ورقة، أو مع زميل)."}</span>
        </div>
        {shown && <div className="msg warn" role="status">رمز الرجوع (يظهر مرة واحدة): <bdi dir="ltr"><b>{shown}</b></bdi></div>}
        <label className="chk"><input type="checkbox" checked={hide} onChange={(e) => setHide(e.target.checked)} />أخفِ تحقيقاتي والشائعات الحساسة حتى أرفع القفل</label>
        <button className="btn sm danger" style={{ alignSelf: "flex-start" }} onClick={lock}>اقفل الآن</button>
      </>}
      {msg && <div className={`msg ${msg.k}`} role="status">{msg.t}</div>}
    </div>
  );
}
