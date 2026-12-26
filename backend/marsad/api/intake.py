"""الإدخال الذكي في الرئيسية: خانة واحدة يُلصق فيها رابط أو نص أو يُسحب إليها ملف.

POST /api/intake/detect يتعرّف على ما وصل ويقول بكلمات بسيطة ما هو («رابط موقع إخباري»، «تسجيل صوتي من واتساب»…)،
ويقترح ما يمكن فعله به مما يملك المستخدم صلاحيته فقط. لا يحفظ شيئًا: الواجهة تنفّذ الاختيار عبر المسارات القائمة.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from marsad.api.deps import current_user
from marsad.claims import parse as claim_parse
from marsad.db import get_db
from marsad.models import User
from marsad.monitor import source_import
from marsad.monitor.discover import canonical_url, clean_url, guess_kind, looks_like_url
from marsad.rbac.service import effective_permissions
from marsad.core.arabic import EXEC_MESSAGE, LINK, count_ar, is_executable

router = APIRouter(prefix="/api/intake", tags=["intake"])
SAMPLE = 6 * 1024 * 1024  # يكفي لمعرفة النوع ولقراءة جدول أو نص؛ الصور والفيديو يرفعها المتصفح كاملة إلى المختبر
TEXT_MAX = 200_000  # حرف يُقرأ من النص الملصق؛ الباقي يُترك مع ملاحظة
CLEAN_MAX = 20_000  # حرف يُعاد من النص النظيف (parsed.clean)، مع truncated
BODY_MAX = 10 * 1024 * 1024  # طلب JSON أكبر من هذا يُرفض (النص نفسه يُقص عند TEXT_MAX)

ACTIONS = {
    "follow": ("تابع هذا الموقع", "يُضاف إلى المصادر ويبدأ رصده الآن", ("sources.manage",)),
    "claim": ("تحقق من هذا الخبر", "تُفتح شائعة جديدة فيها الرابط", ("claims.create",)),
    "snapshot": ("احفظ الصفحة الآن", "نسخة مؤرشفة ببصمة قبل أن تُحذف أو تُعدَّل", ("monitor.view", "claims.create", "cases.create")),
    "add_all": ("أضفها كلها مصادر", "كل رابط يُضاف مصدرًا، ويظهر لكل رابط ما جرى له", ("sources.manage",)),
    "media_lab": ("افحصه في مختبر الصور والفيديو", "بيانات الملف، العلامات، البحث العكسي", ("labs.use",)),
    "audio_lab": ("افحصه في مختبر الصوت", "مدة التسجيل وبصمته ومقارنته بتسجيلات أخرى", ("labs.use",)),
    "media_url": ("افحص الملف من رابطه", "يُنزَّل الملف من الرابط ويُفحص في المختبر", ("labs.use",)),
    "case": ("أضفه إلى تحقيق", "يُرفع إلى ملفات التحقيق الذي تختاره ويُقرأ نصه", ("cases.create", "stories.write")),
    "case_keep": ("أضفه إلى تحقيق", "يُحفظ في ملفات التحقيق كما هو، دون قراءة محتواه", ("cases.create", "stories.write")),
    "import_sources": ("استورد مصادر", "معاينة الجدول قبل إضافة ما فيه من روابط", ("sources.manage",)),
    "rumor": ("سجّله شائعة للتحقق", "يُحفظ نصًا نظيفًا، والأصل محفوظ معه", ("claims.create",)),
    "rumor_media": ("سجّلها شائعة وأرفقها", "اكتب الادّعاء في جملة، فتُسجَّل شائعة والملف فيها دليلًا بعد فحصه", ("claims.create",)),
    "media_fetch": ("اجلب الفيديو من الرابط", "يُنزَّل الفيديو من المنصة (إن فعّله المدير) وتُستخرج لقطاته للبحث العكسي", ("labs.use",)),
}


def _actions(user: User, ids: list[str]) -> list[dict]:
    perms = effective_permissions(user)
    from marsad.features import off_now  # «الإدارة ← المزايا»: التحقيقات المطفأة لا تُعرض زرًا

    if any(i in ("case", "case_keep") for i in ids) and off_now("investigations"):
        ids = [i for i in ids if i not in ("case", "case_keep")]
    return [{"id": i, "label": ACTIONS[i][0], "hint": ACTIONS[i][1]} for i in ids if any(p in perms for p in ACTIONS[i][2])]


def _hidden(user: User, ids: list[str]) -> list[str]:
    """ما لم يُعرض لنقص الصلاحية: تقوله الواجهة («إضافة المصادر يقوم بها المحرّر»)."""
    perms = effective_permissions(user)
    return [ACTIONS[i][0] for i in ids if not any(p in perms for p in ACTIONS[i][2])]


# ---------- الملفات ----------

def sniff_file(raw: bytes, name: str) -> dict:
    """{kind، label، fmt}. kind: image | video | audio | pdf | word | excel | table | text | unknown."""
    n = name.lower()
    ext = Path(n).suffix.lstrip(".")
    h = raw[:64]
    wa_name = bool(re.search(r"(^ptt-|whatsapp|-wa\d{4}|^aud-\d{8}-wa)", n))
    if h[:3] == b"\xff\xd8\xff":
        return {"kind": "image", "fmt": "JPEG", "label": "صورة (JPEG)" + (" من واتساب" if "whatsapp" in n or "-wa" in n else "")}
    if h[:8] == b"\x89PNG\r\n\x1a\n":
        return {"kind": "image", "fmt": "PNG", "label": "صورة (PNG)" + (" قد تكون لقطة شاشة" if "screenshot" in n or "لقطة" in n else "")}
    if h[:4] == b"GIF8":
        return {"kind": "image", "fmt": "GIF", "label": "صورة متحركة (GIF)"}
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return {"kind": "image", "fmt": "WEBP", "label": "صورة (WEBP)"}
    if h[:4] == b"RIFF" and h[8:12] == b"WAVE":
        return {"kind": "audio", "fmt": "WAV", "label": "تسجيل صوتي (WAV)"}
    if h[4:8] == b"ftyp":
        brand = h[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"msf1", b"heim", b"hevc"):
            return {"kind": "image", "fmt": "HEIC", "label": "صورة من هاتف آيفون (HEIC)"}
        if brand in (b"M4A ", b"M4B ") or ext in ("m4a", "aac"):
            return {"kind": "audio", "fmt": "M4A", "label": "تسجيل صوتي (m4a)" + (" من واتساب" if wa_name else "")}
        if brand == b"qt  " or ext == "mov":
            return {"kind": "video", "fmt": "MOV", "label": "فيديو من هاتف آيفون (MOV)"}
        return {"kind": "video", "fmt": "MP4", "label": "فيديو (MP4)" + (" من واتساب" if "whatsapp" in n or "-wa" in n else "")}
    if h[:4] == b"OggS":
        if b"OpusHead" in raw[:200]:
            return {"kind": "audio", "fmt": "OPUS", "label": "تسجيل صوتي من واتساب (رسالة صوتية)" if wa_name or ext in ("opus", "ogg")
                    else "تسجيل صوتي (Opus)"}
        if b"theora" in raw[:200]:
            return {"kind": "video", "fmt": "OGV", "label": "فيديو (OGG)"}
        return {"kind": "audio", "fmt": "OGG", "label": "تسجيل صوتي (OGG)"}
    if h[:3] == b"ID3" or (len(h) > 1 and h[0] == 0xFF and (h[1] & 0xE0) == 0xE0 and ext in ("mp3", "")):
        return {"kind": "audio", "fmt": "MP3", "label": "تسجيل صوتي (MP3)"}
    if h[:4] == b"\x1a\x45\xdf\xa3":
        return {"kind": "video", "fmt": "WEBM", "label": "فيديو (WEBM/MKV)"}
    if h[:4] == b"%PDF":
        return {"kind": "pdf", "fmt": "PDF", "label": "مستند PDF"}
    if h[:2] == b"PK":
        try:
            names = zipfile.ZipFile(io.BytesIO(raw)).namelist()
        except zipfile.BadZipFile:
            names = []
        if any(x.startswith("word/") for x in names) or ext == "docx":
            return {"kind": "word", "fmt": "DOCX", "label": "مستند Word"}
        if any(x.startswith("xl/") for x in names) or ext in ("xlsx", "xlsm"):
            return {"kind": "excel", "fmt": "XLSX", "label": "جدول Excel"}
        if any(x.startswith("ppt/") for x in names):
            return {"kind": "unknown", "fmt": "PPTX", "label": "عرض PowerPoint"}
        return {"kind": "unknown", "fmt": "ZIP", "label": "ملف مضغوط (ZIP)"}
    if h[:4] == b"\xd0\xcf\x11\xe0":
        return {"kind": "word" if ext == "doc" else "excel" if ext == "xls" else "unknown", "fmt": ext.upper() or "OLE",
                "label": {"doc": "مستند Word قديم (‎.doc)", "xls": "جدول Excel قديم (‎.xls)"}.get(ext, "ملف Office قديم")}
    if ext in ("mp4", "mov", "avi", "mkv", "3gp"):
        return {"kind": "video", "fmt": ext.upper(), "label": f"فيديو ({ext.upper()})"}
    if ext in ("mp3", "m4a", "ogg", "opus", "wav", "aac", "amr"):
        return {"kind": "audio", "fmt": ext.upper(), "label": "تسجيل صوتي" + (" من واتساب" if wa_name or ext == "opus" else f" ({ext})")}
    if ext in ("jpg", "jpeg", "png", "webp", "heic"):
        return {"kind": "image", "fmt": ext.upper(), "label": "صورة"}
    if b"\x00" in raw[:2000] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")) and raw[:4000].count(b"\x00") < len(raw[:4000]) // 4:
        return {"kind": "unknown", "fmt": ext.upper(), "label": "ملف لا نعرف نوعه"}
    if ext in ("csv", "tsv") or ext == "txt" or not ext or ext in ("text", "md"):
        return {"kind": "table" if ext in ("csv", "tsv") else "text", "fmt": (ext or "txt").upper(),
                "label": "جدول (CSV)" if ext in ("csv", "tsv") else "ملف نصي"}
    return {"kind": "unknown", "fmt": ext.upper(), "label": "ملف لا نعرف نوعه"}


def _table_links(raw: bytes, name: str) -> dict | None:
    """إن كان الملف جدولًا فيه عمود روابط: عدد الروابط ووصف الأعمدة."""
    try:
        table, info = source_import.read_table(raw, name)
        recs, cols = source_import.to_records(table)
    except (source_import.ImportProblem, ValueError, UnicodeError, KeyError):
        return None
    n = sum(1 for r in recs if r.get("url"))
    return {"links": n, "rows": len(recs), "columns": cols["columns"], **info} if n else None


def _seen_file(db: Session | None, raw: bytes, size: int, sha256: str = "") -> list[dict]:
    """«شوهدت من قبل» للملف المسحوب: بصمته التامة (من الملف كله، أو من المتصفح لملف أكبر من العينة) والإدراكية للصورة."""
    if db is None:
        return []
    from marsad.labs import seen

    try:
        h = seen.hashes_of(raw) if len(raw) >= size else {"sha256": "", "phash": ""}
        if sha256 and len(sha256) == 64 and all(c in "0123456789abcdef" for c in sha256.lower()):
            h["sha256"] = sha256.lower()
        return seen.media_seen_before(db, sha=h["sha256"], phash=h["phash"])
    except Exception:  # noqa: BLE001 — التنبيه إضافة، لا يمنع التعرّف
        return []


def _detect_file(user: User, raw: bytes, name: str, size: int, db: Session | None = None, sha256: str = "") -> dict:
    if not raw:
        return {"kind": "empty", "label": "ملف فارغ", "filename": name, "size": 0,
                "details": ["الملف فارغ، لا شيء فيه لنقرأه أو نحفظه. تأكد أنك اخترت الملف الصحيح ثم أعد المحاولة."],
                "actions": [], "hidden": []}
    if is_executable(raw, name):
        return {"kind": "blocked", "label": "برنامج تنفيذي", "filename": name, "size": size, "details": [EXEC_MESSAGE],
                "actions": [], "hidden": []}
    f = sniff_file(raw, name)
    k = f["kind"]
    out = {"kind": k, "label": f["label"], "filename": name, "size": size, "details": []}
    if k in ("image", "video", "audio"):
        ids = ["media_lab" if k != "audio" else "audio_lab", "rumor_media"]
        out["actions"] = _actions(user, ids)
        out["hidden"] = _hidden(user, ids[:1])
        out["seen_before"] = _seen_file(db, raw, size, sha256) if k != "audio" else []
        return out
    ids = ["case_keep"] if k == "unknown" else ["case"]
    if k in ("excel", "table", "text"):
        tl = _table_links(raw, name)
        if tl:
            out["kind"] = "sources_table" if k != "text" or tl["links"] > 1 else k
            out["label"] = f"{f['label']} فيه {count_ar(tl['links'], LINK)}"
            out["table"] = tl
            out["details"].append("الأعمدة: " + "، ".join(f"{k2} ← {v}" for k2, v in tl["columns"].items()))
            ids = ["import_sources", "case"]
        if k == "text":
            text, _ = source_import.decode(raw)
            if claim_parse.looks_like_whatsapp(text):
                out["kind"] = "text"
                out["label"] = "محادثة منسوخة من واتساب"
                out["parsed"] = _parsed(text)
                out["text"] = text[:20000]
                ids = ["rumor", "case"]
    out["actions"] = _actions(user, ids)
    out["hidden"] = _hidden(user, ids)
    if k == "unknown":
        out["details"].append("لا نستطيع قراءة محتواه، لكن يمكن حفظه كما هو في ملفات تحقيق.")
    return out


# ---------- النص والروابط ----------

def _parsed(text: str) -> dict:
    p = claim_parse.parse(text)
    fs = p.pop("first_seen")
    p.pop("original")
    out = {**p, "first_seen": fs.isoformat() if fs else None, "truncated": False}
    if len(out.get("clean") or "") > CLEAN_MAX:
        out["clean"] = out["clean"][:CLEAN_MAX]
        out["truncated"] = True
    return out


def _safe_text(v) -> str:
    """نص يمكن حفظه وإرجاعه: أنصاف الأزواج المنفردة (مثل U+D800) تُستبدل بدل أن تكسر الرد."""
    return str(v or "").encode("utf-8", errors="replace").decode("utf-8")


def split_links(text: str) -> list[str] | None:
    """إن كان النص كله روابط (أو حسابات @ أو نطاقات) يُرجعها، وإلا None."""
    parts = [p for p in re.split(r"[\s,،;؛|]+", text.strip()) if p.strip()]
    if not parts:
        return None
    # «تيليغرام @name» كلمتان لرابط واحد
    merged, i = [], 0
    while i < len(parts):
        if i + 1 < len(parts) and parts[i + 1].startswith("@") and not looks_like_url(parts[i]):
            merged.append(parts[i] + " " + parts[i + 1])
            i += 2
            continue
        merged.append(parts[i])
        i += 1
    out = []
    for p in merged:
        if not looks_like_url(p.split(" ")[-1]):
            return None
        try:
            out.append(clean_url(p))
        except ValueError:
            return None
    return out


def _detect_text(user: User, text: str, db: Session | None = None) -> dict:
    t = _safe_text(text).strip()
    if not t:
        return {"kind": "empty", "label": "لا شيء بعد", "details": [], "actions": [], "hidden": []}
    if len(t) > TEXT_MAX:
        out = _detect_text(user, t[:TEXT_MAX], db)
        out["details"] = [*out.get("details", []), f"النص طويل جدًا: قرأنا أول {TEXT_MAX:,} حرف فقط، وتُرك الباقي."]
        out["truncated"] = True
        return out
    links = split_links(t)
    if links and len(links) == 1:
        url = links[0]
        g = guess_kind(url)
        ids = ["follow", "claim", "snapshot"]
        if g["what"] == "post":
            ids = ["claim", "snapshot", "follow"]
        if g["what"] in ("image", "video", "audio"):
            ids = ["media_url", "claim", "snapshot"]
        elif db is not None:
            from marsad.labs import extras

            if extras.is_video_post(url) and extras.settings(db)["ytdlp"] and extras.ytdlp_available():
                ids = [*ids[:1], "media_fetch", *ids[1:]]  # منشور فيديو والجلب مفعّل: «اجلب الفيديو من الرابط»
        if g["what"] == "document":
            ids = ["claim", "snapshot"]
        out = {"kind": "url", "label": g["label"], "url": url, "canonical": canonical_url(url), "platform": g["platform"],
               "what": g["what"], "details": [] if url == t else [f"قرأناه هكذا: {url}"]}
        if g["what"] == "post":
            out["details"].append("هذا منشور واحد؛ لمتابعة الصفحة كلها اختر «تابع هذا الموقع».")
        return {**out, "actions": _actions(user, ids), "hidden": _hidden(user, ids)}
    if links:
        by_canon: dict[str, str] = {}
        for u in links:  # «alghad.com» و«https://www.alghad.com/» رابط واحد
            by_canon.setdefault(canonical_url(u), u)
        uniq = list(by_canon.values())
        dups = len(links) - len(uniq)
        kinds: dict[str, int] = {}
        for u in uniq:
            lbl = guess_kind(u)["label"]
            kinds[lbl] = kinds.get(lbl, 0) + 1
        return {"kind": "urls", "label": f"قائمة روابط ({len(uniq)})", "urls": uniq,
                "details": [f"{lbl}: {n}" for lbl, n in kinds.items()] + ([f"مكرر في القائمة: {dups}"] if dups else []),
                "actions": _actions(user, ["add_all"]), "hidden": _hidden(user, ["add_all"])}
    p = _parsed(t)
    wa = p["whatsapp"]
    label = "رسالة منسوخة من واتساب" if wa else "نص"
    if not wa and any(lbl == "علامة إعادة التوجيه" for lbl in p["removed"]):
        label = "رسالة معاد توجيهها"
    details = []
    if wa:
        details.append(f"المرسل: {wa['sender']}" + (f" · عدد الرسائل: {wa['messages']}" if wa["messages"] > 1 else ""))
    if p["links"]:
        details.append(f"فيه {count_ar(len(p['links']), LINK)}")
    if p["phones"]:
        details.append("أرقام هواتف: " + "، ".join(p["phones"][:3]))
    if p["dates"]:
        details.append("تواريخ مذكورة: " + "، ".join(claim_parse.date_display(d) for d in p["dates"][:3]))
    if p.get("amounts"):
        details.append("مبالغ مذكورة: " + "، ".join(p["amounts"][:4]))
    if p["removed"]:
        details.append("سيُحذف من النص المحفوظ: " + "، ".join(p["removed"]))
    ids = ["rumor"]
    out = {"kind": "text", "label": label, "text": t[:20000], "parsed": p, "details": details,
           "actions": _actions(user, ids), "hidden": _hidden(user, ids)}
    if db is not None and len(p["clean"]) >= 15:
        from marsad.labs import seen

        try:
            out["seen_before"] = seen.text_seen_before(db, p["clean"][:4000])
        except Exception:  # noqa: BLE001
            out["seen_before"] = []
    if len(" ".join(p["clean"].split())) < 10:
        out["actions"] = []
        out["details"].append("النص قصير جدًا لتُسجَّل شائعة: اكتب جملة كاملة (10 أحرف على الأقل).")
    return out


@router.post("/detect")
async def detect(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """نص (JSON {"text"} أو حقل text) أو ملف (multipart: file، وsize للحجم الحقيقي إن أُرسل جزء منه)."""
    import json

    from starlette.concurrency import run_in_threadpool

    ctype = request.headers.get("content-type", "")
    if ctype.startswith("multipart/form-data"):
        try:
            form = await request.form()
        except Exception:  # noqa: BLE001 — طلب مقطوع أو مشوّه
            raise HTTPException(422, "لم يصل الملف كاملًا. أعد المحاولة.") from None
        f = form.get("file")
        if f is not None and hasattr(f, "read"):
            raw = await f.read(SAMPLE)
            size = len(raw)
            given = str(form.get("size") or "").strip()
            if given:
                if not given.isdigit():
                    raise HTTPException(422, "حجم الملف يجب أن يكون رقمًا صحيحًا موجبًا.")
                size = int(given) or len(raw)
            # قراءة الجدول أو المستند عمل ثقيل: خارج حلقة الخادم كي لا يتوقف لغيره
            sha = str(form.get("sha256") or "").strip()[:64]
            return await run_in_threadpool(_detect_file, user, raw, _safe_text(getattr(f, "filename", "")), size, db, sha)
        return await run_in_threadpool(_detect_text, user, _safe_text(form.get("text")), db)
    raw_body = await request.body()
    if len(raw_body) > BODY_MAX:
        raise HTTPException(413, "النص أطول من أن يُقرأ هنا. ارفعه ملفًا نصيًا بدل لصقه.")
    try:
        body = json.loads(raw_body.decode("utf-8", errors="replace") or "null")
    except ValueError:
        raise HTTPException(422, "أرسل نصًا أو ملفًا") from None
    if body is None:
        body = {}
    if not isinstance(body, dict):
        raise HTTPException(422, "أرسل نصًا أو ملفًا")
    text = body.get("text")
    if text is not None and not isinstance(text, (str, int, float)):
        raise HTTPException(422, "أرسل نصًا أو ملفًا")
    return await run_in_threadpool(_detect_text, user, _safe_text(text), db)


@router.get("/title")
def page_title(url: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """عنوان الخبر في الرابط لاقتراح نص الشائعة: من الرصد إن كان الخبر مرصودًا، وإلا من الصفحة نفسها (og:title أو <title>).
    لا يحفظ شيئًا؛ إن تعذّر الوصول يُرجع عنوانًا فارغًا ويكتب الصحفي الجملة بنفسه."""
    from sqlalchemy import select

    from marsad.models.monitoring import Item

    try:
        u = clean_url(url)
    except ValueError:
        raise HTTPException(422, "الرابط غير صحيح") from None
    if not any(p in effective_permissions(user) for p in ("claims.create", "monitor.view")):
        raise HTTPException(403, "لا تملك صلاحية لهذه الخطوة. اطلبها من المدير.")
    canon = canonical_url(u)
    for it in db.scalars(select(Item).where(Item.url.in_({u, u.rstrip("/"), u + "/"})).limit(5)):
        if canonical_url(it.url) == canon and it.title:
            return {"title": it.title, "item_id": it.id, "from": "monitor"}
    from marsad.monitor import fetch

    try:
        doc = fetch.parse_html(fetch.require_html(fetch.get(u, check_robots=False)))
    except fetch.FetchError as e:  # تعذّر الوصول أو عنوان داخلي: لا عنوان، والصحفي يكتب الجملة
        return {"title": "", "item_id": None, "from": "", "error": e.code}
    except Exception:  # noqa: BLE001
        return {"title": "", "item_id": None, "from": ""}
    for xp in ("//meta[@property='og:title']/@content", "//meta[@name='twitter:title']/@content", "//title/text()", "//h1//text()"):
        vals = [" ".join(v.split()) for v in doc.xpath(xp) if str(v).strip()]
        if vals:
            return {"title": vals[0][:300], "item_id": None, "from": "page"}
    return {"title": "", "item_id": None, "from": ""}
