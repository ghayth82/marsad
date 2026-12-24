// حقل كلمة مرور أو مفتاح مع زر «إظهار» (لمن يصعب عليه الكتابة دون رؤية ما كتب). الحالة تُعلن لقارئ الشاشة.
import { useLayoutEffect, useRef, useState, type InputHTMLAttributes } from "react";

export function PasswordInput(props: Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  const [show, setShow] = useState(false);
  const [name, setName] = useState<string | undefined>(undefined);
  const ref = useRef<HTMLInputElement>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const { style, ...rest } = props;
  // الحقل داخل <label>: اسمه نص التسمية دون كلمة الزر، فلا يُقرأ «كلمة المرور إظهار»
  useLayoutEffect(() => {
    if (props["aria-label"] || props["aria-labelledby"]) return;
    const lab = ref.current?.closest("label");
    if (!lab) return;
    let t = "";
    lab.childNodes.forEach((n) => { if (!(n as HTMLElement).classList?.contains("pw-wrap")) t += n.textContent ?? ""; });
    setName(t.trim() || undefined);
  }, [props]);
  return (
    <span className="pw-wrap" style={style}>
      <input ref={ref} aria-label={name} {...rest} type={show ? "text" : "password"} />
      <button ref={btn} type="button" className="pw-eye" aria-pressed={show} aria-label={show ? "إخفاء ما كُتب" : "إظهار ما كُتب"}
        onClick={() => setShow(!show)} disabled={props.disabled}>{show ? "إخفاء" : "إظهار"}</button>
    </span>
  );
}
