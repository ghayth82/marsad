"""قائمة الأسعار العامة للنماذج (سعر المدخل والمخرج لكل مليون رمز، وحد السياق والمخرج).

المصدر: models.dev (رخصة MIT). يحمل البرنامج نسخة مضمّنة (model_catalog.json.gz، يبنيها
scripts/update_model_catalog.py مع رقم نسخة المصدر وتاريخها)، فيعمل دون إنترنت.
زر «حدّث قائمة الأسعار» في الإدارة وحده يجلب نسخة أحدث من جهاز المستخدم، ولا اتصال خفي أبدًا.

فكرة القائمة مأخوذة من opencode (MIT): packages/core/src/models-dev.ts، وأعيدت كتابتها هنا.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy.orm import Session

BUNDLED = Path(__file__).with_name("model_catalog.json.gz")
STORE_KEY = "engines.model_catalog"     # النسخة التي جلبها المدير (تحل محل المضمّنة)
URL_KEY = "engines.model_catalog_url"
DEFAULT_URL = "https://models.dev/api.json"
MAX_BYTES = 20 * 1024 * 1024
# مزوّد البرنامج ← مزوّد models.dev
DIRECT = {"anthropic": "anthropic", "openai": "openai", "gemini": "google"}
COMPATIBLE = ("openrouter", "groq", "mistral", "deepseek", "togetherai")
HOSTS = {"anthropic": ["api.anthropic.com"], "openai": ["api.openai.com"],
         "google": ["generativelanguage.googleapis.com"], "openrouter": ["openrouter.ai"], "groq": ["api.groq.com"],
         "mistral": ["api.mistral.ai"], "deepseek": ["api.deepseek.com"],
         "togetherai": ["api.together.xyz", "api.together.ai"]}
SUPPORTED = tuple(HOSTS)


class CatalogError(Exception):
    pass


@lru_cache(maxsize=1)
def bundled() -> dict:
    try:
        return json.loads(gzip.decompress(BUNDLED.read_bytes()))
    except (OSError, ValueError):
        return {"format": 1, "source": {"name": "models.dev", "date": ""}, "providers": {}}


def current(db: Session | None) -> dict:
    """النسخة التي جلبها المدير إن وُجدت، وإلا المضمّنة."""
    if db is not None:
        from marsad.rbac.service import get_setting

        got = get_setting(db, STORE_KEY, None)
        if isinstance(got, dict) and got.get("providers"):
            return got
    return bundled()


def source_date(data: dict) -> str:
    s = data.get("source") or {}
    return str(s.get("fetched_at") or s.get("date") or "")[:10]


def catalog_providers(provider: str, base_url: str = "") -> list[str]:
    """أي قوائم المزوّدين تنطبق على هذا المحرك. المتوافق مع OpenAI يُعرف من عنوانه."""
    if provider in DIRECT:
        return [DIRECT[provider]]
    if provider == "openai_compatible":
        host = (urlparse(base_url).hostname or "").lower()
        hit = [p for p, hs in HOSTS.items() if any(host == h or host.endswith("." + h) for h in hs)]
        return hit
    return []  # المحلي والوهمي: مجانيان


def _norm(mid: str) -> str:
    return mid.strip().lower().removeprefix("models/")


def lookup(db: Session | None, provider: str, model: str, base_url: str = "") -> dict | None:
    """سطر النموذج من القائمة: {provider, id, name, in, out, context, output, date, ...} أو None."""
    if not model:
        return None
    data = current(db)
    want = _norm(model)
    for pid in catalog_providers(provider, base_url):
        models = ((data.get("providers") or {}).get(pid) or {}).get("models") or {}
        row = models.get(model) or next((v for k, v in models.items() if _norm(k) == want), None)
        if row is None and "/" not in want:  # «gpt-x» عند مزوّد يكتبه «openai/gpt-x»
            row = next((v for k, v in models.items() if _norm(k).split("/")[-1] == want), None)
        if row is not None:
            return {**row, "provider": pid, "id": model, "date": source_date(data)}
    return None


def info(db: Session | None) -> dict:
    data = current(db)
    from marsad.rbac.service import get_setting

    stored = db is not None and isinstance(get_setting(db, STORE_KEY, None), dict)
    return {"source": data.get("source") or {}, "date": source_date(data), "fetched": bool(stored),
            "providers": {p: len((v or {}).get("models") or {}) for p, v in (data.get("providers") or {}).items()},
            "models": sum(len((v or {}).get("models") or {}) for v in (data.get("providers") or {}).values()),
            "url": get_setting(db, URL_KEY, DEFAULT_URL) if db is not None else DEFAULT_URL,
            "default_url": DEFAULT_URL}


# ---------- التحويل من صيغة models.dev على الإنترنت (api.json) ----------

def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else None


def _text_only(m: dict) -> bool:
    out = ((m.get("modalities") or {}).get("output")) or ["text"]
    return all(str(x).split("/")[0] == "text" for x in out)


NOT_CHAT = ("embed", "tts", "whisper", "dall-e", "moderation", "image", "audio", "realtime", "transcribe", "imagen",
            "veo", "live", "search-api")


def _row(mid: str, m: dict) -> dict | None:
    if not isinstance(m, dict) or any(x in mid.lower() for x in NOT_CHAT) or not _text_only(m):
        return None
    cost = m.get("cost") or {}
    text = cost.get("text") if isinstance(cost.get("text"), dict) else None
    pin = _num((text.get("input") or {}).get("price")) if text else _num(cost.get("input"))
    pout = _num((text.get("output") or {}).get("price")) if text else _num(cost.get("output"))
    limit = m.get("limit") or {}
    ctx, outl = _num(limit.get("context")), _num(limit.get("output"))
    if pin is None and pout is None and ctx is None:
        return None
    row = {"name": str(m.get("name") or mid)[:160], "in": pin, "out": pout,
           "context": int(ctx) if ctx else None, "output": int(outl) if outl else None,
           "input_kinds": sorted({str(x).split("/")[0] for x in ((m.get("modalities") or {}).get("input") or ["text"])})}
    for k in ("knowledge", "release_date"):
        if m.get(k):
            row[k] = str(m[k])[:20]
    if m.get("status") in ("deprecated", "beta", "alpha"):
        row["status"] = m["status"]
    return row


def convert(raw: dict) -> dict:
    """api.json (صيغة models.dev: {مزوّد: {name, models: {id: {...cost, limit}}}}) أو نسختنا نفسها ← نسختنا.
    يرفع CatalogError إن لم يكن فيها شيء صالح."""
    if not isinstance(raw, dict):
        raise CatalogError("الملف ليس قائمة أسعار")
    out: dict = {}
    if raw.get("format") == 1 and isinstance(raw.get("providers"), dict):
        src = raw["providers"]
        source = dict(raw.get("source") or {})
    else:
        src = raw
        source = {"name": "models.dev", "license": "MIT"}
    for pid in SUPPORTED:
        p = src.get(pid)
        if not isinstance(p, dict) or not isinstance(p.get("models"), dict):
            continue
        models = {}
        for mid, m in p["models"].items():
            row = _row(str(mid), m) if "in" not in (m or {}) else m  # نسختنا جاهزة
            if row:
                models[str(mid)[:200]] = row
        if models:
            out[pid] = {"name": str(p.get("name") or pid), "hosts": HOSTS[pid], "models": models}
    if not out:
        raise CatalogError("القائمة لا تحوي أيًّا من المزوّدين الذين يعمل معهم البرنامج")
    return {"format": 1, "source": source, "providers": out}


def refresh(db: Session, actor, url: str | None = None, fetch=None) -> dict:
    """يجلب القائمة من الإنترنت بطلب المدير، يتحقق منها، ويحفظها مع تاريخها. الفشل يبقي القائمة الحالية."""
    import httpx

    from marsad.audit import record
    from marsad.db import utcnow
    from marsad.rbac.service import get_setting

    url = (url or get_setting(db, URL_KEY, DEFAULT_URL) or DEFAULT_URL).strip()
    if not url.startswith("https://"):
        raise CatalogError("عنوان قائمة الأسعار يجب أن يبدأ بـ https://")
    keep = f"بقيت القائمة الحالية (بتاريخ {source_date(current(db)) or 'غير معروف'})."
    try:
        if fetch is not None:
            raw = fetch(url)
        else:
            # طبقة الجلب الآمنة (r3 #7): كل عنوان في سلسلة التحويل يُفحص (لا عناوين داخلية ولا خدمات الجهاز)،
            # والحجم يُقطع عند الحد دون تحميل الباقي. لا نرسل أي بيانات تعرّف بالجهاز أو المؤسسة.
            from marsad.monitor import fetch as safe

            try:
                r = safe.get(url, check_robots=False, max_bytes=MAX_BYTES)
            except safe.FetchError as e:
                if e.code == "too_large":
                    raise CatalogError(f"الملف أكبر من المتوقع، فلم نعتمده. {keep}") from None
                if e.status and e.status >= 400:
                    raise CatalogError(f"ردّ الموقع بخطأ ({e.status}). {keep}") from None
                if e.code == "blocked_address":
                    raise CatalogError(f"عنوان قائمة الأسعار يشير إلى عنوان داخلي أو محجوب، فلم يُفتح. {keep}") from None
                raise CatalogError(f"تعذّر الوصول إلى قائمة الأسعار من هذا الجهاز (لا إنترنت أو منعه الوكيل). {keep}") from None
            raw = json.loads(r.content)
    except CatalogError:
        raise
    except (httpx.HTTPError, OSError) as e:
        raise CatalogError(f"تعذّر الوصول إلى قائمة الأسعار من هذا الجهاز (لا إنترنت أو منعه الوكيل). {keep}") from e
    except ValueError as e:
        raise CatalogError(f"الملف الذي وصل ليس قائمة أسعار صالحة. {keep}") from e
    try:
        data = convert(raw)
    except CatalogError as e:
        raise CatalogError(f"{e}. {keep}") from None
    n = sum(len(p["models"]) for p in data["providers"].values())
    if n < 5:
        raise CatalogError(f"القائمة شبه فارغة ({n} نماذج)، فلم نعتمدها. {keep}")
    data["source"] = {**data["source"], "url": url, "fetched_at": utcnow().date().isoformat()}
    _store(db, data)
    record(db, actor, "engines.catalog_refresh", "catalog", "models", None, {"url": url, "models": n})
    return info(db)


def _store(db: Session, value) -> None:
    """تُحفظ القائمة دون نسخها كاملة في سجل العمليات (set_setting يسجّل القيمة قبل وبعد)."""
    from sqlalchemy.orm.attributes import flag_modified

    from marsad.models import SystemSetting

    row = db.get(SystemSetting, STORE_KEY)
    if row is None:
        db.add(SystemSetting(key=STORE_KEY, value=value))
        db.flush()
    else:
        row.value = value
        flag_modified(row, "value")


def set_url(db: Session, actor, url: str) -> dict:
    from marsad.rbac.service import set_setting

    url = (url or "").strip() or DEFAULT_URL
    if not url.startswith("https://"):
        raise CatalogError("عنوان قائمة الأسعار يجب أن يبدأ بـ https://")
    set_setting(db, URL_KEY, url, actor)
    return info(db)


def reset(db: Session, actor) -> dict:
    """العودة إلى القائمة المضمّنة مع البرنامج."""
    from marsad.audit import record

    _store(db, None)
    record(db, actor, "engines.catalog_reset", "catalog", "models", None, None)
    return info(db)
