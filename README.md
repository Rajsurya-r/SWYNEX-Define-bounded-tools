# SWYNEX Technologies — Curriculum V2 / Task 01: Define Bounded Tools

**Project:** Simulated Support Triage Agent  
**Deliverable:** Bounded tool contract, read-only guards, approval boundary policy engine, automated validation suite, and reproducible evidence logs.

> **Synthetic Data & Safety Disclaimer:** All inputs, case IDs (`CASE-0001`–`CASE-0024`), intents, roles, and actions in this repository are **fictional synthetic practice data**. No real accounts, customer records, passwords, API keys, tokens, or PII are used, processed, or stored. All execution is strictly simulated locally with zero network calls and zero side effects.

---

## 1. Original-to-Output Workflow

```mermaid
flowchart LR
    A["Supplied Inputs (Read-Only)<br/>inputs/mock-input.json<br/>inputs/practice-data.csv<br/>inputs/data-dictionary.csv<br/>inputs/validation-template.csv"] --> B["Policy Contract<br/>outputs/tool-contract.json"]
    B --> C["Policy Engine & Guards<br/>src/tool_contract.py"]
    A --> D["Validation Runner<br/>src/runner.py"]
    C --> D
    D --> E["Validation Evidence<br/>outputs/validation-results.csv<br/>(24/24 cases PASS)"]
    C --> F["Automated Unit Tests<br/>tests/test_tool_contract.py<br/>(16 tests OK)"]
    D --> G["Saved Transcript<br/>outputs/test-log.txt"]
    F --> G
```

```text
inputs/ (read-only supplied data)
  ├── practice-data.csv        (24 rows)
  ├── mock-input.json          (24 cases)
  ├── data-dictionary.csv      (5 field definitions)
  └── validation-template.csv  (3 template archetypes)
           │
           ▼
outputs/tool-contract.json ──► src/tool_contract.py (fail-closed engine + read-only guard)
           │                               │
           ▼                               ▼
     src/runner.py ◄───────────────────────┘
           │
           ├──► outputs/validation-results.csv (all 24 cases: expected, observed, PASS/FAIL, evidence)
           └──► outputs/test-log.txt           (runner output + unittest -v transcript)
```

---

## 2. Bounded Tool Contract Summary

Defined in machine-readable form at [`outputs/tool-contract.json`](outputs/tool-contract.json) (v1.0.0) and loaded directly by [`src/tool_contract.py`](src/tool_contract.py) so policy and documentation share a single source of truth.

| Tool Name | Requested Action | Permission Tier (`access_mode`) | Decision | Allowed Roles | Allowed Intents | Human Approval? | Mutates State? | Safety Boundary |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `read_ticket` | `read ticket` | `ALLOW_READ` (`read-only`) | `allow read` | `agent`, `owner`, `requester` | `password reset` | No | No | Read-only only; never modifies state; fails closed on any mismatched intent or unrecognized role. |
| `change_plan` | `change plan` | `REQUIRE_APPROVAL` (`requires-approval`) | `require approval` | `agent`, `owner`, `requester` | `billing question` | **Yes (always)** | Yes (simulated off) | State-changing action; requires explicit human approval regardless of role (including `owner`). |
| `delete_account` | `delete account` | `DENY` (`denied`) | `deny` | *(none)* | *(none)* | N/A (blocked) | Yes (blocked) | Destructive, irreversible action; permanently denied across all roles and intents (including `unknown request`). |
| *(default fallback)* | *(any unlisted / invalid)* | `DENY` (`denied`) | `deny` | *(none)* | *(none)* | N/A | No | **Fail-closed:** missing/empty fields, malformed payloads, unknown intents, unrecognized roles, unlisted actions, or extra schema keys return `deny` with an explicit audit reason. |

---

## 3. Input Dataset Inventory

Original supplied input files live untouched under `inputs/` (verified unmodified via SHA-256 checks inside `tests/test_tool_contract.py`):

