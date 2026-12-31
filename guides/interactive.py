"""Interactive guide: one self-contained page plus a folder of screenshots.

Training mode walks a lesson step by step with its screenshot. Test mode lists the tests with pass / fail / not applicable
and a note each, kept in the browser between visits, and exports the sheet as an .xlsx file built in the page itself.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

from PIL import Image

import build_guides as B
import whatis


def _md_inline(text: str) -> str:
    """**bold** to <b>, everything else escaped."""
    esc = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)


def _shot(src: Path, dst_dir: Path) -> str:
    dst = dst_dir / src.name
    if not dst.exists():
        im = Image.open(src).convert("RGB")
        im.thumbnail((1000, 1000))
        im.save(dst, "JPEG", quality=62, optimize=True, progressive=True)
    return f"shots/{src.name}"


PER_PACK = 80  # pictures per script file: few files to publish, few data URIs per file


def _pack(out: Path) -> dict:
    """Bundle the screenshots into shots/pack-N.js files (window.__shots(N, {name: dataURI})); returns name -> N."""
    import base64

    names = sorted(p.name for p in (out / "shots").glob("*.jpg"))
    where = {}
    for i in range(0, len(names), PER_PACK):
        n = i // PER_PACK
        chunk = {}
        for name in names[i:i + PER_PACK]:
            chunk[name] = "data:image/jpeg;base64," + base64.b64encode((out / "shots" / name).read_bytes()).decode()
            where[f"shots/{name}"] = n
        (out / "shots" / f"pack-{n}.js").write_text(f"window.__shots({n},{json.dumps(chunk)});\n", encoding="utf-8")
    for name in names:
        (out / "shots" / name).unlink()
    return where


def build(out: Path, shots: Path, cap: dict, extras: dict, rows: list[dict]) -> Path:
    if out.exists():
        shutil.rmtree(out)
    stage = out / ".stage"
    (stage / "shots").mkdir(parents=True)
    units: list[dict] = []
    seen_terms: set[str] = set()
    first_img: dict[str, str] = {}
    for ui, li, uname, les in B.lessons():
        if not units or units[-1]["n"] != ui:
            units.append({"n": ui, "name": uname, "lessons": []})
        data = B.parse_lesson(B.lesson_md(les["file"], les["title"]))
        ex = extras.get(les["title"], {})
        rec = cap.get((les["file"], les["title"]), {})
        step_img = {s["n"]: s for s in rec.get("steps", []) if s.get("image")}
        controls = {c for s in rec.get("steps", []) for c in s.get("controls", [])}
        steps = []
        for st in data["الخطوات"]:
            img, illus = None, False
            s = step_img.get(st["n"])
            if s and s.get("plain") and ex.get("illustrations"):
                s = None
            if s and (shots / s["image"]).exists():
                img = _shot(shots / s["image"], stage / "shots")
            elif ex.get("illustrations", {}).get(st["n"]):
                p = B.HERE / "illustrations" / ex["illustrations"][st["n"]]
                if p.exists():
                    img, illus = _shot(p, stage / "shots"), True
            text = B.boldify(st["text"], controls)
            subs = [B.boldify(re.sub(r"^- ", "", x), controls) for x in st["sub"]]
            steps.append({"n": st["n"], "html": _md_inline(text), "sub": [_md_inline(x) for x in subs], "img": img, "illus": illus})
            if img and les["title"] not in first_img:
                first_img[les["title"]] = img
        fields = {}
        for k in ("الهدف", "متى تستعمله", "ما تحتاجه", "ما ستراه", "نصائح وأخطاء شائعة", "تمرين عملي"):
            v = data.get(k) or (ex.get(k) if k in ("متى تستعمله", "نصائح وأخطاء شائعة") else "")
            if v:
                fields[k] = _md_inline(B.boldify(v, controls))
        pressed = [m for st in data["الخطوات"] for m in re.findall(r"\*\*([^*]+)\*\*", B.boldify(st["text"], controls))]
        card = whatis.card_lines(les["title"], les["file"], B.lesson_md(les["file"], les["title"]), list(controls) + pressed, seen_terms)
        units[-1]["lessons"].append({"id": f"{ui}.{li}", "title": les["title"], "fields": fields, "steps": steps,
                                     "whatis": [_md_inline(x) for x in card]})
    tests = [{"id": r["id"], "lesson": r["lesson"], "unit": r["unit"], "title": r["title"],
              "steps": [_md_inline(s) for s in r["steps"]], "expected": _md_inline(r["expected"]), "needs": r["needs"],
              "img": first_img.get(r["title"]), "key": r.get("key") or hashlib.sha1(r["title"].encode("utf-8")).hexdigest()[:12],
              "change": r.get("change", "")} for r in rows]
    made = None
    for mode, title in (("train", "دليل التدريب: مرصد التحقق"), ("test", "دليل الفحص: مرصد التحقق")):
        d = out / ("training" if mode == "train" else "testing")
        (d / "shots").mkdir(parents=True)
        need = {st["img"] for u in units for l in u["lessons"] for st in l["steps"] if st["img"]} if mode == "train" \
            else {t["img"] for t in tests if t.get("img")}
        for rel in need:
            shutil.copy(stage / rel, d / rel)
        first = next((t["img"] for t in tests if t.get("img")), None)
        if first:
            im = Image.open(d / first).convert("RGB")
            im.thumbnail((1200, 630))
            im.save(d / "thumb.jpg", "JPEG", quality=80)
        packs = _pack(d)
        data = {"version": B.version(), "mode": mode, "packs": packs,
                "units": units if mode == "train" else [], "tests": tests if mode == "test" else []}
        payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
        html = TEMPLATE.replace("/*DATA*/null", payload).replace("__TITLE__", title).replace("__SEARCH__", SEARCH[mode])
        (d / "index.html").write_text(html, encoding="utf-8")
        made = made or d / "index.html"
    shutil.rmtree(stage)
    return out


SEARCH = {
    "train": "دليل تدريب تفاعلي لبرنامج مرصد التحقق: قائمة دروس جانبية، وفي الوسط خطوة الدرس مع لقطة الشاشة المعلَّمة بإطار أحمر ورقم، وزرّا التالي والسابق. يعمل على الحاسوب والهاتف.",
    "test": "دليل فحص تفاعلي لبرنامج مرصد التحقق: اختبار لكل وظيفة بخطواته ونتيجته المتوقعة، وأزرار نجح وفشل ولا ينطبق، وملاحظات، وإرفاق صور أو ملفات لكل اختبار، وتصدير النتائج إلى Excel. يعمل على الحاسوب والهاتف.",
}


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="artifact-thumbnail" href="thumb.jpg">
<title>__TITLE__</title>
<meta name="claude:search" content="__SEARCH__">
<style>
:root{--bg:#EEF0F2;--sf:#FFFFFF;--sf2:#F6F7F8;--bd:#DDE1E5;--tx:#18202A;--mu:#5B6673;--nav:#18202A;--navtx:#B7C0CA;--navon:#26313D;
--ac:#0F766E;--acs:#E6F4F2;--act:#0B5A54;--ok:#146C2E;--oks:#E7F5EC;--bad:#B42318;--bads:#FDECEA;--na:#5B6673;--nas:#ECEEF1;--warn:#8A4B00;--warns:#FDF1E1}
@media (prefers-color-scheme:dark){:root{--bg:#0E1116;--sf:#161B22;--sf2:#1B212A;--bd:#2A313B;--tx:#E6E9ED;--mu:#9AA4B1;--nav:#0A0D11;--navtx:#8D96A2;--navon:#1F2630;
--ac:#2BB3A3;--acs:#0F2E2B;--act:#5FD4C7;--ok:#56D364;--oks:#12301A;--bad:#FF7B72;--bads:#3B1717;--na:#9AA4B1;--nas:#232A33;--warn:#F0B35A;--warns:#3A2A10}}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--tx);font-family:"Noto Sans Arabic","Segoe UI",Tahoma,sans-serif;font-size:16px;line-height:1.8}
button{font-family:inherit;font-size:15px;cursor:pointer}
button:focus-visible,a:focus-visible,textarea:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid var(--ac);outline-offset:2px}
.shell{display:flex;height:100vh}
nav{width:300px;flex:none;background:var(--nav);color:var(--navtx);display:flex;flex-direction:column;min-height:0}
nav header{padding:14px 16px;border-bottom:1px solid #2A313B}
nav h1{margin:0;font-size:17px;color:#fff;line-height:1.5}
nav .ver{font-size:13px}
.mode{display:flex;margin:12px 16px 4px;border:1px solid #3A4552;border-radius:10px;overflow:hidden}
.mode button{flex:1;height:38px;border:none;background:transparent;color:var(--navtx)}
.mode button[aria-pressed="true"]{background:var(--ac);color:#fff;font-weight:700}
.find{margin:8px 16px;height:38px;border-radius:9px;border:1px solid #3A4552;background:#0F141A;color:#E6E9ED;padding:0 10px;font-family:inherit;font-size:14px}
.list{overflow:auto;flex:1;padding:4px 8px 16px}
.unit{margin-top:10px}
.unit>div{padding:4px 8px;font-size:13px;color:#8D96A2;font-weight:700}
.list button{display:flex;gap:8px;width:100%;text-align:start;border:none;background:transparent;color:var(--navtx);padding:6px 8px;border-radius:8px;font-size:14px;line-height:1.6}
.list button:hover{background:var(--navon)}
.list button[aria-current="true"]{background:var(--navon);color:#fff}
.list .num{flex:none;min-width:34px;color:#8D96A2;font-variant-numeric:tabular-nums}
.list .st{flex:none;margin-inline-start:auto;font-size:12px;padding:0 6px;border-radius:6px}
.st.ok{background:var(--oks);color:var(--ok)}.st.bad{background:var(--bads);color:var(--bad)}.st.na{background:var(--nas);color:var(--na)}
main{flex:1;min-width:0;overflow:auto}
.wrap{max-width:900px;margin:0 auto;padding:20px}
.bar{display:none}
.crumb{color:var(--mu);font-size:14px}
h2{margin:2px 0 12px;font-size:23px;line-height:1.5}
.card{background:var(--sf);border:1px solid var(--bd);border-radius:12px;padding:14px 16px;margin-bottom:14px}
.card h3{margin:0 0 4px;font-size:15px;color:var(--act)}
.card p{margin:0}
.whatis{background:var(--acs)}.whatis p+p{margin-top:6px}
.step{display:flex;gap:12px;align-items:flex-start}
.badge{flex:none;width:34px;height:34px;border-radius:50%;background:#D7261E;color:#fff;font-weight:700;display:flex;align-items:center;justify-content:center}
.step .t{flex:1;min-width:0;font-size:17px}
.step ul{margin:6px 0 0;padding-inline-start:20px;font-size:15px}
figure{margin:14px 0 0}
figure img{width:100%;height:auto;border:1px solid var(--bd);border-radius:10px;background:#fff}
figcaption{font-size:13px;color:var(--mu);margin-top:4px}
.noimg{margin-top:12px;padding:12px;border:1px dashed var(--bd);border-radius:10px;color:var(--mu);font-size:14px}
.nav2{display:flex;gap:10px;align-items:center;justify-content:space-between;margin:14px 0}
.btn{height:42px;padding:0 18px;border-radius:10px;border:1px solid var(--bd);background:var(--sf);color:var(--tx)}
.btn.pri{background:var(--ac);border-color:var(--ac);color:#fff;font-weight:700}
.btn:disabled{opacity:.45;cursor:default}
.dots{display:flex;flex-wrap:wrap;gap:6px;justify-content:center}
.dots button{width:30px;height:30px;border-radius:50%;border:1px solid var(--bd);background:var(--sf2);color:var(--mu);font-size:13px;padding:0}
.dots button[aria-current="true"]{background:#D7261E;border-color:#D7261E;color:#fff}
.verdict{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.verdict button{height:44px;min-width:96px;border-radius:10px;border:2px solid var(--bd);background:var(--sf);color:var(--tx);font-weight:700}
.verdict .ok[aria-pressed="true"]{background:var(--oks);border-color:var(--ok);color:var(--ok)}
.verdict .bad[aria-pressed="true"]{background:var(--bads);border-color:var(--bad);color:var(--bad)}
.verdict .na[aria-pressed="true"]{background:var(--nas);border-color:var(--na);color:var(--na)}
textarea{width:100%;min-height:70px;border:1px solid var(--bd);border-radius:10px;background:var(--sf2);color:var(--tx);padding:8px 10px;font-family:inherit;font-size:15px;margin-top:10px}
ol.ts{margin:0;padding-inline-start:22px}
.need{background:var(--warns);color:var(--warn);border-radius:8px;padding:4px 10px;font-size:14px;display:inline-block;margin-top:8px}
.sum{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;font-size:14px}
.sum b{font-size:18px}
.track{height:8px;border-radius:4px;background:var(--nas);overflow:hidden;display:flex;margin:8px 0 2px}
.track i{display:block;height:100%}
.intro{color:var(--mu);font-size:15px}
.att{margin-top:12px;display:flex;flex-direction:column;gap:8px}
.files{display:flex;flex-wrap:wrap;gap:8px}
.file{position:relative;border:1px solid var(--bd);border-radius:10px;background:var(--sf2);padding:6px 10px;display:flex;align-items:center;max-width:100%}
.file img{display:block;width:120px;height:80px;object-fit:cover;border-radius:6px}
.file a{color:var(--act);word-break:break-all;font-size:14px}
.rm{position:absolute;top:-10px;inset-inline-end:-10px;width:28px;height:28px;border-radius:50%;border:1px solid var(--bd);background:var(--sf);color:var(--bad);padding:0;font-size:18px;line-height:1}
.add{display:inline-flex;align-items:center;width:max-content}
@media (max-width:820px){
 .shell{display:block;height:auto}
 nav{position:fixed;inset:0 0 0 auto;width:min(88vw,340px);z-index:5;transform:translateX(100%);transition:transform .2s}
 nav.open{transform:none;box-shadow:-8px 0 24px rgba(0,0,0,.35)}
 .bar{display:flex;position:sticky;top:0;z-index:4;align-items:center;gap:10px;background:var(--sf);border-bottom:1px solid var(--bd);padding:8px 14px}
 .bar .f{flex:1;min-width:0;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
 .wrap{padding:14px}
 h2{font-size:20px}
 .nav2 .btn{flex:1}
 .dots{display:none}
}
@media (prefers-reduced-motion:reduce){nav{transition:none}}
</style>
</head>
<body>
<div class="shell">
 <nav id="nav" aria-label="الدروس">
  <header><h1>__TITLE__</h1><div class="ver" id="ver"></div></header>
  <input class="find" id="find" type="search" placeholder="ابحث عن درس" aria-label="ابحث عن درس">
  <div class="list" id="list"></div>
 </nav>
 <main id="main">
  <div class="bar"><button class="btn" type="button" id="open">الدروس</button><span class="f" id="bar-t"></span></div>
  <div class="wrap" id="view"></div>
 </main>
</div>
<script>
const D = /*DATA*/null;
const KEY = "marsad-guide-" + D.mode + "-v3";
let store = {lesson: "1.1", step: 0, test: 0, results: {}};
try { Object.assign(store, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (e) {}
store.mode = D.mode;
function save() { try { localStorage.setItem(KEY, JSON.stringify(store)); } catch (e) {} }
/* Test results, by the test's stable key (taken from its text: a changed test gets a new key and starts again).
   Hosted page: each tester's results under reports/<their id>/results/<key>; only the owner reads everyone's.
   Offline copy (no account): this browser, attachments in IndexedDB, and one results file (.zip) to send. */
let DB = null, ASSETS = null, USER = null, ME = "", OWNER = false;
const OFFLINE = !(window.claude && window.claude.use);
const timers = {};
function persist(key) {
  save();
  if (!DB || !ME) return;
  clearTimeout(timers[key]);
  timers[key] = setTimeout(() => {
    const r = store.results[key] || {};
    DB.doc(`reports/${ME}/results/${key}`).set({s: r.s || "", note: r.note || "", at: r.at || "", files: r.files || [], title: r.title || ""})
      .then(() => DB.doc(`reports/${ME}`).set({at: new Date().toISOString()}))
      .catch(() => setSync("تعذّر الحفظ في الصفحة، وبقيت النتيجة في هذا المتصفح."));
  }, 600);
}
/* offline attachments */
let IDB = null;
function idb() {
  if (IDB) return IDB;
  IDB = new Promise((ok, no) => {
    try {
      const rq = indexedDB.open("marsad-test-files", 1);
      rq.onupgradeneeded = () => rq.result.createObjectStore("files", {keyPath: "id"});
      rq.onsuccess = () => ok(rq.result); rq.onerror = () => no(rq.error);
    } catch (e) { no(e); }
  });
  return IDB;
}
async function idbPut(rec) { const d = await idb(); return new Promise((ok, no) => { const tx = d.transaction("files", "readwrite"); tx.objectStore("files").put(rec); tx.oncomplete = ok; tx.onerror = () => no(tx.error); }); }
async function idbGet(id) { const d = await idb(); return new Promise((ok) => { const rq = d.transaction("files").objectStore("files").get(id); rq.onsuccess = () => ok(rq.result); rq.onerror = () => ok(null); }); }
async function idbDel(id) { const d = await idb(); return new Promise((ok) => { const tx = d.transaction("files", "readwrite"); tx.objectStore("files").delete(id); tx.oncomplete = ok; tx.onerror = ok; }); }
function setSync(t) { const el = document.getElementById("sync"); if (el) el.textContent = t; }
const lessons = D.units.flatMap(u => u.lessons.map(l => ({...l, unit: u.name, un: u.n})));
const byId = Object.fromEntries(lessons.map(l => [l.id, l]));
const ST = {ok: "نجح", bad: "فشل", na: "لا ينطبق"};
const $ = id => document.getElementById(id);
$("ver").textContent = "الإصدار " + D.version;

function esc(s) { return String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }

function renderList() {
  const q = $("find").value.trim();
  const L = $("list"); L.innerHTML = "";
  if (store.mode === "train") {
    for (const u of D.units) {
      const ls = u.lessons.filter(l => !q || l.title.includes(q));
      if (!ls.length) continue;
      const box = document.createElement("div"); box.className = "unit";
      box.innerHTML = `<div>الوحدة ${u.n}: ${esc(u.name)}</div>`;
      for (const l of ls) {
        const b = document.createElement("button"); b.type = "button";
        b.innerHTML = `<span class="num">${l.id}</span><span>${esc(l.title)}</span>`;
        if (l.id === store.lesson) b.setAttribute("aria-current", "true");
        b.onclick = () => { store.lesson = l.id; store.step = 0; save(); render(); closeNav(); };
        box.appendChild(b);
      }
      L.appendChild(box);
    }
  } else {
    let last = null, box = null;
    D.tests.forEach((t, i) => {
      if (q && !t.title.includes(q)) return;
      if (t.unit !== last) { box = document.createElement("div"); box.className = "unit"; box.innerHTML = `<div>${esc(t.unit)}</div>`; L.appendChild(box); last = t.unit; }
      const r = res(t);
      const b = document.createElement("button"); b.type = "button";
      b.innerHTML = `<span class="num">${t.id}</span><span>${esc(t.title)}</span>` + (r.s ? `<span class="st ${r.s}">${ST[r.s]}</span>` : "");
      if (i === store.test) b.setAttribute("aria-current", "true");
      b.onclick = () => { store.test = i; save(); render(); closeNav(); };
      box.appendChild(b);
    });
  }
  const cur = L.querySelector('[aria-current="true"]'); if (cur) cur.scrollIntoView({block: "nearest"});
}

const PACKS = {}, WAIT = {};
window.__shots = (n, map) => { PACKS[n] = map; (WAIT[n] || []).forEach(f => f()); delete WAIT[n]; };
function loadPack(n, done) {
  if (PACKS[n]) return done();
  if (WAIT[n]) { WAIT[n].push(done); return; }
  WAIT[n] = [done];
  const s = document.createElement("script"); s.src = `shots/pack-${n}.js`; document.body.appendChild(s);
}
function fillImgs() {
  document.querySelectorAll("img[data-src]").forEach(img => {
    const src = img.dataset.src, n = D.packs[src];
    if (n === undefined) return;
    loadPack(n, () => { img.src = PACKS[n][src.slice(6)] || ""; });
  });
}
function fig(src, illus) {
  if (!src) return "";
  return `<figure><img data-src="${src}" alt=""${illus ? "" : ' style="min-height:120px"'}>${illus ? "<figcaption>صورة توضيحية</figcaption>" : ""}</figure>`;
}

function renderTrain() {
  const l = byId[store.lesson] || lessons[0];
  const i = lessons.indexOf(l);
  const n = l.steps.length;
  if (store.step >= n) store.step = Math.max(0, n - 1);
  const s = l.steps[store.step];
  $("bar-t").textContent = `${l.id} ${l.title}`;
  let h = `<div class="crumb">الوحدة ${l.un}: ${esc(l.unit)}</div><h2>${l.id} ${esc(l.title)}</h2>`;
  if (store.step === 0) {
    if (l.whatis && l.whatis.length) h += `<div class="card whatis"><h3>ما هذا؟</h3>${l.whatis.map(x => `<p>${x}</p>`).join("")}</div>`;
    for (const k of ["الهدف", "متى تستعمله", "ما تحتاجه"]) if (l.fields[k]) h += `<div class="card"><h3>${k}</h3><p>${l.fields[k]}</p></div>`;
  }
  if (s) {
    h += `<div class="card"><div class="step"><span class="badge">${s.n}</span><div class="t">${s.html}` +
         (s.sub.length ? `<ul>${s.sub.map(x => `<li>${x}</li>`).join("")}</ul>` : "") + `</div></div>` +
         (s.img ? fig(s.img, s.illus) : `<div class="noimg">هذه الخطوة بلا صورة: نفّذها كما هي مكتوبة.</div>`) + `</div>`;
    h += `<div class="dots" role="group" aria-label="الخطوات">${l.steps.map((x, j) => `<button type="button" data-j="${j}" aria-label="الخطوة ${x.n}"${j === store.step ? ' aria-current="true"' : ""}>${x.n}</button>`).join("")}</div>`;
  }
  const lastStep = !s || store.step === n - 1;
  if (lastStep) {
    for (const k of ["ما ستراه", "نصائح وأخطاء شائعة", "تمرين عملي"]) if (l.fields[k]) h += `<div class="card"><h3>${k}</h3><p>${l.fields[k]}</p></div>`;
  }
  const prevOk = store.step > 0 || i > 0, nextOk = !lastStep || i < lessons.length - 1;
  h += `<div class="nav2"><button class="btn" type="button" id="prev"${prevOk ? "" : " disabled"}>${store.step > 0 ? "الخطوة السابقة" : "الدرس السابق"}</button>` +
       `<span class="crumb">${s ? `الخطوة ${store.step + 1} من ${n}` : ""}</span>` +
       `<button class="btn pri" type="button" id="next"${nextOk ? "" : " disabled"}>${lastStep ? "الدرس التالي" : "الخطوة التالية"}</button></div>`;
  $("view").innerHTML = h;
  $("view").querySelectorAll(".dots button").forEach(b => b.onclick = () => { store.step = +b.dataset.j; save(); render(); });
  $("prev").onclick = () => { if (store.step > 0) store.step--; else if (i > 0) { store.lesson = lessons[i - 1].id; store.step = Math.max(0, lessons[i - 1].steps.length - 1); } save(); render(); toTop(); };
  $("next").onclick = () => { if (!lastStep) store.step++; else if (i < lessons.length - 1) { store.lesson = lessons[i + 1].id; store.step = 0; } save(); render(); toTop(); };
}

/* a result recorded on an earlier wording of the test no longer counts: the test goes back to «لم يُختبر» */
function res(t) {
  return store.results[t.key] || {};
}
function older(t) {
  return Object.entries(store.results).find(([k, r]) => k !== t.key && r.title === t.title && r.s)?.[1] || null;
}
function counts() {
  const c = {ok: 0, bad: 0, na: 0};
  for (const t of D.tests) { const r = res(t); if (r && c[r.s] !== undefined) c[r.s]++; }
  c.left = D.tests.length - c.ok - c.bad - c.na; return c;
}

function renderTest() {
  const t = D.tests[store.test] || D.tests[0];
  const r = res(t);
  const c = counts(), N = D.tests.length;
  $("bar-t").textContent = `${t.id} ${t.title}`;
  let h = `<div class="card"><div class="sum"><span><b>${c.ok}</b> نجح</span><span><b>${c.bad}</b> فشل</span><span><b>${c.na}</b> لا ينطبق</span><span><b>${c.left}</b> لم يُختبر</span>` +
          `<span style="margin-inline-start:auto;display:flex;gap:8px;flex-wrap:wrap">` +
          (OFFLINE ? `<button class="btn pri" type="button" id="zipout">نزّل النتائج (ملف واحد)</button>` : `<button class="btn" type="button" id="xlsx">نزّل Excel</button>`) +
          (OWNER ? `<button class="btn" type="button" id="all">تقارير الفاحصين</button>` : "") + `</span></div>` +
          `<div class="track" aria-hidden="true"><i style="width:${c.ok / N * 100}%;background:var(--ok)"></i><i style="width:${c.bad / N * 100}%;background:var(--bad)"></i><i style="width:${c.na / N * 100}%;background:var(--na)"></i></div>` +
          `<div class="intro" id="sync">${DB ? (OWNER ? "نتائجك تُحفظ مع الصفحة. تقارير الفاحصين الآخرين تراها أنت وحدك." : "نتائجك تُحفظ مع الصفحة باسمك. يراها صاحب الدليل وحده.")
            : OFFLINE ? "نسخة بلا إنترنت: النتائج والمرفقات تبقى في هذا المتصفح. حين تنتهي اضغط «نزّل النتائج» وأرسل الملف." : "النتائج تُحفظ في هذا المتصفح."}</div>` +
          (OFFLINE ? `<label class="crumb" for="tester" style="display:block;margin-top:8px">اسمك (يظهر مع نتائجك)</label><input id="tester" class="inp" value="${esc(store.tester || "")}" style="height:40px;border:1px solid var(--bd);border-radius:10px;padding:0 10px;font:inherit;width:100%;max-width:320px;background:var(--sf2);color:var(--tx)">` : "") +
          `</div>`;
  h += `<div class="crumb">${esc(t.unit)} · الدرس ${t.lesson} · المعرّف ${esc(t.key)}</div><h2>${t.id} ${esc(t.title)}</h2>`;
  if (t.change) h += `<div class="need" style="margin-bottom:10px">${esc(t.change)}</div>`;
  const old = !r.s && older(t);
  if (old) h += `<div class="card" style="border-color:var(--warn)"><b>عُدّل هذا الاختبار بعد فحصك، فأعد فحصه.</b> <span class="crumb">نتيجتك السابقة: ${ST[old.s] || "—"}${old.note ? " — " + esc(old.note) : ""}</span></div>`;
  h += `<div class="card"><h3>الخطوات</h3><ol class="ts">${t.steps.map(s => `<li>${s}</li>`).join("")}</ol>` +
       (t.needs ? `<div class="need">يحتاج: ${esc(t.needs)}</div>` : "") + fig(t.img, false) + `</div>`;
  h += `<div class="card"><h3>النتيجة المتوقعة</h3><p>${t.expected || "—"}</p></div>`;
  h += `<div class="card"><h3>نتيجتك</h3><div class="verdict" role="group" aria-label="نتيجة الاختبار">` +
       ["ok", "bad", "na"].map(k => `<button type="button" class="${k}" data-k="${k}" aria-pressed="${r.s === k}">${ST[k]}</button>`).join("") +
       `</div><label class="crumb" for="note" style="display:block;margin-top:10px">ملاحظات</label><textarea id="note" placeholder="ما الذي حدث؟ اكتب رسالة الخطأ إن ظهرت.">${esc(r.note || "")}</textarea>` +
       `<div class="att"><div class="crumb">صور وملفات</div><div class="files" id="files">${(r.files || []).map((f, j) => fileChip(f, j)).join("")}</div>` +
       ((ASSETS || OFFLINE) ? `<label class="btn add" for="up">أضف صورة أو ملفًا</label><input id="up" type="file" multiple accept="image/*,video/*,application/pdf,text/plain,.csv,.json,.md" hidden><div class="crumb" id="upmsg"></div>`
               : `<div class="crumb">إرفاق الملفات يحتاج إذن الإضافة من صاحب الدليل.</div>`) + `</div></div>`;
  h += `<div class="nav2"><button class="btn" type="button" id="prev"${store.test > 0 ? "" : " disabled"}>الاختبار السابق</button>` +
       `<span class="crumb">${store.test + 1} من ${N}</span>` +
       `<button class="btn pri" type="button" id="next"${store.test < N - 1 ? "" : " disabled"}>الاختبار التالي</button></div>`;
  $("view").innerHTML = h;
  const set = (patch) => { store.results[t.key] = {...(store.results[t.key] || {}), ...patch, title: t.title, at: new Date().toISOString()}; persist(t.key); };
  $("view").querySelectorAll(".verdict button").forEach(b => b.onclick = () => {
    const k = b.dataset.k; set({s: (store.results[t.key] || {}).s === k ? "" : k}); renderList(); renderTest(); fillImgs();
  });
  $("note").oninput = e => set({note: e.target.value});
  $("files").onclick = e => {
    const b = e.target.closest("[data-rm]"); if (!b) return;
    const files = [...((store.results[t.key] || {}).files || [])]; const [gone] = files.splice(+b.dataset.rm, 1);
    if (OFFLINE && gone) idbDel(gone.id); set({files}); renderTest(); fillImgs(); localImgs();
  };
  if ($("up")) $("up").onchange = async e => {
    const list = [...e.target.files]; if (!list.length) return;
    $("upmsg").textContent = `يُرفع ${list.length}…`;
    const files = [...((store.results[t.key] || {}).files || [])];
    for (const f of list) {
      try {
        if (OFFLINE) {
          const id = "f" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
          await idbPut({id, key: t.key, name: f.name, type: f.type, blob: f});
          files.push({id, name: f.name, type: f.type, size: f.size, local: true});
        } else {
          const a = await ASSETS.upload(f); files.push({id: a.id, name: f.name, type: a.contentType || f.type, size: a.sizeBytes || f.size});
        }
      } catch (err) { $("upmsg").textContent = (err && err.message) || "تعذّر حفظ الملف."; }
    }
    set({files}); renderTest(); fillImgs(); localImgs();
  };
  $("prev").onclick = () => { store.test--; save(); render(); toTop(); };
  $("next").onclick = () => { store.test++; save(); render(); toTop(); };
  if ($("xlsx")) $("xlsx").onclick = () => saveFile(xlsxBlob(myRows()), `نتائج-فحص-مرصد-${D.version}.xlsx`);
  if ($("zipout")) $("zipout").onclick = offlineZip;
  if ($("all")) $("all").onclick = allReports;
  if ($("tester")) $("tester").oninput = e => { store.tester = e.target.value; save(); };
  localImgs();
}

function render() {
  $("find").placeholder = store.mode === "train" ? "ابحث عن درس" : "ابحث عن اختبار";
  renderList();
  store.mode === "train" ? renderTrain() : renderTest();
  fillImgs();
}
function toTop() { $("main").scrollTop = 0; window.scrollTo(0, 0); }
function closeNav() { $("nav").classList.remove("open"); }
$("open").onclick = () => $("nav").classList.toggle("open");
$("find").oninput = renderList;
document.addEventListener("keydown", e => {
  if (e.target.closest("textarea,input")) return;
  if (e.key === "ArrowLeft") $("next")?.click();
  if (e.key === "ArrowRight") $("prev")?.click();
});

/* ---- .xlsx without a library: a stored (uncompressed) zip of the minimal SpreadsheetML parts ---- */
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
function crc32(b) { let c = 0xFFFFFFFF; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; }
function zip(files) {
  const enc = new TextEncoder(), parts = [], central = []; let off = 0;
  for (const [name, text] of files) {
    const nb = enc.encode(name), db = typeof text === "string" ? enc.encode(text) : text, crc = crc32(db);
    const h = new DataView(new ArrayBuffer(30));
    h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 0, true); h.setUint16(12, 33, true);
    h.setUint32(14, crc, true); h.setUint32(18, db.length, true); h.setUint32(22, db.length, true); h.setUint16(26, nb.length, true);
    parts.push(new Uint8Array(h.buffer), nb, db);
    const c = new DataView(new ArrayBuffer(46));
    c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x0800, true); c.setUint16(14, 33, true);
    c.setUint32(16, crc, true); c.setUint32(20, db.length, true); c.setUint32(24, db.length, true); c.setUint16(28, nb.length, true); c.setUint32(42, off, true);
    central.push(new Uint8Array(c.buffer), nb);
    off += 30 + nb.length + db.length;
  }
  const size = central.reduce((a, b) => a + b.length, 0);
  const e = new DataView(new ArrayBuffer(22));
  e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, size, true); e.setUint32(16, off, true);
  return new Blob([...parts, ...central, new Uint8Array(e.buffer)], {type: "application/zip"});
}
function x(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])).replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, ""); }
function plain(h) { const d = document.createElement("div"); d.innerHTML = h; return d.textContent; }
function col(n) { let s = ""; n++; while (n) { const m = (n - 1) % 26; s = String.fromCharCode(65 + m) + s; n = Math.floor((n - 1) / 26); } return s; }
function sheet(rows, widths, extra) {
  const cols = `<cols>${widths.map((w, i) => `<col min="${i + 1}" max="${i + 1}" width="${w}" customWidth="1"/>`).join("")}</cols>`;
  const body = rows.map((r, i) => `<row r="${i + 1}">${r.map((v, j) => {
    const ref = col(j) + (i + 1), st = i === 0 ? ' s="1"' : ' s="2"';
    if (v && typeof v === "object" && v.f) return `<c r="${ref}"${st}><f>${x(v.f)}</f></c>`;
    if (typeof v === "number") return `<c r="${ref}"${st}><v>${v}</v></c>`;
    return `<c r="${ref}" t="inlineStr"${st}><is><t xml:space="preserve">${x(v)}</t></is></c>`;
  }).join("")}</row>`).join("");
  return `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">` +
    `<sheetViews><sheetView rightToLeft="1" workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>${cols}<sheetData>${body}</sheetData>${extra || ""}</worksheet>`;
}
const HEAD = ["رقم الاختبار", "رقم الدرس", "الوحدة", "الدرس", "الخطوات", "النتيجة المتوقعة", "يحتاج", "الحالة", "ملاحظات", "التغيير", "المعرّف", "المرفقات", "الفاحص", "وقت التسجيل"];
function rowFor(t, r, who) {
  return [t.id, t.lesson, t.unit, t.title, t.steps.map((s, i) => `${i + 1}. ${plain(s)}`).join("\n"), plain(t.expected), t.needs,
          r.s ? ST[r.s] : "لم يُختبر", r.note || "", t.change || "", t.key, (r.files || []).map(f => (OFFLINE ? `${t.id}-` : "") + f.name).join("، "),
          who || "", r.at ? new Date(r.at).toLocaleString("ar") : ""];
}
function myRows() { return D.tests.map(t => rowFor(t, res(t), OFFLINE ? (store.tester || "") : "")); }
function xlsxBlob(body, extra) {
  const rows = [HEAD, ...body];
  const n = rows.length;
  const dv = `<dataValidations count="1"><dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="H2:H${n}"><formula1>"نجح,فشل,لا ينطبق,لم يُختبر"</formula1></dataValidation></dataValidations>`;
  const s1 = sheet(rows, [12, 8, 26, 34, 60, 40, 22, 12, 34, 20, 14, 26, 18, 18], dv);
  const sum = [["الحالة", "العدد"], ...["نجح", "فشل", "لا ينطبق", "لم يُختبر"].map(k => [k, {f: `COUNTIF('الاختبارات'!H2:H${n},"${k}")`}]), ["المجموع", {f: "SUM(B2:B5)"}],
               ["نسبة النجاح من المختبَر", {f: 'IF((B2+B3)=0,"",ROUND(B2/(B2+B3)*100,1))'}], ["الإصدار", D.version]];
  const s2 = sheet(sum, [26, 14]);
  const styles = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">` +
    `<fonts count="2"><font><sz val="11"/><name val="Arial"/></font><font><b/><sz val="11"/><name val="Arial"/></font></fonts>` +
    `<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFE6F4F2"/></patternFill></fill></fills>` +
    `<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>` +
    `<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"><alignment readingOrder="2" vertical="top" wrapText="1"/></xf>` +
    `<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment readingOrder="2" vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>`;
  const files = [
    ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>`],
    ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
    ["xl/workbook.xml", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="الاختبارات" sheetId="1" r:id="rId1"/><sheet name="الملخص" sheetId="2" r:id="rId2"/></sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>`],
    ["xl/_rels/workbook.xml.rels", `<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`],
    ["xl/styles.xml", styles],
    ["xl/worksheets/sheet1.xml", s1],
    ["xl/worksheets/sheet2.xml", s2],
  ];
  if (extra) { files[2][1] = files[2][1].replace("</sheets>", `<sheet name="الفاحصون" sheetId="3" r:id="rId4"/></sheets>`);
    files[3][1] = files[3][1].replace("</Relationships>", `<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/></Relationships>`);
    files[0][1] = files[0][1].replace("</Types>", `<Override PartName="/xl/worksheets/sheet3.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>`);
    files.push(["xl/worksheets/sheet3.xml", sheet([HEAD, ...extra], [12, 8, 26, 34, 60, 40, 22, 12, 34, 20, 14, 26, 18, 18])]); }
  return zip(files);
}
function saveFile(blob, name) {
  const dl = window.__dl;
  if (dl) { dl.save({filename: name, data: blob}).catch(() => {}); return; }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
/* offline: one file with the sheet and every attachment, named «<test number>-<file name>» as in the sheet */
async function offlineZip() {
  const files = [[`نتائج-فحص-مرصد-${D.version}.xlsx`, new Uint8Array(await xlsxBlob(myRows()).arrayBuffer())]];
  for (const t of D.tests) for (const f of (res(t).files || [])) {
    const rec = await idbGet(f.id);
    if (rec) files.push([`المرفقات/${t.id}-${f.name}`, new Uint8Array(await rec.blob.arrayBuffer())]);
  }
  saveFile(zip(files), `نتائج-فحص-مرصد-${D.version}-${(store.tester || "فاحص").replace(/[\\/:*?"<>|]+/g, "-")}.zip`);
}
/* owner only: every tester's results, merged («فشل» wins) with names on the notes, and one sheet per tester row */
async function allReports() {
  const btn = $("all"); btn.disabled = true; btn.textContent = "يجمع التقارير…";
  try {
    const people = (await DB.collection("reports").get()).docs.map(d => d.id);
    const names = USER ? await USER.profiles(people) : {};
    const per = {};
    for (const id of people) per[id] = Object.fromEntries((await DB.collection(`reports/${id}/results`).get()).docs.map(d => [d.id, d.data()]));
    const rank = {bad: 3, ok: 2, na: 1, "": 0};
    const merged = [], each = [];
    for (const t of D.tests) {
      let best = {s: ""}; const notes = [], files = [], who = [];
      for (const id of people) {
        const r = per[id][t.key]; if (!r) continue;
        const nm = (names[id] && names[id].name) || "فاحص";
        if ((rank[r.s] || 0) > (rank[best.s] || 0)) best = r;
        if (r.note) notes.push(`${nm}: ${r.note}`);
        if (r.s) who.push(`${nm} (${ST[r.s]})`);
        for (const f of r.files || []) files.push(f);
        each.push(rowFor(t, r, nm));
      }
      merged.push(rowFor(t, {s: best.s, note: notes.join(" | ") + (who.length > 1 ? (notes.length ? " | " : "") + "الفاحصون: " + who.join("، ") : ""), files, at: best.at}, who.length ? `${who.length}` : ""));
    }
    saveFile(xlsxBlob(merged, each), `تقارير-الفاحصين-مرصد-${D.version}.xlsx`);
    btn.textContent = `تقارير الفاحصين (${people.length})`;
  } catch (e) { btn.textContent = "تعذّر جمع التقارير"; }
  btn.disabled = false;
}
/* inside the hosted page, files are saved through the page's downloads permission */
if (window.claude && window.claude.use) window.claude.use("downloads").then(d => { window.__dl = d; }).catch(() => {});
function fileChip(f, j) {
  const img = /^image\//.test(f.type || "");
  if (f.local) return `<div class="file">${img ? `<img data-local="${esc(f.id)}" alt="">` : `<span>${esc(f.name)}</span>`}` +
         `<button type="button" class="rm" data-rm="${j}" aria-label="أزل ${esc(f.name)}">×</button></div>`;
  const url = "/_blob/" + encodeURIComponent(f.id);
  return `<div class="file">${img ? `<a href="${url}" target="_blank" rel="noopener"><img src="${url}" alt=""></a>` : `<a href="${url}" target="_blank" rel="noopener">${esc(f.name)}</a>`}` +
         `<button type="button" class="rm" data-rm="${j}" aria-label="أزل ${esc(f.name)}">×</button></div>`;
}
render();
function localImgs() {
  document.querySelectorAll("img[data-local]").forEach(async img => {
    const rec = await idbGet(img.dataset.local); if (rec) img.src = URL.createObjectURL(rec.blob);
  });
}
if (D.mode === "test" && !OFFLINE) {
  window.claude.use("assets").then(a => { ASSETS = a; if (a) render(); }).catch(() => {});
  Promise.all([window.claude.use("user"), window.claude.use("db")]).then(async ([u, db]) => {
    USER = u;
    if (!db || !u) return;
    ME = await u.id(); OWNER = (await u.isOwner()) || false;
    DB = db;
    try {
      const snap = await db.collection(`reports/${ME}/results`).get();
      for (const d of snap.docs) {
        const v = d.data(), id = d.id, mine = store.results[id];
        if (!mine || (v.at || "") >= (mine.at || "")) store.results[id] = {s: v.s, note: v.note, at: v.at, files: v.files || [], title: v.title || ""};
        else persist(id);
      }
      for (const id of Object.keys(store.results)) if (!snap.docs.some(d => d.id === id)) persist(id);
      save();
    } catch (e) { setSync("تعذّر تحميل نتائجك المحفوظة، والصفحة تعمل بنسخة هذا المتصفح."); }
    render();
  }).catch(() => {});
}
</script>
</body>
</html>
"""
