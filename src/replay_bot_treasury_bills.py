"""Offline replay of archived Bank of Tanzania Treasury Bill responses.

This module never creates an HTTP session. It reads the saved auction index,
response JSON and metadata, reuses the existing normalizer and writes a new,
run-scoped output directory without replacing canonical artifacts.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import subprocess
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

try:
    import ingest_bot_treasury_bills as ingestion
    from bot_pipeline_schemas import (
        AcquisitionStatus,
        IssueSeverity,
        OutputArtifact,
        PipelineIssue,
        PipelineManifest,
        QAStatus,
        RunIdentity,
        SourceArtifact,
        utc_now,
    )
except ModuleNotFoundError:  # Supports `python -m src.replay_bot_treasury_bills`.
    from src import ingest_bot_treasury_bills as ingestion
    from src.bot_pipeline_schemas import (
        AcquisitionStatus,
        IssueSeverity,
        OutputArtifact,
        PipelineIssue,
        PipelineManifest,
        QAStatus,
        RunIdentity,
        SourceArtifact,
        utc_now,
    )


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw" / "bot" / "treasury_bills"
DEFAULT_CANONICAL_CSV = (
    PROJECT_ROOT / "data" / "processed" / "bot_treasury_bill_auctions.csv"
)
DEFAULT_OUTPUT_ROOT = (
    PROJECT_ROOT / "data" / "processed" / "bot" / "treasury_bills" / "runs"
)
PIPELINE_NAME = "bot_treasury_bills"
INDEX_FILE = "auction_index.html"
INDEX_METADATA_FILE = "auction_index.metadata.json"

OUTPUT_COLUMNS = [
    "auction_number",
    "auction_date",
    "maturity_date",
    "settlement_date",
    "maturity_tenor",
    "number_of_bids",
    "successful_bids",
    "amount_offered",
    "amount_tendered",
    "successful_amount",
    "under_over_subscribed",
    "minimum_successful_price",
    "weighted_average_price",
    "weighted_average_yield",
    "highest_bid_per_100",
    "lowest_bid_per_100",
    "source_institution",
    "source_url",
    "source_detail_url",
    "source_auction_id",
    "retrieval_timestamp",
    "raw_response_hash",
    "raw_response_file",
    "raw_source_fields",
]
DATE_FIELDS = ("auction_date", "maturity_date", "settlement_date")
NUMERIC_FIELDS = tuple(ingestion.FIELD_LABELS.values())


class ArchiveReplayError(RuntimeError):
    """Raised when the archive cannot provide an index for offline replay."""


@dataclass(frozen=True)
class ReplayResult:
    run_identity: RunIdentity
    output_dir: Path
    dataset_path: Path
    issues_path: Path
    quality_report_path: Path
    comparison_path: Path
    manifest_path: Path
    qa_status: QAStatus
    comparison: dict[str, Any]
    validation: dict[str, Any]
    issues: tuple[PipelineIssue, ...]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _relative_path(path: Path, artifact_root: Path) -> str:
    try:
        return path.resolve().relative_to(artifact_root.resolve()).as_posix()
    except ValueError as exc:
        raise ArchiveReplayError(
            f"Artifact is outside the configured artifact root: {path}"
        ) from exc


def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _read_metadata(path: Path) -> tuple[dict[str, Any], str | None]:
    if not path.is_file():
        return {}, "missing_metadata"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}, "invalid_metadata_json"
    if not isinstance(value, dict):
        return {}, "invalid_metadata_shape"
    return value, None


def _issue(
    run: RunIdentity,
    issue_code: str,
    severity: IssueSeverity,
    explanation: str,
    *,
    record_identifier: str | None = None,
    field_name: str | None = None,
    raw_value: Any = None,
    normalized_value: Any = None,
) -> PipelineIssue:
    return PipelineIssue(
        issue_code=issue_code,
        severity=severity,
        pipeline=PIPELINE_NAME,
        run_id=run.run_id,
        record_identifier=record_identifier,
        field_name=field_name,
        raw_value=raw_value,
        normalized_value=normalized_value,
        explanation=explanation,
    )


def _metadata_hash_map(raw_dir: Path, artifact_root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in sorted(raw_dir.glob("*.metadata.json")):
        hashes[_relative_path(path, artifact_root)] = sha256_file(path)
    return hashes


def _git_context(project_root: Path) -> tuple[str | None, bool]:
    try:
        commit_result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=project_root,
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        commit = commit_result.stdout.strip() if commit_result.returncode == 0 else None
        status_result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=project_root,
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        dirty = status_result.returncode != 0 or bool(status_result.stdout.strip())
        return commit, dirty
    except (OSError, subprocess.SubprocessError):
        return None, True


def _new_run_identity(project_root: Path, raw_dir: Path) -> RunIdentity:
    commit, dirty = _git_context(project_root)
    script_path = Path(__file__).resolve()
    normalizer_path = Path(ingestion.__file__).resolve()
    return RunIdentity.create(
        PIPELINE_NAME,
        parameters={
            "mode": "offline_replay",
            "archive_directory": _relative_path(raw_dir, project_root),
            "replay_script_sha256": sha256_file(script_path),
            "normalizer_script_sha256": sha256_file(normalizer_path),
            "working_tree_dirty": dirty,
        },
        git_commit=commit,
        python_version=platform.python_version(),
    )


def _parse_raw_maturity(response_content: bytes, tenor: str) -> Any:
    try:
        payload = json.loads(response_content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    rows = payload.get("TbillData") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], list):
        return None
    try:
        column = [str(value).strip() for value in rows[0][1:]].index(tenor)
    except ValueError:
        return None
    for row in rows:
        if (
            isinstance(row, list)
            and row
            and str(row[0]).strip().lower() == "maturity date"
        ):
            values = row[1:]
            return values[column] if column < len(values) else None
    return None


def _normalization_issues(
    run: RunIdentity, auction_id: str, issue_text: Iterable[str]
) -> list[PipelineIssue]:
    result = []
    for text in issue_text:
        parts = text.split(":", 4)
        code = parts[0].lower() if parts and parts[0] else "normalization_issue"
        field_name = parts[1] if len(parts) > 1 else None
        tenor = parts[3] if len(parts) > 3 else None
        raw_value = parts[4] if len(parts) > 4 else None
        result.append(
            _issue(
                run,
                code,
                IssueSeverity.ERROR,
                text,
                record_identifier=(f"{auction_id}|{tenor}" if tenor else auction_id),
                field_name=field_name,
                raw_value=raw_value,
            )
        )
    return result


def _read_csv_bytes(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(text.splitlines())
    return list(reader.fieldnames or []), [dict(row) for row in reader]


def _blank(value: Any) -> bool:
    return value is None or str(value).strip() == ""


def _numeric_equal(left: str, right: str) -> bool:
    try:
        left_value = Decimal(left)
        right_value = Decimal(right)
    except (InvalidOperation, ValueError):
        return left == right
    if not left_value.is_finite() or not right_value.is_finite():
        return left == right
    return left_value == right_value


def _record_key(row: dict[str, str]) -> tuple[str, str]:
    return (row.get("auction_number", ""), row.get("maturity_tenor", ""))


def _duplicate_keys(rows: list[dict[str, str]]) -> dict[str, int]:
    counts = Counter(_record_key(row) for row in rows)
    return {
        f"{auction}|{tenor}": count
        for (auction, tenor), count in sorted(counts.items())
        if count > 1
    }


def _date_anomaly(row: dict[str, str] | None) -> bool:
    if not row:
        return False
    auction_date = ingestion.parse_source_date(row.get("auction_date"))
    maturity_date = ingestion.parse_source_date(row.get("maturity_date"))
    return bool(auction_date and maturity_date and maturity_date < auction_date)


def compare_csv_content(
    canonical_content: bytes,
    replay_content: bytes,
) -> dict[str, Any]:
    """Compare two CSV artifacts without changing either one."""

    canonical_columns, canonical_rows = _read_csv_bytes(canonical_content)
    replay_columns, replay_rows = _read_csv_bytes(replay_content)
    canonical_duplicates = _duplicate_keys(canonical_rows)
    replay_duplicates = _duplicate_keys(replay_rows)
    canonical_by_key = {_record_key(row): row for row in canonical_rows}
    replay_by_key = {_record_key(row): row for row in replay_rows}
    canonical_keys = set(canonical_by_key)
    replay_keys = set(replay_by_key)
    shared_keys = sorted(canonical_keys & replay_keys)
    columns = [column for column in canonical_columns if column in replay_columns]
    field_differences: list[dict[str, Any]] = []
    numeric_format_differences: list[dict[str, Any]] = []
    missingness_differences: list[dict[str, Any]] = []

    for key in shared_keys:
        left = canonical_by_key[key]
        right = replay_by_key[key]
        for column in columns:
            left_value = left.get(column, "")
            right_value = right.get(column, "")
            if left_value == right_value:
                continue
            difference = {
                "auction_number": key[0],
                "maturity_tenor": key[1],
                "field": column,
                "canonical_value": left_value,
                "replay_value": right_value,
            }
            if _blank(left_value) != _blank(right_value):
                missingness_differences.append(difference)
            if column in NUMERIC_FIELDS and not _blank(left_value) and not _blank(right_value):
                if _numeric_equal(left_value, right_value):
                    numeric_format_differences.append(difference)
                    continue
            field_differences.append(difference)

    missing_counts: dict[str, dict[str, int]] = {}
    for column in sorted(set(canonical_columns) | set(replay_columns)):
        missing_counts[column] = {
            "canonical": sum(_blank(row.get(column, "")) for row in canonical_rows),
            "replay": sum(_blank(row.get(column, "")) for row in replay_rows),
        }

    canonical_1138 = canonical_by_key.get(("1138", "182 Days"))
    replay_1138 = replay_by_key.get(("1138", "182 Days"))
    columns_equal = canonical_columns == replay_columns
    row_order_equal = [
        _record_key(row) for row in canonical_rows
    ] == [_record_key(row) for row in replay_rows]
    missing_keys = sorted(canonical_keys - replay_keys)
    extra_keys = sorted(replay_keys - canonical_keys)
    equivalent = bool(
        len(canonical_rows) == len(replay_rows)
        and columns_equal
        and not missing_keys
        and not extra_keys
        and not canonical_duplicates
        and not replay_duplicates
        and not field_differences
        and row_order_equal
    )

    return {
        "canonical_row_count": len(canonical_rows),
        "replay_row_count": len(replay_rows),
        "row_count_equal": len(canonical_rows) == len(replay_rows),
        "canonical_columns": canonical_columns,
        "replay_columns": replay_columns,
        "columns_equal": columns_equal,
        "canonical_duplicate_keys": canonical_duplicates,
        "replay_duplicate_keys": replay_duplicates,
        "missing_composite_keys": [list(key) for key in missing_keys],
        "extra_composite_keys": [list(key) for key in extra_keys],
        "composite_key_sets_equal": not missing_keys and not extra_keys,
        "row_order_equal": row_order_equal,
        "missing_counts_by_field": missing_counts,
        "missingness_differences": missingness_differences,
        "date_field_differences": [
            item for item in field_differences if item["field"] in DATE_FIELDS
        ],
        "numeric_field_differences": [
            item for item in field_differences if item["field"] in NUMERIC_FIELDS
        ],
        "numeric_format_only_differences": numeric_format_differences,
        "field_differences": field_differences,
        "auction_1138_182_days": {
            "canonical_auction_date": (
                canonical_1138.get("auction_date") if canonical_1138 else None
            ),
            "canonical_maturity_date": (
                canonical_1138.get("maturity_date") if canonical_1138 else None
            ),
            "replay_auction_date": replay_1138.get("auction_date") if replay_1138 else None,
            "replay_maturity_date": replay_1138.get("maturity_date") if replay_1138 else None,
            "canonical_anomaly_flagged": _date_anomaly(canonical_1138),
            "replay_anomaly_flagged": _date_anomaly(replay_1138),
            "anomaly_preserved": bool(
                canonical_1138
                and replay_1138
                and _date_anomaly(canonical_1138)
                and _date_anomaly(replay_1138)
                and canonical_1138.get("maturity_date")
                == replay_1138.get("maturity_date")
            ),
        },
        "equivalent": equivalent,
    }


def _write_new_file(path: Path, content: bytes) -> None:
    with path.open("xb") as file:
        file.write(content)


def _csv_bytes(records: list[dict[str, Any]]) -> bytes:
    frame = pd.DataFrame(records)
    if frame.empty:
        frame = pd.DataFrame(columns=OUTPUT_COLUMNS)
    else:
        frame = frame.reindex(columns=OUTPUT_COLUMNS)
    return frame.to_csv(index=False, lineterminator="\n").encode("utf-8")


def _json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        + "\n"
    ).encode("utf-8")


def _quality_report(
    run: RunIdentity,
    index_hash: str,
    response_count: int,
    normalized: pd.DataFrame,
    validation: dict[str, Any],
    comparison: dict[str, Any],
    issue_counts: dict[str, int],
    qa_status: QAStatus,
) -> bytes:
    missing_counts = validation.get("missing_counts", {})
    lines = [
        "# Treasury Bill Offline Replay Quality Report",
        "",
        f"- Run ID: `{run.run_id}`",
        f"- Pipeline: `{run.pipeline}`",
        f"- Replay started (UTC): `{run.started_at_utc.isoformat()}`",
        f"- Replay completed (UTC): `{run.completed_at_utc.isoformat() if run.completed_at_utc else 'pending'}`",
        f"- Archived index SHA-256: `{index_hash}`",
        f"- Archived auction responses loaded: {response_count}",
        f"- Replay rows: {len(normalized)}",
        f"- QA status: **{qa_status.value}**",
        "",
        "## Data quality checks",
        f"- Duplicate auction/tenor keys: {validation.get('duplicate_auction_tenor_keys', 0)}",
        f"- Invalid normalized auction dates: {validation.get('invalid_auction_dates', 0)}",
        f"- Invalid normalized maturity dates: {validation.get('invalid_maturity_dates', 0)}",
        f"- Maturity dates earlier than auction dates: {validation.get('maturity_before_auction', 0)}",
        "",
        "## Missing normalized values",
    ]
    lines.extend(f"- {field}: {count}" for field, count in missing_counts.items())
    lines.extend(["", "## Issue counts"])
    if issue_counts:
        lines.extend(f"- `{code}`: {count}" for code, count in sorted(issue_counts.items()))
    else:
        lines.append("- None")
    anomaly = comparison["auction_1138_182_days"]
    lines.extend(
        [
            "",
            "## Canonical dataset comparison",
            f"- Row counts equal: {comparison['row_count_equal']}",
            f"- Composite key sets equal: {comparison['composite_key_sets_equal']}",
            f"- Field-level differences: {len(comparison['field_differences'])}",
            f"- Full output equivalent: {comparison['equivalent']}",
            "",
            "## Auction 1138, 182 Days",
            f"- Canonical maturity date: {anomaly['canonical_maturity_date']}",
            f"- Replay maturity date: {anomaly['replay_maturity_date']}",
            f"- Earlier-than-auction anomaly preserved: {anomaly['anomaly_preserved']}",
            "- The archived source value is retained without correction.",
            "",
            "## Historical acquisition limitations",
            "- This replay used the archived index and archived detail-response bytes only.",
            "- The historical index metadata does not record request method/parameters or a run ID.",
            "- Detail metadata does not link each response to the index hash used in its original run.",
            "- The replay records those archived hashes now; it cannot restore missing historical run context.",
        ]
    )
    return ("\n".join(lines) + "\n").encode("utf-8")


def replay_archive(
    *,
    raw_dir: Path = DEFAULT_RAW_DIR,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    canonical_csv: Path | None = DEFAULT_CANONICAL_CSV,
    project_root: Path = PROJECT_ROOT,
    artifact_root: Path | None = None,
    run_identity: RunIdentity | None = None,
) -> ReplayResult:
    """Replay archived auction responses and publish a new immutable run."""

    raw_dir = Path(raw_dir)
    output_root = Path(output_root)
    canonical_csv = Path(canonical_csv) if canonical_csv is not None else None
    project_root = Path(project_root)
    artifact_root = Path(artifact_root) if artifact_root is not None else project_root
    run = run_identity or _new_run_identity(project_root, raw_dir)
    if run.pipeline != PIPELINE_NAME:
        raise ArchiveReplayError(f"run pipeline must be {PIPELINE_NAME}")

    index_path = raw_dir / INDEX_FILE
    if not index_path.is_file():
        raise ArchiveReplayError(f"Archived auction index is missing: {index_path}")
    index_content = index_path.read_bytes()
    index_hash = ingestion.sha256_bytes(index_content)
    index_metadata_path = raw_dir / INDEX_METADATA_FILE
    index_metadata, index_metadata_problem = _read_metadata(index_metadata_path)
    issues: list[PipelineIssue] = []
    metadata_hashes = _metadata_hash_map(raw_dir, artifact_root)
    run = replace(
        run,
        parameters={
            **dict(run.parameters),
            "source_metadata_sha256": metadata_hashes,
            "archived_index_sha256": index_hash,
        },
    )
    if index_metadata_problem:
        issues.append(
            _issue(
                run,
                index_metadata_problem,
                IssueSeverity.ERROR,
                "Archived index metadata is unavailable or invalid; index bytes remain archived.",
                record_identifier="auction_index",
                field_name="metadata",
            )
        )
    expected_index_hash = index_metadata.get("response_sha256")
    if expected_index_hash and str(expected_index_hash).lower() != index_hash:
        issues.append(
            _issue(
                run,
                "source_hash_mismatch",
                IssueSeverity.ERROR,
                "Archived index hash does not match its metadata sidecar.",
                record_identifier="auction_index",
                field_name="response_sha256",
                raw_value=expected_index_hash,
                normalized_value=index_hash,
            )
        )
    elif not expected_index_hash:
        issues.append(
            _issue(
                run,
                "missing_source_hash",
                IssueSeverity.ERROR,
                "Archived index metadata does not contain a response SHA-256.",
                record_identifier="auction_index",
                field_name="response_sha256",
                normalized_value=index_hash,
            )
        )

    index_url = index_metadata.get("source_url") or ingestion.INDEX_URL
    index_timestamp = _parse_timestamp(index_metadata.get("retrieval_timestamp_utc"))
    if index_timestamp is None:
        index_timestamp = run.started_at_utc
        issues.append(
            _issue(
                run,
                "missing_acquisition_timestamp",
                IssueSeverity.ERROR,
                "Index acquisition timestamp is absent or invalid; replay time is used only for this run record.",
                record_identifier="auction_index",
                field_name="retrieval_timestamp_utc",
            )
        )
    try:
        index_text = index_content.decode("utf-8", errors="replace")
        discovered = ingestion.parse_auction_index(index_text)
    except Exception as exc:
        raise ArchiveReplayError(f"Could not parse archived auction index: {exc}") from exc
    if not discovered:
        raise ArchiveReplayError("Archived auction index contains no auction identifiers")

    source_artifacts: list[SourceArtifact] = [
        SourceArtifact(
            source_url=str(index_url),
            retrieval_timestamp_utc=index_timestamp,
            http_status=index_metadata.get("http_status", 200),
            response_sha256=index_hash,
            artifact_path=_relative_path(index_path, artifact_root),
            acquisition_status=AcquisitionStatus.REUSED,
            request_method=index_metadata.get("request_method"),
            request_parameters=index_metadata.get("request_parameters") or {},
        )
    ]
    normalized_records: list[dict[str, Any]] = []
    response_count = 0

    for auction_id, auction_date in discovered.items():
        response_path = raw_dir / f"auction_{auction_id}.json"
        metadata_path = raw_dir / f"auction_{auction_id}.metadata.json"
        if not response_path.is_file():
            source_artifacts.append(
                SourceArtifact(
                    source_url=ingestion.DETAIL_URL,
                    retrieval_timestamp_utc=run.started_at_utc,
                    http_status=None,
                    response_sha256=None,
                    artifact_path=None,
                    acquisition_status=AcquisitionStatus.FAILED,
                    request_method="POST",
                    request_parameters={"au_no": auction_id},
                )
            )
            issues.append(
                _issue(
                    run,
                    "missing_source_response",
                    IssueSeverity.ERROR,
                    "Auction ID is present in the archived index but its response JSON is missing.",
                    record_identifier=auction_id,
                    field_name="response",
                )
            )
            continue

        content = response_path.read_bytes()
        response_hash = ingestion.sha256_bytes(content)
        metadata, metadata_problem = _read_metadata(metadata_path)
        if metadata_problem:
            issues.append(
                _issue(
                    run,
                    metadata_problem,
                    IssueSeverity.ERROR,
                    f"Auction {auction_id} response metadata is unavailable or invalid.",
                    record_identifier=auction_id,
                    field_name="metadata",
                )
            )
        if metadata and str(metadata.get("auction_id", "")) != auction_id:
            issues.append(
                _issue(
                    run,
                    "auction_id_metadata_mismatch",
                    IssueSeverity.ERROR,
                    "Response metadata auction ID does not match the index ID.",
                    record_identifier=auction_id,
                    field_name="auction_id",
                    raw_value=metadata.get("auction_id"),
                    normalized_value=auction_id,
                )
            )
        expected_hash = metadata.get("response_sha256")
        if expected_hash and str(expected_hash).lower() != response_hash:
            issues.append(
                _issue(
                    run,
                    "source_hash_mismatch",
                    IssueSeverity.ERROR,
                    "Auction response hash does not match its metadata sidecar.",
                    record_identifier=auction_id,
                    field_name="response_sha256",
                    raw_value=expected_hash,
                    normalized_value=response_hash,
                )
            )
        elif not expected_hash:
            issues.append(
                _issue(
                    run,
                    "missing_source_hash",
                    IssueSeverity.ERROR,
                    "Auction response metadata does not contain a response SHA-256.",
                    record_identifier=auction_id,
                    field_name="response_sha256",
                    normalized_value=response_hash,
                )
            )
        retrieval_timestamp = _parse_timestamp(
            metadata.get("retrieval_timestamp_utc")
        )
        if retrieval_timestamp is None:
            retrieval_timestamp = run.started_at_utc
            issues.append(
                _issue(
                    run,
                    "missing_acquisition_timestamp",
                    IssueSeverity.ERROR,
                    "Archived acquisition timestamp is absent or invalid; replay time is used only for this run record.",
                    record_identifier=auction_id,
                    field_name="retrieval_timestamp_utc",
                )
            )
        response_url = metadata.get("source_url") or ingestion.DETAIL_URL
        request_body = metadata.get("request_body")
        request_parameters = request_body if isinstance(request_body, dict) else {}
        source_artifacts.append(
            SourceArtifact(
                source_url=str(response_url),
                retrieval_timestamp_utc=retrieval_timestamp,
                http_status=metadata.get("http_status", 200),
                response_sha256=response_hash,
                artifact_path=_relative_path(response_path, artifact_root),
                acquisition_status=AcquisitionStatus.REUSED,
                request_method=metadata.get("request_method"),
                request_parameters=request_parameters,
            )
        )
        response_count += 1

        if metadata.get("malformed_json") or metadata.get("http_error"):
            issues.append(
                _issue(
                    run,
                    "archived_response_marked_failed",
                    IssueSeverity.ERROR,
                    "Metadata marks the archived response as malformed or an HTTP error.",
                    record_identifier=auction_id,
                    field_name="response_status",
                )
            )
        status = metadata.get("http_status")
        if status is not None and status != 200:
            issues.append(
                _issue(
                    run,
                    "source_http_status_error",
                    IssueSeverity.ERROR,
                    "Archived auction response did not have HTTP status 200.",
                    record_identifier=auction_id,
                    field_name="http_status",
                    raw_value=status,
                )
            )
        try:
            payload = json.loads(content.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("response JSON root is not an object")
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            issues.append(
                _issue(
                    run,
                    "malformed_source_json",
                    IssueSeverity.ERROR,
                    f"Archived auction response cannot be parsed as JSON: {type(exc).__name__}.",
                    record_identifier=auction_id,
                    field_name="response_json",
                )
            )
            continue

        normalizer_metadata = dict(metadata)
        normalizer_metadata["response_sha256"] = response_hash
        normalizer_metadata["response_file"] = metadata.get(
            "response_file", str(response_path.resolve())
        )
        try:
            records, normalization_problems = ingestion.normalize_response(
                auction_id,
                auction_date,
                content,
                normalizer_metadata,
            )
        except Exception as exc:
            issues.append(
                _issue(
                    run,
                    "normalization_failure",
                    IssueSeverity.ERROR,
                    f"Existing normalizer raised {type(exc).__name__} for this response.",
                    record_identifier=auction_id,
                    field_name="normalization",
                )
            )
            continue
        normalized_records.extend(records)
        issues.extend(_normalization_issues(run, auction_id, normalization_problems))

        parsed_auction_date = ingestion.parse_source_date(auction_date)
        if parsed_auction_date is None:
            issues.append(
                _issue(
                    run,
                    "invalid_auction_date",
                    IssueSeverity.ERROR,
                    "The archived index auction date is blank or not in a supported date format.",
                    record_identifier=auction_id,
                    field_name="auction_date",
                    raw_value=auction_date,
                )
            )
        for record in records:
            parsed_maturity = ingestion.parse_source_date(record.get("maturity_date"))
            if (
                parsed_auction_date is not None
                and parsed_maturity is not None
                and parsed_maturity < parsed_auction_date
            ):
                raw_maturity = _parse_raw_maturity(
                    content, str(record.get("maturity_tenor", ""))
                )
                issues.append(
                    _issue(
                        run,
                        "maturity_before_auction",
                        IssueSeverity.WARNING,
                        "Maturity date precedes auction date; archived source value is retained.",
                        record_identifier=(
                            f"{auction_id}|{record.get('maturity_tenor', '')}"
                        ),
                        field_name="maturity_date",
                        raw_value=raw_maturity,
                        normalized_value=record.get("maturity_date"),
                    )
                )

    normalized = pd.DataFrame(normalized_records).reindex(columns=OUTPUT_COLUMNS)
    validation = ingestion.validate_normalized(normalized)
    if validation["duplicate_auction_tenor_keys"]:
        issues.append(
            _issue(
                run,
                "duplicate_auction_tenor_key",
                IssueSeverity.ERROR,
                "Replay output contains duplicate auction/tenor composite keys.",
                field_name="auction_number,maturity_tenor",
                normalized_value=validation["duplicate_auction_tenor_keys"],
            )
        )
    if validation["invalid_auction_dates"] or validation["invalid_maturity_dates"]:
        issues.append(
            _issue(
                run,
                "invalid_normalized_date",
                IssueSeverity.ERROR,
                "One or more normalized date fields are invalid.",
                normalized_value={
                    "auction_dates": validation["invalid_auction_dates"],
                    "maturity_dates": validation["invalid_maturity_dates"],
                },
            )
        )

    replay_csv = _csv_bytes(normalized_records)
    if canonical_csv is not None and canonical_csv.is_file():
        canonical_content = canonical_csv.read_bytes()
        comparison = compare_csv_content(canonical_content, replay_csv)
    else:
        comparison = {
            "status": "canonical_missing",
            "canonical_path": str(canonical_csv) if canonical_csv else None,
            "canonical_row_count": None,
            "replay_row_count": len(normalized_records),
            "row_count_equal": False,
            "canonical_columns": [],
            "replay_columns": list(normalized.columns),
            "columns_equal": False,
            "canonical_duplicate_keys": {},
            "replay_duplicate_keys": _duplicate_keys(
                _read_csv_bytes(replay_csv)[1]
            ),
            "missing_composite_keys": [],
            "extra_composite_keys": [],
            "composite_key_sets_equal": False,
            "row_order_equal": False,
            "missing_counts_by_field": {},
            "missingness_differences": [],
            "date_field_differences": [],
            "numeric_field_differences": [],
            "numeric_format_only_differences": [],
            "equivalent": False,
            "field_differences": [],
            "auction_1138_182_days": {
                "canonical_auction_date": None,
                "canonical_maturity_date": None,
                "replay_auction_date": None,
                "replay_maturity_date": None,
                "canonical_anomaly_flagged": False,
                "replay_anomaly_flagged": False,
                "anomaly_preserved": False,
            },
        }
        issues.append(
            _issue(
                run,
                "canonical_dataset_missing",
                IssueSeverity.ERROR,
                "Canonical CSV is unavailable; reconstruction comparison could not be completed.",
                field_name="canonical_csv",
            )
        )

    if not comparison.get("equivalent", False) and comparison.get("status") != "canonical_missing":
        difference_count = (
            len(comparison.get("field_differences", []))
            + len(comparison.get("missing_composite_keys", []))
            + len(comparison.get("extra_composite_keys", []))
            + abs(
                comparison.get("canonical_row_count", 0)
                - comparison.get("replay_row_count", 0)
            )
        )
        issues.append(
            _issue(
                run,
                "canonical_reconstruction_difference",
                IssueSeverity.ERROR,
                "Offline replay differs from the canonical dataset; details are in comparison.json.",
                field_name="dataset",
                normalized_value=difference_count,
            )
        )

    auction_1138_comparison = comparison.get("auction_1138_182_days", {})
    if (
        canonical_csv is not None
        and canonical_csv.is_file()
        and (
            auction_1138_comparison.get("canonical_maturity_date") is not None
            or auction_1138_comparison.get("replay_maturity_date") is not None
        )
        and not auction_1138_comparison.get("anomaly_preserved", False)
    ):
        issues.append(
            _issue(
                run,
                "auction_1138_anomaly_not_preserved",
                IssueSeverity.ERROR,
                "Auction 1138 182-day maturity anomaly did not match the canonical record.",
                record_identifier="1138|182 Days",
                field_name="maturity_date",
            )
        )

    if any(issue.severity in {IssueSeverity.ERROR, IssueSeverity.CRITICAL} for issue in issues):
        qa_status = QAStatus.FAIL
    elif issues:
        qa_status = QAStatus.PASS_WITH_WARNINGS
    else:
        qa_status = QAStatus.PASS

    completed_run = (
        run if run.completed_at_utc is not None else run.complete(utc_now())
    )
    issues = [
        PipelineIssue(
            issue_code=issue.issue_code,
            severity=issue.severity,
            pipeline=issue.pipeline,
            run_id=completed_run.run_id,
            record_identifier=issue.record_identifier,
            field_name=issue.field_name,
            raw_value=issue.raw_value,
            normalized_value=issue.normalized_value,
            explanation=issue.explanation,
        )
        for issue in issues
    ]
    issue_counts = dict(Counter(issue.issue_code for issue in issues))
    comparison["run_id"] = completed_run.run_id
    comparison_bytes = _json_bytes(comparison)
    issues_bytes = _json_bytes([issue.to_dict() for issue in issues])
    quality_bytes = _quality_report(
        completed_run,
        index_hash,
        response_count,
        normalized,
        validation,
        comparison,
        issue_counts,
        qa_status,
    )

    output_root.mkdir(parents=True, exist_ok=True)
    output_dir = output_root / completed_run.run_id
    output_dir.mkdir(parents=False, exist_ok=False)
    dataset_path = output_dir / "auctions.csv"
    issues_path = output_dir / "issues.json"
    quality_path = output_dir / "quality_report.md"
    comparison_path = output_dir / "comparison.json"
    manifest_path = output_dir / "manifest.json"
    output_payloads = {
        dataset_path: replay_csv,
        issues_path: issues_bytes,
        quality_path: quality_bytes,
        comparison_path: comparison_bytes,
    }
    output_references = []
    for path, content in output_payloads.items():
        output_references.append(
            OutputArtifact(
                name=path.stem,
                artifact_path=_relative_path(path, artifact_root),
                sha256=hashlib.sha256(content).hexdigest(),
                row_count=(
                    len(normalized_records)
                    if path == dataset_path
                    else len(issues)
                    if path == issues_path
                    else None
                ),
            )
        )
    manifest = PipelineManifest(
        schema_version="1.0.0",
        run_identity=completed_run,
        input_artifacts=tuple(source_artifacts),
        output_artifacts=tuple(output_references),
        qa_status=qa_status,
        issue_counts=issue_counts,
    )
    manifest_bytes = manifest.to_json().encode("utf-8") + b"\n"
    for path, content in output_payloads.items():
        _write_new_file(path, content)
    _write_new_file(manifest_path, manifest_bytes)

    return ReplayResult(
        run_identity=completed_run,
        output_dir=output_dir,
        dataset_path=dataset_path,
        issues_path=issues_path,
        quality_report_path=quality_path,
        comparison_path=comparison_path,
        manifest_path=manifest_path,
        qa_status=qa_status,
        comparison=comparison,
        validation=validation,
        issues=tuple(issues),
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Replay archived BoT Treasury Bill responses without network access."
    )
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--canonical-csv", type=Path, default=DEFAULT_CANONICAL_CSV)
    parser.add_argument("--project-root", type=Path, default=PROJECT_ROOT)
    args = parser.parse_args()
    result = replay_archive(
        raw_dir=args.raw_dir,
        output_root=args.output_root,
        canonical_csv=args.canonical_csv,
        project_root=args.project_root,
        artifact_root=args.project_root,
    )
    print(f"Run ID: {result.run_identity.run_id}")
    print(f"QA status: {result.qa_status.value} ({len(result.issues)} issues)")
    print(f"Dataset: {result.dataset_path}")
    print(f"Quality report: {result.quality_report_path}")
    print(f"Comparison: {result.comparison_path}")
    print(f"Manifest: {result.manifest_path}")


if __name__ == "__main__":
    main()
