import { useCallback, useEffect, useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  ContextPreview, CreativeGenerateResult, CreativeKind, CreativeStudioDraft,
  CreativeStudioGenerateResult, CreativeSuggestion, ModelConfigView, NameMatch,
} from "../types";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { HintTip } from "./HintTip";
import {
  CreativeBriefPanel, EMPTY_CREATIVE_BRIEF, briefHasMaterial, briefToPayload,
  briefReferenceSelection, loadPreviewWithSelection, type CreativeBriefValue,
} from "./CreativeBriefPanel";
import { messageOf } from "../lib/errors";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { AiStreamStatus } from "./AiStreamStatus";

interface CreativeIdeasWorkspaceProps {
  api: WorkbenchApi;
  /** When omitted, the tool runs standalone against the local idea scratchpad. */
  projectId?: string | null;
  kind: CreativeKind;
  readOnly: boolean;
  studioDraft?: CreativeStudioDraft;
  onSaveStudioDraft?: (next: CreativeStudioDraft) => Promise<void>;
}

const EMPTY_STUDIO_DRAFT: CreativeStudioDraft = {
  idea: "", workingTitle: "", synopsis: "", memo: "", outline: { volumes: [] }, bibleEntries: [],
};

const KIND_META: Record<CreativeKind, {
  label: string; button: string; placeholder: string; generating: string;
}> = {
  opening: {
    label: "黄金开篇",
    button: "生成开篇候选",
    generating: "生成中，请耐心等待…",
    placeholder: "例如：都市异能，开场直接追杀，不要铺垫背景",
  },
  golden_finger: {
    label: "金手指 / 脑洞",
    button: "生成金手指 / 脑洞",
    generating: "生成中，请耐心等待…",
    placeholder: "例如：规则怪谈流，金手指要有明确代价和升级空间",
  },
  names: {
    label: "名字",
    button: "生成名字候选",
    generating: "生成中，请耐心等待…",
    placeholder: "例如：古风男频，给男主、女主、反派各起 3 个名字",
  },
};

