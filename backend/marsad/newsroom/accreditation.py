"""«ملف الاعتماد» (N1): جاهزية غرفة الأخبار لطلب عضوية IFCN أو EFCSN، والأدلة التي يطلبها المقيّم.

داخلي فقط: لا يُنشر شيء تلقائيًا. الأرقام من البيانات نفسها (الأحكام المعتمدة، الأدلة ونوع مصدرها، التواصل مع صاحب
الشائعة، المعتمِد، سجل التصحيحات)، و«عيّنة عشوائية» كما يسحبها المقيّم.
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.models.claims import Claim, Verdict
from marsad.newsroom.common import aware, claim_lang, names, tz

EFCSN_MONTHLY = 4  # تحققات أصلية شهريًا لكل لغة على 12 شهرًا (EFCSN)
NOTE = ("داخلي للتحضير فقط. المعايير ملخّصة من مدوّنة IFCN (31 معيارًا في 5 مبادئ) ومدوّنة EFCSN؛ "
        "راجع نصهما الرسمي قبل التقديم. لا يُنشر شيء من هنا تلقائيًا.")


def _published(db: Session, since: datetime) -> list[tuple[Claim, Verdict]]:
    out = []
    for c in db.scalars(select(Claim).where(Claim.status == "verdict").order_by(Claim.id)):
        v = next((x for x in reversed(c.verdicts) if x.status == "approved"), None)
        if v is not None and v.approved_at and aware(v.approved_at) >= since:
            out.append((c, v))
    return out


def _evidence_flags(db: Session, c: Claim) -> dict:
    from marsad.api.claims import source_level

    named = [e for e in c.evidence if (e.title or e.url or e.item_id)]
    levels = [(e.data or {}).get("source_level") or source_level(db, e) for e in c.evidence]
    contact = (c.meta or {}).get("claimant_contact") or {}
    return {"sources": len(named), "two_sources": len(named) >= 2, "primary": "primary" in levels,
            "contacted": bool(contact.get("result") or contact.get("date")), "contact_skip": bool(contact.get("skip"))}


def pack(db: Session, months: int = 12, sample_n: int = 10, seed: int | None = None) -> dict:
    from marsad.models.org import Correction
    from marsad.newsroom import transparency

    z = tz(db)
    now = datetime.now(z)
    since = (now.replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(days=31 * (months - 1))).replace(day=1)
    pub = _published(db, since)
    per: dict[tuple[str, str], int] = defaultdict(int)
    langs: set[str] = set()
    stats = {"total": len(pub), "two_sources": 0, "primary": 0, "contacted": 0, "non_author": 0, "self_approved": 0}
    rows = []
    for c, v in pub:
        lg = claim_lang(c)
        langs.add(lg)
        per[(aware(v.approved_at).astimezone(z).strftime("%Y-%m"), lg)] += 1
        f = _evidence_flags(db, c)
        non_author = v.approved_by is not None and v.approved_by != v.author_id
        stats["two_sources"] += f["two_sources"]
        stats["primary"] += f["primary"]
        stats["contacted"] += f["contacted"]
        stats["non_author"] += non_author
        stats["self_approved"] += bool((v.meta or {}).get("self_approved")) or not non_author
        rows.append((c, v, f, non_author, lg))
    months_list = []
    d = since
    while d <= now:
        months_list.append(d.strftime("%Y-%m"))
        d = (d + timedelta(days=32)).replace(day=1)
    langs = langs or {"ar"}
    output = [{"month": mth, **{lg: per.get((mth, lg), 0) for lg in sorted(langs)}} for mth in months_list]
    short = [o["month"] for o in output if any(o[lg] < EFCSN_MONTHLY for lg in langs)]
    pct = lambda k: round(100 * stats[k] / stats["total"], 1) if stats["total"] else None  # noqa: E731
    corr_since = now - timedelta(days=730)
    corrections = [{"claim_id": x.claim_id, "at": x.at.isoformat(), "before": (x.before or {}).get("label", ""),
                    "after": (x.after or {}).get("label", ""), "reason": x.reason, "public": x.public}
                   for x in db.scalars(select(Correction).where(Correction.at >= corr_since).order_by(Correction.at.desc()))]
    rng = random.Random(seed)
    picked = rng.sample(rows, min(sample_n, len(rows))) if rows else []
    who = names(db, {v.approved_by for _, v, _, _, _ in picked} | {v.author_id for _, v, _, _, _ in picked})
    sample = [{"id": c.id, "text": c.text[:300], "label": v.label, "grade": v.evidence_grade, "lang": lg,
               "sources": f["sources"], "primary": f["primary"], "contacted": f["contacted"],
               "author": who.get(v.author_id, ""), "approver": who.get(v.approved_by, ""), "non_author": na,
               "first_seen": (c.first_seen_at or c.created_at).isoformat(), "approved_at": v.approved_at.isoformat() if v.approved_at else None,
               "published_url": v.published_url or "", "link": f"/claims/{c.id}"} for c, v, f, na, lg in picked]
    checks = transparency.completeness(db)
    return {
        "months": months, "since": since.isoformat(), "threshold": EFCSN_MONTHLY, "langs": sorted(langs),
        "output": output, "short_months": short,
        "shares": {"total": stats["total"], "two_sources_pct": pct("two_sources"), "primary_pct": pct("primary"),
                   "contacted_pct": pct("contacted"), "non_author_pct": pct("non_author"), "self_approved": stats["self_approved"]},
        "corrections": corrections, "corrections_12m": sum(1 for x in corrections if x["at"] >= (now - timedelta(days=365)).isoformat()),
        "transparency": checks, "transparency_ok": sum(x["ok"] for x in checks), "sample": sample, "note": NOTE,
        "criteria": [
            {"title": "تحققات أصلية منتظمة", "ok": not short and stats["total"] > 0, "detail": f"{EFCSN_MONTHLY} شهريًا لكل لغة على {months} شهرًا (EFCSN)"},
            {"title": "مصدران على الأقل للادعاء", "ok": (pct("two_sources") or 0) >= 90, "detail": "EFCSN: مصدران أو أكثر للادعاء المركزي"},
            {"title": "يراجع الحكم غير كاتبه", "ok": (pct("non_author") or 0) >= 99, "detail": "EFCSN المادة 2: محرّر غير الكاتب"},
            {"title": "حق الرد والتواصل مع صاحب الشائعة", "ok": (pct("contacted") or 0) >= 50, "detail": "IFCN 4 · EFCSN"},
            {"title": "سجل تصحيحات سنة على الأقل", "ok": True, "detail": "EFCSN: سنة للطلب الأول وسنتان للتجديد"},
            {"title": "صفحة الشفافية مكتملة", "ok": all(x["ok"] for x in checks), "detail": "IFCN 2 و3"},
        ],
    }


def doc(db: Session, months: int = 12, sample_n: int = 10, seed: int | None = None):
    from marsad.core.exports import Doc, Table
    from marsad.newsroom import balance

    p = pack(db, months, sample_n, seed)
    lang_cols = [(lg, {"ar": "العربية", "en": "الإنجليزية"}.get(lg, lg)) for lg in p["langs"]]
    s = p["shares"]
    pc = lambda v: "—" if v is None else f"{v}٪"  # noqa: E731
    blocks: list[tuple] = [
        ("notice", p["note"]),
        ("h", "المعايير"), ("kv", [(c["title"], ("✓ " if c["ok"] else "✗ ") + c["detail"]) for c in p["criteria"]]),
        ("h", "الإنتاج الشهري لكل لغة"),
        ("table", Table("الإنتاج الشهري", [("month", "الشهر")] + lang_cols, p["output"])),
        ("h", "جودة التحققات المنشورة"),
        ("kv", [("تحققات منشورة", str(s["total"])), ("بمصدرين مسمَّيين أو أكثر", pc(s["two_sources_pct"])),
                ("بمصدر أولي", pc(s["primary_pct"])), ("تواصلنا مع صاحب الشائعة", pc(s["contacted_pct"])),
                ("اعتمدها غير كاتبها", pc(s["non_author_pct"])), ("اعتماد ذاتي", str(s["self_approved"]))]),
        ("h", "سجل التصحيحات (سنتان)"),
        ("table", Table("سجل التصحيحات", [("claim_id", "الشائعة"), ("at", "التاريخ"), ("before", "كان"), ("after", "صار"), ("reason", "السبب")],
                        p["corrections"])),
        ("h", "اكتمال صفحة الشفافية"), ("kv", [(x["title"], ("✓" if x["ok"] else "✗") + f" ({x['criterion']})") for x in p["transparency"]]),
        ("h", "عيّنة عشوائية"),
        ("table", Table("عيّنة عشوائية", [("id", "الرقم"), ("text", "الشائعة"), ("label", "الحكم"), ("grade", "درجة الدليل"),
                                          ("sources", "المصادر"), ("approver", "المعتمِد"), ("approved_at", "تاريخ الاعتماد"),
                                          ("published_url", "المقال المنشور", "url")], p["sample"])),
    ]
    bal = balance.panel(db, months * 30)
    if bal["total"]:
        blocks += [("h", "توازن الاختيار (حصص لا أحكام)"), ("p", balance.NOTE),
                   ("table", Table("حسب صفة القائل", [("key", "الصفة"), ("pct", "الحصة ٪")], bal["by_role"])),
                   ("table", Table("حسب الموضوع", [("key", "الموضوع"), ("pct", "الحصة ٪")], bal["by_topic"]))]
    return Doc("ملف الاعتماد", blocks, {"name": "ملف الاعتماد"})


def table(db: Session, months: int = 12):
    from marsad.core.exports import Table

    p = pack(db, months, 0)
    return Table("ملف الاعتماد — الإنتاج الشهري", [("month", "الشهر")] + [(lg, lg) for lg in p["langs"]], p["output"])
