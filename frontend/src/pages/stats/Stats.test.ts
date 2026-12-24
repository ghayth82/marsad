import { describe, expect, it } from "vitest";
import { drillUrl, tag } from "./Stats";

describe("الإحصاءات: التفصيل بالمرجع", () => {
  it("يضع اسم اللوحة في كل تفصيل، حتى المتداخل", () => {
    const p = { claims: { n: 3, drill: { kind: "claims", ids: [1, 2, 3] } }, rows: [{ items: { n: 90, drill: { kind: "items", ref: 4, n: 90 } } }] };
    tag(p, "sources");
    expect((p.claims.drill as { panel?: string }).panel).toBe("sources");
    expect((p.rows[0].items.drill as { panel?: string }).panel).toBe("sources");
  });
  it("القائمة القصيرة بمعرّفاتها، والطويلة بمرجعها وبالفلاتر نفسها", () => {
    expect(drillUrl({ kind: "claims", ids: [5, 6] }, "days=30")).toBe("/api/stats/rows?kind=claims&ids=5,6");
    const u = new URL(drillUrl({ kind: "items", ref: 2, n: 120, panel: "geography" }, "days=7&topic=صحة"), "http://x");
    expect(Object.fromEntries(u.searchParams)).toEqual({ days: "7", topic: "صحة", kind: "items", panel: "geography", ref: "2", n: "120" });
  });
});
