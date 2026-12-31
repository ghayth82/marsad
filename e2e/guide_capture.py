"""Screenshots for the training guides: one marked, cropped JPEG for every lesson step whose screen changes.

For each lesson (guides/plan.json order) the script opens the lesson's starting screen, then walks its numbered
steps: it finds the visible control whose text matches the step's «label», frames it in red with a red circle
showing the step number, crops around it, saves a JPEG, and presses the control so the next step starts from
the screen it leads to. Text fields are filled with sample text instead of pressed. Controls that delete,
reset, sign out or quit are never pressed. Nothing is invented: a step whose control is not on the screen gets
no picture and is listed in the manifest as missing.

    MARSAD_E2E_URL=http://127.0.0.1:8000 MARSAD_GUIDE_OUT=/tmp/gshots python e2e/guide_capture.py [lesson-key-prefix ...]

Run against a fresh server (empty database). Writes <out>/<unit>-<lesson>-<step>.jpg and <out>/capture.json.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "frontend" / "src" / "manual"
PLAN = ROOT / "guides" / "plan.json"
BASE = os.environ.get("MARSAD_E2E_URL", "http://127.0.0.1:8000")
OUT = Path(os.environ.get("MARSAD_GUIDE_OUT", "/tmp/gshots"))
H = {"X-Marsad": "1"}
VIEW = {"width": 1280, "height": 800}
PASS = "guide-pass-12345"
ADMIN = {"email": "ghayth@guide.invalid", "password": PASS, "full_name": "غيث"}
# Other roles are Ghayth too, named by role: sample data never shows invented people.
ROLES = {"editor": ("editor", "غيث — محرّر"), "journalist": ("researcher", "غيث — صحفي"),
         "teacher": ("teacher", "غيث — مدرّس"), "student": ("trainee", "غيث — طالب")}
NEVER_PRESS = re.compile(r"احذف|حذف|امسح|أزل|خروج|تسجيل الخروج|أعد التعيين|إعادة تعيين|استبدل|أوقف الحساب|أوقف البرنامج|"
                         r"أغلق البرنامج|قفل سريع|اقفل|أبطل|ألغِ الدعوة|أفرغ|إيقاف|delete|reset|logout|quit", re.I)
SAMPLE_TEXT = "غيث"


def lesson_text(file: str, title: str) -> str:
    text = (MANUAL / f"{file}.md").read_text(encoding="utf-8")
    m = re.search(rf"(?ms)^### {re.escape(title)}\n(.*?)(?=^### |\Z)", text)
    return m.group(1) if m else ""


def steps_of(body: str) -> list[dict]:
    """Numbered steps (sub-lines folded in) with the «labels» each mentions, in order."""
    out = []
    for line in body.splitlines():
        m = re.match(r"^(\d+[أب]?)\. (.*)", line)
        if m:
            out.append({"n": m.group(1), "text": m.group(2)})
        elif out and line.startswith("   ") and line.strip():
            out[-1]["text"] += " " + line.strip()
    for s in out:
        chains = []
        for m in re.finditer(r"«([^«»]{1,70})»", s["text"]):
            before = s["text"][max(0, m.start() - 28):m.start()]
            # only controls the step asks you to use, not messages it quotes («يظهر «…»»)
            if not ACTION.search(before) and not (m.start() == 0 or before.rstrip().endswith(":")):
                continue
            parts = [p.strip() for p in re.split(r"\s*[←›]\s*", m.group(1)) if len(p.strip()) >= 2]
            if parts:
                chains.append(parts)
        s["chains"] = chains
    return out


ACTION = re.compile(r"(اضغط|افتح|اختر|فعّل|فعل|انقر|اكتب في|اكتب|املأ|ضع علامة|ضع|أدخل|الصق في|حدّد|حدد|انتقل إلى|اذهب إلى|"
                    r"اسحب|ارفع|أطفئ|شغّل|غيّر|عدّل|أضف|حمّل|نزّل|صدّر|اطبع|أرسل|ابحث في|ارجع إلى|في|ثم)\s*[^«»]{0,14}$")


def settle(page) -> None:
    for t in ("جارٍ التحميل", "يُحمَّل…"):
        try:
            expect(page.get_by_text(t, exact=False)).to_have_count(0, timeout=8000)
        except AssertionError:
            pass
    page.wait_for_timeout(350)


def visible(loc, limit: int = 6):
    try:
        n = loc.count()
    except Exception:  # noqa: BLE001
        return None
    for i in range(min(n, limit)):
        el = loc.nth(i)
        try:
            if el.is_visible():
                return el
        except Exception:  # noqa: BLE001
            continue
    return None


def find(page, label: str):
    """The visible control for a label: inside the page content first (not the top bar), then anywhere."""
    for scope in (page.locator("div.main").first, page):
        try:
            if scope is not page and not scope.count():
                continue
        except Exception:  # noqa: BLE001
            continue
        el = _find_in(page, scope, label)
        if el is not None:
            return el
    return None


def _find_in(page, root, label: str):
    """Exact role name, then label, then prefix, then the element's own text node."""
    esc = re.escape(label)
    page_ = page
    page = root
    tries = [
        page.get_by_role("button", name=label, exact=True), page.get_by_role("link", name=label, exact=True),
        page.get_by_role("tab", name=label, exact=True), page.get_by_role("menuitem", name=label, exact=True),
        page.get_by_role("checkbox", name=label, exact=True), page.get_by_role("radio", name=label, exact=True),
        page.get_by_label(label, exact=True),
        page.get_by_role("button", name=re.compile("^" + esc)), page.get_by_role("link", name=re.compile("^" + esc)),
        page.get_by_role("tab", name=re.compile("^" + esc)),
        page.locator("summary", has_text=label),
        page.get_by_text(label, exact=True),
    ]
    for loc in tries:
        el = visible(loc)
        if el is not None:
            return el
    # folded sections: open the <details> that holds the label, then look again
    folded = page.locator("details:not([open])", has_text=label)
    try:
        if folded.count():
            s = folded.first.locator("summary").first
            if s.is_visible():
                s.click(timeout=2000)
                page_.wait_for_timeout(250)
                for loc in tries:
                    el = visible(loc)
                    if el is not None:
                        return el
    except Exception:  # noqa: BLE001
        pass
    return None


