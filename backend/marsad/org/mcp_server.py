"""خادم MCP للقراءة فقط: أدوات الذكاء الاصطناعي (Claude وopencode وغيرهما) تسأل مرصد عن الأحكام المنشورة.

البروتوكول: Model Context Protocol عبر «Streamable HTTP» على ‎/api/mcp: كل رسالة JSON-RPC 2.0 في طلب POST،
والجواب JSON مباشرة (دون بث SSE ودون جلسات؛ المواصفة تسمح بذلك). بنينا الجزء الصغير الذي نحتاجه بأنفسنا بدل حزمة
`mcp`: لا اعتماديات جديدة في المُثبِّت، والطلب يمر بالحماية نفسها التي تمر بها الواجهة البرمجية v1.

ما يُرى هنا هو ما يراه الشريك بالواجهة البرمجية تمامًا (public_api): الأحكام المعتمدة وحدها، دون السري ولا المرتبط بتحقيق
ولا ما «يذكر أشخاصًا عاديين»، ونص الشائعة والشرح بعد فحص الخصوصية الآلي، ودون أسماء الصحفيين ولا الملاحظات الداخلية
ولا أرقام المرسلين. فكرة الأدوات للقراءة فقط مأخوذة من فكرة في opencode (MIT)؛ الكود هنا مكتوب من جديد.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.audit import record
from marsad.core.arabic import count_ar
from marsad.db import utcnow
from marsad.models import User
from marsad.models.claims import Claim, Verdict
from marsad.models.org import ApiToken

SCOPE = "mcp.read"
SETTING = "mcp.settings"  # {"enabled": bool}
OWNERS = "mcp.owners"  # {"<رقم الرمز>": رقم المستخدم الذي يستعمله}: قفله السريع يوقف الرمز
PATH = "/api/mcp"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # الأحدث أولًا
SERVER = {"name": "marsad", "title": "مرصد التحقق", "version": "1"}
INSTRUCTIONS = ("مرصد التحقق: أحكام التحقق المعتمدة والمنشورة لدى غرفة الأخبار. للقراءة فقط. "
                "قبل أن تقول إن خبرًا صحيح أو كاذب، استعمل check_claim لترى هل تحققنا منه، واذكر الحكم وتاريخه ورابطه. "
                "غياب النتيجة لا يعني أن الخبر صحيح. Read-only fact-check verdicts; answer in Arabic.")
MAX_RESULTS = 25
VERDICT = ("حكم", "حكمان", "أحكام", "حكمًا", False)
PREBUNK = ("تنبيه مسبق", "تنبيهان مسبقان", "تنبيهات مسبقة", "تنبيهًا مسبقًا", False)
CLAIM = ("شائعة", "شائعتان", "شائعات", "شائعة", True)
NOT_FOUND_HINT = "هذا لا يعني أن الخبر صحيح: اطلب من فريق التحقق فحصه."

TOOLS = [
    {"name": "search_verdicts", "title": "ابحث في الأحكام المنشورة",
     "description": "يبحث بالكلمات في أحكام التحقق المعتمدة (نص الشائعة والشرح) ويعيد الحكم وتاريخه ورابطه العام. "
                    "Search approved fact-check verdicts by keywords.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "كلمات البحث، مثل: تعطيل المدارس"},
         "limit": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS, "default": 10}}, "required": ["query"]}},
    {"name": "check_claim", "title": "هل تحققنا من هذا من قبل؟",
     "description": "الصق نص خبر أو منشور: يعيد الأحكام السابقة القريبة منه (بالحروف أو بالمعنى) مع الحكم والتاريخ والرابط. "
                    "Has this claim been fact-checked before?",
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string", "description": "نص الخبر أو المنشور (10 أحرف على الأقل)"},
         "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5}}, "required": ["text"]}},
    {"name": "get_verdict", "title": "حكم واحد بالتفصيل",
     "description": "الحكم الكامل لشائعة برقمها (كما يظهر في نتائج الأدوات الأخرى): الشرح ودرجة الدليل والتصحيح إن وُجد. "
                    "Full verdict by claim id.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "integer", "description": "رقم الشائعة"}}, "required": ["id"]}},
    {"name": "recent_verdicts", "title": "أحدث الأحكام",
     "description": "الأحكام التي اعتُمدت في آخر عدد من الأيام (الافتراضي 7، والحد 90). Latest approved verdicts.",
     "inputSchema": {"type": "object", "properties": {
         "days": {"type": "integer", "minimum": 1, "maximum": 90, "default": 7},
         "limit": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS, "default": 10}}}},
    {"name": "list_prebunks", "title": "التنبيهات المسبقة",
     "description": "التنبيهات المسبقة المعتمدة: شائعات نتوقعها وكيف يتحقق منها الناس بأنفسهم. Approved prebunks.",
     "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": MAX_RESULTS, "default": 10}}}},
]
for _t in TOOLS:  # كلها للقراءة فقط ولا تصل إلى الإنترنت
    _t["annotations"] = {"title": _t["title"], "readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                         "openWorldHint": False}
TOOL_NAMES = {t["name"] for t in TOOLS}


class ToolError(ValueError):
    """خطأ يفهمه المستعمل: يعود نتيجةً بعلامة isError لا خطأ بروتوكول."""


class Refused(Exception):
    """رفض الطلب كله برمز HTTP ورسالة عربية."""

    def __init__(self, status: int, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status, self.message, self.headers = status, message, headers or {}


# ---------- الإعداد ----------

def settings(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    s = get_setting(db, SETTING, {}) or {}
    return {"enabled": bool(s.get("enabled"))}


def set_enabled(db: Session, actor: User, enabled: bool) -> dict:
    from marsad.org import sensitive
    from marsad.rbac.service import set_setting

    if settings(db)["enabled"] == bool(enabled):
        return settings(db)
    set_setting(db, SETTING, {"enabled": bool(enabled)}, actor)
    sensitive.alert(db, actor, "mcp.settings", "سمح لأدوات الذكاء الاصطناعي بالقراءة من مرصد (MCP)" if enabled
                    else "أوقف قراءة أدوات الذكاء الاصطناعي من مرصد (MCP)")
    return settings(db)


def owners(db: Session) -> dict[str, int]:
    from marsad.rbac.service import get_setting

    return {str(k): int(v) for k, v in (get_setting(db, OWNERS, {}) or {}).items() if v}


def set_owner(db: Session, actor: User, token_id: int, user_id: int | None) -> None:
    from marsad.rbac.service import set_setting

    o = owners(db)
    if user_id:
        o[str(token_id)] = int(user_id)
    else:
        o.pop(str(token_id), None)
    set_setting(db, OWNERS, o, actor)


def owner_of(db: Session, t: ApiToken) -> User | None:
    uid = owners(db).get(str(t.id)) or t.created_by
    return db.get(User, uid) if uid else None


def tokens(db: Session) -> list[ApiToken]:
    return [t for t in db.scalars(select(ApiToken).order_by(ApiToken.id.desc())) if SCOPE in (t.scopes or [])]


# ---------- الحماية ----------

def guard(db: Session, header: str | None, ip: str) -> ApiToken:
    """مفعّل؟ رمز صالح بصلاحية mcp.read ومن عنوان مسموح؟ صاحبه دون قفل سريع وحسابه فعّال؟ وضمن حد القراءة؟"""
    from marsad.auth import travel
    from marsad.org import public_api

    if not settings(db)["enabled"]:
        raise Refused(403, "قراءة أدوات الذكاء الاصطناعي من مرصد (MCP) مطفأة. يفعّلها المدير من «الإدارة ← ربط برامج أخرى».")
    try:
        t = public_api.authenticate(db, header, SCOPE, ip=ip)
    except PermissionError as e:
        code, msg = str(e).split("|", 1)
        if code == "403" and "الصلاحية" in msg:
            msg = "هذا الرمز لا يملك صلاحية «القراءة عبر MCP». أنشئ رمزًا من قسم «أدوات الذكاء الاصطناعي (MCP)»."
        elif "ملغى" in msg:
            msg = "الرمز ملغى. اطلب رمز MCP جديدًا من مدير البرنامج والصقه في إعداد أداتك."
        db.commit()
        raise Refused(int(code), msg, {"WWW-Authenticate": 'Bearer realm="marsad"'} if code == "401" else None) from None
    who = owner_of(db, t)
    if who is not None and (not who.is_active or travel.vault_locked(db, who)):
        why = "القفل السريع" if who.is_active else "حساب موقوف"
        record(db, None, "mcp.blocked", "api_token", str(t.id), None, {"name": t.name, "why": why})
        db.commit()
        raise Refused(403, "هذا الرمز موقوف الآن لأن صاحبه فعّل «القفل السريع»." if who.is_active
                      else "هذا الرمز موقوف لأن حساب صاحبه موقوف.")
    db.commit()
    if not public_api.read_rate_ok(t):
        raise Refused(429, f"تجاوز الرمز حد القراءة ({public_api.READS_PER_MINUTE} طلبًا في الدقيقة). انتظر دقيقة.",
                      {"Retry-After": "60"})
    return t


# ---------- ما يخرج ----------

def _when(db: Session, d) -> str:
    """«25/12/2026 14:05 بتوقيت عمّان»."""
    from marsad.ops.netstate import when_ar

    return when_ar(db, d) if d else ""


def _links(db: Session, c: Claim, v: Verdict) -> dict:
    """رابط المقال المنشور (إن كان عامًا)، ورابط صفحة «كيف تحققنا» من «عنوان الصفحات العامة» حين يُكتب وتكون الصفحة فعّالة."""
    from marsad.claims.standards import public_url_ok
    from marsad.core.public_page import internal_host, public_base
    from marsad.deskx import pages

    art = (v.published_url or "").strip()
    out = {"article_url": art if public_url_ok(art) else "", "page_url": ""}
    base = public_base(db)
    if base and not internal_host(base) and pages.settings(db)["verdict_pages"]:
        p = pages.page_for(db, c)
        if p is not None:
            out["page_url"] = f"{base}/public/v/{p.token}"
    return out


def _visible(db: Session, claims: list[Claim]) -> list[tuple[Claim, Verdict]]:
    """الحكم المعتمد الحالي لكل شائعة، دون ما يُحجب عن الشركاء (السري والمرتبط بتحقيق وما يذكر أشخاصًا عاديين)."""
    from marsad.claims.core import current_verdict
    from marsad.org.public_api import withheld

    pairs = [(c, current_verdict(c, approved_only=True)) for c in claims if c is not None and c.status not in ("triage", "dismissed")]
    pairs = [(c, v) for c, v in pairs if v is not None]
    hide = withheld(db, [c for c, _ in pairs])
    return [(c, v) for c, v in pairs if c.id not in hide]


def verdict_item(db: Session, t: ApiToken, c: Claim, v: Verdict, *, full: bool = False, pub=None) -> dict:
    from marsad.claims.standards import correction_info, label_text
    from marsad.observatory import public_out
    from marsad.org.public_api import canary

    pub = pub if pub is not None else public_out.public_people(db)
    expl = public_out.partner_text(db, c, v.explanation or "", pub)
    item = {"id": c.id, "claim": public_out.partner_text(db, c, c.text, pub), "label": label_text(v),
            "evidence_grade": v.evidence_grade, "evidence_plain": public_out.GRADE_PLAIN.get(v.evidence_grade, ""),
            "explanation": expl if full else public_out.cut(expl, 400),
            "approved_at": v.approved_at.isoformat() if v.approved_at else None, "approved_ar": _when(db, v.approved_at),
            **_links(db, c, v)}
    if t is not None:
        item["ref"] = canary(t, c.id)  # علامة الرمز: تدل على الرمز الذي خرج منه نص مسرَّب (كما في الواجهة البرمجية)
    if c.speaker:
        item["speaker"] = public_out.partner_text(db, c, c.speaker, pub)
    k = correction_info(db, c)
    if k is not None:
        item["correction"] = {"at": k["at"].isoformat(), "at_ar": _when(db, k["at"]), "before": k["before"], "after": k["after"]}
    return item


def _text_item(x: dict) -> str:
    lines = [f"• رقم {x['id']} — الحكم: {x['label']}" + (f" ({x['evidence_plain']})" if x.get("evidence_plain") else ""),
             f"  الشائعة: «{x['claim']}»"]
    if x.get("score") is not None:
        lines.append(f"  التشابه: {round(x['score'] * 100)}٪" + (" (بالمعنى)" if x.get("by") == "meaning" else "")
                     + (f" — تختلف في: {x['differs_ar']}" if x.get("differs_ar") else ""))
    if x.get("explanation"):
        lines.append(f"  الشرح: {x['explanation']}")
    if x.get("correction"):
        lines.append(f"  صُحّح في {x['correction']['at_ar']}")
    lines.append(f"  اعتُمد في {x['approved_ar']}")
    for k, n in (("article_url", "المقال"), ("page_url", "كيف تحققنا")):
        if x.get(k):
            lines.append(f"  {n}: {x[k]}")
    return "\n".join(lines)


def _limit(args: dict, default: int = 10, top: int = MAX_RESULTS) -> int:
    try:
        n = int(args.get("limit", default))
    except (TypeError, ValueError):
        raise ToolError("limit رقم صحيح") from None
    return max(1, min(n, top))


def _approved_claims(db: Session, since=None, scan: int = 3000) -> list[Claim]:
    q = select(Verdict.claim_id).where(Verdict.status == "approved")
    if since is not None:
        q = q.where(Verdict.approved_at >= since)
    ids = list(dict.fromkeys(db.scalars(q.order_by(Verdict.approved_at.desc()).limit(scan))))
    found = {c.id: c for c in db.scalars(select(Claim).where(Claim.id.in_(ids)))} if ids else {}
    return [found[i] for i in ids if i in found]


def search_verdicts(db: Session, t: ApiToken, args: dict) -> tuple[str, dict]:
    from marsad.observatory import public_out
    from marsad.search import text_has
    from marsad.text import normalize_ar, search_terms

    q = str(args.get("query") or "").strip()
    terms = [x for x in search_terms(q) if x]
    if not terms:
        raise ToolError("اكتب كلمة بحث واحدة على الأقل.")
    n = _limit(args)
    pub = public_out.public_people(db)
    out = []
    for c, v in _visible(db, _approved_claims(db)):
        raw = normalize_ar(" ".join([c.text or "", c.speaker or "", v.explanation or "", v.label or "", v.sublabel or ""]))
        if not all(text_has(raw, w) for w in terms):
            continue
        item = verdict_item(db, t, c, v, pub=pub)
        shown = normalize_ar(" ".join([item["claim"], item.get("speaker", ""), item["explanation"], item["label"]]))
        if all(text_has(shown, w) for w in terms):  # تطابق ما يخرج فعلًا: اسم شخص عادي مُجهَّل لا يُعثر عليه بالبحث
            out.append(item)
        if len(out) >= n:
            break
    head = f"الأحكام المعتمدة عن «{q[:80]}»: {count_ar(len(out), VERDICT)}." if out else f"لا أحكام معتمدة عن «{q[:80]}». {NOT_FOUND_HINT}"
    return "\n\n".join([head] + [_text_item(x) for x in out]), {"query": q, "verdicts": out}


def check_claim(db: Session, t: ApiToken, args: dict) -> tuple[str, dict]:
    from marsad.claims.core import similar_claims
    from marsad.observatory import public_out

    text = str(args.get("text") or "").strip()
    if len(text) < 10:
        raise ToolError("الصق نص الخبر كاملًا (10 أحرف على الأقل).")
    n = _limit(args, 5, 10)
    near = similar_claims(db, text[:4000], limit=30)
    by_id = {x["id"]: x for x in near}
    pairs = _visible(db, [db.get(Claim, x["id"]) for x in near])
    pub = public_out.public_people(db)
    out = []
    for c, v in pairs[:n]:
        m = by_id[c.id]
        out.append({**verdict_item(db, t, c, v, pub=pub), "score": m.get("score"), "by": m.get("by", "letters"),
                    "differs_ar": m.get("differs_ar", "")})
    head = (f"نعم، تحققنا من هذا أو مما يشبهه: {count_ar(len(out), CLAIM)}." if out else f"لم نجد تحققًا سابقًا من هذا النص. {NOT_FOUND_HINT}")
    if any(x.get("differs_ar") for x in out):
        head += " انتبه: بعضها شبيه لكنه يختلف في تفصيل (رقم أو مكان أو اتجاه)؛ لا تنقل حكمه كما هو."
    return "\n\n".join([head] + [_text_item(x) for x in out]), {"matches": out}


def get_verdict(db: Session, t: ApiToken, args: dict) -> tuple[str, dict]:
    try:
        cid = int(args.get("id"))
    except (TypeError, ValueError):
        raise ToolError("id رقم الشائعة (عدد صحيح).") from None
    c = db.get(Claim, cid) if 0 < cid < 2**31 else None
    pairs = _visible(db, [c]) if c is not None else []
    if not pairs:
        raise ToolError(f"لا حكم معتمد منشور برقم {cid}.")
    item = verdict_item(db, t, *pairs[0], full=True)
    return _text_item(item), {"verdict": item}


def recent_verdicts(db: Session, t: ApiToken, args: dict) -> tuple[str, dict]:
    from marsad.observatory import public_out

    try:
        days = max(1, min(int(args.get("days", 7)), 90))
    except (TypeError, ValueError):
        raise ToolError("days عدد الأيام (1 إلى 90).") from None
    n = _limit(args)
    pub = public_out.public_people(db)
    rows = _visible(db, _approved_claims(db, utcnow() - timedelta(days=days), scan=n * 4 + 50))
    out = [verdict_item(db, t, c, v, pub=pub) for c, v in rows[:n]]
    head = f"اعتُمد في آخر {count_ar(days, 'day', genitive=True)}: {count_ar(len(out), VERDICT)}." if out else f"لم يُعتمد حكم منشور في آخر {count_ar(days, 'day', genitive=True)}."
    return "\n\n".join([head] + [_text_item(x) for x in out]), {"days": days, "verdicts": out}


def list_prebunks(db: Session, t: ApiToken, args: dict) -> tuple[str, dict]:
    from marsad.core.public_page import internal_host, public_base
    from marsad.deskx import pages
    from marsad.models.reach import Prebunk
    from marsad.reach import prebunk as pb

    n = _limit(args)
    base = public_base(db)
    link_ok = bool(base) and not internal_host(base) and pages.settings(db)["verdict_pages"]
    out = []
    for p in db.scalars(select(Prebunk).where(Prebunk.status == "approved").order_by(Prebunk.approved_at.desc()).limit(n)):
        tech = pb.TECH.get(p.technique) or {}
        out.append({"id": p.id, "title": pb.public_text(db, p.title), "text": pb.public_text(db, p.text),
                    "technique": tech.get("name", ""), "how_to_check": tech.get("check", ""),
                    "tip": pb.public_text(db, p.tip) if p.tip.strip() else "",
                    "approved_at": p.approved_at.isoformat() if p.approved_at else None, "approved_ar": _when(db, p.approved_at),
                    "page_url": f"{base}/public/p/{p.token}" if link_ok and p.token else ""})
    lines = [f"المعتمد: {count_ar(len(out), PREBUNK)}." if out else "لا تنبيهات مسبقة معتمدة بعد."]
    for x in out:
        s = [f"• {x['title']}", f"  {x['text']}"]
        if x["technique"]:
            s.append(f"  الحيلة: {x['technique']}. كيف تتحقق بنفسك: {x['how_to_check']}")
        s.append(f"  اعتُمد في {x['approved_ar']}")
        if x["page_url"]:
            s.append(f"  الرابط: {x['page_url']}")
        lines.append("\n".join(s))
    return "\n\n".join(lines), {"prebunks": out}


HANDLERS = {"search_verdicts": search_verdicts, "check_claim": check_claim, "get_verdict": get_verdict,
            "recent_verdicts": recent_verdicts, "list_prebunks": list_prebunks}


# ---------- JSON-RPC ----------

def _err(mid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def _ok(mid, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _summary(name: str, args: dict) -> dict:
    """ما يُكتب في سجل العمليات عن الاستعلام: الأداة وأول 120 حرفًا مما سُئل."""
    out = {"tool": name}
    for k in ("query", "text"):
        if isinstance(args.get(k), str):
            out[k] = args[k][:120]
    for k in ("id", "days"):
        if isinstance(args.get(k), (int, str)):
            out[k] = str(args[k])[:12]
    return out


def call_tool(db: Session, t: ApiToken | None, name: str, args: dict, *, audit: bool = True) -> dict:
    fn = HANDLERS[name]
    try:
        text, data = fn(db, t, args)
        res = {"content": [{"type": "text", "text": text}], "structuredContent": data, "isError": False}
        n = sum(len(v) for v in data.values() if isinstance(v, list)) or (1 if "verdict" in data else 0)
    except ToolError as e:
        res, n = {"content": [{"type": "text", "text": str(e)}], "isError": True}, 0
    if audit and t is not None:
        record(db, None, "mcp.call", "api_token", str(t.id), None, {**_summary(name, args), "name": t.name, "results": n,
                                                                     "ok": not res["isError"]})
    return res


def handle(db: Session, t: ApiToken | None, msg) -> dict | None:
    """رسالة JSON-RPC واحدة ← جوابها، أو None للإشعارات (لا جواب لها)."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return _err(msg.get("id") if isinstance(msg, dict) else None, -32600, "طلب JSON-RPC غير صالح")
    mid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
    if "id" not in msg:  # إشعار (notifications/initialized وغيره): لا جواب
        return None
    if not isinstance(params, dict):
        return _err(mid, -32602, "params كائن JSON")
    if method == "initialize":
        want = str(params.get("protocolVersion") or "")
        return _ok(mid, {"protocolVersion": want if want in PROTOCOLS else PROTOCOLS[0],
                         "capabilities": {"tools": {"listChanged": False}}, "serverInfo": SERVER, "instructions": INSTRUCTIONS})
    if method == "ping":
        return _ok(mid, {})
    if method == "tools/list":
        return _ok(mid, {"tools": TOOLS})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in TOOL_NAMES:
            return _err(mid, -32602, f"أداة غير معروفة: {str(name)[:60]}")
        if not isinstance(args, dict):
            return _err(mid, -32602, "arguments كائن JSON")
        return _ok(mid, call_tool(db, t, name, args))
    if method in ("resources/list", "prompts/list", "resources/templates/list"):
        return _ok(mid, {method.split("/")[0] if method != "resources/templates/list" else "resourceTemplates": []})
    return _err(mid, -32601, f"طريقة غير مدعومة: {method[:60]}")


