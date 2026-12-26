"""«انسخ للمقال»: HTML جاهز لنظام إدارة المحتوى (ووردبريس غالبًا): الحقيقة أولًا، و«كيف تحققنا»، وClaimReview مضمَّنًا.

لا يُنشر شيء آليًا: المحرّر ينسخ ويلصق. ClaimReview يُضمَّن فقط حين يوجد رابط المقال المنشور (أو يُلصق هنا)،
لأن ClaimReview يشير إلى صفحة عامة، ولا يُكتب فيه عنوان البرنامج الداخلي.
"""

from __future__ import annotations

import json
from html import escape
from urllib.parse import quote

from sqlalchemy.orm import Session

from marsad.deskx import public


def build(db: Session, c, url: str = "") -> dict:
    from marsad.claims import standards

    from marsad.claims import sensitivity

    if sensitivity.is_sample(c):  # المقتطف يدوي كنص المشاركة؛ التجريبي وحده يُمنع (أحكامه مختلقة)
        raise ValueError(sensitivity.blocks_public(db, c))
    b = public.build(db, c)
    v = public.approved(c)
    link = (url or "").strip() or b["link"]
    if link and not standards.public_url_ok(link):
        raise ValueError("رابط المقال يجب أن يكون رابطًا عامًا يبدأ بـ https.")
    parts = [f'<p class="marsad-verdict"><strong>{escape(b["label_full"] or b["label"])}</strong>'
             + (f": {escape(b['truth'])}" if b["truth"] else "") + "</p>"]
    parts.append(f'<p class="marsad-claim"><small>يُتداول: «{escape(b["claim"])}»</small></p>')
    if b["correction"]:
        parts.append(f'<p class="marsad-correction"><em>{escape(b["correction"])}</em></p>')
    if b["how"]:
        parts.append("<h3>كيف تحققنا</h3>" + "".join(f"<p>{escape(x)}</p>" for x in b["how"].split("\n") if x.strip()))
    if b["truth"] and b["how"]:  # شطيرة الحقيقة؛ دون «كيف تحققنا» بينهما تكون «الخلاصة» تكرارًا (r5 N14)
        parts.append(f'<p class="marsad-verdict"><strong>الخلاصة:</strong> {escape(b["truth"])}</p>')
    parts.append(f"<p><small>{escape(b['org'])}{' · ' + escape(b['date']) if b['date'] else ''}</small></p>")
    jsonld = None
    if link:
        old = v.published_url
        v.published_url = link  # للبناء فقط؛ لا يُحفظ
        try:
            jsonld = standards.claimreview(db, c)
        finally:
            v.published_url = old
            db.expire(v, ["published_url"]) if old != link else None
    if jsonld:
        # </script> داخل نص لا يكسر الوسم: يُكتب «<\/»
        js = json.dumps(jsonld, ensure_ascii=False, indent=1).replace("</", "<\\/")
        parts.append(f'<script type="application/ld+json">\n{js}\n</script>')
    html = "\n".join(parts)
    return {"html": html, "has_claimreview": bool(jsonld), "link": link,
            "missing": "" if jsonld else ("الصق رابط المقال المنشور ليُضمَّن ClaimReview: صيغة مفتوحة يقرؤها Google Fact Check Explorer "
                                          "ومحركات بحث وأدوات ذكاء اصطناعي أخرى وشركاؤكم."),
            "validators": ({"rich_results": f"https://search.google.com/test/rich-results?url={quote(link, safe='')}",
                            "schema": f"https://validator.schema.org/#url={quote(link, safe='')}"} if link else {}),
            "note": "انسخه والصقه في محرر المقال (وضع HTML/نص). لا يُنشر شيء آليًا."}
