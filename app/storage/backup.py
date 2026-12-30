"""Immutable full/incremental backup packages and verified new-root restores."""

from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import subprocess
import threading
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from app.domain.text import file_hash, hash_bytes
from app.models import (
    AuthorizationError,
    BackupFaultDomain,
    BackupResult,
    BackupSettings,
    BusinessRuleError,
    ConflictError,
    ContractModel,
    FileState,
    ProjectConfig,
    RestoreResult,
    WriteGrant,
)
from app.storage.atomic import AtomicFileWriter
from app.storage.locks import LockManager
from app.storage.paths import PathGuard
from app.storage.repositories import (
    PROJECT_DIRECTORIES,
    ChapterRepository,
    ProjectRepository,
    ProvenanceRepository,
)


BACKUP_INDEX = "backup-index.json"
MANIFEST_NAME = "backup-manifest.json"

# Chapter conflicts write ``-disk.md`` / ``-memory.md``; journal preflight writes
# ``-<index>.bin``; per-chapter sync conflicts preserve both sides as
# ``-sync-local.md`` / ``-sync-remote.md``. Only these generated names are
# treated as evidence payload.
_CONFLICT_ARTIFACT = re.compile(
    r"^[0-9a-f]{32}-((disk|memory|sync-local|sync-remote)\.md|\d+\.bin)$"
)


class BackupEntry(ContractModel):
    """Describe one changed path and its required state after this backup."""

    path: str = Field(min_length=1)
    op: Literal["add", "update", "delete"]
    hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    size: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_state(self):
        if self.op == "delete" and (self.hash is not None or self.size != 0):
            raise ValueError("A deleted entry cannot have payload metadata")
        if self.op != "delete" and self.hash is None:
            raise ValueError("A present entry requires a hash")
        return self


class BackupManifest(ContractModel):
    """Define the checksummed contract stored in each immutable package."""

    backup_id: str = Field(pattern=r"^backup-[0-9a-f]{32}$")
    base_backup_id: str | None = Field(
        default=None, pattern=r"^backup-[0-9a-f]{32}$"
    )
    project_id: UUID
    timestamp: datetime
    kind: Literal["full", "incremental"]
    entries: list[BackupEntry] = Field(default_factory=list)
    file_count: int = Field(ge=0)
    total_bytes: int = Field(ge=0)
    checksum: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_manifest(self):
        if self.kind == "full" and self.base_backup_id is not None:
            raise ValueError("A full backup cannot have a parent")
        if self.kind == "incremental" and self.base_backup_id is None:
            raise ValueError("An incremental backup requires a parent")
        paths = [entry.path for entry in self.entries]
        if len(paths) != len(set(paths)):
            raise ValueError("Backup entry paths must be unique")
        if self.file_count != len(self.entries):
            raise ValueError("Backup file count does not match its entries")
        if self.total_bytes != sum(entry.size for entry in self.entries):
            raise ValueError("Backup byte count does not match its entries")
        return self


@dataclass(frozen=True)
class _StoredFile:
    entry: BackupEntry
    package: Path


@dataclass(frozen=True)
class _ValidatedChain:
    manifests: list[BackupManifest]
    files: dict[str, _StoredFile]


