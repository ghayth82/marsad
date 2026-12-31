"""كشف الحملات المنسّقة و«عودة شائعة».

الحملة المنسّقة (مؤشر لا حكم): نص متقارب جدًا نشرته حسابات أو جهات مختلفة (3 فأكثر افتراضيًا) خلال نافذة قصيرة
(6 ساعات افتراضيًا). الطريقة:
1. النص يُوحَّد (الهمزات والتشكيل والسوابق) ويُقطَّع إلى «قطع» من ثلاث كلمات متتالية.
2. لكل مادة بصمة MinHash من 64 رقمًا؛ تقدير تشابه مادتين = نسبة الأرقام المتساوية في بصمتيهما (يقارب Jaccard للقطع).
3. البصمات تُوزَّع على 16 «دلوًا» (LSH: 4 أرقام لكل دلو)، فلا تُقارن إلا المواد التي تشترك في دلو واحد على الأقل.
   هكذا يكفي مرور واحد على 100 ألف مادة بدل مقارنة كل مادتين.
4. الأزواج المتشابهة (≥ الحد) ضمن النافذة تُربط، والمجموعات المترابطة تُقسَّم بالنافذة الزمنية، ويُبقى ما فيه حسابات كافية.

عودة شائعة: شائعة جديدة (أو نص مُدخل) يشبه شائعة اعتُمد حكمها قبل أكثر من 30 يومًا → شريط في البطاقة وتنبيه.
"""

from __future__ import annotations

import re
import zlib
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from marsad.core.arabic import ACCOUNT, count_ar
from marsad.db import utcnow
from marsad.models.campaigns import Campaign
from marsad.models.claims import Claim, Verdict
from marsad.models.engines import Notification
from marsad.models.monitoring import Item, Outlet, Source
from marsad.text import canon_word, normalize_ar, strip_prefix

SETTINGS_KEY = "campaigns.settings"
DEFAULTS = {"window_hours": 6, "min_accounts": 3, "similarity": 0.6, "lookback_hours": 48}
LIMITS = {"window_hours": (1, 72), "min_accounts": (2, 50), "similarity": (0.3, 0.95), "lookback_hours": (6, 24 * 14)}
NOTE = "مؤشر على نشر منسّق محتمل، لا حكم: افحص الحسابات وتاريخها وأصل النص قبل أي استنتاج. القرار لك."

PERMS = 64
BANDS, ROWS = 16, 4
_P = (1 << 31) - 1
_rng = np.random.default_rng(20261208)  # بذرة ثابتة: البصمة نفسها في كل تشغيل
_A = _rng.integers(1, _P, PERMS, dtype=np.int64)
_B = _rng.integers(0, _P, PERMS, dtype=np.int64)
MIN_WORDS = 6  # أقصر من هذا لا يُعدّ نسخًا لافتًا («عاجل» و«شاهد الفيديو» تتكرر طبيعيًا)
TEXT_CHARS = 1500
BUCKET_MAX = 400  # دلو أكبر من هذا لا يُقارن كل زوج فيه، بل كل مادة بممثلين عن المجموعات (حملة ضخمة أو نص نمطي)
BIG_REPS = 60  # أقصى عدد من الممثلين يُقارن بهم في الدلو الكبير: المقارنات ≤ 60 × عدد المواد


# ---------- الإعدادات ----------

def settings(db: Session) -> dict:
    from marsad.rbac.service import get_setting

    raw = get_setting(db, SETTINGS_KEY, None) or {}
    return clamp({**DEFAULTS, **(raw if isinstance(raw, dict) else {})})


def clamp(s: dict) -> dict:
    out = {}
    for k, d in DEFAULTS.items():
        lo, hi = LIMITS[k]
        try:
            v = float(s.get(k, d))
        except (TypeError, ValueError):
            v = d
        if v != v:  # NaN
            v = d
        v = min(max(v, lo), hi)
        out[k] = round(v, 2) if isinstance(d, float) else int(v)
    return out


