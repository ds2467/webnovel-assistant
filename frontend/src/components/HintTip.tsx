import type { ReactNode } from "react";

interface HintTipProps {
  children: ReactNode;
  /** 收起状态显示的短标签，默认「说明」。 */
  label?: string;
  className?: string;
}

/**
 * 右栏说明文字悬浮提示：默认只显示紧凑标签，
 * 鼠标悬停或键盘聚焦时再展开完整说明，避免面板被大段介绍文字占满。
 */
export function HintTip({ children, label = "说明", className }: HintTipProps) {
  return (
    <span className={`hint-tip${className ? ` ${className}` : ""}`} tabIndex={0}>
      <span className="hint-tip-trigger">{label}</span>
      <span className="hint-tip-bubble" role="tooltip">{children}</span>
    </span>
  );
}