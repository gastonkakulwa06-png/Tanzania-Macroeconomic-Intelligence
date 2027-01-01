import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
FIXTURE_DIR = PROJECT_ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SRC_DIR))
import replay_bot_treasury_bills as replay
import ingest_bot_treasury_bills as ingestion
from bot_pipeline_schemas import RunIdentity


def sha256(content):
    return hashlib.sha256(content).hexdigest()


def make_archive(root, auction_ids=("1212", "860"), missing_ids=(), malformed_ids=()):
    raw_dir = root / "data" / "raw" / "bot" / "treasury_bills"
    raw_dir.mkdir(parents=True)
    rows = []
    for auction_id in auction_ids:
        date = {"1212": "01-JAN-2030", "860": "01-JAN-2030", "1138": "01-JAN-2030"}[auction_id]
        rows.append(
            f'<tr><td><button id="showSummaryDetails" value="{auction_id}"></button></td>'
            f"<td>{date}</td></tr>"
        )
    index_content = (
        '<table><tbody>' + "".join(rows) + "</tbody></table>"
    ).encode("utf-8")
    index_path = raw_dir / "auction_index.html"
    index_path.write_bytes(index_content)
    index_meta = {
        "source_url": ingestion.INDEX_URL,
        "retrieval_timestamp_utc": "2026-12-27T11:00:00+00:00",
        "http_status": 200,
        "response_sha256": sha256(index_content),
        "response_file": str(index_path),
        "request_method": "GET",
    }
    (raw_dir / "auction_index.metadata.json").write_text(
        json.dumps(index_meta, indent=2), encoding="utf-8"
    )

    fixture_names = {
        "1212": "treasury_bill_1212.json",
        "860": "treasury_bill_860.json",
        "1138": "treasury_bill_1138.json",
    }
    discovered = ingestion.parse_auction_index(index_content.decode("utf-8"))
    records = []
    for auction_id in auction_ids:
        if auction_id in missing_ids:
            continue
        if auction_id in malformed_ids:
            content = b'{ "TbillData": [ not valid JSON'
        else:
            content = (FIXTURE_DIR / fixture_names[auction_id]).read_bytes()
        response_path = raw_dir / f"auction_{auction_id}.json"
        response_path.write_bytes(content)
        metadata = {
            "auction_id": auction_id,
            "source_url": ingestion.DETAIL_URL,
            "request_method": "POST",
            "request_body": {"au_no": auction_id},
            "retrieval_timestamp_utc": "2026-12-27T11:02:00+00:00",
            "http_status": 200,
            "response_sha256": sha256(content),
            "response_file": str(response_path),
            "reuse_existing_raw": False,
            "malformed_json": auction_id in malformed_ids,
        }
        metadata_path = raw_dir / f"auction_{auction_id}.metadata.json"
        metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        if auction_id not in malformed_ids:
            normalized, _ = ingestion.normalize_response(
                auction_id,
                discovered[auction_id],
                content,
                metadata,
            )
            records.extend(normalized)

    canonical = root / "data" / "processed" / "bot_treasury_bill_auctions.csv"
    canonical.parent.mkdir(parents=True)
    frame = pd.DataFrame(records)
    if frame.empty:
        frame = pd.DataFrame(columns=replay.OUTPUT_COLUMNS)
    else:
        frame = frame.reindex(columns=replay.OUTPUT_COLUMNS)
    frame.to_csv(canonical, index=False, lineterminator="\n")
    return raw_dir, canonical


def run_in_temp(root, raw_dir, canonical, *, run_identity=None):
    return replay.replay_archive(
        raw_dir=raw_dir,
        output_root=root / "data" / "processed" / "bot" / "treasury_bills" / "runs",
        canonical_csv=canonical,
        project_root=root,
        artifact_root=root,
        run_identity=run_identity,
    )