# ---------- للإدارة ----------

def client_configs(url: str, token: str = "<الرمز>") -> dict:
    """مقاطع جاهزة للنسخ: Claude Desktop (عبر mcp-remote)، Claude Code (ملف ‎.mcp.json أو الأمر)، opencode (opencode.json)."""
    import json

    bearer = f"Bearer {token}"
    desktop = {"mcpServers": {"marsad": {"command": "npx", "args": ["-y", "mcp-remote", url, "--header", "Authorization:${MARSAD_AUTH}"],
                                         "env": {"MARSAD_AUTH": bearer}}}}
    # Claude Code وopencode: الرمز في متغير بيئة لا في الملف (r3 #10): ملف ‎.mcp.json كثيرًا ما يُرفع إلى Git
    code = {"mcpServers": {"marsad": {"type": "http", "url": url, "headers": {"Authorization": "Bearer ${" + ENV_VAR + "}"}}}}
    oc = {"$schema": "https://opencode.ai/config.json",
          "mcp": {"marsad": {"type": "remote", "url": url, "enabled": True, "oauth": False,
                             "headers": {"Authorization": "Bearer {env:" + ENV_VAR + "}"}}}}
    dump = lambda o: json.dumps(o, ensure_ascii=False, indent=2)  # noqa: E731
    return {"claude_desktop": dump(desktop), "claude_code": dump(code),
            "claude_code_cmd": f"claude mcp add --transport http marsad {url} --header 'Authorization: Bearer ${{{ENV_VAR}}}'",
            "opencode": dump(oc),
            "env_windows": f'setx {ENV_VAR} "{token}"', "env_unix": f"export {ENV_VAR}='{token}'",
            "env_var": ENV_VAR, "git_note": GIT_NOTE}


ENV_VAR = "MARSAD_MCP_TOKEN"
GIT_NOTE = ("الرمز يُحفظ في متغير البيئة MARSAD_MCP_TOKEN على جهازك، لا في ملف الإعداد. لا تضع الرمز نفسه في ‎.mcp.json "
            "ولا في opencode.json، ولا ترفع ملفًا فيه رمز إلى Git.")


def overview(db: Session, base_url: str) -> dict:
    from marsad.org import public_api

    o = owners(db)
    people = {u.id: (u.full_name or u.email) for u in db.scalars(select(User))}
    url = base_url.rstrip("/") + PATH
    toks = []
    for t in tokens(db):
        v = public_api.token_view(t)
        uid = o.get(str(t.id)) or t.created_by
        toks.append({**v, "owner_id": uid, "owner": people.get(uid, "") if uid else ""})
    return {**settings(db), "url": url, "tokens": toks, "configs": client_configs(url),
            "tools": [{"name": x["name"], "title": x["title"], "description": x["description"]} for x in TOOLS],
            "per_minute": public_api.READS_PER_MINUTE,
            "people": [{"id": u.id, "name": u.full_name or u.email} for u in db.scalars(select(User).where(User.is_active.is_(True))
                                                                                         .order_by(User.id))]}
