"""Repository tests for reading the bible and building same-transaction operations."""

import pytest

from app.domain.bible import parse_bible
from app.models import BibleDocument, ConflictError
from app.storage.bible_repository import BibleRepository
from app.storage.repositories import (
    BIBLE_PATH,
    DERIVATIVE_PATHS,
    NAME_DICT_PATH,
)


SAMPLE_BIBLE = """# 作品圣经

## s-001 | worldview | 雾都

```setting
id: s-001
type: worldview
name: 雾都
aliases: [雾港]
fields:
  时代: 蒸汽朋克
refs: []
```

工业浓雾笼罩的港口。

## s-002 | character | 林岚

```setting
id: s-002
type: character
name: 林岚
aliases: [岚子]
fields:
  身份: 侦探
refs: [s-001]
```

主角。
"""


@pytest.fixture
def repo(tmp_path):
    return tmp_path


@pytest.fixture
def sample_bible_document() -> BibleDocument:
    return parse_bible(SAMPLE_BIBLE)


def test_读不存在圣经_返回空文档(repo) -> None:
    document = BibleRepository().get(repo)
    assert document.entries == []


def test_读损坏圣经_抛明确错误(repo) -> None:
    (repo / BIBLE_PATH).write_text("不是合法圣经\n## 坏标题\n", encoding="utf-8")
    with pytest.raises(ConflictError):
        BibleRepository().get(repo)


def test_构建写入op_覆盖圣经全部派生物与名称词典(repo, sample_bible_document) -> None:
    operations = BibleRepository().operations_for(repo, sample_bible_document)
    paths = {operation.path for operation in operations}
    assert BIBLE_PATH in paths
    assert NAME_DICT_PATH in paths
    assert set(DERIVATIVE_PATHS.values()) <= paths


def test_构建写入op_before_absent标记为create(repo, sample_bible_document) -> None:
    operations = BibleRepository().operations_for(repo, sample_bible_document)
    for operation in operations:
        assert operation.before_state == "absent"
        assert operation.op == "create"


def test_再次构建写入op_before_present标记为update(repo, sample_bible_document) -> None:
    operations = BibleRepository().operations_for(repo, sample_bible_document)
    paths = {op.path for op in operations}
    # Simulate a previous commit by writing the files directly.
    for operation in operations:
        target = repo / operation.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(operation.after_content, encoding="utf-8")
    second = BibleRepository().operations_for(repo, sample_bible_document)
    assert {op.path for op in second} == paths
    for operation in second:
        assert operation.before_state == "present"
        assert operation.op == "update"


def test_名称词典op内容包含所有条目名称(repo, sample_bible_document) -> None:
    operations = BibleRepository().operations_for(repo, sample_bible_document)
    name_op = next(op for op in operations if op.path == NAME_DICT_PATH)
    assert "雾都" in name_op.after_content
    assert "林岚" in name_op.after_content
