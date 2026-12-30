/**
 * Typewriter scrolling helpers: measure the caret's real pixel line top inside a
 * textarea (accounting for soft wrapping) and keep that line near mid-screen.
 */
const MIRROR_PROPS = [
  "font-family",
  "font-size",
  "font-weight",
  "font-style",
  "line-height",
  "letter-spacing",
  "text-transform",
  "padding-top",
  "padding-right",
  "padding-bottom",
  "padding-left",
  "border-top-width",
  "border-right-width",
  "border-bottom-width",
  "border-left-width",
  "box-sizing",
] as const;

export const TYPEWRITER_RATIO = 0.42;

interface MirrorState {
  element: HTMLDivElement;
  marker: HTMLSpanElement;
}

let mirrorState: MirrorState | null = null;

/** Pure scroll target calculation; exported for deterministic unit tests. */
export function computeTypewriterScrollTop(
  caretTop: number,
  clientHeight: number,
  scrollHeight: number,
  ratio = TYPEWRITER_RATIO,
): number {
  if (!Number.isFinite(caretTop) || clientHeight <= 0) return 0;
  const max = Math.max(0, scrollHeight - clientHeight);
  const offset = caretTop - clientHeight * Math.min(0.9, Math.max(0.1, ratio));
  return Math.round(Math.max(0, Math.min(max, offset)));
}

function ensureMirror(): MirrorState {
  if (mirrorState) return mirrorState;
  const element = document.createElement("div");
  const style = element.style;
  style.position = "absolute";
  style.top = "0";
  style.left = "-9999px";
  style.visibility = "hidden";
  style.pointerEvents = "none";
  style.whiteSpace = "pre-wrap";
  style.overflowWrap = "break-word";
  style.wordBreak = "normal";
  const marker = document.createElement("span");
  marker.textContent = "\u200b";
  mirrorState = { element, marker };
  return mirrorState;
}

/**
 * Return the caret's vertical offset in pixels from the textarea's inner top,
 * or null when layout is unavailable (zero width, e.g. jsdom / hidden view).
 */
export function measureCaretTop(textarea: HTMLTextAreaElement, position: number): number | null {
  if (typeof document === "undefined" || !textarea || textarea.clientWidth <= 0) return null;
  const computed = window.getComputedStyle(textarea);
  const state = ensureMirror();
  if (!state.element.isConnected) document.body.appendChild(state.element);
  const style = state.element.style;
  for (const prop of MIRROR_PROPS) style.setProperty(prop, computed.getPropertyValue(prop));
  style.width = `${textarea.clientWidth}px`;
  style.whiteSpace = "pre-wrap";
  style.overflowWrap = "break-word";
  style.wordBreak = "normal";
  style.height = "auto";
  const clamped = Math.max(0, Math.min(position, textarea.value.length));
  state.element.textContent = textarea.value.slice(0, clamped);
  state.element.appendChild(state.marker);
  return state.marker.offsetTop;
}

/** Reset the cached mirror between tests or after DOM teardown. */
export function resetTypewriterMirror(): void {
  mirrorState?.element.remove();
  mirrorState = null;
}
