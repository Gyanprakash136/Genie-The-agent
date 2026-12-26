"""Phase 07 unit tests for confirmation credentials, fingerprints, state machine, and thresholds."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.infrastructure.database.enums import ApprovalStage, ChallengeStatus
from app.modules.checkout.approval import validate_challenge_transition, validate_stage_transition
from app.modules.checkout.confirmation import (
    CONFIRMATION_PREFIX,
    HIGH_VALUE_THRESHOLD_PAISE,
    compute_snapshot_fingerprint,
    generate_confirmation_secret,
    hash_confirmation_secret,
    requires_additional_approval,
)
from app.modules.checkout.exceptions import (
    ApprovalDeclinedError,
    ApprovalExpiredError,
    ConfirmationAlreadyUsedError,
    ConfirmationInvalidatedError,
)
from app.modules.checkout.service import CheckoutService


@pytest.mark.asyncio
async def test_declining_approved_challenge_invalidates_confirmation() -> None:
    user_id, challenge_id, confirmation_id = (uuid.uuid4() for _ in range(3))
    challenge = SimpleNamespace(
        id=challenge_id,
        user_id=user_id,
        confirmation_id=confirmation_id,
        status=ChallengeStatus.APPROVED.value,
        resolved_at=None,
    )
    confirmation = SimpleNamespace(
        id=confirmation_id,
        consumed_at=None,
        invalidated_at=None,
        approval_stage=ApprovalStage.SECOND_APPROVED.value,
    )
    service = CheckoutService.__new__(CheckoutService)
    service._cart_repo = SimpleNamespace(lock_user_row=AsyncMock())
    service._checkout_repo = SimpleNamespace(
        get_challenge_by_id=AsyncMock(return_value=challenge),
        get_confirmation_by_id=AsyncMock(return_value=confirmation),
        record_approval_event=AsyncMock(),
        record_audit_log=AsyncMock(),
    )
    service._session = SimpleNamespace(commit=AsyncMock())
    result = await service.decline_challenge(
        principal=SimpleNamespace(user_id=user_id),
        challenge_id=challenge_id,
    )
    assert result.status == ChallengeStatus.REJECTED.value
    assert confirmation.approval_stage == ApprovalStage.INVALIDATED.value
    assert confirmation.invalidated_at is not None
    service._session.commit.assert_awaited_once()


@pytest.mark.unit
def test_confirmation_secret_generation_and_digest() -> None:
    s1 = generate_confirmation_secret()
    s2 = generate_confirmation_secret()
    assert s1.startswith(CONFIRMATION_PREFIX)
    assert s1 != s2
    assert len(s1) >= 48

    d1 = hash_confirmation_secret(s1)
    d2 = hash_confirmation_secret(s1)
    assert d1 == d2
    assert len(d1) == 64
    assert s1 not in d1


@pytest.mark.unit
def test_high_value_threshold_strict_boundaries() -> None:
    assert HIGH_VALUE_THRESHOLD_PAISE == 200_000
    assert requires_additional_approval(199_999) is False
    assert requires_additional_approval(200_000) is False
    assert requires_additional_approval(200_001) is True


@pytest.mark.unit
def test_canonical_snapshot_fingerprint_determinism_and_sensitivity() -> None:
    uid = uuid.uuid4()
    cid = uuid.uuid4()
    items_a = [
        {"dish_id": "D0002", "quantity": 1, "unit_price_paise": 15000, "line_total_paise": 15000},
        {"dish_id": "D0001", "quantity": 2, "unit_price_paise": 12000, "line_total_paise": 24000},
    ]
    items_b = list(reversed(items_a))
    loc = {"city": "Bengaluru", "latitude": 12.97, "longitude": 77.59, "source": "city_centroid"}
    restr_a = {"effective_diet": "veg", "restricted_allergens": ["peanut", "dairy"]}
    restr_b = {"effective_diet": "veg", "restricted_allergens": ["dairy", "peanut"]}

    fp1 = compute_snapshot_fingerprint(
        user_id=uid,
        cart_id=cid,
        cart_version=1,
        restaurant_id="R001",
        profile_version=1,
        constraint_version=1,
        items=items_a,
        total_paise=39000,
        currency="INR",
        delivery_location=loc,
        effective_restrictions=restr_a,
    )
    fp2 = compute_snapshot_fingerprint(
        user_id=uid,
        cart_id=cid,
        cart_version=1,
        restaurant_id="R001",
        profile_version=1,
        constraint_version=1,
        items=items_b,
        total_paise=39000,
        currency="INR",
        delivery_location=loc,
        effective_restrictions=restr_b,
    )
    assert fp1 == fp2

    # Price mutation changes fingerprint
    fp_price = compute_snapshot_fingerprint(
        user_id=uid,
        cart_id=cid,
        cart_version=1,
        restaurant_id="R001",
        profile_version=1,
        constraint_version=1,
        items=items_a,
        total_paise=39001,
        currency="INR",
        delivery_location=loc,
        effective_restrictions=restr_a,
    )
    assert fp_price != fp1


@pytest.mark.unit
def test_approval_stage_and_challenge_state_machines() -> None:
    validate_stage_transition(ApprovalStage.INITIAL_PENDING.value, ApprovalStage.CONSUMED)
    validate_stage_transition(
        ApprovalStage.INITIAL_PENDING.value, ApprovalStage.SECOND_APPROVAL_REQUIRED
    )
    validate_stage_transition(ApprovalStage.SECOND_APPROVED.value, ApprovalStage.CONSUMED)

    with pytest.raises(ConfirmationAlreadyUsedError):
        validate_stage_transition(ApprovalStage.CONSUMED.value, ApprovalStage.CONSUMED)

    with pytest.raises(ConfirmationInvalidatedError):
        validate_stage_transition(ApprovalStage.INVALIDATED.value, ApprovalStage.CONSUMED)

    with pytest.raises(ConfirmationInvalidatedError):
        validate_stage_transition(
            ApprovalStage.SECOND_APPROVAL_REQUIRED.value, ApprovalStage.CONSUMED
        )

    validate_challenge_transition(ChallengeStatus.PENDING.value, ChallengeStatus.APPROVED)
    validate_challenge_transition(ChallengeStatus.PENDING.value, ChallengeStatus.REJECTED)
    validate_challenge_transition(ChallengeStatus.APPROVED.value, ChallengeStatus.REJECTED)

    with pytest.raises(ApprovalDeclinedError):
        validate_challenge_transition(ChallengeStatus.REJECTED.value, ChallengeStatus.APPROVED)

    with pytest.raises(ApprovalExpiredError):
        validate_challenge_transition(ChallengeStatus.EXPIRED.value, ChallengeStatus.APPROVED)
