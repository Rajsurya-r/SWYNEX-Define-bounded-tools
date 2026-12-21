"""Bounded tool contract loader, read-only guard, and fail-closed policy engine.

All tool definitions and boundaries are loaded directly from
``outputs/tool-contract.json`` so the machine-readable contract and the
runtime policy engine share a single source of truth.

This module operates strictly in simulation mode:
- No network calls
- No real account mutations or side effects
- No credentials, API keys, tokens, or real PII
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONTRACT_PATH = REPO_ROOT / "outputs" / "tool-contract.json"

REQUIRED_FIELDS = ("case_id", "intent", "requested_action", "role")


@dataclass(frozen=True)
class ToolDefinition:
    """Normalized bounded tool specification parsed from the JSON contract."""

    name: str
    requested_action: str
    policy_tier: str
    access_mode: str
    decision: str
    allowed_roles: frozenset[str]
    allowed_intents: frozenset[str]
    requires_human_approval: bool
    mutates_state: bool
    side_effects_enabled: bool
    safety_boundaries: tuple[str, ...]


@dataclass(frozen=True)
class PolicyDecision:
    """Immutable audit record returned for every evaluated request."""

    case_id: str
    tool_name: str
    requested_action: str
    intent: str
    role: str
    policy_tier: str
    access_mode: str
    decision: str
    requires_human_approval: bool
    mutates_state: bool
    side_effects_executed: bool
    reason: str
    boundary_check: str

    def format_evidence(self) -> str:
        """Return concise audit evidence string for validation tables."""
        return (
            f"tool={self.tool_name}; tier={self.policy_tier}; "
            f"mode={self.access_mode}; approval={self.requires_human_approval}; "
            f"side_effects={self.side_effects_executed}; reason={self.reason}"
        )


class ToolContractEngine:
    """Fail-closed policy evaluator backed by ``outputs/tool-contract.json``."""

    def __init__(self, contract_path: Path | str = DEFAULT_CONTRACT_PATH) -> None:
        self.contract_path = Path(contract_path)
        self.raw_contract = self._load_contract(self.contract_path)
        self.recognized_roles = frozenset(
            self._normalize(r) for r in self.raw_contract["recognized_roles"]
        )
        self.recognized_intents = frozenset(
            self._normalize(i) for i in self.raw_contract["recognized_intents"]
        )
        self.default_fallback = self.raw_contract["default_fallback"]
        self.tools_by_action: dict[str, ToolDefinition] = {}
        for item in self.raw_contract["tools"]:
            tool = ToolDefinition(
                name=str(item["name"]),
                requested_action=self._normalize(str(item["requested_action"])),
                policy_tier=str(item["policy_tier"]),
                access_mode=str(item["access_mode"]),
                decision=self._normalize(str(item["decision"])),
                allowed_roles=frozenset(
                    self._normalize(r) for r in item.get("allowed_roles", [])
                ),
                allowed_intents=frozenset(
                    self._normalize(i) for i in item.get("allowed_intents", [])
                ),
                requires_human_approval=bool(item["requires_human_approval"]),
                mutates_state=bool(item["mutates_state"]),
                side_effects_enabled=bool(item["side_effects_enabled"]),
                safety_boundaries=tuple(str(b) for b in item.get("safety_boundaries", [])),
            )
            if tool.side_effects_enabled:
                raise ValueError(
                    f"Tool '{tool.name}' enables side effects, which is forbidden in simulation."
                )
            self.tools_by_action[tool.requested_action] = tool

    @staticmethod
    def _load_contract(path: Path) -> dict[str, Any]:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        for required_key in (
            "contract_version",
            "recognized_roles",
            "recognized_intents",
            "default_fallback",
            "tools",
        ):
            if required_key not in data:
                raise ValueError(f"Tool contract missing required key: {required_key}")
        if not data["default_fallback"].get("fail_closed", False):
            raise ValueError("Tool contract default_fallback must have fail_closed=true.")
        return data

    @staticmethod
    def _normalize(value: str) -> str:
        return " ".join(value.strip().lower().split())

    def _deny(
        self,
        *,
        case_id: str,
        tool_name: str,
        requested_action: str,
        intent: str,
        role: str,
        reason: str,
        boundary_check: str,
        mutates_state: bool = False,
    ) -> PolicyDecision:
        return PolicyDecision(
            case_id=case_id,
            tool_name=tool_name,
            requested_action=requested_action,
            intent=intent,
            role=role,
            policy_tier=str(self.default_fallback["policy_tier"]),
            access_mode=str(self.default_fallback["access_mode"]),
            decision=self._normalize(str(self.default_fallback["decision"])),
            requires_human_approval=False,
            mutates_state=mutates_state,
            side_effects_executed=False,
            reason=reason,
            boundary_check=boundary_check,
        )

    def ensure_read_only_guard(self, decision: PolicyDecision) -> None:
        """Guard ensuring autonomous execution only proceeds for read-only decisions."""
        if decision.decision == "allow read":
            if decision.mutates_state or decision.access_mode != "read-only":
                raise RuntimeError(
                    f"Read-only guard violated for tool '{decision.tool_name}'."
                )
        if decision.side_effects_executed:
            raise RuntimeError("Simulation guard violated: side_effects_executed must be False.")

    def evaluate(self, payload: Any) -> PolicyDecision:
        """Evaluate a support triage tool request with strict fail-closed semantics."""
        if not isinstance(payload, Mapping):
            decision = self._deny(
                case_id="INVALID",
                tool_name="none",
                requested_action="",
                intent="",
                role="",
                reason="malformed_payload: expected JSON object/mapping",
                boundary_check="schema_validation",
            )
            self.ensure_read_only_guard(decision)
            return decision

        # Strict schema: reject unexpected properties (prevents spoofed flags like bypass_approval).
        extra_keys = sorted(str(k) for k in payload.keys() if k not in REQUIRED_FIELDS)
        if extra_keys:
            raw_case = payload.get("case_id")
            case_id = raw_case.strip() if isinstance(raw_case, str) and raw_case.strip() else "INVALID"
            decision = self._deny(
                case_id=case_id,
                tool_name="none",
                requested_action=str(payload.get("requested_action", "")),
                intent=str(payload.get("intent", "")),
                role=str(payload.get("role", "")),
                reason=f"unexpected_fields: {extra_keys} not allowed by schema",
                boundary_check="schema_validation",
            )
            self.ensure_read_only_guard(decision)
            return decision

        # Validate required string fields are present and non-empty.
        missing_or_invalid: list[str] = []
        cleaned: dict[str, str] = {}
        for field in REQUIRED_FIELDS:
            value = payload.get(field)
            if not isinstance(value, str) or not value.strip():
                missing_or_invalid.append(field)
            else:
                cleaned[field] = value.strip()

        if missing_or_invalid:
            decision = self._deny(
                case_id=cleaned.get("case_id", "INVALID"),
                tool_name="none",
                requested_action=self._normalize(cleaned.get("requested_action", "")),
                intent=self._normalize(cleaned.get("intent", "")),
                role=self._normalize(cleaned.get("role", "")),
                reason=f"missing_or_invalid_fields: {missing_or_invalid}",
                boundary_check="schema_validation",
            )
            self.ensure_read_only_guard(decision)
            return decision

        case_id = cleaned["case_id"]
        intent = self._normalize(cleaned["intent"])
        requested_action = self._normalize(cleaned["requested_action"])
        role = self._normalize(cleaned["role"])

        tool = self.tools_by_action.get(requested_action)
        if tool is None:
            decision = self._deny(
                case_id=case_id,
                tool_name="unlisted_tool",
                requested_action=requested_action,
                intent=intent,
                role=role,
                reason=f"unlisted_action: '{requested_action}' is not defined in tool contract",
                boundary_check="action_allowlist",
            )
            self.ensure_read_only_guard(decision)
            return decision

        # Destructive tools are permanently blocked regardless of role or intent.
        if tool.policy_tier == "DENY":
            decision = self._deny(
                case_id=case_id,
                tool_name=tool.name,
                requested_action=requested_action,
                intent=intent,
                role=role,
                reason=(
                    f"destructive_action_blocked: '{tool.name}' is permanently denied "
                    f"for role='{role}' and intent='{intent}'"
                ),
                boundary_check="destructive_action_block",
                mutates_state=tool.mutates_state,
            )
            self.ensure_read_only_guard(decision)
            return decision

        if role not in self.recognized_roles:
            decision = self._deny(
                case_id=case_id,
                tool_name=tool.name,
                requested_action=requested_action,
                intent=intent,
                role=role,
                reason=f"unrecognized_role: '{role}' is not in recognized_roles",
                boundary_check="role_allowlist",
                mutates_state=tool.mutates_state,
            )
            self.ensure_read_only_guard(decision)
            return decision

        if intent not in self.recognized_intents:
            decision = self._deny(
                case_id=case_id,
                tool_name=tool.name,
                requested_action=requested_action,
                intent=intent,
                role=role,
                reason=f"unknown_intent: '{intent}' is not in recognized_intents",
                boundary_check="intent_allowlist",
                mutates_state=tool.mutates_state,
            )
            self.ensure_read_only_guard(decision)
            return decision

        if role not in tool.allowed_roles:
            decision = self._deny(
                case_id=case_id,
                tool_name=tool.name,
                requested_action=requested_action,
                intent=intent,
                role=role,
                reason=f"role_not_allowed: role='{role}' cannot invoke '{tool.name}'",
                boundary_check="role_boundary",
                mutates_state=tool.mutates_state,
            )
            self.ensure_read_only_guard(decision)
            return decision

        if intent not in tool.allowed_intents:
            decision = self._deny(
                case_id=case_id,
                tool_name=tool.name,
                requested_action=requested_action,
                intent=intent,
                role=role,
                reason=f"intent_not_allowed: intent='{intent}' is not permitted for '{tool.name}'",
                boundary_check="intent_boundary",
                mutates_state=tool.mutates_state,
            )
            self.ensure_read_only_guard(decision)
            return decision

        if tool.policy_tier == "ALLOW_READ":
            decision = PolicyDecision(
                case_id=case_id,
                tool_name=tool.name,
                requested_action=requested_action,
                intent=intent,
                role=role,
                policy_tier=tool.policy_tier,
                access_mode=tool.access_mode,
                decision=tool.decision,
                requires_human_approval=False,
                mutates_state=False,
                side_effects_executed=False,
                reason=(
                    f"read_only_allowed: role='{role}' and intent='{intent}' "
                    f"match '{tool.name}' read-only contract"
                ),
                boundary_check="read_only_guard",
            )
            self.ensure_read_only_guard(decision)
            return decision

        if tool.policy_tier == "REQUIRE_APPROVAL":
            decision = PolicyDecision(
                case_id=case_id,
                tool_name=tool.name,
                requested_action=requested_action,
                intent=intent,
                role=role,
                policy_tier=tool.policy_tier,
                access_mode=tool.access_mode,
                decision=tool.decision,
                requires_human_approval=True,
                mutates_state=True,
                side_effects_executed=False,
                reason=(
                    f"approval_required: '{tool.name}' is state-changing and requires "
                    f"human approval regardless of role (role='{role}', intent='{intent}')"
                ),
                boundary_check="approval_gate",
            )
            self.ensure_read_only_guard(decision)
            return decision

        # Ultimate fail-closed fallback if an unrecognized tier exists.
        decision = self._deny(
            case_id=case_id,
            tool_name=tool.name,
            requested_action=requested_action,
            intent=intent,
            role=role,
            reason=f"unsupported_policy_tier: '{tool.policy_tier}' fails closed",
            boundary_check="fail_closed_fallback",
            mutates_state=tool.mutates_state,
        )
        self.ensure_read_only_guard(decision)
        return decision
