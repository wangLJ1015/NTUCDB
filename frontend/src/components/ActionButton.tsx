// 直接執行的動作按鈕（不開確認視窗）：送出中顯示狀態並停用，避免重複送出（藍圖 3.0.14 UI-14）。
import { useRef, useState, type ReactNode } from "react";

interface ActionButtonProps {
  children: ReactNode;
  pendingLabel?: string;
  primary?: boolean;
  disabled?: boolean;
  onClick: () => Promise<unknown>;
}

export function ActionButton({ children, pendingLabel = "處理中…", primary = false, disabled = false, onClick }: ActionButtonProps) {
  const [pending, setPending] = useState(false);
  // 同一次渲染內連點兩下時 state 還沒更新，用 ref 擋第二次
  const running = useRef(false);
  const run = async () => {
    if (running.current) return;
    running.current = true;
    setPending(true);
    try {
      await onClick();
    } finally {
      running.current = false;
      setPending(false);
    }
  };
  return (
    <button type="button" className={primary ? "button-primary" : "button-secondary"} disabled={disabled || pending} aria-busy={pending || undefined} onClick={() => void run()}>
      {pending ? pendingLabel : children}
    </button>
  );
}
