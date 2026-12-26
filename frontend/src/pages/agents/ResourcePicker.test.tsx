import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ResourcePicker } from "./AssistantRules";

const groups = [{ key: "@official", label: "المواقع الرسمية الموثّقة" }, { key: "@shorteners", label: "الروابط المختصرة" }];
const noop = () => {};

describe("المورد في قواعد المساعد بأسماء عربية (r6 #19)", () => {
  it("المجموعات تظهر بأسمائها العربية، ولا رمز إنجليزي ظاهر", () => {
    const html = renderToStaticMarkup(<ResourcePicker label="الموقع" options={groups} value="@official" custom disabled={false} onChange={noop} />);
    expect(html).toContain("المواقع الرسمية الموثّقة");
    expect(html).toContain("نطاق أو نمط آخر…");
    expect(html).not.toContain("<input");  // خانة النمط لا تظهر إلا لمن يختار «نطاق أو نمط آخر…»
    expect(html.replace(/value="[^"]*"/g, "")).not.toContain("@official");
  });
  it("نمط مكتوب يُفتح في خانته", () => {
    const html = renderToStaticMarkup(<ResourcePicker label="الموقع" options={groups} value="*.gov.jo" custom disabled={false} onChange={noop} />);
    expect(html).toContain('value="*.gov.jo"');
    expect(html).toContain("<input");
  });
  it("الإرسال السحابي: قائمة فقط، دون نمط", () => {
    const html = renderToStaticMarkup(<ResourcePicker label="المادة" options={[{ key: "سري", label: "سري" }]} value="*" custom={false} disabled={false} onChange={noop} />);
    expect(html).not.toContain("نطاق أو نمط آخر…");
  });
});
