import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, type WorkbenchApi } from "../api/client";
import type {
  ChapterMetadata,
  EmergenceCharacterState,
  EmergenceLedgerEntry,
  EmergenceLedgerKind,
  EmergenceLedgerStatus,
  EmergenceView,
  Project,
} from "../types";
import { ModalWindow } from "./ModalWindow";

interface EmergencePanelProps {
  open: boolean;
  onClose: () => void;
  project: Project;
  api: WorkbenchApi;
  chapters: ChapterMetadata[];
  initialChapterId?: string | null;
  readOnly?: boolean;
  onCandidateCreated?: (chapterId: string, candidateId: string) => void;
}

const KIND_LABELS: Record<EmergenceLedgerKind, string> = {
  debt: "欠账", holding: "持有", favor: "人情", event: "事件",
};

const OP_LABELS: Record<string, string> = {
  add: "新增", update: "更新", settle: "结清",
};

function emptyLedgerRow(chapterNo: number): EmergenceLedgerEntry {
  return {
    entryId: "", subject: "", counterparty: "", kind: "event",
    description: "", amount: "", chapter: chapterNo, status: "已记",
  };
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

/** 世界涌现工作台：角色三要件、公开账本、四阶段预览与显式采纳。 */
export function EmergencePanel({
  open, onClose, project, api, chapters, initialChapterId, readOnly = false, onCandidateCreated,
}: EmergencePanelProps) {
  const [view, setView] = useState<EmergenceView | null>(null);
  const [characters, setCharacters] = useState<EmergenceCharacterState[]>([]);
  const [ledger, setLedger] = useState<EmergenceLedgerEntry[]>([]);
  const [dirty, setDirty] = useState(false);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [chapterId, setChapterId] = useState(initialChapterId ?? "");
  const [hint, setHint] = useState("");
  const [consent, setConsent] = useState(false);
  const chaptersRef = useRef(chapters);
  chaptersRef.current = chapters;
  const initialChapterRef = useRef(initialChapterId);
  initialChapterRef.current = initialChapterId;
  const wasOpenRef = useRef(false);

  const applyView = useCallback((next: EmergenceView) => {
    setView(next);
    setCharacters(next.characters);
    setLedger(next.ledger);
    setDirty(false);
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const next = await api.getEmergence(project.projectId);
      applyView(next);
    } catch (err) {
      setError(messageOf(err, "世界涌现状态读取失败。"));
    } finally {
      setLoading(false);
    }
  }, [api, project.projectId, applyView]);

  // Reset and load only on the closed -> open transition. Chapter list
  // refreshes while the panel is open must never discard unsaved character or
  // ledger edits.
  useEffect(() => {
    if (!open) {
      wasOpenRef.current = false;
      return;
    }
    if (wasOpenRef.current) return;
    wasOpenRef.current = true;
    setError("");
    setNotice("");
    setHint("");
    setConsent(false);
    const list = chaptersRef.current;
    const preferred = initialChapterRef.current;
    setChapterId(
      preferred && list.some((item) => item.id === preferred)
        ? preferred
        : list[0]?.id ?? "",
    );
    void load();
  }, [open, load]);

  // Keep the target chapter valid when the catalog changes while open without
  // touching other form fields.
  useEffect(() => {
    if (!open) return;
    setChapterId((current) => {
      if (current && chapters.some((item) => item.id === current)) return current;
      if (initialChapterId && chapters.some((item) => item.id === initialChapterId)) {
        return initialChapterId;
      }
      return chapters[0]?.id ?? "";
    });
  }, [chapters, initialChapterId, open]);

  const selectedChapter = useMemo(
    () => chapters.find((item) => item.id === chapterId) ?? null,
    [chapters, chapterId],
  );
  const pending = view?.pendingPreview ?? null;
  const stale = pending ? pending.baseRevision !== view?.revision : false;
  const chapterNo = selectedChapter?.order ?? 1;

  const updateCharacter = (entryId: string, field: keyof EmergenceCharacterState, value: string) => {
    setCharacters((rows) => rows.map((row) =>
      row.entryId === entryId ? { ...row, [field]: value } : row,
    ));
    setDirty(true);
    setNotice("");
  };

  const updateLedger = (
    index: number, field: keyof EmergenceLedgerEntry, value: string | number,
  ) => {
    setLedger((rows) => rows.map((row, i) => (i === index ? { ...row, [field]: value } : row)));
    setDirty(true);
    setNotice("");
  };

  const removeCharacter = (entryId: string) => {
    setCharacters((rows) => rows.filter((row) => row.entryId !== entryId));
    setDirty(true);
    setNotice("已从本次涌现角色中移除；不会删除角色库里的原条目。");
  };

  const saveState = async () => {
    if (!view || readOnly || busy) return;
    setBusy("saving");
    setError("");
    setNotice("");
    try {
      const next = await api.updateEmergenceState(project.projectId, {
        expectedRevision: view.revision,
        characters: characters.map((row) => ({ ...row })),
        ledger: ledger.map((row) => ({ ...row })),
      });
      applyView(next);
      setNotice("角色状态与账本已保存。");
    } catch (err) {
      setError(messageOf(err, "保存涌现状态失败。"));
    } finally {
      setBusy("");
    }
  };

  const syncCharacters = async () => {
    if (!view || readOnly || busy) return;
    if (dirty) {
      setError("请先保存当前修改，再从角色库同步。");
      return;
    }
    setBusy("syncing");
    setError("");
    setNotice("");
    try {
      const next = await api.syncEmergenceCharacters(project.projectId, view.revision);
      applyView(next);
      const added = next.characters.length - (view.characters.length);
      setNotice(added > 0
        ? `已从角色库同步 ${added} 个新角色，已有角色的目标与秘密保持不变。`
        : "已从角色库同步角色名称与定位。");
    } catch (err) {
      setError(messageOf(err, "同步角色库失败。"));
    } finally {
      setBusy("");
    }
  };

  const generate = async () => {
    if (!view || readOnly || busy) return;
    if (!consent) {
      setError("请先勾选确认发送本次上下文。");
      return;
    }
    if (dirty) {
      setError("请先保存角色状态与账本，再生成预览。");
      return;
    }
    if (!chapterId) {
      setError("请先选择目标章节。");
      return;
    }
    setBusy("generating");
    setError("");
    setNotice("");
    try {
      const next = await api.generateEmergencePreview(project.projectId, {
        chapterId,
        hint: hint.trim(),
        consentSendContext: consent,
        expectedRevision: view.revision,
      });
      applyView(next);
      setConsent(false);
      setNotice(
        `预览已生成：依次完成 ${next.pendingPreview?.actions.length ?? 0} 个角色出手、碰撞裁决和落笔成章。`,
      );
    } catch (err) {
      setError(messageOf(err, "世界涌现生成失败，请稍后重试。"));
      await load();
    } finally {
      setBusy("");
    }
  };

  const discard = async () => {
    if (!view?.pendingPreview || readOnly || busy) return;
    setBusy("discarding");
    setError("");
    setNotice("");
    try {
      const next = await api.discardEmergencePreview(project.projectId, view.pendingPreview.previewId);
      applyView(next);
      setNotice("已放弃本次预览，账本没有变化。");
    } catch (err) {
      setError(messageOf(err, "放弃预览失败。"));
    } finally {
      setBusy("");
    }
  };

  const adopt = async () => {
    if (!view?.pendingPreview || readOnly || busy) return;
    setBusy("adopting");
    setError("");
    setNotice("");
    try {
      const result = await api.adoptEmergencePreview(project.projectId, {
        previewId: view.pendingPreview.previewId,
        expectedRevision: view.revision,
        confirmation: "采纳本章",
      });
      onCandidateCreated?.(result.candidate.chapterId, result.candidate.candidateId);
      const next = await api.getEmergence(project.projectId);
      applyView(next);
      setNotice(`已写入 AI 候选「${result.candidate.title}」并更新账本；可在「更多功能 → 候选」中查看正文。`);
    } catch (err) {
      setError(messageOf(err, "采纳本章失败。"));
      await load();
    } finally {
      setBusy("");
    }
  };

  if (!open) return null;

  return (
    <ModalWindow
      label="世界涌现" title="世界涌现 · 单章生成" panelClassName="emergence-panel" onClose={onClose}>
      <div className="emergence-body">
        <p className="modal-subtitle">
          每个角色只按自己的目标、打算和秘密独立出手，再碰撞出事实并滚动公开账本；
          生成只出预览，采纳后才会写入 AI 候选并记账。
        </p>

        {error && <p className="bible-error emergence-banner" role="alert">{error}</p>}
        {notice && <p className="bible-notice emergence-banner" role="status">{notice}</p>}
        {readOnly && <p className="bible-readonly">项目处于只读保护状态，只能查看世界涌现状态。</p>}

        {loading && !view && <p className="s1-hint">正在读取世界涌现状态…</p>}

        {view && (
          <>
            <section className="emergence-section">
              <div className="emergence-section-head">
                <div>
                  <h4>角色状态 <small>与角色库条目关联</small></h4>
                  <p className="emergence-help">
                    从角色库同步角色；这里只维护「想要 / 本章打算 / 只有自己知道」，不会改写圣经正文。
                  </p>
                </div>
                <div className="emergence-head-actions">
                  <button type="button" className="secondary-button" disabled={readOnly || !!busy || dirty}
                    title={dirty ? "请先保存当前修改" : "从角色库同步角色名称与定位"}
                    onClick={() => void syncCharacters()}>
                    {busy === "syncing" ? "同步中…" : "同步角色库"}
                  </button>
                  <button type="button" className="primary-button" disabled={readOnly || !!busy || !dirty}
                    onClick={() => void saveState()}>
                    {busy === "saving" ? "保存中…" : "保存状态"}
                  </button>
                </div>
              </div>

              {characters.length === 0 ? (
                <div className="emergence-empty">
                  <p>还没有涌现角色。先从「作品设定 → 角色库」准备角色，再点击「同步角色库」。</p>
                  <p>
                    角色库中现有 {view.libraryCharacters.length} 个角色
                    {view.libraryCharacters.length > 0 ? `：${view.libraryCharacters.map((c) => c.name).join("、")}` : "。"}
                  </p>
                </div>
              ) : (
                <div className="emergence-character-grid">
                  {characters.map((character) => (
                    <article key={character.entryId} className="emergence-character-card">
                      <header>
                        <strong>{character.name}</strong>
                        <span>{character.role || "未填写定位"}</span>
                        <button type="button" className="emergence-row-remove" disabled={readOnly || !!busy}
                          aria-label={`移除涌现角色 ${character.name}`} onClick={() => removeCharacter(character.entryId)}>
                          移除
                        </button>
                      </header>
                      <label>
                        <span>想要什么</span>
                        <textarea rows={2} value={character.want} disabled={readOnly || !!busy}
                          placeholder="较长期的目标"
                          onChange={(event) => updateCharacter(character.entryId, "want", event.target.value)} />
                      </label>
                      <label>
                        <span>这一章打算</span>
                        <textarea rows={2} value={character.plan} disabled={readOnly || !!busy}
                          placeholder="本章准备怎么做"
                          onChange={(event) => updateCharacter(character.entryId, "plan", event.target.value)} />
                      </label>
                      <label className="is-secret">
                        <span>只有自己知道</span>
                        <textarea rows={2} value={character.secret} disabled={readOnly || !!busy}
                          placeholder="不会发给其他角色"
                          onChange={(event) => updateCharacter(character.entryId, "secret", event.target.value)} />
                      </label>
                    </article>
                  ))}
                </div>
              )}

              {view.libraryCharacters.some((item) => !item.imported) && (
                <p className="emergence-unimported">
                  角色库还有未加入涌现的角色：
                  {view.libraryCharacters.filter((item) => !item.imported).map((item) => item.name).join("、")}
                  。点击上方「同步角色库」即可加入，不影响已有角色的目标与秘密。
                </p>
              )}
            </section>

            <section className="emergence-section">
              <div className="emergence-section-head">
                <div>
                  <h4>公开账本 <small>所有角色共享，每采纳一章滚动一次</small></h4>
                  <p className="emergence-help">记录谁欠谁、钱物在谁手里、人情往来；可手动增改，采纳时会叠加增量。</p>
                </div>
                <button type="button" className="secondary-button" disabled={readOnly || !!busy}
                  onClick={() => { setLedger((rows) => [...rows, emptyLedgerRow(chapterNo)]); setDirty(true); }}>
                  + 加一条账
                </button>
              </div>
              {ledger.length === 0 ? (
                <p className="emergence-empty">账本为空。可以先加一条初始账，或让碰撞裁决自动产生账目。</p>
              ) : (
                <div className="emergence-table-wrap">
                  <table className="emergence-ledger-table">
                    <thead>
                      <tr>
                        <th>谁</th><th>对谁</th><th>类型</th><th>记什么</th>
                        <th>多少</th><th>章</th><th>状态</th><th />
                      </tr>
                    </thead>
                    <tbody>
                      {ledger.map((row, index) => (
                        <tr key={row.entryId || `new-${index}`}>
                          <td><input aria-label={`账本第${index + 1}行 主体`} value={row.subject}
                            disabled={readOnly || !!busy}
                            onChange={(e) => updateLedger(index, "subject", e.target.value)} /></td>
                          <td><input aria-label={`账本第${index + 1}行 对手方`} value={row.counterparty}
                            disabled={readOnly || !!busy}
                            onChange={(e) => updateLedger(index, "counterparty", e.target.value)} /></td>
                          <td><select aria-label={`账本第${index + 1}行 类型`} value={row.kind}
                            disabled={readOnly || !!busy}
                            onChange={(e) => updateLedger(index, "kind", e.target.value as EmergenceLedgerKind)}>
                            {(Object.keys(KIND_LABELS) as EmergenceLedgerKind[]).map((kind) => (
                              <option key={kind} value={kind}>{KIND_LABELS[kind]}</option>
                            ))}
                          </select></td>
                          <td><input aria-label={`账本第${index + 1}行 说明`} value={row.description}
                            disabled={readOnly || !!busy}
                            onChange={(e) => updateLedger(index, "description", e.target.value)} /></td>
                          <td><input aria-label={`账本第${index + 1}行 数额`} value={row.amount}
                            disabled={readOnly || !!busy}
                            onChange={(e) => updateLedger(index, "amount", e.target.value)} /></td>
                          <td><input className="is-number" type="number" min={0}
                            aria-label={`账本第${index + 1}行 章号`} value={row.chapter}
                            disabled={readOnly || !!busy}
                            onChange={(e) => updateLedger(index, "chapter", Number(e.target.value) || 0)} /></td>
                          <td><select aria-label={`账本第${index + 1}行 状态`} value={row.status}
                            disabled={readOnly || !!busy}
                            onChange={(e) => updateLedger(index, "status", e.target.value as EmergenceLedgerStatus)}>
                            <option value="已记">已记</option><option value="已了">已了</option>
                          </select></td>
                          <td><button type="button" className="emergence-row-remove" disabled={readOnly || !!busy}
                            aria-label={`删除账本第${index + 1}行`}
                            onClick={() => { setLedger((rows) => rows.filter((_, i) => i !== index)); setDirty(true); }}>
                            删
                          </button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="emergence-section emergence-generate">
              <div className="emergence-section-head">
                <h4>生成单章预览</h4>
                <span className="emergence-cost">将调用 {characters.length + 2} 次模型（各自出手 + 碰撞 + 落笔）</span>
              </div>
              <div className="emergence-generate-row">
                <label>
                  <span>目标章节</span>
                  <select aria-label="目标章节" value={chapterId} disabled={!!busy || dirty}
                    onChange={(e) => setChapterId(e.target.value)}>
                    {chapters.length === 0 && <option value="">暂无章节</option>}
                    {chapters.map((item) => (
                      <option key={item.id} value={item.id}>第 {item.order} 章 · {item.title}</option>
                    ))}
                  </select>
                </label>
                <label className="emergence-hint-field">
                  <span>作者提示（可选）</span>
                  <input aria-label="作者提示" value={hint} maxLength={500} disabled={!!busy || dirty}
                    placeholder="如：节奏快一点，让对手先出招" onChange={(e) => setHint(e.target.value)} />
                </label>
              </div>
              <label className="consent-check emergence-consent">
                <input type="checkbox" checked={consent} disabled={!!busy || !!pending || readOnly}
                  onChange={(e) => setConsent(e.target.checked)} />
                <span>确认发送本次角色状态、账本与章节信息给 AI（只发送你勾选后的本次上下文）</span>
              </label>
              <div className="emergence-generate-actions">
                {dirty && <span className="emergence-warn">有未保存修改，请先点击「保存状态」。</span>}
                <button type="button" className="primary-button"
                  disabled={readOnly || !!busy || dirty || !consent || !chapterId || characters.length === 0 || !!pending}
                  onClick={() => void generate()}>
                  {busy === "generating" ? "生成中，请耐心等待…" : pending ? "已有待采纳预览" : "生成一章预览"}
                </button>
              </div>
              {pending && (
                <p className="emergence-help">
                  当前预览基于第 {pending.chapterNumber} 章「{pending.chapterTitle}」，请先采纳或放弃，再生成新的预览。
                </p>
              )}
            </section>

            {pending && (
              <section className="emergence-preview" aria-label="世界涌现预览">
                <div className="emergence-preview-head">
                  <div>
                    <h4>预览：第 {pending.chapterNumber} 章 · {pending.title || "未命名"}</h4>
                    <p className="emergence-help">
                      {pending.model || "模型"} · {pending.totalTokens} tokens · 估算 ¥{pending.estimatedCostCny.toFixed(4)}
                      {pending.truncated ? " · 输出可能被截断" : ""}
                    </p>
                  </div>
                  <div className="emergence-preview-actions">
                    <button type="button" className="secondary-button" disabled={!!busy || readOnly}
                      onClick={() => void discard()}>
                      {busy === "discarding" ? "放弃中…" : "放弃预览"}
                    </button>
                    <button type="button" className="primary-button" disabled={!!busy || readOnly || stale}
                      onClick={() => void adopt()}>
                      {busy === "adopting" ? "采纳中…" : "采纳本章（写入候选并记账）"}
                    </button>
                  </div>
                </div>
                {stale && <p className="emergence-warn" role="alert">状态已变化，此预览已过期，请放弃后重新生成。</p>}

                <div className="emergence-stage">
                  <h5><span>2</span>各自出手（信息不对称，彼此不知情）</h5>
                  <div className="emergence-actions">
                    {pending.actions.map((action) => (
                      <div key={`${action.characterId}-${action.characterName}`} className="emergence-action-card">
                        <strong>{action.characterName}</strong>：{action.action}
                        {action.hiddenMotive && <small>隐藏动因：{action.hiddenMotive}</small>}
                      </div>
                    ))}
                  </div>
                </div>

                <div className="emergence-stage">
                  <h5><span>3</span>碰撞裁决</h5>
                  {pending.collision.events.map((event, index) => (
                    <p key={index} className="emergence-event">{event}</p>
                  ))}
                  <div className="emergence-tags">
                    <span className="is-win">占上风：{pending.collision.winners.join("、") || "无"}</span>
                    <span className="is-lose">吃亏：{pending.collision.losers.join("、") || "无"}</span>
                  </div>
                  {pending.ledgerDelta.length > 0 && (
                    <div className="emergence-deltas">
                      <b>账本变化</b>
                      {pending.ledgerDelta.map((delta, index) => (
                        <p key={index}>
                          <em>{OP_LABELS[delta.op] ?? delta.op}</em>
                          {delta.subject || "（未定）"} → {delta.counterparty || "（未定）"}：{delta.description}
                          {delta.amount ? ` ${delta.amount}` : ""}
                        </p>
                      ))}
                    </div>
                  )}
                  <p className="emergence-help">采纳后的账本（{pending.ledgerAfter.length} 条）：</p>
                  <ul className="emergence-ledger-after">
                    {pending.ledgerAfter.map((entry) => (
                      <li key={entry.entryId}>
                        {entry.subject} 对 {entry.counterparty}：{entry.description}
                        {entry.amount ? `（${entry.amount}）` : ""} · 第{entry.chapter}章 · {entry.status}
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="emergence-stage">
                  <h5><span>4</span>落笔成章</h5>
                  <pre className="emergence-prose">{pending.prose}</pre>
                </div>
              </section>
            )}

            {view.adoptions.length > 0 && (
              <section className="emergence-section">
                <h4>采纳记录</h4>
                <ul className="emergence-adoptions">
                  {[...view.adoptions].reverse().slice(0, 5).map((item) => (
                    <li key={item.adoptionId}>
                      <span>第 {item.chapterNumber} 章 · {item.title}</span>
                      <em>{item.rolledBackAt ? "已随候选回滚" : "已记入账本"}</em>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </>
        )}
      </div>
    </ModalWindow>
  );
}