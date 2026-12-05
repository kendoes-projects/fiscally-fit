import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from .deps import current_user, parse_day

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/car")
def car_summary(db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import car
    return car.summary(db)

@router.post("/api/car/odometer")
def car_odometer(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import car
    miles = int(float(body.get("miles") or 0))
    if miles <= 0:
        raise HTTPException(400, "Enter the miles on the odometer")
    return car.add_reading(db, miles, parse_day(body.get("date")) if body.get("date") else None)

@router.delete("/api/car/odometer/{day}")
def car_odometer_delete(day: str, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import car
    return car.remove_reading(db, day)

@router.put("/api/car")
def car_settings(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import car
    return car.settings(db, body)
