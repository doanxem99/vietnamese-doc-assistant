from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from apps.api.config import Settings
from apps.api.dependencies import get_current_user, get_settings
from core.evaluation_reports import (
    EvaluationAverages,
    EvaluationRunSummary,
    load_evaluation_runs,
    summarize_evaluation_runs,
)
from core.models import UserRecord

router = APIRouter(prefix="/admin", tags=["admin"])

CurrentUser = Annotated[UserRecord, Depends(get_current_user)]
ADMIN_REQUIRED = "Bạn không có quyền truy cập trang quản trị."


class EvaluationDashboard(BaseModel):
    run_count: int
    runs: list[EvaluationRunSummary]
    averages: EvaluationAverages | None = None


@router.get("/evaluation-runs", response_model=EvaluationDashboard)
def evaluation_runs_endpoint(
    current_user: CurrentUser,
    settings: Annotated[Settings, Depends(get_settings)],
) -> EvaluationDashboard:
    if not current_user.is_admin:
        raise HTTPException(status_code=403, detail=ADMIN_REQUIRED)
    runs = load_evaluation_runs(settings.eval_reports_dir)
    return EvaluationDashboard(
        run_count=len(runs),
        runs=runs,
        averages=summarize_evaluation_runs(runs),
    )
