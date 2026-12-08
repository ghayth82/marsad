// أدوات مشتركة بين الخلفية والنافذة والإعدادات: الإعداد المحفوظ، والإرسال، ورسائل الأخطاء بالعربية.
/* global chrome */
"use strict";

const MARSAD = {
  /** عنوان الخادم نظيفًا: https://marsad.example أو http://127.0.0.1:8000، دون شرطة في آخره.
   * بروتوكول غير http/https (ftp:// مثلًا) يُرفض؛ وعنوان الجهاز أو الشبكة الداخلية دون بروتوكول يُفترض http. */
  cleanServer(raw) {
    let s = String(raw || "").trim();
    if (!s) return "";
    if (/^[a-z][a-z0-9+.-]*:\/\//i.test(s) && !/^https?:\/\//i.test(s)) return "";
    if (!/^https?:\/\//i.test(s)) s = (MARSAD.isLocal(s) ? "http://" : "https://") + s;
    try {
      const u = new URL(s);
      if (u.protocol !== "https:" && u.protocol !== "http:") return "";
      return u.origin;
    } catch (e) {
      return "";
    }
  },

  /** localhost و127.0.0.1 وعناوين الشبكة الداخلية (10.x و192.168.x و172.16–31.x) وأسماء ‎.local */
  isLocal(hostish) {
    const h = String(hostish || "").replace(/^\[/, "").split(/[/:\]]/)[0].toLowerCase();
    return h === "localhost" || h === "::1" || h.endsWith(".local") || /^127\./.test(h) || /^10\./.test(h) || /^192\.168\./.test(h)
      || /^172\.(1[6-9]|2\d|3[01])\./.test(h);
  },

  insecure(server) {
    try {
      const u = new URL(server);
      return u.protocol === "http:" && !["localhost", "127.0.0.1", "[::1]"].includes(u.hostname);
    } catch (e) {
      return false;
    }
  },

  async config() {
    const c = await chrome.storage.local.get(["server", "token", "user"]);
    return { server: c.server || "", token: c.token || "", user: c.user || "" };
  },

  async request(path, opts, override) {
    const cfg = override || await MARSAD.config();
    if (!cfg.server || !cfg.token) {
      const e = new Error("الإضافة غير مربوطة بالمرصد بعد. افتح «الإعدادات» وأدخل عنوان الخادم ورمزك الشخصي.");
      e.needsSetup = true;
      throw e;
    }
    const headers = Object.assign({ Authorization: "Bearer " + cfg.token }, (opts && opts.headers) || {});
    let r;
    try {
      r = await fetch(cfg.server + path, Object.assign({}, opts, { headers, credentials: "omit" }));
    } catch (e) {
      throw new Error("تعذّر الوصول إلى خادم المرصد. تأكد من العنوان في «الإعدادات» ومن أن البرنامج يعمل، ثم حاول ثانية.");
    }
    let data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    if (!r.ok) {
      const detail = data && typeof data.detail === "string" ? data.detail : "";
      if (r.status === 401) {
        const e = new Error((detail || "رمزك غير صالح أو انتهت صلاحيته") + " أنشئ رمزًا جديدًا من «تفضيلاتي» في المرصد وألصقه في «الإعدادات».");
        e.needsSetup = true;
        throw e;
      }
      if (r.status === 413) throw new Error(detail || "ما أرسلته أكبر من الحد المسموح.");
      if (r.status === 403) throw new Error(detail || "لا تملك صلاحية «إنشاء ادّعاء». اطلبها من مدير المرصد.");
      throw new Error(detail || "لم يقبل المرصد الطلب (" + r.status + "). حاول ثانية.");
    }
    return data;
  },

  /** يفحص عنوانًا ورمزًا قبل حفظهما (override)، أو المحفوظين. */
  ping(override) {
    return MARSAD.request("/api/share/ping", { method: "GET" }, override);
  },

  /** يرسل ما اختاره المستخدم. الصورة المضمّنة في الصفحة (data:) تُرسل ملفًا، وغيرها رابطًا يجلبه الخادم. */
  async send(payload) {
    const body = Object.assign({ via: "extension" }, payload);
    if (body.image_url && body.image_url.startsWith("data:")) {
      const blob = await (await fetch(body.image_url)).blob();
      const f = new FormData();
      for (const [k, v] of Object.entries(body)) if (k !== "image_url" && v) f.append(k, String(v));
      const ext = (blob.type.split("/")[1] || "png").replace(/[^a-z0-9]/gi, "").slice(0, 5);
      f.append("files", blob, "صورة-من-الصفحة." + ext);
      return MARSAD.request("/api/share/receive", { method: "POST", body: f });
    }
    return MARSAD.request("/api/share/receive", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  },

  async claimUrl(link) {
    const cfg = await MARSAD.config();
    return cfg.server + (link || "/rumors");
  },
};

if (typeof self !== "undefined") self.MARSAD = MARSAD;
