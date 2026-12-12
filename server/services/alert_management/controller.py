# Alert Management service — Controller layer (HTTP routes and role checks).
# Called by: frontend/src/services/incidentApi.js. Uses: AlertService (app.state.alerts).
from typing import Literal, Optional
from fastapi import APIRouter, Depends, Request, HTTPException
from pydantic import BaseModel, Field
from server.services.user_management.permissions import admin, auditor

router=APIRouter()
class Review(BaseModel):
    status: Literal['CONFIRMED','DISMISSED']
    comment: Optional[str] = Field(default=None, max_length=500)  # FR-05: optional reviewer comment
@router.get('/alerts', dependencies=[Depends(auditor)])  # auditor + administrator (Alert history page)
def alerts(request: Request): return request.app.state.alerts.all()
@router.patch('/alerts/{alert_id}')
def review(alert_id: str, data: Review, request: Request, user=Depends(admin)):
    try: return request.app.state.alerts.review(alert_id,data.status,user['username'],data.comment)
    except KeyError: raise HTTPException(404,'Alert not found')
    except ValueError as e: raise HTTPException(409,str(e))
# Alert review decisions for the auditor (read-only).
@router.get('/audit/reviews', dependencies=[Depends(auditor)])
def audit(request: Request):
    return [{k:a.get(k) for k in ('alert_id','status','reviewed_by','reviewed_at','comment','escalated_at')} for a in request.app.state.alerts.all() if 'reviewed_by' in a]