# ---------- «شبه نسخ»: إعادة صياغة خفيفة ----------
# حملة تغيّر كلمتين أو تكتب بالعامية لا تبلغ حد تشابه القطع الثلاثية؛ فتُقارن هنا مفرداتها المهمة بعد توحيدها.
NEAR_MIN = 0.6  # نسبة الكلمات المشتركة إلى مفردات النص الأقصر
NEAR_MIN_WORDS = 6
NEAR_DF_MAX = 60  # كلمة في أكثر من هذا العدد من المواد عامة لا تُستعمل للمقارنة
_STOP = {normalize_ar(w) for w in """في من على الى إلى عن مع ان أن إن قد لا لم لن ما هذا هذه ذلك التي الذي الذين هو هي هم كان كانت
كل بعد قبل عند حتى او أو ثم بل لكن يا اي أي و ف عاجل شاهد انشر انشروا شارك شاركوا قبل حذفه ينحذف الخبر خبر""".split()}
# كلمات عامية ← فصيحة (تقريب): «الجاي» = «القادم»، «بدها» = «تريد»…
_DIALECT = {normalize_ar(a): normalize_ar(b) for a, b in (
    ("الجاي", "القادم"), ("الجايه", "القادمه"), ("جاي", "قادم"), ("بدها", "تريد"), ("بده", "يريد"), ("هسا", "الان"), ("هلق", "الان"),
    ("هيك", "هكذا"), ("كتير", "كثير"), ("منيح", "جيد"), ("زي", "مثل"), ("مش", "ليس"), ("ترفع", "رفع"),
    ("زياده", "رفع"), ("قررت", "تقرر"), ("قرار", "تقرر"), ("اسعار", "سعر"), ("سعر", "سعر"), ("المحافظات", "محافظ"),
    ("محافظات", "محافظ"))}


def near_words(text: str) -> set[str]:
    out = set()
    for w in words(text):
        w = _DIALECT.get(w) or canon_word(w)  # القاموس المشترك (marsad/lexicon/dialect.json) وعائلات الكلمات
        if len(w) < 3 or w in _STOP or w.isdigit():
            continue
        for suf in ("ات", "ون", "ين", "ها", "هم", "ه", "ي"):
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                w = w[: -len(suf)]
                break
        out.add(_DIALECT.get(w, w))
    return out


SEMANTIC_MAX = 600  # أحدث المواد التي تُقارن بالمعنى في كل فحص (النموذج المحلي على الجهاز، فلا نثقل الفحص الدوري)


def semantic_pairs(db, posts: list[Post]) -> list[tuple[int, int]]:
    """أزواج متقاربة بالمعنى (مؤشرات في posts) من «المطابقة بالمعنى» إن فعّلها المدير؛ فارغة إن كانت مطفأة أو غير جاهزة.
    تلتقط الفكرة نفسها بصياغة مختلفة كليًا، وتمر بشروط «شبه النسخ» نفسها (حسابات مختلفة، داخل النافذة)."""
    if db is None or len(posts) < 2:
        return []
    from marsad import semantic

    idx = [i for i in range(len(posts)) if len(near_words(posts[i].text)) >= NEAR_MIN_WORDS][-SEMANTIC_MAX:]
    if len(idx) < 2:
        return []
    try:
        pairs = semantic.near_duplicate_pairs(db, [posts[i].text for i in idx])
    except Exception:  # noqa: BLE001 — الطبقة اختيارية: الحملات تعمل بالنسخ وشبه النسخ وحدهما
        return []
    return [(idx[a], idx[b]) for a, b, _ in pairs]


