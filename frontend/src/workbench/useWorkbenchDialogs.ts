import { useCallback, useState } from "react";
import type { RewriteAction } from "../types";
import type { BibleView } from "../components/BiblePanel";
import type { SelectionTarget } from "../components/SelectionRewriteDialog";
import type { ToolKey } from "../scope";

/** Modal/dialog visibility and small related drafts owned by Workbench. */
export function useWorkbenchDialogs(
  clearToolError: () => void,
) {
  const [statsOpen, setStatsOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [backupOpen, setBackupOpen] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [bibleOpen, setBibleOpen] = useState(false);
  const [bibleView, setBibleView] = useState<BibleView>("all");
  const [memoOpen, setMemoOpen] = useState(false);
  const [memoPreview, setMemoPreview] = useState("");
  const [emergenceOpen, setEmergenceOpen] = useState(false);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [toolsInitialTool, setToolsInitialTool] = useState<ToolKey | undefined>(undefined);
  const [toolsLeftSnapshot, setToolsLeftSnapshot] = useState<string | null>(null);
  const [complianceOpen, setComplianceOpen] = useState(false);
  const [complianceTab, setComplianceTab] = useState<"check" | "format">("check");
  const [rewriteDialog, setRewriteDialog] = useState<{ action: RewriteAction; selection: SelectionTarget } | null>(null);
  const [wrapupOpen, setWrapupOpen] = useState(false);
  const [wrapupBusy, setWrapupBusy] = useState(false);
  const [wrapupNote, setWrapupNote] = useState("");

  const openBible = useCallback((view: BibleView = "all") => {
    setBibleView(view);
    setBibleOpen(true);
  }, []);

  const openCompliance = useCallback((tab: "check" | "format") => {
    clearToolError();
    setComplianceTab(tab);
    setComplianceOpen(true);
  }, [clearToolError]);

  const openTools = useCallback(() => {
    setToolsInitialTool(undefined);
    setToolsLeftSnapshot(null);
    setToolsOpen(true);
  }, []);

  const closeTools = useCallback(() => {
    setToolsOpen(false);
    setToolsInitialTool(undefined);
    setToolsLeftSnapshot(null);
  }, []);

  return {
    statsOpen, setStatsOpen,
    exportOpen, setExportOpen,
    backupOpen, setBackupOpen,
    archiveOpen, setArchiveOpen,
    bibleOpen, setBibleOpen, bibleView, setBibleView, openBible,
    memoOpen, setMemoOpen, memoPreview, setMemoPreview,
    emergenceOpen, setEmergenceOpen,
    outlineOpen, setOutlineOpen,
    toolsOpen, setToolsOpen, toolsInitialTool, setToolsInitialTool,
    toolsLeftSnapshot, setToolsLeftSnapshot, openTools, closeTools,
    complianceOpen, setComplianceOpen, complianceTab, setComplianceTab, openCompliance,
    rewriteDialog, setRewriteDialog,
    wrapupOpen, setWrapupOpen, wrapupBusy, setWrapupBusy, wrapupNote, setWrapupNote,
  };
}