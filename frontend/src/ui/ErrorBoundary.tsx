// حدود الأخطاء: ملف صفحة لم يصل (3G انقطع لحظة، أو تحديث الخادم وتبويب مفتوح) أو عطل في صفحة لا يترك شاشة بيضاء
// بلا قائمة: تبقى القائمة والرأس، وتظهر «تعذّر تحميل هذه الصفحة» مع «أعد المحاولة» (تجلب الملف من جديد).
import { Component, type ReactNode } from "react";
import { isChunkError } from "../lib/chunkRetry";

type P = { children: ReactNode; onRetry?: () => void; resetKey?: string };
type S = { error: unknown };

export class ErrorBoundary extends Component<P, S> {
  state: S = { error: null };

  static getDerivedStateFromError(error: unknown): S {
    return { error };
  }

  componentDidUpdate(prev: P) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });  // صفحة أخرى
  }

  retry = () => {
    this.props.onRetry?.();
    this.setState({ error: null });
  };

  render() {
    const e = this.state.error;
    if (!e) return this.props.children;
    const chunk = isChunkError(e);
    return (
      <section className="card" role="alert" data-error-boundary style={{ maxWidth: 640 }}>
        <h2>{chunk ? "تعذّر تحميل هذه الصفحة" : "حدث خطأ في هذه الصفحة"}</h2>
        <span className="mu">{chunk
          ? "لم يصل ملف الصفحة (الاتصال ضعيف أو انقطع لحظة، أو حُدّث البرنامج). ما كتبته في الصفحات الأخرى لم يضع."
          : "الصفحات الأخرى تعمل. أعد المحاولة؛ إن تكرر فنزّل ملف التشخيص من «صحة النظام» وأرسله للمسؤول."}</span>
        <div className="row" style={{ gap: 8 }}>
          <button type="button" className="btn pri" onClick={this.retry}>أعد المحاولة</button>
          {chunk && <button type="button" className="btn" onClick={() => location.reload()}>أعد فتح البرنامج</button>}
        </div>
      </section>
    );
  }
}