/** P1-5：黄金开篇 / 金手指与脑洞 / 名字生成器，复用作品上下文。 */
export function CreativeIdeasWorkspace({
  api, projectId, kind, readOnly, studioDraft, onSaveStudioDraft,
}: CreativeIdeasWorkspaceProps) {
  const meta = KIND_META[kind];
  const isStandalone = !projectId;
  const draft = studioDraft ?? EMPTY_STUDIO_DRAFT;
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [brief, setBrief] = useState<CreativeBriefValue>(EMPTY_CREATIVE_BRIEF);
  const [count, setCount] = useState(3);
  const [consent, setConsent] = useState(false);
  const [result, setResult] = useState<CreativeGenerateResult | CreativeStudioGenerateResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showConfig, setShowConfig] = useState(false);
  const [ledgerNonce, setLedgerNonce] = useState(0);
  const [itemBusy, setItemBusy] = useState("");
  const [itemNotices, setItemNotices] = useState<Record<number, string>>({});
  const [matches, setMatches] = useState<Record<number, NameMatch[]>>({});
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();

  const reload = useCallback(async () => {
    try {
      const cardIds = brief.knowledgeCardIds;
      const selection = briefReferenceSelection(brief);
      const [cfg, ctx] = await Promise.all([
        api.getModelConfig(),
        isStandalone
          ? loadPreviewWithSelection(
            () => api.previewCreativeStudio(draft),
            (cards) => api.previewCreativeStudio(draft, cards),
            (cards, sel) => api.previewCreativeStudio(draft, cards, sel),
            (sel) => api.previewCreativeStudio(draft, [], sel),
            cardIds, selection,
          )
          : loadPreviewWithSelection(
            () => api.getCreativeContextPreview(projectId as string),
            (cards) => api.getCreativeContextPreview(projectId as string, cards),
            (cards, sel) => api.getCreativeContextPreview(projectId as string, cards, sel),
            (sel) => api.getCreativeContextPreview(projectId as string, [], sel),
            cardIds, selection,
          ),
      ]);
      setConfig(cfg);
      setPreview(ctx);
      setError("");
    } catch (err) {
      setError(messageOf(err, "读取创意工具配置失败。"));
    }
  }, [api, projectId, isStandalone, draft, brief.knowledgeCardIds, brief.includeMemo, brief.referenceEntryIds]);

  useEffect(() => {
    setResult(null);
    setBrief(EMPTY_CREATIVE_BRIEF);
    setCount(kind === "opening" ? 3 : kind === "golden_finger" ? 4 : 12);
    setConsent(false);
    setItemNotices({});
    setMatches({});
    setNotice("");
  }, [kind, projectId]);

  useEffect(() => { void reload(); }, [reload]);

  const hasOutline = !!preview?.blocks.some(
    (block) => block.key === "outline" && !block.text.startsWith("（暂无"),
  );
  const hasSettings = !!preview?.blocks.some(
    (block) => block.key === "settings" && block.text.trim().length > 0,
  );
  const hasMaterial = isStandalone
    ? Boolean(
      draft.idea.trim() || draft.workingTitle.trim() || draft.synopsis.trim()
      || draft.outline.volumes.length > 0 || draft.bibleEntries.length > 0,
    )
    : hasOutline || hasSettings;

  const generate = async () => {
    if ((!isStandalone && readOnly) || busy) return;
    if (!consent) {
      setError(isStandalone
        ? "请确认发送灵感草稿内容后再生成。"
        : "请确认发送作品现状、大纲与设定后再生成。");
      return;
    }
    if (!hasMaterial && !briefHasMaterial(brief)) {
      setError(isStandalone
        ? "灵感草稿还是空的，请先写下想法，或在创作要求里填写类型、简介或具体指令后再生成。"
        : "作品还没有大纲与设定，请先补充大纲/设定，或在创作要求里填写类型、简介或具体指令后再生成。");
      return;
    }
    const controller = begin();
    setBusy(true); setError(""); setNotice(""); setResult(null); setLiveChars(0);
    setItemNotices({}); setMatches({});
    const stream = {
      signal: controller.signal,
      onDelta: (text: string) => setLiveChars((value) => value + text.length),
    };
    try {
      const briefPayload = briefToPayload(brief);
      const defaultCount = kind === "opening" ? 3 : kind === "golden_finger" ? 4 : 12;
      const countPayload = count !== defaultCount ? { count } : {};
      const next = isStandalone
        ? await api.generateCreativeStudio({
          kind,
          ...briefPayload,
          ...countPayload,
          consentSendContext: true,
          draft,
        }, stream)
        : await api.generateCreative(projectId as string, {
          kind,
          ...briefPayload,
          ...countPayload,
          consentSendContext: true,
        }, stream);
      setResult(next);
    } catch (err) {
      setError(streamFailureMessage(err, "生成失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setBusy(false);
      setLiveChars(0);
      setLedgerNonce((value) => value + 1);
    }
  };

  const contentOf = (item: CreativeSuggestion) =>
    item.note ? `${item.text}\n\n说明：${item.note}` : item.text;

  const saveMaterial = async (index: number, item: CreativeSuggestion) => {
    if ((!isStandalone && readOnly) || itemBusy) return;
    if (isStandalone && !onSaveStudioDraft) return;
    setItemBusy(`material-${index}`); setError(""); setNotice("");
    try {
      if (isStandalone) {
        const block = `【${meta.label}候选】${contentOf(item)}`;
        await onSaveStudioDraft!({
          ...draft,
          idea: draft.idea.trim() ? `${draft.idea.trim()}\n\n${block}` : block,
        });
        setItemNotices((rows) => ({ ...rows, [index]: "已追加到灵感草稿。" }));
      } else {
        const title = kind === "names" ? `名字·${item.text}` : `${meta.label}·${item.text.slice(0, 14)}`;
        await api.createMaterial(projectId as string, {
          title, tags: ["创意", meta.label], body: contentOf(item),
        });
        setItemNotices((rows) => ({ ...rows, [index]: "已存入当前作品素材库。" }));
      }
    } catch (err) {
      setError(messageOf(err, isStandalone ? "追加到灵感草稿失败，请稍后重试。" : "存入素材库失败，请稍后重试。"));
    } finally {
      setItemBusy("");
    }
  };

  const copyItem = async (index: number, item: CreativeSuggestion) => {
    setError(""); setNotice("");
    try {
      await navigator.clipboard.writeText(contentOf(item));
      setNotice(`已复制第 ${index + 1} 条候选到剪贴板。`);
    } catch {
      setError("复制失败，请手动选中文本复制。");
    }
  };

  const savePrompt = async (index: number, item: CreativeSuggestion) => {
    if (itemBusy) return;
    setItemBusy(`prompt-${index}`); setError(""); setNotice("");
    try {
      const title = kind === "names" ? `起名提示·${item.text}` : `${meta.label}·${item.text.slice(0, 14)}`;
      await api.createPrompt({ title, category: "创意", content: contentOf(item) });
      setItemNotices((rows) => ({ ...rows, [index]: "已保存为提示词草稿。" }));
    } catch (err) {
      setError(messageOf(err, "保存提示词失败，请稍后重试。"));
    } finally {
      setItemBusy("");
    }
  };

  const checkName = async (index: number, item: CreativeSuggestion) => {
    if (itemBusy) return;
    if (isStandalone) {
      const term = item.text.trim();
      const found: NameMatch[] = draft.bibleEntries
        .filter((entry) => entry.name === term || entry.name.includes(term)
          || (entry.body && entry.body.includes(term)))
        .map((entry) => ({
          settingId: entry.id, entryType: entry.type, name: entry.name,
          matchedTerms: [term], count: 1,
        }));
      setMatches((rows) => ({ ...rows, [index]: found }));
      return;
    }
    setItemBusy(`check-${index}`); setError("");
    try {
      const found = await api.matchNames(projectId as string, item.text);
      setMatches((rows) => ({ ...rows, [index]: found }));
    } catch (err) {
      setError(messageOf(err, "名字查重失败，请稍后重试。"));
    } finally {
      setItemBusy("");
    }
  };

  const writeName = async (index: number, item: CreativeSuggestion, target: "character" | "lore") => {
    if ((!isStandalone && readOnly) || itemBusy) return;
    setItemBusy(`${target}-${index}`); setError(""); setNotice("");
    try {
      const entryBody = item.note ? `来源：名字生成器。${item.note}` : "来源：名字生成器。";
      if (isStandalone) {
        if (!onSaveStudioDraft) return;
        const entry = {
          id: `cr-${Date.now().toString(36)}-${draft.bibleEntries.length + 1}`,
          type: target === "character" ? "character" as const : "worldview" as const,
          name: item.text,
          body: entryBody,
        };
        await onSaveStudioDraft({ ...draft, bibleEntries: [...draft.bibleEntries, entry] });
        setItemNotices((rows) => ({
          ...rows,
          [index]: target === "character" ? "已存入灵感角色设定。" : "已存入灵感词条。",
        }));
      } else {
        await api.createBibleEntry(projectId as string, {
          type: target === "character" ? "character" : "worldview",
          name: item.text,
          aliases: [],
          fields: {},
          body: entryBody,
        });
        setItemNotices((rows) => ({
          ...rows,
          [index]: target === "character" ? "已写入角色库。" : "已写入词条库。",
        }));
      }
    } catch (err) {
      setError(messageOf(err, isStandalone ? "写入灵感设定失败，请稍后重试。" : "写入作品设定失败，请稍后重试。"));
    } finally {
      setItemBusy("");
    }
  };

  return (
    <section className="s1-section" aria-label={meta.label}>
      <div className="s1-section-heading">
        <h4>{meta.label}</h4>
        <button type="button" className="secondary-button" onClick={() => setShowConfig((value) => !value)}>
          {showConfig ? "收起模型设置" : "模型设置"}
        </button>
      </div>
      {showConfig && <ModelSettingsPanel api={api} readOnly={isStandalone ? false : readOnly}
        config={config} onConfigChange={setConfig}
        projectId={isStandalone ? undefined : (projectId ?? undefined)} ledgerRefresh={ledgerNonce} />}

      <p className="s1-hint">
        <HintTip>
          {kind === "opening" && (isStandalone
            ? "根据灵感草稿写出 3 个约 250–400 字的开篇候选；不写入任何作品正文。"
            : "根据作品现状、大纲与设定写出 3 个约 250–400 字的开篇候选；不写入正文，不建立候选。")}
          {kind === "golden_finger" && "生成带明确限制与冲突的可延续金手指 / 脑洞方案；只作参考，采用前请核对现有设定。"}
          {kind === "names" && (isStandalone
            ? "根据灵感草稿和你的要求起名；可对照灵感设定查重，再把满意的名字存入灵感角色或词条。"
            : "根据作品设定和你的要求起名；可先查重，再把满意的名字显式写入角色库或词条库。")}
          {isStandalone
            ? "只携带灵感草稿中的想法、大纲与设定，不包含任何作品正文。"
            : "只携带作品现状、大纲与设定，不包含任何章节正文。"}
        </HintTip>
      </p>

      <details className="s1-context-block" open>
        <summary>将发送的上下文（{preview?.totalChars ?? 0} 字 / 约 {preview?.estimatedPromptTokens ?? 0} token）</summary>
        {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
          <div key={block.key} className="rewrite-context-block">
            <strong>{block.label}（{block.chars} 字）</strong>
            <p>{block.text}</p>
          </div>
        )) : <p className="s1-hint">暂无上下文。</p>}
      </details>

      <CreativeBriefPanel
        api={api}
        value={brief}
        onChange={setBrief}
        instructionAria={`${meta.label}要求`}
        instructionLabel={kind === "names" ? "起名要求（题材、身份、风格等）" : "具体要求（可选）"}
        instructionPlaceholder={meta.placeholder}
        instructionMaxLength={1200}
        showCount
        count={count}
        countMax={20}
        countLabel={kind === "names" ? "候选名字数" : "候选数量"}
        onCountChange={setCount}
        knowledgeHint="勾选的知识卡、备忘录与词条卡会显示在下方上下文预览里，并随本次生成一并发送。"
        projectId={isStandalone ? undefined : projectId}
        studioMemo={isStandalone ? draft.memo ?? "" : undefined}
        studioEntries={isStandalone ? draft.bibleEntries : undefined}
      />
      <label className="s1-consent">
        <input type="checkbox" checked={consent}
          aria-label={isStandalone ? `确认发送灵感草稿用于${meta.label}` : `确认发送作品设定与大纲用于${meta.label}`}
          onChange={(event) => setConsent(event.target.checked)} />
        {isStandalone
          ? `我确认发送灵感草稿内容用于生成${meta.label}`
          : `我确认发送作品现状、大纲与设定用于生成${meta.label}`}
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button"
          disabled={busy || (!isStandalone && readOnly) || !config?.keyConfigured || !consent}
          onClick={() => void generate()}>
          {busy ? meta.generating : meta.button}
        </button>
        {busy && (
          <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
        )}
        {!busy && error && consent && (isStandalone || !readOnly) && (
          <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
        )}
        {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
        {!isStandalone && readOnly && <span className="s1-hint">当前项目只读，可以查看但不能生成或写入。</span>}
        {!hasMaterial && (
          <span className="s1-hint">
            {isStandalone
              ? "灵感草稿还是空的，请先写下想法，或填写具体要求。"
              : "作品还没有大纲与设定，请先补充或填写具体要求。"}
          </span>
        )}
      </div>

      <AiStreamStatus busy={busy} mode="progress" chars={liveChars} label={`正在生成${meta.label}候选`} />

      {error && <p className="s1-error" role="alert">{error}</p>}
      {notice && <p className="library-status" role="status">{notice}</p>}

      {result && (
        <div className="book-meta-results" aria-label={`${meta.label}候选`}>
          <h4>{meta.label}候选（{result.items.length} 条，尚未写入任何作品内容）</h4>
          <p className="s1-hint">
            模型 {result.model} · {result.totalTokens} token · 约 ¥{result.estimatedCostCny.toFixed(4)} · {result.latencyMs}ms
          </p>
          <ul className={`book-meta-list creative-result-list is-${kind}`}>
            {result.items.map((item, index) => {
              const found = matches[index];
              return (
                <li key={`${index}-${item.text.slice(0, 14)}`} className="book-meta-item">
                  <div className="book-meta-item-body">
                    {kind === "names"
                      ? <strong className="creative-name">{item.text}</strong>
                      : <pre className="s1-draft-text">{item.text}</pre>}
                    {item.note && <p className="s1-hint">{item.note}</p>}
                    {found !== undefined && (
                      <p className="creative-match">
                        {found.length === 0
                          ? (isStandalone
                            ? "查重结果：未与灵感设定重名。"
                            : "查重结果：未与现有设定重名。")
                          : `查重结果：${isStandalone ? "与灵感设定重名" : "与现有设定重名"} —— ${found.map((m) => m.name).join("、")}`}
                      </p>
                    )}
                    {itemNotices[index] && <p className="library-status">{itemNotices[index]}</p>}
                  </div>
                  <div className="creative-item-actions">
                    {kind === "names" && (
                      <>
                        <button type="button" className="secondary-button"
                          disabled={itemBusy === `check-${index}`}
                          onClick={() => void checkName(index, item)}>
                          {itemBusy === `check-${index}` ? "查重中…" : "查重"}
                        </button>
                        <button type="button" className="secondary-button"
                          disabled={(!isStandalone && readOnly) || !!itemBusy}
                          onClick={() => void writeName(index, item, "character")}>
                          {itemBusy === `character-${index}` ? "写入中…" : isStandalone ? "存入灵感角色" : "写入角色库"}
                        </button>
                        <button type="button" className="secondary-button"
                          disabled={(!isStandalone && readOnly) || !!itemBusy}
                          onClick={() => void writeName(index, item, "lore")}>
                          {itemBusy === `lore-${index}` ? "写入中…" : isStandalone ? "存入灵感词条" : "写入词条库"}
                        </button>
                      </>
                    )}
                    <button type="button" className="secondary-button"
                      disabled={(!isStandalone && readOnly) || !!itemBusy}
                      onClick={() => void saveMaterial(index, item)}>
                      {itemBusy === `material-${index}`
                        ? "保存中…"
                        : isStandalone ? "追加到灵感" : "存为素材"}
                    </button>
                    <button type="button" className="secondary-button"
                      disabled={!!itemBusy}
                      onClick={() => void copyItem(index, item)}>
                      复制
                    </button>
                    <button type="button" className="secondary-button"
                      disabled={!!itemBusy}
                      onClick={() => void savePrompt(index, item)}>
                      {itemBusy === `prompt-${index}` ? "保存中…" : "存为提示词"}
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
          {result.note && <p className="s1-hint">{result.note}</p>}
        </div>
      )}
    </section>
  );
}
