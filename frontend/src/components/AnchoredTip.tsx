import {
  useCallback, useLayoutEffect, useRef, useState,
  type CSSProperties, type ReactNode, type RefObject,
} from "react";
import { createPortal } from "react-dom";

/**
 * 浮层说明：挂到 document.body 并用 fixed 定位，避免被表格/右栏的
 * overflow 容器裁掉；同时按视口边界翻转和夹紧位置。
 */
export function useAnchoredTip() {
  const anchorRef = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const show = useCallback(() => setOpen(true), []);
  const hide = useCallback(() => setOpen(false), []);
  return { anchorRef, open, show, hide };
}

interface AnchoredTipProps {
  id: string;
  open: boolean;
  anchorRef: RefObject<HTMLElement>;
  className?: string;
  children: ReactNode;
}

const GAP = 6;
const VIEWPORT_MARGIN = 8;

export function AnchoredTip({
  id, open, anchorRef, className, children,
}: AnchoredTipProps) {
  const tipRef = useRef<HTMLSpanElement>(null);
  const [style, setStyle] = useState<CSSProperties>({
    position: "fixed", left: 0, top: 0, visibility: "hidden",
  });

  const place = useCallback(() => {
    const anchor = anchorRef.current;
    const tip = tipRef.current;
    if (!anchor || !tip) return;
    const rect = anchor.getBoundingClientRect();
    const tipRect = tip.getBoundingClientRect();
    const viewportWidth = window.innerWidth;
    const viewportHeight = window.innerHeight;
    const maxLeft = Math.max(VIEWPORT_MARGIN, viewportWidth - tipRect.width - VIEWPORT_MARGIN);
    const left = Math.min(Math.max(rect.left, VIEWPORT_MARGIN), maxLeft);
    let top = rect.bottom + GAP;
    if (top + tipRect.height > viewportHeight - VIEWPORT_MARGIN) {
      const above = rect.top - GAP - tipRect.height;
      top = above >= VIEWPORT_MARGIN
        ? above
        : Math.max(VIEWPORT_MARGIN, viewportHeight - tipRect.height - VIEWPORT_MARGIN);
    }
    setStyle({ position: "fixed", left, top, visibility: "visible" });
  }, [anchorRef]);

  useLayoutEffect(() => {
    if (!open) return;
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => {
      window.removeEventListener("scroll", place, true);
      window.removeEventListener("resize", place);
    };
  }, [open, place]);

  if (!open) return null;
  return createPortal(
    <span ref={tipRef} id={id} role="tooltip" className={className} style={style}>
      {children}
    </span>,
    document.body,
  );
}
