/* global chrome, MARSAD */
"use strict";

const $ = (id) => document.getElementById(id);
const out = $("out");

function linkTo(text, link) {
  const a = document.createElement("a");
  a.textContent = text;
  a.href = "#";
  a.addEventListener("click", async (e) => { e.preventDefault(); chrome.tabs.create({ url: await MARSAD.claimUrl(link) }); });
  return a;
}

function show(kind, text, link, similar) {
  out.className = "msg " + kind;
  out.textContent = text;
  if (link) out.appendChild(linkTo(" افتحه في المرصد", link));
  if (similar && similar.link) {
    out.appendChild(document.createElement("br"));
    out.appendChild(document.createTextNode("ادّعاء مشابه موجود: "));
    out.appendChild(linkTo("«" + String(similar.text || "").slice(0, 80) + "»", similar.link));
  }
}

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function selectedText(tab) {
  try {
    const [res] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: () => String(window.getSelection() || "") });
    return (res && res.result) || "";
  } catch (e) {
    return ""; // صفحات المتصفح الداخلية لا تسمح بالقراءة
  }
}

function busy(on) {
  for (const b of document.querySelectorAll("button")) b.disabled = on;
}

async function send(kind) {
  busy(true);
  show("warn", "يُرسل…");
  try {
    const tab = await activeTab();
    const note = $("note").value.trim();
    const payload = { kind, url: tab.url || "", title: tab.title || "", text: note };
    if (kind === "selection") {
      const sel = (await selectedText(tab)).trim();
      if (!sel && !note) { show("bad", "لا نص محدد في الصفحة. حدّد النص بالفأرة ثم اضغط من جديد، أو اكتب الادّعاء في الخانة."); return; }
      payload.text = [note, sel].filter(Boolean).join("\n\n");
    }
    const r = await new Promise((resolve) => chrome.runtime.sendMessage({ type: "send", payload }, resolve));
    if (r && r.ok) {
      const sim = r.r.similar && r.r.similar.length ? r.r.similar[0] : null;
      show(sim ? "warn" : "ok", r.r.message || "وصل إلى المرصد.", r.r.link, sim);
      $("note").value = "";
    }
    else {
      show("bad", (r && r.error) || "لم يُرسل.");
      if (r && r.needsSetup) setTimeout(() => chrome.runtime.openOptionsPage(), 1200);
    }
  } finally {
    busy(false);
  }
}

$("send-page").addEventListener("click", () => send("page"));
$("send-sel").addEventListener("click", () => send("selection"));
$("opts").addEventListener("click", (e) => { e.preventDefault(); chrome.runtime.openOptionsPage(); });

(async () => {
  const c = await MARSAD.config();
  $("who").textContent = c.server ? "مربوطة بـ " + new URL(c.server).host + (c.user ? " باسم " + c.user : "") : "غير مربوطة بعد: افتح الإعدادات.";
})();
