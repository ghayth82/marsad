// إشعار داخل الصفحة بأن بيانات تغيّرت (مصدر أُضيف، ادّعاء سُجّل، ملف فُحص): البطاقات و«ابدأ من هنا» تعيد التحميل.
export const DATA_CHANGED = "marsad:data-changed";

export const dataChanged = () => dispatchEvent(new Event(DATA_CHANGED));