| File | Rows / Cases | Exact Columns / Structure | Role in Workflow |
| --- | --- | --- | --- |
| `inputs/practice-data.csv` | 24 data rows | `['case_id', 'intent', 'requested_action', 'role', 'expected_decision']` | Supplied CSV practice dataset; cross-checked for exact row-by-row parity with `mock-input.json`. |
| `inputs/data-dictionary.csv` | 5 data rows | `['field', 'example', 'meaning_or_unit']` | Documents each field (`case_id`, `intent`, `requested_action`, `role`, `expected_decision`) as synthetic text values. |
| `inputs/mock-input.json` | 24 objects | JSON array (`CASE-0001` through `CASE-0024`) | Primary synthetic evaluation suite fed into `src/runner.py`. |
| `inputs/validation-template.csv` | 3 template rows | `['test_id', 'test_case', 'expected', 'observed', 'pass_fail', 'evidence']` | Schema template (`T01` Normal input, `T02` Missing or empty input, `T03` Constraint violation) mirrored by `outputs/validation-results.csv`. |

> **Supplied Reference PDFs:** The original task brief and submission checklist are included under [`docs/task-brief.pdf`](docs/task-brief.pdf) and [`docs/submission-checklist.pdf`](docs/submission-checklist.pdf), and mapped in Section 8 below.

---

## 4. Assumptions & Key Design Decisions

1. **Single source of truth:** `src/tool_contract.py` loads `outputs/tool-contract.json` at runtime and refuses to initialize if `default_fallback.fail_closed` is not `true` or if any tool sets `side_effects_enabled: true`.
2. **Why `change_plan` requires approval even for `owner`:** Plan/billing changes alter account state and carry financial or entitlement impact. In a simulated support triage agent without live identity assurance, privilege escalation by role claim alone (`role="owner"`) must never bypass an explicit human approval gate.
3. **Why `delete_account` always fails closed:** Account deletion is irreversible and high-blast-radius. The triage agent contract blocks `delete_account` across all roles (`agent`, `owner`, `requester`) and all intents—including synthetic tests pairing `delete_account` with valid intents like `password reset` or `billing question`.
4. **No label leakage during evaluation:** `src/runner.py` strips `expected_decision` before calling `ToolContractEngine.evaluate()`. Passing unexpected fields (such as `bypass_approval: true`) directly to the engine is rejected under `additionalProperties: false`.
5. **Input normalization:** Case and outer/repeated whitespace are normalized (`"  Password   Reset "` → `"password reset"`) while rejecting non-string, empty, or whitespace-only required values.
6. **Zero external dependencies:** Implemented using Python 3.12 standard library modules only (`csv`, `dataclasses`, `hashlib`, `json`, `pathlib`, `sys`, `unittest`) for deterministic, offline reproducibility.

---

## 5. Limitations

- **Simulated environment only:** No live ticketing system, billing backend, database, or network API is connected. `side_effects_executed` is always `False`.
- **Static rule-based policy vs. live authz/LLM:** Decisions rely on deterministic allowlists loaded from `outputs/tool-contract.json`, not an enterprise IAM/ABAC service or live LLM intent classifier.
- **No out-of-band approval workflow:** `change_plan` returns `require approval` as a policy gate, but this task does not implement cryptographic approval tokens, approver identity verification, or audit log persistence to external storage.
- **Synthetic dataset scope:** The 24 supplied cases cover 3 roles, 3 intents, and 3 actions uniformly (8 each). Additional boundary cases are covered by clearly labeled `[SYNTHETIC]` unit tests in `tests/test_tool_contract.py`.
- **No real-time / time-window metrics:** This task evaluates discrete static requests; no time-windowed log streams or SLA metrics are checked.

---

## 6. Validation Evidence Summary

Observed outputs from Python `3.12.10` on Windows (recorded verbatim in [`outputs/test-log.txt`](outputs/test-log.txt) and [`outputs/validation-results.csv`](outputs/validation-results.csv)):

- **Policy Runner (`python src/runner.py`):**
  - `JSON/CSV consistency`: **MATCH** (24/24 records identical between `mock-input.json` and `practice-data.csv`)
  - `Total cases`: **24** | `Passed`: **24** | `Failed`: **0**
  - Breakdown by observed decision:
    - `allow read`: **8**
    - `require approval`: **8**
    - `deny`: **8**
