from typing import Any

from src.modules.validation.validation_models import (
    ValidationIssue,
    ValidationReport
)


def has_reviewable_data(payload: dict[str, Any]) -> bool:

    extracted_data = payload.get("extracted_data")

    return isinstance(extracted_data, dict) and bool(extracted_data)


def get_correction_attempt(payload: dict[str, Any]) -> int:

    correction_attempt = payload.get("correction_attempt", 0)

    if (
        not isinstance(correction_attempt, int)
        or isinstance(correction_attempt, bool)
        or correction_attempt < 0
    ):
        return 0

    return correction_attempt


def can_be_corrected(payload: dict[str, Any]) -> bool:

    storage_key = payload.get("storage_key")

    return (
        has_reviewable_data(payload)
        and isinstance(storage_key, str)
        and bool(storage_key)
    )


def build_system_report(
    payload: dict[str, Any],
    reason_code: str,
    reason: str
) -> dict[str, Any]:
    """
    Build a failed validation report holding a single system issue,
    used when no real validation findings exist.
    """

    return ValidationReport(
        status="failed",
        issues=[
            ValidationIssue(
                field="invoice",
                code=reason_code,
                message=reason,
                severity="error",
                source="system"
            )
        ],
        correction_attempt=get_correction_attempt(payload)
    ).model_dump(mode="json")


def build_validation_failure_payload(
    payload: dict[str, Any],
    reason_code: str,
    reason: str,
    error: Exception | None = None
) -> dict[str, Any] | None:
    """
    Build the payload of a "validation.failed" event for an invoice
    whose automatic validation could not be completed.

    A technical validation error is handled like a failed validation:
    the invoice is sent to the Correction module, not to a human
    reviewer. Returns None when the invoice cannot be corrected
    automatically (no invoice data or no stored document); the caller
    must then escalate it to manual review instead.
    """

    if not can_be_corrected(payload):
        return None

    failure_payload = {
        **payload,
        "validation_report": build_system_report(
            payload=payload,
            reason_code=reason_code,
            reason=reason
        )
    }

    if error is not None:
        failure_payload["validation_error_type"] = (
            type(error).__name__
        )

    return failure_payload


def build_escalation_payload(
    payload: dict[str, Any],
    stage: str,
    reason_code: str,
    reason: str,
    error: Exception | None = None
) -> dict[str, Any] | None:
    """
    Build the payload of a "validation.escalated" event for an
    invoice that automation could not process.

    The invoice is handed over to a human reviewer, who can approve
    it, correct it or reject it. Returns None when the payload holds
    no invoice data a reviewer could work with; the caller must then
    publish its regular terminal failure event instead.
    """

    if not has_reviewable_data(payload):
        return None

    escalation_payload = {
        **payload,
        "escalation_stage": stage,
        "escalation_reason_code": reason_code,
        "escalation_reason": reason
    }

    if error is not None:
        escalation_payload["escalation_error_type"] = (
            type(error).__name__
        )

    # Keep real validation findings when they exist (correction
    # failure). Otherwise explain to the reviewer why none exist.
    if not isinstance(payload.get("validation_report"), dict):

        escalation_payload["validation_report"] = build_system_report(
            payload=payload,
            reason_code=reason_code,
            reason=reason
        )

    return escalation_payload