class BackupStore:
    """Create consistent backup snapshots and restore only into absent roots."""

    def __init__(self):
        self._writer = AtomicFileWriter()
        self._target_lock = threading.RLock()

    def create(
        self,
        project_root: Path,
        project_id: UUID,
        target: Path,
        kind: Literal["full", "incremental"],
        base_backup_id: str | None,
        grant: WriteGrant,
    ) -> BackupResult:
        """Copy a locked consistency view, then release project locks while packing."""

        project_root = project_root.resolve(strict=False)
        target = _absolute_directory(target, "Backup target")
        _assert_separate_roots(project_root, target)
        PathGuard.resolve(target, ".", grant)
        try:
            with LockManager(project_root).transaction([]):
                current = _read_consistency_view(project_root)
            with self._target_lock:
                return self._create_package(
                    project_root, project_id, target, kind, base_backup_id, current, grant
                )
        except OSError as exc:
            raise ConflictError("Backup storage operation failed") from exc

    def restore(
        self,
        project_root: Path,
        project_id: UUID,
        backup_target: Path,
        backup_id: str,
        destination: Path,
        grant: WriteGrant,
    ) -> RestoreResult:
        """Validate the complete chain before writing an absent destination root."""

        backup_target = _absolute_directory(backup_target, "Backup source")
        destination = _absolute_directory(destination, "Restore destination")
        _assert_separate_roots(project_root.resolve(strict=False), destination)
        _assert_separate_roots(backup_target, destination)
        PathGuard.resolve(destination, ".", grant)
        if destination.exists():
            raise ConflictError("Restore destination must be a new directory")
        try:
            with self._target_lock:
                chain = _load_chain(backup_target, project_id, backup_id)
                _restore_files(destination, chain, grant)
                _verify_restored_files(destination, chain)
                config = _validate_restored_project(destination, project_id)
                restored_project_id = _fork_project_identity(destination, config, grant)
                _ensure_project_directories(destination, grant)
                return RestoreResult(
                    project_id=restored_project_id,
                    backup_id=backup_id,
                    destination=str(destination),
                    file_count=len(chain.files),
                    total_bytes=sum(item.entry.size for item in chain.files.values()),
                    verified=True,
                )
        except OSError as exc:
            raise ConflictError("Restore storage operation failed") from exc

    def list_backups(
        self, target: Path, project_id: UUID, project_root: Path | None = None
    ) -> list[BackupResult]:
        """List checksum-validated backups for one project under a target root."""

        target = _absolute_directory(target, "Backup target")
        domain, independent, rpo = (
            _fault_domain_profile(project_root, target)
            if project_root is not None
            else ("unverified", False, False)
        )
        results: list[BackupResult] = []
        if not target.is_dir():
            return results
        for entry in target.iterdir():
            if not entry.is_dir() or not entry.name.startswith("backup-"):
                continue
            try:
                manifest = _read_manifest(target, entry.name, project_id)
            except (ConflictError, AuthorizationError):
                continue
            results.append(
                BackupResult(
                    **manifest.model_dump(exclude={"entries"}),
                    target=str(target),
                    manifest_path=str(entry / MANIFEST_NAME),
                    fault_domain=domain,
                    independent_fault_domain=independent,
                    rpo_verified=rpo,
                )
            )
        results.sort(key=lambda item: item.timestamp, reverse=True)
        return results

    def _create_package(
        self,
        project_root: Path,
        project_id: UUID,
        target: Path,
        kind: Literal["full", "incremental"],
        base_backup_id: str | None,
        current: dict[str, bytes],
        grant: WriteGrant,
    ) -> BackupResult:
        previous = (
            _load_chain(target, project_id, base_backup_id or "")
            if kind == "incremental"
            else _ValidatedChain([], {})
        )
        entries = _diff_entries(current, previous.files)
        manifest = _new_manifest(project_id, kind, base_backup_id, entries)
        _write_package(target, manifest, current, grant, self._writer)
        _load_chain(target, project_id, manifest.backup_id)
        _register_success(target, manifest, grant, self._writer)
        domain, independent, rpo = _fault_domain_profile(project_root, target)
        return BackupResult(
            **manifest.model_dump(exclude={"entries"}),
            target=str(target),
            manifest_path=str(target / manifest.backup_id / MANIFEST_NAME),
            fault_domain=domain,
            independent_fault_domain=independent,
            rpo_verified=rpo,
        )


def _read_consistency_view(root: Path) -> dict[str, bytes]:
    """Read authoritative files while the caller holds project and journal locks."""

    snapshot = {}
    for directory, _, filenames in os.walk(root, followlinks=False):
        for filename in filenames:
            path = Path(directory) / filename
            relative = path.relative_to(root)
            if not _is_authoritative(relative):
                continue
            relative_posix = relative.as_posix()
            guarded = PathGuard.resolve_relative(root, relative_posix)
            snapshot[relative_posix] = guarded.read_bytes()
    return snapshot


