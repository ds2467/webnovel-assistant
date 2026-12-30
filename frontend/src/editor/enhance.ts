/** Editor enhancement toggles persisted locally (highlight / markdown split / paragraph focus / HUD). */
export interface EditorEnhancements {
  highlight: boolean;
  markdown: boolean;
  paragraphFocus: boolean;
  wordHud: boolean;
}

export const EDITOR_ENHANCE_KEY = "shimo:editor-enhance";

export const DEFAULT_EDITOR_ENHANCEMENTS: EditorEnhancements = {
  highlight: true,
  markdown: false,
  paragraphFocus: false,
  wordHud: true,
};

export function loadEditorEnhancements(): EditorEnhancements {
  try {
    const raw = window.localStorage.getItem(EDITOR_ENHANCE_KEY);
    if (!raw) return { ...DEFAULT_EDITOR_ENHANCEMENTS };
    const parsed = JSON.parse(raw) as Partial<EditorEnhancements>;
    return {
      highlight: typeof parsed.highlight === "boolean" ? parsed.highlight : DEFAULT_EDITOR_ENHANCEMENTS.highlight,
      markdown: typeof parsed.markdown === "boolean" ? parsed.markdown : DEFAULT_EDITOR_ENHANCEMENTS.markdown,
      paragraphFocus: typeof parsed.paragraphFocus === "boolean"
        ? parsed.paragraphFocus : DEFAULT_EDITOR_ENHANCEMENTS.paragraphFocus,
      wordHud: typeof parsed.wordHud === "boolean" ? parsed.wordHud : DEFAULT_EDITOR_ENHANCEMENTS.wordHud,
    };
  } catch {
    return { ...DEFAULT_EDITOR_ENHANCEMENTS };
  }
}

export function saveEditorEnhancements(settings: EditorEnhancements): void {
  try {
    window.localStorage.setItem(EDITOR_ENHANCE_KEY, JSON.stringify(settings));
  } catch {
    // Private mode or quota errors must never block writing.
  }
}
