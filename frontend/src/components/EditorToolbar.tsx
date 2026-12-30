import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { RELEASE_SCOPE } from "../scope";
import type {
  BibleView,
} from "./BiblePanel";
import { Icon, type IconName } from "./Icon";
import type { SelectionTarget } from "./SelectionRewriteDialog";
import { useSpeechReader } from "../editor/useSpeechReader";

export interface EditorEnhanceControls {
  highlight: boolean;
  onToggleHighlight: () => void;
  typewriter: boolean;
  onToggleTypewriter: () => void;
  markdown: boolean;
  onToggleMarkdown: () => void;
  paragraphFocus: boolean;
  onToggleParagraphFocus: () => void;
  wordHud: boolean;
  onToggleWordHud: () => void;
}

interface EditorToolbarProps {
  body: string;
  readOnly: boolean;
  canUndo: boolean;
  canRedo: boolean;
  textareaRef: RefObject<HTMLTextAreaElement>;
  /** Changing this token opens the find bar (used by Ctrl+F in the editor). */
  openSearchToken?: number;
  /** Optional keyword prefilled when the find bar is opened from a search hit. */
  searchPreset?: string;
  onSearchPresetConsumed?: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onReplaceRange: (start: number, end: number, text: string) => boolean;
  onSelectionChange: (selection: SelectionTarget | null) => void;
  onCaretRequest: (position: number | "end") => void;
  onOpenBible: (view: BibleView) => void;
  onOpenMemo: () => void;
  onOpenFormat: () => void;
  onOpenCheck: () => void;
  onOpenExport: () => void;
  /** B5 editor enhancement toggles; omitted by older callers/tests. */
  enhancements?: EditorEnhanceControls;
}

interface FindMatch {
  start: number;
  end: number;
}

/** Last text copied through the toolbar; also a fallback when the webview
 *  exposes no async clipboard API (some desktop shells run on plain http). */
let memoryClipboard = "";

async function writeClipboardText(text: string): Promise<void> {
  memoryClipboard = text;
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(text);
      return;
    }
  } catch {
    // Permission denied or insecure context: fall through to execCommand.
  }
  try {
    const helper = document.createElement("textarea");
    helper.value = text;
    helper.setAttribute("readonly", "true");
    helper.style.position = "fixed";
    helper.style.opacity = "0";
    document.body.appendChild(helper);
    helper.select();
    document.execCommand?.("copy");
    document.body.removeChild(helper);
  } catch {
    // The in-app memory clipboard still makes paste work within this session.
  }
}

async function readClipboardText(): Promise<string> {
  try {
    if (navigator.clipboard && typeof navigator.clipboard.readText === "function") {
      const text = await navigator.clipboard.readText();
      if (text) memoryClipboard = text;
      return text;
    }
  } catch {
    // Permission denied: use the last text copied inside the toolbar.
  }
  return memoryClipboard;
}

/** Guard against pathological matches (e.g. a single common letter in a long chapter). */
export const MAX_FIND_MATCHES = 5_000;

export function findLiteralMatches(body: string, query: string): FindMatch[] {
  if (!query) return [];
  const haystack = body.toLocaleLowerCase();
  const needle = query.toLocaleLowerCase();
  if (!needle) return [];
  const matches: FindMatch[] = [];
  let from = 0;
  while (from <= haystack.length - needle.length && matches.length < MAX_FIND_MATCHES) {
    const index = haystack.indexOf(needle, from);
    if (index < 0) break;
    matches.push({ start: index, end: index + needle.length });
    from = index + Math.max(1, needle.length);
  }
  return matches;
}

/**
 * 文本页顶部写作辅助条：撤销重做、复制粘贴、全选、查找替换，以及智能排版、
 * 合规检查、角色库、词条库、备忘录和导出入口。全部按钮都在编辑器本地工作，
 * 只有智能排版/合规检查沿用已有显式确认弹窗，不会直接改正文。
 */
