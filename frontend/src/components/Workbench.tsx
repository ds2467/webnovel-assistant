import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import { useChapterEditor } from "../editor/useChapterEditor";
import type { BackupStatus, CandidateMode, CandidateView, Project, Snapshot } from "../types";
import { RELEASE_SCOPE } from "../scope";
import { useAssistantRail, type RailTab } from "../useAssistantRail";
import { ArchivePanel } from "./ArchivePanel";
import { AssistantActionBar } from "./AssistantActionBar";
import { BackupDialog } from "./BackupDialog";
import { BiblePanel } from "./BiblePanel";
import { ChapterSidebar } from "./ChapterSidebar";
import { EditorNotice } from "./EditorNotice";
import { ExportDialog } from "./ExportDialog";
import { Icon } from "./Icon";
import { OutlinePanel } from "./OutlinePanel";
import { S1ToolsPanel } from "./S1ToolsPanel";
import { StatusSidebar } from "./StatusSidebar";
import { WrapUpDialog } from "./WrapUpDialog";

interface WorkbenchProps {
  api: WorkbenchApi;
  project: Project;
  readOnly?: boolean;
  readOnlyReasons?: string[];
  onRefreshSession?: () => Promise<void>;
  onSelectDirectory: () => Promise<string | null>;
  onOpenProject?: (root: string, name: string) => Promise<boolean>;
}

