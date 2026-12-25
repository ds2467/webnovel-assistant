import type { CreativeStudioDraft } from "../types";
import { HintTip } from "./HintTip";

interface CreativeStudioDraftPanelProps {
  draft: CreativeStudioDraft;
  onChange: (patch: Partial<CreativeStudioDraft>) => void;
  onSave: () => void;
  saving: boolean;
  updatedAt: string | null;
  error: string;
  notice: string;
}

function formatSavedAt(value: string | null): string {
  if (!value) return "尚未保存";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "已保存";
  return `已保存 ${new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).format(date)}`;
}

/** App-level free-form idea scratchpad shown above the standalone creative tools. */
export function CreativeStudioDraftPanel({
  draft, onChange, onSave, saving, updatedAt, error, notice,
}: CreativeStudioDraftPanelProps) {
  return (
    <section className="s1-section creative-studio-draft" aria-label="独立灵感草稿">
      <div className="s1-section-heading">
        <h4>独立灵感草稿 <span className="creative-studio-badge">不依附作品</span></h4>
        <span className="s1-hint">{formatSavedAt(updatedAt)}</span>
      </div>
      <p className="s1-hint">
        <HintTip>有想法随时写在这里。下面所有创意工具都会参考这份草稿；没有打开作品也能直接用。</HintTip>
      </p>
      <label>灵感与想法
        <textarea aria-label="灵感与想法" value={draft.idea} rows={4} maxLength={6000}
          placeholder="例如：蒸汽港口常年大雾，修表匠发现一块停摆的怀表能预知三息后的未来，但每次使用都会忘记一段记忆……"
          onChange={(event) => onChange({ idea: event.target.value })} />
      </label>
      <div className="creative-studio-row">
        <label>工作书名（可选）
          <input aria-label="灵感工作书名" value={draft.workingTitle} maxLength={200}
            placeholder="随手起个工作名，之后可用书名工具完善"
            onChange={(event) => onChange({ workingTitle: event.target.value })} />
        </label>
        <label>现有简介（可选）
          <textarea aria-label="灵感简介" value={draft.synopsis} rows={2} maxLength={2000}
            placeholder="一句话梗概或卖点，之后可用简介工具扩写"
            onChange={(event) => onChange({ synopsis: event.target.value })} />
        </label>
      </div>
      <label>灵感备忘录（可选）
        <textarea aria-label="灵感备忘录" value={draft.memo ?? ""} rows={2} maxLength={6000}
          placeholder="写作提醒、伏笔、禁忌等；创意工具里可选择是否随请求关联这份备忘录"
          onChange={(event) => onChange({ memo: event.target.value })} />
      </label>
      <div className="s1-actions">
        <button type="button" className="primary-button" disabled={saving} onClick={onSave}>
          {saving ? "保存中…" : "保存灵感草稿"}
        </button>
        <span className="s1-hint"><HintTip>大纲、细纲和设定可在下方对应工具里继续补充。</HintTip></span>
      </div>
      {error && <p className="s1-error" role="alert">{error}</p>}
      {notice && <p className="library-status" role="status">{notice}</p>}
    </section>
  );
}