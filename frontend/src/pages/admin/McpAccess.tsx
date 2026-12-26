// O3: «أدوات الذكاء الاصطناعي (MCP)» — مفتاح القراءة، رموز بصلاحية «القراءة عبر MCP»، مقاطع إعداد جاهزة، و«جرّب الآن».
import { useEffect, useState } from "react";
import { api } from "../../api";
import { askConfirm } from "../../ui/confirm";
import { useSubmit } from "../../ui/LoadState";
import { countAr, fmtDateAr } from "../../lib/i18n";

type McpToken = { id: number; name: string; prefix: string; revoked: boolean; expired: boolean; expires_at: string | null;
  last_used_at: string | null; uses: number; owner_id: number | null; owner: string };
type Configs = { claude_desktop: string; claude_code: string; claude_code_cmd: string; opencode: string;
  env_windows?: string; env_unix?: string; env_var?: string; git_note?: string };
type ClientKey = "claude_desktop" | "claude_code" | "opencode";
type Tool = { name: string; title: string; description: string };
export type McpData = { enabled: boolean; url: string; tokens: McpToken[]; configs: Configs; tools: Tool[]; per_minute: number;
  people: { id: number; name: string }[] };
type TryOut = { protocol: string; tools: Tool[]; sample: string; warnings: string[] };

const CLIENTS: { key: ClientKey; label: string; where: string }[] = [
  { key: "claude_desktop", label: "Claude Desktop", where: "الصقه في ملف claude_desktop_config.json (الإعدادات ← المطوّر ← تعديل الإعداد). يحتاج Node.js على الجهاز." },
  { key: "claude_code", label: "Claude Code", where: "ضع الرمز في متغير البيئة MARSAD_MCP_TOKEN (الأمر تحت)، ثم الصق الإعداد في ملف ‎.mcp.json أو استعمل الأمر. الملف لا يحمل الرمز نفسه." },
  { key: "opencode", label: "opencode", where: "ضع الرمز في متغير البيئة MARSAD_MCP_TOKEN (الأمر تحت)، ثم الصق الإعداد في opencode.json. الملف لا يحمل الرمز نفسه." },
];

export const TOOL_WORDS = { one: "أداة", two: "أداتان", few: "أدوات", many: "أداة", fem: true };

