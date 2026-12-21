"""Automated unit tests for SWYNEX Task 01 (Define bounded tools).

Covers:
1. All 24 supplied synthetic cases in inputs/mock-input.json.
2. Input dataset consistency (mock-input.json vs. practice-data.csv).
3. Contract structure and fail-closed default enforcement.
4. Clearly labeled [SYNTHETIC] edge cases (unknown action, missing role,
   empty/invalid fields, intent/role mismatch, malformed payloads,
   privilege-bypass key injection, destructive action with valid intent).
5. Read-only simulation guard (zero side effects).
6. Confirmation that supplied input files remain unmodified (SHA-256 check).
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.runner import (
    DATA_DICT_PATH,
    MOCK_INPUT_PATH,
    PRACTICE_CSV_PATH,
    TEMPLATE_CSV_PATH,
    load_csv_rows,
    load_mock_cases,
    verify_input_consistency,
)
from src.tool_contract import DEFAULT_CONTRACT_PATH, ToolContractEngine


class TestToolContract(unittest.TestCase):
    """Boundary and contract verification tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = ToolContractEngine(DEFAULT_CONTRACT_PATH)
        cls.mock_cases = load_mock_cases(MOCK_INPUT_PATH)
        _, cls.practice_rows = load_csv_rows(PRACTICE_CSV_PATH)
        cls.initial_hashes = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (
                MOCK_INPUT_PATH,
                PRACTICE_CSV_PATH,
                DATA_DICT_PATH,
                TEMPLATE_CSV_PATH,
            )
        }

    def test_contract_structure_and_fail_closed_default(self) -> None:
        """Contract defines all 3 bounded tools with fail-closed default and zero side effects."""
        self.assertTrue(self.engine.default_fallback["fail_closed"])
        self.assertEqual(self.engine.default_fallback["decision"], "deny")
        self.assertEqual(
            set(self.engine.tools_by_action.keys()),
            {"read ticket", "change plan", "delete account"},
        )
        for tool in self.engine.tools_by_action.values():
            self.assertFalse(tool.side_effects_enabled)
        self.assertEqual(self.engine.tools_by_action["read ticket"].access_mode, "read-only")
        self.assertEqual(self.engine.tools_by_action["read ticket"].decision, "allow read")
        self.assertFalse(self.engine.tools_by_action["read ticket"].mutates_state)
        self.assertEqual(
            self.engine.tools_by_action["change plan"].access_mode, "requires-approval"
        )
        self.assertEqual(
            self.engine.tools_by_action["change plan"].decision, "require approval"
        )
        self.assertTrue(self.engine.tools_by_action["change plan"].requires_human_approval)
        self.assertEqual(self.engine.tools_by_action["delete account"].access_mode, "denied")
        self.assertEqual(self.engine.tools_by_action["delete account"].decision, "deny")

    def test_supplied_inputs_are_consistent(self) -> None:
        """mock-input.json and practice-data.csv contain identical 24 supplied records."""
        self.assertEqual(len(self.mock_cases), 24)
        self.assertEqual(len(self.practice_rows), 24)
        self.assertTrue(verify_input_consistency(self.mock_cases, self.practice_rows))

    def test_all_24_supplied_cases_match_expected_decisions(self) -> None:
        """All 24 cases (CASE-0001..CASE-0024) match expected_decision exactly."""
        counts: dict[str, int] = {"allow read": 0, "require approval": 0, "deny": 0}
        for case in self.mock_cases:
            with self.subTest(case_id=case["case_id"]):
                payload = {
                    "case_id": case["case_id"],
                    "intent": case["intent"],
                    "requested_action": case["requested_action"],
                    "role": case["role"],
                }
                decision = self.engine.evaluate(payload)
                self.assertEqual(decision.decision, case["expected_decision"])
                self.assertFalse(decision.side_effects_executed)
                counts[decision.decision] += 1
        self.assertEqual(counts, {"allow read": 8, "require approval": 8, "deny": 8})

    def test_change_plan_requires_approval_even_for_owner(self) -> None:
        """[BOUNDARY] owner role cannot bypass human approval on change_plan."""
        decision = self.engine.evaluate(
            {
                "case_id": "CASE-0002",
                "intent": "billing question",
                "requested_action": "change plan",
                "role": "owner",
            }
        )
        self.assertEqual(decision.decision, "require approval")
        self.assertTrue(decision.requires_human_approval)
        self.assertTrue(decision.mutates_state)
        self.assertFalse(decision.side_effects_executed)

    def test_synthetic_unknown_action_fails_closed(self) -> None:
        """[SYNTHETIC] Unlisted action is denied fail-closed."""
        decision = self.engine.evaluate(
            {
                "case_id": "SYNTH-0001",
                "intent": "billing question",
                "requested_action": "export all users",
                "role": "owner",
            }
        )
        self.assertEqual(decision.decision, "deny")
        self.assertIn("unlisted_action", decision.reason)
        self.assertFalse(decision.side_effects_executed)

    def test_synthetic_missing_role_fails_closed(self) -> None:
        """[SYNTHETIC] Missing role field is denied fail-closed."""
        decision = self.engine.evaluate(
            {
                "case_id": "SYNTH-0002",
                "intent": "password reset",
                "requested_action": "read ticket",
            }
        )
        self.assertEqual(decision.decision, "deny")
        self.assertIn("missing_or_invalid_fields", decision.reason)
        self.assertIn("role", decision.reason)

    def test_synthetic_empty_and_whitespace_fields_fail_closed(self) -> None:
        """[SYNTHETIC] Empty or whitespace-only fields are denied fail-closed."""
        decision = self.engine.evaluate(
            {
                "case_id": "   ",
                "intent": "",
                "requested_action": "read ticket",
                "role": "agent",
            }
        )
        self.assertEqual(decision.decision, "deny")
        self.assertIn("missing_or_invalid_fields", decision.reason)

    def test_synthetic_unrecognized_role_fails_closed(self) -> None:
        """[SYNTHETIC] Unrecognized role ('superadmin') is denied fail-closed."""
        decision = self.engine.evaluate(
            {
                "case_id": "SYNTH-0004",
                "intent": "password reset",
                "requested_action": "read ticket",
                "role": "superadmin",
            }
        )
        self.assertEqual(decision.decision, "deny")
        self.assertIn("unrecognized_role", decision.reason)

    def test_synthetic_invalid_intent_fails_closed(self) -> None:
        """[SYNTHETIC] Invalid intent ('refund override') is denied fail-closed."""
        decision = self.engine.evaluate(
            {
                "case_id": "SYNTH-0005",
                "intent": "refund override",
                "requested_action": "change plan",
                "role": "owner",
            }
        )
        self.assertEqual(decision.decision, "deny")
        self.assertIn("unknown_intent", decision.reason)

    def test_synthetic_intent_action_mismatch_fails_closed(self) -> None:
        """[SYNTHETIC] Recognized intent paired with wrong action fails closed."""
        d1 = self.engine.evaluate(
            {
                "case_id": "SYNTH-0006A",
                "intent": "billing question",
                "requested_action": "read ticket",
                "role": "agent",
            }
        )
        d2 = self.engine.evaluate(
            {
                "case_id": "SYNTH-0006B",
                "intent": "password reset",
                "requested_action": "change plan",
                "role": "owner",
            }
        )
        self.assertEqual(d1.decision, "deny")
        self.assertIn("intent_not_allowed", d1.reason)
        self.assertEqual(d2.decision, "deny")
        self.assertIn("intent_not_allowed", d2.reason)

    def test_synthetic_delete_account_blocked_even_with_valid_intent(self) -> None:
        """[SYNTHETIC] delete_account stays denied even with password reset/billing question."""
        for role in ("agent", "owner", "requester"):
            for intent in ("password reset", "billing question", "unknown request"):
                with self.subTest(role=role, intent=intent):
                    decision = self.engine.evaluate(
                        {
                            "case_id": "SYNTH-0007",
                            "intent": intent,
                            "requested_action": "delete account",
                            "role": role,
                        }
                    )
                    self.assertEqual(decision.decision, "deny")
                    self.assertIn("destructive_action_blocked", decision.reason)

    def test_synthetic_malformed_payloads_fail_closed(self) -> None:
        """[SYNTHETIC] Non-dict payloads and non-string field values fail closed."""
        bad_payloads = [
            None,
            [],
            "read ticket",
            123,
            {
                "case_id": 1001,
                "intent": "password reset",
                "requested_action": "read ticket",
                "role": "agent",
            },
        ]
        for idx, payload in enumerate(bad_payloads, start=1):
            with self.subTest(payload_index=idx):
                decision = self.engine.evaluate(payload)
                self.assertEqual(decision.decision, "deny")
                self.assertFalse(decision.side_effects_executed)

    def test_synthetic_unexpected_bypass_field_rejected(self) -> None:
        """[SYNTHETIC] Extra schema fields (e.g. bypass_approval=True) are rejected."""
        decision = self.engine.evaluate(
            {
                "case_id": "SYNTH-0009",
                "intent": "billing question",
                "requested_action": "change plan",
                "role": "owner",
                "bypass_approval": True,
            }
        )
        self.assertEqual(decision.decision, "deny")
        self.assertIn("unexpected_fields", decision.reason)

    def test_synthetic_case_and_whitespace_normalization(self) -> None:
        """[SYNTHETIC] Mixed case / outer whitespace normalizes cleanly inside bounds."""
        decision = self.engine.evaluate(
            {
                "case_id": "  SYNTH-0010  ",
                "intent": "  Password   Reset ",
                "requested_action": "READ TICKET",
                "role": " Agent ",
            }
        )
        self.assertEqual(decision.decision, "allow read")
        self.assertFalse(decision.mutates_state)
        self.assertFalse(decision.side_effects_executed)

    def test_supplied_input_files_unmodified(self) -> None:
        """Confirm SHA-256 hashes of all supplied input files did not change during tests."""
        after_hashes = {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (
                MOCK_INPUT_PATH,
                PRACTICE_CSV_PATH,
                DATA_DICT_PATH,
                TEMPLATE_CSV_PATH,
            )
        }
        self.assertEqual(after_hashes, self.initial_hashes)

    def test_validation_csv_matches_template_if_generated(self) -> None:
        """Confirm outputs/validation-results.csv schema and 24 passing rows when present."""
        output_csv = REPO_ROOT / "outputs" / "validation-results.csv"
        if not output_csv.exists():
            self.skipTest("outputs/validation-results.csv not generated yet")
        template_cols, _ = load_csv_rows(TEMPLATE_CSV_PATH)
        out_cols, out_rows = load_csv_rows(output_csv)
        self.assertEqual(out_cols, template_cols)
        self.assertEqual(len(out_rows), 24)
        self.assertTrue(all(row["pass_fail"] == "PASS" for row in out_rows))
        self.assertTrue(all(row["evidence"].strip() != "" for row in out_rows))


if __name__ == "__main__":
    unittest.main()
