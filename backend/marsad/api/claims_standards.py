"""معايير النشر على الشائعات: المسرد، مكتب الاعتماد، رابط المقال المنشور وClaimReview، حقول IFCN،
البيان التوضيحي، الحزمة الجاهزة للنشر، وصفحة الشفافية.

لا شيء هنا يُنشر وحده: كل ملف يُنزَّل للصحفي أو المحرّر، وما يُرسل إلى المساعد الذكي اقتراح يقرّه الصحفي.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.audit import record
from marsad.claims import core
from marsad.claims import standards as st
from marsad.db import get_db, utcnow
from marsad.models import User
from marsad.models.claims import Claim, ClaimItem
from marsad.models.monitoring import Item
from marsad.models.tools import Tip
from marsad.rbac.service import effective_permissions, get_setting, set_setting
from marsad.text import clean_input

WORK = {"claims.create", "verdicts.propose", "verdicts.approve"}
VIEW = {"monitor.view", "claims.create", "verdicts.approve"}
ADMIN = {"users.manage", "system.manage"}


def _need(user: User, perms: set[str], msg: str = "لا تملك صلاحية لهذه الصفحة. اطلبها من المدير.") -> None:
    if not (perms & effective_permissions(user)):
        raise HTTPException(403, msg)


def _claim(db: Session, cid: int) -> Claim:
    c = db.get(Claim, cid)
    if c is None:
        raise HTTPException(404, "الشائعة غير موجودة")
    return c


def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {u.id: u.full_name or u.email.split("@")[0] for u in db.scalars(select(User).where(User.id.in_(ids or {-1})))}


class UrlIn(BaseModel):
    url: str = Field("", max_length=1000)


class StandardsIn(BaseModel):
    why: str | None = Field(None, max_length=2000)
    contact_date: str | None = None
    contact_channel: str | None = None
    contact_result: str | None = None
    contact_note: str | None = Field(None, max_length=2000)
    contact_skip: str | None = Field(None, max_length=500)  # لماذا لم نتواصل (صاحب الشائعة مجهول مثلًا)
    speaker_type: str | None = None  # person | org | anon | "" (تخمين) — نوع القائل في ClaimReview (r5 B12)
    lang: str | None = None  # ar | en | "" (من الحروف) — لغة الشائعة في ClaimReview (r4 B6)


class StatementIn(BaseModel):
    text: str = Field("", max_length=20000)
    approve: bool = False


class DraftIn(BaseModel):
    use_ai: bool = False


class AuthorIn(BaseModel):
    name: str = Field("", max_length=200)
    url: str = Field("", max_length=500)


class PublicNameIn(BaseModel):
    name: str = Field(..., max_length=120)
    by: str = Field("", max_length=12)  # مواطن | مواطنة | شخص | keep | "" (إلغاء القرار)


TRANSPARENCY_KEY = "transparency.page"
TRANSPARENCY_FIELDS = [
    ("about", "من نحن"),
    ("methodology", "منهجية التحقق"),
    ("selection", "كيف نختار الشائعات"),
    ("corrections", "سياسة التصحيح"),
    ("complaints", "الشكاوى والاعتراضات"),
    ("nonpartisan", "عدم الانحياز"),
    ("funding", "التمويل"),
    ("ownership", "الملكية والإدارة"),
    ("contact", "التواصل معنا"),
]
TRANSPARENCY_DEFAULTS = {
    "methodology": "نبدأ من الشائعة كما انتشرت، ونبحث عن أصلها وأول ظهور لها، ونراجع المصادر الأولية والوثائق والبيانات الرسمية، "
                   "ونفحص الصور والمقاطع بأدوات التحقق، ونتواصل مع صاحب الشائعة حين نستطيع. يكتب الصحفي الحكم ودرجة الدليل، "
                   "ويعتمده محرّر ثانٍ قبل النشر.",
    "selection": "نختار ما ينتشر ويمسّ الشأن العام: عدد مرات ظهوره، وعدد المصادر التي نقلته، والمنصات التي انتشر عليها، "
                 "وأثره المحتمل على الناس.",
    "corrections": "حين تظهر أدلة جديدة نصحّح الحكم علنًا، ونكتب في أعلى المادة: تاريخ التصحيح، وما كان الحكم، وما صار، ولماذا.",
    "complaints": "يستطيع أي شخص الاعتراض على حكم أو طلب تصحيح عبر وسيلة التواصل أدناه، ونرد خلال مدة معلنة.",
    "nonpartisan": "لا ننحاز لحزب أو جهة، ونطبّق المنهجية نفسها على كل الشائعات أيًّا كان قائلها. لا نسمّي أفرادًا نشروا الشائعة.",
    "funding": "",
    "ownership": "",
    "contact": "",
    "about": "",
}


def register(router: APIRouter) -> None:
    """يضيف المسارات إلى موجّه الشائعات قبل /claims/{cid}."""

    @router.get("/claims/glossary")
    def glossary(_: User = Depends(current_user)):
        """تعريف كل حكم ومثال عليه، والتصنيفات الفرعية والأحكام التي تصح معها."""
        return {"glossary": st.GLOSSARY, "sublabels": {k: list(v) for k, v in st.SUBLABELS.items()}}

    @router.get("/claims/approval-desk")
    def approval_desk(sort: str = "sla", user: User = Depends(current_user), db: Session = Depends(get_db)):
        """«مكتب الاعتماد»: كل حكم ينتظر، مع ملخص الأدلة وتنبيهات «قبل النشر» والشرح، الأقدم مهلةً أولًا."""
        _need(user, {"verdicts.approve"}, "مكتب الاعتماد للمحرّرين الذين يعتمدون الأحكام.")
        from marsad.desk import prepublish

        rows = []
        claims = db.scalars(select(Claim).where(Claim.status == "proposed")
                            .order_by(Claim.due_at.is_(None), Claim.due_at, Claim.id)).all()
        names = _names(db, {v.author_id for c in claims for v in c.verdicts} | {c.assignee_id for c in claims})
        for c in claims:
            props = core.pending_verdicts(c)
            if not props:
                continue
            m = prepublish.material(db, "claim", c.id)
            pv = prepublish.view(db, "claim", c.id, m) if m else None
            grades: dict[str, int] = {}
            for e in c.evidence:
                g = e.grade or "دون درجة"
                grades[g] = grades.get(g, 0) + 1
            outlets = {it.outlet_id for it in db.scalars(select(Item).join(ClaimItem, ClaimItem.item_id == Item.id)
                                                         .where(ClaimItem.claim_id == c.id))}
            tips = db.scalar(select(func.count(Tip.id)).where(Tip.claim_id == c.id)) or 0
            prev = core.current_verdict(c, approved_only=True)
            started = c.first_seen_at or c.created_at
            rows.append({
                "age_from": started.isoformat() if started else None,
                "reach": {"appearances": len(c.appearances), "outlets": len(outlets), "tips": tips},
                "previous": None if prev is None else {"label": prev.label, "sublabel": prev.sublabel or "", "evidence_grade": prev.evidence_grade,
                                                       "explanation": prev.explanation,
                                                       "approved_at": prev.approved_at.isoformat() if prev.approved_at else None},
                "correction_reason": ((c.meta or {}).get("pending_correction") or {}).get("reason", ""),
                "id": c.id, "text": c.text, "speaker": c.speaker, "priority": c.priority,
                "due_at": c.due_at.isoformat() if c.due_at else None, "assignee": names.get(c.assignee_id, ""),
                "disagreement": core.disagreement(c),
                "proposals": [{**core.verdict_view(v, core.verdict_notes(c)), "author": names.get(v.author_id, ""),
                               "self": v.author_id == user.id, "blocked": core.self_block(db, user, c, v)} for v in props],
                "evidence": {"count": len(c.evidence), "grades": grades,
                             "top": [{"title": (e.title or "")[:200], "note": (e.note or "")[:200], "grade": e.grade, "kind": e.kind,
                                      "url": e.url} for e in sorted(c.evidence, key=lambda e: {"قاطع": 0, "مؤشر قوي": 1}.get(e.grade, 2))[:5]]},
                "prepublish": None if pv is None else {"ready": pv["ready"], "outcome": pv["outcome"], "hint_count": pv["hint_count"],
                                                       **prepublish.counts(pv),
                                                       "hints": [h["text"] for i in pv["items"] for h in i["hints"]][:6]
                                                       + [h["text"] for h in pv["other_hints"]][:2]},
            })
        pri = {"urgent": 0, "high": 1, "normal": 2}
        far = "9999"
        if sort == "reach":  # الأوسع انتشارًا أولًا
            rows.sort(key=lambda r: (-(r["reach"]["appearances"] + 2 * r["reach"]["tips"]), r["due_at"] or far))
        elif sort == "oldest":
            rows.sort(key=lambda r: r["age_from"] or far)
        else:  # المهلة أولًا، ثم الأولوية، ثم الانتشار. دون مهلة: المهلة الافتراضية من أول ظهور (r5 #20)، لا آخر القائمة
            from datetime import datetime as _dt
            from datetime import timedelta as _td

            from marsad.org.workflow import sla as _sla

            sla = {"urgent": 6, "high": 24, "normal": 72, **_sla(db)}  # مهل المؤسسة كما ضبطها المدير
            for r in rows:
                if not r["due_at"] and r["age_from"]:
                    r["due_default"] = (_dt.fromisoformat(r["age_from"]) + _td(hours=sla.get(r["priority"], 72))).isoformat()
            rows.sort(key=lambda r: (_dt.fromisoformat(r["due_at"] or r.get("due_default") or "9999-01-01T00:00:00+00:00").timestamp()
                                     if (r["due_at"] or r.get("due_default")) else float("inf"),
                                     pri.get(r["priority"], 2), -r["reach"]["appearances"]))
        return {"rows": rows, "count": len(rows), "sort": sort if sort in ("reach", "oldest") else "sla"}

    @router.get("/claims/export/claimreview/missing")
    def claimreview_missing(user: User = Depends(current_user), db: Session = Depends(get_db)):
        """الأحكام المعتمدة التي لا تدخل ملف ClaimReview لأن رابط مقالها المنشور ناقص."""
        _need(user, VIEW)
        out = []
        for c in db.scalars(select(Claim).where(Claim.status == "verdict").order_by(Claim.id.desc()).limit(2000)):
            s = st.claimreview_status(db, c)
            if not s["ready"] and core.current_verdict(c, approved_only=True) is not None:
                out.append({"id": c.id, "text": c.text[:200], "link": f"/claims/{c.id}"})
        return {"missing": out, "count": len(out), "author": st.author(db)}

    @router.get("/claims/claimreview-author")
    def get_author(user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, VIEW | ADMIN)
        return {**st.author(db), "can_edit": bool(ADMIN & effective_permissions(user))}

    @router.put("/claims/claimreview-author")
    def put_author(body: AuthorIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, ADMIN, "اسم الجهة ورابطها في ClaimReview يكتبهما المدير.")
        from marsad.core.branding import is_blocked

        name, url = clean_input(body.name), clean_input(body.url)
        if is_blocked(name):
            raise HTTPException(422, "هذا الاسم غير مسموح على مخرجات البرنامج. اكتب اسم جهتكم.")
        if url and not st.public_url_ok(url):
            raise HTTPException(422, "رابط موقع الجهة عنوان عام يبدأ بـ https، لا عنوان البرنامج على هذا الجهاز.")
        set_setting(db, st.AUTHOR_KEY, {"name": name, "url": url}, user)
        record(db, user, "claimreview.author", "setting", st.AUTHOR_KEY, None, {"name": name, "url": url})
        db.commit()
        return st.author(db)

    # ---------- صفحة الشفافية ----------

    def _transparency(db: Session) -> dict:
        from marsad.newsroom import policy

        saved = get_setting(db, TRANSPARENCY_KEY, {}) or {}
        # «المنهجية» و«التصحيح» الافتراضيان يُكتبان من الإعدادات الفعلية (K5 B1/N2)، لا وعدًا ثابتًا بمحرّر ثانٍ
        gen = {"methodology": policy.methodology_text(db), "corrections": policy.corrections_text(db)}
        return {k: (saved.get(k) if saved.get(k) is not None else gen.get(k, TRANSPARENCY_DEFAULTS.get(k, "")))
                for k, _ in TRANSPARENCY_FIELDS}

    @router.get("/transparency")
    def get_transparency(user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, ADMIN | {"verdicts.approve"})
        from marsad.core.branding import org_display_name

        from marsad.newsroom import policy
        from marsad.newsroom import transparency as ntr

        vals = _transparency(db)
        return {"fields": [{"key": k, "label": label, "value": v} for (k, label), v in zip(TRANSPARENCY_FIELDS, vals.values())],
                "org": org_display_name(db), "glossary": st.GLOSSARY, "can_edit": bool(ADMIN & effective_permissions(user)),
                "generated": {"methodology": policy.methodology_text(db), "corrections": policy.corrections_text(db)},
                "warnings": policy.drift(db, vals), "structured": ntr.get(db), "completeness": ntr.completeness(db),
                "legal_forms": ntr.LEGAL_FORMS, "funder_kinds": ntr.FUNDER_KINDS, "ifcn_complaint": ntr.IFCN_COMPLAINT}

    @router.put("/transparency")
    def put_transparency(body: dict, user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, ADMIN, "صفحة الشفافية يحرّرها المدير.")
        from marsad.core.branding import is_blocked

        clean = {}
        for k, label in TRANSPARENCY_FIELDS:
            v = clean_input(str((body or {}).get(k, "") or ""), multiline=True)[:6000]
            if is_blocked(v):
                raise HTTPException(422, f"في «{label}» اسم جهة غير مسموح على مخرجات البرنامج. احذفه.")
            clean[k] = v
        set_setting(db, TRANSPARENCY_KEY, clean, user)
        record(db, user, "transparency.update", "setting", TRANSPARENCY_KEY, None, {"fields": [k for k, v in clean.items() if v]})
        db.commit()
        return get_transparency(user, db)

    def transparency_doc(db: Session):
        from marsad.core.branding import org_display_name
        from marsad.core.exports import Doc

        from marsad.newsroom import transparency as ntr

        org = org_display_name(db)
        vals = _transparency(db)
        blocks: list[tuple] = []
        for k, label in TRANSPARENCY_FIELDS:
            if vals.get(k):
                blocks += [("h", label), ("p", vals[k])]
            if k == "ownership":  # الحقول المنظمة (N2): الشكل القانوني، الممولون بنسبهم، الفريق، القرار التحريري
                blocks += ntr.blocks(db)
            if k == "complaints":  # سجل الاعتراضات: الأعداد فقط، دون أسماء أصحابها (J2)
                from datetime import datetime as _dt

                from marsad.core.arabic import count_ar
                from marsad.editorial import core as editorial

                sm = editorial.summary(db, _dt.now().year)
                if sm["total"]:
                    blocks.append(("kv", [("الاعتراضات هذا العام", str(sm["total"])), ("قُبلت فصُحّح الحكم", str(sm["upheld"])),
                                          ("رُفضت بسبب مكتوب", str(sm["rejected"])), ("ما زالت مفتوحة", str(sm["open"])),
                                          ("مدة الرد المعلنة", count_ar(sm["days"], "day"))]))
            if k == "methodology":
                blocks.append(("h", "تعريف الأحكام"))
                blocks.append(("kv", [(g["term"], f"{g['definition']} مثال: {g['example']}") for g in st.GLOSSARY if g["kind"] == "core"]))
                blocks.append(("h", "أوصاف إضافية ترافق الحكم"))
                blocks.append(("kv", [(g["term"], f"{g['definition']} (مع حكم {g['of']}) مثال: {g['example']}")
                                      for g in st.GLOSSARY if g["kind"] == "sub"]))
        return Doc(f"الشفافية — {org}", blocks, {"name": "صفحة الشفافية"})

    @router.get("/transparency/export")
    def export_transparency(fmt: str = "docx", user: User = Depends(current_user), db: Session = Depends(get_db)):
        """Word أو HTML نظيف لموقع الجهة نفسه (دون شريط الطباعة)، أو عرض طباعة، أو نص."""
        _need(user, ADMIN | {"verdicts.approve"})
        from marsad.core import exports as ex
        from marsad.core import naming

        if fmt not in ("docx", "html", "print", "text"):
            raise HTTPException(422, "الصيغة غير متاحة هنا. المتاح: docx، html، print، text")
        d = transparency_doc(db)
        ctx = ex.context(db)
        if fmt == "html":
            raw = site_html(d, ctx).encode("utf-8")
            name = ex.file_name("صفحة الشفافية", d.title, "print", ctx, raw).rsplit(".", 1)[0] + ".html"
            return Response(raw, media_type="text/html; charset=utf-8", headers=naming.export("reports", name, raw))
        return ex.respond(d, fmt, ctx, key="reports", label="صفحة الشفافية", title=d.title)

    # ---------- على ادّعاء واحد ----------

    @router.put("/claims/{cid}/published-url")
    def put_published_url(cid: int, body: UrlIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
        """رابط المقال المنشور على موقع الجهة: شرط ClaimReview. يُحفظ على الحكم المعتمد الحالي."""
        _need(user, WORK)
        c = _claim(db, cid)
        v = core.current_verdict(c, approved_only=True)
        if v is None:
            raise HTTPException(422, "رابط المقال المنشور يُضاف بعد اعتماد الحكم.")
        url = clean_input(body.url)
        if url and not st.public_url_ok(url):
            raise HTTPException(422, "اكتب رابط المقال كما يراه القراء (يبدأ بـ https، على موقعكم العام)، لا عنوان البرنامج.")
        before = v.published_url
        v.published_url = url
        if (v.meta or {}).get("published_url_from"):  # كتب المحرر الرابط بنفسه: لم يعد «من الحكم السابق»
            v.meta = {k: x for k, x in (v.meta or {}).items() if k != "published_url_from"}
        record(db, user, "verdict.published_url", "claim", str(cid), {"url": before}, {"url": url, "verdict_id": v.id})
        db.commit()
        return st.claimreview_status(db, c) | {"claimreview": st.claimreview(db, c)}

    @router.put("/claims/{cid}/standards")
    def put_standards(cid: int, body: StandardsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
        """«لماذا اخترنا هذه الشائعة» و«التواصل مع صاحب الشائعة» (تاريخه، وسيلته، ردّ أو لم يردّ)."""
        _need(user, WORK)
        c = _claim(db, cid)
        meta = dict(c.meta or {})
        now = utcnow().isoformat()
        if body.why is not None:
            meta["why_chosen"] = {"text": clean_input(body.why, multiline=True), "by": user.id, "at": now}
        if any(x is not None for x in (body.contact_date, body.contact_channel, body.contact_result, body.contact_note, body.contact_skip)):
            old = dict(meta.get("claimant_contact") or {})
            if body.contact_channel is not None and body.contact_channel and body.contact_channel not in st.CONTACT_CHANNELS:
                raise HTTPException(422, "وسيلة التواصل غير معروفة")
            if body.contact_result is not None and body.contact_result and body.contact_result not in st.CONTACT_RESULTS:
                raise HTTPException(422, "نتيجة التواصل غير معروفة")
            if body.contact_date:
                try:
                    d = datetime.fromisoformat(body.contact_date[:10]).date()
                except ValueError:
                    raise HTTPException(422, "اكتب تاريخ التواصل بصيغة 2026-12-24") from None
                if not 2000 <= d.year <= 2100:
                    raise HTTPException(422, "تاريخ التواصل بين سنة 2000 وسنة 2100")
                old["date"] = d.isoformat()
            for k, val in (("channel", body.contact_channel), ("result", body.contact_result)):
                if val is not None:
                    old[k] = val
            if body.contact_note is not None:
                old["note"] = clean_input(body.contact_note, multiline=True)
            if body.contact_skip is not None:
                old["skip"] = clean_input(body.contact_skip)
            old.update(by=user.id, at=now)
            meta["claimant_contact"] = old
        for key, val, ok in (("speaker_type", body.speaker_type, st.SPEAKER_TYPES), ("lang", body.lang, {"ar": 1, "en": 1})):
            if val is None:
                continue
            if val and val not in ok:
                raise HTTPException(422, "اختر نوع القائل: شخص أو جهة أو حساب مجهول." if key == "speaker_type" else "اللغة: العربية أو الإنجليزية.")
            if val:
                meta[key] = val
            else:
                meta.pop(key, None)
        c.meta = meta
        record(db, user, "claim.standards", "claim", str(cid), None,
               {"why": bool(body.why), "contact": (meta.get("claimant_contact") or {}).get("result", ""),
                **({"speaker_type": body.speaker_type} if body.speaker_type is not None else {}),
                **({"lang": body.lang} if body.lang is not None else {})})
        db.commit()
        return st.ifcn(c)

    @router.post("/claims/{cid}/statement/draft")
    def statement_draft(cid: int, body: DraftIn, bg: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
        """مسودة «بيان توضيحي» من الحكم المعتمد. مع المساعد الذكي: تُرسل المسودة لتحسين صياغتها، وتُعرض اقتراحات
        كل محرك بجانب المسودة؛ الصحفي يختار ويعدّل ويعتمد، ولا يُنشر شيء."""
        _need(user, WORK)
        c = _claim(db, cid)
        v = core.current_verdict(c, approved_only=True)
        if v is None:
            raise HTTPException(422, "البيان التوضيحي يُكتب من حكم معتمد.")
        from marsad.core.branding import org_display_name

        text = st.statement_template(db, c, v, org_display_name(db))
        stt = {"text": text, "draft_of": v.id, "by": user.id, "at": utcnow().isoformat(), "approved": False, "batch_id": None}
        msg = ""
        if body.use_ai:
            from marsad.engines import service as engines

            try:
                # المسودة جاهزة دونه، فلا ينتظره أحد: انقطاع الشبكة يُنتظر (مهمة خلفية)
                from marsad.agents import permissions as perm

                b = engines.create_batch(db, user, "refine_statement", {"text": text, "claim": c.text}, background=True,
                                         sensitivity=perm.claim_sensitivity(c, db))  # حساسية الشائعة (r3 #1)
                stt["batch_id"] = b.id
                bg.add_task(engines.execute_batch, b.id)  # بعد حفظ الطلب
            except (engines.EngineError, perm.PermissionError_) as e:
                msg = f"لم يُرسل إلى المساعد الذكي: {e} المسودة جاهزة دونه."
        c.meta = {**(c.meta or {}), "statement": stt}
        record(db, user, "statement.draft", "claim", str(cid), None, {"ai": bool(stt["batch_id"])})
        db.commit()
        return {**stt, "message": msg}

    @router.put("/claims/{cid}/statement")
    def statement_save(cid: int, body: StatementIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, WORK)
        c = _claim(db, cid)
        old = st.statement(c)
        if not old:
            raise HTTPException(422, "أنشئ المسودة أولًا.")
        text = clean_input(body.text, multiline=True).strip()
        if len(text) < 20:
            raise HTTPException(422, "البيان قصير جدًا؛ اكتب نصه كاملًا.")
        new = {**old, "text": text, "edited_by": user.id, "edited_at": utcnow().isoformat(), "approved": bool(body.approve)}
        if body.approve:
            new.update(approved_by=user.id, approved_at=utcnow().isoformat())
        c.meta = {**(c.meta or {}), "statement": new}
        record(db, user, "statement.approve" if body.approve else "statement.edit", "claim", str(cid), None, {"length": len(text)})
        db.commit()
        return new

    @router.get("/claims/{cid}/statement/export")
    def statement_export(cid: int, fmt: str = "docx", user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, WORK)
        c = _claim(db, cid)
        s = st.statement(c)
        if not s.get("text"):
            raise HTTPException(422, "لا مسودة بيان بعد.")
        if fmt not in ("docx", "text", "print"):
            raise HTTPException(422, "الصيغة غير متاحة هنا. المتاح: docx، text، print")
        from marsad.core import exports as ex
        from marsad.core.exports import Doc

        lines = [x for x in s["text"].split("\n")]
        title = lines[0].strip() or "بيان توضيحي"
        blocks = [("p", x) for x in lines[1:] if x.strip()]
        if not s.get("approved"):
            blocks.insert(0, ("notice", "مسودة لم تُعتمد بعد."))
        return ex.respond(Doc(title, blocks, {"name": f"بيان توضيحي {c.text[:40]}"}), fmt, ex.context(db), key="claims",
                          label="بيان توضيحي", title=c.text[:60])

    # ---------- فحص الخصوصية لكل ما يخرج للجمهور (القالب الواحد) ----------

    @router.get("/claims/{cid}/public-privacy")
    def public_privacy(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, WORK)
        from marsad.observatory import public_out

        c = _claim(db, cid)
        if core.current_verdict(c, approved_only=True) is None:
            raise HTTPException(422, "لا حكم معتمد بعد.")
        return public_out.review(db, c)

    @router.post("/claims/{cid}/public-privacy")
    def public_privacy_decide(cid: int, body: PublicNameIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, WORK)
        from marsad.observatory import public_out

        c = _claim(db, cid)
        try:
            r = public_out.decide(db, user, c, body.name, body.by)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        db.commit()
        return r

    @router.post("/claims/{cid}/public-privacy/confirm")
    def public_privacy_confirm(cid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, WORK)
        from marsad.observatory import public_out

        c = _claim(db, cid)
        try:
            r = public_out.confirm(db, user, c)
        except (ValueError, public_out.PrivacyPending) as e:
            raise HTTPException(422, str(e)) from None
        db.commit()
        return r

    @router.get("/claims/{cid}/share-text")
    def share_text(cid: int, link: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
        _need(user, WORK)
        c = _claim(db, cid)
        from marsad.observatory import public_out

        try:
            public_out.require_reviewed(db, c)
        except public_out.PrivacyPending as e:
            raise HTTPException(422, str(e)) from None
        return PlainTextResponse(card_data(db, c, clean_input(link)[:200])["share"])

    @router.post("/claims/{cid}/bundle")
    async def bundle(cid: int, request: Request, square: UploadFile | None = File(None), story: UploadFile | None = File(None),
                     link: str = Form(""), user: User = Depends(current_user), db: Session = Depends(get_db)):
        """«حزمة جاهزة للنشر»: ملف ZIP فيه البطاقتان المربعة والعمودية ونص المشاركة و«كيف تحققنا للنشر» (Word من النص المفحوص)
        وClaimReview (إن وُجد رابط المقال). التقرير الداخلي تنزيل منفصل باسم من نزّله."""
        _need(user, WORK)
        c = _claim(db, cid)
        v = core.current_verdict(c, approved_only=True)
        if v is None:
            raise HTTPException(422, "الحزمة لأحكام الشائعات المعتمدة فقط.")
        from marsad.core import exports as ex
        from marsad.core import naming

        from marsad.observatory import public_out

        try:
            public_out.require_reviewed(db, c)
        except public_out.PrivacyPending as e:
            raise HTTPException(422, str(e)) from None
        ctx = ex.context(db)
        d = card_data(db, c, clean_input(link)[:200])
        files: list[tuple[str, bytes]] = []
        for up, nm in ((square, d["files"]["square"]), (story, d["files"]["story"])):
            if up is None:
                continue
            raw = await up.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024 or not raw.startswith(b"\x89PNG"):
                raise HTTPException(422, "صورة البطاقة غير صالحة (PNG حتى 8 م.ب).")
            files.append((nm, raw))
        text = d["share"].encode("utf-8")
        files.append((naming.file_name("نص المشاركة", c.text, hashlib.sha256(text).hexdigest(), v.approved_at, ".txt"), text))
        from marsad.reach.cards import alt_text  # النص البديل للبطاقة لمنصات تقبله (r5 N7)

        alt = alt_text(db, c).encode("utf-8")
        files.append((naming.file_name("نص بديل", c.text, hashlib.sha256(alt).hexdigest(), v.approved_at, ".txt"), alt))
        # تقرير عام من النص المفحوص وحده؛ التقرير الداخلي (أسماء الفريق والملاحظات والتجاوزات) لا يدخل الحزمة أبدًا (r2 B11)
        from marsad.deskx.public import public_report_doc

        doc = ex.render(public_report_doc(db, c), "docx", ctx)
        files.append((ex.file_name("كيف تحققنا للنشر", c.text[:60], "docx", ctx, doc), doc))
        cr = st.claimreview(db, c)
        note = ""
        if cr:
            raw = json.dumps(cr, ensure_ascii=False, indent=1).encode("utf-8")
            files.append((ex.file_name("ClaimReview", c.text[:60], "json", ctx, raw), raw))
        else:
            note = "دون ClaimReview: أضف رابط المقال المنشور أولًا."
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for nm, raw in files:
                z.writestr(nm, raw)
        raw = buf.getvalue()
        name = naming.file_name("حزمة جاهزة للنشر", c.text, hashlib.sha256(raw).hexdigest(), ctx.generated, ".zip")
        record(db, user, "claim.bundle", "claim", str(cid), None, {"files": len(files), "claimreview": bool(cr)})
        db.commit()
        headers = naming.export("claims", name, raw)
        if note:
            from urllib.parse import quote

            headers["X-Marsad-Note"] = quote(note)
        return Response(raw, media_type="application/zip", headers=headers)


def card_data(db: Session, c: Claim, link: str = "") -> dict:
    """بيانات بطاقة النتيجة (كما في /claims/{cid}/card) من القالب الواحد للمخارج العامة (public_out): الحقيقة أولًا،
    والشائعة قصيرة بعد «يُتداول:»، وإشعار التصحيح، واسم الجهة ورابط المقال، وحالة فحص الخصوصية."""
    from marsad.core import naming
    from marsad.observatory import public_out

    v = next((v for v in reversed(c.verdicts) if v.status == "approved"), None)
    if v is None:
        raise HTTPException(422, "البطاقة لأحكام الشائعات المعتمدة فقط")
    o = public_out.outputs(db, c, link)
    sha = hashlib.sha256(f"{c.id}|{v.id}|{v.label}|{v.explanation or ''}".encode()).hexdigest()
    names = {k: naming.file_name(f"بطاقة نتيجة {k_ar}", c.text, sha, v.approved_at, ".png")
             for k, k_ar in (("square", "مربعة"), ("story", "عمودية"))}
    return {"claim": o["claim"], "claim_short": o["claim_short"], "truth": o["truth"], "label": v.label, "sublabel": v.sublabel or "",
            "label_full": o["label_full"], "grade": v.evidence_grade, "grade_plain": o["grade_plain"], "explanation": o["truth"],
            "date": o["date"], "org": o["org"], "org_missing": o["org_missing"], "org_setup": o["org_setup"], "files": names,
            "how": o["how"], "correction": o["correction"], "link": o["link"], "link_hint": o["link_hint"], "share": o["share"],
            "privacy": o["privacy"]}


def site_html(d, ctx) -> str:
    """صفحة HTML بسيطة لموقع الجهة: دون شريط الطباعة ودون خطوط البرنامج الداخلية."""
    from html import escape

    from marsad.core.exports import _plain

    parts = []
    for b in d.blocks:
        kind, val = b[0], b[1]
        if kind == "h":
            parts.append(f"<h2>{escape(val)}</h2>")
        elif kind == "p":
            parts.append("".join(f"<p>{escape(x)}</p>" for x in str(val).split("\n") if x.strip()))
        elif kind == "kv":
            parts.append("<dl>" + "".join(f"<dt>{escape(k)}</dt><dd>{escape(_plain(v, ctx.tz))}</dd>" for k, v in val) + "</dl>")
    return f"""<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(d.title)}</title>
<style>body{{font-family:system-ui,'Noto Sans Arabic',Tahoma,sans-serif;max-width:760px;margin:24px auto;padding:0 16px;line-height:1.8;color:#18202a}}
h1{{font-size:24px}}h2{{font-size:18px;margin-top:28px;border-bottom:2px solid #0f766e;padding-bottom:4px}}dt{{font-weight:700;margin-top:8px}}dd{{margin:0}}</style>
</head><body><h1>{escape(d.title)}</h1>{''.join(parts)}</body></html>"""
