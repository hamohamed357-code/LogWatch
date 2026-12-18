"""Monitored files management API routes."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database.models import MonitoredFile
from app.schemas import MonitoredFileCreate, MonitoredFileResponse, MonitoredFileUpdate
from app.services.file_monitor import file_monitor_service

router = APIRouter(prefix="/api/files", tags=["Monitored Files"])


@router.get("", response_model=list[MonitoredFileResponse])
def list_monitored_files(db: Session = Depends(get_db)) -> list[MonitoredFileResponse]:
    """List all configured monitored log files."""
    files = db.query(MonitoredFile).order_by(MonitoredFile.id.asc()).all()
    return [MonitoredFileResponse.model_validate(f) for f in files]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_monitored_file(payload: MonitoredFileCreate) -> dict[str, object]:
    """Register a .log/.txt file or a directory of log files for monitoring."""
    raw_path = payload.path.strip()
    if not raw_path:
        raise HTTPException(status_code=400, detail="File or directory path cannot be empty.")

    target = Path(raw_path).expanduser()
    if not target.is_absolute():
        target = (Path.cwd() / target).resolve()
    else:
        target = target.resolve()

    try:
        exists = target.exists()
    except PermissionError as exc:
        raise HTTPException(
            status_code=403,
            detail=f"Permission denied accessing path: {target}",
        ) from exc

    if not exists:
        raise HTTPException(
            status_code=404,
            detail=f"Target path does not exist: {target}",
        )

    try:
        added = file_monitor_service.register_path(
            raw_path=str(target),
            is_active=payload.is_active,
            read_from_beginning=payload.read_from_beginning,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "added_count": added,
        "resolved_path": str(target),
        "message": (
            f"Added {added} file(s) for monitoring."
            if added > 0
            else "All matching file(s) are already registered."
        ),
    }


@router.patch("/{file_id}", response_model=MonitoredFileResponse)
def toggle_monitored_file(
    file_id: int,
    payload: MonitoredFileUpdate,
    db: Session = Depends(get_db),
) -> MonitoredFileResponse:
    """Enable or disable monitoring for a specific file."""
    mf = db.query(MonitoredFile).filter(MonitoredFile.id == file_id).first()
    if mf is None:
        raise HTTPException(status_code=404, detail=f"Monitored file {file_id} not found.")

    mf.is_active = payload.is_active
    db.commit()
    db.refresh(mf)
    if mf.is_active:
        file_monitor_service.trigger_all()
    return MonitoredFileResponse.model_validate(mf)


@router.delete("/{file_id}")
def delete_monitored_file(file_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    """Remove a monitored file and its associated records from LogWatch."""
    mf = db.query(MonitoredFile).filter(MonitoredFile.id == file_id).first()
    if mf is None:
        raise HTTPException(status_code=404, detail=f"Monitored file {file_id} not found.")

    file_name = mf.file_name
    db.delete(mf)
    db.commit()
    return {"message": f"Removed monitored file '{file_name}' (id={file_id})."}


@router.post("/scan")
def trigger_manual_scan() -> dict[str, int]:
    """Immediately scan all active monitored files for new entries."""
    inserted = file_monitor_service.scan_all_active_files()
    return {"processed_entries": inserted}
