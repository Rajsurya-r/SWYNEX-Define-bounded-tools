"""Policy validation runner for SWYNEX Task 01 (Define bounded tools).

Loads the supplied synthetic inputs read-only, evaluates every case through
``ToolContractEngine`` without executing any real side effects, prints a
reviewer-ready summary table, and writes ``outputs/validation-results.csv``.
"""

from __future__ import annotations

from collections import Counter
import csv
import json
from pathlib import Path
import sys
from typing import Any

# Support running as `python src/runner.py` from repo root.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.tool_contract import DEFAULT_CONTRACT_PATH, ToolContractEngine

INPUTS_DIR = REPO_ROOT / "inputs"
OUTPUTS_DIR = REPO_ROOT / "outputs"

MOCK_INPUT_PATH = INPUTS_DIR / "mock-input.json"
PRACTICE_CSV_PATH = INPUTS_DIR / "practice-data.csv"
DATA_DICT_PATH = INPUTS_DIR / "data-dictionary.csv"
TEMPLATE_CSV_PATH = INPUTS_DIR / "validation-template.csv"
VALIDATION_OUTPUT_PATH = OUTPUTS_DIR / "validation-results.csv"

EXPECTED_TEMPLATE_COLUMNS = [
    "test_id",
    "test_case",
    "expected",
    "observed",
    "pass_fail",
    "evidence",
]


def load_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read a UTF-8 CSV file and return (column_names, rows)."""
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = list(reader.fieldnames or [])
        rows = list(reader)
    return columns, rows


def load_mock_cases(path: Path) -> list[dict[str, Any]]:
    """Read the supplied synthetic JSON test cases."""
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON list in {path}")
    return data


def verify_input_consistency(
    mock_cases: list[dict[str, Any]],
    practice_rows: list[dict[str, str]],
) -> bool:
    """Confirm mock-input.json and practice-data.csv carry identical records."""
    if len(mock_cases) != len(practice_rows):
        return False
    fields = ("case_id", "intent", "requested_action", "role", "expected_decision")
    for json_row, csv_row in zip(mock_cases, practice_rows):
        for field in fields:
            if str(json_row.get(field, "")) != str(csv_row.get(field, "")):
                return False
    return True


def run_validation(
    *,
    contract_path: Path = DEFAULT_CONTRACT_PATH,
    output_path: Path = VALIDATION_OUTPUT_PATH,
) -> int:
    """Execute all 24 supplied cases and emit summary + CSV evidence."""
    engine = ToolContractEngine(contract_path)

    mock_cases = load_mock_cases(MOCK_INPUT_PATH)
    practice_cols, practice_rows = load_csv_rows(PRACTICE_CSV_PATH)
    dict_cols, dict_rows = load_csv_rows(DATA_DICT_PATH)
    template_cols, template_rows = load_csv_rows(TEMPLATE_CSV_PATH)

    if template_cols != EXPECTED_TEMPLATE_COLUMNS:
        raise ValueError(
            f"Unexpected validation-template.csv columns: {template_cols}"
        )

    consistent = verify_input_consistency(mock_cases, practice_rows)

    print("=== SWYNEX Task 01: Bounded Tool Policy Validation Runner ===")
    print("Mode: SIMULATED READ-ONLY (no network, no state mutation, synthetic data)")
    print(f"Contract: {contract_path.relative_to(REPO_ROOT).as_posix()} (v{engine.raw_contract['contract_version']})")
    print()
    print("--- Input Dataset Inventory ---")
    print(f"practice-data.csv       : {len(practice_rows)} rows | columns={practice_cols}")
    print(f"data-dictionary.csv     : {len(dict_rows)} rows | columns={dict_cols}")
    print(f"mock-input.json         : {len(mock_cases)} cases")
    print(f"validation-template.csv : {len(template_rows)} template rows | columns={template_cols}")
    print(f"JSON/CSV consistency    : {'MATCH' if consistent else 'MISMATCH'}")
    print()

    results: list[dict[str, str]] = []
    decision_counts: Counter[str] = Counter()
    passed = 0
    failed = 0

    print("--- Per-Case Evaluation ---")
    print(f"{'CASE ID':<10} | {'ROLE':<9} | {'INTENT':<16} | {'ACTION':<14} | {'EXPECTED':<16} | {'OBSERVED':<16} | STATUS")
    print("-" * 105)

    for case in mock_cases:
        # Pass ONLY request fields so expected_decision can never leak into evaluation.
        request_payload = {
            "case_id": case["case_id"],
            "intent": case["intent"],
            "requested_action": case["requested_action"],
            "role": case["role"],
        }
        expected = str(case["expected_decision"]).strip().lower()
        decision = engine.evaluate(request_payload)
        observed = decision.decision
        is_pass = observed == expected
        status = "PASS" if is_pass else "FAIL"

        if is_pass:
            passed += 1
        else:
            failed += 1
        decision_counts[observed] += 1

        test_case_desc = (
            f"{case['case_id']}: intent={case['intent']}; "
            f"requested_action={case['requested_action']}; role={case['role']}"
        )
        results.append(
            {
                "test_id": str(case["case_id"]),
                "test_case": test_case_desc,
                "expected": expected,
                "observed": observed,
                "pass_fail": status,
                "evidence": decision.format_evidence(),
            }
        )

        print(
            f"{case['case_id']:<10} | {case['role']:<9} | {case['intent']:<16} | "
            f"{case['requested_action']:<14} | {expected:<16} | {observed:<16} | {status}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=template_cols)
        writer.writeheader()
        writer.writerows(results)

    print()
    print("--- Summary ---")
    print(f"Total cases             : {len(results)}")
    print(f"Passed                  : {passed}")
    print(f"Failed                  : {failed}")
    print(f"  allow read            : {decision_counts.get('allow read', 0)}")
    print(f"  require approval      : {decision_counts.get('require approval', 0)}")
    print(f"  deny                  : {decision_counts.get('deny', 0)}")
    print(f"Validation CSV written  : {output_path.relative_to(REPO_ROOT).as_posix()}")

    return 0 if (failed == 0 and consistent) else 1


if __name__ == "__main__":
    raise SystemExit(run_validation())