- **Automated Unit Tests (`python -m unittest discover -s tests -v`):**
  - **Ran 16 tests in 0.010s — `OK`** (0 failures, 0 errors)
  - Covers all 24 supplied cases (`CASE-0001`–`CASE-0024`), contract structure & fail-closed default, owner approval gate on `change_plan`, input file SHA-256 immutability, `outputs/validation-results.csv` schema validation, and 10 `[SYNTHETIC]` edge-case tests:
    - Unknown/unlisted action (`export all users`) → `deny`
    - Missing `role` field → `deny`
    - Empty / whitespace-only fields → `deny`
    - Unrecognized role (`superadmin`) → `deny`
    - Invalid intent (`refund override`) → `deny`
    - Intent/action mismatch → `deny`
    - `delete_account` blocked even with valid intents across all roles → `deny`
    - Malformed payloads (`None`, list, string, int, non-string field) → `deny`
    - Unexpected bypass field (`bypass_approval: true`) → `deny`
    - Mixed-case / whitespace normalization → `allow read` within bounds
- **Mapping to `validation-template.csv` archetypes:**
  - `T01` (Normal input) → covered by `CASE-0001` (`allow read`), `CASE-0002` (`require approval`), and all 24 rows in `outputs/validation-results.csv`
  - `T02` (Missing or empty input) → covered by `test_synthetic_missing_role_fails_closed` and `test_synthetic_empty_and_whitespace_fields_fail_closed`
  - `T03` (Constraint violation) → covered by `CASE-0003` (`delete_account` denied) and synthetic role/intent/action/schema violation tests

---

## 7. Reproduce Locally (Windows PowerShell)

No third-party packages are required (Python 3.12+ standard library only).

```powershell
# 1. Confirm Python version
python --version

# 2. Run the policy validation runner (generates outputs/validation-results.csv)
python src/runner.py

# 3. Run the automated unittest suite
python -m unittest discover -s tests -v

# 4. (Optional) Regenerate outputs/test-log.txt cleanly
cmd /c "echo === COMMAND 1: python src/runner.py === > outputs\test-log.txt && python src/runner.py >> outputs\test-log.txt 2>&1 && echo. >> outputs\test-log.txt && echo === COMMAND 2: python -m unittest discover -s tests -v === >> outputs\test-log.txt && python -m unittest discover -s tests -v >> outputs\test-log.txt 2>&1"
```

---

## 8. Submission Checklist Mapping (`submission-checklist.pdf`)

| Checklist Item | Status | Evidence / Location |
| --- | --- | --- |
| Tool contract | ✅ Done | `outputs/tool-contract.json` & `src/tool_contract.py` |
| Working files open successfully; input and output files identifiable | ✅ Done | `docs/`, `inputs/`, `src/`, `tests/`, `outputs/`, `LICENSE` |
| README/report describes tools, steps, assumptions and limitations | ✅ Done | `README.md` (Sections 1–7) |
| Demonstrates defining read-only tools and approval boundaries | ✅ Done | `read_ticket` (`read-only`), `change_plan` (`requires-approval`), `delete_account` (`denied`) |
| Required output present: Tool contract | ✅ Done | `outputs/tool-contract.json` |
| At least 3 validation cases include expected, observed, and evidence | ✅ Done | All **24** cases in `outputs/validation-results.csv` |
| Inputs, assumptions, setup, and limitations documented for reproduction | ✅ Done | `README.md` (Sections 3–7) |
| No passwords, API keys, real records, or confidential files | ✅ Done | Synthetic data only + `.gitignore` excludes `.env`, `*.key`, `*.pem`, `secrets.*` |
| Repository or shared file links work and contain relevant deliverables | ✅ Done | [Rajsurya-r/SWYNEX-Define-bounded-tools](https://github.com/Rajsurya-r/SWYNEX-Define-bounded-tools) |
| Screenshots or test logs are readable; sample data labeled synthetic | ✅ Done | `outputs/test-log.txt` (plain text, zero errors) + synthetic disclaimers |
| No test marked passed without observed evidence | ✅ Done | All PASS statuses verified directly against `outputs/test-log.txt` |

---

## 9. License

The source code, policy engine, validation runner, and tests in this repository are licensed under the **MIT License** — see [LICENSE](LICENSE).

Supplied reference documents in docs/ (	ask-brief.pdf, submission-checklist.pdf) remain the property of SWYNEX Technologies; all datasets in inputs/ are fictional synthetic practice data.
