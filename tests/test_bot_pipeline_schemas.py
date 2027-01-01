import importlib.util
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = PROJECT_ROOT / "src" / "bot_pipeline_schemas.py"

spec = importlib.util.spec_from_file_location("bot_pipeline_schemas", MODULE_PATH)
schemas = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = schemas
spec.loader.exec_module(schemas)


START = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
HASH = "a" * 64
SOURCE_URL = "https://www.bot.go.tz/Tbills"


def make_run(**kwargs):
    return schemas.RunIdentity.create(
        "bot_treasury_bills",
        parameters={"limit": 352},
        git_commit="706e8d076161dbc73f1b6057408339466f994a81",
        python_version="3.13.12",
        started_at_utc=START,
        **kwargs,
    )


def make_source(**kwargs):
    values = {
        "source_url": SOURCE_URL,
        "retrieval_timestamp_utc": START,
        "http_status": 200,
        "response_sha256": HASH,
        "artifact_path": "data/raw/bot/treasury_bills/index.html",
        "acquisition_status": schemas.AcquisitionStatus.RETRIEVED,
        "request_method": "GET",
        "request_parameters": {},
    }
    values.update(kwargs)
    return schemas.SourceArtifact(**values)


class RunIdentityTests(unittest.TestCase):
    def test_create_generates_unique_uuid_and_utc_start(self):
        first = make_run()
        second = make_run()
        self.assertNotEqual(first.run_id, second.run_id)
        self.assertEqual(first.started_at_utc, START)
        self.assertIsNone(first.completed_at_utc)

    def test_complete_returns_completed_copy(self):
        run = make_run().complete(START + timedelta(seconds=5))
        self.assertEqual(run.completed_at_utc, START + timedelta(seconds=5))

    def test_rejects_non_utc_or_naive_timestamps(self):
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.RunIdentity.create(
                "bot_treasury_bills",
                started_at_utc=datetime(2026, 12, 31, 12, 0),
            )
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.RunIdentity.create(
                "bot_treasury_bills",
                started_at_utc=START.astimezone(timezone(timedelta(hours=3))),
            )

    def test_rejects_completion_before_start(self):
        with self.assertRaises(schemas.SchemaValidationError):
            make_run().complete(START - timedelta(seconds=1))

    def test_rejects_invalid_pipeline_or_commit(self):
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.RunIdentity.create("Treasury Bills", started_at_utc=START)
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.RunIdentity.create(
                "bot_ifem", git_commit="not-a-hash", started_at_utc=START
            )

    def test_rejects_secret_parameter_keys_and_values(self):
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.RunIdentity.create(
                "bot_ifem", parameters={"api_key": "placeholder"}, started_at_utc=START
            )
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.RunIdentity.create(
                "bot_ifem",
                parameters={"note": "Bearer abcdefghijklmnopqrstuvwxyz123456"},
                started_at_utc=START,
            )

    def test_parameter_snapshot_cannot_be_mutated_after_validation(self):
        run = schemas.RunIdentity.create(
            "bot_ifem",
            parameters={"options": {"tenors": [7, 30]}},
            started_at_utc=START,
        )
        with self.assertRaises(TypeError):
            run.parameters["api_key"] = "not-allowed"
        with self.assertRaises(TypeError):
            run.parameters["options"]["unexpected"] = True
        self.assertEqual(run.to_dict()["parameters"]["options"]["tenors"], [7, 30])
        completed = run.complete(START + timedelta(seconds=1))
        self.assertEqual(completed.parameters["options"]["tenors"], (7, 30))


class SourceArtifactTests(unittest.TestCase):
    def test_accepts_retrieved_source_and_serializes_utc(self):
        artifact = make_source()
        result = artifact.to_dict()
        self.assertEqual(result["acquisition_status"], "retrieved")
        self.assertEqual(result["retrieval_timestamp_utc"], "2026-12-31T12:00:00Z")
        self.assertEqual(result["response_sha256"], HASH)

    def test_accepts_reused_artifact(self):
        artifact = make_source(acquisition_status="reused")
        self.assertEqual(artifact.acquisition_status, schemas.AcquisitionStatus.REUSED)

    def test_failed_acquisition_can_have_no_response_artifact(self):
        artifact = make_source(
            acquisition_status="failed",
            http_status=None,
            response_sha256=None,
            artifact_path=None,
        )
        self.assertEqual(artifact.acquisition_status, schemas.AcquisitionStatus.FAILED)

    def test_failed_http_response_can_preserve_error_body(self):
        artifact = make_source(
            acquisition_status="failed",
            http_status=503,
            artifact_path="data/raw/bot/ifem/error-response.html",
        )
        self.assertEqual(artifact.http_status, 503)

    def test_rejects_inconsistent_status_hash_or_path(self):
        with self.assertRaises(schemas.SchemaValidationError):
            make_source(acquisition_status="retrieved", http_status=503)
        with self.assertRaises(schemas.SchemaValidationError):
            make_source(artifact_path=None)
        with self.assertRaises(schemas.SchemaValidationError):
            make_source(response_sha256="bad-hash")

    def test_rejects_absolute_or_traversing_paths(self):
        for path in ("C:/private/file.json", "/tmp/file.json", "data/../secret.json", "data\\file.json"):
            with self.subTest(path=path):
                with self.assertRaises(schemas.SchemaValidationError):
                    make_source(artifact_path=path)

    def test_rejects_credentials_in_source_url_or_request_parameters(self):
        with self.assertRaises(schemas.SchemaValidationError):
            make_source(source_url="https://user:password@www.bot.go.tz/TBills")
        with self.assertRaises(schemas.SchemaValidationError):
            make_source(source_url="https://www.bot.go.tz/TBills?access_token=abc")
        with self.assertRaises(schemas.SchemaValidationError):
            make_source(request_parameters={"client_secret": "not-to-store"})