def _is_authoritative(relative: Path) -> bool:
    parts = relative.parts
    if not parts or relative.suffix == ".tmp" or relative.name.startswith(".index.db"):
        return False
    if parts[0] in {"export", ".sync"}:
        # ``.sync`` is per-device sync bookkeeping (device id, last base copies);
        # it must never travel inside a backup or a restored copy.
        return False
    if parts[0] == ".recovery":
        if len(parts) == 2:
            return relative.suffix == ".log" or relative.name.endswith(".checkpoint.json")
        # Conflict copies and quarantined logs are the only surviving evidence of
        # an interrupted or externally-modified write. Leaving them outside the
        # backup authority set meant a single disk failure destroyed the very
        # copies that exist to prevent data loss.
        if len(parts) == 3 and parts[1] == "conflicts":
            return bool(_CONFLICT_ARTIFACT.match(parts[2]))
        if len(parts) == 4 and parts[1] == "quarantine":
            return relative.suffix == ".log" or relative.name.endswith(".checkpoint.json")
        return False
    return parts[0] == "08-素材" or relative.suffix.lower() in {".md", ".json"}


def _diff_entries(current: dict[str, bytes], previous: dict[str, _StoredFile]):
    entries = []
    for path, data in sorted(current.items()):
        digest = hash_bytes(data)
        old = previous.get(path)
        operation = "add" if old is None else "update" if old.entry.hash != digest else None
        if operation:
            entries.append(BackupEntry(path=path, op=operation, hash=digest, size=len(data)))
    for path in sorted(previous.keys() - current.keys()):
        entries.append(BackupEntry(path=path, op="delete"))
    return entries


def _new_manifest(project_id, kind, base_backup_id, entries) -> BackupManifest:
    manifest = BackupManifest(
        backup_id=f"backup-{uuid4().hex}",
        base_backup_id=base_backup_id,
        project_id=project_id,
        timestamp=datetime.now(timezone.utc),
        kind=kind,
        entries=entries,
        file_count=len(entries),
        total_bytes=sum(entry.size for entry in entries),
        checksum="0" * 64,
    )
    return manifest.model_copy(update={"checksum": _manifest_checksum(manifest)})


def _write_package(target, manifest, current, grant, writer) -> None:
    partial = PathGuard.resolve(target, f".partial-{manifest.backup_id}", grant)
    final = PathGuard.resolve(target, manifest.backup_id, grant)
    if partial.exists() or final.exists():
        raise ConflictError("Backup package already exists")
    for entry in manifest.entries:
        if entry.op == "delete":
            continue
        relative = f".partial-{manifest.backup_id}/payload/{entry.path}"
        _write_authorized(target, relative, current[entry.path], grant, writer)
    payload = json.dumps(
        manifest.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2
    ).encode("utf-8") + b"\n"
    _write_authorized(
        target, f".partial-{manifest.backup_id}/{MANIFEST_NAME}", payload, grant, writer
    )
    PathGuard.resolve(target, manifest.backup_id, grant)
    os.replace(partial, final)


def _write_authorized(target, relative, data, grant, writer) -> None:
    path = PathGuard.resolve(target, relative, grant)
    writer.write_bytes(path, data, FileState.ABSENT, None)