class TreasuryBillOfflineReplayTests(unittest.TestCase):
    def test_offline_replay_matches_canonical_without_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw_dir, canonical = make_archive(root)
            with (
                patch.object(ingestion, "fetch_index", side_effect=AssertionError("network access")),
                patch.object(ingestion, "retrieve_auction", side_effect=AssertionError("network access")),
            ):
                result = run_in_temp(root, raw_dir, canonical)
            self.assertEqual(result.qa_status, replay.QAStatus.PASS)
            self.assertTrue(result.comparison["equivalent"])
            self.assertEqual(result.comparison["canonical_row_count"], 7)
            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(len(manifest["input_artifacts"]), 3)
            self.assertEqual(len(manifest["output_artifacts"]), 4)
            self.assertEqual(manifest["qa_status"], "pass")

    def test_missing_source_response_is_reported_and_not_fabricated(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw_dir, canonical = make_archive(root, missing_ids=("860",))
            result = run_in_temp(root, raw_dir, canonical)
            self.assertIn("missing_source_response", {issue.issue_code for issue in result.issues})
            failed_inputs = [
                artifact
                for artifact in json.loads(result.manifest_path.read_text(encoding="utf-8"))["input_artifacts"]
                if artifact["acquisition_status"] == "failed"
            ]
            self.assertEqual(len(failed_inputs), 1)
            self.assertIsNone(failed_inputs[0]["artifact_path"])
            self.assertEqual(result.qa_status, replay.QAStatus.FAIL)

    def test_malformed_json_is_reported_without_aborting_other_records(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw_dir, canonical = make_archive(root, malformed_ids=("1212",))
            result = run_in_temp(root, raw_dir, canonical)
            codes = {issue.issue_code for issue in result.issues}
            self.assertIn("malformed_source_json", codes)
            self.assertEqual(result.comparison["replay_row_count"], 3)
            self.assertEqual(result.qa_status, replay.QAStatus.FAIL)

    def test_index_without_auction_ids_fails_explicitly(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw_dir = root / "data" / "raw" / "bot" / "treasury_bills"
            raw_dir.mkdir(parents=True)
            content = b"<html><body>No auction rows</body></html>"
            (raw_dir / "auction_index.html").write_bytes(content)
            (raw_dir / "auction_index.metadata.json").write_text(
                json.dumps(
                    {
                        "source_url": ingestion.INDEX_URL,
                        "retrieval_timestamp_utc": "2026-12-27T11:00:00+00:00",
                        "http_status": 200,
                        "response_sha256": sha256(content),
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(replay.ArchiveReplayError):
                run_in_temp(root, raw_dir, root / "canonical.csv")

    def test_replay_is_deterministic_for_dataset_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw_dir, canonical = make_archive(root)
            first = run_in_temp(root, raw_dir, canonical)
            second = run_in_temp(root, raw_dir, canonical)
            self.assertNotEqual(first.run_identity.run_id, second.run_identity.run_id)
            self.assertEqual(
                first.dataset_path.read_bytes(), second.dataset_path.read_bytes()
            )

    def test_response_hash_mismatch_is_flagged(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw_dir, canonical = make_archive(root)
            metadata_path = raw_dir / "auction_1212.metadata.json"
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["response_sha256"] = "0" * 64
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            result = run_in_temp(root, raw_dir, canonical)
            mismatch = [issue for issue in result.issues if issue.issue_code == "source_hash_mismatch"]
            self.assertEqual(len(mismatch), 1)
            self.assertEqual(result.qa_status, replay.QAStatus.FAIL)

    def test_existing_run_directory_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw_dir, canonical = make_archive(root)
            identity = RunIdentity.create(
                "bot_treasury_bills",
                started_at_utc=datetime(2026, 12, 31, tzinfo=timezone.utc),
            )
            first = run_in_temp(root, raw_dir, canonical, run_identity=identity)
            before = first.dataset_path.read_bytes()
            with self.assertRaises(FileExistsError):
                run_in_temp(root, raw_dir, canonical, run_identity=identity)
            self.assertEqual(first.dataset_path.read_bytes(), before)

    def test_auction_1138_maturity_anomaly_is_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw_dir, canonical = make_archive(root, auction_ids=("1138",))
            result = run_in_temp(root, raw_dir, canonical)
            anomaly = result.comparison["auction_1138_182_days"]
            self.assertEqual(anomaly["replay_maturity_date"], "2029-12-31")
            self.assertTrue(anomaly["anomaly_preserved"])
            issue = next(
                item for item in result.issues if item.issue_code == "maturity_before_auction"
            )
            self.assertEqual(issue.raw_value, "12/31/2023")
            self.assertEqual(issue.normalized_value, "2029-12-31")


if __name__ == "__main__":
    unittest.main()
