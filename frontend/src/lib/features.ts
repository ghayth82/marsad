// «الإدارة ← المزايا» (E5): ما أطفأه المدير يختفي من القائمة والروابط والأزرار. الخادم يرفضه أيضًا، فهذا للعرض وحده.
import { useSession } from "../session";

export const pathHidden = (hidden: readonly string[], path: string) => hidden.some((p) => path === p || path.startsWith(p + "/"));

export function useFeatures() {
  const { me } = useSession();
  const off = me?.access.features_off ?? [];
  const hidden = me?.access.features_hidden ?? [];
  return { on: (key: string) => !off.includes(key), shown: (path: string) => !pathHidden(hidden, path) };
}
