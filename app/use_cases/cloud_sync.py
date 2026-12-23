"""P3-23: local-first cloud sync through a user-authorized cloud-drive folder.

The app does not hold cloud provider credentials: the author picks a folder
managed by a sync client (OneDrive / 坚果云 / 百度网盘同步盘 etc.), and this
service writes immutable backup packages into a per-project subfolder. Pulling
always restores into a new local directory after full checksum verification, so
a remote package can never overwrite the active project.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
from uuid import uuid4

from app.models import (
    AuthorizationError,
    BusinessRuleError,
    CloudSyncConfigRequest,
    CloudSyncPullRequest,
    CloudSyncSettings,
    CloudSyncStatus,
    GrantKind,
    ProjectContext,
    RestoreResult,
    WriteGrant,
)
from app.storage.backup import BackupStore
from app.use_cases.projects import ProjectService


class CloudSyncService:
    def __init__(self, project_service: ProjectService, backups: BackupStore | None = None):
        self._projects = project_service
        self._backups = backups or BackupStore()

    def _sync_root(self, settings: CloudSyncSettings) -> Path | None:
        if not settings.directory:
            return None
        return Path(settings.directory).expanduser().resolve(strict=False) / "拾墨云同步"

    def _target(self, settings: CloudSyncSettings, context: ProjectContext) -> Path:
        root = self._sync_root(settings)
        if root is None:
            raise BusinessRuleError("尚未配置云同步文件夹")
        return root / str(context.project_id)

    def configure(
        self, context: ProjectContext, payload: CloudSyncConfigRequest
    ) -> CloudSyncStatus:
        directory = Path(payload.directory).expanduser()
        if not directory.is_absolute():
            raise BusinessRuleError("云同步文件夹必须是绝对路径")
        directory = directory.resolve(strict=False)
        project_root = context.root.resolve(strict=False)
        try:
            if os.path.commonpath([str(project_root), str(directory)]) in {
                str(project_root), str(directory)
            }:
                raise BusinessRuleError("云同步文件夹不能与书库目录重叠")
        except ValueError:
            pass
        if payload.one_time_grant:
            grant = self._projects.one_time_grant_for(
                context, payload.one_time_grant, GrantKind.BACKUP
            )
            if grant.root.resolve(strict=False) != directory:
                raise AuthorizationError("备份授权目录与云同步文件夹不一致")
            self._projects.consume_one_time_grant(
                context, payload.one_time_grant, GrantKind.BACKUP
            )
        else:
            current = self._projects.config_for(context.project_id).cloud_sync.directory
            if not current or Path(current).expanduser().resolve(strict=False) != directory:
                raise AuthorizationError("更改云同步文件夹需要重新选择目录授权")
        current_settings = self._projects.config_for(context.project_id).cloud_sync
        settings = current_settings.model_copy(update={"directory": str(directory)})
        self._projects.save_cloud_sync(context, settings)
        return self.status(context)

    def status(self, context: ProjectContext) -> CloudSyncStatus:
        settings = self._projects.config_for(context.project_id).cloud_sync
        if not settings.directory:
            return CloudSyncStatus(
                configured=False, last_sync_at=settings.last_sync_at,
                last_backup_id=settings.last_backup_id, last_action=settings.last_action,
            )
        target = self._target(settings, context)
        backups = self._backups.list_backups(target, context.project_id, context.root)
        return CloudSyncStatus(
            directory=settings.directory,
            configured=True,
            last_sync_at=settings.last_sync_at,
            last_backup_id=settings.last_backup_id,
            last_action=settings.last_action,
            remote_backups=backups,
            latest_remote_at=backups[0].timestamp if backups else None,
        )

    def push(self, context: ProjectContext):
        settings = self._projects.config_for(context.project_id).cloud_sync
        target = self._target(settings, context)
        try:
            target.mkdir(parents=True, exist_ok=True)
            grant = WriteGrant(
                token=uuid4().hex,
                kind=GrantKind.BACKUP,
                root=target,
                created_at=datetime.now(timezone.utc),
            )
            result = self._backups.create(
                context.root, context.project_id, target, "full", None, grant
            )
        except OSError as exc:
            raise BusinessRuleError("云同步文件夹不可写，请检查目录是否存在") from exc
        updated = settings.model_copy(update={
            "last_sync_at": result.timestamp,
            "last_backup_id": result.backup_id,
            "last_action": "push",
        })
        self._projects.save_cloud_sync(context, updated)
        return result

    def pull(self, context: ProjectContext, payload: CloudSyncPullRequest) -> RestoreResult:
        settings = self._projects.config_for(context.project_id).cloud_sync
        target = self._target(settings, context)
        remote = self._backups.list_backups(target, context.project_id, context.root)
        if not remote:
            raise BusinessRuleError("云同步文件夹中尚无可恢复的备份")
        backup_id = payload.backup_id or remote[0].backup_id
        if not any(item.backup_id == backup_id for item in remote):
            raise BusinessRuleError("指定的云端备份不存在")
        destination = Path(payload.destination).expanduser()
        if not destination.is_absolute():
            raise BusinessRuleError("恢复目录必须是绝对路径")
        destination = destination.resolve(strict=False)
        # The destination comes from the request body, so it must be covered by
        # a one-time RESTORE grant issued for the exact directory the author
        # selected moments ago; the grant is consumed only after a verified restore.
        grant = self._projects.one_time_grant_for(
            context, payload.one_time_grant, GrantKind.RESTORE
        )
        result = self._backups.restore(
            context.root, context.project_id, target, backup_id, destination, grant
        )
        self._projects.consume_one_time_grant(
            context, payload.one_time_grant, GrantKind.RESTORE
        )
        updated = settings.model_copy(update={
            "last_sync_at": datetime.now(timezone.utc),
            "last_backup_id": backup_id,
            "last_action": "pull",
        })
        self._projects.save_cloud_sync(context, updated)
        return result