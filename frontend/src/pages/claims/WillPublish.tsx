// «ما سيُنشر» داخل خطوة الاعتماد (E4، r5 #5): المحرّر يرى البطاقة والرد و«كيف تحققنا» قبل أن يعتمد، فيوقّع على القطعة كاملة.
// ومعه «اعتمد «كيف تحققنا» معه» (اختياري): بعد اعتماد الحكم يُعتمد الشرح العام بالنص الظاهر هنا، وإلا يُقال صراحة إنه لم يُعتمد.
import { useEffect, useState } from "react";
import { api } from "../../api";

export type Preview = {
  verdict_id: number; label: string; label_full: string; grade: string; headline: string;
  card: { label_full: string; truth: string; claim_short: string; org: string; grade_plain: string; correction: string };
  whatsapp: string; x: string; x_len: number; org_missing: boolean; link_hint: string;
  how: { text: string; status: string; status_ar: string; needs_privacy: boolean };
  privacy: { open: string[]; private_people: boolean };
};

/** بعد اعتماد الحكم: يُعتمد «كيف تحققنا» بنصه الحالي. يعيد رسالة لا ترمي: الحكم اعتُمد في كل الأحوال. */
export async function approveHowwe(cid: number, privacyChecked: boolean): Promise<{ ok: boolean; text: string }> {
  try {
    const h = await api<{ available: boolean; updated_at?: string | null; status: string }>(`/api/claims/${cid}/howwe`);
    if (!h.available) return { ok: false, text: "«كيف تحققنا» لم يُعتمد: يُكتب بعد اعتماد الحكم." };
    if (h.status === "approved") return { ok: true, text: "«كيف تحققنا» معتمد." };
    await api(`/api/claims/${cid}/howwe/approve`, { method: "POST", body: { approve: true, base_updated_at: h.updated_at ?? "", privacy_checked: privacyChecked } });
    return { ok: true, text: "واعتُمد «كيف تحققنا» معه." };
  } catch (x) {
    return { ok: false, text: `أما «كيف تحققنا» فلم يُعتمد: ${(x as Error).message} اعتمده من «النشر ← كيف تحققنا».` };
  }
}

/** معاينة ما سيخرج للجمهور من هذا الاقتراح. `withHow`/`setWithHow`: خانة «اعتمد «كيف تحققنا» معه». */
export function WillPublish({ cid, vid, open, withHow, setWithHow }: {
  cid: number; vid: number; open?: boolean; withHow: boolean; setWithHow: (v: boolean) => void;
}) {
  const [p, setP] = useState<Preview | null>(null);
  const [err, setErr] = useState("");
  const [show, setShow] = useState(!!open);
  useEffect(() => {
    if (!show) return;
    setErr("");
    api<Preview>(`/api/claims/${cid}/approve-preview?verdict_id=${vid}`).then(setP).catch((x) => setErr((x as Error).message));
  }, [cid, vid, show]);
  return (
    <details className="will-publish" open={show} onToggle={(e) => setShow((e.target as HTMLDetailsElement).open)} data-will-publish={vid}>
      <summary><b>ما سيُنشر</b> <span className="mu">البطاقة والرد و«كيف تحققنا» كما ستخرج إن اعتمدت</span></summary>
      {err && <div className="msg warn" role="status">تعذّرت المعاينة: {err}</div>}
      {show && !p && !err && <span className="mu">تُجهَّز المعاينة…</span>}
      {p && <div className="wp-body">
        {p.headline && <div className="wp-part" data-wp-headline><span className="mu">العنوان المقترح</span><b dir="auto">{p.headline}</b></div>}
        <div className="wp-part wp-card" data-wp-card>
          <span className="mu">بطاقة النتيجة</span>
          <b>{p.card.label_full}</b>
          {p.card.truth && <span dir="auto">{p.card.truth}</span>}
          <span className="mu" dir="auto">يُتداول: «{p.card.claim_short}»</span>
          {p.card.correction && <span className="mu">{p.card.correction}</span>}
          <span className="mu">{p.card.org}{p.card.grade_plain ? ` · ${p.card.grade_plain}` : ""}</span>
        </div>
        <div className="wp-part" data-wp-whatsapp><span className="mu">رد واتساب</span><pre dir="auto" className="wp-text">{p.whatsapp}</pre></div>
        <div className="wp-part" data-wp-how>
          <span className="mu">كيف تحققنا · {p.how.status_ar}</span>
          <pre dir="auto" className="wp-text">{p.how.text}</pre>
          {p.how.status !== "approved" && (
            <label className="chk"><input type="checkbox" checked={withHow} onChange={(e) => setWithHow(e.target.checked)} data-with-howwe />
              <span>اعتمد «كيف تحققنا» معه بهذا النص{p.how.needs_privacy ? " (راجعتُ الأسماء فيه)" : ""}</span></label>)}
          {p.how.status !== "approved" && !withHow && <span className="mu" style={{ fontSize: 13 }} data-howwe-not-approved>الشرح العام لم يُعتمد بعد؛ لا يدخل البطاقة ولا النشرة حتى يُعتمد.</span>}
        </div>
        {(p.privacy.open.length > 0 || p.org_missing) && (
          <div className="msg warn" role="note">
            {p.privacy.open.length > 0 && <>في النص أسماء قد تكون لأشخاص عاديين ({p.privacy.open.join("، ")}): تُستبدل آليًا حتى تقرّر فيها في «النشر ← فحص الخصوصية». </>}
            {p.org_missing && <>اسم الجهة غير مضبوط بعد (يكتبه المدير).</>}
          </div>)}
      </div>}
    </details>
  );
}