export function McpAccess() {
  const [d, setD] = useState<McpData | null>(null);
  const [err, setErr] = useState("");
  const [f, setF] = useState({ name: "", owner_id: "", expires_days: 180 });
  const [fresh, setFresh] = useState<{ name: string; token: string; configs: Configs } | null>(null);
  const [tab, setTab] = useState<ClientKey>("claude_desktop");
  const [tried, setTried] = useState<TryOut | null>(null);
  const [busy, guard] = useSubmit();
  const load = () => api<McpData>("/api/admin/mcp").then(setD).catch((x) => setErr((x as Error).message));
  useEffect(() => { load(); }, []);
  if (!d) return err ? <div className="msg err">{err}</div> : null;
  const configs = fresh?.configs ?? d.configs;
  const copy = (t: string) => navigator.clipboard?.writeText(t);
  return (
    <section className="card" aria-labelledby="mcp-h" data-mcp>
      <h2 id="mcp-h">أدوات الذكاء الاصطناعي (MCP)</h2>
      <span className="mu">يسأل الصحفي مرصد من داخل Claude أو opencode: «هل تحققنا من هذا؟». للقراءة فقط: الأحكام المعتمدة المنشورة وحدها،
        دون السري ولا المرتبط بتحقيق ولا ما يذكر أشخاصًا عاديين، ودون أسماء الفريق أو الملاحظات الداخلية أو أرقام المرسلين.</span>
      {err && <div className="msg err">{err}</div>}
      <label className="chk" style={{ marginTop: 8 }}>
        <input type="checkbox" checked={d.enabled} onChange={async (e) => {
          const on = e.target.checked;
          if (on && !(await askConfirm({ message: "السماح لأدوات الذكاء الاصطناعي بالقراءة من مرصد؟ تقرأ الأحكام المعتمدة المنشورة فقط، بالرموز التي تنشئها هنا، ويُسجَّل كل استعلام.", ok: "اسمح" }))) return;
          try { setD(await api<McpData>("/api/admin/mcp", { method: "PUT", body: { enabled: on } })); } catch (x) { setErr((x as Error).message); }
        }} />
        اسمح لأدوات الذكاء الاصطناعي بالقراءة من مرصد (MCP)
      </label>
      <span className="mu" style={{ fontSize: 12 }}>العنوان: <code dir="ltr">{d.url}</code> · حد القراءة {countAr(d.per_minute, { one: "طلب", two: "طلبان", few: "طلبات", many: "طلبًا" })} في الدقيقة لكل رمز · القفل السريع لصاحب الرمز يوقفه حتى يرفعه.</span>

      <h3>رموز MCP</h3>
      {!d.tokens.length && <span className="mu">لا رموز بعد.</span>}
      {d.tokens.map((t) => (
        <div key={t.id} className="row" data-mcp-token>
          <span className="f"><b>{t.name}</b> <span className="mu" dir="ltr">{t.prefix}…</span><br />
            <span className="mu">لـ{t.owner || "—"} · ينتهي {fmtDateAr(t.expires_at)} · آخر استعمال {fmtDateAr(t.last_used_at)} ({t.uses})</span></span>
          {!t.revoked && (
            <select className="inp" style={{ width: 150 }} aria-label={`صاحب الرمز ${t.name}`} value={t.owner_id ?? ""} onChange={async (e) => {
              try { setD(await api<McpData>(`/api/admin/mcp/tokens/${t.id}/owner`, { method: "PUT", body: { owner_id: e.target.value ? Number(e.target.value) : null } })); }
              catch (x) { setErr((x as Error).message); }
            }}>
              <option value="">من أنشأه</option>
              {d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          )}
          <span className={`pill ${t.revoked || t.expired ? "p-n" : "p-ok"}`}>{t.revoked ? "مسحوب" : t.expired ? "منتهٍ" : "فعّال"}</span>
          {!t.revoked && <button className="btn sm danger" onClick={async () => {
            if (await askConfirm({ message: `سحب الرمز «${t.name}»؟ تتوقف الأداة التي تستعمله فورًا.`, ok: "اسحب الرمز", danger: true })) {
              await api(`/api/api-access/tokens/${t.id}`, { method: "DELETE" }); load(); } }}>سحب</button>}
        </div>
      ))}
      <form className="row" style={{ flexWrap: "wrap", gap: 6, alignItems: "flex-end" }} onSubmit={(e) => { e.preventDefault(); guard(async () => {
        setErr("");
        try {
          const r = await api<{ token?: string; name?: string; configs?: Configs; pending_approval?: boolean; message?: string }>("/api/admin/mcp/tokens",
            { method: "POST", body: { name: f.name, owner_id: f.owner_id ? Number(f.owner_id) : null, expires_days: f.expires_days } });
          if (r.pending_approval) { setErr(r.message ?? "ينتظر موافقة شخص ثانٍ."); return; }
          setFresh({ name: r.name ?? "", token: r.token ?? "", configs: r.configs ?? d.configs }); setF({ ...f, name: "" }); load();
        } catch (x) { setErr((x as Error).message); }
      }); }}>
        <label className="fld">اسم الرمز<input className="inp" required value={f.name} placeholder="Claude عند رنا" onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="fld">لمن؟
          <select className="inp" value={f.owner_id} onChange={(e) => setF({ ...f, owner_id: e.target.value })}>
            <option value="">لي</option>
            {d.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select></label>
        <label className="fld">ينتهي بعد (يوم)<input className="inp" type="number" min={1} max={3650} style={{ width: 90 }} value={f.expires_days} onChange={(e) => setF({ ...f, expires_days: Number(e.target.value) })} /></label>
        <button className="btn sm pri" disabled={busy}>أنشئ رمز MCP</button>
      </form>

      {fresh && (
        <div className="card" style={{ borderColor: "var(--ac)", padding: 10 }} data-mcp-fresh>
          <b>الرمز «{fresh.name}»</b>
          <span className="mu">انسخه الآن؛ لن يظهر مرة أخرى. الإعداد تحته فيه الرمز جاهزًا.</span>
          <code className="blk" dir="ltr">{fresh.token}</code>
          <div style={{ display: "flex", gap: 6 }}>
            <button className="btn sm" type="button" onClick={() => copy(fresh.token)}>نسخ الرمز</button>
            <button className="btn sm" type="button" onClick={() => setFresh(null)}>نسختُه</button>
          </div>
        </div>
      )}

      <h3>إعداد جاهز للنسخ</h3>
      <div role="tablist" aria-label="الأداة" style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        {CLIENTS.map((c) => <button key={c.key} type="button" role="tab" aria-selected={tab === c.key} className={`btn sm${tab === c.key ? " pri" : ""}`} onClick={() => setTab(c.key)}>{c.label}</button>)}
      </div>
      <span className="mu" style={{ fontSize: 12 }}>{CLIENTS.find((c) => c.key === tab)?.where} {fresh ? "" : "ضع رمزك مكان «<الرمز>»."}</span>
      <pre dir="ltr" data-mcp-config style={{ whiteSpace: "pre-wrap", fontSize: 12, textAlign: "left" }}>{configs[tab]}</pre>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        <button className="btn sm" type="button" onClick={() => copy(configs[tab])}>نسخ الإعداد</button>
        {tab === "claude_code" && <button className="btn sm" type="button" onClick={() => copy(configs.claude_code_cmd)}>نسخ الأمر</button>}
      </div>
      {tab === "claude_code" && <pre dir="ltr" style={{ whiteSpace: "pre-wrap", fontSize: 12, textAlign: "left" }}>{configs.claude_code_cmd}</pre>}
      {tab !== "claude_desktop" && configs.env_windows && (
        <div data-mcp-env>
          <span className="mu" style={{ fontSize: 12 }}>متغير البيئة (ويندوز ثم ماك ولينكس)، مرة واحدة على جهازك:</span>
          <pre dir="ltr" style={{ whiteSpace: "pre-wrap", fontSize: 12, textAlign: "left" }}>{configs.env_windows}{"\n"}{configs.env_unix}</pre>
          {configs.git_note && <span className="msg warn" style={{ fontSize: 12 }}>{configs.git_note}</span>}
        </div>
      )}

      <h3>جرّب الآن</h3>
      <span className="mu" style={{ fontSize: 12 }}>يجري المصافحة نفسها التي تجريها الأداة ويعرض الأدوات ونموذجًا من أحدث الأحكام كما تراه، دون رمز ودون أثر في السجل.</span>
      <div><button className="btn sm" type="button" data-hint="يعرض ما تراه أداة الذكاء الاصطناعي: الأدوات ونموذجًا من أحدث الأحكام، دون أثر في السجل." disabled={busy} onClick={() => guard(async () => {
        try { setTried(await api<TryOut>("/api/admin/mcp/try", { method: "POST" })); } catch (x) { setErr((x as Error).message); }
      })}>جرّب الآن</button></div>
      {tried && (
        <div data-mcp-try role="status">
          {tried.warnings.map((w) => <div key={w} className="msg warn">{w}</div>)}
          <span className="mu">يعمل · البروتوكول <bdi dir="ltr">{tried.protocol}</bdi> · {countAr(tried.tools.length, TOOL_WORDS)}:</span>
          <ul>{tried.tools.map((t) => <li key={t.name}><code dir="ltr">{t.name}</code> — {t.title}</li>)}</ul>
          <div className="mu" style={{ whiteSpace: "pre-wrap", fontSize: 13 }}>{tried.sample}</div>
        </div>
      )}
    </section>
  );
}