MARK_JS = """([el, n]) => {
  const r = el.getBoundingClientRect();
  const box = document.createElement('div');
  box.className = 'guide-mark';
  Object.assign(box.style, {position:'fixed', left:(r.left-5)+'px', top:(r.top-5)+'px', width:(r.width+10)+'px',
    height:(r.height+10)+'px', border:'3px solid #d6262f', borderRadius:'8px', zIndex:2147483646, pointerEvents:'none'});
  const dot = document.createElement('div');
  dot.className = 'guide-mark';
  dot.textContent = n;
  const x = Math.min(window.innerWidth - 34, Math.max(6, r.right - 4));
  const y = Math.max(6, r.top - 26);
  Object.assign(dot.style, {position:'fixed', left:x+'px', top:y+'px', width:'28px', height:'28px', borderRadius:'50%',
    background:'#d6262f', color:'#fff', font:'700 15px/28px sans-serif', textAlign:'center', zIndex:2147483647,
    pointerEvents:'none', boxShadow:'0 1px 3px rgba(0,0,0,.35)'});
  document.body.append(box, dot);
  return [r.left, r.top, r.width, r.height];
}"""


def shoot(page, el, n: str, path: Path) -> None:
    el.scroll_into_view_if_needed(timeout=3000)
    page.wait_for_timeout(120)
    x, y, w, h = page.evaluate(MARK_JS, [el.element_handle(), n])
    # crop around the control: at least 760×420, centred on it, inside the viewport
    # wide enough to read whole lines: the working area's width when the control fits in it
    main = page.evaluate("() => { const m = document.querySelector('div.main'); if (!m) return null; const r = m.getBoundingClientRect(); return [r.left, r.right]; }")
    cw = max(980, min(VIEW["width"], w + 360))
    if main and main[1] - main[0] >= w + 40:
        cw = max(cw, min(VIEW["width"], main[1] - main[0]))
    ch = max(480, min(VIEW["height"], h + 280))
    cx, cy = x + w / 2, y + h / 2
    left = min(max(0, cx - cw / 2), VIEW["width"] - cw)
    if main and main[1] - main[0] >= w + 40 and cw >= main[1] - main[0]:
        left = max(0, min(main[0], VIEW["width"] - cw))
    top = min(max(0, cy - ch / 2), VIEW["height"] - ch)
    page.screenshot(path=str(path), type="jpeg", quality=74, clip={"x": left, "y": top, "width": cw, "height": ch})
    page.evaluate("() => document.querySelectorAll('.guide-mark').forEach(e => e.remove())")


