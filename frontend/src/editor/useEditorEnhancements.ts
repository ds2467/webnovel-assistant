import { useCallback, useState } from "react";
import {
  loadEditorEnhancements,
  saveEditorEnhancements,
  type EditorEnhancements,
} from "./enhance";

/** Local state + persistence for the editor enhancement toggles. */
export function useEditorEnhancements(): [
  EditorEnhancements,
  (patch: Partial<EditorEnhancements>) => void,
] {
  const [settings, setSettings] = useState<EditorEnhancements>(() => loadEditorEnhancements());
  const update = useCallback((patch: Partial<EditorEnhancements>) => {
    setSettings((previous) => {
      const next = { ...previous, ...patch };
      saveEditorEnhancements(next);
      return next;
    });
  }, []);
  return [settings, update];
}
