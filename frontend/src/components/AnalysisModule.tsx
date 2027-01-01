import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type ReactNode } from "react";
import { type WorkbenchApi } from "../api/client";
import type {
  BookAnalysisConvertTarget, BookAnalysisRecord, BookTemplate, ContextPreview, ModelConfigView, Project,
} from "../types";
import { Icon } from "./Icon";
import { ModelSettingsPanel } from "./ModelSettingsPanel";
import { ModuleHeader } from "./ModuleHeader";
import { buildAnalysisSnapshot } from "../lib/detached";
import { createDetachedHost } from "../lib/detachedHost";
import { messageOf } from "../lib/errors";
import { readTextFile } from "../lib/files";
import { streamFailureMessage, useStreamCancel } from "../lib/useAiStream";
import { AiStreamStatus } from "./AiStreamStatus";

interface AnalysisModuleProps {
  api: WorkbenchApi;
  project: Project | null;
  projectReadOnly?: boolean;
  onContinue?: () => void;
  /** 账号菜单：显示在顶栏「拆书」标题右侧；单机模式不传。 */
  accountMenu?: ReactNode;
}

const MAX_ANALYSIS_CHARS = 1_500_000;

function formatTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "" : new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }).format(date);
}

export function reportToText(record: BookAnalysisRecord): string {
  const report = record.report;
  if (!report) return "";
  const lines = [
    `【拆书报告】${record.title}`,
    `来源：${record.filename} · ${record.charCount.toLocaleString("zh-CN")} 字 · ${record.chapterCount} 章`,
  ];
  if (report.summary) lines.push("", `总评：${report.summary}`);
  if (report.structure) lines.push("", `结构：${report.structure}`);
  if (report.pacing) lines.push("", `节奏：${report.pacing}`);
  if (report.characters.length > 0) {
    lines.push("", "人物：");
    for (const item of report.characters) {
      lines.push(`- ${item.name}${item.role ? `（${item.role}）` : ""}${item.arc ? `：${item.arc}` : ""}`);
    }
  }
  if (report.hooks.length > 0) lines.push("", `钩子 / 爽点：${report.hooks.join("；")}`);
  if (report.style) lines.push("", `文风：${report.style}`);
  if (report.techniques.length > 0) {
    lines.push("", "可借鉴技巧：", ...report.techniques.map((item) => `- ${item}`));
  }
  if (report.advice.length > 0) {
    lines.push("", "写作建议：", ...report.advice.map((item) => `- ${item}`));
  }
  return lines.join("\n");
}

