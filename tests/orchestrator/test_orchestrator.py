"""Orchestrator Workflow Tests (C1-C4)

Validate orchestrator workflows (case-keycite, statute-workflow, regulation-workflow)
that coordinate multiple sub-workflows. A failure here causes cascading failures downstream.

Requires 'orchestrator' section in settings.yaml for the target environment.
"""
from __future__ import annotations

import json

import pytest
import requests as http_requests

from vars_smoke.clients.aws_client import AWSClient

pytestmark = [pytest.mark.must_have, pytest.mark.run(order=2)]


# ---------------------------------------------------------------------------
# C1 — Novus API is reachable and returns Practice Area GUIDs
# ---------------------------------------------------------------------------

def test_c1_novus_api_reachable(orchestrator_settings: dict) -> None:
    """HTTP GET to Novus endpoint; assert 200 response containing a non-empty GUID list."""
    endpoint = orchestrator_settings.get("novus_endpoint", "")
    if not endpoint:
        pytest.skip("orchestrator.novus_endpoint not configured in settings.yaml")

    try:
        resp = http_requests.get(endpoint, timeout=15)
    except Exception as exc:
        pytest.fail(f"Novus API unreachable at {endpoint}: {exc}")

    assert resp.status_code == 200, (
        f"Novus API returned HTTP {resp.status_code} (expected 200). URL: {endpoint}"
    )

    try:
        data = resp.json()
    except ValueError:
        pytest.fail(f"Novus API response is not valid JSON. Body: {resp.text[:500]}")

    guids = data if isinstance(data, list) else data.get("guids") or data.get("practiceAreaGuids") or []
    assert guids, (
        f"Novus API returned an empty GUID list. Response body: {resp.text[:500]}"
    )


# ---------------------------------------------------------------------------
# C2 — case-keycite sub-workflows receive correct input parameters
# ---------------------------------------------------------------------------

def test_c2_case_keycite_subworkflows_receive_correct_input(
    aws_client: AWSClient, orchestrator_settings: dict
) -> None:
    """
    Inspect case-keycite Step Functions state machine definition to confirm that
    runDatetime and correlationId are forwarded to Case Metadata and Case Passage
    child state machine invocations.
    """
    sfn_cfg = orchestrator_settings.get("step_functions", {})
    metadata_arn = sfn_cfg.get("case_keycite_metadata_arn", "")
    passage_arn = sfn_cfg.get("case_keycite_passage_arn", "")

    if not metadata_arn and not passage_arn:
        pytest.skip(
            "orchestrator.step_functions.case_keycite_metadata_arn / "
            "case_keycite_passage_arn not configured in settings.yaml"
        )

    required_input_fields = {"runDatetime", "correlationId"}
    errors = []

    for label, arn in (("case_keycite_metadata", metadata_arn), ("case_keycite_passage", passage_arn)):
        if not arn:
            continue
        try:
            resp = aws_client.sfn_describe_state_machine(arn)
            definition = json.loads(resp["definition"])
        except Exception as exc:
            errors.append(f"{label}: failed to describe state machine — {exc}")
            continue

        definition_str = json.dumps(definition)
        missing_fields = [f for f in required_input_fields if f not in definition_str]
        if missing_fields:
            errors.append(
                f"{label} ({arn}): state machine definition does not reference "
                f"required input field(s): {missing_fields}"
            )

    assert not errors, "case-keycite sub-workflow input validation failed:\n" + "\n".join(errors)


# ---------------------------------------------------------------------------
# C3 — statute-workflow sub-workflows trigger correctly
# ---------------------------------------------------------------------------

def test_c3_statute_workflow_subworkflows_trigger(
    aws_client: AWSClient, orchestrator_settings: dict
) -> None:
    """
    Verify Statute Passage and Statute Metadata Step Functions state machines
    exist, are ACTIVE, and their ARNs are correctly configured.
    """
    sfn_cfg = orchestrator_settings.get("step_functions", {})
    arns = {
        "statute_passage": sfn_cfg.get("statute_passage_arn", ""),
        "statute_metadata": sfn_cfg.get("statute_metadata_arn", ""),
    }

    configured = {k: v for k, v in arns.items() if v}
    if not configured:
        pytest.skip(
            "orchestrator.step_functions.statute_passage_arn / statute_metadata_arn "
            "not configured in settings.yaml"
        )

    errors = []
    for label, arn in configured.items():
        try:
            resp = aws_client.sfn_describe_state_machine(arn)
            status = resp.get("status", "")
            if status != "ACTIVE":
                errors.append(f"{label} ({arn}): state machine is not ACTIVE (status: {status})")
        except Exception as exc:
            errors.append(f"{label} ({arn}): {exc}")

    assert not errors, "statute-workflow state machine validation failed:\n" + "\n".join(errors)


# ---------------------------------------------------------------------------
# C4 — regulation-workflow sub-workflows trigger correctly
# ---------------------------------------------------------------------------

def test_c4_regulation_workflow_subworkflows_trigger(
    aws_client: AWSClient, orchestrator_settings: dict
) -> None:
    """
    Verify Regulation Passage and Regulation Metadata Step Functions state machines
    exist, are ACTIVE, and their ARNs are correctly configured.
    """
    sfn_cfg = orchestrator_settings.get("step_functions", {})
    arns = {
        "regulation_passage": sfn_cfg.get("regulation_passage_arn", ""),
        "regulation_metadata": sfn_cfg.get("regulation_metadata_arn", ""),
    }

    configured = {k: v for k, v in arns.items() if v}
    if not configured:
        pytest.skip(
            "orchestrator.step_functions.regulation_passage_arn / regulation_metadata_arn "
            "not configured in settings.yaml"
        )

    errors = []
    for label, arn in configured.items():
        try:
            resp = aws_client.sfn_describe_state_machine(arn)
            status = resp.get("status", "")
            if status != "ACTIVE":
                errors.append(f"{label} ({arn}): state machine is not ACTIVE (status: {status})")
        except Exception as exc:
            errors.append(f"{label} ({arn}): {exc}")

    assert not errors, "regulation-workflow state machine validation failed:\n" + "\n".join(errors)
