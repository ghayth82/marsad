"""أدوات البرنامج التي تستطيع «خطة التحقق» ووكلاؤها أن يقترحوها وينفّذوها.

كل خطوة في الخطة مربوطة بأداة حقيقية هنا. التنفيذ يمر بقواعد «اسمح / اسأل / امنع» (permissions.check) ثم يشغّل الأداة
الموجودة نفسها، ويعيد نتيجة تُعرض للصحفي ودليلًا مقترحًا لا يُضاف إلا إن قبله.

- «auto»: يشغّلها الخادم (قراءة من الأرشيف، فحص رابط، طقس يوم، مطابقة أرقام…).
- «manual»: تفتح الأداة في صفحتها (الظل، اللقطات، سؤال مصدر بشري)، والصحفي يعمل بها بنفسه.
- «agent»: وكيل «مساعد» يُستدعى لخطوة واحدة (نص يدخل ونص يخرج، عبر بوابة المحركات وقواعدها).

لا أداة هنا تنشر شيئًا أو تغيّر حكمًا أو ترسل رسالة.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from marsad.agents import permissions as perm
from marsad.core.arabic import count_ar

NEWS = ("خبر", "خبران", "أخبار", "خبرًا", False)
MATCH = ("نتيجة", "نتيجتان", "نتائج", "نتيجة", True)

TOOLS: dict[str, dict] = {
    "search_archive": {"name": "ابحث في أرشيف المرصد", "kind": "auto",
                       "desc": "شائعات سابقة مشابهة وأحكامها، وأخبار مرصودة تذكر الموضوع.",
                       "params": {"query": "نص البحث (فارغ = نص الشائعة)"}},
    "factcheck_archive": {"name": "ابحث في أحكام منصات التحقق", "kind": "auto",
                          "desc": "أحكام منصات تحقق أخرى نرصدها، وGoogle Fact Check إن فعّله المدير.", "params": {}},
    "official_sources": {"name": "راجع ما نشرته الجهات الرسمية", "kind": "auto",
                         "desc": "أخبار من مواقع الجهات الرسمية الموثّقة تذكر الموضوع.", "params": {"query": "نص البحث (فارغ = نص الشائعة)"}},
    "official_figures": {"name": "قارن بالأرقام المرجعية", "kind": "auto",
                         "desc": "يطابق الأرقام في الشائعة بالأرقام الرسمية المحفوظة في البرنامج.", "params": {}},
    "link_check": {"name": "افحص الرابط", "kind": "auto",
                   "desc": "سلسلة التحويل والنطاق الحقيقي وعمره والنطاقات المقلِّدة.",
                   "params": {"url": "الرابط", "mode": "طريقة الفحص"}},
    "weather": {"name": "طقس ذلك اليوم", "kind": "auto", "desc": "حالة الطقس في المكان والتاريخ المذكورين (مصدر يختاره المدير).",
                "params": {"place": "المكان", "date": "التاريخ", "lat": "خط العرض", "lon": "خط الطول"}},
    "reverse_image": {"name": "ابحث عن أصل الصورة", "kind": "auto",
                      "desc": "روابط البحث العكسي في Google Lens وYandex وTinEye وBing لصورة لها رابط عام (لا يرسل البرنامج الصورة بنفسه).",
                      "params": {"image_url": "رابط الصورة"}},
    "seen_before": {"name": "هل ظهرت من قبل؟", "kind": "auto",
                    "desc": "هل سبق أن مرّ النص أو الصورة على المكتب في شائعة أخرى.", "params": {"media_id": "الصورة أو الفيديو (اختياري)"}},
    "shadow_time": {"name": "الموقع والوقت من الظل", "kind": "manual", "desc": "يقدّر الوقت والمكان من طول الظل واتجاهه.",
                    "page": "/lab-tools/shadow", "params": {}},
    "media_lab": {"name": "افحص الصورة أو الفيديو في المختبر", "kind": "manual",
                  "desc": "البيانات الوصفية وبيانات المصدر (C2PA) واللقطات الرئيسية.", "page": "/media-lab", "params": {}},
    "ask_human": {"name": "اسأل مصدرًا بشريًا", "kind": "manual",
                  "desc": "اتصل بجهة أو شاهد أو خبير، وسجّل ما قاله دليلًا بنفسك.", "page": "", "params": {"who": "من تسأل"}},
    "ask_agent": {"name": "اطلب رأي وكيل مساعد", "kind": "agent",
                  "desc": "وكيل «مساعد» يحلّل خطوة واحدة (نص يدخل ونص يخرج).", "params": {"agent": "اسم الوكيل المساعد"}},
}

# الفعل والمورد في قواعد «اسمح / اسأل / امنع» لكل أداة
ARCHIVE_RES = {"search_archive": ["claims", "items"], "factcheck_archive": ["factchecks"], "official_sources": ["officials", "items"],
               "official_figures": ["figures"], "seen_before": ["claims"]}


# نوع كل معامل في «عدّلها» (r6 #6): الصحفي يختار من قائمة عربية أو تقويم أو مدينة، ولا يكتب رموزًا إنجليزية.
# choice: [القيمة، الاسم، الشرح]؛ date: حقل التاريخ المشترك؛ place: مدينة تملأ الإحداثيات (وهي «متقدمة»)؛ media: ملف من أدلة الشائعة.
LINK_MODE_CHOICES = [["direct", "افتحه من البرنامج", "يتبع التحويلات ويعرف تاريخ التسجيل. صاحب الرابط قد يعرف أن أحدًا فتحه، ومن أين."],
                     ["archive", "عبر الأرشيف", "لا يصل أي طلب إلى موقع الرابط: نسأل أرشيف الإنترنت عن نسخة محفوظة."],
                     ["offline", "دون فتح", "تحليل شكل الرابط وحده (نطاقات مقلِّدة، «@»، حروف متشابهة) دون أي طلب."]]
FIELDS: dict[str, dict[str, dict]] = {
    "link_check": {"url": {"type": "url"}, "mode": {"type": "choice", "choices": LINK_MODE_CHOICES, "default": "direct"}},
    "weather": {"place": {"type": "place"}, "date": {"type": "date"}, "lat": {"type": "number", "advanced": True},
                "lon": {"type": "number", "advanced": True}},
    "reverse_image": {"image_url": {"type": "url"}},
    "seen_before": {"media_id": {"type": "media"}},
}


def cities() -> list[dict]:
    from marsad.labs.shadow import CITIES

    return [{"name": n, "lat": la, "lon": lo} for n, la, lo in CITIES]


class ToolError(ValueError):
    pass


def catalog() -> list[dict]:
    return [{"key": k, "name": v["name"], "kind": v["kind"], "desc": v["desc"], "params": v["params"],
             "fields": {p: FIELDS.get(k, {}).get(p, {"type": "text"}) for p in v["params"]}} for k, v in TOOLS.items()]


def tool_name(key: str) -> str:
    return TOOLS.get(key, {}).get("name", key)


def first_url(text: str) -> str:
    m = re.search(r"https?://[^\s<>«»\"']+", text or "")
    return m.group(0).rstrip(".,،)") if m else ""


def _origin_evidence(e) -> bool:
    """رابط هو «أصل الشائعة» (حيث نُشرت) لا مصدر حكمنا: ما اختاره الصحفي، أو ما جاء من بلاغ أو شريك أو «أرسل إلى المرصد»."""
    from marsad.deskx.public import ORIGIN_TITLES

    d = e.data or {}
    if d.get("role") in ("verdict", "origin"):
        return d["role"] == "origin"
    return d.get("origin") in ("api", "tip", "share") or (e.title or "").startswith(ORIGIN_TITLES)


def _claim_urls(c) -> list[str]:
    """روابط الشائعة نفسها: في نصها، وما جاء مع الرسالة، وأدلة «أصل الشائعة». روابط أدلتنا (بيان الوزارة مثلًا) لا تدخل (r1 #9)."""
    intake = (c.meta or {}).get("intake") or {}
    out = [first_url(c.text)] + [str(u) for u in intake.get("links") or [] if isinstance(u, str)] + \
        [e.url for e in c.evidence if e.url and _origin_evidence(e)]
    return list(dict.fromkeys(u for u in out if u))


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def check_tool(db: Session, user, key: str, params: dict, c, agent: dict | None, ctx: dict) -> None:
    """الأذونات اللازمة لهذه الأداة (تُفحص قبل التشغيل)."""
    if key in ARCHIVE_RES:
        perm.check(db, user, "use_archive", ARCHIVE_RES[key], agent=agent, context=ctx)
    if key in ("weather", "reverse_image", "seen_before"):
        perm.check(db, user, "run_lab", key, agent=agent, context=ctx)
    if key == "weather":
        from marsad.deskx import weather as w

        perm.check(db, user, "fetch_url", "cds.climate.copernicus.eu" if w.settings(db)["source"] == "era5" else "archive-api.open-meteo.com",
                   agent=agent, context=ctx)


def run(db: Session, user, key: str, params: dict, c, agent: dict | None = None, ctx: dict | None = None) -> dict:
    """يشغّل الأداة ويعيد {"summary", "details", "evidence"|None, "open"?}. الأذونات تُفحص هنا أولًا."""
    if key not in TOOLS:
        raise ToolError("أداة غير معروفة")
    ctx = ctx or {}
    p = dict(params or {})
    check_tool(db, user, key, p, c, agent, ctx)
    fn = globals()[f"_run_{key}"]
    return fn(db, user, p, c, agent, ctx)


def _ev(title: str, note: str = "", url: str = "", kind: str = "note", data: dict | None = None) -> dict:
    return {"kind": kind, "title": title[:400], "note": note[:4000], "url": url[:1000], "data": data or {}}


def _run_search_archive(db, user, p, c, agent, ctx):
    from marsad.claims.core import similar_claims
    from marsad.search import search

    q = (p.get("query") or c.text)[:2000]
    from marsad.claims import sensitivity

    sims = [s for s in similar_claims(db, q, limit=6) if s["id"] != c.id]
    hide = sensitivity.travel_filter_ids(db, user, [s["id"] for s in sims])  # «القفل السريع» (r3 #3)
    sims = [s for s in sims if s["id"] not in hide][:5]
    rows, total, _ = search(db, q[:200], limit=5)
    items = [{"id": i.id, "title": i.title or "(دون عنوان)", "url": i.url, "source": i.source.title if i.source else ""} for i in rows]
    summary = f"{count_ar(len(sims), 'claim')} مشابهة في الأرشيف، و{count_ar(len(items), NEWS)} مرصودة."
    lines = [f"- شائعة #{s['id']}: {s['text'][:160]} ({s.get('verdict') or 'دون حكم'})" for s in sims]
    lines += [f"- خبر: {i['title'][:160]} — {i['source']}" for i in items]
    ev = _ev("من خطة التحقق: ما في أرشيف المرصد", "\n".join(lines)) if lines else None
    return {"summary": summary, "details": {"claims": sims, "items": items, "total_items": total}, "evidence": ev}


def _run_factcheck_archive(db, user, p, c, agent, ctx):
    from marsad import factcheck_archive
    from marsad.tools import factcheck

    rows = factcheck_archive.search(db, c.text, limit=5)
    glob: list[dict] = []
    note = ""
    if factcheck._key(db):  # Google Fact Check: يُرسل نص الشائعة إلى الخدمة
        try:
            perm.check(db, user, "web_search", "google_factcheck", agent=agent, context=ctx)
            glob = factcheck.search(db, c).get("global", [])[:5]
        except perm.Denied as e:
            note = str(e)
    summary = f"{count_ar(len(rows), MATCH)} في أرشيف منصات التحقق" + (f"، و{count_ar(len(glob), MATCH)} من Google Fact Check" if glob else "") + "."
    lines = [f"- {r.get('outlet') or ''}: {(r.get('claim') or '')[:160]} ({r.get('rating') or ''})" for r in rows] + [f"- {g['publisher']}: {g['claim'][:160]} ({g['rating']})" for g in glob]
    ev = _ev("من خطة التحقق: أحكام منصات تحقق أخرى (مصدر ثانوي)", "\n".join(lines), data={"other_factcheck": True}) if lines else None
    return {"summary": summary, "details": {"archive": rows, "global": glob, "note": note}, "evidence": ev}


def _run_official_sources(db, user, p, c, agent, ctx):
    from marsad.search import search

    q = (p.get("query") or c.text)[:200]
    rows, _, _ = search(db, q, limit=40)
    items = []
    for i in rows:
        o = i.source.outlet if i.source else None
        if o is not None and o.kind in ("official", "institution"):
            items.append({"id": i.id, "title": i.title or "(دون عنوان)", "url": i.url, "outlet": o.name})
    items = items[:5]
    summary = (f"{count_ar(len(items), NEWS)} من مواقع الجهات الرسمية تذكر الموضوع." if items
               else "لم نجد في الأرشيف ما نشرته جهة رسمية عن هذا. اسأل الجهة نفسها أو راجع موقعها.")
    ev = (_ev(f"من خطة التحقق: {items[0]['outlet']} — {items[0]['title']}", url=items[0]["url"], kind="link") if items else None)
    return {"summary": summary, "details": {"items": items}, "evidence": ev}


def _run_official_figures(db, user, p, c, agent, ctx):
    from marsad.tools import figures

    rows = figures.match(db, c.text)
    summary = (f"{count_ar(len(rows), MATCH)} في الأرقام المرجعية: " + "؛ ".join(r["text"] for r in rows[:3])) if rows else \
        "لا رقم في الشائعة يطابق مؤشرًا محفوظًا في «الأرقام المرجعية»."
    ev = None
    if rows:
        r = rows[0]
        ev = _ev(f"من خطة التحقق: {r['indicator']} — {r['diff_text']}", r["text"] + (f" — المصدر: {r['agency']}" if r.get("agency") else ""),
                 url=r.get("url") or "", kind="official" if r.get("url") else "note")
    return {"summary": summary, "details": {"matches": rows}, "evidence": ev}


def _run_link_check(db, user, p, c, agent, ctx):
    from marsad.deskx import links

    url = (p.get("url") or "").strip() or next(iter(_claim_urls(c)), "")
    if not url:
        raise ToolError("لا رابط في الشائعة: اكتبه في «عدّلها».")
    mode = p.get("mode") if p.get("mode") in links.MODES else "direct"
    note = ""
    full = links.normalize_url(url)
    host = _host(full)
    leak = carries_claim_text(c, full)
    card = {**ctx, "url": full[:500], "mode": mode, "mode_ar": links.MODES.get(mode, mode)}
    if leak:
        card["warning"] = LEAK_WARNING
    if mode == "direct":
        try:
            perm.check(db, user, "fetch_url", host, agent=agent, context=card)
            if leak:  # رابط يحمل نص الشائعة: يُسأل الصحفي ولو كان الموقع مسموحًا (r3 #5)
                _ask_anyway(db, user, host, agent, card)
        except perm.Denied as e:
            mode, note = "offline", f"{e} فحصناه «دون فتح» بدلًا من ذلك."
    elif mode == "archive":
        perm.check(db, user, "fetch_url", "web.archive.org", agent=agent, context=card)

    def hop(next_url: str) -> str | None:
        """كل تحويل إلى موقع آخر يُفحص بالقواعد من جديد (r3 #5): «امنع» يوقف السلسلة، و«اسأل» يطلب الإذن."""
        h = _host(next_url)
        if not h or h == host:
            return None
        hop_card = {**card, "url": next_url[:500], "via": host}
        try:
            perm.check(db, user, "fetch_url", h, agent=agent, context=hop_card)
        except perm.Denied as e:
            return f"توقف الفحص عند التحويل إلى «{h}»: {e}"
        return None

    try:
        r = links.inspect(db, url, mode=mode, hop_check=hop)
    except links.LinkError as e:
        raise ToolError(str(e)) from None
    r["carries_claim_text"] = leak
    s = links.summary(r)
    ev = _ev(s, r["note"], url=r["url"], kind="check", data={"link_check": r})
    return {"summary": s + (f" ({note})" if note else ""), "details": {"link_check": r, "note": note}, "evidence": ev}


LEAK_WARNING = "في الرابط كلمات من نص الشائعة أو أدلتها: فتحه يرسلها إلى صاحب الموقع."


def carries_claim_text(c, url: str) -> bool:
    """هل في عنوان الرابط (مساره أو استعلامه) قطعة من نص الشائعة؟ رابط كتبه المحرك قد يحمل نصًا سريًا إلى موقع خارجي."""
    from urllib.parse import unquote_plus

    from marsad.text import normalize_ar

    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    tail = normalize_ar(unquote_plus(f"{parts.path} {parts.query} {parts.fragment}")).replace("+", " ")
    if len(tail) < 8:
        return False
    words = [w for w in normalize_ar(c.text or "").split() if len(w) >= 3]
    for i in range(max(0, len(words) - 1)):  # كلمتان متتاليتان من الشائعة
        if f"{words[i]} {words[i + 1]}" in tail or f"{words[i]}{words[i + 1]}" in tail.replace(" ", ""):
            return True
    return any(len(w) >= 6 and w in tail for w in words if not w.isascii())


def _ask_anyway(db, user, host: str, agent, card: dict) -> None:
    """«اسأل» حتى لموقع مسموح: موافقة «مرة واحدة» لهذا الموقع وحدها تسوّيه (لا «دائمًا لهذا»)."""
    if user is None:
        raise perm.Denied("رابط يحمل نص الشائعة يحتاج موافقة صحفي، ولا أحد يجيب الآن.", "fetch_url", host)
    if perm._settled(db, user, "fetch_url", host, True, allow_always=False) is None:
        raise perm.NeedsPermission(perm.request("fetch_url", host, agent=agent, context=card, locked=True))


def _run_weather(db, user, p, c, agent, ctx):
    from marsad.deskx import weather as w

    if (p.get("lat") in (None, "") or p.get("lon") in (None, "")) and p.get("place"):
        city = next((x for x in cities() if x["name"] == str(p["place"]).strip()), None)
        if city:
            p["lat"], p["lon"] = city["lat"], city["lon"]
    try:
        lat, lon = float(p.get("lat")), float(p.get("lon"))
    except (TypeError, ValueError):
        raise ToolError("اختر المكان والتاريخ في «عدّلها».") from None
    if not p.get("date"):
        raise ToolError("أكمل التاريخ في «عدّلها».")
    try:
        r = w.check(db, lat, lon, str(p["date"]), place=str(p.get("place") or ""))
    except w.WeatherError as e:
        raise ToolError(str(e)) from None
    if r.get("status") != "ok":
        return {"summary": r.get("message") or "تعذّر جلب الطقس.", "details": {"weather": r}, "evidence": None}
    ev = _ev(f"من خطة التحقق: {r['verdict']}", "\n".join(r.get("lines") or []) + f"\nالمصدر: {r['source_name']}",
             kind="check", data={"weather": r, "source": r["source_name"], "terms": r["terms"]})
    return {"summary": f"{r['verdict']} (المصدر: {r['source_name']})", "details": {"weather": r}, "evidence": ev}


def _run_reverse_image(db, user, p, c, agent, ctx):
    from marsad.labs import reverse

    url = (p.get("image_url") or "").strip() or next((u for u in _claim_urls(c) if re.search(r"\.(jpe?g|png|webp|gif)(\?|$)", u, re.I)), "")
    found = reverse.links(url) if url else []
    if not found:
        return {"summary": "لا صورة لها رابط عام في الشائعة: افتح محركًا وارفع الصورة بنفسك.", "open": "/media-lab",
                "details": {"engines": [{"name": e["name"], "url": e["upload"], "howto": e["howto"]} for e in reverse.ENGINES]}, "evidence": None}
    return {"summary": "روابط البحث العكسي جاهزة: افتح كلًّا منها وقارن أقدم ظهور. لم يُرسل البرنامج الصورة إلى أي محرك.",
            "details": {"links": found, "image_url": url}, "evidence": None}


def _run_seen_before(db, user, p, c, agent, ctx):
    from marsad.labs import seen
    from marsad.models.labs import MediaFile

    rows: list[dict]
    if p.get("media_id"):
        try:
            m = db.get(MediaFile, int(p["media_id"]))
        except (TypeError, ValueError):
            m = None
        from marsad.api.labs import can_see

        if m is None or m.kind == "keyframe" or not can_see(db, m, user):  # مادة تحقيق لا يعمل عليه: كأنها غير موجودة (r3 #4)
            raise ToolError("الملف غير موجود في المختبر")
        rows = seen.for_media(db, m, exclude_claim=c.id)
    else:
        rows = [r for r in seen.text_seen_before(db, c.text, limit=4) if r["claim_id"] != c.id]
    from marsad.claims import sensitivity

    hide = sensitivity.travel_filter_ids(db, user, [r.get("claim_id") for r in rows])  # «القفل السريع» (r3 #3)
    rows = [r for r in rows if r.get("claim_id") not in hide]
    summary = ("ظهر من قبل: " + "؛ ".join(r.get("banner", "") for r in rows[:2])) if rows else "لم يمرّ على المكتب من قبل (بالنص أو البصمة)."
    ev = _ev("من خطة التحقق: ظهر من قبل في المكتب", "\n".join(f"- شائعة #{r['claim_id']} ({r.get('verdict') or 'دون حكم'})" for r in rows)) if rows else None
    return {"summary": summary, "details": {"rows": rows}, "evidence": ev}


def _manual(key: str, extra: str = "") -> dict:
    t = TOOLS[key]
    return {"summary": f"افتح «{t['name']}» واعمل بها بنفسك، ثم أرفق النتيجة من الأداة نفسها.{extra}", "open": t.get("page") or "",
            "details": {}, "evidence": None}


def _run_shadow_time(db, user, p, c, agent, ctx):
    return _manual("shadow_time")


def _run_media_lab(db, user, p, c, agent, ctx):
    return _manual("media_lab")


def _run_ask_human(db, user, p, c, agent, ctx):
    who = str(p.get("who") or "").strip()
    return {"summary": (f"اسأل {who} " if who else "اسأل مصدرًا بشريًا ") + "بنفسك، ثم سجّل ما قاله دليلًا في البطاقة («أضف دليلًا»).",
            "open": "", "details": {"who": who}, "evidence": None}
