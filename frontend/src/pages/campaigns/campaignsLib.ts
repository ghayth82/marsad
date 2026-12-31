import type { Est } from "../../components/Estimate";
// منطق صفحة «الحملات المنسّقة» دون واجهة (يُختبر وحده).
import { countAr, type Forms } from "../../lib/i18n";

export const ACCOUNTS: Forms = { one: "حساب", two: "حسابان", few: "حسابات", many: "حسابًا" };
export const POSTS: Forms = { one: "منشور", two: "منشوران", few: "منشورات", many: "منشورًا" };

export type CampaignRow = { id: number; text: string; accounts: string[]; accounts_count: number; size: number; first_account: string;
  first_at: string | null; last_at: string | null; span_minutes: number; span_text: string; similarity: number; status: string; estimate?: Est | null;
  status_ar: string; claim_id: number | null; note: string; detected_at: string; kinds: string[]; tier?: "copy" | "near" | "slow" | "image"; tier_ar?: string; near_accounts?: string[];
  hidden?: number; hidden_note?: string };
export type CampaignItem = { id: number; account: string; outlet: string; kind: string; title: string; url: string; time: string; similarity: number; near?: boolean;
  hidden?: boolean };
export type CampaignFull = CampaignRow & { items: CampaignItem[]; timeline: { t: string; items: number; sources: number; ids: number[] }[];
  params: Partial<Settings>; note_ar: string };
export type Settings = { window_hours: number; min_accounts: number; similarity: number; lookback_hours: number };

/** «6 منشورات · 5 حسابات · خلال 40 دقيقة». */
export function summary(c: Pick<CampaignRow, "accounts_count" | "size" | "span_text">): string {
  return `${countAr(c.size, POSTS)} · ${countAr(c.accounts_count, ACCOUNTS)} · خلال ${c.span_text}`;
}

/** التشابه نسبةً مئوية: 0.83 ← «83٪». */
export const pct = (x: number) => `${Math.round(Math.max(0, Math.min(1, x)) * 100)}٪`;

const KIND_AR: Record<string, string> = { social: "منصات التواصل", telegram: "تيليغرام", rss: "مواقع إخبارية", sitemap: "مواقع إخبارية", page: "مواقع إخبارية",
  youtube: "يوتيوب", gdelt: "أخبار عالمية", manual: "مُدخل يدويًا" };

/** من أين جاءت المنشورات، بلا تكرار: «منصات التواصل، مواقع إخبارية». */
export function kindsAr(kinds: string[]): string {
  return Array.from(new Set(kinds.map((k) => KIND_AR[k] ?? "مصادر أخرى"))).join("، ");
}

/** النافذة بالساعات بكلمات: 6 ← «6 ساعات». */
export function hoursAr(h: number): string {
  return countAr(h, { one: "ساعة", two: "ساعتان", few: "ساعات", many: "ساعة", fem: true });
}
