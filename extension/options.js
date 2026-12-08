/* global chrome, MARSAD */
"use strict";

const $ = (id) => document.getElementById(id);

function show(kind, text) {
  $("out").className = "msg " + kind;
  $("out").textContent = text;
}

(async () => {
  const c = await MARSAD.config();
  $("server").value = c.server;
  if (c.token) $("token").placeholder = "محفوظ (اتركه فارغًا لإبقائه)";
})();

$("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const server = MARSAD.cleanServer($("server").value);
  if (!server) { show("bad", "اكتب عنوان المرصد كاملًا، مثل https://marsad.example.org أو http://127.0.0.1:8000"); return; }
  const typed = $("token").value.trim();
  const old = await MARSAD.config();
  const token = typed || old.token;
  if (!token) { show("bad", "الصق رمزك الشخصي (يبدأ بـ mrs_)."); return; }
  $("save").disabled = true;
  try {
    // إذن الوصول إلى هذا الخادم وحده (يطلبه المتصفح منك مرة واحدة)
    try { await chrome.permissions.request({ origins: [server + "/*"] }); } catch (err) { /* الخادم يسمح للإضافة على أي حال */ }
    await chrome.storage.local.set({ server, token });
    const r = await MARSAD.ping();
    await chrome.storage.local.set({ user: r.user || "" });
    $("token").value = "";
    $("token").placeholder = "محفوظ (اتركه فارغًا لإبقائه)";
    show("ok", "تعمل. الإضافة مربوطة بالمرصد باسم " + (r.user || "") + "، والرمز «" + (r.token || "") + "»." +
      (MARSAD.insecure(server) ? " تنبيه: الاتصال بهذا العنوان غير مشفّر (http)؛ استعمل https على الخادم." : ""));
  } catch (err) {
    show("bad", err.message || String(err));
  } finally {
    $("save").disabled = false;
  }
});

$("clear").addEventListener("click", async () => {
  await chrome.storage.local.remove(["token", "user"]);
  $("token").placeholder = "mrs_…";
  show("ok", "مُسح الرمز من هذا الجهاز. لإلغائه نهائيًا ألغِه من «تفضيلاتي» في المرصد.");
});
