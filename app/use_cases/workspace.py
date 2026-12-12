"""Project opening workflow with recovery before writable UI access."""

from uuid import UUID

from app.models import ConflictError, ProjectContext, SessionInfo
from app.use_cases.chapters import ChapterService
from app.use_cases.consistency import ConsistencyService
from app.use_cases.foreshadows import ForeshadowService
from app.use_cases.outlines import OutlineService
from app.use_cases.projects import ProjectService
from app.use_cases.settings import SettingService
from app.use_cases.summaries import SummaryService


class WorkspaceService:
    """Orchestrate recovery, health checks, and server-side writable access."""

    def __init__(
        self,
        projects: ProjectService,
        chapters: ChapterService,
        settings: SettingService,
        outlines: OutlineService,
        summaries: SummaryService,
        foreshadows: ForeshadowService,
        consistency: ConsistencyService,
    ):
        self._projects = projects
        self._chapters = chapters
        self._settings = settings
        self._outlines = outlines
        self._summaries = summaries
        self._foreshadows = foreshadows
        self._consistency = consistency

    def open_session(self, project_id: UUID, csrf_token: str) -> SessionInfo:
        """Return a session whose write state reflects recovery and health checks."""

        session = self._projects.open_session(project_id, csrf_token)
        context = self._projects.context_for(project_id, session.page_token)
        self._chapters.invalidate_project_buffers(project_id)
        reasons, recovery_count = self._assess(context, recover=True)
        return session.model_copy(
            update={
                "read_only": bool(reasons),
                "read_only_reasons": reasons,
                "recovery_candidates": recovery_count,
            }
        )

    def refresh_access(self, context: ProjectContext) -> None:
        """Re-evaluate access after an allowed recovery or conflict resolution."""

        self._assess(context, recover=False)

    def _assess(self, context: ProjectContext, recover: bool) -> tuple[list[str], int]:
        reasons: list[str] = []
        recovery_count = 0
        if recover:
            try:
                self._chapters.recover_project(context)
            except (ConflictError, OSError):
                reasons.append("JOURNAL_RECOVERY_FAILED")
        try:
            recovery_count = self._chapters.pending_recovery_count(context)
            if recovery_count:
                reasons.append("RECOVERY_CANDIDATES")
        except (ConflictError, OSError):
            reasons.append("RECOVERY_INVALID")
        try:
            bible = self._settings.health_check(context)
            outline = self._outlines.health_issues(context)
            summaries = self._summaries.health_issues(context)
            foreshadows = self._foreshadows.health_issues(context)
            consistency = self._consistency.health_issues(context)
            reasons.extend(
                issue.code
                for issue in [*bible.issues, *outline, *summaries, *foreshadows, *consistency]
                if issue.severity == "error"
            )
        except (ConflictError, OSError):
            reasons.append("HEALTH_CHECK_FAILED")
        self._projects.set_read_only(context, reasons)
        return context.read_only_reasons, recovery_count
