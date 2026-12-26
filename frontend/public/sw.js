// عامل الخدمة لمرصد التحقق.
// - واجهة البرنامج تُفتح دون شبكة (الصفحة والملفات الثابتة فقط). لا يُحفظ أي رد من /api/: البيانات من الخادم دائمًا.
// - «مشاركة» من الهاتف: يستقبل ما يُرسل إلى /share-target، يضعه مؤقتًا على الجهاز، ويفتح /share لتقرأه الواجهة مرة واحدة ثم تمسحه.
// اسم الذاكرة يتغيّر مع كل بناء (يكتب vite.config.ts بصمة البناء مكان __BUILD__): ملفات البناء السابق تُحذف كلها عند
// تفعيل العامل الجديد، فلا تتراكم نسخ قديمة من الواجهة على الجهاز.
const BUILD = "__BUILD__";
const SHELL = `marsad-shell-${BUILD}`;
const SHARE = "marsad-share";
const PRECACHE = ["/", "/manifest.webmanifest", "/icons/icon-192.png", "/icons/icon-512.png"];
// ملفات «الدليل» و«التقط من الميدان» وما تحتاجه (يكتبها vite.config.ts عند البناء): شريط «لا اتصال» يعد بأنهما يعملان،
// فتُحفظ من أول فتح للبرنامج لا بعد زيارتهما (نحو 120 كيلوبايت مضغوطة).
const OFFLINE = [];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then(async (c) => {
    await c.addAll(PRECACHE);
    await Promise.all(OFFLINE.map((u) => c.add(u).catch(() => {})));  // ملف واحد تعذّر لا يمنع الباقي
  }).catch(() => {}).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  // ذاكرة البناء السابق تبقى (واحدة فقط): تبويب فُتح قبل التحديث يطلب ملفات صفحاته بأسمائها القديمة، فيجدها هنا
  // بدل شاشة بيضاء. ما أقدم منها يُحذف (marsad-shell-v1 القديمة ومعها ما تراكم فيها)، وما وصل من «مشاركة» يبقى.
  e.waitUntil(caches.keys().then((keys) => {
    const shells = keys.filter((k) => k.startsWith("marsad-shell-") && k !== SHELL);
    const keep = new Set([SHELL, SHARE, ...shells.slice(-1)]);
    return Promise.all(keys.filter((k) => !keep.has(k)).map((k) => caches.delete(k)));
  }).then(() => self.clients.claim()));
});

// صفحات يكتبها الخادم نفسه (ليست الواجهة): لا تُحفظ نسخةً للواجهة
const SERVER_PAGES = ["/public/", "/certificate/", "/share-target", "/api/", "/__share/"];
function isAppRoute(path) { return !SERVER_PAGES.some((p) => path.startsWith(p)); }
// نسخة الواجهة نفسها (index.html من البناء) فيها عنصر الجذر؛ أي صفحة أخرى لا تُحفظ مكانها
function isShell(html) { return html.includes('id="root"') && html.includes("/assets/"); }

// حد أعلى للملفات المحفوظة: الأقدم يُحذف أولًا (البناء الواحد أقل من هذا بكثير)
const MAX_ENTRIES = 300;
async function trim() {
  const c = await caches.open(SHELL);
  const keys = await c.keys();
  for (const k of keys.slice(0, Math.max(0, keys.length - MAX_ENTRIES))) await c.delete(k);
}

async function receiveShare(request) {
  const form = await request.formData();
  const files = form.getAll("files").filter((f) => f && typeof f === "object" && "size" in f && f.size > 0).slice(0, 5);
  const c = await caches.open(SHARE);
  for (const k of await c.keys()) await c.delete(k);
  const data = { title: String(form.get("title") || ""), text: String(form.get("text") || ""), url: String(form.get("url") || ""),
    files: files.map((f) => ({ name: f.name || "", type: f.type || "" })), at: Date.now() };
  await c.put("/__share/data", new Response(JSON.stringify(data), { headers: { "content-type": "application/json" } }));
  for (let i = 0; i < files.length; i++) {
    await c.put(`/__share/file/${i}`, new Response(files[i], { headers: { "content-type": files[i].type || "application/octet-stream" } }));
  }
  return Response.redirect("/share", 303);
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin) return;
  if (e.request.method === "POST" && url.pathname === "/share-target") {
    e.respondWith(receiveShare(e.request).catch(() => Response.redirect("/share?nosw=1", 303)));
    return;
  }
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/") || url.pathname.startsWith("/__share/")) return;
  if (e.request.mode === "navigate") {
    // الشبكة أولًا، ونسخة الواجهة عند انقطاعها. الصفحات التي يكتبها الخادم (التحقق من شهادة، النشرة العامة،
    // التصحيحات) لا تُحفظ مكان الواجهة أبدًا: وإلا فتح المتدرّب دون شبكة فوجد صفحة الشهادة بدل البرنامج.
    e.respondWith(fetch(e.request).then((r) => {
      if (r.ok && isAppRoute(url.pathname) && (r.headers.get("content-type") || "").includes("text/html")) {
        const copy = r.clone();
        copy.text().then((html) => { if (isShell(html)) return caches.open(SHELL).then((c) => c.put("/", new Response(html, { headers: { "content-type": "text/html; charset=utf-8" } }))); }).catch(() => {});
      }
      return r;
    }).catch(() => caches.match("/")));
    return;
  }
  if (url.pathname.startsWith("/assets/") || url.pathname.startsWith("/icons/")) {
    // ملفات ثابتة بأسماء فيها بصمتها: من النسخة المحفوظة، وإلا من الشبكة ثم تُحفظ
    e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, copy)).then(trim).catch(() => {}); }
      return r;
    })));
  }
});
