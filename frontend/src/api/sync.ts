import type {
  SyncConflictResolution,
  SyncConflictResolveResult,
  SyncRunResult,
  SyncStatus,
} from "../types";
import type { ApiRuntime } from "./core";

const SYNC_CONFLICT_CONFIRMATION = "确认解决同步冲突";

export const syncMethods = {
  // B3: per-chapter incremental sync, three-way merge and conflict resolution.
  getSyncStatus(this: ApiRuntime, projectId: string): Promise<SyncStatus> {
    return this.request(`/api/v1/projects/${projectId}/sync`);
  },

  runSync(
    this: ApiRuntime,
    projectId: string,
    payload: { dryRun?: boolean; deviceName?: string } = {},
  ): Promise<SyncRunResult> {
    return this.request(
      `/api/v1/projects/${projectId}/sync/run`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          dryRun: payload.dryRun ?? false,
          ...(payload.deviceName ? { deviceName: payload.deviceName } : {}),
        }),
      },
      true,
    );
  },

  resolveSyncConflict(
    this: ApiRuntime,
    projectId: string,
    conflictId: string,
    resolution: SyncConflictResolution,
  ): Promise<SyncConflictResolveResult> {
    return this.request(
      `/api/v1/projects/${projectId}/sync/conflicts/${conflictId}/resolve`,
      {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          resolution,
          confirmation: SYNC_CONFLICT_CONFIRMATION,
        }),
      },
      true,
    );
  },
};
