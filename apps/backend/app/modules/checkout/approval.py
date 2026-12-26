"""Explicit state machine transitions for checkout confirmations and approval challenges."""

from __future__ import annotations

from app.infrastructure.database.enums import ApprovalStage, ChallengeStatus
from app.modules.checkout.exceptions import (
    ApprovalDeclinedError,
    ApprovalExpiredError,
    ConfirmationAlreadyUsedError,
    ConfirmationInvalidatedError,
)

ALLOWED_STAGE_TRANSITIONS: dict[ApprovalStage, frozenset[ApprovalStage]] = {
    ApprovalStage.INITIAL_PENDING: frozenset(
        {
            ApprovalStage.FIRST_APPROVED,
            ApprovalStage.SECOND_APPROVAL_REQUIRED,
            ApprovalStage.CONSUMED,
            ApprovalStage.INVALIDATED,
            ApprovalStage.EXPIRED,
        }
    ),
    ApprovalStage.FIRST_APPROVED: frozenset(
        {
            ApprovalStage.SECOND_APPROVAL_REQUIRED,
            ApprovalStage.CONSUMED,
            ApprovalStage.INVALIDATED,
            ApprovalStage.EXPIRED,
        }
    ),
    ApprovalStage.SECOND_APPROVAL_REQUIRED: frozenset(
        {
            ApprovalStage.SECOND_APPROVED,
            ApprovalStage.INVALIDATED,
            ApprovalStage.EXPIRED,
        }
    ),
    ApprovalStage.SECOND_APPROVED: frozenset(
        {
            ApprovalStage.CONSUMED,
            ApprovalStage.INVALIDATED,
            ApprovalStage.EXPIRED,
        }
    ),
    ApprovalStage.CONSUMED: frozenset(),
    ApprovalStage.INVALIDATED: frozenset(),
    ApprovalStage.EXPIRED: frozenset(),
}

ALLOWED_CHALLENGE_TRANSITIONS: dict[ChallengeStatus, frozenset[ChallengeStatus]] = {
    ChallengeStatus.PENDING: frozenset(
        {
            ChallengeStatus.APPROVED,
            ChallengeStatus.REJECTED,
            ChallengeStatus.EXPIRED,
            ChallengeStatus.INVALIDATED,
        }
    ),
    ChallengeStatus.APPROVED: frozenset({ChallengeStatus.REJECTED}),
    ChallengeStatus.REJECTED: frozenset(),
    ChallengeStatus.EXPIRED: frozenset(),
    ChallengeStatus.INVALIDATED: frozenset(),
}


def validate_stage_transition(current: str, target: ApprovalStage) -> None:
    """Ensure a confirmation approval_stage transition is permitted."""
    current_stage = ApprovalStage(current)
    if current_stage == ApprovalStage.CONSUMED:
        raise ConfirmationAlreadyUsedError()
    if current_stage == ApprovalStage.INVALIDATED:
        raise ConfirmationInvalidatedError()
    if target not in ALLOWED_STAGE_TRANSITIONS[current_stage]:
        raise ConfirmationInvalidatedError(
            f"Transition from {current_stage.value} to {target.value} is not permitted."
        )


def validate_challenge_transition(current: str, target: ChallengeStatus) -> None:
    """Ensure an authorization challenge status transition is permitted."""
    current_status = ChallengeStatus(current)
    if current_status == ChallengeStatus.REJECTED:
        raise ApprovalDeclinedError()
    if current_status == ChallengeStatus.EXPIRED:
        raise ApprovalExpiredError()
    if current_status == ChallengeStatus.INVALIDATED:
        raise ConfirmationInvalidatedError("The associated approval challenge was invalidated.")
    if target not in ALLOWED_CHALLENGE_TRANSITIONS[current_status]:
        raise ConfirmationInvalidatedError(
            f"Challenge transition from {current_status.value} to {target.value} is not permitted."
        )
