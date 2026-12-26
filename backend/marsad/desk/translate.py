"""ترجمة المصادر الأجنبية بالمساعد الذكي (مهمة «translate» في بوابة المحركات).

- اللغة تُكتشف محليًا من الحروف والكلمات الشائعة (ثم يؤكدها المحرك).
- محرك واحد: تُحفظ ترجمته مع المادة مباشرة (والصحفي يعدّلها إن شاء).
- عدة محركات بترجمات مختلفة: تُعرض كلها جنبًا إلى جنب، ويختار الصحفي (أو يعدّل) ما يُحفظ.
- المساعد متوقف أو غير مُعدّ: رسالة واضحة بما يفعله المستخدم.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.db import utcnow
from marsad.models.desk import Translation
from marsad.models.engines import EngineBatch

MAX_CHARS = 12000
LANGS = {"ar": "العربية", "en": "الإنجليزية", "fr": "الفرنسية", "es": "الإسبانية", "de": "الألمانية", "it": "الإيطالية",
         "tr": "التركية", "he": "العبرية", "fa": "الفارسية", "ur": "الأردية", "ru": "الروسية", "zh": "الصينية",
         "pt": "البرتغالية", "nl": "الهولندية", "ja": "اليابانية", "ko": "الكورية", "uk": "الأوكرانية"}
TARGETS = {"ar": "العربية", "en": "الإنجليزية", "fr": "الفرنسية"}

_STOP = {
    "en": {"the", "and", "of", "to", "is", "in", "that", "for", "with", "was", "on", "are", "this", "by", "have"},
    "fr": {"le", "la", "les", "des", "et", "est", "une", "dans", "pour", "que", "du", "sur", "pas", "au", "qui"},
    "es": {"el", "los", "las", "y", "que", "del", "una", "por", "con", "para", "es", "se", "al", "como", "su"},
    "de": {"der", "die", "das", "und", "ist", "nicht", "mit", "ein", "eine", "auf", "für", "den", "von", "zu", "sich"},
    "it": {"il", "di", "che", "e", "della", "per", "un", "una", "sono", "con", "non", "gli", "nel", "del", "alla"},
    "tr": {"ve", "bir", "bu", "için", "ile", "da", "de", "olarak", "çok", "daha", "gibi", "ama", "olan", "en", "mi"},
    "pt": {"o", "os", "da", "do", "e", "que", "uma", "para", "com", "não", "em", "dos", "das", "por", "mais"},
    "nl": {"de", "het", "een", "en", "van", "is", "dat", "op", "te", "zijn", "niet", "voor", "met", "ook", "maar"},
}
_PERSIAN = set("پچژگکی")


def detect(text: str) -> str:
    """رمز لغة النص (أو "" إن لم تتضح)."""
    t = (text or "")[:6000]
    counts = {"arabic": 0, "hebrew": 0, "cyr": 0, "cjk": 0, "kana": 0, "hangul": 0, "latin": 0}
    persian = 0
    for ch in t:
        o = ord(ch)
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0xFB50 <= o <= 0xFEFF:
            counts["arabic"] += 1
            if ch in _PERSIAN:
                persian += 1
        elif 0x0590 <= o <= 0x05FF:
            counts["hebrew"] += 1
        elif 0x0400 <= o <= 0x04FF:
            counts["cyr"] += 1
        elif 0x3040 <= o <= 0x30FF:
            counts["kana"] += 1
        elif 0x4E00 <= o <= 0x9FFF:
            counts["cjk"] += 1
        elif 0xAC00 <= o <= 0xD7AF:
            counts["hangul"] += 1
        elif ch.isalpha() and o < 0x0250:
            counts["latin"] += 1
    script = max(counts, key=counts.get)
    if counts[script] == 0:
        return ""
    if script == "arabic":
        return "fa" if persian >= max(3, counts["arabic"] * 0.02) else "ar"
    if script == "cyr":
        return "uk" if re.search(r"[іїєґ]", t.lower()) else "ru"
    simple = {"hebrew": "he", "cjk": "zh", "kana": "ja", "hangul": "ko"}
    if script in simple:
        return "ja" if script == "cjk" and counts["kana"] else simple[script]
    words = re.findall(r"[^\W\d_]+", t.lower())
    if re.search(r"[ğış]", t.lower()):
        return "tr"
    scores = {lang: sum(1 for w in words if w in sw) for lang, sw in _STOP.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "en"


def lang_ar(code: str) -> str:
    return LANGS.get(code or "", code or "غير معروفة")


def source_text(db: Session, kind: str, tid: int) -> tuple[str, str] | None:
    """(النص الأصلي، عنوان قصير) للمادة أو الدليل."""
    if kind == "item":
        from marsad.models.monitoring import Item

        it = db.get(Item, tid)
        if it is None:
            return None
        title, body = (it.title or "").strip(), (it.text or "").strip()
        if title and body.startswith(title):
            title = ""  # النص المحفوظ يبدأ بالعنوان أصلًا
        return "\n\n".join(x for x in [title, body] if x), it.title or ""
    if kind == "evidence":
        from marsad.models.claims import Evidence
        from marsad.models.monitoring import Item

        e = db.get(Evidence, tid)
        if e is None:
            return None
        parts = [e.title or "", e.note or "", str((e.data or {}).get("text") or "")]
        if e.item_id:
            it = db.get(Item, e.item_id)
            if it is not None:
                parts += [it.title or "", it.text or ""]
        return "\n\n".join(p for p in parts if p.strip()), e.title or ""
    return None


def latest(db: Session, kind: str, tid: int) -> Translation | None:
    return db.scalar(select(Translation).where(Translation.kind == kind, Translation.target_id == tid).order_by(Translation.id.desc()).limit(1))


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def candidates(b: EngineBatch) -> list[dict]:
    out = [{"run_id": r.id, "engine": r.engine_name, "text": r.output["translation"], "source_lang": r.output.get("source_lang", ""),
            "notes": r.output.get("notes", ""), "glossary": (r.meta or {}).get("glossary") or []}
           for r in b.runs if r.status == "ok" and r.task == "translate" and r.output]
    for m in b.merges:
        if m.status == "ok" and m.output and (m.output.get("final") or {}).get("translation"):
            f = m.output["final"]
            out.append({"run_id": m.engine_run_id, "engine": f"اقتراح الدمج ({m.merge_engine_name})", "text": f["translation"],
                        "source_lang": f.get("source_lang", ""), "notes": f.get("notes", ""), "merge": True})
    return out


def errors(b: EngineBatch) -> list[str]:
    return [f"{r.engine_name}: {r.error}" for r in b.runs if r.status != "ok" and r.task == "translate" and r.error]


def resolve(db: Session, t: Translation) -> None:
    """ترجمة تنتظر المحرك: حين ينتهي، تُحفظ إن كانت واحدة (أو متطابقة)، أو تنتظر اختيار الصحفي إن اختلفت."""
    if t.status != "pending" or not t.batch_id:
        return
    b = db.get(EngineBatch, t.batch_id)
    if b is None:
        t.status, t.error = "failed", "ضاع طلب الترجمة. جرّب مرة أخرى."
        return
    if b.status != "done":
        return
    cands = [c for c in candidates(b) if not c.get("merge")]
    if not cands:
        errs = errors(b)
        t.status = "failed"
        t.error = "لم يُرجع المساعد ترجمة." + (f" السبب: {errs[0]}" if errs else " جرّب مرة أخرى بعد قليل.")
        return
    distinct = {_norm(c["text"]) for c in cands}
    lang = next((c["source_lang"] for c in cands if c["source_lang"]), "")
    if lang:
        t.source_lang = lang[:10]
    if len(distinct) == 1:
        t.translated, t.engine, t.status = cands[0]["text"], "، ".join(c["engine"] for c in cands)[:200], "ready"
    else:
        t.status = "choose"  # المحركات مختلفة: القرار للصحفي
    t.updated_at = utcnow()


def view(db: Session, t: Translation | None) -> dict | None:
    if t is None:
        return None
    out = {"id": t.id, "status": t.status, "source_lang": t.source_lang, "source_lang_ar": lang_ar(t.source_lang),
           "target_lang": t.target_lang, "target_lang_ar": lang_ar(t.target_lang), "original": t.original,
           "translated": t.translated, "engine": t.engine, "error": t.error, "truncated": t.truncated,
           "chosen": t.chosen_by is not None, "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat(),
           "candidates": [], "failed_engines": []}
    if t.batch_id and t.status != "pending":
        b = db.get(EngineBatch, t.batch_id)
        if b is not None:
            if t.status == "choose":
                out["candidates"] = candidates(b)
            # عدة محركات وتعذّر بعضها: يعرف الصحفي أن ما يراه ليس من كل المحركات
            out["failed_engines"] = [{"engine": r.engine_name, "error": r.error or ""}
                                     for r in b.runs if r.status != "ok" and r.task == "translate"]
            out.update(glossary_view(b, t))
    return out


def glossary_view(b: EngineBatch, t: Translation) -> dict:
    """ما لم يُحترم من قاموس المصطلحات في الترجمة المعروضة (للعرض فقط؛ لا يُصحَّح شيء وحده).
    الترجمة التي عدّلها الصحفي تُفحص من جديد على مدخلات القاموس المحفوظة مع الطلب."""
    from marsad.desk.glossary import check, violations_text

    entries = list((b.input or {}).get("glossary") or [])
    used = [e for e in entries if e.get("kind") != "style"]
    if t.status == "ready" and t.translated:
        v = check(entries, t.original, t.translated)
    else:
        v = []
    return {"glossary": v, "glossary_text": violations_text(len(v)), "glossary_used": len(used)}
