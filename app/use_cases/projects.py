"""Project registration, authorization grants, and page-session isolation."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import secrets
import threading
from uuid import UUID, uuid4

from app.models import (
    AuthorizationError,
    GrantKind,
    NotFoundError,
    Platform,
    ProjectConfig,
    ProjectContext,
    SessionInfo,
    WriteGrant,
)
from app.storage.repositories import ProjectRepository


ONE_TIME_GRANT_TTL = timedelta(minutes=10)


class ProjectService:
    """Keep every project and page token explicitly scoped by project ID."""

    def __init__(self, repository: ProjectRepository | None = None):
        self._repository = repository or ProjectRepository()
        self._roots: dict[UUID, Path] = {}
        self._configs: dict[UUID, ProjectConfig] = {}
        self._sessions: dict[str, ProjectContext] = {}
        self._one_time_grants: dict[str, tuple[UUID, UUID, WriteGrant]] = {}
        self._lock = threading.RLock()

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
        return config

    def open_session(self, project_id: UUID, csrf_token: str) -> SessionInfo:
        """Revoke old page tokens and issue one project-bound page token."""

        with self._lock:
            config = self._configs.get(project_id)
            root = self._roots.get(project_id)
            if not config or not root:
                raise NotFoundError("Project is not registered")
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

    def context_for(self, project_id: UUID, page_token: str) -> ProjectContext:
        """Resolve a context only when token, project, and grant all match."""

        with self._lock:
            context = self._sessions.get(page_token)
            if not context or context.project_id != project_id:
                raise AuthorizationError("Page token does not match the requested project")
            context.grant.assert_valid()
            return context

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

    def config_for(self, project_id: UUID) -> ProjectConfig:
        """Return a registered immutable project configuration."""

        try:
            return self._configs[project_id]
        except KeyError as exc:
            raise NotFoundError("Project is not registered") from exc
