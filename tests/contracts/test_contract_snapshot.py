"""Contract snapshot between backend Pydantic models and frontend TS types.

Two independent checks keep the hand-written TypeScript contract honest:

1. ``api_contract_snapshot.json`` pins every field (alias, requiredness and a
   normalized annotation) of every ``app.contracts`` model. Any backend field
   addition, removal, rename, optionality or type change fails until the
   snapshot is deliberately regenerated.
2. For every backend model that has a same-named ``frontend/src/types.ts``
   interface, each backend response field must be declared in TypeScript.
   A short allowlist records fields intentionally not consumed by the UI;
   anything else is drift.

Regenerate the snapshot after an intentional contract change with::

    python -c "from tests.contracts.test_contract_snapshot import regenerate_snapshot; regenerate_snapshot()"
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT_PATH = Path(__file__).with_name("api_contract_snapshot.json")
TYPES_PATH = ROOT / "frontend" / "src" / "types.ts"

# Backend fields deliberately not modelled in the hand-written UI type. Keep
# this list narrow and update it only when a field is genuinely not part of the
# UI-facing response shape (internal persistence metadata or display-only
# adapters on the TS side are handled by the interface having extra keys).
FRONTEND_KNOWN_GAPS: dict[str, set[str]] = {
    "BackupResult": {"totalBytes", "checksum"},
    "ChapterMetadata": {
        "characters",
        "pov",
        "location",
        "dateInStory",
        "foreshadowIds",
        "aiAssistedCount",
        "contentHash",
    },
    "RecoveryCandidate": {"spans"},
    "SettingEntry": {"version", "headingId", "headingName", "validFrom", "validTo"},
    "Snapshot": {"scope", "segmentHashes", "path", "txId"},
    "StyleParameters": {"exclamationPer1K", "ellipsisPer1K"},
    "UiPreferences": {"schemaVersion"},
}

# Core UI contracts must keep a same-named TS interface; deleting or renaming
# one of these types should not silently fall out of the coverage check.
REQUIRED_FRONTEND_TYPES = {
    "ProjectSummary",
    "ProjectOverview",
    "ChapterMetadata",
    "ChapterRecord",
    "SessionInfo",
    "Snapshot",
    "TextCandidate",
    "CandidateView",
    "StyleProfileView",
    "ModelConfigView",
    "ContextPreview",
    "DraftGenerateResult",
    "ContinueGenerateResult",
    "CostLedgerView",
    "CostBudgetStatus",
    "OutlineDocument",
    "MaterialView",
    "SearchResult",
    "SummaryView",
    "ForeshadowView",
    "ConsistencyReport",
    "VersionComparison",
    "EmergenceView",
    "BookAnalysisRecord",
    "BookAnalysisConvertResult",
    "CreativeStudioDocument",
    "TrashEntry",
    "UiPreferences",
}


def _annotation_name(field) -> str:
    annotation = field.annotation
    return getattr(annotation, "__name__", None) or (
        str(annotation).replace("typing.", "").replace("app.contracts.", "")
    )


def _contract_models() -> dict[str, type[BaseModel]]:
    import app.models as models

    found: dict[str, type[BaseModel]] = {}
    for name in models.__all__:
        value = getattr(models, name)
        if (
            isinstance(value, type)
            and issubclass(value, BaseModel)
            and value.__module__.startswith("app.contracts")
        ):
            found[value.__name__] = value
    return dict(sorted(found.items()))


def build_snapshot() -> dict:
    snapshot: dict = {"models": {}}
    for name, cls in _contract_models().items():
        fields = {}
        for field_name, field in cls.model_fields.items():
            fields[field.alias or field_name] = {
                "required": field.is_required(),
                "annotation": _annotation_name(field),
            }
        snapshot["models"][name] = {
            "module": cls.__module__.split(".")[-1],
            "fields": dict(sorted(fields.items())),
        }
    return snapshot


def regenerate_snapshot() -> None:
    SNAPSHOT_PATH.write_text(
        json.dumps(build_snapshot(), ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _parse_ts_interfaces() -> dict[str, dict]:
    sources = [TYPES_PATH, *sorted((TYPES_PATH.parent / "types").glob("*.ts"))]
    interfaces: dict[str, dict] = {}
    pattern = re.compile(
        r"export interface (\w+)(?:<[^>]+>)?(?: extends ([^\{]+))? \{([\s\S]*?)^\}",
        re.MULTILINE,
    )
    for source in sources:
        text = source.read_text(encoding="utf-8")
        for match in pattern.finditer(text):
            name, extends, body = match.groups()
            interfaces[name] = {
                "extends": extends.strip() if extends else None,
                "keys": re.findall(r"^\s*(\w+)\??\s*:", body, re.MULTILINE),
            }
    return interfaces


def _split_top_level_extends(extends: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    current = ""
    for char in extends:
        if char == "<":
            depth += 1
        elif char == ">":
            depth -= 1
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current.strip())
    return parts


def _resolve_ts_keys(interfaces: dict[str, dict], name: str, depth: int = 0) -> set[str]:
    if name not in interfaces or depth > 6:
        return set()
    info = interfaces[name]
    keys = set(info["keys"])
    extends = info["extends"]
    if not extends:
        return keys
    for part in _split_top_level_extends(extends):
        omit = re.match(r"Omit<(\w+),\s*([^>]+)>", part)
        if omit:
            base = _resolve_ts_keys(interfaces, omit.group(1), depth + 1)
            removed = set(re.findall(r'"([^"]+)"', omit.group(2)))
            keys |= base - removed
        elif part in interfaces:
            keys |= _resolve_ts_keys(interfaces, part, depth + 1)
    return keys


def test_contract_snapshot_matches_backend_models() -> None:
    assert SNAPSHOT_PATH.exists(), "contract snapshot is missing"
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    actual = build_snapshot()
    if actual != expected:
        expected_models = expected.get("models", {})
        actual_models = actual["models"]
        added = sorted(set(actual_models) - set(expected_models))
        removed = sorted(set(expected_models) - set(actual_models))
        changed = sorted(
            name
            for name in set(actual_models) & set(expected_models)
            if actual_models[name] != expected_models[name]
        )
        raise AssertionError(
            "backend contract changed; regenerate tests/contracts/api_contract_snapshot.json "
            f"(added={added}, removed={removed}, changed={changed})"
        )


def test_frontend_types_cover_backend_contract_fields() -> None:
    models = _contract_models()
    interfaces = _parse_ts_interfaces()
    for required in REQUIRED_FRONTEND_TYPES:
        assert required in interfaces, f"missing required TS interface: {required}"
        assert required in models, f"missing required backend model: {required}"

    violations: dict[str, list[str]] = {}
    unexpected_gaps: dict[str, list[str]] = {}
    for name in sorted(set(models) & set(interfaces)):
        ts_keys = _resolve_ts_keys(interfaces, name)
        backend_keys = [field.alias or field_name for field_name, field in models[name].model_fields.items()]
        missing = sorted(key for key in backend_keys if key not in ts_keys)
        allowed = FRONTEND_KNOWN_GAPS.get(name, set())
        unexpected = sorted(set(missing) - allowed)
        if unexpected:
            violations[name] = unexpected
        stale_gaps = sorted(set(missing) & allowed)
        if name in FRONTEND_KNOWN_GAPS and set(stale_gaps) != allowed:
            unexpected_gaps[name] = sorted(allowed - set(stale_gaps))

    assert not violations, f"backend fields missing from frontend types: {violations}"
    assert not unexpected_gaps, (
        "FRONTEND_KNOWN_GAPS is stale; fields are now covered or no longer exist: "
        f"{unexpected_gaps}"
    )