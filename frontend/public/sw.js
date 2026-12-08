// عامل الخدمة لمرصد التحقق.
// - واجهة البرنامج تُفتح دون شبكة (الصفحة والملفات الثابتة فقط). لا يُحفظ أي رد من /api/: البيانات من الخادم دائمًا.
// - «مشاركة» من الهاتف: يستقبل ما يُرسل إلى /share-target، يضعه مؤقتًا على الجهاز، ويفتح /share لتقرأه الواجهة مرة واحدة ثم تمسحه.
const SHELL = "marsad-shell-v1";
const SHARE = "marsad-share";
const PRECACHE = ["/", "/manifest.webmanifest", "/icons/icon-192.png", "/icons/icon-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(PRECACHE)).catch(() => {}).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== SHELL && k !== SHARE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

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
    // الشبكة أولًا، ونسخة الواجهة عند انقطاعها
    e.respondWith(fetch(e.request).then((r) => {
      if (r.ok && (r.headers.get("content-type") || "").includes("text/html")) {
        const copy = r.clone();
        caches.open(SHELL).then((c) => c.put("/", copy));
      }
      return r;
    }).catch(() => caches.match("/")));
    return;
  }
  if (url.pathname.startsWith("/assets/") || url.pathname.startsWith("/icons/")) {
    // ملفات ثابتة بأسماء فيها بصمتها: من النسخة المحفوظة، وإلا من الشبكة ثم تُحفظ
    e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, copy)); }
      return r;
    })));
  }
});
