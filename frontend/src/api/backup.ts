import type {
  AutoBackupResult,
  AutoBackupSettingsInput,
  BackupResult,
  BackupStatus,
  CloudSyncStatus,
  ExportFormat,
  ExportResult,
  GrantToken,
  RestoreResult,
} from "../types";
import type { ApiRuntime } from "./core";

export const backupMethods = {
  issueGrant(this: ApiRuntime, projectId: string, kind: "export" | "backup" | "restore", root: string): Promise<GrantToken> {
    return this.request(
      `/api/v1/projects/${projectId}/grants`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ kind, root }),
      },
      true,
    );
  },

  exportChapters(this: ApiRuntime,
    projectId: string,
    chapterIds: string[],
    destination: string,
    oneTimeGrant: string,
    format: ExportFormat,
    overwriteConfirmation?: string,
    include?: { includeOutline?: boolean; includeSettings?: boolean },
  ): Promise<ExportResult> {
    return this.request(
      `/api/v1/projects/${projectId}/exports`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          chapterIds, destination, oneTimeGrant, format, overwriteConfirmation,
          ...(include?.includeOutline ? { includeOutline: true } : {}),
          ...(include?.includeSettings ? { includeSettings: true } : {}),
        }),
      },
      true,
    );
  },

  getBackupStatus(this: ApiRuntime, projectId: string): Promise<BackupStatus> {
    return this.request(`/api/v1/projects/${projectId}/backup-status`);
  },

  updateBackupSettings(this: ApiRuntime, projectId: string, payload: AutoBackupSettingsInput): Promise<BackupStatus> {
    return this.request(`/api/v1/projects/${projectId}/backup-settings`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }, true);
  },

  runAutoBackup(this: ApiRuntime, projectId: string): Promise<AutoBackupResult> {
    return this.request(`/api/v1/projects/${projectId}/auto-backups`, {
      method: "POST",
    }, true);
  },

  createBackup(this: ApiRuntime, projectId: string, target: string, oneTimeGrant: string): Promise<BackupResult> {
    return this.request(
      `/api/v1/projects/${projectId}/backups`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ target, oneTimeGrant, kind: "full" }),
      },
      true,
    );
  },

  listBackups(this: ApiRuntime, projectId: string, target: string, oneTimeGrant: string): Promise<BackupResult[]> {
    return this.request(
      `/api/v1/projects/${projectId}/backup-lookups`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ target, oneTimeGrant }),
      },
      true,
    );
  },

  restoreBackup(this: ApiRuntime, projectId: string, backupTarget: string, backupId: string, destination: string, oneTimeGrant: string): Promise<RestoreResult> {
    return this.request(
      `/api/v1/projects/${projectId}/backup-restores`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ backupTarget, backupId, destination, oneTimeGrant }),
      },
      true,
    );
  },

  getCloudSyncStatus(this: ApiRuntime, projectId: string): Promise<CloudSyncStatus> {
    return this.request(`/api/v1/projects/${projectId}/cloud-sync`);
  },

  configureCloudSync(
    this: ApiRuntime, projectId: string, directory: string, oneTimeGrant?: string,
  ): Promise<CloudSyncStatus> {
    return this.request(`/api/v1/projects/${projectId}/cloud-sync/config`, {
      method: "PUT",
      body: JSON.stringify({ directory, ...(oneTimeGrant ? { oneTimeGrant } : {}) }),
    }, true);
  },

  pushCloudSync(this: ApiRuntime, projectId: string): Promise<BackupResult> {
    return this.request(
      `/api/v1/projects/${projectId}/cloud-sync/push`,
      { method: "POST" },
      true,
    );
  },

  pullCloudSync(
    this: ApiRuntime, projectId: string, destination: string, oneTimeGrant: string, backupId?: string,
  ): Promise<RestoreResult> {
    return this.request(
      `/api/v1/projects/${projectId}/cloud-sync/pull`,
      {
        method: "POST",
        body: JSON.stringify({
          destination,
          oneTimeGrant,
          ...(backupId ? { backupId } : {}),
        }),
      },
      true,
    );
  },
};
