import { useState } from "react";
import { type WorkbenchApi } from "../api/client";
import type { PluginKnowledgeItem, PluginPackage, PluginPromptItem } from "../types";
import { messageOf } from "../lib/errors";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { Icon } from "./Icon";
import { AiStreamStatus } from "./AiStreamStatus";

interface SkillPackGeneratorProps {
  api: WorkbenchApi;
  /** 保存并安装成功后回调：通知市场页刷新并关闭生成面板。 */
  onSaved: (packName: string, promptsAdded: number, cardsAdded: number) => void;
  onCancel: () => void;
}

function splitTags(text: string): string[] {
  return text
    .split(/[,，、;；/]/)
    .map((tag) => tag.trim())
    .filter((tag, index, list) => tag && list.indexOf(tag) === index)
    .slice(0, 12);
}

function emptyPrompt(): PluginPromptItem {
  return { title: "", category: "", content: "" };
}

function emptyCard(): PluginKnowledgeItem {
  return { title: "", tag: "技能", content: "" };
}

/**
 * AI 生成技能包：作者用一段话描述需求 -> 模型给出「提示词模板 + 知识卡」预览 ->
 * 作者可改可删 -> 「保存并安装」走现有插件市场通道写入素材库。
 * 预览阶段不会写入素材库，也不会有任何脚本被执行。
 */