def near_groups(posts: list[Post], window: timedelta, extra: list[tuple[int, int]] | None = None) -> list[list[int]]:
    """مكوّنات المواد المتقاربة في المفردات (بمؤشرات في posts)، من كل المواد: يُلحق بها شبه النسخ بمجموعات النسخ أو يكوّن مجموعة.
    extra: أزواج متقاربة بالمعنى (semantic_pairs) تُضم بالشروط نفسها."""
    ws = {i: near_words(posts[i].text) for i in range(len(posts))}
    idx = [i for i in ws if len(ws[i]) >= NEAR_MIN_WORDS]
    inv: dict[str, list[int]] = defaultdict(list)
    for i in idx:
        for w in ws[i]:
            inv[w].append(i)
    pairs: dict[tuple[int, int], int] = defaultdict(int)
    for w, lst in inv.items():
        if len(lst) > NEAR_DF_MAX or len(lst) < 2:
            continue
        for x in range(len(lst)):
            for y in range(x + 1, len(lst)):
                pairs[(lst[x], lst[y])] += 1
    dsu = _DSU(len(posts))
    for (a, b), shared in pairs.items():
        if shared < 3 or posts[a].account == posts[b].account or abs(posts[a].when - posts[b].when) > window:
            continue
        if shared / min(len(ws[a]), len(ws[b])) >= NEAR_MIN:
            dsu.union(a, b)
    ok = set(idx)
    for a, b in extra or []:
        if a in ok and b in ok and posts[a].account != posts[b].account and abs(posts[a].when - posts[b].when) <= window:
            dsu.union(a, b)
    groups: dict[int, list[int]] = defaultdict(list)
    for i in idx:
        groups[dsu.find(i)].append(i)
    return [g for g in groups.values() if len(g) > 1]


# ---------- البصمة ----------

def words(text: str) -> list[str]:
    return [strip_prefix(w) for w in normalize_ar(text or "")[: TEXT_CHARS * 2].split()][:400]


def shingles(text: str) -> set[int]:
    w = words(text)
    if len(w) < MIN_WORDS:
        return set()
    k = 3 if len(w) >= 9 else 2
    return {zlib.crc32(" ".join(w[i:i + k]).encode()) & 0x7FFFFFFF for i in range(len(w) - k + 1)}


def minhash(sh: set[int]) -> np.ndarray:
    h = np.fromiter(sh, dtype=np.int64, count=len(sh))
    return ((np.outer(h, _A) + _B) % _P).min(axis=0).astype(np.int64)


def estimate(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.count_nonzero(a == b)) / PERMS


