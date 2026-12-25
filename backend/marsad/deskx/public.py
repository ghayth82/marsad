"""ما يخرج للجمهور من أدوات المكتب (مقتطف المقال، صفحة «كيف تحققنا»، الصفحة المتجددة): غلاف رفيع حول فحص الخصوصية الواحد.

إن وُجد القالب المشترك (observatory/public_out: الحقيقة أولًا وفحص الأسماء وقرارات المحرر) يُستعمل هو، وإلا يُكتفى
بالحذف الآلي (privacy.scrub) و«كيف تحققنا» المعتمد. هكذا لا يكون في البرنامج إلا فحص خصوصية واحد.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from marsad.observatory import privacy


class NotReviewed(ValueError):
    pass


def _po():
    try:
        from marsad.observatory import public_out

        return public_out
    except ImportError:  # القالب المشترك لم يُضف بعد
        return None


def approved(c):
    return next((v for v in reversed(c.verdicts) if v.status == "approved"), None)


def build(db: Session, c) -> dict:
    """{label, label_full, truth, claim, how, correction, org, date, link}. يرفع NotReviewed إن لم تُراجَع الخصوصية."""
    from marsad.claims.standards import correction_line, label_text, public_url_ok
    from marsad.core.arabic import date_ar
    from marsad.core.branding import org_display_name
    from marsad.core.exports import context
    from marsad.observatory.howwe import approved_text

    v = approved(c)
    if v is None:
        raise ValueError("لأحكام الشائعات المعتمدة فقط")
    po = _po()
    if po is not None:
        if po.review(db, c, v)["needs_review"]:
            raise NotReviewed("راجع الخصوصية أولًا: في النص أسماء قد تكون لأشخاص عاديين لم يُقرَّر فيها. افتح «النشر ← فحص الخصوصية».")
        b = po.build(db, c, v)
        return {k: b.get(k, "") for k in ("label", "label_full", "truth", "claim", "claim_short", "how", "correction", "org", "date",
                                          "link", "grade_plain", "whatsapp", "x", "share")}
    tz = context(db).tz
    pub = (v.published_url or "").strip()
    return {"label": v.sublabel or v.label, "label_full": label_text(v), "truth": privacy.scrub(" ".join((v.explanation or "").split()))[:400],
            "claim": privacy.scrub(c.text)[:140], "how": privacy.scrub(approved_text(db, c, v) or ""),
            "correction": correction_line(db, c, tz), "org": org_display_name(db),
            "date": date_ar(v.approved_at.astimezone(tz)) if v.approved_at else "", "link": pub if public_url_ok(pub) else ""}


def scrub(text: str) -> str:
    return privacy.scrub(text or "")


# ---------- مصادر الحكم وأصل الشائعة (r2 B1، r5 B4) ----------

ROLES = {"verdict": "مصدر الحكم", "origin": "أصل الشائعة"}
ORIGIN_TITLES = ("المصدر كما أرسله", "رابط من البلاغ", "مرفق البلاغ", "الرابط المُرسل", "الصفحة التي أُرسل منها",
                 "رابط الصورة المُرسلة", "المنشور الأصلي")
ARCHIVE_HOSTS = ("web.archive.org", "archive.org", "archive.ph", "archive.today", "archive.is", "archive.md")


def evidence_role(db: Session, c, e) -> str:
    """«مصدر الحكم» (يدعم الحكم، ويُذكر للجمهور) أو «أصل الشائعة» (حيث نُشرت، فلا يُرسَل القارئ إليها).
    ما يختاره الصحفي يُتّبع؛ وإلا: ما جاء من شريك أو بلاغ أو «أرسل إلى المرصد»، والمادة المرصودة التي هي ظهور للشائعة نفسها،
    كلها «أصل الشائعة»."""
    d = e.data or {}
    if d.get("role") in ROLES:
        return d["role"]
    if d.get("origin") in ("api", "tip", "share") or (e.title or "").startswith(ORIGIN_TITLES):
        return "origin"
    if e.kind == "item" and e.item_id:
        from sqlalchemy import select

        from marsad.models.claims import ClaimItem

        if db.scalar(select(ClaimItem.id).where(ClaimItem.claim_id == c.id, ClaimItem.item_id == e.item_id).limit(1)):
            return "origin"
        if c.first_item_id == e.item_id:
            return "origin"
    return "verdict"


def _aware(d):
    from datetime import timezone

    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


def _archive_of(db: Session, e) -> str:
    """نسخة مؤرشفة عامة للمنشور الأصلي (Wayback وما شابهه)، إن وُجدت."""
    from urllib.parse import urlparse

    d = e.data or {}
    cand = [d.get("archive_url") or ""]
    if d.get("snapshot_id"):
        from marsad.models.tools import Snapshot

        s = db.get(Snapshot, d["snapshot_id"])
        if s is not None and s.wayback_status == "ok":
            cand.append(s.wayback_url or "")
    for u in cand:
        h = (urlparse(u).hostname or "").lower()
        if u.startswith("https://") and (h in ARCHIVE_HOSTS or h.endswith(".archive.org")):
            return u
    return ""


def public_sources(db: Session, c, v=None) -> list[dict]:
    """قائمة «المصادر» في الصفحة العامة: [{text, url}] (url فارغ = وصف دون رابط).
    - ما وُجد عند اعتماد الحكم فقط: دليل أُضيف بعده لم يراجعه أحد (r5 B4).
    - «داخلي فقط» لا يظهر، و«يُوصف دون اسم» بوصفه دون رابط.
    - «أصل الشائعة» لا يُربط أبدًا بموقعه: نسخة مؤرشفة فقط «المنشور الأصلي (نسخة مؤرشفة)»، ولا يظهر اسم الشريك أو البلاغ (r2 B1).
    - رابط يشبه موقعًا رسميًا وليس هو لا يُربط."""
    from marsad.claims.standards import public_url_ok
    from marsad.deskx import links

    v = v or approved(c)
    at = _aware(v.approved_at) if v is not None and v.approved_at else None
    known = [k for k in links.KNOWN if k not in links.PLATFORMS]
    out: list[dict] = []
    for e in c.evidence:
        d = e.data or {}
        if at is not None and e.added_at is not None and _aware(e.added_at) > at:
            continue
        if e.kind not in ("link", "official", "item"):
            continue
        conf = d.get("confidential") or "public"
        if conf == "internal" or d.get("withheld") or d.get("internal") or conf is True:
            continue
        if conf == "described":
            desc = privacy.scrub(" ".join((d.get("public_desc") or "").split()))[:200]
            if desc:
                out.append({"text": desc, "url": ""})
            continue
        if conf not in ("public", "described"):
            continue
        if evidence_role(db, c, e) == "origin":
            arch = _archive_of(db, e)
            if arch:
                out.append({"text": "المنشور الأصلي (نسخة مؤرشفة)", "url": arch})
            continue
        if not (e.url and public_url_ok(e.url)):
            continue
        host = links.host_of(e.url)
        if links.lookalikes(host, known) or links.authority_tricks(e.url):
            continue
        title = privacy.scrub(" ".join((e.title or "").split()))[:140] or host
        out.append({"text": title, "url": e.url})
    seen, res = set(), []
    for x in out:
        k = (x["text"], x["url"])
        if k not in seen:
            seen.add(k)
            res.append(x)
    return res[:15]


# ---------- «كيف تحققنا» للنشر في الحزمة (r2 B11) ----------

def public_report_doc(db: Session, c):
    """تقرير عام للحزمة الجاهزة للنشر: من القالب الواحد بعد فحص الخصوصية فقط (الحكم وسطر الحقيقة أولًا، ثم ما يُتداول،
    والتصحيح، و«كيف تحققنا» المعتمد، ومصادر الحكم العامة). لا أسماء صحفيين ولا ملاحظات داخلية ولا عنوان البرنامج."""
    from marsad.core.exports import Doc

    b = build(db, c)
    blocks: list[tuple] = [("h", b["label_full"] or b["label"])]
    if b["truth"]:
        blocks.append(("p", b["truth"]))
    blocks.append(("p", f"يُتداول: «{b['claim']}»"))
    if b["correction"]:
        blocks.append(("notice", b["correction"]))
    if b.get("grade_plain"):
        blocks.append(("p", f"قوة الأدلة: {b['grade_plain']}"))
    if b["how"]:
        blocks.append(("h", "كيف تحققنا"))
        blocks += [("p", x.strip()) for x in b["how"].split("\n") if x.strip()]
    src = public_sources(db, c)
    if src:
        blocks.append(("h", "المصادر"))
        blocks.append(("list", [(x["text"], x["url"]) if x["url"] else x["text"] for x in src]))
    blocks.append(("p", f"{b['org']}{' · ' + b['date'] if b['date'] else ''}"))
    if b["link"]:
        blocks.append(("list", [("المقال الكامل", b["link"])]))
    return Doc(f"كيف تحققنا — {b['label']}", blocks, {"name": "كيف تحققنا للنشر"})