export function SkillPackGenerator({ api, onSaved, onCancel }: SkillPackGeneratorProps) {
  const [idea, setIdea] = useState("");
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState<PluginPackage | null>(null);
  const [tagsText, setTagsText] = useState("");
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();

  const generate = async () => {
    const trimmed = idea.trim();
    if (!trimmed) {
      setError("请先用一句话描述你想要的技能。");
      return;
    }
    const controller = begin();
    setGenerating(true);
    setError("");
    setNote("");
    setLiveChars(0);
    try {
      const result = await api.generateSkillPack({ idea: trimmed }, {
        signal: controller.signal,
        onDelta: (text) => setLiveChars((value) => value + text.length),
      });
      const pkg = result.package;
      setPreview({
        schemaVersion: 1, kind: "pack", version: pkg.version || "1.0.0", author: pkg.author || "",
        id: pkg.id, name: pkg.name, description: pkg.description || "",
        tags: pkg.tags ?? [], prompts: pkg.prompts ?? [], knowledgeCards: pkg.knowledgeCards ?? [],
      });
      setTagsText((pkg.tags ?? []).join("，"));
      setNote(result.note || "这是预览，确认后才会保存。");
    } catch (err) {
      setError(streamFailureMessage(err, "技能包生成失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setGenerating(false);
      setLiveChars(0);
    }
  };

  const updatePrompt = (index: number, patch: Partial<PluginPromptItem>) => {
    if (!preview) return;
    setPreview({
      ...preview,
      prompts: preview.prompts.map((item, i) => (i === index ? { ...item, ...patch } : item)),
    });
  };

  const updateCard = (index: number, patch: Partial<PluginKnowledgeItem>) => {
    if (!preview) return;
    setPreview({
      ...preview,
      knowledgeCards: preview.knowledgeCards.map((item, i) => (i === index ? { ...item, ...patch } : item)),
    });
  };

  const save = async () => {
    if (!preview || saving) return;
    const name = preview.name.trim();
    const prompts = preview.prompts
      .map((item) => ({ title: item.title.trim(), category: (item.category || "").trim(), content: item.content.trim() }))
      .filter((item) => item.title && item.content);
    const knowledgeCards = preview.knowledgeCards
      .map((item) => ({ title: item.title.trim(), tag: (item.tag || "").trim() || "技能", content: item.content.trim() }))
      .filter((item) => item.title && item.content);
    if (!name) {
      setError("技能名不能为空。");
      return;
    }
    if (prompts.length === 0 && knowledgeCards.length === 0) {
      setError("至少保留一条提示词模板或一张知识卡。");
      return;
    }
    const payload: PluginPackage = {
      schemaVersion: 1, id: preview.id, name,
      version: preview.version || "1.0.0",
      author: (preview.author || "").trim(),
      description: (preview.description || "").trim(),
      kind: "pack",
      tags: splitTags(tagsText),
      prompts, knowledgeCards,
    };
    setSaving(true);
    setError("");
    try {
      await api.importMarketplacePlugin(payload);
      const installed = await api.installMarketplacePack(payload.id);
      onSaved(payload.name, installed.promptsAdded, installed.cardsAdded);
    } catch (err) {
      setError(messageOf(err, "技能包保存失败，请稍后重试。"));
    } finally {
      setSaving(false);
    }
  };

  const reset = () => {
    setPreview(null);
    setNote("");
    setError("");
  };

  return (
    <section className="market-generator" aria-label="AI 生成技能包">
      <div className="market-generator-head">
        <strong>AI 生成技能包</strong>
        <button type="button" className="secondary-button" onClick={onCancel} disabled={saving}>
          关闭
        </button>
      </div>
      {!preview ? (
        <>
          <p className="s1-hint">
            用一段话描述你想要的写作技能，例如「女频追妻火葬场开篇的钩子设计，要含提示词模板和检查清单」。
            生成结果只是一份技能包预览，确认后才会写入素材库。
          </p>
          <label className="field-label">技能需求描述
            <textarea className="library-textarea" rows={3} maxLength={2000}
              aria-label="技能需求描述" placeholder="例如：男频都市爽文开篇三章的节奏设计，给出提示词模板和检查清单"
              value={idea} onChange={(event) => { setIdea(event.target.value); setError(""); }} />
          </label>
          {error && <p role="alert" className="form-error">{error}</p>}
          <AiStreamStatus busy={generating} mode="progress" chars={liveChars} label="正在生成技能包" />
          <div className="library-actions">
            <span className="flex-1" />
            {generating && (
              <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
            )}
            <button type="button" className="primary-button" onClick={() => void generate()} disabled={generating}>
              <Icon name="spark" />{generating ? "生成中…" : "生成技能包"}
            </button>
          </div>
        </>
      ) : (
        <>
          {note && <p className="s1-hint" role="status">{note}</p>}
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
            <label className="field-label">技能名
              <input className="text-field" aria-label="技能名" maxLength={120} value={preview.name}
                onChange={(event) => setPreview({ ...preview, name: event.target.value })} />
            </label>
            <label className="field-label">标签（用顿号或逗号分隔）
              <input className="text-field" aria-label="标签" value={tagsText}
                onChange={(event) => setTagsText(event.target.value)} />
            </label>
          </div>
          <label className="field-label">技能描述
            <textarea className="library-textarea" rows={2} maxLength={1000} aria-label="技能描述"
              value={preview.description}
              onChange={(event) => setPreview({ ...preview, description: event.target.value })} />
          </label>
          <div className="market-generator-list">
            <div className="market-generator-list-head">
              <span>提示词模板 {preview.prompts.length} 条</span>
              <button type="button" className="secondary-button" disabled={saving}
                onClick={() => setPreview({ ...preview, prompts: [...preview.prompts, emptyPrompt()] })}>
                <Icon name="plus" />添加提示词
              </button>
            </div>
            {preview.prompts.map((item, index) => (
              <div className="market-generator-item" key={`prompt-${index}`}>
                <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_140px]">
                  <input className="text-field" aria-label={`提示词标题 ${index + 1}`} placeholder="提示词标题"
                    maxLength={120} value={item.title}
                    onChange={(event) => updatePrompt(index, { title: event.target.value })} />
                  <input className="text-field" aria-label={`提示词分类 ${index + 1}`} placeholder="分类，如：大纲"
                    maxLength={40} value={item.category || ""}
                    onChange={(event) => updatePrompt(index, { category: event.target.value })} />
                </div>
                <textarea className="library-textarea" rows={5} aria-label={`提示词内容 ${index + 1}`}
                  value={item.content} onChange={(event) => updatePrompt(index, { content: event.target.value })} />
                <div className="library-actions">
                  <span className="flex-1" />
                  <button type="button" className="secondary-button library-danger" disabled={saving}
                    onClick={() => setPreview({ ...preview, prompts: preview.prompts.filter((_, i) => i !== index) })}>
                    <Icon name="trash" />删除提示词
                  </button>
                </div>
              </div>
            ))}
          </div>
          <div className="market-generator-list">
            <div className="market-generator-list-head">
              <span>知识卡 {preview.knowledgeCards.length} 张</span>
              <button type="button" className="secondary-button" disabled={saving}
                onClick={() => setPreview({ ...preview, knowledgeCards: [...preview.knowledgeCards, emptyCard()] })}>
                <Icon name="plus" />添加知识卡
              </button>
            </div>
            {preview.knowledgeCards.map((item, index) => (
              <div className="market-generator-item" key={`card-${index}`}>
                <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_140px]">
                  <input className="text-field" aria-label={`知识卡标题 ${index + 1}`} placeholder="知识卡标题"
                    maxLength={120} value={item.title}
                    onChange={(event) => updateCard(index, { title: event.target.value })} />
                  <input className="text-field" aria-label={`知识卡标签 ${index + 1}`} placeholder="标签"
                    maxLength={30} value={item.tag || ""}
                    onChange={(event) => updateCard(index, { tag: event.target.value })} />
                </div>
                <textarea className="library-textarea" rows={4} aria-label={`知识卡内容 ${index + 1}`}
                  value={item.content} onChange={(event) => updateCard(index, { content: event.target.value })} />
                <div className="library-actions">
                  <span className="flex-1" />
                  <button type="button" className="secondary-button library-danger" disabled={saving}
                    onClick={() => setPreview({
                      ...preview,
                      knowledgeCards: preview.knowledgeCards.filter((_, i) => i !== index),
                    })}>
                    <Icon name="trash" />删除知识卡
                  </button>
                </div>
              </div>
            ))}
          </div>
          {error && <p role="alert" className="form-error">{error}</p>}
          <div className="library-actions">
            <button type="button" className="secondary-button" onClick={reset} disabled={saving}>
              重新生成
            </button>
            <span className="flex-1" />
            <button type="button" className="primary-button" onClick={() => void save()} disabled={saving}>
              <Icon name="spark" />{saving ? "保存中…" : "保存并安装"}
            </button>
          </div>
        </>
      )}
    </section>
  );
}