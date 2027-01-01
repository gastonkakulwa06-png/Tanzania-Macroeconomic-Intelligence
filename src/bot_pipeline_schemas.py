"""Typed, dependency-light schemas shared by Bank of Tanzania pipelines.

Validation is performed when each dataclass is constructed. Paths use POSIX
relative syntax so manifests remain portable across operating systems.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import Any, Mapping
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID, uuid4


MANIFEST_SCHEMA_VERSION = "1.0.0"

_PIPELINE_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_ISSUE_CODE_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_GIT_COMMIT_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
_SENSITIVE_KEY_RE = re.compile(
    r"(?:^|[_\-\s])(?:password|passwd|secret|token|credential|"
    r"authorization|api[_-]?key|private[_-]?key)(?:$|[_\-\s])",
    re.IGNORECASE,
)
_SECRET_VALUE_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----", re.I),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{20,}\b", re.I),
    re.compile(
        r"\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)"
        r"\s*[:=]\s*[^\s,;]{8,}",
        re.I,
    ),
)


class SchemaValidationError(ValueError):
    """Raised when a schema value violates a declared validation rule."""


class AcquisitionStatus(str, Enum):
    RETRIEVED = "retrieved"
    REUSED = "reused"
    FAILED = "failed"


class IssueSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class QAStatus(str, Enum):
    PENDING = "pending"
    PASS = "pass"
    PASS_WITH_WARNINGS = "pass_with_warnings"
    FAIL = "fail"


def utc_now() -> datetime:
    """Return the current timestamp as an aware UTC datetime."""

    return datetime.now(timezone.utc)


def _validate_utc(value: datetime, field_name: str) -> None:
    if not isinstance(value, datetime):
        raise SchemaValidationError(f"{field_name} must be a datetime")
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise SchemaValidationError(f"{field_name} must be timezone-aware UTC")


def _timestamp_text(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _relative_artifact_path(path: str | None, *, required: bool) -> None:
    if path is None:
        if required:
            raise SchemaValidationError("artifact_path is required for this status")
        return
    if not isinstance(path, str) or not path.strip():
        raise SchemaValidationError("artifact_path must be a non-empty string")
    if "\\" in path or path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise SchemaValidationError("artifact_path must be a relative POSIX path")
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise SchemaValidationError(
            "artifact_path cannot contain empty, '.' or '..' path components"
        )
    if PurePosixPath(path).is_absolute():
        raise SchemaValidationError("artifact_path must be relative")


def _json_copy(value: Any, field_name: str) -> Any:
    try:
        serializable = _plain_json(value)
        return json.loads(
            json.dumps(
                serializable,
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
            )
        )
    except (TypeError, ValueError) as exc:
        raise SchemaValidationError(
            f"{field_name} must contain JSON-compatible values"
        ) from exc


def _reject_secret_material(value: Any, field_name: str) -> None:
    """Reject common credential keys and recognizable secret values."""

    if isinstance(value, Mapping):
        for key, child in value.items():
            if not isinstance(key, str):
                raise SchemaValidationError(f"{field_name} keys must be strings")
            if _SENSITIVE_KEY_RE.search(key):
                raise SchemaValidationError(
                    f"{field_name} contains a credential-like key name"
                )
            _reject_secret_material(child, field_name)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _reject_secret_material(child, field_name)
    elif isinstance(value, str):
        if any(pattern.search(value) for pattern in _SECRET_VALUE_PATTERNS):
            raise SchemaValidationError(
                f"{field_name} contains a recognizable secret-like value"
            )


def _checked_mapping(value: Mapping[str, Any], field_name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise SchemaValidationError(f"{field_name} must be a mapping")
    copied = _json_copy(dict(value), field_name)
    _reject_secret_material(copied, field_name)
    return _freeze_json(copied)


def _freeze_json(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze_json(child) for key, child in value.items()})
    if isinstance(value, list):
        return tuple(_freeze_json(child) for child in value)
    return value


def _plain_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain_json(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain_json(child) for child in value]
    return value


def _validate_source_url(source_url: str) -> None:
    if not isinstance(source_url, str) or not source_url.strip():
        raise SchemaValidationError("source_url must be a non-empty URL")
    try:
        parsed = urlsplit(source_url)
        _ = parsed.port
    except ValueError as exc:
        raise SchemaValidationError("source_url is malformed") from exc
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise SchemaValidationError("source_url must be an absolute HTTP(S) URL")
    if parsed.username is not None or parsed.password is not None:
        raise SchemaValidationError("source_url cannot contain user credentials")
    _reject_secret_material(source_url, "source_url")
    for key, _ in parse_qsl(parsed.query, keep_blank_values=True):
        if _SENSITIVE_KEY_RE.search(key):
            raise SchemaValidationError(
                "source_url query cannot contain credential-like parameter names"
            )


@dataclass(frozen=True)
class RunIdentity:
    """Identity and execution context for one pipeline run."""

    run_id: str
    pipeline: str
    started_at_utc: datetime
    completed_at_utc: datetime | None
    parameters: Mapping[str, Any] = field(default_factory=dict)
    git_commit: str | None = None
    python_version: str = "unknown"

    def __post_init__(self) -> None:
        try:
            parsed_id = UUID(self.run_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise SchemaValidationError("run_id must be a UUID") from exc
        if str(parsed_id) != self.run_id.lower():
            raise SchemaValidationError("run_id must use canonical UUID formatting")
        if not isinstance(self.pipeline, str) or not _PIPELINE_RE.fullmatch(self.pipeline):
            raise SchemaValidationError(
                "pipeline must be a lowercase slug using letters, digits, '_' or '-'"
            )
        _validate_utc(self.started_at_utc, "started_at_utc")
        if self.completed_at_utc is not None:
            _validate_utc(self.completed_at_utc, "completed_at_utc")
            if self.completed_at_utc < self.started_at_utc:
                raise SchemaValidationError(
                    "completed_at_utc cannot be earlier than started_at_utc"
                )
        object.__setattr__(
            self, "parameters", _checked_mapping(self.parameters, "parameters")
        )
        if self.git_commit is not None and not _GIT_COMMIT_RE.fullmatch(
            self.git_commit
        ):
            raise SchemaValidationError("git_commit must be a 7-64 character hex hash")
        if not isinstance(self.python_version, str) or not self.python_version.strip():
            raise SchemaValidationError("python_version must be a non-empty string")

    @classmethod
    def create(
        cls,
        pipeline: str,
        *,
        parameters: Mapping[str, Any] | None = None,
        git_commit: str | None = None,
        python_version: str = "unknown",
        started_at_utc: datetime | None = None,
    ) -> RunIdentity:
        """Create a run identity with a fresh UUID and UTC start timestamp."""

        return cls(
            run_id=str(uuid4()),
            pipeline=pipeline,
            started_at_utc=started_at_utc or utc_now(),
            completed_at_utc=None,
            parameters=parameters or {},
            git_commit=git_commit,
            python_version=python_version,
        )

    def complete(self, completed_at_utc: datetime | None = None) -> RunIdentity:
        """Return a completed copy of this identity."""

        return replace(self, completed_at_utc=completed_at_utc or utc_now())

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "pipeline": self.pipeline,
            "started_at_utc": _timestamp_text(self.started_at_utc),
            "completed_at_utc": _timestamp_text(self.completed_at_utc),
            "parameters": _plain_json(self.parameters),
            "git_commit": self.git_commit,
            "python_version": self.python_version,
        }


@dataclass(frozen=True)
class SourceArtifact:
    """One source acquisition or reuse event and its archived response."""

    source_url: str
    retrieval_timestamp_utc: datetime
    http_status: int | None
    response_sha256: str | None
    artifact_path: str | None
    acquisition_status: AcquisitionStatus
    request_method: str | None = None
    request_parameters: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        _validate_source_url(self.source_url)
        _validate_utc(self.retrieval_timestamp_utc, "retrieval_timestamp_utc")
        try:
            status = AcquisitionStatus(self.acquisition_status)
        except ValueError as exc:
            raise SchemaValidationError(
                "acquisition_status must be retrieved, reused or failed"
            ) from exc
        object.__setattr__(self, "acquisition_status", status)
        if self.http_status is not None and (
            isinstance(self.http_status, bool)
            or not isinstance(self.http_status, int)
            or not 100 <= self.http_status <= 599
        ):
            raise SchemaValidationError("http_status must be an integer from 100 to 599")
        if self.response_sha256 is not None:
            if not isinstance(self.response_sha256, str) or not _SHA256_RE.fullmatch(
                self.response_sha256
            ):
                raise SchemaValidationError("response_sha256 must be 64 hex characters")
            object.__setattr__(self, "response_sha256", self.response_sha256.lower())
        if (self.response_sha256 is None) != (self.artifact_path is None):
            raise SchemaValidationError(
                "response_sha256 and artifact_path must either both be present or absent"
            )
        successful = status in {AcquisitionStatus.RETRIEVED, AcquisitionStatus.REUSED}
        if successful:
            if self.http_status is None or not 200 <= self.http_status < 300:
                raise SchemaValidationError(
                    "retrieved/reused artifacts require a successful HTTP status"
                )
            _relative_artifact_path(self.artifact_path, required=True)
        else:
            _relative_artifact_path(self.artifact_path, required=False)
        if self.request_method is not None and (
            not isinstance(self.request_method, str) or not self.request_method.strip()
        ):
            raise SchemaValidationError("request_method must be non-empty when supplied")
        object.__setattr__(
            self,
            "request_parameters",
            _checked_mapping(self.request_parameters, "request_parameters"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_url": self.source_url,
            "retrieval_timestamp_utc": _timestamp_text(self.retrieval_timestamp_utc),
            "http_status": self.http_status,
            "response_sha256": self.response_sha256,
            "artifact_path": self.artifact_path,
            "acquisition_status": self.acquisition_status.value,
            "request_method": self.request_method,
            "request_parameters": _plain_json(self.request_parameters),
        }


@dataclass(frozen=True)
class OutputArtifact:
    """A versioned output artifact produced by a pipeline run."""

    name: str
    artifact_path: str
    sha256: str
    row_count: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise SchemaValidationError("output artifact name must be non-empty")
        _relative_artifact_path(self.artifact_path, required=True)
        if not isinstance(self.sha256, str) or not _SHA256_RE.fullmatch(self.sha256):
            raise SchemaValidationError("output sha256 must be 64 hex characters")
        object.__setattr__(self, "sha256", self.sha256.lower())
        if self.row_count is not None and (
            isinstance(self.row_count, bool)
            or not isinstance(self.row_count, int)
            or self.row_count < 0
        ):
            raise SchemaValidationError("row_count must be a non-negative integer")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "artifact_path": self.artifact_path,
            "sha256": self.sha256,
            "row_count": self.row_count,
        }


@dataclass(frozen=True)
class PipelineIssue:
    """A row- or field-level data quality issue."""

    issue_code: str
    severity: IssueSeverity
    pipeline: str
    run_id: str
    record_identifier: str | None
    field_name: str | None
    raw_value: Any
    normalized_value: Any
    explanation: str

    def __post_init__(self) -> None:
        if not isinstance(self.issue_code, str) or not _ISSUE_CODE_RE.fullmatch(
            self.issue_code
        ):
            raise SchemaValidationError("issue_code must be a lowercase issue slug")
        try:
            object.__setattr__(self, "severity", IssueSeverity(self.severity))
        except ValueError as exc:
            raise SchemaValidationError(
                "severity must be info, warning, error or critical"
            ) from exc
        if not isinstance(self.pipeline, str) or not _PIPELINE_RE.fullmatch(self.pipeline):
            raise SchemaValidationError("pipeline must be a lowercase pipeline slug")
        try:
            parsed_id = UUID(self.run_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise SchemaValidationError("run_id must be a UUID") from exc
        if str(parsed_id) != self.run_id.lower():
            raise SchemaValidationError("run_id must use canonical UUID formatting")
        for name, value in (
            ("record_identifier", self.record_identifier),
            ("field_name", self.field_name),
            ("explanation", self.explanation),
        ):
            if value is not None and not isinstance(value, str):
                raise SchemaValidationError(f"{name} must be a string or None")
        if not isinstance(self.explanation, str) or not self.explanation.strip():
            raise SchemaValidationError("explanation must be non-empty")
        object.__setattr__(
            self,
            "raw_value",
            _freeze_json(_json_copy(self.raw_value, "raw_value")),
        )
        object.__setattr__(
            self,
            "normalized_value",
            _freeze_json(_json_copy(self.normalized_value, "normalized_value")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_code": self.issue_code,
            "severity": self.severity.value,
            "pipeline": self.pipeline,
            "run_id": self.run_id,
            "record_identifier": self.record_identifier,
            "field_name": self.field_name,
            "raw_value": _plain_json(self.raw_value),
            "normalized_value": _plain_json(self.normalized_value),
            "explanation": self.explanation,
        }


@dataclass(frozen=True)
class PipelineManifest:
    """Run manifest referencing immutable inputs and versioned outputs."""

    run_identity: RunIdentity
    input_artifacts: tuple[SourceArtifact, ...]
    output_artifacts: tuple[OutputArtifact, ...]
    qa_status: QAStatus
    issue_counts: Mapping[str, int] = field(default_factory=dict)
    schema_version: str = MANIFEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MANIFEST_SCHEMA_VERSION:
            raise SchemaValidationError(
                f"unsupported schema_version: {self.schema_version}"
            )
        if not isinstance(self.run_identity, RunIdentity):
            raise SchemaValidationError("run_identity must be a RunIdentity")
        try:
            object.__setattr__(self, "qa_status", QAStatus(self.qa_status))
        except ValueError as exc:
            raise SchemaValidationError(
                "qa_status must be pending, pass, pass_with_warnings or fail"
            ) from exc
        inputs = tuple(self.input_artifacts)
        outputs = tuple(self.output_artifacts)
        if any(not isinstance(item, SourceArtifact) for item in inputs):
            raise SchemaValidationError("input_artifacts must contain SourceArtifact values")
        if any(not isinstance(item, OutputArtifact) for item in outputs):
            raise SchemaValidationError("output_artifacts must contain OutputArtifact values")
        if len({item.artifact_path for item in inputs if item.artifact_path}) != len(
            [item for item in inputs if item.artifact_path]
        ):
            raise SchemaValidationError("input artifact paths must be unique")
        if len({item.artifact_path for item in outputs}) != len(outputs):
            raise SchemaValidationError("output artifact paths must be unique")
        object.__setattr__(self, "input_artifacts", inputs)
        object.__setattr__(self, "output_artifacts", outputs)
        if not isinstance(self.issue_counts, Mapping):
            raise SchemaValidationError("issue_counts must be a mapping")
        counts = _json_copy(dict(self.issue_counts), "issue_counts")
        for code, count in counts.items():
            if not _ISSUE_CODE_RE.fullmatch(code):
                raise SchemaValidationError("issue_counts keys must be issue-code slugs")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise SchemaValidationError("issue_counts values must be non-negative integers")
        object.__setattr__(self, "issue_counts", counts)
        if self.qa_status is not QAStatus.PENDING and (
            self.run_identity.completed_at_utc is None
        ):
            raise SchemaValidationError(
                "completed QA status requires a completed run identity"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_identity": self.run_identity.to_dict(),
            "input_artifacts": [item.to_dict() for item in self.input_artifacts],
            "output_artifacts": [item.to_dict() for item in self.output_artifacts],
            "qa_status": self.qa_status.value,
            "issue_counts": _plain_json(self.issue_counts),
        }

    def to_json(self, *, indent: int = 2) -> str:
        """Serialize this manifest as stable, secret-checked JSON."""

        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            allow_nan=False,
            indent=indent,
            sort_keys=True,
        )
