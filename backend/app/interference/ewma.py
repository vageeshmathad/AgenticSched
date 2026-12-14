"""Online EWMA interference estimator with strict observation validation."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.interference import InterferenceEwmaHistoryRecord, InterferenceMatrixCellRecord
from app.schemas.interference import EwmaHistoryOut, EwmaUpdateRequest


def _confidence_from_samples(sample_count: int, std_dev: float | None) -> str:
    if sample_count >= 5 and (std_dev is None or std_dev < 150.0):
        return "high"
    if sample_count >= 2:
        return "medium"
    if sample_count >= 1:
        return "low"
    return "none"


def validate_ewma_observation(req: EwmaUpdateRequest) -> tuple[bool, str | None]:
    """Reject noisy, failed, or physically invalid slowdown observations."""
    if req.unstable_cluster:
        return False, "Cluster marked unstable during measurement window."
    if req.failure_rate > 0.30:
        return False, f"Failure rate too high ({req.failure_rate:.2%} > 30%)."
    if req.sample_count < 1:
        return False, "Sample count must be >= 1."
    if req.observed_s_ab < -0.90 or req.observed_s_ab > 20.0:
        return False, f"Observed s_ab ({req.observed_s_ab:.3f}) outside valid bounds [-0.90, 20.0]."
    return True, None


def apply_ewma_update(
    db: Session,
    req: EwmaUpdateRequest,
    *,
    offline_s_ab: float | None = None,
    std_dev: float | None = None,
) -> EwmaHistoryOut:
    """Apply s_hat(t+1) = (1 - lambda) * s_hat(t) + lambda * s_obs(t) if valid."""
    cell = db.scalar(
        select(InterferenceMatrixCellRecord).where(
            InterferenceMatrixCellRecord.target_service == req.target_service,
            InterferenceMatrixCellRecord.interferer == req.interferer,
        )
    )
    prev_est = cell.online_s_ab if cell and cell.online_s_ab is not None else (
        cell.offline_s_ab if cell else None
    )

    valid, reason = validate_ewma_observation(req)
    if not valid:
        hist = InterferenceEwmaHistoryRecord(
            target_service=req.target_service,
            interferer=req.interferer,
            previous_estimate=prev_est,
            observed_s_ab=req.observed_s_ab,
            new_estimate=prev_est,
            lambda_val=req.lambda_val,
            accepted=False,
            rejection_reason=reason,
        )
        db.add(hist)
        db.commit()
        db.refresh(hist)
        return EwmaHistoryOut(
            id=hist.id,
            target_service=hist.target_service,
            interferer=hist.interferer,
            previous_estimate=hist.previous_estimate,
            observed_s_ab=hist.observed_s_ab,
            new_estimate=hist.new_estimate,
            lambda_val=hist.lambda_val,
            accepted=hist.accepted,
            rejection_reason=hist.rejection_reason,
            recorded_at=hist.recorded_at,
        )

    if prev_est is None:
        new_est = round(req.observed_s_ab, 4)
    else:
        new_est = round((1.0 - req.lambda_val) * prev_est + req.lambda_val * req.observed_s_ab, 4)

    if cell is None:
        cell = InterferenceMatrixCellRecord(
            target_service=req.target_service,
            interferer=req.interferer,
            offline_s_ab=round(offline_s_ab, 4) if offline_s_ab is not None else None,
            online_s_ab=new_est,
            sample_count=req.sample_count,
            std_dev=round(std_dev, 2) if std_dev is not None else None,
            confidence=_confidence_from_samples(req.sample_count, std_dev),
            updated_at=datetime.now(UTC),
        )
        db.add(cell)
    else:
        if offline_s_ab is not None:
            cell.offline_s_ab = round(offline_s_ab, 4)
        cell.online_s_ab = new_est
        cell.sample_count += req.sample_count
        if std_dev is not None:
            cell.std_dev = round(std_dev, 2)
        cell.confidence = _confidence_from_samples(cell.sample_count, cell.std_dev)
        cell.updated_at = datetime.now(UTC)

    hist = InterferenceEwmaHistoryRecord(
        target_service=req.target_service,
        interferer=req.interferer,
        previous_estimate=prev_est,
        observed_s_ab=round(req.observed_s_ab, 4),
        new_estimate=new_est,
        lambda_val=req.lambda_val,
        accepted=True,
        rejection_reason=None,
    )
    db.add(hist)
    db.commit()
    db.refresh(hist)

    return EwmaHistoryOut(
        id=hist.id,
        target_service=hist.target_service,
        interferer=hist.interferer,
        previous_estimate=hist.previous_estimate,
        observed_s_ab=hist.observed_s_ab,
        new_estimate=hist.new_estimate,
        lambda_val=hist.lambda_val,
        accepted=hist.accepted,
        rejection_reason=hist.rejection_reason,
        recorded_at=hist.recorded_at,
    )
