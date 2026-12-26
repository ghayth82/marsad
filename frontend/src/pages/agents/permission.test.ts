import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../../api";
import { askPermission } from "../../ui/PermissionAsk";

const req = { action: "send_cloud", action_name: "إرسال نص إلى خدمة ذكاء اصطناعي سحابية", resource: "secret", resource_label: "سري",
  hint: "", message: "المساعد الذكي يطلب…", can_always: true, agent: "", context: { claim_id: 3 } };

function reply(status: number, body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

describe("بطاقة «المساعد يطلب»", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("دون بطاقة معروضة (اختبارات، صفحات عامة) لا يُعاد الطلب: الجواب null", async () => {
    expect(await askPermission(req)).toBeNull();
  });

  it("409 بطلب إذن دون من يجيب: يظهر الخطأ برسالة الخادم ولا يُعاد الطلب", async () => {
    const f = vi.fn(() => reply(409, { detail: "المساعد الذكي يطلب: …", permission_request: req }));
    vi.stubGlobal("fetch", f);
    const e = await api("/api/claims/3/engines", { method: "POST", body: {} }).catch((x) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect((e as ApiError).status).toBe(409);
    expect((e as ApiError).data?.permission_request).toBeTruthy();
    expect(f).toHaveBeenCalledTimes(1);
  });
});
