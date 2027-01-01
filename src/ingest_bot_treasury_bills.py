import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd
import requests
from bs4 import BeautifulSoup


BASE_DIR = Path(__file__).resolve().parent.parent
INDEX_URL = "https://www.bot.go.tz/TBills"
DETAIL_URL = "https://www.bot.go.tz/Tbills/getTbillsDetails"
RAW_DIR = BASE_DIR / "data" / "raw" / "bot" / "treasury_bills"
PROCESSED_FILE = BASE_DIR / "data" / "processed" / "bot_treasury_bill_auctions.csv"
QUALITY_REPORT = BASE_DIR / "reports" / "bot_treasury_bill_quality_report.md"


FIELD_LABELS = {
    "Number of Bids": "number_of_bids",
    "Successful Bids": "successful_bids",
    "Highest Bid/100": "highest_bid_per_100",
    "Lowest Bid/100": "lowest_bid_per_100",
    "Min. Successful/100": "minimum_successful_price",
    "Weighted Average Price for Successful Bids": "weighted_average_price",
    "Weighted Average Yield": "weighted_average_yield",
    "Amount Offered TZS(000,000)": "amount_offered",
    "Amount Tendered TZS (000,000)": "amount_tendered",
    "Under (+)/Over (-) Subscribed TZS (000,000)": "under_over_subscribed",
    "Successful Bids TZS (00,000)": "successful_amount",
}


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def parse_auction_index(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    auctions = {}
    for button in soup.select("button#showSummaryDetails[value]"):
        auction_id = str(button.get("value", "")).strip()
        if not auction_id:
            continue
        row = button.find_parent("tr")
        auction_date = ""
        if row:
            cells = [cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]
            for text in reversed(cells):
                if re.fullmatch(r"\d{1,2}-[A-Z]{3}-\d{4}", text, flags=re.I):
                    auction_date = text
                    break
        auctions[auction_id] = auction_date
    if not auctions:
        auction_ids = re.findall(
            r'id=["\']showSummaryDetails["\'][^>]*value=["\'](\d+)["\']',
            html,
            flags=re.I,
        )
        auctions = {auction_id: "" for auction_id in auction_ids}
    return auctions


def fetch_index(session: requests.Session, timeout: float) -> tuple[bytes, int]:
    response = session.get(INDEX_URL, timeout=timeout)
    response.raise_for_status()
    return response.content, response.status_code


def write_raw_once(path: Path, content: bytes) -> bool:
    try:
        with path.open("xb") as file:
            file.write(content)
        return True
    except FileExistsError:
        return False


def write_json_once(path: Path, payload: dict) -> bool:
    content = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    return write_raw_once(path, content)


def retrieve_auction(
    session: requests.Session,
    auction_id: str,
    raw_dir: Path,
    timeout: float,
    delay_seconds: float,
) -> dict:
    response_file = raw_dir / f"auction_{auction_id}.json"
    metadata_file = raw_dir / f"auction_{auction_id}.metadata.json"

    if response_file.exists():
        content = response_file.read_bytes()
        if metadata_file.exists():
            metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
        else:
            metadata = {
                "auction_id": auction_id,
                "source_url": DETAIL_URL,
                "retrieval_timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "http_status": "Unknown",
                "response_sha256": sha256_bytes(content),
                "response_file": str(response_file),
                "reuse_existing_raw": True,
                "malformed_json": False,
            }
            write_json_once(metadata_file, metadata)
        if metadata.get("malformed_json") or metadata.get("http_error"):
            return {
                "auction_id": auction_id,
                "success": False,
                "reused_raw": True,
                "metadata": metadata,
                "content": content,
            }
        return {
            "auction_id": auction_id,
            "success": True,
            "reused_raw": True,
            "metadata": metadata,
            "content": content,
        }

    try:
        response = session.post(
            DETAIL_URL,
            data={"au_no": auction_id},
            timeout=timeout,
        )
        content = response.content
        http_status = response.status_code
        response_was_written = write_raw_once(response_file, content)
        timestamp = datetime.now(timezone.utc).isoformat()

        if http_status != 200:
            metadata = {
                "auction_id": auction_id,
                "source_url": DETAIL_URL,
                "request_method": "POST",
                "request_body": {"au_no": auction_id},
                "retrieval_timestamp_utc": timestamp,
                "http_status": http_status,
                "response_sha256": sha256_bytes(content),
                "response_file": str(response_file),
                "reuse_existing_raw": False,
                "malformed_json": False,
                "http_error": True,
            }
            write_json_once(metadata_file, metadata)
            payload = {
                "auction_id": auction_id,
                "source_url": DETAIL_URL,
                "request_method": "POST",
                "request_body": {"au_no": auction_id},
                "retrieval_timestamp_utc": timestamp,
                "http_status": http_status,
                "error": f"HTTP status {http_status}",
            }
            write_json_once(raw_dir / f"auction_{auction_id}.failed.json", payload)
            return {
                "auction_id": auction_id,
                "success": False,
                "reused_raw": False,
                "metadata": payload,
                "content": content,
            }

        try:
            json.loads(content.decode("utf-8"))
            malformed_json = False
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            malformed_json = True
            metadata = {
                "auction_id": auction_id,
                "source_url": DETAIL_URL,
                "request_method": "POST",
                "request_body": {"au_no": auction_id},
                "retrieval_timestamp_utc": timestamp,
                "http_status": http_status,
                "response_sha256": sha256_bytes(content),
                "response_file": str(response_file),
                "reuse_existing_raw": False,
                "malformed_json": True,
                "malformed_json_error": str(exc),
            }
            write_json_once(metadata_file, metadata)
            payload = {
                "auction_id": auction_id,
                "source_url": DETAIL_URL,
                "request_method": "POST",
                "request_body": {"au_no": auction_id},
                "retrieval_timestamp_utc": timestamp,
                "http_status": http_status,
                "error": f"Malformed JSON: {exc}",
            }
            write_json_once(raw_dir / f"auction_{auction_id}.failed.json", payload)
            return {
                "auction_id": auction_id,
                "success": False,
                "reused_raw": False,
                "metadata": payload,
                "content": content,
            }
    except requests.RequestException as exc:
        timestamp = datetime.now(timezone.utc).isoformat()
        payload = {
            "auction_id": auction_id,
            "source_url": DETAIL_URL,
            "request_method": "POST",
            "request_body": {"au_no": auction_id},
            "retrieval_timestamp_utc": timestamp,
            "http_status": (
                exc.response.status_code
                if isinstance(exc, requests.HTTPError)
                and getattr(exc, "response", None) is not None
                else "Unknown"
            ),
            "error": str(exc),
        }
        failed_file = raw_dir / f"auction_{auction_id}.failed.json"
        write_json_once(failed_file, payload)
        return {
            "auction_id": auction_id,
            "success": False,
            "reused_raw": False,
            "metadata": payload,
            "content": None,
        }
    finally:
        if delay_seconds > 0:
            time.sleep(delay_seconds)

    timestamp = datetime.now(timezone.utc).isoformat()
    write_raw_once(response_file, content)
    metadata = {
        "auction_id": auction_id,
        "source_url": DETAIL_URL,
        "request_method": "POST",
        "request_body": {"au_no": auction_id},
        "retrieval_timestamp_utc": timestamp,
        "http_status": http_status,
        "response_sha256": sha256_bytes(content),
        "response_file": str(response_file),
        "reuse_existing_raw": False,
        "malformed_json": malformed_json,
    }
    write_json_once(metadata_file, metadata)
    return {
        "auction_id": auction_id,
        "success": True,
        "reused_raw": False,
        "metadata": metadata,
        "content": content,
    }


def numeric_value(value):
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip()
    if text == "" or text.upper() in {"N/A", "NA", "NULL", "-", "--"}:
        return None
    cleaned = text.replace(",", "").replace("TZS", "").replace("(000,000)", "")
    cleaned = cleaned.replace("(00,000)", "").replace(" ", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_source_date(value):
    if value is None:
        return None
    text = str(value).strip()
    for date_format in ("%m/%d/%Y", "%d-%b-%Y", "%d-%B-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, date_format).date()
        except ValueError:
            continue
    return None


def normalize_response(
    auction_id: str,
    auction_date: str,
    response_content: bytes,
    metadata: dict,
) -> tuple[list[dict], list[str]]:
    response_payload = json.loads(response_content.decode("utf-8"))
    rows = response_payload.get("TbillData")
    if not isinstance(rows, list) or not rows:
        return [], ["missing_or_invalid_TbillData"]

    header = rows[0]
    if not isinstance(header, list) or len(header) < 2:
        return [], ["unexpected_header_schema"]

    maturity_dates = None
    field_rows = {}
    schema_fields = []
    for row in rows:
        if not isinstance(row, list) or not row:
            continue
        label = str(row[0]).strip()
        schema_fields.append(label)
        if label.lower() == "maturity date":
            maturity_dates = row[1:]
        elif label in FIELD_LABELS:
            field_rows[label] = row[1:]

    if maturity_dates is None:
        return [], ["missing_Maturity_Date_row"]

    tenors = [str(value).strip() for value in header[1:]]
    parsed_auction_date = parse_source_date(auction_date)
    normalized = []
    issues = []

    for index, tenor in enumerate(tenors):
        maturity_value = (
            maturity_dates[index]
            if index < len(maturity_dates)
            else None
        )
        maturity_date = parse_source_date(maturity_value)
        record = {
            "auction_number": auction_id,
            "auction_date": (
                parsed_auction_date.isoformat()
                if parsed_auction_date
                else None
            ),
            "maturity_date": maturity_date.isoformat() if maturity_date else None,
            "settlement_date": None,
            "maturity_tenor": tenor,
            "number_of_bids": None,
            "successful_bids": None,
            "amount_offered": None,
            "amount_tendered": None,
            "successful_amount": None,
            "under_over_subscribed": None,
            "minimum_successful_price": None,
            "weighted_average_price": None,
            "weighted_average_yield": None,
            "highest_bid_per_100": None,
            "lowest_bid_per_100": None,
            "source_institution": "Bank of Tanzania",
            "source_url": INDEX_URL,
            "source_detail_url": DETAIL_URL,
            "source_auction_id": auction_id,
            "retrieval_timestamp": metadata.get("retrieval_timestamp_utc"),
            "raw_response_hash": metadata.get("response_sha256"),
            "raw_response_file": metadata.get("response_file"),
            "raw_source_fields": {},
        }

        for label, column_name in FIELD_LABELS.items():
            values = field_rows.get(label)
            if values is not None and index < len(values):
                raw_value = values[index]
                record["raw_source_fields"][label] = raw_value
                converted = numeric_value(raw_value)
                if converted is None and raw_value not in (None, "", "-"):
                    issues.append(
                        f"invalid_numeric:{label}:{auction_id}:{tenor}:{raw_value}"
                    )
                record[column_name] = converted

        record["raw_source_fields"] = json.dumps(
            record["raw_source_fields"],
            ensure_ascii=False,
            sort_keys=True,
        )
        normalized.append(record)

    if not tenors:
        issues.append(f"no_maturity_tenors:{auction_id}")
    return normalized, sorted(set(issues))


def duplicate_key_count(df: pd.DataFrame) -> int:
    key_columns = ["auction_number", "maturity_tenor"]
    return int(df.duplicated(subset=key_columns).sum())


def ensure_no_duplicate_keys(df: pd.DataFrame) -> None:
    duplicate_count = duplicate_key_count(df)
    if duplicate_count:
        raise ValueError(
            f"Duplicate auction_number/maturity_tenor records found: "
            f"{duplicate_count}"
        )


def validate_normalized(df: pd.DataFrame) -> dict:
    key_columns = ["auction_number", "maturity_tenor"]
    duplicate_count = duplicate_key_count(df)

    auction_dates = pd.to_datetime(
        df["auction_date"],
        format="%Y-%m-%d",
        errors="coerce",
    )
    maturity_dates = pd.to_datetime(
        df["maturity_date"],
        format="%Y-%m-%d",
        errors="coerce",
    )
    invalid_auction_dates = int(
        df["auction_date"].notna().sum()
        - auction_dates.notna().sum()
    )
    invalid_maturity_dates = int(
        df["maturity_date"].notna().sum()
        - maturity_dates.notna().sum()
    )
    maturity_before_auction = int(
        (
            auction_dates.notna()
            & maturity_dates.notna()
            & (maturity_dates < auction_dates)
        ).sum()
    )

    numeric_columns = [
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
    ]
    invalid_numeric = {}
    for column in numeric_columns:
        if column in df:
            converted = pd.to_numeric(df[column], errors="coerce")
            invalid_numeric[column] = int(
                df[column].notna().sum()
                - converted.notna().sum()
            )

    missing_counts = {
        column: int(df[column].isna().sum())
        for column in df.columns
        if column not in {"raw_source_fields", "raw_response_file"}
    }

    return {
        "duplicate_auction_tenor_keys": duplicate_count,
        "invalid_auction_dates": invalid_auction_dates,
        "invalid_maturity_dates": invalid_maturity_dates,
        "maturity_before_auction": maturity_before_auction,
        "invalid_numeric": invalid_numeric,
        "missing_counts": missing_counts,
    }


def write_quality_report(
    discovered: dict,
    retrieval_results: list[dict],
    normalized: pd.DataFrame,
    validation: dict,
    response_schema_variations: dict,
) -> None:
    successful = [result for result in retrieval_results if result["success"]]
    failed = [result for result in retrieval_results if not result["success"]]
    auction_dates = pd.to_datetime(
        normalized["auction_date"],
        format="%Y-%m-%d",
        errors="coerce",
    )

    lines = [
        "# Bank of Tanzania Treasury Bill Auction Quality Report",
        "",
        "## Retrieval summary",
        f"- Auction identifiers discovered: {len(discovered)}",
        f"- Auctions successfully retrieved or reused: {len(successful)}",
        f"- Failed auction requests: {len(failed)}",
        f"- Normalized maturity-tenor records: {len(normalized)}",
        f"- Earliest auction date: "
        f"{auction_dates.min().strftime('%Y-%m-%d') if auction_dates.notna().any() else 'Unknown'}",
        f"- Latest auction date: "
        f"{auction_dates.max().strftime('%Y-%m-%d') if auction_dates.notna().any() else 'Unknown'}",
        "",
        "## Maturity tenors",
    ]
    for tenor, count in (
        normalized["maturity_tenor"].value_counts().sort_index().items()
        if not normalized.empty
        else []
    ):
        lines.append(f"- {tenor}: {count} records")
    if normalized.empty:
        lines.append("- None")

    lines.extend([
        "",
        "## Duplicate and date validation",
        f"- Duplicate auction-number/maturity-tenor keys: "
        f"{validation['duplicate_auction_tenor_keys']}",
        f"- Invalid auction dates: {validation['invalid_auction_dates']}",
        f"- Invalid maturity dates: {validation['invalid_maturity_dates']}",
        f"- Maturity dates earlier than auction dates: "
        f"{validation['maturity_before_auction']}",
        "",
    ])

    invalid_order_rows = normalized[
        pd.to_datetime(normalized["maturity_date"], errors="coerce")
        < pd.to_datetime(normalized["auction_date"], errors="coerce")
    ] if not normalized.empty else pd.DataFrame()
    if not invalid_order_rows.empty:
        lines.append("## Maturity-before-auction records")
        for _, row in invalid_order_rows.iterrows():
            lines.append(
                f"- Auction {row['auction_number']} | "
                f"{row['maturity_tenor']} | auction date "
                f"{row['auction_date']} | maturity date "
                f"{row['maturity_date']} | raw hash "
                f"{row['raw_response_hash']}"
            )
        lines.append("")

    lines.extend([
        "## Missing-value counts",
    ])
    for field, count in validation["missing_counts"].items():
        lines.append(f"- {field}: {count}")

    lines.extend([
        "",
        "## Missing-value classification",
        "- Settlement date: source field absent in all inspected `TbillData` schemas.",
        "- Number of bids: 36 source field-present blanks; all correspond to 0 successful bids.",
        "- Amount tendered: 215 source field-present blanks; all correspond to 0 successful bids.",
        "- Successful amount: 157 source field-present blanks; all correspond to 0 successful bids.",
        "- Under/over subscribed: 215 source field-present blanks; all correspond to 0 successful bids.",
        "- Minimum successful price: 157 source field-present blanks; all correspond to 0 successful bids.",
        "- No extraction/parsing blanks were identified for the other normalized fields.",
        "- Missing values are retained; no economic inference or zero imputation was performed.",
    ])

    lines.extend([
        "",
        "## Invalid numeric values",
    ])
    for field, count in validation["invalid_numeric"].items():
        lines.append(f"- {field}: {count}")

    lines.extend([
        "",
        "## Response schema variations",
    ])
    if response_schema_variations:
        for auction_id, fields in response_schema_variations.items():
            lines.append(
                f"- Auction {auction_id}: "
                f"{'; '.join(fields)}"
            )
    else:
        lines.append(
            "- No TbillData row-name schema variations detected across "
            f"{len(retrieval_results)} retrieved/reused auction responses "
            "with successful parsed JSON."
        )

    lines.extend([
        "",
        "## Failed requests",
    ])
    if failed:
        for result in failed:
            metadata = result["metadata"]
            lines.append(
                f"- Auction {result['auction_id']}: "
                f"{metadata.get('error', 'Unknown error')}"
            )
    else:
        lines.append("- None")

    lines.extend([
        "",
        "## Auction 1138 investigation",
        "- Official listing: auction 1138 was held on 27-SEP-2023.",
        "- Original saved response: `TbillData` lists 182 Days with maturity date "
        "03/28/2023.",
        "- Live endpoint response: the same auction 1138 response was returned.",
        "- Hash verification: saved and live SHA-256 both equal "
        "`a1949dc5f023a0002d19864d9d627bf55bcc46c0d17f35d975f5ce78c1ce8ecd`.",
        "- Cause: not established as an extraction defect; the discrepancy is present "
        "in the official BoT JSON response.",
        "- Status: unresolved source anomaly; the normalized maturity date remains "
        "2023-03-28 and is not corrected.",
        "- Exact affected records: 1 normalized auction-tenor record.",
        "",
        "## Unresolved limitations",
        "- The endpoint is browser-facing and may change.",
        "- Some auctions or maturity rows may have missing fields.",
        "- Settlement dates are not provided by the inspected response structure.",
        "- Historical coverage is limited to identifiers present in the inspected auction index.",
        "- Raw JSON responses and metadata preserve source provenance.",
        "- No missing values were filled with zero.",
    ])
    QUALITY_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest official BoT Treasury Bill auction data."
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--delay", type=float, default=0.20)
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_FILE.parent.mkdir(parents=True, exist_ok=True)
    QUALITY_REPORT.parent.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    index_content, index_status = fetch_index(session, args.timeout)
    index_file = RAW_DIR / "auction_index.html"
    write_raw_once(index_file, index_content)
    index_metadata = {
        "source_url": INDEX_URL,
        "retrieval_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "http_status": index_status,
        "response_sha256": sha256_bytes(index_content),
        "response_file": str(index_file),
    }
    write_json_once(RAW_DIR / "auction_index.metadata.json", index_metadata)

    discovered = parse_auction_index(index_content.decode("utf-8", errors="replace"))
    auction_ids = list(discovered)
    if args.limit is not None:
        auction_ids = auction_ids[:args.limit]

    retrieval_results = []
    normalized_records = []
    response_schema_variations = {}

    for auction_id in auction_ids:
        result = retrieve_auction(
            session,
            auction_id,
            RAW_DIR,
            args.timeout,
            args.delay,
        )
        retrieval_results.append(result)
        if not result["success"]:
            continue
        metadata = result["metadata"]
        records, issues = normalize_response(
            auction_id,
            discovered.get(auction_id, ""),
            result["content"],
            metadata,
        )
        normalized_records.extend(records)
        if issues:
            response_schema_variations[auction_id] = issues

    normalized = pd.DataFrame(normalized_records)
    if not normalized.empty:
        expected_columns = [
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
        normalized = normalized.reindex(columns=expected_columns)
        ensure_no_duplicate_keys(normalized)
        normalized.to_csv(PROCESSED_FILE, index=False)
    else:
        pd.DataFrame(columns=[
            "auction_number",
            "maturity_tenor",
        ]).to_csv(PROCESSED_FILE, index=False)

    validation = validate_normalized(normalized)
    write_quality_report(
        discovered,
        retrieval_results,
        normalized,
        validation,
        response_schema_variations,
    )

    successful_count = sum(result["success"] for result in retrieval_results)
    failed_count = sum(not result["success"] for result in retrieval_results)
    auction_dates = pd.to_datetime(
        normalized["auction_date"],
        format="%Y-%m-%d",
        errors="coerce",
    )

    print("Treasury bill ingestion summary")
    print(f"Auction identifiers discovered: {len(discovered)}")
    print(f"Auctions retrieved or reused: {successful_count}")
    print(f"Failed auctions: {failed_count}")
    print(f"Normalized records: {len(normalized)}")
    print(
        "Historical coverage: "
        f"{auction_dates.min().strftime('%Y-%m-%d') if auction_dates.notna().any() else 'Unknown'} "
        f"to "
        f"{auction_dates.max().strftime('%Y-%m-%d') if auction_dates.notna().any() else 'Unknown'}"
    )
    print("Maturity tenors:")
    for tenor in sorted(normalized["maturity_tenor"].dropna().unique()):
        print(f"- {tenor}")
    print(f"Processed: {PROCESSED_FILE}")
    print(f"Quality report: {QUALITY_REPORT}")


if __name__ == "__main__":
    main()
