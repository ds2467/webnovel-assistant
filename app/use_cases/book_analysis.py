"""Application workflows for AI 拆书 (app-level reference analysis)."""

from __future__ import annotations

from datetime import datetime, timezone
import threading
from uuid import UUID, uuid4

from app.domain.book_analysis import (
    build_analysis_context,
    build_analysis_messages,
    parse_analysis_report,
    prepare_reference,
)
from app.llm_gateway import LLMCallContext, LLMRequest, LLMUnavailableError, ModelGateway
from app.models import (
    BOOK_ANALYSIS_DELETE_CONFIRMATION,
    BookAnalysisGenerateRequest,
    BookAnalysisGenerateResult,
    BookAnalysisImportRequest,
    BookAnalysisRecord,
    BusinessRuleError,
    ContextPreview,
)
from app.storage.book_analysis import BookAnalysisStore
from app.use_cases.execution import IdempotentExecutor, request_fingerprint

STUDIO_SCOPE_ID = UUID(int=0)


class BookAnalysisService:
    """Import reference TXT for local analysis without registering a project."""

    def __init__(self, store: BookAnalysisStore, gateway: ModelGateway):
        self._store = store
        self._gateway = gateway
        self._executor = IdempotentExecutor()
        self._lock = threading.RLock()

    def list(self) -> list[BookAnalysisRecord]:
        with self._lock:
            records = self._store.list()
        return sorted(
            records,
            key=lambda record: (record.updated_at, record.created_at),
            reverse=True,
        )

    def get(self, analysis_id: str) -> BookAnalysisRecord:
        with self._lock:
            return self._store.get(analysis_id)

    def context_preview(
        self, analysis_id: str, instruction: str = ""
    ) -> ContextPreview:
        with self._lock:
            record = self._store.get(analysis_id)
            text = self._store.read_text(analysis_id)
        return build_analysis_context(
            title=record.title,
            filename=record.filename,
            text=text,
            char_count=record.char_count,
            chapter_count=record.chapter_count,
            chapter_titles=record.chapter_titles,
            instruction=instruction,
        )

    def import_reference(
        self, payload: BookAnalysisImportRequest, key: str
    ) -> BookAnalysisRecord:
        fingerprint = request_fingerprint(
            "book-analysis-import", payload.model_dump(mode="json")
        )

        def apply() -> BookAnalysisRecord:
            prepared = prepare_reference(payload.filename, payload.content, payload.title)
            now = datetime.now(timezone.utc)
            record = BookAnalysisRecord(
                id=f"ba-{uuid4().hex[:12]}",
                title=prepared.title,
                filename=prepared.filename,
                char_count=prepared.char_count,
                chapter_count=prepared.chapter_count,
                chapter_titles=prepared.chapter_titles,
                excerpt=prepared.excerpt,
                text_hash=prepared.text_hash,
                created_at=now,
                updated_at=now,
            )
            with self._lock:
                return self._store.add(record, prepared.text)

        return self._executor.execute(
            STUDIO_SCOPE_ID, "book-analysis-import", key, fingerprint, apply
        )

    def generate(
        self, analysis_id: str, payload: BookAnalysisGenerateRequest, key: str
    ) -> BookAnalysisGenerateResult:
        if not payload.consent_send_context:
            raise BusinessRuleError("需确认发送参考文本节选后才能生成拆书报告")
        fingerprint = request_fingerprint(
            "book-analysis-generate",
            {"analysisId": analysis_id, **payload.model_dump(mode="json")},
        )

        def apply() -> BookAnalysisGenerateResult:
            with self._lock:
                record = self._store.get(analysis_id)
                text = self._store.read_text(analysis_id)
            preview = build_analysis_context(
                title=record.title,
                filename=record.filename,
                text=text,
                char_count=record.char_count,
                chapter_count=record.chapter_count,
                chapter_titles=record.chapter_titles,
                instruction=payload.instruction,
            )
            response = self._gateway.generate(LLMRequest(
                messages=build_analysis_messages(preview, payload.instruction),
                temperature=0.5,
                max_tokens=3000,
                call=LLMCallContext(
                    root=self._store.root,
                    project_id="studio",
                    operation="book_analysis",
                ),
            ))
            if response.truncated:
                raise LLMUnavailableError(
                    "E_LLM_TRUNCATED", "模型输出达到长度上限，拆书报告不完整；请重试或补充拆书要求"
                )
            try:
                report = parse_analysis_report(response.text)
            except ValueError as exc:
                raise LLMUnavailableError(
                    "E_LLM_BAD_RESPONSE", "模型返回的拆书报告无法解析，请重试"
                ) from exc
            with self._lock:
                saved = self._store.save_report(
                    analysis_id,
                    report=report,
                    model=response.model,
                    total_tokens=response.total_tokens,
                    estimated_cost_cny=response.estimated_cost_cny,
                )
            notes = ["拆书报告只保存在本机拆书区，不会写入任何作品或书架。"]
            if record.chapter_count <= 1:
                notes.append("未识别到章节标题，本次按整篇节选拆解，结构判断仅供参考。")
            return BookAnalysisGenerateResult(
                analysis=saved,
                latency_ms=response.latency_ms,
                model=response.model,
                total_tokens=response.total_tokens,
                estimated_cost_cny=response.estimated_cost_cny,
                context_preview=preview,
                note=" ".join(notes),
            )

        return self._executor.execute(
            STUDIO_SCOPE_ID, "book-analysis-generate", key, fingerprint, apply
        )

    def delete(self, analysis_id: str, confirmation: str) -> None:
        if confirmation != BOOK_ANALYSIS_DELETE_CONFIRMATION:
            raise BusinessRuleError("删除拆书参考需要显式确认")
        with self._lock:
            self._store.get(analysis_id)
            self._store.delete(analysis_id)