/** Connect project navigation and the chapter editor as one durable workflow. */
export function Workbench({
  api, project, readOnly = false, readOnlyReasons = [], onRefreshSession,
  onSelectDirectory, onOpenProject,
}: WorkbenchProps) {
  const [chapters, setChapters] = useState<Awaited<ReturnType<WorkbenchApi["listChapters"]>>>([]);
  const [exportOpen, setExportOpen] = useState(false);
  const [backupOpen, setBackupOpen] = useState(false);
  const [backupStatus, setBackupStatus] = useState<BackupStatus | null>(null);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [bibleOpen, setBibleOpen] = useState(false);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [toolsOpen, setToolsOpen] = useState(false);
  const [wrapupOpen, setWrapupOpen] = useState(false);
  const [wrapupBusy, setWrapupBusy] = useState(false);
  const [wrapupNote, setWrapupNote] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rightOpen, setRightOpen] = useState(true);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [navigationBusy, setNavigationBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [snapshotLoading, setSnapshotLoading] = useState(false);
  const [snapshotError, setSnapshotError] = useState("");
  const [candidates, setCandidates] = useState<CandidateView[]>([]);
  const [candidateLoading, setCandidateLoading] = useState(false);
  const [candidateError, setCandidateError] = useState("");
  const [candidateBusy, setCandidateBusy] = useState(false);
  const adoptionBases = useRef<Record<string, string>>({});
  const [reloadNonce, setReloadNonce] = useState(0);
  const [railDragging, setRailDragging] = useState(false);
  const railDragStart = useRef<{ x: number; width: number } | null>(null);
  const railAvailable: readonly RailTab[] = useMemo(
    () => ([
      ...(RELEASE_SCOPE.tools.materials ? ["materials" as const] : []),
      ...(RELEASE_SCOPE.tools.continue ? ["continue" as const] : []),
      ...(RELEASE_SCOPE.tools.review ? ["review" as const] : []),
      ...(RELEASE_SCOPE.tools.outline ? ["outline" as const] : []),
      ...(RELEASE_SCOPE.tools.deflavor ? ["deflavor" as const] : []),
      ...(RELEASE_SCOPE.tools.draft ? ["draft" as const] : []),
    ]),
    [],
  );
  const rail = useAssistantRail(railAvailable);
  const selected = useMemo(() => chapters.find((item) => item.id === selectedId) ?? null, [chapters, selectedId]);
  const recoveryChapterCount = useMemo(
    () => chapters.filter((item) => item.hasRecoveryCandidate).length,
    [chapters],
  );
  const editor = useChapterEditor({
    api, projectId: project.projectId, chapter: selected, reloadNonce, projectReadOnly: readOnly,
  });

  // 顶部动作药丸只切换工作面并确保右栏展开；再次点击已激活的药丸不收起，避免误关面板。
  const selectRailTab = useCallback((tab: RailTab) => {
    rail.select(tab);
    setRightOpen(true);
  }, [rail.select]);

  // 右栏宽度拖拽：向左拖增宽（起始宽 + 起始X - 当前X），夹紧由 hook 负责。
  const onRailResizeStart = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    railDragStart.current = { x: event.clientX, width: rail.width };
    setRailDragging(true);
    const target = event.currentTarget;
    target.setPointerCapture?.(event.pointerId);
  }, [rail.width]);

  useEffect(() => {
    if (!railDragging) return;
    const onMove = (event: PointerEvent) => {
      if (!railDragStart.current) return;
      rail.resize(railDragStart.current.width + railDragStart.current.x - event.clientX);
    };
    const onUp = () => {
      railDragStart.current = null;
      setRailDragging(false);
      rail.persist();
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, [railDragging, rail]);

  const refreshBackupStatus = useCallback(async () => {
    if (!RELEASE_SCOPE.backups) return;
    try {
      setBackupStatus(await api.getBackupStatus(project.projectId));
    } catch {
      // 备份状态只是提示信息，读取失败不应阻塞写作主链路。
    }
  }, [api, project.projectId]);

  useEffect(() => {
    void refreshBackupStatus();
  }, [refreshBackupStatus]);

  const refreshSnapshots = useCallback(async (chapterId: string) => {
    setSnapshotLoading(true);
    try {
      setSnapshots(await api.listSnapshots(project.projectId, chapterId));
      setSnapshotError("");
    } catch {
      setSnapshotError("快照列表读取失败。");
    } finally {
      setSnapshotLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => {
    if (!RELEASE_SCOPE.snapshots) return;
    if (!selectedId) { setSnapshots([]); return; }
    void refreshSnapshots(selectedId);
  }, [refreshSnapshots, selectedId]);

  const refreshCandidates = useCallback(async (chapterId: string) => {
    setCandidateLoading(true);
    try {
      setCandidates(await api.listCandidates(project.projectId, chapterId));
      setCandidateError("");
    } catch {
      setCandidateError("候选列表读取失败。");
    } finally {
      setCandidateLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => {
    if (!selectedId) { setCandidates([]); return; }
    void refreshCandidates(selectedId);
  }, [refreshCandidates, selectedId]);

  // Saving changes the chapter file hash, so pending candidates may become stale.
  useEffect(() => {
    if (!selectedId || !["clean", "saved"].includes(editor.status)) return;
    void refreshCandidates(selectedId);
  }, [editor.status, selectedId, refreshCandidates]);

  const saveBeforeExternalAction = async () => {
    if (navigationBusy) return false;
    setNavigationBusy(true);
    try {
      return await editor.save();
    } finally {
      setNavigationBusy(false);
    }
  };

  const openRestoredProject = async (destination: string) => {
    if (!onOpenProject || !await saveBeforeExternalAction()) return false;
    return onOpenProject(destination, project.name);
  };

  const createSnapshot = async (reason: string) => {
    if (!selected || editor.readOnly || navigationBusy || snapshotLoading) return;
    setNavigationBusy(true);
    setSnapshotLoading(true);
    setSnapshotError("");
    try {
      if (!await editor.save()) {
        setSnapshotError("正文尚未安全保存，未创建快照。");
        return;
      }
      await api.createSnapshot(project.projectId, selected.id, reason);
      await refreshSnapshots(selected.id);
    } catch {
      setSnapshotError("快照创建失败，请检查本地书库后重试。");
    } finally {
      setSnapshotLoading(false);
      setNavigationBusy(false);
    }
  };

  const rollbackSnapshot = async (snapshotId: string) => {
    if (!selected || rollbackDisabled || navigationBusy || snapshotLoading) return;
    setNavigationBusy(true);
    setSnapshotLoading(true);
    setSnapshotError("");
    try {
      await api.rollbackSnapshot(project.projectId, snapshotId, editor.fileHash);
      setReloadNonce((value) => value + 1);
      await refreshSnapshots(selected.id);
    } catch (error) {
      setSnapshotError(error instanceof ApiError && error.status === 409
        ? "回滚失败，当前版本已变化或存在待恢复内容。"
        : "回滚失败，请检查本地书库后重试。");
    } finally {
      setSnapshotLoading(false);
      setNavigationBusy(false);
    }
  };
  const rollbackDisabled = editor.readOnly || !["clean", "saved"].includes(editor.status) || !editor.fileHash;

  // A9: suggestions live in the candidate inbox; only an explicit adoption writes.
  const createCandidate = async (title: string, text: string): Promise<boolean> => {
    if (!selected || editor.readOnly || candidateBusy) return false;
    setCandidateBusy(true);
    setCandidateError("");
    try {
      // Bind the candidate to the latest saved version so it is not stale at birth.
      if (!["clean", "saved", "recovery"].includes(editor.status) && !await editor.save()) {
        setCandidateError("正文尚未安全保存，未存入候选。");
        return false;
      }
      await api.createCandidate(project.projectId, selected.id, { title, text, source: "manual" });
      await refreshCandidates(selected.id);
      return true;
    } catch (error) {
      setCandidateError(candidateErrorMessage(error, "存入候选失败"));
      return false;
    } finally {
      setCandidateBusy(false);
    }
  };

  const adoptCandidate = async (candidateId: string, mode: CandidateMode) => {
    if (!selected || rollbackDisabled || candidateBusy) return;
    setCandidateBusy(true);
    setCandidateError("");
    adoptionBases.current[candidateId] = editor.body;
    try {
      await api.adoptCandidate(
        project.projectId, selected.id, candidateId, mode, "确认采纳", editor.fileHash,
      );
      setReloadNonce((value) => value + 1);
      await Promise.all([refreshCandidates(selected.id), refreshSnapshots(selected.id)]);
    } catch (error) {
      delete adoptionBases.current[candidateId];
      setCandidateError(candidateErrorMessage(error, "采纳候选失败"));
    } finally {
      setCandidateBusy(false);
    }
  };

  const dismissCandidate = async (candidateId: string) => {
    if (!selected || editor.readOnly || candidateBusy) return;
    setCandidateBusy(true);
    setCandidateError("");
    try {
      await api.dismissCandidate(project.projectId, selected.id, candidateId);
      await refreshCandidates(selected.id);
    } catch (error) {
      setCandidateError(candidateErrorMessage(error, "忽略候选失败"));
    } finally {
      setCandidateBusy(false);
    }
  };

  const rollbackCandidate = async (candidateId: string) => {
    if (!selected || rollbackDisabled || candidateBusy) return;
    setCandidateBusy(true);
    setCandidateError("");
    try {
      await api.rollbackCandidate(project.projectId, selected.id, candidateId, editor.fileHash);
      setReloadNonce((value) => value + 1);
      await Promise.all([refreshCandidates(selected.id), refreshSnapshots(selected.id)]);
    } catch (error) {
      setCandidateError(candidateErrorMessage(error, "回滚候选失败"));
    } finally {
      setCandidateBusy(false);
    }
  };

  // 收工是所有检查的汇总点：在这里保存、汇总，绝不打断正在打的字。
  const openWrapUp = async () => {
    if (navigationBusy || wrapupBusy) return;
    setWrapupBusy(true);
    setWrapupNote("");
    try {
      if (selected && !editor.readOnly && editor.status !== "recovery") {
        const saved = await editor.save();
        if (!saved) setWrapupNote("本章这次没有保存成功，下面只反映已经落盘的内容。");
      }
      setWrapupOpen(true);
    } catch {
      setWrapupNote("保存时出错了，下面只反映已经落盘的内容。");
      setWrapupOpen(true);
    } finally {
      setWrapupBusy(false);
    }
  };

  const refresh = useCallback(async () => {
    try {
      const items = await api.listChapters(project.projectId);
      setChapters(items);
      setSelectedId((current) => current && items.some((item) => item.id === current)
        ? current
        : (items.find((item) => item.hasRecoveryCandidate)?.id ?? items[0]?.id ?? null));
      setActionError("");
    } catch {
      setActionError("章节目录读取失败，请确认本地服务仍在运行。");
    } finally {
      setCatalogLoading(false);
    }
  }, [api, project.projectId]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!selectedId) return;
    setChapters((items) => items.map((item) => item.id === selectedId ? { ...item, wordCount: editor.wordCount } : item));
  }, [editor.wordCount, selectedId]);

  const selectChapter = async (chapterId: string) => {
    if (chapterId === selectedId || navigationBusy) return;
    setNavigationBusy(true);
    setActionError("");
    try {
      const canLeave = !selected
        || editor.status === "recovery"
        || editor.status === "conflict"
        || await editor.save();
      if (!canLeave) {
        setActionError("当前章节尚未安全保存，请先处理上方状态提示。");
        return;
      }
      // A conflicted chapter must not be left with an unreplayable log behind:
      // that log would turn the whole project read-only on the next open. Keep
      // the disk version, archive the draft, then move on.
      if (editor.status === "conflict") {
        await api.resolveConflict(project.projectId, selected!.id, "keep_disk");
        await refresh();
      }
      setSelectedId(chapterId);
    } catch {
      setActionError("冲突留档失败，请先在上方提示中处置后再切换章节。");
    } finally {
      setNavigationBusy(false);
    }
  };

  /** Resolve a conflict explicitly: keep the disk text or overwrite with the draft. */
  const resolveConflict = async (choice: "keep_disk" | "keep_memory") => {
    if (!selected || navigationBusy) return;
    setNavigationBusy(true);
    setActionError("");
    try {
      const fresh = await api.getChapter(project.projectId, selected.id);
      const result = await api.resolveConflict(
        project.projectId, selected.id, choice, fresh.fileHash,
      );
      setReloadNonce((value) => value + 1);
      await refresh();
      if (onRefreshSession && (readOnly || result.readOnly !== readOnly)) {
        await onRefreshSession();
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        setActionError("书库又发生了变化，请重新加载本章后再选择一次。");
      } else if (error instanceof ApiError && error.status === 422) {
        setActionError(error.message || "这一步没有生效，请重试。");
      } else {
        setActionError("冲突处置失败，请检查书库目录后重试。");
      }
    } finally {
      setNavigationBusy(false);
    }
  };

  const createChapter = async (title: string, volume: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected && editor.status !== "recovery" && !await editor.save()) return false;
      const record = await api.createChapter(project.projectId, title, volume);
      setChapters((items) => [...items, record.metadata]);
      setSelectedId(record.id);
      return true;
    } catch {
      setActionError("章节创建失败，请检查书库目录是否可写。");
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const renameChapter = async (chapterId: string, title: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected?.id === chapterId && !await editor.save()) return false;
      const fresh = await api.getChapter(project.projectId, chapterId);
      const record = await api.renameChapter(project.projectId, chapterId, title, fresh.fileHash);
      setChapters((items) => items.map((item) => item.id === chapterId ? record.metadata : item));
      if (selected?.id === chapterId) setReloadNonce((value) => value + 1);
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "章节重命名失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const deleteChapter = async (chapterId: string): Promise<boolean> => {
    if (navigationBusy || readOnly) return false;
    setNavigationBusy(true);
    setActionError("");
    try {
      if (selected?.id === chapterId && !await editor.save()) return false;
      const fresh = await api.getChapter(project.projectId, chapterId);
      await api.deleteChapter(project.projectId, chapterId, fresh.fileHash);
      await refresh();
      return true;
    } catch (error) {
      setActionError(actionErrorMessage(error, "章节删除失败"));
      return false;
    } finally {
      setNavigationBusy(false);
    }
  };

  const adoptRecovery = async () => {
    if (!await editor.adoptRecovery()) return;
    await refresh();
    if (!readOnly || !onRefreshSession) return;
    try {
      // Drain any in-flight edits before the server rotates all page tokens;
      // otherwise queued autosaves could fail with 401/403 after the refresh.
      await editor.save();
      await onRefreshSession();
    } catch {
      setActionError("恢复已保存，但会话状态刷新失败，请重新打开项目。");
    }
  };

  // P0-1 exit hatch: quarantine damaged recovery data with the required
  // confirmation, then reload the catalog, editor and session so the project
  // becomes writable without ever touching authoritative chapter bodies.
  const disposeInvalidRecovery = async () => {
    setNavigationBusy(true);
    setActionError("");
    try {
      await api.disposeRecovery(project.projectId, {
        confirmation: "确认丢弃恢复数据",
        chapterId: selectedId,
      });
      setReloadNonce((value) => value + 1);
      await refresh();
      if (onRefreshSession) {
        await editor.save();  // drain before token rotation
        await onRefreshSession();
      }
    } catch (error) {
      setActionError(error instanceof ApiError && error.status === 422
        ? "处置未生效，请确认后重试。"
        : "恢复数据处置失败，请检查本地书库后重试。");
    } finally {
      setNavigationBusy(false);
    }
  };

  const headerStatus = readOnly
    ? readOnlyReasons.length
      ? `只读保护已启用：${readOnlyReasons.join("、")}`
      : "只读保护已启用，可查看并处理恢复候选"
    : "本地书库已连接";

  return <div className="h-screen overflow-hidden bg-canvas text-ink">
    <header className="app-header">
      <div className="flex items-center gap-3"><span className="header-brand"><Icon name="book" /></span>
        <span className="text-sm font-semibold tracking-[0.16em]">拾墨</span><span className="header-divider" />
        <span className="max-w-64 truncate text-xs text-muted">{project.name}</span></div>
      <div className="header-acts">
        {RELEASE_SCOPE.bible && <button type="button" className="header-act"
          onClick={() => setBibleOpen(true)}>查设定<kbd>⌃K</kbd></button>}
        {RELEASE_SCOPE.outline && <button type="button" className="header-act"
          onClick={() => setOutlineOpen(true)}>章卡</button>}
        {(RELEASE_SCOPE.bible || RELEASE_SCOPE.outline) && <span className="header-act-sep" />}
        <button type="button" className="header-act header-act-primary" disabled={wrapupBusy}
          onClick={() => void openWrapUp()}>{wrapupBusy ? "保存中…" : "收工"}</button>
      </div>
      <div className="flex items-center gap-2">
        <span className="mr-3 hidden text-[11px] tracking-wide text-muted sm:inline">
          {headerStatus}</span>
        <button type="button" className="save-button" disabled={!selected || editor.readOnly}
          onClick={() => void editor.save()}><Icon name="save" />{editor.status === "saving" ? "保存中" : "保存正文"}
          <kbd>Ctrl S</kbd></button>
        <button type="button" className="icon-button ml-1" aria-label={rightOpen ? "收起右侧状态栏" : "展开右侧状态栏"}
          aria-expanded={rightOpen} aria-controls="chapter-status" onClick={() => setRightOpen((open) => !open)}>
          <Icon name="panel" /></button>
      </div>
    </header>
    <div className={`workbench-grid ${rightOpen ? "" : "status-collapsed"} ${railDragging ? "is-resizing" : ""}`}
      style={{ "--rail-width": `${rail.width}px` } as React.CSSProperties}>
      <ChapterSidebar projectName={project.name} chapters={chapters} selectedId={selectedId}
        busy={navigationBusy} readOnly={readOnly} error={actionError}
        onSelect={selectChapter} onCreate={createChapter}
        onRename={renameChapter} onDelete={deleteChapter} />
      <main className="editor-column">
        <AssistantActionBar tabs={rail.tabs} active={rail.active} open={rightOpen}
          onSelect={selectRailTab} />
        {selected ? <>
          <div className="editor-heading"><p className="eyebrow">{selected.volume} · 第 {selected.order} 章</p>
            <h1>{selected.title}</h1><span className="title-rule" />
            <span className="title-wordcount"><strong>{editor.wordCount.toLocaleString("zh-CN")}</strong>字
              {["pending", "dirty", "saving"].includes(editor.status) && <em>· 保存后更新</em>}</span></div>
          <EditorNotice status={editor.status} message={editor.message} title={editor.title}
            busy={navigationBusy}
            onRetry={editor.retry} onAdoptRecovery={() => void adoptRecovery()}
            onDisposeRecovery={editor.status === "recovery-invalid" ? () => void disposeInvalidRecovery() : undefined}
            onResolveConflict={(choice) => void resolveConflict(choice)}
            onOpenArchive={() => setArchiveOpen(true)} />
          <div className="editor-scroll"><textarea aria-label="章节正文" value={editor.body}
            readOnly={editor.readOnly} onChange={(event) => editor.changeBody(event.target.value)}
            onCompositionStart={editor.startComposition}
            onCompositionEnd={(event) => editor.endComposition(event.currentTarget.value)}
            onBlur={() => void editor.save()} placeholder={editor.status === "loading" ? "正在读取正文…" : "从这里开始，写下这一幕……"}
            className="manuscript-editor" /></div>
          <footer className="editor-footer"><span>{["pending", "dirty", "saving"].includes(editor.status)
            ? "有未落盘的改动 · 失焦或 Ctrl S 立即保存"
            : "正文已落盘"}</span>
            <span>{formatSavedAt(editor.lastSavedAt)}{!rightOpen && " · 专注写作"}</span></footer>
        </> : <EmptyCatalog loading={catalogLoading} />}
      </main>
      <div id="chapter-status"><StatusSidebar status={editor.status} recoveryCount={editor.recoveryCount}
        recoveryChapters={recoveryChapterCount}
        recoveryBody={editor.recoveryBody} message={editor.message} snapshots={snapshots}
        snapshotLoading={snapshotLoading} snapshotError={snapshotError} rollbackDisabled={rollbackDisabled}
        readOnly={editor.readOnly} readOnlyReasons={readOnlyReasons}
        project={project} api={api} chapter={selected ?? null} backupStatus={backupStatus}
        railTabs={rail.tabs} railTab={rail.active}
        railDragging={railDragging} onRailResizeStart={onRailResizeStart}
        onClose={() => setRightOpen(false)} onRetry={editor.retry}
        onAdoptRecovery={() => void adoptRecovery()}
        onDisposeRecovery={editor.status === "recovery-invalid" ? () => void disposeInvalidRecovery() : undefined}
        onCreateSnapshot={createSnapshot}
        onRollbackSnapshot={(id) => void rollbackSnapshot(id)}
        chapterId={selectedId ?? ""} chapterBody={editor.body}
        candidates={candidates} candidateLoading={candidateLoading} candidateError={candidateError}
        candidateBusy={candidateBusy} candidateAdoptDisabled={rollbackDisabled}
        candidateBaselineFor={(id) => adoptionBases.current[id] ?? null}
        onCreateCandidate={createCandidate}
        onAdoptCandidate={(id, mode) => void adoptCandidate(id, mode)}
        onDismissCandidate={(id) => void dismissCandidate(id)}
        onRollbackCandidate={(id) => void rollbackCandidate(id)}
        onOpenExport={() => setExportOpen(true)}
        onOpenBackup={() => setBackupOpen(true)}
        onOpenArchive={() => setArchiveOpen(true)}
        onOpenBible={() => setBibleOpen(true)}
        onOpenOutline={() => setOutlineOpen(true)}
        onOpenTools={() => setToolsOpen(true)} /></div>
    </div>
    <ExportDialog open={exportOpen} onClose={() => setExportOpen(false)} project={project} chapters={chapters}
      defaultChapterId={selectedId} api={api} selectDirectory={onSelectDirectory} />
    <BackupDialog open={backupOpen} onClose={() => setBackupOpen(false)} project={project} api={api}
      selectDirectory={onSelectDirectory} prepareBackup={saveBeforeExternalAction}
      onBackupCreated={() => void refreshBackupStatus()}
      onOpenRestored={onOpenProject ? openRestoredProject : undefined} />
    <ArchivePanel open={archiveOpen} onClose={() => setArchiveOpen(false)} project={project} api={api}
      focusChapterId={selectedId} />
    <BiblePanel open={bibleOpen} onClose={() => setBibleOpen(false)} project={project} api={api}
      readOnly={readOnly} />
    <OutlinePanel open={outlineOpen} onClose={() => setOutlineOpen(false)} project={project} api={api}
      chapters={chapters} readOnly={readOnly} />
    <S1ToolsPanel open={toolsOpen} onClose={() => setToolsOpen(false)} project={project} api={api}
      chapter={selected} snapshots={snapshots} readOnly={readOnly} />
    <WrapUpDialog open={wrapupOpen} onClose={() => setWrapupOpen(false)}
      chapterTitle={selected?.title ?? null} chapterWords={editor.wordCount}
      lastSavedAt={editor.lastSavedAt}
      recoveryChapters={recoveryChapterCount} snapshots={snapshots}
      readOnly={editor.readOnly} note={wrapupNote} />
  </div>;
}

function EmptyCatalog({ loading }: { loading: boolean }) {
  return <div className="empty-catalog"><span><Icon name="book" /></span>
    <h1>{loading ? "正在整理章节…" : "故事，从第一章开始"}</h1>
    {!loading && <p>选择左侧「新建章节」，为这部作品落下第一笔。</p>}</div>;
}

function formatSavedAt(value: Date | null): string {
  if (!value) return "尚未保存";
  return `最后保存 ${new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit" }).format(value)}`;
}

/** Map candidate write failures to actionable text; server Chinese messages pass through. */
function candidateErrorMessage(error: unknown, action: string): string {
  if (error instanceof ApiError) {
    const chinese = /[\u4e00-\u9fff]/.test(error.message);
    if (error.status === 409) {
      return chinese ? `${action}：${error.message}` : `${action}：章节已变化或存在未处置内容，请刷新后重试。`;
    }
    if (error.status === 422) {
      return chinese ? error.message : `${action}：这一步没有生效，请重试。`;
    }
    if (error.status === 404) return `${action}：候选不存在，请刷新候选列表。`;
    if (error.status === 401 || error.status === 403) return `${action}：会话已失效，请重新打开项目后重试。`;
  }
  if (error instanceof TypeError) return `${action}：本地服务连接中断，请确认服务仍在运行。`;
  return `${action}，请检查本地书库后重试。`;
}

/** Route write failures by machine code instead of a blanket 409 message. */
function actionErrorMessage(error: unknown, action: string): string {
  if (error instanceof ApiError) {
    const code = error.code.toUpperCase();
    if (code === "PROJECT_READ_ONLY") {
      return `${action}：项目只读，请先处置恢复候选或修复健康问题。`;
    }
    if (code.startsWith("RECOVERY_")) {
      return `${action}：存在需人工处置的恢复数据，请先在章节内核对并处置。`;
    }
    if (error.status === 422) {
      return `${action}：仍有未接管的恢复内容，请先保存或接管后再操作。`;
    }
    if (code === "STALE_FILE" || error.status === 409) {
      return `${action}：章节已被其他程序修改，请刷新后重试。`;
    }
    if (error.status === 401 || error.status === 403) {
      return `${action}：会话已失效，请重新打开项目后重试。`;
    }
  }
  if (error instanceof TypeError) return `${action}：本地服务连接中断，请确认服务仍在运行。`;
  return `${action}，请检查本地书库后重试。`;
}
