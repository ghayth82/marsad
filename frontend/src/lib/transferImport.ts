// متابعة فتح «ملف النقل» دون جلسة: الاستيراد يبدّل الحسابات وينهي الجلسات، فلا تُسأل /api/jobs (تحتاج جلسة).
import { api } from "../api";
import { type Job } from "./jobs";

export type ImportResult = { records: number; files: number; from: string; warnings: string[]; safety_copy?: string };

/** متابعة فتح ملف النقل دون جلسة (الاستيراد يبدّل الحسابات وينهي الجلسات). */
export async function waitImport(first: Job<ImportResult>, onText: (t: string) => void): Promise<ImportResult> {
  let j = first;
  for (;;) {
    if (j.status === "done") return j.result as ImportResult;
    if (j.status === "error") throw new Error(j.error || "تعذّر فتح ملف النقل.");
    onText("يُفتح ملف النقل… قد يستغرق دقائق لملف كبير. لا تغلق الصفحة.");
    await new Promise((r) => setTimeout(r, 1500));
    try { j = { ...(await api<Job<ImportResult>>(`/api/transfer-import/${first.job}`)), job: first.job }; } catch { /* انقطاع عابر */ }
  }
}

