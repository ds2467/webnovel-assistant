"""Project registration, authorization grants, and page-session isolation."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import threading
from uuid import UUID, uuid4

from app.models import (
    AuthorizationError,
    BackupResult,
    BackupStatus,
    ConflictError,
    GrantKind,
    NotFoundError,
    Platform,
    ProjectConfig,
    ProjectContext,
    ProjectSummary,
    SessionInfo,
    WorkbenchError,
    WriteGrant,
)
from app.storage.locks import LockManager
from app.storage.repositories import ProjectRegistry, ProjectRepository


ONE_TIME_GRANT_TTL = timedelta(minutes=10)


class ProjectService:
    """Keep every project and page token explicitly scoped by project ID."""

    def __init__(
        self,
        repository: ProjectRepository | None = None,
        registry_path: Path | None = None,
    ):
        self._repository = repository or ProjectRepository()
        self._roots: dict[UUID, Path] = {}
        self._configs: dict[UUID, ProjectConfig] = {}
        self._sessions: dict[str, ProjectContext] = {}
        self._one_time_grants: dict[str, tuple[UUID, UUID, WriteGrant]] = {}
        self._lock = threading.RLock()
        self._registry = ProjectRegistry(registry_path) if registry_path else None
        self._restore_registered_projects()

    def create_or_open(self, root: str, name: str, platform: Platform) -> ProjectConfig:
        """Register a user-selected root or reopen its existing project."""

        config = self._repository.create_or_load(Path(root), name, platform)
        # Ensure S1 (and later) directories exist for projects created before them.
        self._repository.ensure_layout(Path(root))
        with self._lock:
            existing_root = self._roots.get(config.project_id)
            if existing_root and existing_root != Path(root).resolve(strict=False):
                raise AuthorizationError("Project ID is already bound to another root")
            self._roots[config.project_id] = Path(root).resolve(strict=False)
            self._configs[config.project_id] = config
        if self._registry:
            try:
                self._registry.remember(Path(root))
            except (OSError, ConflictError):
                # Discovery is a rebuildable cache; failure must not block writing.
                pass
        return config

    def list_projects(self) -> list[ProjectSummary]:
        """Return valid user-registered projects and their canonical roots."""

        with self._lock:
            projects = [
                ProjectSummary(
                    project_id=project_id,
                    name=config.name,
                    root=str(self._roots[project_id]),
                    platform=config.platform,
                    schema_version=config.schema_version,
                )
                for project_id, config in self._configs.items()
            ]
        return sorted(projects, key=lambda item: (item.name, str(item.project_id)))

    def open_session(self, project_id: UUID, csrf_token: str) -> SessionInfo:
        """Revoke old page tokens and issue one project-bound page token."""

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

        try:
            return self._configs[project_id]
        except KeyError as exc:
            raise NotFoundError("Project is not registered") from exc

    def record_backup_success(
        self, context: ProjectContext, result: BackupResult
    ) -> ProjectConfig:
        """Remember the last successful backup so the UI can show time and domain."""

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
        )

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
        for root in self._registry.load_roots():
            try:
                config = self._repository.load(root)
            except (OSError, ConflictError):
                continue
            canonical = root.resolve(strict=False)
            existing = self._roots.get(config.project_id)
            if existing is None or existing == canonical:
                self._roots[config.project_id] = canonical
                self._configs[config.project_id] = config