def _register_success(target, manifest, grant, writer) -> None:
    path = PathGuard.resolve(target, BACKUP_INDEX, grant)
    index = _read_index(path)
    if index and UUID(index["projectId"]) != manifest.project_id:
        raise AuthorizationError("Backup target belongs to another project")
    before_state = FileState.PRESENT if path.is_file() else FileState.ABSENT
    before_hash = file_hash(path) if before_state == FileState.PRESENT else None
    payload = json.dumps(
        {
            "projectId": str(manifest.project_id),
            "latestBackupId": manifest.backup_id,
            "lastSuccessAt": manifest.timestamp.isoformat(),
        },
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8") + b"\n"
    PathGuard.resolve(target, BACKUP_INDEX, grant)
    writer.write_bytes(path, payload, before_state, before_hash)


def _read_index(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text("utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("projectId"), str):
            raise ValueError("Invalid backup index")
        UUID(value["projectId"])
        if not isinstance(value.get("latestBackupId"), str):
            raise ValueError("Invalid latest backup ID")
        return value
    except (OSError, ValueError) as exc:
        raise ConflictError("Backup success index is invalid") from exc


def _load_chain(target: Path, project_id: UUID, backup_id: str) -> _ValidatedChain:
    manifests = []
    seen = set()
    current_id = backup_id
    while current_id:
        if current_id in seen:
            raise ConflictError("Backup parent chain contains a cycle")
        seen.add(current_id)
        manifest = _read_manifest(target, current_id, project_id)
        manifests.append(manifest)
        current_id = manifest.base_backup_id or ""
    manifests.reverse()
    if not manifests or manifests[0].kind != "full":
        raise ConflictError("Backup chain does not start with a full backup")
    files = {}
    for index, manifest in enumerate(manifests):
        expected_kind = "full" if index == 0 else "incremental"
        if manifest.kind != expected_kind:
            raise ConflictError("Backup parent chain has an invalid sequence")
        files = _apply_manifest(target, manifest, files)
    return _ValidatedChain(manifests, files)


def _read_manifest(target: Path, backup_id: str, project_id: UUID) -> BackupManifest:
    try:
        path = PathGuard.resolve_relative(target, f"{backup_id}/{MANIFEST_NAME}")
        manifest = BackupManifest.model_validate_json(path.read_text("utf-8"))
    except (OSError, ValueError, AuthorizationError) as exc:
        raise ConflictError("Backup manifest is missing or invalid") from exc
    if manifest.project_id != project_id:
        raise AuthorizationError("Backup chain belongs to another project")
    if _manifest_checksum(manifest) != manifest.checksum:
        raise ConflictError("Backup manifest checksum mismatch")
    return manifest


def _apply_manifest(target, manifest, files) -> dict:
    updated = dict(files)
    package = target / manifest.backup_id
    for entry in manifest.entries:
        _validate_payload(package, entry)
        if manifest.kind == "full" and entry.op != "add":
            raise ConflictError("A full backup can contain only add entries")
        if entry.op == "add" and entry.path in updated:
            raise ConflictError("Backup add entry already exists in its parent state")
        if entry.op in {"update", "delete"} and entry.path not in updated:
            raise ConflictError("Backup change entry is missing from its parent state")
        if entry.op == "delete":
            del updated[entry.path]
        else:
            updated[entry.path] = _StoredFile(entry, package)
    return updated


def _validate_payload(package: Path, entry: BackupEntry) -> None:
    path = _payload_path(package, entry.path)
    if entry.op == "delete":
        if path.exists():
            raise ConflictError("A delete entry cannot contain payload data")
        return
    if not path.is_file() or path.stat().st_size != entry.size:
        raise ConflictError("Backup payload is missing or has an invalid size")
    if file_hash(path) != entry.hash:
        raise ConflictError("Backup payload hash mismatch")


def _payload_path(package: Path, relative: str) -> Path:
    try:
        return PathGuard.resolve_relative(package, f"payload/{relative}")
    except AuthorizationError as exc:
        raise ConflictError("Backup entry path is invalid") from exc


def _restore_files(destination, chain, grant) -> None:
    writer = AtomicFileWriter()
    for relative, stored in sorted(chain.files.items()):
        data = _read_verified_payload(stored)
        _write_authorized(destination, relative, data, grant, writer)


def _read_verified_payload(stored: _StoredFile) -> bytes:
    data = _payload_path(stored.package, stored.entry.path).read_bytes()
    if len(data) != stored.entry.size or hash_bytes(data) != stored.entry.hash:
        raise ConflictError("Backup payload changed during restore")
    return data


def _verify_restored_files(destination: Path, chain: _ValidatedChain) -> None:
    for relative, stored in chain.files.items():
        path = PathGuard.resolve_relative(destination, relative)
        if not path.is_file() or file_hash(path) != stored.entry.hash:
            raise ConflictError("Restored file failed its hash verification")
    for manifest in chain.manifests:
        for entry in manifest.entries:
            if entry.op == "delete" and entry.path not in chain.files:
                path = PathGuard.resolve_relative(destination, entry.path)
                if path.exists():
                    raise ConflictError("Deleted backup entry was restored unexpectedly")


def _validate_restored_project(destination: Path, project_id: UUID) -> ProjectConfig:
    config = ProjectRepository().load(destination)
    if config.project_id != project_id:
        raise AuthorizationError("Restored project ID does not match the active project")
    chapters = ChapterRepository().list(destination)
    provenance = ProvenanceRepository()
    for chapter in chapters:
        provenance.get(destination, chapter.metadata.id)
    return config


def _fork_project_identity(
    destination: Path, config: ProjectConfig, grant: WriteGrant
) -> UUID:
    """Give the verified restore its own identity without touching the source root."""

    restored_id = uuid4()
    restored = config.model_copy(
        update={"project_id": restored_id, "backup": BackupSettings()}
    )
    payload = json.dumps(
        restored.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2
    ) + "\n"
    path = PathGuard.resolve(destination, "project.json", grant)
    AtomicFileWriter().write_text(path, payload, FileState.PRESENT, file_hash(path))
    return restored_id


def _ensure_project_directories(destination: Path, grant: WriteGrant) -> None:
    for relative in PROJECT_DIRECTORIES:
        path = PathGuard.resolve(destination, relative, grant)
        path.mkdir(parents=True, exist_ok=True)


def _manifest_checksum(manifest: BackupManifest) -> str:
    payload = json.dumps(
        manifest.model_dump(mode="json", by_alias=True, exclude={"checksum"}),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hash_bytes(payload)


def _absolute_directory(value: Path, label: str) -> Path:
    path = value.expanduser()
    if not path.is_absolute():
        raise BusinessRuleError(f"{label} must be an absolute path")
    return path.resolve(strict=False)


def _assert_separate_roots(first: Path, second: Path) -> None:
    if _contains(first, second) or _contains(second, first):
        raise AuthorizationError("Project, backup, and restore roots must not overlap")


def _contains(root: Path, candidate: Path) -> bool:
    try:
        return os.path.commonpath([str(root), str(candidate)]) == str(root)
    except ValueError:
        return False


def _fault_domain_profile(
    project_root: Path, target: Path
) -> tuple[BackupFaultDomain, bool, bool]:
    """Classify whether a backup target survives a single physical disk failure.

    Returns (fault_domain, independent_fault_domain, rpo_verified). Only a
    confirmed different physical disk counts as an independent fault domain;
    different volumes on the same disk must not be reported as safe.
    """

    try:
        project_volume = _volume_key(project_root)
        target_volume = _volume_key(target)
    except OSError:
        return "unverified", False, False
    if project_volume and project_volume == target_volume:
        return "same-volume", False, False
    project_disk = _physical_disk_id(project_root)
    target_disk = _physical_disk_id(target)
    if project_disk is not None and target_disk is not None:
        if project_disk == target_disk:
            return "same-disk", False, False
        return "independent-disk", True, True
    return "unverified", False, False


def _volume_key(path: Path) -> str:
    resolved = path.expanduser().resolve(strict=False)
    if os.name == "nt" and resolved.drive:
        return resolved.drive.upper()
    try:
        return f"dev:{resolved.stat().st_dev}"
    except OSError:
        return ""


def _physical_disk_id(path: Path) -> int | None:
    if os.name != "nt":
        return None
    drive = path.expanduser().resolve(strict=False).drive
    if len(drive) != 2 or drive[1] != ":":
        return None
    return _windows_disk_map().get(drive[0].upper())


@lru_cache(maxsize=1)
def _windows_disk_map() -> dict[str, int]:
    """Resolve drive letters to physical disk numbers without admin rights.

    Windows has no unprivileged direct API for this (opening ``\\\\.\\C:`` needs
    administrator access), so query the Storage module once per process and fall
    back to CIM. One slow spawn covers every drive; lookups are then cached.
    """

    script = (
        "try { Get-Partition -ErrorAction Stop | Where-Object { $_.DriveLetter } | "
        "ForEach-Object { \"$($_.DriveLetter)=$($_.DiskNumber)\" } } "
        "catch { Get-CimInstance Win32_LogicalDiskToPartition -ErrorAction Stop | "
        "ForEach-Object { $m = [regex]::Match($_.Antecedent.DeviceID, 'Disk #(\\d+)'); "
        "if ($m.Success -and $_.Dependent.DeviceID -match '^([A-Z]):$') { "
        "\"$($Matches[1])=$($m.Groups[1].Value)\" } } }"
    )
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if completed.returncode != 0:
        return {}
    mapping: dict[str, int] = {}
    for line in completed.stdout.splitlines():
        letter, _, number = line.strip().partition("=")
        if len(letter) == 1 and letter.isalpha() and number.isdigit():
            mapping[letter.upper()] = int(number)
    return mapping