class IssueTests(unittest.TestCase):
    def test_issue_preserves_raw_and_normalized_json_values(self):
        run = make_run()
        issue = schemas.PipelineIssue(
            issue_code="maturity_before_auction",
            severity="warning",
            pipeline=run.pipeline,
            run_id=run.run_id,
            record_identifier="1138|182 Days",
            field_name="maturity_date",
            raw_value="3/28/2023",
            normalized_value="2023-03-28",
            explanation="Maturity date precedes auction date.",
        )
        self.assertEqual(issue.to_dict()["raw_value"], "3/28/2023")
        self.assertEqual(issue.to_dict()["normalized_value"], "2023-03-28")
        self.assertEqual(issue.to_dict()["severity"], "warning")

    def test_rejects_invalid_issue_code_severity_and_non_json_values(self):
        run = make_run()
        values = {
            "issue_code": "Bad Code",
            "severity": "warning",
            "pipeline": run.pipeline,
            "run_id": run.run_id,
            "record_identifier": None,
            "field_name": None,
            "raw_value": None,
            "normalized_value": None,
            "explanation": "Example issue",
        }
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.PipelineIssue(**values)
        values["issue_code"] = "bad_code"
        values["severity"] = "urgent"
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.PipelineIssue(**values)
        values["severity"] = "error"
        values["raw_value"] = float("nan")
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.PipelineIssue(**values)


class ManifestTests(unittest.TestCase):
    def make_manifest(self):
        run = make_run().complete(START + timedelta(seconds=10))
        return schemas.PipelineManifest(
            run_identity=run,
            input_artifacts=(make_source(),),
            output_artifacts=(
                schemas.OutputArtifact(
                    name="auctions",
                    artifact_path="data/processed/bot/treasury_bills/runs/"
                    + run.run_id
                    + "/auctions.csv",
                    sha256="b" * 64,
                    row_count=1351,
                ),
            ),
            qa_status="pass_with_warnings",
            issue_counts={"maturity_before_auction": 1},
        )

    def test_manifest_serializes_run_artifacts_hashes_and_qa(self):
        manifest = self.make_manifest()
        payload = json.loads(manifest.to_json())
        self.assertEqual(payload["schema_version"], schemas.MANIFEST_SCHEMA_VERSION)
        self.assertEqual(payload["qa_status"], "pass_with_warnings")
        self.assertEqual(payload["output_artifacts"][0]["row_count"], 1351)
        self.assertEqual(payload["issue_counts"]["maturity_before_auction"], 1)
        self.assertEqual(payload["input_artifacts"][0]["response_sha256"], HASH)

    def test_rejects_unknown_version_duplicate_paths_and_bad_counts(self):
        manifest = self.make_manifest()
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.PipelineManifest(
                run_identity=manifest.run_identity,
                input_artifacts=manifest.input_artifacts,
                output_artifacts=manifest.output_artifacts,
                qa_status=manifest.qa_status,
                issue_counts=manifest.issue_counts,
                schema_version="2.0.0",
            )
        duplicate = schemas.OutputArtifact("copy", manifest.output_artifacts[0].artifact_path, "c" * 64)
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.PipelineManifest(
                run_identity=manifest.run_identity,
                input_artifacts=manifest.input_artifacts,
                output_artifacts=manifest.output_artifacts + (duplicate,),
                qa_status=manifest.qa_status,
            )
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.PipelineManifest(
                run_identity=manifest.run_identity,
                input_artifacts=manifest.input_artifacts,
                output_artifacts=manifest.output_artifacts,
                qa_status=manifest.qa_status,
                issue_counts={"maturity_before_auction": -1},
            )

    def test_completed_qa_requires_completed_run_identity(self):
        with self.assertRaises(schemas.SchemaValidationError):
            schemas.PipelineManifest(
                run_identity=make_run(),
                input_artifacts=(),
                output_artifacts=(),
                qa_status="pass",
            )


if __name__ == "__main__":
    unittest.main()
