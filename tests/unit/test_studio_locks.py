"""Concurrency guards: app-level JSON services serialize read-modify-write."""

from pathlib import Path
import threading
import time

from app.models import BookAnalysisImportRequest, CreativeStudioDraft
from app.storage.book_analysis import BookAnalysisStore
from app.storage.creative_studio import CreativeStudioStore
from app.use_cases.book_analysis import BookAnalysisService
from app.use_cases.creative_studio import CreativeStudioService


class _NoGateway:
    def generate(self, request):  # pragma: no cover - import/save never call the model
        raise AssertionError("gateway should not be called")


class ProbeAnalysisStore(BookAnalysisStore):
    def __init__(self, root: Path):
        super().__init__(root)
        self.guard = threading.Lock()
        self.active = 0
        self.max_active = 0

    def add(self, record, text):
        with self.guard:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        try:
            return super().add(record, text)
        finally:
            with self.guard:
                self.active -= 1


class ProbeStudioStore(CreativeStudioStore):
    def __init__(self, root: Path):
        super().__init__(root)
        self.guard = threading.Lock()
        self.active = 0
        self.max_active = 0

    def save(self, draft):
        with self.guard:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        try:
            return super().save(draft)
        finally:
            with self.guard:
                self.active -= 1


def _run_two(worker) -> list[BaseException]:
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def run(index: int) -> None:
        try:
            barrier.wait(timeout=5)
            worker(index)
        except BaseException as exc:  # noqa: BLE001 - re-raised by assertion below
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(index,)) for index in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    return errors


def test_book_analysis_mutations_are_serialized(tmp_path: Path):
    store = ProbeAnalysisStore(tmp_path)
    service = BookAnalysisService(store, _NoGateway())
    content = "第一章 雨夜\n雨落在码头上。\n第二章 码头\n他推开仓门。"

    def worker(index: int) -> None:
        service.import_reference(
            BookAnalysisImportRequest(
                filename=f"参考{index}.txt",
                content=f"{content}\n第{index}份。",
                title=f"参考{index}",
            ),
            f"lock-import-{index}",
        )

    assert _run_two(worker) == []
    assert store.max_active == 1
    assert len(service.list()) == 2


def test_creative_studio_saves_are_serialized(tmp_path: Path):
    store = ProbeStudioStore(tmp_path)
    service = CreativeStudioService(store, _NoGateway())

    def worker(index: int) -> None:
        service.save_draft(CreativeStudioDraft(idea=f"草稿 {index}"))

    assert _run_two(worker) == []
    assert store.max_active == 1
    document = service.get_document()
    assert document.idea in {"草稿 1", "草稿 2"}