/** P1-4：AI 拆书。导入参考 TXT 作为 app 级只读分析对象，不登记进作品书架。 */
export function AnalysisModule({ api, project, projectReadOnly = false, onContinue, accountMenu }: AnalysisModuleProps) {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [items, setItems] = useState<BookAnalysisRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [importing, setImporting] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [config, setConfig] = useState<ModelConfigView | null>(null);
  const [preview, setPreview] = useState<ContextPreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [instruction, setInstruction] = useState("");
  const [consent, setConsent] = useState(false);
  const [showConfig, setShowConfig] = useState(false);
  const [deleteArmed, setDeleteArmed] = useState(false);
  const [distillKey, setDistillKey] = useState("");
  const [distillDone, setDistillDone] = useState<Record<string, boolean>>({});
  const [convertKey, setConvertKey] = useState("");
  const [convertDone, setConvertDone] = useState<Record<string, boolean>>({});
  const [templates, setTemplates] = useState<BookTemplate[]>([]);
  const [templateName, setTemplateName] = useState("");
  const [templateBusy, setTemplateBusy] = useState("");
  const [templateDeleteArmed, setTemplateDeleteArmed] = useState<string | null>(null);
  const [liveChars, setLiveChars] = useState(0);
  const { begin, cancel } = useStreamCancel();
  const hasTemplateApi = typeof api.listBookTemplates === "function";

  const loadTemplates = useCallback(async () => {
    if (!hasTemplateApi) return;
    try {
      setTemplates(await api.listBookTemplates());
    } catch {
      setTemplates([]);
    }
  }, [api, hasTemplateApi]);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listBookAnalyses();
      setItems(list);
      setSelectedId((current) => current && list.some((item) => item.id === current)
        ? current : list[0]?.id ?? null);
      setError("");
    } catch (err) {
      setItems([]);
      setError(messageOf(err, "拆书列表读取失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    void loadList();
    void loadTemplates();
    api.getModelConfig().then(setConfig).catch(() => setConfig(null));
  }, [api, loadList, loadTemplates]);

  const current = useMemo(
    () => items.find((item) => item.id === selectedId) ?? null,
    [items, selectedId],
  );

  // P2-2：拆书报告拆离窗口（只读快照）。子窗口不访问本地 API，由本窗口推送并在报告变化时同步。
  const [detachedHost] = useState(() => createDetachedHost());
  const [detachNotice, setDetachNotice] = useState("");
  const analysisSnapshot = useMemo(
    () => buildAnalysisSnapshot(current, { subtitle: project?.name ? `${project.name} · 拆书` : "拆书" }),
    [current, project],
  );
  useEffect(() => { detachedHost.publish(analysisSnapshot); }, [detachedHost, analysisSnapshot]);
  useEffect(() => {
    const onMessage = (event: MessageEvent) => { detachedHost.handleMessage(event); };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [detachedHost]);
  const openDetachedAnalysis = useCallback(() => {
    if (!current) return;
    const result = detachedHost.open({
      kind: "analysis", projectId: project?.projectId ?? "", projectName: project?.name ?? "",
      analysisId: current.id, title: `拆书报告 · ${current.title}`,
    }, analysisSnapshot);
    setDetachNotice(result.ok ? "" : "新窗口被浏览器拦截，请允许本站弹出窗口后重试。");
  }, [detachedHost, current, project, analysisSnapshot]);

  useEffect(() => {
    setPreview(null);
    setInstruction("");
    setConsent(false);
    setDeleteArmed(false);
    setDistillDone({});
    setConvertDone({});
    setError("");
    if (!selectedId) return;
    let alive = true;
    setPreviewLoading(true);
    api.getBookAnalysisContextPreview(selectedId)
      .then((next) => { if (alive) setPreview(next); })
      .catch(() => { if (alive) setPreview(null); })
      .finally(() => { if (alive) setPreviewLoading(false); });
    return () => { alive = false; };
  }, [api, selectedId]);

  const refreshPreview = async () => {
    if (!selectedId) return;
    setPreviewLoading(true);
    setError("");
    try {
      setPreview(await api.getBookAnalysisContextPreview(selectedId, instruction.trim()));
    } catch (err) {
      setError(messageOf(err, "读取将发送的文本节选失败。"));
    } finally {
      setPreviewLoading(false);
    }
  };

  const chooseFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setError("");
    setNotice("");
    if (!/\.txt$/i.test(file.name)) {
      setError("仅支持导入 TXT 格式的参考文本（.txt）");
      return;
    }
    let content = "";
    try {
      content = await readTextFile(file);
    } catch {
      setError("TXT 文件读取失败，请重试。");
      return;
    }
    if (!content.trim()) { setError("参考 TXT 内容为空，无法导入。"); return; }
    if (content.length > MAX_ANALYSIS_CHARS) {
      setError(`参考 TXT 超过 ${MAX_ANALYSIS_CHARS.toLocaleString("zh-CN")} 字上限，请拆分后再导入。`);
      return;
    }
    setImporting(true);
    try {
      const created = await api.importBookAnalysis({ filename: file.name, content });
      setItems((rows) => [created, ...rows.filter((item) => item.id !== created.id)]);
      setSelectedId(created.id);
      setNotice(`已导入「${created.title}」作为只读参考；它不会出现在作品书架中。`);
    } catch (err) {
      setError(messageOf(err, "参考 TXT 导入失败，请稍后重试。"));
    } finally {
      setImporting(false);
    }
  };

  const generate = async () => {
    if (!current || busy) return;
    if (!consent) { setError("请先勾选确认发送参考文本节选。"); return; }
    if (!config?.keyConfigured) { setError("请先在「模型设置」中配置模型密钥。"); return; }
    const controller = begin();
    setBusy("generate"); setError(""); setNotice(""); setLiveChars(0);
    try {
      const result = await api.generateBookAnalysis(current.id, {
        consentSendContext: true,
        instruction: instruction.trim(),
      }, {
        signal: controller.signal,
        onDelta: (text) => setLiveChars((value) => value + text.length),
      });
      setItems((rows) => rows.map((item) => item.id === result.analysis.id ? result.analysis : item));
      setPreview(result.contextPreview);
      setConsent(false);
      setNotice(`拆书报告已生成，仅保存在本机拆书区。${result.note}`);
      setDistillDone({});
      setConvertDone({});
      api.getModelConfig().then(setConfig).catch(() => undefined);
    } catch (err) {
      setError(streamFailureMessage(err, "拆解失败，请检查模型配置后重试。", controller.signal.aborted));
    } finally {
      setBusy("");
      setLiveChars(0);
    }
  };

  const remove = async () => {
    if (!current || busy) return;
    setBusy("delete"); setError(""); setNotice("");
    try {
      await api.deleteBookAnalysis(current.id);
      const rest = items.filter((item) => item.id !== current.id);
      setItems(rest);
      setSelectedId(rest[0]?.id ?? null);
      setDeleteArmed(false);
      setNotice("已删除这份拆书参考及其本地正文。");
    } catch (err) {
      setError(messageOf(err, "删除拆书参考失败。"));
    } finally {
      setBusy("");
    }
  };

  const distill = async (kind: "card" | "prompt" | "material" | "style") => {
    if (!current?.report || distillKey) return;
    if (kind === "material" || kind === "style") {
      if (!project) { setError("请先在「作品」里打开一部作品，再沉淀到作品素材或风格档案。"); return; }
      if (projectReadOnly) { setError("当前作品只读，不能写入素材或风格档案。"); return; }
    }
    const text = reportToText(current);
    setDistillKey(kind); setError(""); setNotice("");
    try {
      if (kind === "card") {
        await api.createKnowledgeCard({ title: `拆书·${current.title}`, tag: "拆书", content: text });
        setNotice("已沉淀为知识卡，可在「知识卡」模块查看。");
      } else if (kind === "prompt") {
        await api.createPrompt({ title: `拆书·${current.title}`, category: "拆书", content: text });
        setNotice("已保存为提示词草稿，可在「技能」模块查看和改写。");
      } else if (kind === "material") {
        if (!project) return;
        await api.createMaterial(project.projectId, {
          title: `拆书·${current.title}`, tags: ["拆书"], body: text,
        });
        setNotice("已存入当前作品素材库。");
      } else {
        if (!project) return;
        if (!current.excerpt.trim()) { setError("这份参考没有可用于风格样本的节选。"); return; }
        await api.createStyleSample(project.projectId, {
          label: `拆书参考：${current.title}`, text: current.excerpt, sourceChapterId: null,
        });
        setNotice("已存入当前作品风格档案样本（可在写作台右栏查看与删除）。");
      }
      setDistillDone((done) => ({ ...done, [kind]: true }));
    } catch (err) {
      setError(messageOf(err, "沉淀失败，请稍后重试。"));
    } finally {
      setDistillKey("");
    }
  };

  const convertReport = async (targets: BookAnalysisConvertTarget[], key: string) => {
    if (!current?.report || convertKey) return;
    if (!project) { setError("请先在「作品」里打开一部作品，再转换拆书结果。"); return; }
    if (projectReadOnly) { setError("当前作品只读，不能写入设定、角色库或大纲。"); return; }
    setConvertKey(key); setError(""); setNotice("");
    try {
      const result = await api.convertBookAnalysis(project.projectId, current.id, { targets });
      const parts: string[] = [];
      if (result.settingsCreated.length > 0) parts.push(`新建 ${result.settingsCreated.length} 条设定`);
      if (result.charactersCreated.length > 0) parts.push(`新建 ${result.charactersCreated.length} 个角色`);
      if (result.outlineCreated) {
        parts.push(`追加大纲卷「${result.outlineVolumeTitle}」（${result.outlineChaptersCreated} 章）`);
      }
      if (parts.length === 0) parts.push("没有新增内容");
      const skipped = result.skipped.length > 0 ? `；跳过：${result.skipped.join("、")}` : "";
      setNotice(`已转换到当前作品：${parts.join("、")}${skipped}。${result.note}`);
      setConvertDone((done) => ({ ...done, [key]: true }));
    } catch (err) {
      setError(messageOf(err, "拆书结果转换失败，请稍后重试。"));
    } finally {
      setConvertKey("");
    }
  };

  const report = current?.report ?? null;

  const createTemplate = async () => {
    if (!current?.report || templateBusy) return;
    const name = templateName.trim();
    if (!name) { setError("请输入拆书模板名称。"); return; }
    setTemplateBusy("create"); setError(""); setNotice("");
    try {
      const created = await api.createBookTemplate(current.id, { name });
      setTemplates((rows) => [created, ...rows.filter((item) => item.id !== created.id)]);
      setTemplateName("");
      setNotice(`已把「${current.title}」的结构化拆书报告存为模板「${created.name}」，可复用到其他作品。`);
    } catch (err) {
      setError(messageOf(err, "拆分模板创建失败，请稍后重试。"));
    } finally {
      setTemplateBusy("");
    }
  };

  const applyTemplate = async (template: BookTemplate) => {
    if (templateBusy) return;
    if (!project) { setError("请先在「作品」里打开一部作品，再套用拆书模板。"); return; }
    if (projectReadOnly) { setError("当前作品只读，不能套用拆书模板写入设定、角色或大纲。"); return; }
    setTemplateBusy(`apply:${template.id}`); setError(""); setNotice("");
    try {
      const result = await api.applyBookTemplate(project.projectId, template.id);
      const parts: string[] = [];
      if (result.settingsCreated.length > 0) parts.push(`新建 ${result.settingsCreated.length} 条设定`);
      if (result.charactersCreated.length > 0) parts.push(`新建 ${result.charactersCreated.length} 个角色`);
      if (result.outlineCreated) {
        parts.push(`追加大纲卷「${result.outlineVolumeTitle}」（${result.outlineChaptersCreated} 章）`);
      }
      if (parts.length === 0) parts.push("没有新增内容");
      const skipped = result.skipped.length > 0 ? `；跳过：${result.skipped.join("、")}` : "";
      setNotice(`已套用模板「${template.name}」：${parts.join("、")}${skipped}。${result.note}`);
    } catch (err) {
      setError(messageOf(err, "拆书模板套用失败，请稍后重试。"));
    } finally {
      setTemplateBusy("");
    }
  };

  const removeTemplate = async (template: BookTemplate) => {
    if (templateBusy) return;
    setTemplateBusy(`delete:${template.id}`); setError(""); setNotice("");
    try {
      await api.deleteBookTemplate(template.id);
      setTemplates((rows) => rows.filter((item) => item.id !== template.id));
      setTemplateDeleteArmed(null);
      setNotice(`已删除拆书模板「${template.name}」。`);
    } catch (err) {
      setError(messageOf(err, "删除拆书模板失败，请稍后重试。"));
    } finally {
      setTemplateBusy("");
    }
  };

  return (
    <div className="module-page">
      <ModuleHeader title="拆书" project={project} onContinue={onContinue} accountMenu={accountMenu} />
      <div className="module-scroll">
        <div className="module-body">
          <div className="module-lead">
            <div>
              <p className="eyebrow">BOOK BREAKDOWN</p>
              <h1>拆书</h1>
              <p>
                导入参考 TXT 作为只读分析对象，不登记进作品书架；AI 产出结构、节奏、人物、爽点与文风报告，
                可一键沉淀为知识卡、提示词草稿、当前作品素材或风格参考。
              </p>
            </div>
            <div className="analysis-import">
              <input ref={fileRef} type="file" accept=".txt,text/plain" className="sr-only"
                aria-label="选择参考 TXT 文件" onChange={(event) => void chooseFile(event)} />
              <button type="button" className="primary-button" disabled={importing}
                onClick={() => fileRef.current?.click()}>
                <Icon name="upload" className="h-4 w-4" />
                {importing ? "导入中…" : "导入参考 TXT"}
              </button>
            </div>
          </div>

          {error && <p className="s1-error mt-4" role="alert">{error}</p>}
          {notice && <p className="library-status mt-4" role="status">{notice}</p>}
          {detachNotice && (
            <p className="s1-error mt-4 detached-notice" role="alert">
              {detachNotice}
              <button type="button" className="selection-bar-close" aria-label="关闭窗口提示"
                onClick={() => setDetachNotice("")}>×</button>
            </p>
          )}

          {loading && <p className="s1-hint mt-6">正在读取拆书参考…</p>}
          {!loading && items.length === 0 && (
            <div className="analysis-empty">
              <strong>还没有拆书参考</strong>
              <p>选择本机 TXT 参考文本导入即可开始。参考正文只保存在本机拆书区，不占用作品书架，也不会自动发送给模型。</p>
            </div>
          )}

          {items.length > 0 && (
            <div className="analysis-layout">
              <aside className="analysis-list" aria-label="拆书参考列表">
                {items.map((item) => (
                  <button key={item.id} type="button"
                    className={`analysis-list-item ${item.id === selectedId ? "is-active" : ""}`}
                    onClick={() => { setSelectedId(item.id); setNotice(""); }}>
                    <strong>{item.title}</strong>
                    <span>{item.charCount.toLocaleString("zh-CN")} 字 · {item.chapterCount} 章</span>
                    <em>{item.report ? "已拆解" : "待拆解"}</em>
                  </button>
                ))}
              </aside>

              {current && (
                <article className="analysis-detail" aria-label="拆书详情">
                  <header className="analysis-detail-head">
                    <div>
                      <h2>{current.title}</h2>
                      <p className="s1-hint">
                        {current.filename} · {current.charCount.toLocaleString("zh-CN")} 字 · {current.chapterCount} 章
                        · 导入于 {formatTime(current.createdAt)}
                      </p>
                    </div>
                    <div className="analysis-detail-actions">
                      {!deleteArmed ? (
                        <button type="button" className="secondary-button" disabled={!!busy}
                          onClick={() => setDeleteArmed(true)}>删除参考</button>
                      ) : (
                        <>
                          <button type="button" className="secondary-button" disabled={!!busy}
                            onClick={() => setDeleteArmed(false)}>取消</button>
                          <button type="button" className="danger-button" disabled={!!busy}
                            onClick={() => void remove()}>
                            {busy === "delete" ? "删除中…" : "确认删除"}
                          </button>
                        </>
                      )}
                    </div>
                  </header>

                  {report && (
                    <section className="analysis-report" aria-label="拆书报告">
                      <div className="analysis-report-head">
                        <h3>拆书报告</h3>
                        <span className="s1-hint">
                          {current.model || "模型"} · {current.totalTokens} token · 约 ¥{current.estimatedCostCny.toFixed(4)}
                        </span>
                        <button type="button" className="analysis-detach" aria-label="在新窗口打开拆书报告"
                          title="把拆书报告拆到独立窗口（只读快照），适合放到副屏边写边对照"
                          onClick={openDetachedAnalysis}>
                          <Icon name="popout" className="h-3.5 w-3.5" />在新窗口打开
                        </button>
                      </div>
                      {report.summary && <div className="analysis-summary"><strong>总评</strong><p>{report.summary}</p></div>}
                      <div className="analysis-report-grid">
                        {report.structure && <div className="analysis-card"><h4>结构布局</h4><p>{report.structure}</p></div>}
                        {report.pacing && <div className="analysis-card"><h4>节奏与爽点</h4><p>{report.pacing}</p></div>}
                        {report.style && <div className="analysis-card"><h4>文风特征</h4><p>{report.style}</p></div>}
                      </div>
                      {report.characters.length > 0 && (
                        <div className="analysis-block">
                          <h4>关键人物</h4>
                          <div className="analysis-chars">
                            {report.characters.map((item, index) => (
                              <div key={`${item.name}-${index}`} className="analysis-char">
                                <strong>{item.name}</strong>
                                {item.role && <span>{item.role}</span>}
                                {item.arc && <p>{item.arc}</p>}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                      {report.hooks.length > 0 && (
                        <div className="analysis-block">
                          <h4>钩子 / 爽点</h4>
                          <ul className="analysis-bullets">{report.hooks.map((item, i) => <li key={i}>{item}</li>)}</ul>
                        </div>
                      )}
                      {report.techniques.length > 0 && (
                        <div className="analysis-block">
                          <h4>可借鉴技巧</h4>
                          <ul className="analysis-bullets">{report.techniques.map((item, i) => <li key={i}>{item}</li>)}</ul>
                        </div>
                      )}
                      {report.advice.length > 0 && (
                        <div className="analysis-block">
                          <h4>可执行建议</h4>
                          <ul className="analysis-bullets">{report.advice.map((item, i) => <li key={i}>{item}</li>)}</ul>
                        </div>
                      )}
                      <div className="analysis-distill">
                        <button type="button" className="secondary-button" disabled={!!distillKey}
                          onClick={() => void distill("card")}>
                          {distillKey === "card" ? "保存中…" : distillDone.card ? "已存为知识卡" : "存为知识卡"}
                        </button>
                        <button type="button" className="secondary-button" disabled={!!distillKey}
                          onClick={() => void distill("prompt")}>
                          {distillKey === "prompt" ? "保存中…" : distillDone.prompt ? "已存为提示词" : "存为提示词草稿"}
                        </button>
                        <button type="button" className="secondary-button"
                          disabled={!!distillKey || !project || projectReadOnly}
                          title={!project ? "请先打开一部作品" : projectReadOnly ? "当前作品只读" : ""}
                          onClick={() => void distill("material")}>
                          {distillKey === "material" ? "保存中…" : distillDone.material ? "已存为素材" : "存为当前作品素材"}
                        </button>
                        <button type="button" className="secondary-button"
                          disabled={!!distillKey || !project || projectReadOnly}
                          title={!project ? "请先打开一部作品" : projectReadOnly ? "当前作品只读" : ""}
                          onClick={() => void distill("style")}>
                          {distillKey === "style" ? "保存中…" : distillDone.style ? "已存入风格档案" : "存入风格参考"}
                        </button>
                      </div>
                      {!project && <p className="s1-hint">打开一部作品后，可把报告或开篇节选沉淀为作品素材与风格参考。</p>}
                      <div className="analysis-convert" aria-label="转为当前作品">
                        <div className="analysis-convert-head">
                          <h4>转为当前作品</h4>
                          <span className="s1-hint">把拆书结论写入当前作品的设定、角色库与大纲</span>
                        </div>
                        <div className="analysis-convert-actions">
                          <button type="button" className="secondary-button"
                            disabled={!!convertKey || !project || projectReadOnly}
                            onClick={() => void convertReport(["settings"], "settings")}>
                            {convertKey === "settings" ? "转换中…" : convertDone.settings ? "已转设定" : "转为设定"}
                          </button>
                          <button type="button" className="secondary-button"
                            disabled={!!convertKey || !project || projectReadOnly}
                            onClick={() => void convertReport(["characters"], "characters")}>
                            {convertKey === "characters" ? "转换中…" : convertDone.characters ? "已转角色" : "转为角色"}
                          </button>
                          <button type="button" className="secondary-button"
                            disabled={!!convertKey || !project || projectReadOnly}
                            onClick={() => void convertReport(["outline"], "outline")}>
                            {convertKey === "outline" ? "转换中…" : convertDone.outline ? "已转大纲" : "转为大纲"}
                          </button>
                          <button type="button" className="primary-button"
                            disabled={!!convertKey || !project || projectReadOnly}
                            onClick={() => void convertReport(
                              ["settings", "characters", "outline"], "all",
                            )}>
                            {convertKey === "all" ? "转换中…" : "一键转为设定/角色/大纲"}
                          </button>
                        </div>
                        {!project && (
                          <p className="s1-hint">请先在「作品」里打开一部作品，再一键转换拆书结果。</p>
                        )}
                        {project && projectReadOnly && (
                          <p className="s1-hint">当前作品只读，无法写入设定、角色库或大纲。</p>
                        )}
                      </div>
                      {hasTemplateApi && (
                        <div className="analysis-convert" aria-label="保存为拆书模板">
                          <div className="analysis-convert-head">
                            <h4>存为拆书模板</h4>
                            <span className="s1-hint">保留报告的结构化字段，之后可套用到任意作品</span>
                          </div>
                          <div className="analysis-instruction-row">
                            <label>模板名称
                              <input value={templateName} maxLength={200} aria-label="拆书模板名称"
                                placeholder={`例如：${current.title}三幕结构模板`}
                                onChange={(event) => setTemplateName(event.target.value)} />
                            </label>
                            <button type="button" className="secondary-button"
                              disabled={!!templateBusy || !templateName.trim()}
                              onClick={() => void createTemplate()}>
                              {templateBusy === "create" ? "保存中…" : "存为拆书模板"}
                            </button>
                          </div>
                        </div>
                      )}
                    </section>
                  )}

                  <section className="analysis-generate" aria-label="生成拆书报告">
                    <div className="s1-section-heading">
                      <h4>{report ? "重新拆解" : "AI 拆解"}</h4>
                      <button type="button" className="secondary-button" onClick={() => setShowConfig((v) => !v)}>
                        {showConfig ? "收起模型设置" : "模型设置"}
                      </button>
                    </div>
                    {showConfig && (
                      <ModelSettingsPanel api={api} readOnly={false} config={config}
                        onConfigChange={setConfig} />
                    )}
                    <p className="s1-hint">
                      拆解只发送下面列出的参考文本节选（开篇 / 中段 / 结尾与目录节选）和作者要求，不会上传整本原文。
                    </p>
                    <div className="analysis-instruction-row">
                      <label>拆书要求（可选）
                        <input value={instruction} maxLength={500} aria-label="拆书要求"
                          placeholder="例如：重点分析前三章的留存钩子和爽点节奏"
                          onChange={(event) => setInstruction(event.target.value)} />
                      </label>
                      <button type="button" className="secondary-button" disabled={previewLoading}
                        onClick={() => void refreshPreview()}>
                        {previewLoading ? "更新中…" : "更新节选预览"}
                      </button>
                    </div>
                    <details className="s1-context-block" open>
                      <summary>
                        将发送的文本节选（{preview?.totalChars ?? 0} 字 / 约 {preview?.estimatedPromptTokens ?? 0} token）
                      </summary>
                      {preview && preview.blocks.length > 0 ? preview.blocks.map((block) => (
                        <div key={block.key} className="rewrite-context-block">
                          <strong>{block.label}（{block.chars} 字）</strong>
                          <p>{block.text}</p>
                        </div>
                      )) : <p className="s1-hint">{previewLoading ? "正在准备节选…" : "暂无预览。"}</p>}
                    </details>
                    <label className="s1-consent">
                      <input type="checkbox" checked={consent} aria-label="确认发送参考文本节选"
                        onChange={(event) => setConsent(event.target.checked)} />
                      我确认发送上述参考文本节选给 AI，用于生成仅保存在本机的拆书报告
                    </label>
                    <div className="s1-actions">
                      <button type="button" className="primary-button"
                        disabled={!!busy || !consent || !config?.keyConfigured}
                        onClick={() => void generate()}>
                        {busy === "generate" ? "拆解中，请耐心等待…" : report ? "重新生成拆书报告" : "生成拆书报告"}
                      </button>
                      {busy === "generate" && (
                        <button type="button" className="secondary-button" onClick={cancel}>取消生成</button>
                      )}
                      {!busy && error && consent && config?.keyConfigured && (
                        <button type="button" className="secondary-button" onClick={() => void generate()}>重试</button>
                      )}
                      {!config?.keyConfigured && <span className="s1-hint">请先在「模型设置」中配置 API Key。</span>}
                    </div>
                    <AiStreamStatus busy={busy === "generate"} mode="progress" chars={liveChars} label="正在拆解参考文本" />
                  </section>
                </article>
              )}
            </div>
          )}

          {hasTemplateApi && (
            <section className="analysis-template-library" aria-label="拆书模板库">
              <div className="s1-section-heading">
                <h3>拆书模板库</h3>
                <span className="s1-hint">结构化模板独立保存在本机，套用时按名称去重写入当前作品</span>
              </div>
              {templates.length === 0 ? (
                <p className="s1-hint">还没有拆书模板。在上方已生成的拆书报告里输入名称，即可保存为可复用模板。</p>
              ) : (
                <div className="analysis-template-grid">
                  {templates.map((template) => (
                    <article key={template.id} className="analysis-card">
                      <header className="analysis-report-head">
                        <h4>{template.name}</h4>
                        <span className="s1-hint">
                          {template.sourceTitle || "手动整理"} · {template.characters.length} 人物 · {template.techniques.length} 技巧
                        </span>
                      </header>
                      {template.summary && <p>{template.summary}</p>}
                      <details>
                        <summary>查看结构化内容</summary>
                        {template.structure && <p><strong>结构：</strong>{template.structure}</p>}
                        {template.pacing && <p><strong>节奏：</strong>{template.pacing}</p>}
                        {template.style && <p><strong>文风：</strong>{template.style}</p>}
                        {template.hooks.length > 0 && <p><strong>钩子：</strong>{template.hooks.join("；")}</p>}
                        {template.techniques.length > 0 && <p><strong>技巧：</strong>{template.techniques.join("；")}</p>}
                        {template.advice.length > 0 && <p><strong>建议：</strong>{template.advice.join("；")}</p>}
                      </details>
                      <div className="analysis-distill">
                        <button type="button" className="primary-button"
                          disabled={!!templateBusy || !project || projectReadOnly}
                          title={!project ? "请先打开一部作品" : projectReadOnly ? "当前作品只读" : ""}
                          onClick={() => void applyTemplate(template)}>
                          {templateBusy === `apply:${template.id}` ? "套用中…" : "套用到当前作品"}
                        </button>
                        {templateDeleteArmed === template.id ? (
                          <>
                            <button type="button" className="secondary-button"
                              onClick={() => setTemplateDeleteArmed(null)}>取消</button>
                            <button type="button" className="danger-button" disabled={!!templateBusy}
                              onClick={() => void removeTemplate(template)}>
                              {templateBusy === `delete:${template.id}` ? "删除中…" : "确认删除模板"}
                            </button>
                          </>
                        ) : (
                          <button type="button" className="secondary-button" disabled={!!templateBusy}
                            onClick={() => setTemplateDeleteArmed(template.id)}>删除模板</button>
                        )}
                      </div>
                    </article>
                  ))}
                </div>
              )}
              {!project && templates.length > 0 && (
                <p className="s1-hint">打开一部作品后，可把模板套用到当前作品的设定、角色库与大纲。</p>
              )}
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
