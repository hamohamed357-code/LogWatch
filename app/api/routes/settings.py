"""Monitoring rules and application settings API routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import AppSetting, MonitoringRule
from app.schemas import (
    AppSettingResponse,
    AppSettingsUpdate,
    MonitoringRuleResponse,
    MonitoringRuleUpdate,
)

router = APIRouter(prefix="/api/settings", tags=["Settings"])


@router.get("")
def get_all_settings(db: Session = Depends(get_db)) -> dict[str, object]:
    """Return application settings and configurable monitoring rules."""
    app_settings = db.query(AppSetting).order_by(AppSetting.id.asc()).all()
    rules = db.query(MonitoringRule).order_by(MonitoringRule.id.asc()).all()

    return {
        "app_settings": [AppSettingResponse.model_validate(s) for s in app_settings],
        "rules": [MonitoringRuleResponse.model_validate(r) for r in rules],
    }


@router.put("")
def update_app_settings(
    payload: AppSettingsUpdate,
    db: Session = Depends(get_db),
) -> list[AppSettingResponse]:
    """Validate and update application-level settings in MySQL."""
    updates = payload.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No valid settings provided for update.")

    for key, value in updates.items():
        row = db.query(AppSetting).filter(AppSetting.setting_key == key).first()
        if row is None:
            row = AppSetting(setting_key=key, setting_value=str(value))
            db.add(row)
        else:
            row.setting_value = str(value)

    db.commit()
    rows = db.query(AppSetting).order_by(AppSetting.id.asc()).all()
    return [AppSettingResponse.model_validate(r) for r in rows]


@router.get("/rules", response_model=list[MonitoringRuleResponse])
def list_monitoring_rules(db: Session = Depends(get_db)) -> list[MonitoringRuleResponse]:
    """List all monitoring rules."""
    rules = db.query(MonitoringRule).order_by(MonitoringRule.id.asc()).all()
    return [MonitoringRuleResponse.model_validate(r) for r in rules]


@router.put("/rules/{rule_id}", response_model=MonitoringRuleResponse)
def update_monitoring_rule(
    rule_id: int,
    payload: MonitoringRuleUpdate,
    db: Session = Depends(get_db),
) -> MonitoringRuleResponse:
    """Validate and update a monitoring rule's threshold, time window, or enabled state."""
    rule = db.query(MonitoringRule).filter(MonitoringRule.id == rule_id).first()
    if rule is None:
        raise HTTPException(status_code=404, detail=f"MonitoringRule {rule_id} not found.")

    if payload.threshold is not None:
        rule.threshold = payload.threshold
    if payload.time_window is not None:
        rule.time_window = payload.time_window
    if payload.is_enabled is not None:
        rule.is_enabled = payload.is_enabled

    db.commit()
    db.refresh(rule)
    return MonitoringRuleResponse.model_validate(rule)
