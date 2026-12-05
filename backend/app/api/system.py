"""Health check and the admin's view of background jobs."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import scheduler
from ..db import get_db
from .deps import admin_auth

router = APIRouter()


@router.get("/api/health")
def health():
    return {"ok": True}


@router.get("/api/system/jobs")
def jobs_status(db: Session = Depends(get_db), _=admin_auth):
    return {"jobs": scheduler.status(db)}


@router.post("/api/system/jobs/{name}/run")
def jobs_run(name: str, _=admin_auth):
    if name not in {j.name for j in scheduler.jobs()}:
        raise HTTPException(404, "No such job")
    return scheduler.run(name)
