// «الإدارة ← المزايا» (E5): يطفئ المدير ما لا تستعمله غرفة أخباره. المطفأ يختفي من القائمة والمسارات ويرفضه الخادم،
// وبياناته باقية كما هي؛ يعود بضغطة. لا «حزم جاهزة» ولا زر «فريق صغير» (قرار غيث): كل ميزة بمفتاحها.
import { useState } from "react";
import { api } from "../../api";
import { useSession } from "../../session";
import { askConfirm } from "../../ui/confirm";
import { LoadState, useLoad, useSubmit } from "../../ui/LoadState";

type F = { key: string; name: string; what: string; enabled: boolean };

export function Features() {
  const l = useLoad(() => api<{ features: F[] }>("/api/admin/features"), []);
  const { me, refresh } = useSession();
  const [m, setM] = useState<{ k: "ok" | "err"; t: string } | null>(null);
  const [busy, guard] = useSubmit();
  const canEdit = !!me && ["users.manage", "system.manage"].some((p) => me.access.effective.includes(p));
  const toggle = (f: F) => guard(async () => {
    setM(null);
    if (f.enabled && !(await askConfirm({ title: `إطفاء «${f.name}»`, ok: "أطفئها",
      message: `${f.what} تختفي من القائمة عند الجميع، ويرفضها البرنامج نفسه. لا يُحذف شيء: البيانات تبقى، وتعيدها من هنا متى شئت.` }))) return;
    try {
      const r = await api<{ message: string }>(`/api/admin/features/${f.key}`, { method: "PUT", body: { enabled: !f.enabled } });
      setM({ k: "ok", t: r.message });
      await l.reload();
      await refresh();
    } catch (x) { setM({ k: "err", t: (x as Error).message }); }
  });
  const off = l.data?.features.filter((f) => !f.enabled).length ?? 0;
  return (
    <section className="card" aria-labelledby="ft-h" data-features>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <h2 id="ft-h" style={{ flex: 1, margin: 0 }}>المزايا</h2>
        {l.data && <span className={`pill ${off ? "p-warn" : "p-ok"}`}>{off ? `مطفأة: ${off}` : "كلها تعمل"}</span>}
      </div>
      <span className="mu">أطفئ ما لا تستعمله غرفة أخبارك، فتقصر القائمة على الجميع. المطفأ ليس محذوفًا: بياناته تبقى كما هي، وتعيده متى شئت.</span>
      {!canEdit && <div className="msg">تشغيل المزايا وإطفاؤها للمدير وحده. هذه القائمة لتعرف ما يعمل.</div>}
      <LoadState l={l} what="المزايا" />
      {m && <div className={`msg ${m.k}`} role={m.k === "err" ? "alert" : "status"}>{m.t}</div>}
      {l.data && (
        <ul className="adm-feats">
          {l.data.features.map((f) => (
            <li key={f.key} className="row" data-feature={f.key} style={{ flexWrap: "wrap", gap: 8 }}>
              <span className="f"><b>{f.name}</b> <span className={`pill ${f.enabled ? "p-ok" : "p-n"}`}>{f.enabled ? "تعمل" : "مطفأة"}</span><br />
                <span className="mu" style={{ fontSize: 14 }}>{f.what}</span></span>
              {canEdit && <button type="button" className={`btn sm${f.enabled ? "" : " pri"}`} disabled={busy} onClick={() => toggle(f)}
                aria-label={`${f.enabled ? "أطفئ" : "شغّل"} ${f.name}`}>{f.enabled ? "أطفئ" : "شغّل"}</button>}
            </li>
          ))}
        </ul>
      )}
      <span className="mu" style={{ fontSize: 13 }}>كل تشغيل وإطفاء يُكتب في «سجل العمليات» باسم من فعله.</span>
    </section>
  );
}
