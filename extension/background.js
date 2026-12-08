// الخلفية: قائمة النقر الأيمن (الصفحة، الرابط، الصورة، النص المحدد) والإرسال إلى خادم المرصد.
/* global chrome, importScripts, MARSAD */
"use strict";
importScripts("common.js");

const MENUS = [
  { id: "page", title: "أرسل هذه الصفحة إلى المرصد", contexts: ["page"] },
  { id: "link", title: "أرسل هذا الرابط إلى المرصد", contexts: ["link"] },
  { id: "image", title: "أرسل هذه الصورة إلى المرصد", contexts: ["image"] },
  { id: "selection", title: "أرسل النص المحدد إلى المرصد: «%s»", contexts: ["selection"] },
];

chrome.runtime.onInstalled.addListener((d) => {
  chrome.contextMenus.removeAll(() => {
    for (const m of MENUS) chrome.contextMenus.create(m);
  });
  if (d.reason === "install") chrome.runtime.openOptionsPage();
});

function payloadFor(id, info, tab) {
  const page = { url: (tab && tab.url) || info.pageUrl || "", title: (tab && tab.title) || "" };
  if (id === "link") return Object.assign(page, { kind: "link", link: info.linkUrl || "", text: info.selectionText || "" });
  if (id === "image") return Object.assign(page, { kind: "image", image_url: info.srcUrl || "" });
  if (id === "selection") return Object.assign(page, { kind: "selection", text: info.selectionText || "" });
  return Object.assign(page, { kind: "page" });
}

// روابط التنبيهات في تخزين الجلسة: عامل الخدمة ينام ويستيقظ، فلا تضيع روابط التنبيهات الأقدم
const linkStore = (chrome.storage && chrome.storage.session) || chrome.storage.local;

async function notify(title, message, link) {
  const id = "marsad-" + Date.now();
  if (link) {
    const { notifyLinks = {} } = await linkStore.get("notifyLinks");
    const keep = Object.fromEntries(Object.entries(notifyLinks).slice(-30));
    keep[id] = link;
    await linkStore.set({ notifyLinks: keep });
  }
  chrome.notifications.create(id, { type: "basic", iconUrl: "icons/icon-128.png", title, message: message.slice(0, 300) });
}

chrome.notifications.onClicked.addListener(async (id) => {
  const { notifyLinks = {} } = await linkStore.get("notifyLinks");
  const link = notifyLinks[id];
  if (link) chrome.tabs.create({ url: await MARSAD.claimUrl(link) });
  chrome.notifications.clear(id);
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  const id = String(info.menuItemId);
  chrome.action.setBadgeText({ text: "…" });
  try {
    const r = await MARSAD.send(payloadFor(id, info, tab));
    chrome.action.setBadgeBackgroundColor({ color: "#0F766E" });
    chrome.action.setBadgeText({ text: "✓" });
    const similar = r.similar && r.similar.length ? r.similar[0] : null;
    notify(similar ? "وصل، وفي المرصد ادّعاء مشابه" : "وصل إلى المرصد",
      (r.message || "صار ادّعاءً جديدًا.") + (similar ? " اضغط هنا لفتح المشابه." : " اضغط هنا لفتحه."), similar ? similar.link : r.link);
  } catch (e) {
    chrome.action.setBadgeBackgroundColor({ color: "#B42318" });
    chrome.action.setBadgeText({ text: "!" });
    notify("لم يُرسل", e.message || String(e));
    if (e.needsSetup) chrome.runtime.openOptionsPage();
  } finally {
    setTimeout(() => chrome.action.setBadgeText({ text: "" }), 4000);
  }
});

// النافذة المنبثقة تطلب الإرسال من هنا أيضًا، فيبقى منطق واحد
chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg && msg.type === "send") {
    MARSAD.send(msg.payload).then((r) => reply({ ok: true, r }), (e) => reply({ ok: false, error: e.message, needsSetup: !!e.needsSetup }));
    return true;
  }
  return false;
});
