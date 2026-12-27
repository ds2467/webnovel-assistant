"""Unit tests for the S1 bible parser, serializer, validator and renderer."""

import pytest

from app.domain.bible import (
    bible_source_hash,
    parse_bible,
    render_derivative,
    render_name_dict,
    serialize_bible,
    validate_bible,
)
from app.models import SettingEntryType


SAMPLE_BIBLE = """# 作品圣经

## s-001 | worldview | 雾都

```setting
id: s-001
type: worldview
name: 雾都
aliases: [雾港, 旧港]
fields:
  时代: 蒸汽朋克
refs: []
```

终年笼罩在工业浓雾中的港口城市。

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

主角，在雾都执业。
"""


def test_空圣经_解析为空文档() -> None:
    document = parse_bible("# 作品圣经\n")
    assert document.entries == []


def test_解析圣经_往返序列化_内容不变() -> None:
    document = parse_bible(SAMPLE_BIBLE)
    assert len(document.entries) == 2
    assert document.entries[0].id == "s-001"
    assert document.entries[0].aliases == ["雾港", "旧港"]
    assert document.entries[0].fields == {"时代": "蒸汽朋克"}
    assert "工业浓雾" in document.entries[0].body
    assert document.entries[1].refs == ["s-001"]

    roundtrip = parse_bible(serialize_bible(document))
    assert [entry.id for entry in roundtrip.entries] == ["s-001", "s-002"]
    assert roundtrip.entries[0].body.strip() == document.entries[0].body.strip()
    assert roundtrip.entries[1].refs == ["s-001"]


def test_正文包含二级标题与条目样式文本_往返不拆分() -> None:
    document = parse_bible(SAMPLE_BIBLE)
    document.entries[0].body = (
        "正文开头\n\n## 角色心理\n保留这个标题。\n\n"
        "## s-fake | character | 伪装条目\n这一行仍属于正文。"
    )

    roundtrip = parse_bible(serialize_bible(document))

    assert len(roundtrip.entries) == 2
    assert roundtrip.entries[0].body == document.entries[0].body


def test_sourceHash_内容变化即变化() -> None:
    original = bible_source_hash(SAMPLE_BIBLE)
    changed = bible_source_hash(SAMPLE_BIBLE + "多了一行\n")
    assert original != changed


def test_条目缺少必填字段_拒绝() -> None:
    broken = """# 作品圣经

## s-001 | worldview | 雾都

```setting
name: 雾都
```
"""
    with pytest.raises(ValueError):
        parse_bible(broken)


def test_无setting围栏块_拒绝() -> None:
    broken = """# 作品圣经

## s-001 | worldview | 雾都

没有字段块。
"""
    with pytest.raises(ValueError):
        parse_bible(broken)


def test_aliases非字符串列表_拒绝() -> None:
    broken = """# 作品圣经

## s-001 | worldview | 雾都

```setting
id: s-001
type: worldview
name: 雾都
aliases: 不是列表
```
"""
    with pytest.raises(ValueError):
        parse_bible(broken)


def test_fields值非字符串_拒绝() -> None:
    broken = """# 作品圣经

## s-001 | worldview | 雾都

```setting
id: s-001
type: worldview
name: 雾都
fields:
  数字: 123
```
"""
    with pytest.raises(ValueError):
        parse_bible(broken)


def test_重复id_体检报错() -> None:
    document = parse_bible(SAMPLE_BIBLE)
    document.entries.append(document.entries[0].model_copy())
    issues = validate_bible(document)
    assert any(issue.code == "DUPLICATE_ENTRY_ID" for issue in issues)


def test_标题与块内id不一致_体检报错() -> None:
    broken = """# 作品圣经

## s-001 | worldview | 雾都

```setting
id: s-009
type: worldview
name: 雾都
```
"""
    issues = validate_bible(parse_bible(broken))
    assert any(issue.code == "HEADING_ID_MISMATCH" for issue in issues)


def test_refs引用不存在条目_体检报错() -> None:
    broken = """# 作品圣经

## s-001 | character | 林岚

```setting
id: s-001
type: character
name: 林岚
refs: [s-999]
```
"""
    issues = validate_bible(parse_bible(broken))
    assert any(issue.code == "BROKEN_REF" for issue in issues)


def test_世界观条目_渲染到世界观派生() -> None:
    document = parse_bible(SAMPLE_BIBLE)
    rendered = render_derivative(document, SettingEntryType.WORLDVIEW)
    assert "雾都" in rendered
    assert "林岚" not in rendered
    assert "sourceHash" in rendered


def test_人物条目_渲染到人物库() -> None:
    document = parse_bible(SAMPLE_BIBLE)
    rendered = render_derivative(document, SettingEntryType.CHARACTER)
    assert "林岚" in rendered
    assert "岚子" in rendered
    # Worldview-only descriptive body must not leak into the character derivative.
    assert "工业浓雾" not in rendered


def test_名称词典包含name与所有aliases() -> None:
    document = parse_bible(SAMPLE_BIBLE)
    name_dict = render_name_dict(document)
    entries = name_dict["entries"]
    names = {entry["name"] for entry in entries}
    assert "雾都" in names and "林岚" in names
    aliases = {alias for entry in entries for alias in entry["aliases"]}
    assert {"雾港", "旧港", "岚子"} <= aliases


def test_bible聚合全部条目_包含generatedAt与sourceHash() -> None:
    document = parse_bible(SAMPLE_BIBLE)
    rendered = render_derivative(document, "bible")
    assert "雾都" in rendered and "林岚" in rendered
    assert "generatedAt" in rendered
    # sourceHash is bound to the normalized serialized bible, not raw input text.
    assert bible_source_hash(serialize_bible(document)) in rendered
