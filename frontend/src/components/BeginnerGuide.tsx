import { useState } from "react";
import { GUIDE_DISMISSED_KEY, readPreference, writePreference } from "../lib/preferences";
import { Icon } from "./Icon";

const STEPS = [
  { title: "新建或导入作品", text: "在「作品」里新建本地书库，或导入已有 TXT / Markdown / DOCX 书稿并预览分章；所有正文都保存在你选择的本地目录。" },
  { title: "左栏写章节与设定", text: "章节列表上方有作品设定、备忘录、角色库、词条库和世界涌现，大纲与章卡在编辑区顶部随时查阅；设定越完整，AI 越不容易跑偏。" },
  { title: "右栏让 AI 给建议", text: "续写、审查、细纲、去味产生的都只是候选草稿；只有你点「采纳」才会写入正文，随时可回滚。" },
  { title: "一级页面开箱即用", text: "「创意」「技能」「知识卡」不依附作品，有灵感就能用；技能库已内置一批通用模板，可随时恢复。" },
];

/**
 * P2-11: lightweight, dismissible onboarding shown on the works (first-level) page.
 * The dismiss state persists both locally and in the backend UI preferences.
 */
export function BeginnerGuide() {
  const [dismissed, setDismissed] = useState(() => readPreference(GUIDE_DISMISSED_KEY) === "1");
  if (dismissed) return null;
  const dismiss = () => {
    writePreference(GUIDE_DISMISSED_KEY, "1");
    setDismissed(true);
  };
  return (
    <section className="beginner-guide" aria-label="新手引导">
      <header className="beginner-guide-head">
        <div>
          <p className="eyebrow">QUICK START</p>
          <h2>第一次用拾墨？四步上手</h2>
        </div>
        <button type="button" className="secondary-button beginner-guide-dismiss" onClick={dismiss}>
          <Icon name="close" />收起引导
        </button>
      </header>
      <ol className="beginner-guide-steps">
        {STEPS.map((step, index) => (
          <li key={step.title} className="beginner-guide-step">
            <span className="beginner-guide-index">{index + 1}</span>
            <div>
              <strong>{step.title}</strong>
              <p>{step.text}</p>
            </div>
          </li>
        ))}
      </ol>
      <p className="beginner-guide-foot">收起后不再自动出现，不影响任何功能；书库与回收站都只读写本机。</p>
    </section>
  );
}