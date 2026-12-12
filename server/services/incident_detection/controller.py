# Incident Detection service — Controller layer: incident history and detection status (administrator).
# Called by: frontend/src/services/incidentApi.js.
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from server.services.user_management.permissions import admin


def router_for(service):
    router = APIRouter(dependencies=[Depends(admin)])
    @router.get('/incidents')
    def history(): return service.history()
    @router.get('/incidents/model-status')  # declared before /incidents/{video_id}
    def status(): return service.model_status()
    @router.get('/incidents/{video_id}')
    def results(video_id: UUID):
        data = service.get_results(str(video_id))
        if data is None: raise HTTPException(404, 'Results not found')
        return data
    return router
