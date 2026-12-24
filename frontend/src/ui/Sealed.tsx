// البصمة الرقمية (SHA-256) بلغة الصحفي: «✓ النسخة مختومة ببصمة»، والرقم الطويل خلف «تفاصيل» لمن يحتاجه.
export function Sealed({ hash, what = "النسخة" }: { hash: string | null | undefined; what?: string }) {
  if (!hash) return null;
  return (
    <details className="sealed">
      <summary title="البصمة تثبت أن الملف لم يتغيّر منذ حفظه">✓ {what} مختومة ببصمة <span className="mu">(تفاصيل)</span></summary>
      <bdi dir="ltr" className="path-ltr">SHA-256 {hash}</bdi>
    </details>
  );
}