export function EditorToolbar({
  body, readOnly, canUndo, canRedo, textareaRef, openSearchToken = 0,
  searchPreset, onSearchPresetConsumed,
  onUndo, onRedo, onReplaceRange, onSelectionChange, onCaretRequest,
  onOpenBible, onOpenMemo, onOpenFormat, onOpenCheck, onOpenExport, enhancements,
}: EditorToolbarProps) {
  const [findOpen, setFindOpen] = useState(false);
  const [ttsOpen, setTtsOpen] = useState(false);
  const speech = useSpeechReader({ text: body });
  const [query, setQuery] = useState("");
  const [replaceText, setReplaceText] = useState("");
  const [activeIndex, setActiveIndex] = useState(-1);
  const [notice, setNotice] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const noticeTimer = useRef<number | null>(null);

  const flash = useCallback((message: string) => {
    setNotice(message);
    if (noticeTimer.current !== null) window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setNotice(""), 2400);
  }, []);

  useEffect(() => () => {
    if (noticeTimer.current !== null) window.clearTimeout(noticeTimer.current);
  }, []);

  const openFind = useCallback(() => {
    const ta = textareaRef.current;
    if (ta && ta.selectionEnd > ta.selectionStart) {
      const selected = ta.value.slice(ta.selectionStart, ta.selectionEnd);
      if (selected.trim() && selected.length <= 40 && !selected.includes("\n")) setQuery(selected);
    }
    setFindOpen(true);
  }, [textareaRef]);

  const presetRef = useRef(searchPreset);
  presetRef.current = searchPreset;
  const consumedRef = useRef(onSearchPresetConsumed);
  consumedRef.current = onSearchPresetConsumed;

  useEffect(() => {
    if (openSearchToken <= 0) return;
    const preset = presetRef.current?.trim();
    if (preset) {
      setFindOpen(true);
      setQuery(preset);
      setActiveIndex(-1);
      consumedRef.current?.();
      return;
    }
    openFind();
  }, [openSearchToken, openFind]);

  const matches = useMemo(() => (findOpen ? findLiteralMatches(body, query) : []),
    [body, findOpen, query]);

  useEffect(() => {
    setActiveIndex((index) => {
      if (matches.length === 0) return -1;
      if (index >= matches.length) return 0;
      return index;
    });
  }, [matches.length]);

  const selectMatch = useCallback((match: FindMatch, focusEditor = true) => {
    const ta = textareaRef.current;
    if (!ta) return;
    if (focusEditor) ta.focus();
    ta.setSelectionRange(match.start, match.end);
    onSelectionChange({ start: match.start, end: match.end, text: body.slice(match.start, match.end) });
    const before = body.slice(0, match.start);
    const linesBefore = before.split("\n").length - 1;
    const lineHeight = Number.parseFloat(window.getComputedStyle(ta).lineHeight) || 34;
    ta.scrollTop = Math.max(0, linesBefore * lineHeight - ta.clientHeight / 2);
  }, [body, onSelectionChange, textareaRef]);

  const goToMatch = (direction: 1 | -1) => {
    if (matches.length === 0) return;
    let next: number;
    if (activeIndex < 0) next = direction === 1 ? 0 : matches.length - 1;
    else next = (activeIndex + direction + matches.length) % matches.length;
    setActiveIndex(next);
    selectMatch(matches[next]);
  };

  const copySelection = async () => {
    const ta = textareaRef.current;
    let start = ta ? Math.min(ta.selectionStart, body.length) : 0;
    let end = ta ? Math.min(ta.selectionEnd, body.length) : 0;
    if (end <= start) { start = 0; end = body.length; }
    if (end <= start) { flash("正文为空，没有可复制的内容"); return; }
    const text = body.slice(start, end);
    await writeClipboardText(text);
    flash(start === 0 && end === body.length ? `已复制全文（${text.length} 字）` : `已复制 ${text.length} 字`);
  };

  const pasteAtCursor = async () => {
    if (readOnly) return;
    const ta = textareaRef.current;
    const start = ta ? Math.min(ta.selectionStart, body.length) : body.length;
    const end = ta ? Math.min(ta.selectionEnd, body.length) : start;
    const text = await readClipboardText();
    if (!text) { flash("剪贴板为空，可用 Ctrl+V 直接粘贴"); return; }
    if (!onReplaceRange(start, end, text)) { flash("当前编辑器状态不允许粘贴"); return; }
    onSelectionChange(null);
    onCaretRequest(start + text.length);
    flash(`已粘贴 ${text.length} 字`);
  };

  const selectAll = () => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.focus();
    ta.setSelectionRange(0, body.length);
    onSelectionChange(body ? { start: 0, end: body.length, text: body } : null);
  };

  const replaceCurrent = () => {
    if (readOnly || matches.length === 0) return;
    const index = activeIndex >= 0 && activeIndex < matches.length ? activeIndex : 0;
    const match = matches[index];
    if (body.slice(match.start, match.end) === replaceText) {
      flash("替换内容与原文相同");
      return;
    }
    if (!onReplaceRange(match.start, match.end, replaceText)) {
      flash("当前编辑器状态不允许替换");
      return;
    }
    onSelectionChange(null);
    onCaretRequest(match.start + replaceText.length);
    flash("已替换当前匹配");
  };

  const replaceAll = () => {
    if (readOnly || matches.length === 0) return;
    let next = body;
    for (let index = matches.length - 1; index >= 0; index -= 1) {
      const match = matches[index];
      next = next.slice(0, match.start) + replaceText + next.slice(match.end);
    }
    if (next === body) {
      flash("替换内容与原文相同");
      return;
    }
    if (!onReplaceRange(0, body.length, next)) {
      flash("当前编辑器状态不允许替换");
      return;
    }
    onSelectionChange(null);
    onCaretRequest("end");
    flash(`已替换 ${matches.length} 处`);
  };

  const closeFind = () => {
    setFindOpen(false);
    setQuery("");
    setActiveIndex(-1);
  };

  const toggleTts = () => {
    if (ttsOpen) {
      speech.stop();
      setTtsOpen(false);
    } else {
      setTtsOpen(true);
    }
  };

  const startReading = () => {
    const ta = textareaRef.current;
    const selected = ta && ta.selectionEnd > ta.selectionStart
      ? body.slice(ta.selectionStart, ta.selectionEnd).trim()
      : "";
    speech.start(selected || body);
  };

  const shownIndex = matches.length === 0 ? 0 : Math.max(0, Math.min(activeIndex, matches.length - 1)) + 1;

  return (
    <div className="editor-toolbar-wrap">
      <div className="editor-toolbar" role="toolbar" aria-label="写作辅助工具栏">
        <ToolButton icon="undo" label="撤销" title="撤销（Ctrl+Z）"
          disabled={readOnly || !canUndo} onClick={onUndo} />
        <ToolButton icon="redo" label="重做" title="重做（Ctrl+Y / Ctrl+Shift+Z）"
          disabled={readOnly || !canRedo} onClick={onRedo} />
        <ToolButton icon="copy" label="复制" title="复制选区；未选中时复制全文"
          disabled={!body} onClick={() => void copySelection()} />
        <ToolButton icon="paste" label="粘贴" title="在光标处粘贴剪贴板内容"
          disabled={readOnly} onClick={() => void pasteAtCursor()} />
        <span className="editor-tool-sep" aria-hidden="true" />
        <ToolButton icon="selectAll" label="全选" title="选中本章全文"
          onClick={selectAll} />
        <ToolButton icon="search" label="搜索" title="搜索与替换本章内容（Ctrl+F）"
          active={findOpen} onClick={() => (findOpen ? closeFind() : openFind())} />
        <span className="editor-tool-sep" aria-hidden="true" />
        <ToolButton icon="format" label="智能排版" title="段首缩进、中文标点全角化、清理空行（先预览再应用）"
          onClick={onOpenFormat} />
        <ToolButton icon="shield" label="合规检查" title="检查风险词、错别字、重复字、标点与段落"
          onClick={onOpenCheck} />
        <span className="editor-tool-sep" aria-hidden="true" />
        {RELEASE_SCOPE.bible && <>
          <ToolButton icon="user" label="角色库" title="打开作品角色库，写作时随时查阅"
            onClick={() => onOpenBible("characters")} />
          <ToolButton icon="cards" label="词条库" title="打开世界观与专有名词词条库"
            onClick={() => onOpenBible("glossary")} />
        </>}
        <ToolButton icon="edit" label="备忘录" title="打开写作备忘录与伏笔提醒"
          onClick={onOpenMemo} />
        <ToolButton icon="speaker" label="朗读听校" title="用系统语音朗读选区或全文，边听边校对"
          active={ttsOpen || speech.status !== "idle"} disabled={!body} onClick={toggleTts} />
        {enhancements && <>
          <span className="editor-tool-sep" aria-hidden="true" />
          <ToolButton icon="highlight" label="行内高亮" title="标出正文中的人物与词条，悬停查看设定浮卡（Ctrl+Shift+H）"
            active={enhancements.highlight} onClick={enhancements.onToggleHighlight} />
          <ToolButton icon="typewriter" label="打字机滚动" title="让光标所在行保持编辑区中部（Ctrl+Shift+T）"
            active={enhancements.typewriter} onClick={enhancements.onToggleTypewriter} />
          <ToolButton icon="markdown" label="Markdown 预览" title="分屏即时预览 Markdown，存储仍是纯文本（Ctrl+Shift+M）"
            active={enhancements.markdown} onClick={enhancements.onToggleMarkdown} />
          <ToolButton icon="paragraphFocus" label="段落聚焦" title="只突出光标所在段落，淡化其他段落（Ctrl+Shift+P）"
            active={enhancements.paragraphFocus} onClick={enhancements.onToggleParagraphFocus} />
          <ToolButton icon="wordHud" label="字数 HUD" title="显示本章实时字数与日更目标进度（Ctrl+Shift+U）"
            active={enhancements.wordHud} onClick={enhancements.onToggleWordHud} />
        </>}
        <ToolButton icon="export" label="导出" title="导出当前作品"
          onClick={onOpenExport} />
        {notice && <span className="editor-toolbar-notice" role="status">{notice}</span>}
      </div>
      {ttsOpen && (
        <div className="editor-tts-bar" role="region" aria-label="朗读听校">
          {!speech.supported ? (
            <span className="editor-tts-hint">当前环境不支持系统朗读，可换用支持语音合成的桌面浏览器。</span>
          ) : (
            <>
              {speech.status === "idle" && (
                <button type="button" className="editor-find-action" disabled={!body}
                  onClick={startReading}>开始朗读</button>
              )}
              {speech.status === "speaking" && (
                <button type="button" className="editor-find-action" onClick={speech.pause}>暂停</button>
              )}
              {speech.status === "paused" && (
                <button type="button" className="editor-find-action" onClick={speech.resume}>继续</button>
              )}
              <button type="button" className="editor-find-action" disabled={speech.status === "idle"}
                onClick={speech.stop}>停止</button>
              <label>语速
                <select aria-label="朗读语速" value={speech.rate}
                  onChange={(event) => speech.setRate(Number(event.target.value))}>
                  {[0.75, 1, 1.25, 1.5, 1.75, 2].map((value) => (
                    <option key={value} value={value}>{value}x</option>
                  ))}
                </select>
              </label>
              <label>音色
                <select aria-label="朗读音色" value={speech.voiceURI}
                  onChange={(event) => speech.setVoiceURI(event.target.value)}>
                  {speech.voices.length === 0 && <option value="">系统默认</option>}
                  {speech.voices.map((voice) => (
                    <option key={voice.voiceURI} value={voice.voiceURI}>{voice.name}</option>
                  ))}
                </select>
              </label>
              <span className="editor-tts-hint" role="status">
                {speech.status === "speaking" ? "正在朗读（优先朗读选区）"
                  : speech.status === "paused" ? "已暂停" : "选择文字可只读选区，否则朗读全文"}
              </span>
              {speech.error && <span className="s1-error" role="alert">{speech.error}</span>}
            </>
          )}
        </div>
      )}
      {findOpen && (
        <div className="editor-find-bar" role="search" aria-label="查找替换">
          <div className="editor-find-row">
            <input ref={searchRef} className="editor-find-input" aria-label="查找内容"
              autoFocus placeholder="查找本章内容…" value={query}
              onChange={(event) => { setQuery(event.target.value); setActiveIndex(-1); }}
              onKeyDown={(event) => {
                if (event.key === "Enter") { event.preventDefault(); goToMatch(event.shiftKey ? -1 : 1); }
                if (event.key === "Escape") closeFind();
              }} />
            <span className="editor-find-count" aria-live="polite">
              {matches.length ? `${shownIndex}/${matches.length}` : (query ? "无匹配" : "0/0")}
            </span>
            <button type="button" className="editor-find-button" aria-label="上一个匹配"
              title="上一个匹配（Shift+Enter）" disabled={matches.length === 0}
              onClick={() => goToMatch(-1)}>↑</button>
            <button type="button" className="editor-find-button" aria-label="下一个匹配"
              title="下一个匹配（Enter）" disabled={matches.length === 0}
              onClick={() => goToMatch(1)}>↓</button>
            <button type="button" className="editor-find-button" aria-label="关闭查找"
              title="关闭查找（Esc）" onClick={closeFind}>×</button>
          </div>
          <div className="editor-find-row">
            <input className="editor-find-input" aria-label="替换为" placeholder="替换为…"
              value={replaceText} onChange={(event) => setReplaceText(event.target.value)} />
            <button type="button" className="editor-find-action" disabled={readOnly || matches.length === 0}
              onClick={replaceCurrent}>替换当前</button>
            <button type="button" className="editor-find-action" disabled={readOnly || matches.length === 0}
              onClick={replaceAll}>全部替换</button>
          </div>
        </div>
      )}
    </div>
  );
}

function ToolButton({ icon, label, title, disabled = false, active = false, onClick }: {
  icon: IconName;
  label: string;
  /** Concise keyboard hint exposed to assistive tech; the visual tooltip shows only the name. */
  title?: string;
  disabled?: boolean;
  active?: boolean;
  onClick: () => void;
}) {
  return (
    <button type="button" className={`editor-tool-button ${active ? "is-active" : ""}`}
      aria-label={label} aria-description={title} aria-pressed={active || undefined} data-tooltip={label}
      disabled={disabled} onClick={onClick}>
      <Icon name={icon} />
    </button>
  );
}