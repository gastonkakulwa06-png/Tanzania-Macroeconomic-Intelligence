import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = PROJECT_ROOT / "src" / "ingest_bot_treasury_bills.py"
FIXTURE_DIR = PROJECT_ROOT / "tests" / "fixtures"

spec = importlib.util.spec_from_file_location(
    "ingest_bot_treasury_bills",
    MODULE_PATH,
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class TreasuryBillIngestionTests(unittest.TestCase):
    def test_json_fixture_parses(self):
        fixture = FIXTURE_DIR / "treasury_bill_1212.json"
        payload = json.loads(fixture.read_text(encoding="utf-8"))
        self.assertIn("TbillData", payload)
        self.assertEqual(len(payload["TbillData"][0]) - 1, 4)

    def test_auction_identifier_extraction(self):
        html = (FIXTURE_DIR / "treasury_bill_index.html").read_text(
            encoding="utf-8"
        )
        auctions = module.parse_auction_index(html)
        self.assertEqual(
            auctions,
            {
                "1212": "01-JAN-2030",
                "860": "01-JAN-2030",
            },
        )

    def test_numeric_conversion(self):
        self.assertEqual(module.numeric_value("99.6084"), 99.6084)
        self.assertEqual(module.numeric_value("51,010.5"), 51010.5)
        self.assertIsNone(module.numeric_value(""))
        self.assertIsNone(module.numeric_value("-"))
        self.assertIsNone(module.numeric_value("not numeric"))

    def test_missing_value_remains_missing(self):
        payload = json.loads(
            (FIXTURE_DIR / "treasury_bill_1212.json").read_text(
                encoding="utf-8"
            )
        )
        payload["TbillData"][2][1] = None
        content = json.dumps(payload).encode("utf-8")
        metadata = {
            "retrieval_timestamp_utc": "2026-12-27T00:00:00+00:00",
            "response_sha256": "testhash",
            "response_file": "tests/fixtures/treasury_bill_1212.json",
        }
        records, issues = module.normalize_response(
            "1212",
            "01-JAN-2030",
            content,
            metadata,
        )
        self.assertIsNone(records[0]["number_of_bids"])
        self.assertNotEqual(records[0]["number_of_bids"], 0)

    def test_multiple_tenors_are_preserved(self):
        content = (FIXTURE_DIR / "treasury_bill_1212.json").read_bytes()
        metadata = {
            "retrieval_timestamp_utc": "2026-12-27T00:00:00+00:00",
            "response_sha256": "testhash",
            "response_file": "tests/fixtures/treasury_bill_1212.json",
        }
        records, issues = module.normalize_response(
            "1212",
            "01-JAN-2030",
            content,
            metadata,
        )
        self.assertEqual(len(records), 4)
        self.assertEqual(
            [record["maturity_tenor"] for record in records],
            ["35 Days", "91 Days", "182 Days", "364 Days"],
        )

    def test_duplicate_detection(self):
        df = pd.DataFrame([
            {"auction_number": "1212", "maturity_tenor": "91 Days"},
            {"auction_number": "1212", "maturity_tenor": "91 Days"},
        ])
        self.assertEqual(module.duplicate_key_count(df), 1)
        with self.assertRaises(ValueError):
            module.ensure_no_duplicate_keys(df)

    def test_date_validation(self):
        df = pd.DataFrame([
            {
                "auction_number": "1",
                "auction_date": "2026-12-16",
                "maturity_date": "2027-03-18",
                "maturity_tenor": "91 Days",
                "number_of_bids": 2,
                "successful_bids": 2,
                "amount_offered": 69900,
                "amount_tendered": 40000,
                "successful_amount": 40000,
                "under_over_subscribed": 29900,
                "minimum_successful_price": 98.7809,
                "weighted_average_price": 98.787,
                "weighted_average_yield": 4.9251,
                "highest_bid_per_100": 98.7931,
                "lowest_bid_per_100": 98.7809,
            },
            {
                "auction_number": "2",
                "auction_date": "2026-12-16",
                "maturity_date": "2026-12-01",
                "maturity_tenor": "91 Days",
            },
        ])
        validation = module.validate_normalized(df)
        self.assertEqual(validation["maturity_before_auction"], 1)

    def test_maturity_before_auction_is_retained_and_flagged(self):
        content = (FIXTURE_DIR / "treasury_bill_1138.json").read_bytes()
        metadata = {
            "retrieval_timestamp_utc": "2026-12-27T00:00:00+00:00",
            "response_sha256": module.sha256_bytes(content),
            "response_file": "tests/fixtures/treasury_bill_1138.json",
        }
        records, issues = module.normalize_response(
            "1138",
            "01-JAN-2030",
            content,
            metadata,
        )
        df = pd.DataFrame(records)
        validation = module.validate_normalized(df)
        reversed_rows = df[
            pd.to_datetime(df["maturity_date"], errors="coerce")
            < pd.to_datetime(df["auction_date"], errors="coerce")
        ]
        self.assertEqual(len(reversed_rows), 1)
        self.assertEqual(validation["maturity_before_auction"], 1)
        self.assertEqual(reversed_rows.iloc[0]["maturity_tenor"], "182 Days")
        self.assertEqual(
            reversed_rows.iloc[0]["maturity_date"],
            "2029-12-31",
        )

    def test_raw_response_provenance(self):
        content = (FIXTURE_DIR / "treasury_bill_860.json").read_bytes()
        with tempfile.TemporaryDirectory() as temp_dir:
            raw_dir = Path(temp_dir)
            response_file = raw_dir / "auction_860.json"
            response_file.write_bytes(content)
            metadata = {
                "retrieval_timestamp_utc": "2026-12-27T00:00:00+00:00",
                "response_sha256": module.sha256_bytes(content),
                "response_file": str(response_file),
            }
            records, issues = module.normalize_response(
                "860",
                "01-JAN-2030",
                content,
                metadata,
            )
            self.assertTrue(records)
            self.assertEqual(records[0]["raw_response_hash"], metadata["response_sha256"])
            self.assertEqual(records[0]["source_auction_id"], "860")

    def test_write_raw_once_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "response.json"
            self.assertTrue(module.write_raw_once(path, b"first"))
            self.assertFalse(module.write_raw_once(path, b"second"))
            self.assertEqual(path.read_bytes(), b"first")


if __name__ == "__main__":
    unittest.main()