def jaccard(a: str, b: str) -> float:
    sa, sb = shingles(a), shingles(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


# ---------- الكشف ----------

@dataclass
class Post:
    id: int
    account: str
    outlet: str
    kind: str
    title: str
    url: str
    when: datetime
    text: str
    images: tuple[str, ...] = ()  # بصمة إدراكية (phash) أو مفتاح الصورة لكل صورة في المنشور


# محارف مخفية أو حروف فارسية وسط نص عربي: حيلة معروفة للتهرّب من كشف النسخ، فهي بذاتها مؤشر تنسيق
_HIDDEN = re.compile("[\u00ad\u061c\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
_FA = re.compile("[\u06a9\u06cc\u06be\u06c1\u06c0\u06d5\u06f0-\u06f9]")
_AR = re.compile("[\u0621-\u064a]")


def hidden_chars(text: str) -> bool:
    """نص فيه محارف لا تُرى، أو حروف فارسية/أردية مدسوسة في نص عربي (لا نص فارسي كامل)."""
    t = text or ""
    if _HIDDEN.search(t):
        return True
    fa = len(_FA.findall(t))
    return 0 < fa and len(_AR.findall(t)) > fa * 4


def _when(published: datetime | None, captured: datetime) -> datetime:
    """وقت النشر المعلن إن كان معقولًا (لا بعد رصدنا ولا قبله بأسبوع)، وإلا وقت الرصد."""
    if published is None:
        return captured
    p = published if published.tzinfo else published.replace(tzinfo=captured.tzinfo)
    c = captured if captured.tzinfo else captured.replace(tzinfo=p.tzinfo)
    return p if c - timedelta(days=7) <= p <= c + timedelta(minutes=10) else c


def load_posts(db: Session, since: datetime, limit: int = 150_000) -> list[Post]:
    outlets = dict(db.execute(select(Outlet.id, Outlet.name)).all())
    sources = {sid: (kind, meta or {}) for sid, kind, meta in db.execute(select(Source.id, Source.kind, Source.meta)).all()}
    rows = db.execute(select(Item.id, Item.outlet_id, Item.source_id, Item.author, Item.title, Item.text, Item.url,
                             Item.published_at, Item.captured_at, Item.media)
                      .where(Item.captured_at >= since).order_by(Item.captured_at.desc()).limit(limit)).all()
    out = []
    for iid, oid, sid, author, title, text, url, pub, cap, media in rows:
        kind, meta = sources.get(sid, ("", {}))
        outlet = outlets.get(oid, "")
        handle = (meta.get("handle") or "").strip().lstrip("@")
        account = (author or "").strip() or (f"@{handle}" if handle else outlet) or f"جهة {oid}"
        body = text or ""
        t = title or ""
        full = body if t and normalize_ar(t)[:40] in normalize_ar(body[:400]) else f"{t}\n{body}"
        out.append(Post(iid, account[:300], outlet, kind, t, url, _when(pub, cap), full[:TEXT_CHARS], _image_keys(media)))
    return out


def _image_keys(media) -> tuple[str, ...]:
    """البصمة الإدراكية إن حُسبت للصورة، وإلا اسم ملفها دون الاستعلام (النسخة نفسها على المنصة نفسها)."""
    out = []
    for m in media or []:
        if not isinstance(m, dict) or (m.get("type") or "image") != "image":
            continue
        if m.get("phash"):
            out.append(str(m["phash"])[:16])
        elif m.get("url"):
            tail = str(m["url"]).split("?")[0].rstrip("/").rsplit("/", 1)[-1]
            if len(tail) >= 12:
                out.append("u:" + tail[:120])
    return tuple(out[:4])


class _DSU:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def detect(posts: list[Post], window_hours: float = 6, min_accounts: int = 3, similarity: float = 0.6, db=None) -> list[dict]:
    """المجموعات المرشّحة، الأكبر حسابات أولًا. لا تكتب في القاعدة؛ db اختيارية لطبقة «المطابقة بالمعنى» وحدها
    (دونها تبقى الدالة صافية: النسخ وشبه النسخ الحرفي)."""
    window = timedelta(hours=window_hours)
    posts = sorted(posts, key=lambda p: (p.when, p.id))
    # الجمل النمطية المكررة في منشورات عن أحداث مختلفة (توقيع، «تابعونا») لا تجعلها «شبه نسخ» (analysis/boiler.py)
    from dataclasses import replace

    from marsad.analysis import boiler

    bp = boiler.common([(p.title, p.text) for p in posts]) if len(posts) <= 20000 else frozenset()
    if bp:
        posts = [replace(p, text=boiler.strip(p.text, bp)) for p in posts]
    keep: list[int] = []
    sigs: list[np.ndarray] = []
    for i, p in enumerate(posts):
        sh = shingles(p.text)
        if sh:
            keep.append(i)
            sigs.append(minhash(sh))
    if not keep:
        return image_groups(posts, window, min_accounts)
    S = np.vstack(sigs)
    buckets: dict[tuple, list[int]] = defaultdict(list)
    for j in range(len(keep)):
        row = S[j]
        for b in range(BANDS):
            buckets[(b, row[b * ROWS:(b + 1) * ROWS].tobytes())].append(j)
    dsu = _DSU(len(keep))
    checked: set[tuple[int, int]] = set()
    for members in buckets.values():
        if len(members) < 2:
            continue
        if len(members) > BUCKET_MAX:
            # حملة بمئات الحسابات بالنص نفسه: كل مادة تُقارن بممثلي المجموعات القريبة زمنيًا فقط (لا كل زوج)،
            # والنص النمطي (توقيع موقع) لا يبلغ حد التشابه مع ممثله فلا يُربط
            reps: list[int] = []
            for a in members:
                pa = posts[keep[a]]
                reps = [r for r in reps if pa.when - posts[keep[r]].when <= window][-BIG_REPS:]
                for r in reversed(reps):
                    if estimate(S[a], S[r]) >= similarity:
                        dsu.union(a, r)
                        break
                else:
                    reps.append(a)
            continue
        # الأعضاء مرتبة زمنيًا (keep مرتب)، فنقارن كل مادة بما بعدها ضمن النافذة فقط
        for x, a in enumerate(members):
            pa = posts[keep[a]]
            for b in members[x + 1:]:
                pb = posts[keep[b]]
                if pb.when - pa.when > window:
                    break
                if (a, b) in checked or pa.account == pb.account:
                    continue
                checked.add((a, b))
                if estimate(S[a], S[b]) >= similarity:
                    dsu.union(a, b)
    groups: dict[int, list[int]] = defaultdict(list)
    for j in range(len(keep)):
        groups[dsu.find(j)].append(j)
    out = []
    for members in groups.values():
        if len(members) < min_accounts:
            continue
        members.sort(key=lambda j: (posts[keep[j]].when, posts[keep[j]].id))
        i = 0
        while i < len(members):
            start = posts[keep[members[i]]].when
            k = i
            while k + 1 < len(members) and posts[keep[members[k + 1]]].when - start <= window:
                k += 1
            part = members[i:k + 1]
            accounts = {posts[keep[j]].account for j in part}
            if len(accounts) >= min_accounts:
                out.append(_cluster([posts[keep[j]] for j in part], [S[j] for j in part]))
                i = k + 1
            else:
                i += 1
    # الطبقة الثانية: «شبه نسخ» (حسابات متقاربة): إعادة صياغة بكلمتين أو بالعامية. تُلحق بمجموعة النسخ القريبة،
    # أو تكوّن مجموعة وحدها إن بلغت حساباتها الحد
    pos = {p.id: i for i, p in enumerate(posts)}
    owner = {pos[i]: k for k, c in enumerate(out) for i in c["item_ids"] if i in pos}
    for g in near_groups(posts, window, semantic_pairs(db, posts)):
        anchors = {owner[i] for i in g if i in owner}
        rest = sorted((i for i in g if i not in owner), key=lambda i: (posts[i].when, posts[i].id))
        if not rest:
            continue
        if anchors:
            c = out[min(anchors)]
            base = near_words(c["text"])
            for i in rest:
                p = posts[i]
                if p.when - c["first_at"] > window * 2:
                    continue
                nw = near_words(p.text)
                c["items"].append({"id": p.id, "account": p.account, "outlet": p.outlet, "kind": p.kind, "title": p.title[:200], "url": p.url,
                                   "time": p.when.isoformat(), "similarity": round(len(base & nw) / max(1, min(len(base), len(nw))), 2),
                                   "near": True})
                c["item_ids"].append(p.id)
                if p.account not in c["accounts"]:
                    c["accounts"].append(p.account)
                c["last_at"] = max(c["last_at"], p.when)
                c["near_accounts"] = sorted({*c.get("near_accounts", []), p.account})
            c["items"] = sorted(c["items"], key=lambda x: (x["time"], x["id"]))[:200]
            continue
        ps = [posts[i] for i in rest]
        if len({p.account for p in ps}) < min_accounts or ps[-1].when - ps[0].when > window * 2:
            continue
        base = near_words(ps[0].text)
        c = _cluster(ps, [minhash(shingles(p.text) or {0}) for p in ps])
        for it, p in zip(c["items"], ps):  # التشابه هنا نسبة المفردات المشتركة، لا بصمة القطع
            nw = near_words(p.text)
            it["similarity"], it["near"] = round(len(base & nw) / max(1, min(len(base), len(nw))), 2), True
        c["similarity"] = min(x["similarity"] for x in c["items"][1:]) if len(c["items"]) > 1 else 1.0
        c["tier"], c["near_accounts"] = "near", list(c["accounts"])
        out.append(c)
    out += image_groups(posts, window, min_accounts)
    return sorted((_mark_hidden(c) for c in out), key=lambda c: (-len(c["accounts"]), c["first_at"]))


SLOW_HOURS = 72


def detect_slow(posts: list[Post], window_hours: float, min_accounts: int, similarity: float) -> list[dict]:
    """«النشر المتقطّع»: النص نفسه من حسابات مختلفة موزّعًا على يوم إلى ثلاثة أيام (كل بضع ساعات)، فلا يقع في النافذة القصيرة.
    يُبقى ما امتدّ أطول من النافذة القصيرة فقط (الباقي تلتقطه الطبقة الأولى)."""
    out = []
    for c in detect(posts, SLOW_HOURS, min_accounts, similarity):
        if c.get("tier") != "copy":
            continue
        if (c["last_at"] - c["first_at"]) > timedelta(hours=window_hours):
            c["tier"] = "slow"
            out.append(c)
    return out


TIER_AR = {"copy": "نص منسوخ", "near": "حسابات متقاربة (شبه نسخ)", "slow": "نشر متقطّع على أيام (نص منسوخ)",
           "image": "الصورة نفسها دون نص", "link": "الرابط نفسه من حسابات مختلفة"}
HIDDEN_NOTE = "في بعض المنشورات حروف مخفية أو فارسية مدسوسة، وهي حيلة معروفة للتهرّب من كشف النسخ"


def _cluster(ps: list[Post], sg: list[np.ndarray]) -> dict:
    first = ps[0]
    sims = [round(estimate(sg[0], s), 2) for s in sg]
    accounts: list[str] = []
    for p in ps:
        if p.account not in accounts:
            accounts.append(p.account)
    return {"first_item_id": first.id, "text": first.text.strip()[:1200], "first_account": first.account,
            "first_at": first.when, "last_at": ps[-1].when, "accounts": accounts, "similarity": min(sims[1:] or [1.0]),
            "items": [{"id": p.id, "account": p.account, "outlet": p.outlet, "kind": p.kind, "title": p.title[:200], "url": p.url,
                       "time": p.when.isoformat(), "similarity": s, **({"hidden": True} if hidden_chars(p.text) else {})}
                      for p, s in zip(ps, sims)][:200],
            "item_ids": [p.id for p in ps], "tier": "copy"}


def _mark_hidden(c: dict) -> dict:
    n = sum(1 for x in c["items"] if x.get("hidden"))
    if n:
        c["hidden"] = n
    return c


def _ham(a: str, b: str) -> int:
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except ValueError:
        return 99 if a != b else 0


def image_groups(posts: list[Post], window: timedelta, min_accounts: int, max_dist: int = 6) -> list[dict]:
    """منشورات بلا نص يُذكر (صورة فقط) تحمل الصورة نفسها (بصمة إدراكية متقاربة، أو المفتاح نفسه) من حسابات مختلفة."""
    idx = [i for i, p in enumerate(posts) if p.images and len(words(p.text)) < MIN_WORDS][:5000]
    if len(idx) < min_accounts:
        return []
    dsu = _DSU(len(posts))
    for x, a in enumerate(idx):
        for b in idx[x + 1:]:
            if posts[b].when - posts[a].when > window:
                break
            if posts[a].account == posts[b].account:
                continue
            if any((ha == hb) or (len(ha) == 16 and len(hb) == 16 and _ham(ha, hb) <= max_dist)
                   for ha in posts[a].images for hb in posts[b].images):
                dsu.union(a, b)
    groups: dict[int, list[int]] = defaultdict(list)
    for i in idx:
        groups[dsu.find(i)].append(i)
    out = []
    for g in groups.values():
        ps = [posts[i] for i in g]
        if len({p.account for p in ps}) >= min_accounts:
            c = _cluster(ps, [np.zeros(PERMS, dtype=np.int64) for _ in ps])
            c["tier"], c["similarity"] = "image", 1.0
            if not c["text"]:
                c["text"] = "(صورة دون نص) " + (ps[0].url or "")
            out.append(c)
    return out


def span_text(minutes: float, after_prep: bool = False) -> str:
    """«دقيقتان» / «ساعتان»؛ وبعد حرف جر («خلال ساعتين») after_prep=True."""
    if minutes < 60:
        return count_ar(max(1, round(minutes)), "minute", genitive=after_prep)
    return count_ar(round(minutes / 60), "hour", genitive=after_prep)


def scan(db: Session, now: datetime | None = None, notify: bool = True) -> dict:
    """يكشف المجموعات في آخر ساعات الرصد ويحفظها (يحدّث القائمة إن عادت المجموعة نفسها بمواد أكثر)."""
    now = now or utcnow()
    s = settings(db)
    since = now - timedelta(hours=s["lookback_hours"])
    posts = load_posts(db, min(since, now - timedelta(hours=SLOW_HOURS)))
    recent = [p for p in posts if p.when >= since] if s["lookback_hours"] < SLOW_HOURS else posts
    found = detect(recent, s["window_hours"], s["min_accounts"], s["similarity"], db=db)
    taken = {i for f in found for i in f["item_ids"]}
    found += [f for f in detect_slow(posts, s["window_hours"], s["min_accounts"], s["similarity"])
              if not taken & set(f["item_ids"])]
    from marsad.reach.coord import detect_links  # الرابط الخارجي نفسه بعد فك الروابط المختصرة (r1 N7)

    taken = {i for f in found for i in f["item_ids"]}
    found += [f for f in detect_links(recent, s["window_hours"], s["min_accounts"]) if not taken & set(f["item_ids"])]
    existing = list(db.scalars(select(Campaign).where(Campaign.detected_at >= since - timedelta(days=7))))
    by_item: dict[int, Campaign] = {}
    for c in existing:
        for i in c.item_ids or []:
            by_item[int(i)] = c
    made, updated = 0, 0
    for f in found:
        old = next((by_item[i] for i in f["item_ids"] if i in by_item), None)
        if old is not None:
            ids = set(old.item_ids or [])
            if set(f["item_ids"]) <= ids:
                continue
            merged = {x["id"]: x for x in (old.items or [])}
            merged.update({x["id"]: x for x in f["items"]})
            items = sorted(merged.values(), key=lambda x: (x["time"], x["id"]))[:200]
            accounts = list(dict.fromkeys([*(old.accounts or []), *f["accounts"]]))
            old.items, old.item_ids, old.accounts = items, sorted(ids | set(f["item_ids"])), accounts
            old.size = len(old.item_ids)
            old.last_at = max(x for x in (old.last_at, f["last_at"]) if x is not None)
            old.updated_at = now
            for i in f["item_ids"]:
                by_item[i] = old
            updated += 1
            continue
        c = Campaign(first_item_id=f["first_item_id"], text=f["text"], item_ids=f["item_ids"], items=f["items"], accounts=f["accounts"],
                     first_account=f["first_account"], first_at=f["first_at"], last_at=f["last_at"], size=len(f["item_ids"]),
                     similarity=f["similarity"], params={**s, "tier": f.get("tier", "copy"), **({"hidden": f["hidden"]} if f.get("hidden") else {})},
                     detected_at=now, updated_at=now)
        db.add(c)
        db.flush()
        for i in f["item_ids"]:
            by_item[i] = c
        made += 1
        if notify:
            mins = (f["last_at"] - f["first_at"]).total_seconds() / 60
            what = {"near": "نصًا متقاربًا في مفرداته (شبه نسخ)", "image": "الصورة نفسها دون نص", "link": "الرابط نفسه",
                    "slow": "النص نفسه متقطّعًا على أيام"}.get(f.get("tier"), "نصًا متقاربًا")
            if f.get("hidden"):
                what += " (وفي بعضها حروف مخفية)"
            db.add(Notification(kind="campaign", text=f"حملة منسّقة محتملة: {count_ar(len(f['accounts']), ACCOUNT)} نشرت {what} "
                                                      f"خلال {span_text(mins, True)}: «{' '.join(f['text'].split())[:100]}». مؤشر لا حكم. /campaigns/{c.id}"))
    db.flush()
    return {"posts": len(recent), "clusters": len(found), "new": made, "updated": updated, "settings": s}


# ---------- عودة شائعة ----------

RETURN_DAYS = 30
RETURN_MIN = 0.36  # تشابه البصمة (claims.core.RETURN_ALERT: كل إعادة صياغة في المعايرة ≥ 0.385)
RETURN_JACCARD = 0.5


def judged_before(c: Claim, cutoff: datetime) -> Verdict | None:
    """الحكم المعتمد الحالي، إن كان أول اعتماد للشائعة قبل الحدّ."""
    approved = [v for v in c.verdicts if v.status == "approved" and v.approved_at is not None]
    if not approved:
        return None
    first = min(v.approved_at if v.approved_at.tzinfo else v.approved_at.replace(tzinfo=cutoff.tzinfo) for v in approved)
    return approved[-1] if first <= cutoff else None


def rumor_returns(db: Session, text: str, exclude: int | None = None, now: datetime | None = None, limit: int = 3,
                  min_age_days: int = RETURN_DAYS) -> list[dict]:
    from marsad.analysis.core import cosine, signature
    from marsad.claims.core import claim_sig

    now = now or utcnow()
    text = (text or "").strip()
    if len(normalize_ar(text)) < 10:
        return []
    cutoff = now - timedelta(days=min_age_days)
    sig = signature(text, "", canon=True)  # مثل بصمة الشائعة المسجّلة
    sh = shingles(text)
    ids = db.scalars(select(Verdict.claim_id).where(Verdict.status == "approved", Verdict.approved_at <= cutoff).distinct()).all()
    out = []
    for cid in ids:
        if cid == exclude:
            continue
        c = db.get(Claim, cid)
        if c is None or c.status == "archived":
            continue
        v = judged_before(c, cutoff)
        if v is None:
            continue
        score = cosine(sig, claim_sig(c))
        if sh:
            o = shingles(c.text)
            if o:
                score = max(score, len(sh & o) / len(sh | o) / RETURN_JACCARD * RETURN_MIN)
        n, cn = normalize_ar(text), c.norm or normalize_ar(c.text)
        if min(len(n), len(cn)) >= 15 and (n in cn or cn in n):
            score = max(score, 0.9)
        if score < RETURN_MIN:
            continue
        at = v.approved_at if v.approved_at.tzinfo else v.approved_at.replace(tzinfo=now.tzinfo)
        out.append({"claim_id": c.id, "text": c.text, "label": v.label, "evidence_grade": v.evidence_grade,
                    "explanation": v.explanation[:400], "approved_at": at.isoformat(), "age_days": (now - at).days,
                    "score": round(min(score, 1.0), 2), "link": f"/claims/{c.id}"})
    from marsad import estimates

    for x in out:
        e = estimates.text_similarity(x["score"], "words", text, x["text"])
        if e:
            e["why"].insert(1, f"حُكم فيها قبل {x['age_days']} يومًا: «{x['label']}».")
        x["estimate"] = e
    return sorted(out, key=lambda x: -x["score"])[:limit]


def check_claim(db: Session, c: Claim, now: datetime | None = None, notify: bool = True) -> list[dict]:
    """يفحص شائعة واحدة مرة واحدة: إن شابهت شائعة محكومة قديمة يُحفظ ذلك فيها ويصل تنبيه لمن يعنيه."""
    now = now or utcnow()
    meta = c.meta or {}
    hits = rumor_returns(db, c.text, exclude=c.id, now=now, limit=3)
    meta = {**meta, "return_checked": True}
    if hits:
        meta["rumor_return"] = [{k: h[k] for k in ("claim_id", "label", "approved_at", "score")} for h in hits]
        h = hits[0]
        if notify:
            db.add(Notification(kind="rumor.return", text=f"عادت شائعة حُكم عليها قبل {count_ar(h['age_days'], 'day')} ({h['label']}): "
                                                          f"«{' '.join(c.text.split())[:120]}» يشبه شائعة سابقة. افتح الجديد: /claims/{c.id}"))
    c.meta = meta
    return hits


def scan_returns(db: Session, now: datetime | None = None, hours: int = 48) -> int:
    """الشائعات الجديدة التي لم تُفحص بعد (كل شائعة مرة واحدة)."""
    now = now or utcnow()
    made = 0
    for c in db.scalars(select(Claim).where(Claim.created_at >= now - timedelta(hours=hours)).order_by(Claim.id)):
        if (c.meta or {}).get("return_checked"):
            continue
        made += bool(check_claim(db, c, now))
    db.flush()
    return made
