"""Project registration, authorization grants, and page-session isolation."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import shutil
import threading
from uuid import UUID, uuid4

from app.models import (
    AuthorizationError,
    BackupResult,
    BackupStatus,
    BusinessRuleError,
    ConflictError,
    GrantKind,
    NotFoundError,
    Platform,
    ProjectConfig,
    ProjectContext,
    ProjectMetadataUpdate,
    ProjectOverview,
    ProjectSummary,
    SessionInfo,
    WorkbenchError,
    WriteGrant,
)
from app.storage.locks import LockManager
from app.storage.repositories import ChapterRepository, ProjectRegistry, ProjectRepository
from app.user_context import get_current_user_id


ONE_TIME_GRANT_TTL = timedelta(minutes=10)
DELETE_CONFIRMATION = "确认删除"


class ProjectService:
    """Keep every project and page token explicitly scoped by project ID."""

    def __init__(
        self,
        repository: ProjectRepository | None = None,
        registry_path: Path | None = None,
        trash=None,
    ):
        self._repository = repository or ProjectRepository()
        self._trash = trash
        self._roots: dict[UUID, Path] = {}
        self._configs: dict[UUID, ProjectConfig] = {}
        self._owners: dict[UUID, str | None] = {}
        self._sessions: dict[str, ProjectContext] = {}
        self._one_time_grants: dict[str, tuple[UUID, UUID, WriteGrant]] = {}
        self._lock = threading.RLock()
        self._registry = ProjectRegistry(registry_path) if registry_path else None
        self._restore_registered_projects()

    def create_or_open(self, root: str, name: str, platform: Platform) -> ProjectConfig:
        """Register a user-selected root or reopen its existing project."""

        canonical_root = Path(root).expanduser().resolve(strict=False)
        current_owner = get_current_user_id()
        if current_owner is not None and self._registry:
            registered, registered_owner = self._registry.entry_for(canonical_root)
            if registered_owner and registered_owner != current_owner:
                raise AuthorizationError("该目录已归属其他账号")
            if registered and registered_owner is None:
                raise AuthorizationError("该旧作品尚未归属，请先由初始管理员登录完成迁移")
        config = self._repository.create_or_load(Path(root), name, platform)
        # Ensure S1 (and later) directories exist for projects created before them.
        self._repository.ensure_layout(Path(root))
        with self._lock:
            existing_root = self._roots.get(config.project_id)
            if existing_root and existing_root != canonical_root:
                raise AuthorizationError("Project ID is already bound to another root")
            existing_owner = self._owners.get(config.project_id)
            if (
                current_owner is not None
                and existing_owner is not None
                and existing_owner != current_owner
            ):
                raise AuthorizationError("该目录已归属其他账号")
            owner = existing_owner if existing_owner is not None else current_owner
            if self._registry:
                try:
                    self._registry.remember(canonical_root, owner)
                except (OSError, ConflictError):
                    if owner is not None:
                        raise
                    # Personal-mode discovery is rebuildable; account ownership is not.
                    pass
            self._roots[config.project_id] = canonical_root
            self._configs[config.project_id] = config
            self._owners[config.project_id] = owner
        return config

    def list_projects(self) -> list[ProjectSummary]:
        """Return valid user-registered projects and their canonical roots."""

        current_owner = get_current_user_id()
        with self._lock:
            projects = [
                self._summary(project_id, config, self._roots[project_id])
                for project_id, config in self._configs.items()
                if current_owner is None or self._owners.get(project_id) == current_owner
            ]
        return sorted(projects, key=lambda item: (item.name, str(item.project_id)))

    def assign_unowned_projects(self, owner_id: str) -> int:
        """Bind legacy projects without an owner to the initial administrator."""

        with self._lock:
            project_ids = [
                project_id for project_id, owner in self._owners.items()
                if owner is None
            ]
            if self._registry:
                self._registry.assign_unowned(owner_id)
            for project_id in project_ids:
                self._owners[project_id] = owner_id
        return len(project_ids)

    def _assert_owned(self, project_id: UUID) -> None:
        current_owner = get_current_user_id()
        if current_owner is not None and self._owners.get(project_id) != current_owner:
            raise NotFoundError("Project is not registered")

    def summary_for(self, project_id: UUID) -> ProjectSummary:
        """Return the registered summary of one project."""

        self._assert_owned(project_id)
        with self._lock:
            config = self._configs.get(project_id)
            root = self._roots.get(project_id)
        if not config or not root:
            raise NotFoundError("Project is not registered")
        return self._summary(project_id, config, root)

    @staticmethod
    def _summary(project_id: UUID, config: ProjectConfig, root: Path) -> ProjectSummary:
        return ProjectSummary(
            project_id=project_id,
            name=config.name,
            root=str(root),
            platform=config.platform,
            schema_version=config.schema_version,
            created_at=config.created_at,
            series_id=config.series_id,
        )

    def rename(self, project_id: UUID, name: str) -> ProjectSummary:
        """Rename a work (project.json only; the shelf folder stays where it is)."""

        self._assert_owned(project_id)
        cleaned = name.strip()
        if not cleaned:
            raise BusinessRuleError("作品名称不能为空")
        if len(cleaned) > 200:
            raise BusinessRuleError("作品名称不能超过 200 个字符")
        with self._lock:
            config = self._configs.get(project_id)
            root = self._roots.get(project_id)
        if not config or not root:
            raise NotFoundError("Project is not registered")
        with LockManager(root).transaction([root / "project.json"]):
            latest = self._repository.load(root)
            if latest.project_id != project_id:
                raise ConflictError("书库目录与作品登记不一致，已取消重命名")
            updated = latest if latest.name == cleaned else self._repository.save_name(root, cleaned)
        with self._lock:
            self._configs[project_id] = updated
        return self._summary(project_id, updated, root)

    def update_metadata(
        self, project_id: UUID, payload: ProjectMetadataUpdate
    ) -> ProjectSummary:
        """Atomically update display name / description / tags / target words."""

        self._assert_owned(project_id)
        raw = payload.model_dump(exclude_unset=True)
        updates: dict = {}
        if "name" in raw and raw["name"] is not None:
            cleaned = str(raw["name"]).strip()
            if not cleaned:
                raise BusinessRuleError("作品名称不能为空")
            if len(cleaned) > 200:
                raise BusinessRuleError("作品名称不能超过 200 个字符")
            updates["name"] = cleaned
        if "description" in raw and raw["description"] is not None:
            updates["description"] = str(raw["description"]).strip()
        if "tags" in raw and raw["tags"] is not None:
            tags: list[str] = []
            for item in raw["tags"]:
                tag = str(item).strip()
                if not tag:
                    continue
                if len(tag) > 20:
                    raise BusinessRuleError("单个标签不能超过 20 个字符")
                if tag not in tags:
                    tags.append(tag)
            if len(tags) > 12:
                raise BusinessRuleError("标签最多 12 个")
            updates["tags"] = tags
        if "target_words" in raw:
            target = raw["target_words"]
            if target is None or target == 0:
                updates["target_words"] = None
            else:
                updates["target_words"] = int(target)
        if "daily_goal_words" in raw:
            goal = raw["daily_goal_words"]
            if goal is None or goal == 0:
                updates["daily_goal_words"] = None
            else:
                updates["daily_goal_words"] = int(goal)
        if "series_id" in raw:
            series_id = raw["series_id"]
            updates["series_id"] = str(series_id).strip() if series_id else None
        with self._lock:
            config = self._configs.get(project_id)
            root = self._roots.get(project_id)
        if not config or not root:
            raise NotFoundError("Project is not registered")
        with LockManager(root).transaction([root / "project.json"]):
            latest = self._repository.load(root)
            if latest.project_id != project_id:
                raise ConflictError("书库目录与作品登记不一致，已取消保存")
            changed = {
                key: value for key, value in updates.items() if getattr(latest, key) != value
            }
            updated = self._repository.save_fields(root, changed) if changed else latest
        with self._lock:
            self._configs[project_id] = updated
        return self._summary(project_id, updated, root)

    def remove(
        self,
        project_id: UUID,
        confirmation: str,
        delete_files: bool = False,
        confirm_name: str = "",
    ) -> None:
        """Remove a work from the shelf, optionally deleting its local folder.

        Without ``delete_files`` only the registration is dropped: the author's
        folder and every file stay untouched and can be re-registered later by
        choosing the same directory. Deleting files needs the exact work name.
        """

        self._assert_owned(project_id)
        if confirmation != DELETE_CONFIRMATION:
            raise BusinessRuleError("移除作品需要明确确认")
        with self._lock:
            config = self._configs.get(project_id)
            root = self._roots.get(project_id)
        if not config or not root:
            raise NotFoundError("Project is not registered")
        if delete_files:
            if confirm_name.strip() != config.name:
                raise BusinessRuleError("请输入完整作品名称以确认删除本地文件")
            self._delete_project_directory(project_id, root, config.name, config.platform)
        with self._lock:
            self._configs.pop(project_id, None)
            self._roots.pop(project_id, None)
            self._owners.pop(project_id, None)
            self._sessions = {
                token: context
                for token, context in self._sessions.items()
                if context.project_id != project_id
            }
            self._one_time_grants = {
                token: scoped
                for token, scoped in self._one_time_grants.items()
                if scoped[0] != project_id
            }
        if self._registry:
            try:
                self._registry.forget(root)
            except (OSError, ConflictError):
                pass

    def overview(self, project_id: UUID) -> ProjectOverview:
        """Read-only work info for the shelf dialog (chapter / word totals)."""

        self._assert_owned(project_id)
        with self._lock:
            config = self._configs.get(project_id)
            root = self._roots.get(project_id)
        if not config or not root:
            raise NotFoundError("Project is not registered")
        if not root.exists():
            raise ConflictError("书库目录不存在或已被移动，请检查磁盘")
        records = ChapterRepository().list(root)
        return ProjectOverview(
            project_id=config.project_id,
            name=config.name,
            root=str(root),
            platform=config.platform,
            schema_version=config.schema_version,
            created_at=config.created_at,
            chapter_count=len(records),
            total_words=sum(record.metadata.word_count for record in records),
            description=config.description,
            tags=list(config.tags),
            target_words=config.target_words,
            daily_goal_words=config.daily_goal_words,
            series_id=config.series_id,
        )

    def writing_stats(self, project_id: UUID):
        """Compute read-only writing progress without changing project files."""

        from app.storage.writing_stats import build_writing_stats

        self._assert_owned(project_id)
        with self._lock:
            root = self._roots.get(project_id)
        if not root:
            raise NotFoundError("Project is not registered")
        if not root.exists():
            raise ConflictError("书库目录不存在或已被移动，请检查磁盘")
        return build_writing_stats(root)

    def aggregate_stats(self) -> dict:
        """Summarize this account's shelf numbers for client stats reporting."""

        from app.storage.writing_stats import WritingStatsStore

        projects = self.list_projects()
        chapter_count = total_words = today_words = 0
        today_key = datetime.now().astimezone().date().isoformat()
        for summary in projects:
            with self._lock:
                root = self._roots.get(summary.project_id)
            if not root or not root.exists():
                continue
            try:
                records = ChapterRepository().list(root)
                days = WritingStatsStore().load_days(root)
            except (OSError, ConflictError):
                continue
            chapter_count += len(records)
            total_words += sum(int(record.metadata.word_count or 0) for record in records)
            today_words += max(0, int((days.get(today_key) or {}).get("words", 0) or 0))
        return {
            "work_count": len(projects),
            "chapter_count": chapter_count,
            "total_words": total_words,
            "today_words": today_words,
        }

    def set_volume_order(self, project_id: UUID, names: list[str]) -> ProjectConfig:
        """Persist one validated volume display order into project.json."""

        self._assert_owned(project_id)
        with self._lock:
            root = self._roots.get(project_id)
        if not root:
            raise NotFoundError("Project is not registered")
        with LockManager(root).transaction([root / "project.json"]):
            latest = self._repository.load(root)
            changed = {"volume_order": list(names)} if latest.volume_order != names else {}
            updated = self._repository.save_fields(root, changed) if changed else latest
        with self._lock:
            self._configs[project_id] = updated
        return updated

    def update_backup_settings(self, context: ProjectContext, payload) -> BackupStatus:
        """Persist automatic backup preferences after explicit directory consent."""

        self._assert_owned(context.project_id)
        with self._lock:
            latest = self._configs.get(context.project_id)
        if not latest:
            raise NotFoundError("Project is not registered")
        auto_dir = (payload.auto_dir or "").strip() or latest.backup.auto_dir
        if payload.auto_enabled:
            if not auto_dir:
                raise BusinessRuleError("启用自动备份前需要选择备份目录")
            directory = Path(auto_dir).expanduser()
            if not directory.is_absolute():
                raise BusinessRuleError("自动备份目录必须是绝对路径")
            directory = directory.resolve(strict=False)
            root = context.root.resolve(strict=False)
            try:
                import os
                if os.path.commonpath([str(root), str(directory)]) in {str(root), str(directory)}:
                    raise BusinessRuleError("自动备份目录不能与书库目录重叠")
            except ValueError:
                pass
            auto_dir = str(directory)
            if payload.one_time_grant:
                grant = self.one_time_grant_for(context, payload.one_time_grant, GrantKind.BACKUP)
                if grant.root.resolve(strict=False) != directory:
                    raise AuthorizationError("备份授权目录与自动备份目录不一致")
            elif directory != (
                Path(latest.backup.auto_dir).expanduser().resolve(strict=False)
                if latest.backup.auto_dir else None
            ):
                raise AuthorizationError("更改自动备份目录需要重新选择目录授权")
        with LockManager(context.root).transaction([context.root / "project.json"]):
            current = self._repository.load(context.root)
            settings = current.backup.model_copy(update={
                "auto_enabled": bool(payload.auto_enabled),
                "auto_dir": auto_dir,
                "auto_keep": int(payload.auto_keep),
                "last_auto_error": "" if payload.auto_enabled else current.backup.last_auto_error,
            })
            updated = self._repository.save_backup_settings(context.root, context.grant, settings)
        if payload.one_time_grant:
            self.consume_one_time_grant(context, payload.one_time_grant, GrantKind.BACKUP)
        with self._lock:
            self._configs[updated.project_id] = updated
        return self.backup_status(context)

    def mark_auto_backup(
        self, context: ProjectContext, day: str | None, error: str = ""
    ) -> BackupStatus:
        """Persist the last automatic-backup date or failure message."""

        self._assert_owned(context.project_id)
        with LockManager(context.root).transaction([context.root / "project.json"]):
            latest = self._repository.load(context.root)
            updates: dict = {"last_auto_error": error[:400]}
            if day:
                updates["last_auto_date"] = day
            settings = latest.backup.model_copy(update=updates)
            updated = self._repository.save_backup_settings(context.root, context.grant, settings)
        with self._lock:
            self._configs[updated.project_id] = updated
        return self.backup_status(context)

    def _delete_project_directory(
        self, project_id: UUID, root: Path, project_name: str = "", platform: str = "无"
    ) -> None:
        """Delete or trash one verified project folder after refusing dangerous targets."""

        canonical = root.resolve(strict=False)
        home = Path.home().resolve(strict=False)
        anchor = Path(canonical.anchor) if canonical.anchor else home
        if canonical == anchor or canonical == home or canonical in home.parents or canonical in anchor.parents:
            raise BusinessRuleError("拒绝删除磁盘根目录或用户主目录")
        if not canonical.exists():
            raise ConflictError("书库目录已不存在，无法删除本地文件")
        if not canonical.is_dir():
            raise ConflictError("书库路径不是目录，已取消删除")
        project_file = canonical / "project.json"
        if project_file.is_symlink() or not project_file.is_file():
            raise ConflictError("书库目录缺少 project.json，已取消删除")
        try:
            latest = self._repository.load(canonical)
        except ConflictError as exc:
            raise ConflictError("书库目录的 project.json 无法校验，已取消删除") from exc
        if latest.project_id != project_id:
            raise ConflictError("书库目录与当前作品不一致，已取消删除")
        if self._trash is not None:
            platform_value = platform.value if hasattr(platform, "value") else str(platform or "无")
            self._trash.archive_project(
                project_id=project_id,
                root=canonical,
                project_name=project_name or latest.name,
                platform=platform_value or str(latest.platform.value),
            )
            return
        try:
            shutil.rmtree(canonical)
        except OSError as exc:
            raise ConflictError("删除本地文件失败，请关闭占用该目录的程序后重试") from exc

    def open_session(self, project_id: UUID, csrf_token: str) -> SessionInfo:
        """Revoke old page tokens and issue one project-bound page token."""

        self._assert_owned(project_id)
        with self._lock:
            config = self._configs.get(project_id)
            root = self._roots.get(project_id)
            if not config or not root:
                raise NotFoundError("Project is not registered")
            # Single-window desktop app: opening a session means switching the
            # active project, so all prior page tokens and one-time grants are
            # revoked. This is a security invariant (see the project-switch
            # acceptance test): a stale token must never regain write access.
            # The refresh race is mitigated on the client by draining the edit
            # queue before requesting a fresh session.
            self._sessions.clear()
            self._one_time_grants.clear()
            page_token = secrets.token_urlsafe(32)
            grant = WriteGrant(
                token=secrets.token_urlsafe(32),
                kind=GrantKind.PROJECT,
                root=root,
                created_at=datetime.now(timezone.utc),
            )
            self._sessions[page_token] = ProjectContext(
                project_id=project_id,
                root=root,
                page_session_id=uuid4(),
                schema_version=config.schema_version,
                platform=config.platform,
                grant=grant,
            )
            return SessionInfo(
                project_id=project_id,
                page_token=page_token,
                csrf_token=csrf_token,
            )

    def context_for(
        self, project_id: UUID, page_token: str, write: bool = False
    ) -> ProjectContext:
        """Resolve a project-bound context and optionally enforce write access."""

        self._assert_owned(project_id)
        with self._lock:
            context = self._sessions.get(page_token)
            if not context or context.project_id != project_id:
                raise AuthorizationError("Page token does not match the requested project")
            context.grant.assert_valid()
            if write and context.read_only:
                raise WorkbenchError(
                    "PROJECT_READ_ONLY",
                    "项目存在待处理冲突或健康错误，仅开放查看与恢复处置",
                    409,
                )
            return context

    def set_read_only(
        self, context: ProjectContext, reasons: list[str]
    ) -> None:
        """Update server-side write access without revoking read or recovery access."""

        with self._lock:
            context.read_only = bool(reasons)
            context.read_only_reasons = list(dict.fromkeys(reasons))

    def issue_one_time_grant(
        self, context: ProjectContext, kind: GrantKind, root: Path
    ) -> str:
        """Issue a short-lived grant after an explicit target selection."""

        if kind not in (GrantKind.EXPORT, GrantKind.BACKUP, GrantKind.RESTORE):
            raise AuthorizationError("Only target operations can receive one-time grants")
        context.grant.assert_valid()
        canonical_root = root.expanduser().resolve(strict=False)
        if canonical_root.exists() and not canonical_root.is_dir():
            raise AuthorizationError("Grant root must be a directory")
        grant = WriteGrant(
            token=secrets.token_urlsafe(32),
            kind=kind,
            root=canonical_root,
            created_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + ONE_TIME_GRANT_TTL,
            one_time=True,
        )
        with self._lock:
            self._purge_inactive_grants()
            self._one_time_grants[grant.token] = (
                context.project_id,
                context.page_session_id,
                grant,
            )
        return grant.token

    def one_time_grant_for(
        self, context: ProjectContext, token: str, kind: GrantKind
    ) -> WriteGrant:
        """Resolve a grant only for its original project, session, and operation."""

        with self._lock:
            self._purge_inactive_grants()
            scoped = self._one_time_grants.get(token)
            if not scoped:
                raise AuthorizationError("Write grant is unknown or no longer active")
            project_id, page_session_id, grant = scoped
            if (
                project_id != context.project_id
                or page_session_id != context.page_session_id
                or grant.kind != kind
                or grant.token != token
            ):
                raise AuthorizationError("Write grant does not match this operation")
            grant.assert_valid()
            return grant

    def consume_one_time_grant(
        self, context: ProjectContext, token: str, kind: GrantKind
    ) -> None:
        """Consume a grant only after its authorized write succeeds."""

        with self._lock:
            self.one_time_grant_for(context, token, kind).consume()
            self._one_time_grants.pop(token, None)

    def revoke_one_time_grant(self, context: ProjectContext, token: str) -> None:
        """Revoke both future use and in-flight writes at their next safety check."""

        with self._lock:
            self._purge_inactive_grants()
            scoped = self._one_time_grants.get(token)
            if not scoped:
                return
            project_id, page_session_id, grant = scoped
            if project_id != context.project_id or page_session_id != context.page_session_id:
                raise AuthorizationError("Write grant does not match this project session")
            grant.revoked = True
            self._one_time_grants.pop(token, None)

    def config_for(self, project_id: UUID) -> ProjectConfig:
        """Return a registered immutable project configuration."""

        self._assert_owned(project_id)
        try:
            return self._configs[project_id]
        except KeyError as exc:
            raise NotFoundError("Project is not registered") from exc

    def record_backup_success(
        self, context: ProjectContext, result: BackupResult
    ) -> ProjectConfig:
        """Remember the last successful backup so the UI can show time and domain."""

        self._assert_owned(context.project_id)
        with LockManager(context.root).transaction([context.root / "project.json"]):
            latest = self._repository.load(context.root)
            if (
                latest.backup.last_backup_id == result.backup_id
                and latest.backup.last_run_at == result.timestamp
            ):
                return latest
            targets = [
                result.target,
                *(item for item in latest.backup.targets if item != result.target),
            ][:5]
            settings = latest.backup.model_copy(
                update={
                    "targets": targets,
                    "last_run_at": result.timestamp,
                    "last_backup_id": result.backup_id,
                    "last_kind": result.kind,
                    "last_target": result.target,
                    "last_fault_domain": result.fault_domain,
                    "last_independent_fault_domain": result.independent_fault_domain,
                    "last_rpo_verified": result.rpo_verified,
                }
            )
            updated = self._repository.save_backup_settings(
                context.root, context.grant, settings
            )
        with self._lock:
            self._configs[updated.project_id] = updated
        return updated

    def backup_status(self, context: ProjectContext) -> BackupStatus:
        """Return the persisted last successful backup summary."""

        backup = self.config_for(context.project_id).backup
        return BackupStatus(
            last_success_at=backup.last_run_at,
            last_backup_id=backup.last_backup_id,
            last_kind=backup.last_kind,
            last_target=backup.last_target,
            targets=list(backup.targets),
            fault_domain=backup.last_fault_domain,
            independent_fault_domain=backup.last_independent_fault_domain,
            rpo_verified=backup.last_rpo_verified,
            auto_enabled=backup.auto_enabled,
            auto_dir=backup.auto_dir,
            auto_keep=backup.auto_keep,
            last_auto_date=backup.last_auto_date,
            last_auto_error=backup.last_auto_error,
        )

    def save_cloud_sync(
        self, context: ProjectContext, settings
    ) -> ProjectConfig:
        """Persist cloud-sync settings and refresh the in-process config cache."""

        self._assert_owned(context.project_id)
        with LockManager(context.root).transaction([context.root / "project.json"]):
            updated = self._repository.save_cloud_sync_settings(
                context.root, context.grant, settings
            )
        with self._lock:
            self._configs[updated.project_id] = updated
        return updated

    def _purge_inactive_grants(self) -> None:
        """Drop consumed, revoked, and expired grants at operation boundaries."""

        now = datetime.now(timezone.utc)
        for token, (_, _, grant) in list(self._one_time_grants.items()):
            expired = grant.expires_at is not None and now >= grant.expires_at
            if grant.used or grant.revoked or expired:
                self._one_time_grants.pop(token, None)

    def _restore_registered_projects(self) -> None:
        """Rebuild project discovery from known roots without scanning the disk."""

        if not self._registry:
            return
        for root, owner in self._registry.load_entries():
            try:
                config = self._repository.load(root)
            except (OSError, ConflictError):
                continue
            canonical = root.resolve(strict=False)
            existing = self._roots.get(config.project_id)
            if existing is None or existing == canonical:
                self._roots[config.project_id] = canonical
                self._configs[config.project_id] = config
                existing_owner = self._owners.get(config.project_id)
                if existing_owner is None:
                    self._owners[config.project_id] = owner
