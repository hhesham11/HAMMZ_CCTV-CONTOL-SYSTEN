# Audit Logging service — Controller layer: GET /audit/logs (auditor, administrator). Called by: frontend pages/Audit.jsx.
from fastapi import APIRouter,Depends,Request
from server.services.user_management.permissions import auditor
router=APIRouter()
@router.get('/audit/logs',dependencies=[Depends(auditor)])
def logs(request:Request): return request.app.state.audit.history()