def shoot_plain(page, path: Path) -> None:
    """The whole working area, unmarked: for a step that has no control to press but whose screen just changed."""
    page.wait_for_timeout(150)
    box = page.evaluate("() => { const m = document.querySelector('div.main') || document.body; const r = m.getBoundingClientRect();"
                        " return [Math.max(0, r.left), Math.max(0, r.top), Math.min(innerWidth, r.right), Math.min(innerHeight, r.bottom)]; }")
    x0, y0, x1, y1 = box
    if x1 - x0 < 300 or y1 - y0 < 200:
        x0, y0, x1, y1 = 0, 0, VIEW["width"], VIEW["height"]
    page.screenshot(path=str(path), type="jpeg", quality=74, clip={"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0})


def act(page, el, step_text: str) -> str:
    """Press the control, or fill it if it is a text field. Returns what was done."""
    tag = el.evaluate("e => e.tagName.toLowerCase()")
    kind = (el.get_attribute("type") or "").lower()
    if tag in ("textarea",) or (tag == "input" and kind in ("", "text", "search", "email", "url", "number", "tel")):
        quotes = re.findall(r"«([^«»]{3,200})»", step_text)
        sample = next((q for q in quotes[1:] if len(q) > 10), SAMPLE_TEXT)
        if kind == "number":
            sample = "10"
        elif kind == "email":
            sample = "ghayth.colleague@guide.invalid"
        elif kind == "url":
            sample = "https://news.example/feed"
        el.fill(sample)
        return "filled"
    if tag == "select":
        return "select"
    name = (el.inner_text(timeout=1000) or el.get_attribute("aria-label") or "").strip()
    if NEVER_PRESS.search(name):
        return "not-pressed"
    try:
        with page.expect_popup(timeout=800) as pop:
            el.click(timeout=3000)
        pop.value.close()
    except Exception:  # noqa: BLE001 — no popup is the usual case
        pass
    if not page.url.startswith(BASE):
        page.go_back()
    settle(page)
    return "pressed"


def setup(browser):
    """Fresh server: Ghayth as admin, the sample workspace, Ghayth's other role accounts, and objects lessons open."""
    admin = browser.new_context(viewport=VIEW, locale="ar")
    r = admin.request
    if r.get(f"{BASE}/api/setup").json().get("needs_setup"):
        assert r.post(f"{BASE}/api/setup", data=ADMIN, headers=H).ok
    else:
        assert r.post(f"{BASE}/api/auth/login", data={"email": ADMIN["email"], "password": PASS}, headers=H).ok
    r.patch(f"{BASE}/api/me/preferences", data={"tour_done": True}, headers=H)
    r.post(f"{BASE}/api/newsroom/sample", data={}, headers=H)
    ctxs = {"admin": admin}
    for key, (role, name) in ROLES.items():
        resp = r.post(f"{BASE}/api/admin/users", data={"email": f"ghayth.{key}@guide.invalid", "full_name": name,
                                                       "roles": [{"key": role}]}, headers=H)
        c = browser.new_context(viewport=VIEW, locale="ar")
        if resp.ok:
            c.request.post(f"{BASE}/api/invite/accept", data={"token": resp.json()["invite_token"], "password": PASS}, headers=H)
        else:
            c.request.post(f"{BASE}/api/auth/login", data={"email": f"ghayth.{key}@guide.invalid", "password": PASS}, headers=H)
        c.request.patch(f"{BASE}/api/me/preferences", data={"tour_done": True}, headers=H)
        ctxs[key] = c
    objs: dict[str, int] = {}
    t = ctxs["teacher"].request
    cls = t.post(f"{BASE}/api/classroom/classes", data={"name": "صف غيث للتحقق"}, headers=H)
    if cls.ok:
        objs["class"] = cls.json()["id"]
        ctxs["student"].request.post(f"{BASE}/api/classroom/join", data={"code": cls.json()["join_code"]}, headers=H)
        ex = [e["id"] for e in t.get(f"{BASE}/api/classroom/exercises").json() if e.get("published")][:2]
        a = t.post(f"{BASE}/api/classroom/classes/{objs['class']}/assignments",
                   data={"title": "واجب غيث الأول", "exercise_ids": ex}, headers=H)
        if a.ok:
            objs["assignment"] = a.json()["id"]
            t.post(f"{BASE}/api/classroom/assignments/{objs['assignment']}/publish", data={"confirm_past": True}, headers=H)
    case = r.post(f"{BASE}/api/cases", data={"title": "تحقيق غيث التجريبي", "summary": "تحقيق للتدريب"}, headers=H)
    if case.ok:
        objs["case"] = case.json().get("id")
    claims = r.get(f"{BASE}/api/claims?limit=50").json()
    items = claims.get("items", claims) if isinstance(claims, dict) else claims
    for c in items:
        objs.setdefault(f"claim_{c.get('status')}", c["id"])
    if items:
        objs["claim"] = items[0]["id"]
    return ctxs, objs


def start_path(title: str, file: str, paths: dict, objs: dict) -> str:
    from manual_shots import SECTION_PATH  # same lesson → screen map as the help screenshots

    p = paths.get(title, SECTION_PATH.get(file, "/"))
    p = p.replace("{claim}", str(objs.get("claim_proposed") or objs.get("claim", 1)))
    if p == "/training/classes" and "(للمدرّس)" in title and objs.get("class"):
        p = f"/training/classes/{objs['class']}"
    if title.startswith(("حل الواجب", "التصحيح")) and objs.get("assignment"):
        p = f"/training/assignments/{objs['assignment']}"
    if file == "s5" and objs.get("case") and not title.startswith(("تحقيقاتي", "جهات الاتصال", "طلبات", "الأشخاص", "بناء القصة")):
        p = f"/cases/{objs['case']}"
    return p


def who(title: str) -> str:
    if "(للطالب)" in title or title.startswith("حل الواجب"):
        return "student"
    if "(للمدرّس)" in title:
        return "teacher"
    return "admin"


def main(argv: list[str]) -> int:
    sys.path.insert(0, str(Path(__file__).parent))
    from manual_shots import unit_paths

    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    paths = unit_paths()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctxs, objs = setup(browser)
        pages = {k: c.new_page() for k, c in ctxs.items()}
        for ui, unit in enumerate(plan["units"] if isinstance(plan, dict) else plan, 1):
            for li, les in enumerate(unit["lessons"], 1):
                key = f"{ui:02d}-{li:02d}"
                if argv and not any(key.startswith(a) for a in argv):
                    continue
                page = pages[who(les["title"])]
                ctx = ctxs[who(les["title"])]
                # every lesson starts from default preferences (a theme chosen in one lesson must not leak into the next)
                ctx.request.delete(f"{BASE}/api/me/preferences", headers=H)
                ctx.request.patch(f"{BASE}/api/me/preferences", data={"tour_done": True}, headers=H)
                rec = {"key": key, "unit": unit["unit"], "lesson": les["title"], "file": les["file"], "steps": []}
                start = start_path(les["title"], les["file"], paths, objs)
                try:
                    page.goto(BASE + start)
                    settle(page)
                except Exception as e:  # noqa: BLE001
                    rec["error"] = str(e)[:200]
                start_img = OUT / f"{key}-start.jpg"
                try:
                    shoot_plain(page, start_img)
                except Exception:  # noqa: BLE001
                    start_img = None
                changed = False  # the previous step pressed something, so this step shows a new screen
                for st in steps_of(lesson_text(les["file"], les["title"])):
                    srec = {"n": st["n"], "image": None, "controls": []}
                    try:
                        for chain in st["chains"]:
                            els = []
                            for part in chain:
                                el = find(page, part)
                                if el is None:
                                    break
                                els.append((part, el))
                                if part != chain[-1]:  # menu path: open each level on the way
                                    srec["controls"].append(part)
                                    act(page, el, st["text"])
                            if len(els) != len(chain) or not els:
                                continue
                            part, el = els[-1]
                            img = f"{key}-{st['n']}.jpg"
                            shoot(page, el, st["n"], OUT / img)
                            srec["image"], srec["label"] = img, part
                            srec["controls"].append(part)
                            srec["action"] = act(page, el, st["text"])
                            break
                        if not srec["image"] and changed:
                            img = f"{key}-{st['n']}.jpg"
                            shoot_plain(page, OUT / img)
                            srec["image"], srec["plain"] = img, True
                    except Exception as e:  # noqa: BLE001 — one step never stops the guide
                        srec["error"] = str(e)[:200]
                    changed = srec.get("action") == "pressed"
                    rec["steps"].append(srec)
                # the start screen stands in for a lesson without pictures, unless the lesson has no screen of its own
                own_screen = start not in ("", "/") or "الرئيسية" in les["title"]
                if own_screen and rec["steps"] and not any(s["image"] for s in rec["steps"]) and start_img and start_img.exists():
                    first = rec["steps"][0]
                    first["image"] = f"{key}-{first['n']}.jpg"
                    first["plain"] = True
                    start_img.replace(OUT / first["image"])
                elif start_img and start_img.exists():
                    start_img.unlink()
                got = sum(1 for s in rec["steps"] if s["image"])
                print(f"{key} {les['title'][:40]}: {got}/{len(rec['steps'])}", flush=True)
                manifest.append(rec)
        browser.close()
    prev = OUT / "capture.json"
    old = json.loads(prev.read_text(encoding="utf-8")) if prev.exists() and argv else []
    keys = {r["key"] for r in manifest}
    out = sorted([r for r in old if r["key"] not in keys] + manifest, key=lambda r: r["key"])
    prev.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    shots = sum(1 for r in out for s in r["steps"] if s["image"])
    total = sum(len(r["steps"]) for r in out)
    print(f"{len(out)} lessons, {shots}/{total} steps with a picture")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
