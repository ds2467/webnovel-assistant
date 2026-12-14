import { ApiError } from "../api/client";

/**
 * Client-side classification of API failures.
 *
 * The backend returns several distinct `code` values with HTTP 409. Mapping
 * every 409 to "version conflict" hid read-only gates and damaged recovery
 * data behind a misleading message and disabled the recovery-disposal action.
 * This module keeps the code-to-status decisions in one place so the editor,
 * dialogs and status bar all agree on what a failure means.
 */

export type FailureKind =
  | "conflict"
  | "readonly"
  | "recovery"
  | "recovery-invalid"
  | "offline"
  | "error";

export interface FailureInfo {
  kind: FailureKind;
  title: string;
  message: string;
}

const RECOVERY_CODE_PREFIX = "RECOVERY_";

const MESSAGES: Record<FailureKind, { title: string; message: string }> = {
  conflict: {
    title: "不会悄悄覆盖任何一版",
    message: "检测到其他版本修改了正文。你这版仍在编辑器里并已留档到冲突区，自动写入已停止。请选择用哪一版继续。",
  },
  readonly: {
    title: "项目当前只读",
    message: "项目处于只读保护，仅开放查看与恢复处置。请先处置恢复候选或修复健康问题后再写入。",
  },
  recovery: {
    title: "待恢复版本已锁定正文",
    message: "存在尚未接管的未保存修订。为避免覆盖，当前章节已设为只读。",
  },
  "recovery-invalid": {
    title: "恢复数据需人工处置",
    message: "恢复日志与书库正文不一致，草稿已原样保留但无法自动接管。请查看诊断或以磁盘版本为准丢弃损坏的恢复数据。",
  },
  offline: {
    title: "自动写入已暂停",
    message: "本地服务连接中断，草稿仍保留在编辑器中。",
  },
  error: {
    title: "本次写入未完成",
    message: "本地服务未能完成写入，请保留当前页面并重试。",
  },
};

/** Map a thrown value to a stable, user-actionable failure kind. */
export function classifyFailure(error: unknown): FailureInfo {
  let kind: FailureKind = "error";

  if (error instanceof ApiError) {
    const code = error.code.toUpperCase();
    if (code === "PROJECT_READ_ONLY") {
      kind = "readonly";
    } else if (code.startsWith(RECOVERY_CODE_PREFIX)) {
      // RECOVERY_INVALID / RECOVERY_LOG_INVALID / RECOVERY_CHAIN_BROKEN /
      // RECOVERY_*_HASH_MISMATCH / RECOVERY_NO_CANDIDATE / ... all need the
      // disposal exit rather than a generic conflict message.
      kind = "recovery-invalid";
    } else if (code === "STALE_FILE" || error.status === 409) {
      kind = "conflict";
    }
  } else if (error instanceof TypeError) {
    kind = "offline";
  }

  const copy = MESSAGES[kind];
  return { kind, title: copy.title, message: copy.message };
}

/** True when a failure can be cleared by the recovery-disposal workflow. */
export function isRecoveryInvalid(kind: FailureKind): boolean {
  return kind === "recovery-invalid";
}
