import { useEffect, useMemo, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type {
  ContextPreview, CreativeBibleEntry, CreativeBriefFields, KnowledgeCard,
  PromptCard, ReferenceSelection, SettingEntryType,
} from "../types";
import { HintTip } from "./HintTip";

export interface CreativeBriefValue {
  instruction: string;
  templateTitle: string;
  templateContent: string;
  genre: string;
  style: string;
  premise: string;
  coreDirective1: string;
  coreDirective2: string;
  extraNotes: string;
  knowledgeCardIds: string[];
  includeMemo: boolean;
  /** null = all local setting entries (legacy default); [] = none. */
  referenceEntryIds: string[] | null;
}

export const EMPTY_CREATIVE_BRIEF: CreativeBriefValue = {
  instruction: "", templateTitle: "", templateContent: "",
  genre: "", style: "", premise: "", coreDirective1: "", coreDirective2: "",
  extraNotes: "", knowledgeCardIds: [], includeMemo: true, referenceEntryIds: null,
};

export function briefReferenceSelection(brief: CreativeBriefValue): ReferenceSelection | undefined {
  const selection: ReferenceSelection = {};
  if (!brief.includeMemo) selection.includeMemo = false;
  if (brief.referenceEntryIds !== null) {
    selection.referenceEntryIds = [...brief.referenceEntryIds];
  }
  return Object.keys(selection).length > 0 ? selection : undefined;
}

/** Preserve legacy call arity so existing API mocks/tests see the same args. */
export function loadPreviewWithSelection(
  loadPlain: () => Promise<ContextPreview>,
  loadCards: (cards: string[]) => Promise<ContextPreview>,
  loadCardsAndSelection: (cards: string[], selection: ReferenceSelection) => Promise<ContextPreview>,
  loadSelection: (selection: ReferenceSelection) => Promise<ContextPreview>,
  cards: string[],
  selection?: ReferenceSelection,
): Promise<ContextPreview> {
  if (cards.length > 0) {
    return selection ? loadCardsAndSelection(cards, selection) : loadCards(cards);
  }
  return selection ? loadSelection(selection) : loadPlain();
}

interface ReferenceEntryOption {
  key: string;
  type: SettingEntryType;
  name: string;
  text: string;
}

const ENTRY_TYPE_LABELS: Record<SettingEntryType, string> = {
  worldview: "世界观",
  storyline: "故事线",
  ending: "结局",
  character: "角色",
  relationship: "关系",
  timeline: "时间线",
  rule: "铁律",
};

export function briefToPayload(brief: CreativeBriefValue): CreativeBriefFields {
  const payload: CreativeBriefFields = { instruction: brief.instruction.trim() };
  const optional: Array<[keyof CreativeBriefFields, string]> = [
    ["templateTitle", brief.templateTitle],
    ["templateContent", brief.templateContent],
    ["genre", brief.genre],
    ["style", brief.style],
    ["premise", brief.premise],
    ["coreDirective1", brief.coreDirective1],
    ["coreDirective2", brief.coreDirective2],
    ["extraNotes", brief.extraNotes],
  ];
  for (const [key, raw] of optional) {
    const value = raw.trim();
    if (value) (payload as Record<string, unknown>)[key] = value;
  }
  if (brief.knowledgeCardIds.length > 0) {
    payload.knowledgeCardIds = [...brief.knowledgeCardIds];
  }
  if (!brief.includeMemo) payload.includeMemo = false;
  if (brief.referenceEntryIds !== null) {
    payload.referenceEntryIds = [...brief.referenceEntryIds];
  }
  return payload;
}

export function briefHasMaterial(brief: CreativeBriefValue): boolean {
  return Boolean(
    brief.instruction.trim() || brief.templateContent.trim() || brief.genre.trim()
    || brief.style.trim() || brief.premise.trim() || brief.coreDirective1.trim()
    || brief.coreDirective2.trim() || brief.extraNotes.trim(),
  );
}

const GENRE_PRESETS = ["都市", "玄幻", "仙侠", "科幻", "悬疑", "历史", "言情", "规则怪谈", "无限流", "游戏竞技"];
const STYLE_PRESETS = ["热血爽感", "轻松幽默", "克制写实", "悬疑紧张", "先抑后扬", "群像", "反套路", "强冲突快节奏"];

interface CreativeBriefPanelProps {
  api: WorkbenchApi;
  value: CreativeBriefValue;
  onChange: (next: CreativeBriefValue) => void;
  instructionLabel?: string;
  instructionAria: string;
  instructionPlaceholder?: string;
  instructionMaxLength?: number;
  showCount?: boolean;
  count?: number;
  countMax?: number;
  countLabel?: string;
  onCountChange?: (next: number) => void;
  knowledgeHint?: string;
  /** Project mode: loads the current project memo and bible entries. */
  projectId?: string;
  /** Standalone mode: draft memo + draft bible entries. */
  studioMemo?: string;
  studioEntries?: CreativeBibleEntry[];
}

/**
 * Shared rich creative form inspired by 星月写作 大纲生成器:
 * local prompt-template library + structured brief + quick presets +
 * selectable local knowledge cards (with character / token estimate).
 */
export function CreativeBriefPanel({
  api, value, onChange, instructionLabel = "具体要求（可选）", instructionAria,
  instructionPlaceholder, instructionMaxLength = 800, showCount = false,
  count, countMax = 10, countLabel = "候选数量", onCountChange, knowledgeHint,
  projectId, studioMemo, studioEntries,
}: CreativeBriefPanelProps) {
  const [prompts, setPrompts] = useState<PromptCard[]>([]);
  const [cards, setCards] = useState<KnowledgeCard[]>([]);
  const [memoContent, setMemoContent] = useState("");
  const [entries, setEntries] = useState<ReferenceEntryOption[]>([]);
  const [templateSearch, setTemplateSearch] = useState("");
  const [showTemplates, setShowTemplates] = useState(false);
  const [showCards, setShowCards] = useState(false);
  const [showReferences, setShowReferences] = useState(false);
  const [cardSearch, setCardSearch] = useState("");
  const [entrySearch, setEntrySearch] = useState("");
  const [libraryError, setLibraryError] = useState("");

  useEffect(() => {
    let cancelled = false;
    const loadPrompts = typeof api.listPrompts === "function"
      ? api.listPrompts().catch(() => [] as PromptCard[])
      : Promise.resolve([] as PromptCard[]);
    const loadCards = typeof api.listKnowledgeCards === "function"
      ? api.listKnowledgeCards().catch(() => [] as KnowledgeCard[])
      : Promise.resolve([] as KnowledgeCard[]);
    Promise.all([loadPrompts, loadCards]).then(([nextPrompts, nextCards]) => {
      if (cancelled) return;
      setPrompts(nextPrompts);
      setCards(nextCards);
      if (nextPrompts.length === 0 && nextCards.length === 0) setLibraryError("");
    }).catch(() => {
      if (!cancelled) setLibraryError("提示词 / 知识卡读取失败，可稍后重试。");
    });
    return () => { cancelled = true; };
  }, [api]);

  useEffect(() => {
    let cancelled = false;
    if (projectId) {
      const loadMemo = typeof api.getMemo === "function"
        ? api.getMemo(projectId).catch(() => null)
        : Promise.resolve(null);
      const loadBible = typeof api.getBible === "function"
        ? api.getBible(projectId).catch(() => null)
        : Promise.resolve(null);
      Promise.all([loadMemo, loadBible]).then(([memo, bible]) => {
        if (cancelled) return;
        setMemoContent(memo?.content ?? "");
        setEntries((bible?.entries ?? []).map((entry) => ({
          key: entry.id,
          type: entry.type,
          name: entry.name,
          text: [
            entry.body,
            ...Object.entries(entry.fields ?? {}).map(([key, val]) => `${key}：${val}`),
          ].filter((part) => part && part.trim()).join("；"),
        })));
      }).catch(() => {
        if (!cancelled) setLibraryError("备忘录 / 词条卡读取失败，可稍后重试。");
      });
    } else {
      setMemoContent(studioMemo ?? "");
      setEntries((studioEntries ?? []).map((entry, index) => ({
        key: entry.id || `idx-${index}`,
        type: entry.type,
        name: entry.name,
        text: entry.body ?? "",
      })));
    }
    return () => { cancelled = true; };
  }, [api, projectId, studioMemo, studioEntries]);

  const patch = (part: Partial<CreativeBriefValue>) => onChange({ ...value, ...part });

  const filteredPrompts = useMemo(() => {
    const keyword = templateSearch.trim().toLowerCase();
    if (!keyword) return prompts;
    return prompts.filter((item) => (
      item.title.toLowerCase().includes(keyword)
      || item.category.toLowerCase().includes(keyword)
      || item.content.toLowerCase().includes(keyword)
    ));
  }, [prompts, templateSearch]);

  const filteredCards = useMemo(() => {
    const keyword = cardSearch.trim().toLowerCase();
    if (!keyword) return cards;
    return cards.filter((item) => (
      item.title.toLowerCase().includes(keyword)
      || item.tag.toLowerCase().includes(keyword)
      || item.content.toLowerCase().includes(keyword)
    ));
  }, [cards, cardSearch]);

  const selectedCards = useMemo(
    () => cards.filter((card) => value.knowledgeCardIds.includes(card.id)),
    [cards, value.knowledgeCardIds],
  );
  const selectedChars = selectedCards.reduce((sum, card) => sum + card.content.length, 0);
  const selectedTokens = Math.ceil(selectedChars / 1.5);

  const entryKeys = useMemo(() => entries.map((entry) => entry.key), [entries]);
  const selectedEntryKeys = useMemo(() => (
    value.referenceEntryIds === null
      ? entryKeys
      : value.referenceEntryIds.filter((key) => entryKeys.includes(key))
  ), [value.referenceEntryIds, entryKeys]);
  const selectedEntries = useMemo(
    () => entries.filter((entry) => selectedEntryKeys.includes(entry.key)),
    [entries, selectedEntryKeys],
  );
  const selectedEntryChars = selectedEntries.reduce(
    (sum, entry) => sum + entry.name.length + entry.text.length, 0,
  );
  const selectedEntryTokens = Math.ceil(selectedEntryChars / 1.5);
  const filteredEntries = useMemo(() => {
    const keyword = entrySearch.trim().toLowerCase();
    if (!keyword) return entries;
    return entries.filter((entry) => (
      entry.name.toLowerCase().includes(keyword)
      || entry.text.toLowerCase().includes(keyword)
      || ENTRY_TYPE_LABELS[entry.type].includes(keyword)
    ));
  }, [entries, entrySearch]);
  const glossaryEntries = filteredEntries.filter((entry) => entry.type !== "character");
  const characterEntries = filteredEntries.filter((entry) => entry.type === "character");

  const toggleEntry = (key: string) => {
    const next = selectedEntryKeys.includes(key)
      ? selectedEntryKeys.filter((item) => item !== key)
      : [...selectedEntryKeys, key];
    patch({ referenceEntryIds: next });
  };

  const useTemplate = (prompt: PromptCard) => {
    patch({ templateTitle: prompt.title, templateContent: prompt.content });
    setShowTemplates(false);
  };

  const clearTemplate = () => patch({ templateTitle: "", templateContent: "" });

  const toggleCard = (cardId: string) => {
    const exists = value.knowledgeCardIds.includes(cardId);
    patch({
      knowledgeCardIds: exists
        ? value.knowledgeCardIds.filter((id) => id !== cardId)
        : [...value.knowledgeCardIds, cardId],
    });
  };

  const clearOptional = () => patch({
    templateTitle: "", templateContent: "", genre: "", style: "", premise: "",
    coreDirective1: "", coreDirective2: "", extraNotes: "", knowledgeCardIds: [],
    includeMemo: true, referenceEntryIds: null,
  });

  return (
    <div className="creative-brief">
      <div className="creative-brief-head">
        <strong>创作要求</strong>
        <span className="s1-hint"><HintTip label="填写说明">可选填；填得越具体，结果越贴近你的想法</HintTip></span>
        <button type="button" className="link-button" onClick={clearOptional}>清空扩展项</button>
      </div>

      <div className="creative-brief-template">
        <div className="creative-brief-row">
          <div className="creative-brief-picked">
            {value.templateContent ? (
              <>
                <span>已选模板：<strong>{value.templateTitle || "自定义模板"}</strong></span>
                <button type="button" className="link-button" onClick={clearTemplate}>移除</button>
              </>
            ) : (
              <span className="s1-hint"><HintTip label="模板说明">提示词模板库：选择现成模板作为核心指令，也可完全不选直接填写。</HintTip></span>
            )}
          </div>
          <button type="button" className="secondary-button"
            onClick={() => setShowTemplates((open) => !open)}>
            {showTemplates ? "收起模板库" : `选择模板（${prompts.length}）`}
          </button>
        </div>
        {value.templateContent && (
          <details className="s1-context-block">
            <summary>查看当前模板内容（{value.templateContent.length} 字）</summary>
            <pre className="s1-draft-text">{value.templateContent}</pre>
          </details>
        )}
        {showTemplates && (
          <div className="creative-template-library">
            <input className="creative-brief-input" value={templateSearch} aria-label="搜索提示词模板"
              placeholder="搜索模板标题、分类或内容…"
              onChange={(event) => setTemplateSearch(event.target.value)} />
            <ul className="creative-template-list">
              {filteredPrompts.length === 0 && (
                <li className="s1-hint">{prompts.length === 0 ? "提示词库还没有模板，可到「提示词」页添加。" : "没有匹配的模板。"}</li>
              )}
              {filteredPrompts.slice(0, 30).map((prompt) => (
                <li key={prompt.id}>
                  <button type="button" className="creative-template-item"
                    onClick={() => useTemplate(prompt)}>
                    <strong>{prompt.title}</strong>
                    <small>{prompt.category || "未分类"}{prompt.builtin ? " · 内置" : ""}</small>
                    <p>{prompt.content.slice(0, 88)}{prompt.content.length > 88 ? "…" : ""}</p>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="creative-brief-grid">
        <label>小说类型
          <input list="creative-genre-presets" className="creative-brief-input" value={value.genre}
            maxLength={80} placeholder="如：都市异能 / 悬疑推理"
            onChange={(event) => patch({ genre: event.target.value })} />
        </label>
        <label>小说风格
          <input list="creative-style-presets" className="creative-brief-input" value={value.style}
            maxLength={120} placeholder="如：快节奏爽文 / 克制群像"
            onChange={(event) => patch({ style: event.target.value })} />
        </label>
      </div>
      <datalist id="creative-genre-presets">
        {GENRE_PRESETS.map((item) => <option key={item} value={item} />)}
      </datalist>
      <datalist id="creative-style-presets">
        {STYLE_PRESETS.map((item) => <option key={item} value={item} />)}
      </datalist>
      <div className="creative-quick-row" aria-label="类型快捷选项">
        <span className="s1-hint">类型快捷：</span>
        {GENRE_PRESETS.slice(0, 6).map((item) => (
          <button key={item} type="button"
            className={`creative-chip ${value.genre === item ? "is-active" : ""}`}
            onClick={() => patch({ genre: value.genre === item ? "" : item })}>{item}</button>
        ))}
      </div>
      <div className="creative-quick-row" aria-label="风格快捷选项">
        <span className="s1-hint">风格快捷：</span>
        {STYLE_PRESETS.slice(0, 6).map((item) => (
          <button key={item} type="button"
            className={`creative-chip ${value.style === item ? "is-active" : ""}`}
            onClick={() => patch({ style: value.style === item ? "" : item })}>{item}</button>
        ))}
      </div>

      <label>作品简介 / 核心想法
        <textarea className="creative-brief-input" rows={3} maxLength={2000} value={value.premise}
          placeholder="一句话或一段话写下你现在的想法、主角与核心冲突…"
          onChange={(event) => patch({ premise: event.target.value })} />
      </label>

      <div className="creative-brief-grid">
        <label>核心指令 1
          <textarea className="creative-brief-input" rows={2} maxLength={1200} value={value.coreDirective1}
            placeholder="例如：主角开局被退婚，第一章就亮出金手指"
            onChange={(event) => patch({ coreDirective1: event.target.value })} />
        </label>
        <label>核心指令 2
          <textarea className="creative-brief-input" rows={2} maxLength={1200} value={value.coreDirective2}
            placeholder="例如：前三章完成第一次打脸反转"
            onChange={(event) => patch({ coreDirective2: event.target.value })} />
        </label>
      </div>

      <label>补充信息
        <textarea className="creative-brief-input" rows={2} maxLength={2000} value={value.extraNotes}
          placeholder="禁忌、必须出现的角色/设定、字数或平台偏好等…"
          onChange={(event) => patch({ extraNotes: event.target.value })} />
      </label>

      <label>{instructionLabel}
        <textarea className="creative-brief-input" rows={2} value={value.instruction}
          maxLength={instructionMaxLength} aria-label={instructionAria}
          placeholder={instructionPlaceholder}
          onChange={(event) => patch({ instruction: event.target.value })} />
      </label>

      {showCount && onCountChange && (
        <label className="creative-brief-count">{countLabel}
          <input type="number" min={1} max={countMax} value={count}
            aria-label={countLabel}
            onChange={(event) => onCountChange(
              Math.max(1, Math.min(countMax, Number(event.target.value) || 1)),
            )} />
        </label>
      )}

      <div className="creative-brief-knowledge">
        <div className="creative-brief-row">
          <div className="creative-brief-picked">
            <strong>关联备忘录</strong>
            <span className="s1-hint">
              {memoContent.trim()
                ? `${projectId ? "当前作品备忘录" : "灵感备忘录"} · ${memoContent.length} 字`
                : projectId
                  ? "当前作品暂无备忘录，可在作品页左侧「备忘录」填写"
                  : "暂无灵感备忘录，可在上方灵感草稿里填写"}
            </span>
          </div>
          <label className="creative-memo-check">
            <input type="checkbox" checked={value.includeMemo}
              disabled={!memoContent.trim()}
              aria-label="关联备忘录"
              onChange={(event) => patch({ includeMemo: event.target.checked })} />
            随本次生成发送
          </label>
        </div>
        {memoContent.trim() && (
          <details className="s1-context-block">
            <summary>查看备忘录内容（{memoContent.length} 字）</summary>
            <pre className="s1-draft-text">{memoContent}</pre>
          </details>
        )}
      </div>

      <div className="creative-brief-knowledge">
        <div className="creative-brief-row">
          <div className="creative-brief-picked">
            <strong>关联词条卡 / 角色卡</strong>
            <span className="s1-hint">
              {entries.length === 0
                ? (projectId
                  ? "当前作品还没有词条或角色设定，可到「作品设定」里添加"
                  : "灵感设定里还没有词条或角色，可到「圣经 / 设定」里添加")
                : `已选 ${selectedEntries.length}/${entries.length} 张 · ${selectedEntryChars} 字 · 预计约 ${selectedEntryTokens} token`}
            </span>
          </div>
          <div className="creative-quick-row">
            <button type="button" className="link-button"
              disabled={entries.length === 0 || selectedEntries.length === entries.length}
              onClick={() => patch({ referenceEntryIds: null })}>全选</button>
            <button type="button" className="link-button"
              disabled={selectedEntries.length === 0}
              onClick={() => patch({ referenceEntryIds: [] })}>清空</button>
            <button type="button" className="secondary-button"
              onClick={() => setShowReferences((open) => !open)}>
              {showReferences ? "收起词条卡" : `选择词条卡（${entries.length}）`}
            </button>
          </div>
        </div>
        {selectedEntries.length > 0 && (
          <div className="creative-quick-row">
            {selectedEntries.slice(0, 12).map((entry) => (
              <button key={entry.key} type="button" className="creative-chip is-active"
                title="点击移除"
                onClick={() => toggleEntry(entry.key)}>
                {entry.name} ×
              </button>
            ))}
            {selectedEntries.length > 12 && (
              <span className="s1-hint">等 {selectedEntries.length} 张</span>
            )}
          </div>
        )}
        {showReferences && (
          <div className="creative-template-library">
            <input className="creative-brief-input" value={entrySearch} aria-label="搜索词条卡"
              placeholder="搜索词条/角色名称、类型或内容…"
              onChange={(event) => setEntrySearch(event.target.value)} />
            {filteredEntries.length === 0 && (
              <p className="s1-hint">{entries.length === 0 ? "还没有可关联的词条或角色。" : "没有匹配的词条或角色。"}</p>
            )}
            {glossaryEntries.length > 0 && (
              <div>
                <p className="s1-hint"><strong>词条卡（词条库）</strong></p>
                <ul className="creative-card-list">
                  {glossaryEntries.slice(0, 40).map((entry) => (
                    <li key={entry.key}>
                      <label className="creative-card-item">
                        <input type="checkbox" checked={selectedEntryKeys.includes(entry.key)}
                          aria-label={`关联词条卡 ${entry.name}`}
                          onChange={() => toggleEntry(entry.key)} />
                        <span>
                          <strong>{entry.name}</strong>
                          <small> · {ENTRY_TYPE_LABELS[entry.type]}</small>
                          <p>{entry.text.slice(0, 70)}{entry.text.length > 70 ? "…" : ""}</p>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {characterEntries.length > 0 && (
              <div>
                <p className="s1-hint"><strong>角色卡（角色库）</strong></p>
                <ul className="creative-card-list">
                  {characterEntries.slice(0, 40).map((entry) => (
                    <li key={entry.key}>
                      <label className="creative-card-item">
                        <input type="checkbox" checked={selectedEntryKeys.includes(entry.key)}
                          aria-label={`关联角色卡 ${entry.name}`}
                          onChange={() => toggleEntry(entry.key)} />
                        <span>
                          <strong>{entry.name}</strong>
                          <small> · {ENTRY_TYPE_LABELS[entry.type]}</small>
                          <p>{entry.text.slice(0, 70)}{entry.text.length > 70 ? "…" : ""}</p>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </div>

      <div className="creative-brief-knowledge">
        <div className="creative-brief-row">
          <div className="creative-brief-picked">
            <strong>关联知识卡</strong>
            <span className="s1-hint">
              {selectedCards.length > 0
                ? `已选 ${selectedCards.length} 张 · ${selectedChars} 字 · 预计约 ${selectedTokens} token`
                : "可勾选本机知识卡作为本次生成的额外参考"}
            </span>
          </div>
          <button type="button" className="secondary-button"
            onClick={() => setShowCards((open) => !open)}>
            {showCards ? "收起知识卡" : `选择知识卡（${cards.length}）`}
          </button>
        </div>
        {knowledgeHint && <p className="s1-hint"><HintTip label="发送说明">{knowledgeHint}</HintTip></p>}
        {selectedCards.length > 0 && (
          <div className="creative-quick-row">
            {selectedCards.map((card) => (
              <button key={card.id} type="button" className="creative-chip is-active"
                title="点击移除"
                onClick={() => toggleCard(card.id)}>
                {card.title} ×
              </button>
            ))}
          </div>
        )}
        {showCards && (
          <div className="creative-template-library">
            <input className="creative-brief-input" value={cardSearch} aria-label="搜索知识卡"
              placeholder="搜索知识卡标题、标签或内容…"
              onChange={(event) => setCardSearch(event.target.value)} />
            {filteredCards.length === 0 && (
              <p className="s1-hint">{cards.length === 0 ? "知识卡库还是空的，可到「知识卡」页添加。" : "没有匹配的知识卡。"}</p>
            )}
            <ul className="creative-card-list">
              {filteredCards.slice(0, 30).map((card) => (
                <li key={card.id}>
                  <label className="creative-card-item">
                    <input type="checkbox" checked={value.knowledgeCardIds.includes(card.id)}
                      aria-label={`关联知识卡 ${card.title}`}
                      onChange={() => toggleCard(card.id)} />
                    <span>
                      <strong>{card.title}</strong>
                      {card.tag && <small> · {card.tag}</small>}
                      <p>{card.content.slice(0, 70)}{card.content.length > 70 ? "…" : ""}</p>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {libraryError && <p className="s1-error" role="alert">{libraryError}</p>}
    </div>
  );
}