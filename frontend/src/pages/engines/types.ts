import type { Est } from "../../components/Estimate";
export type EngineT = {
  id: number; name: string; provider: string; provider_label: string; model: string; base_url: string;
  local: boolean; has_key: boolean; key_hint: string; price_in: number | null; price_out: number | null;
  /** catalog: من قائمة الأسعار العامة (بتاريخ price_date)؛ manual: أدخلها المدير */
  price_source?: "catalog" | "manual" | "local" | ""; price_date?: string;
  limits?: { context: number | null; output: number | null; source: string };
  context_limit?: number | null; output_limit?: number | null;
  monthly_limit_usd: number | null; effective_limit_usd: number | null; spent_usd: number; enabled: boolean;
  agreement: number | null; decisions: number; options: Record<string, unknown>;
};
export type EngineSettings = {
  mode: "single" | "multi"; default_engine_id: number | null; task_engines: Record<string, number>;
  multi_engine_ids: number[]; merge_engine_id: number | null; default_limit_usd: number; enabled: boolean;
};
export type Accuracy = { engine: string; task: string; task_name: string; agree: number; total: number; rate: number | null };
/** حالة المساعد بصياغة واحدة في كل الشاشات: يعمل، أو متوقف، أو «غير جاهز: لم تُختر خدمة بعد» (يحتاج إعدادًا). */
export type AssistantState = "ready" | "off" | "setup";
export const ASSISTANT_SETUP = "غير جاهز: لم تُختر خدمة بعد";
/** سبب «يحتاج إعدادًا» بدقة: لا خدمة مختارة، أو خدمات موجودة كلها موقوفة. */
export function setupReason(engines: { enabled: boolean }[]): string {
  return engines.length && engines.every((e) => !e.enabled) ? "غير جاهز: كل المحركات موقوفة" : ASSISTANT_SETUP;
}
export const ASSISTANT_PILL: Record<AssistantState, [string, string]> = { ready: ["p-ok", "يعمل"], off: ["p-n", "متوقف"], setup: ["p-warn", "يحتاج إعدادًا"] };
export function assistantState(d: { settings?: { enabled?: boolean }; engines: { enabled: boolean; local?: boolean; has_key?: boolean; provider?: string }[] }): AssistantState {
  if (d.settings && d.settings.enabled === false) return "off";
  return d.engines.some((e) => e.enabled && (e.local || e.has_key || e.provider === "fake")) ? "ready" : "setup";
}

export type EnginesPayload = { engines: EngineT[]; settings: EngineSettings; accuracy: Accuracy[] };

export type Verdict = { label: string; evidence: string; reasoning: string; items: { type: string; value: string }[] };
export type Claims = { claims: { text: string; speaker: string; type: string }[] };
export type Summary = { summary: string; points: string[] };
export type Output = Partial<Verdict & Claims & Summary>;

export type Run = {
  id: number; engine_id: number | null; engine: string; status: "ok" | "error" | "invalid" | "limit"; error: string;
  output: Output | null; model: string; model_version: string; prompt: string; input_tokens: number; output_tokens: number;
  /** null لمن لا يدير المحركات (الكلفة لا تظهر للصحفي) */
  cost_usd: number | null; duration_ms: number;
  /** عدد المحاولات مع المزوّد (1 = دون إعادة)، و«أعيدت المحاولة N مرات» */
  attempts?: number; retries_text?: string;
  glossary?: { kind: string; term: string; expected: string; why: string }[]; glossary_text?: string;
};
export type Merge = {
  id: number; engine: string; status: string; error: string; cost_usd: number | null; created_at: string;
  output: { final: Output; attribution: { point: string; engines: string[] }[];
    disagreements: { topic: string; positions: Record<string, string>; suggested: string; why: string }[] } | null;
};
export type Item = { text: string; engines: string[]; agreed: boolean; share: string; data: Record<string, string> };
export type Batch = {
  id: number; task: string; task_name: string; input: { claim?: string; text?: string }; mode: string;
  status: "pending" | "running" | "done"; created_at: string; runs: Run[]; merges: Merge[];
  comparison: { engines: number; succeeded: number; votes?: Record<string, number>; agreement?: number;
    suggested?: string | null; evidence?: Record<string, string>; unanimous?: boolean;
    disagreement?: "none" | "minor" | "major"; items?: Item[] };
  total_cost_usd: number | null;
  /** درجة الثقة في اقتراح الحكم مع أسبابها (marsad/estimates.py) */
  confidence?: Est | null;
  /** أثناء التشغيل: «ينتظر المزوّد… (المحاولة 3 من 10)» لكل محرك يُعاد معه */
  waiting?: { engine: string; attempt: number; total: number; kind: string; text: string }[];
  decision: { output: Output; source: string; note: string; decided_by: number; decided_at: string } | null;
};

/** المهام بأسماء يفهمها غير التقني (المفتاح كما في الخادم). */
export const TASKS = [
  { key: "classify_verdict", name: "هل هذه الشائعة صحيحة؟", short: "اقتراح حكم على شائعة" },
  { key: "extract_claims", name: "استخرج الشائعات من نص", short: "استخراج الشائعات" },
  { key: "summarize", name: "لخّص نصًا", short: "تلخيص" },
] as const;
export const taskName = (k: string) => TASKS.find((t) => t.key === k)?.short ?? k;

/** للمدير فقط: «نحو 0.015 دولار». */
export const money = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v.toFixed(v < 1 ? 3 : 2)} $`);
export const moneyAr = (v: number | null | undefined) =>
  v === null || v === undefined ? "" : v === 0 ? "مجاني" : v < 0.01 ? "أقل من سنت واحد" : `نحو ${v.toFixed(2)} دولار`;
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}٪`);
