"""Project opening workflow with recovery before writable UI access."""

from uuid import UUID

from app.models import SessionInfo
from app.use_cases.chapters import ChapterService
from app.use_cases.projects import ProjectService


class WorkspaceService:
    """Orchestrate project sessions and durable startup recovery."""

    def __init__(self, projects: ProjectService, chapters: ChapterService):
        self._projects = projects
        self._chapters = chapters

    def open_session(self, project_id: UUID, csrf_token: str) -> SessionInfo:
        """Recover interrupted writes before returning a new page session."""

        session = self._projects.open_session(project_id, csrf_token)
        context = self._projects.context_for(project_id, session.page_token)
        self._chapters.recover_project(context)
        return session
