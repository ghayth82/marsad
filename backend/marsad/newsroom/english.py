"""مخارج بالإنجليزية (N14): رد «الحقيقة أولًا» ونص البطاقة و«انسخ للمقال» لشائعة لغتها الإنجليزية.

يُختار القالب من لغة الشائعة (claim.lang أو حروف النص). يعيد استعمال المخارج العربية نفسها في الخصوصية والأسماء
والتجهيل: الحقيقة (الشرح) والنص المحايد يمران بفحص الخصوصية ذاته. الواجهة نفسها تبقى بالعربية؛ هذا للمخارج فقط.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from marsad.newsroom.common import claim_lang

WA_LIMIT, X_LIMIT = 1000, 280
SETTING = "newsroom.english_outputs"  # تفعيل المخارج الإنجليزية (افتراضيًا: تلقائيًا للشائعات الإنجليزية)


def _cut(t: str, n: int) -> str:
    t = " ".join((t or "").split())
    return t if len(t) <= n else t[: max(0, n - 1)].rsplit(" ", 1)[0] + "…"


def outputs(db: Session, c) -> dict:
    from marsad.claims.core import current_verdict
    from marsad.claims.standards import RATING_EN, public_url_ok
    from marsad.observatory import public_out

    v = current_verdict(c, approved_only=True)
    if v is None:
        raise ValueError("المخارج العامة لأحكام الشائعات المعتمدة فقط")
    label = RATING_EN.get(v.label, v.label)
    fact = public_out.truth(db, c, v, auto=True)
    claim = public_out.neutral_claim(db, c, 140, auto=True)
    org = public_out.newsroom(db)["name"]
    url = (v.published_url or "").strip()
    url = url if public_url_ok(url) else ""
    from marsad.newsroom.common import tz

    d = v.approved_at.astimezone(tz(db)) if v.approved_at else None
    when = f"{d.day}/{d.month}/{d.year}" if d else ""  # يوم/شهر/سنة دائمًا
    corrected = sum(x.status == "approved" for x in c.verdicts) > 1
    head = f"*{label}*" + (f": {fact}" if fact else "")
    wa = "\n".join([head, f"Circulating: “{_cut(claim, 120)}”"] + (["(Corrected)"] if corrected else []) + [org] + ([url] if url else []))
    tail = " ".join(x for x in ["(Corrected)" if corrected else "", url] if x)
    room = X_LIMIT - len(label) - len(tail) - 4
    x_claim = f"Circulating: “{_cut(claim, max(30, min(80, room // 3)))}”"
    x = " ".join(p for p in [f"{label}:", _cut(fact, max(0, room - len(x_claim) - 2)) if fact else "", x_claim, tail] if p)
    article = (f"{label.upper()}. {fact}\n\nWhat is circulating: “{claim}”.\n\n"
               f"How we checked: {public_out.clean(db, c, v.explanation or '', auto=True)}\n\n{org} · {when}")
    return {"lang": claim_lang(c), "label": label, "whatsapp": _cut(wa, WA_LIMIT), "x": x[:X_LIMIT], "x_len": len(x[:X_LIMIT]),
            "article": article, "card": {"label": label, "claim": _cut(claim, 90), "fact": _cut(fact, 180), "org": org, "date": when},
            "note": "المخارج بالإنجليزية: الحقيقة أولًا، بعد فحص الخصوصية نفسه. اكتب الشرح بالإنجليزية لشائعة إنجليزية."}
