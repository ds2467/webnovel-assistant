import { useEffect, useMemo, useState } from "react";
import type { WorkbenchApi } from "../api/client";
import type { PromptCard } from "../types";
import { HintTip } from "./HintTip";

export interface PromptTemplateSelection {
  templateTitle: string;
  templateContent: string;
}

interface PromptTemplatePickerProps {
  api: WorkbenchApi;
  value: PromptTemplateSelection;
  onChange: (next: PromptTemplateSelection) => void;
  disabled?: boolean;
  hint?: string;
}

/**
 * P1-10: shared prompt-template picker for in-project AI tools (draft /
 * continue / review / deflavor / selection rewrite). Loads the local prompt
 * library, lets the author pick or remove one template and previews its
 * content. Nothing is sent until the author picks a template; empty selection
 * keeps the legacy instruction-only request unchanged.
 */
export function PromptTemplatePicker({
  api, value, onChange, disabled = false, hint,
}: PromptTemplatePickerProps) {
  const [prompts, setPrompts] = useState<PromptCard[]>([]);
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    if (typeof api.listPrompts !== "function") {
      setPrompts([]);
      return () => { alive = false; };
    }
    api.listPrompts()
      .then((list) => { if (alive) setPrompts(Array.isArray(list) ? list : []); })
      .catch(() => {
        if (alive) {
          setPrompts([]);
          setLoadFailed(true);
        }
      });
    return () => { alive = false; };
  }, [api]);

  const filtered = useMemo(() => {
    const keyword = search.trim().toLowerCase();
    if (!keyword) return prompts;
    return prompts.filter((prompt) => (
      prompt.title.toLowerCase().includes(keyword)
      || (prompt.category || "").toLowerCase().includes(keyword)
      || prompt.content.toLowerCase().includes(keyword)
    ));
  }, [prompts, search]);

  const pick = (prompt: PromptCard) => {
    onChange({ templateTitle: prompt.title, templateContent: prompt.content });
    setOpen(false);
  };

  const clear = () => onChange({ templateTitle: "", templateContent: "" });

  return (
    <div className="prompt-template-picker">
      <div className="creative-brief-row">
        <div className="creative-brief-picked">
          {value.templateContent ? (
            <>
              <span>已选模板：<strong>{value.templateTitle || "自定义模板"}</strong></span>
              <button type="button" className="link-button" disabled={disabled} onClick={clear}>移除</button>
            </>
          ) : (
            <span className="s1-hint"><HintTip label="模板说明">{hint ?? "提示词模板库：选择一个模板作为核心指令，也可不选直接填写。"}</HintTip></span>
          )}
        </div>
        <button type="button" className="secondary-button" disabled={disabled} aria-expanded={open}
          onClick={() => setOpen((shown) => !shown)}>
          {open ? "收起模板库" : `选择模板（${prompts.length}）`}
        </button>
      </div>
      {value.templateContent && (
        <details className="s1-context-block">
          <summary>查看当前模板内容（{value.templateContent.length} 字）</summary>
          <pre className="s1-draft-text">{value.templateContent}</pre>
        </details>
      )}
      {open && (
        <div className="creative-template-library">
          <input className="creative-brief-input" value={search} aria-label="搜索提示词模板"
            placeholder="搜索模板标题、分类或内容…"
            onChange={(event) => setSearch(event.target.value)} />
          {loadFailed && <p className="s1-hint">提示词模板读取失败，可稍后重试或直接填写附加要求。</p>}
          <ul className="creative-template-list">
            {filtered.length === 0 && (
              <li className="s1-hint">
                {prompts.length === 0 ? "提示词库还没有模板，可到「提示词」页添加。" : "没有匹配的模板。"}
              </li>
            )}
            {filtered.slice(0, 30).map((prompt) => (
              <li key={prompt.id}>
                <button type="button" className="creative-template-item" onClick={() => pick(prompt)}>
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
  );
}