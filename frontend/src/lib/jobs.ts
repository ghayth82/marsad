// الاستيراد الكبير في الخلفية: الخادم يعيد {job} فورًا، والواجهة تسأل /api/jobs/{id} وتعرض «جارٍ الاستيراد: 40%».
import { api } from "../api";
import { countAr, W } from "./i18n";

export type Job<T = unknown> = { job?: string; id: string; status: "running" | "done" | "error"; percent?: number; done?: number; total?: number;
  result?: T | null; error?: string; title?: string };

export const isJob = (x: unknown): x is Job => !!x && typeof x === "object" && typeof (x as Job).job === "string" && "status" in (x as object);

/** نص التقدّم: «جارٍ الاستيراد: 40%» أو «جارٍ الاستيراد: 12,000 صف» حين لا يُعرف العدد الكلي. */
export function progressText(j: Job): string {
  if (j.total) return `جارٍ الاستيراد: ${Math.max(0, Math.min(99, j.percent ?? 0))}%`;
  if (j.done) return `جارٍ الاستيراد: ${countAr(j.done, W.row)}`;
  return "جارٍ الاستيراد…";
}

/** يرسل الطلب؛ إن عاد مهمة خلفية ينتظرها (ويستدعي onProgress) ثم يعيد نتيجتها، وإلا يعيد الرد كما هو. */
export async function withJob<T>(first: T | Job<T>, onProgress: (text: string) => void, everyMs = 1000): Promise<T> {
  if (!isJob(first)) return first as T;
  let j: Job<T> = first as Job<T>;
  onProgress(progressText(j));
  for (;;) {
    if (j.status === "done") return j.result as T;
    if (j.status === "error") throw new Error(j.error || "تعذّر إكمال الاستيراد.");
    await new Promise((r) => setTimeout(r, everyMs));
    try { j = { ...(await api<Job<T>>(`/api/jobs/${first.job}`)), job: first.job }; }
    catch { /* انقطاع عابر: نحاول ثانية */ }
    onProgress(progressText(j));
  }
}
