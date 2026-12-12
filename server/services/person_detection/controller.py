# Person Detection service — Controller layer: GET /persons/{video_id} (administrator).
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from server.services.user_management.permissions import admin


def router_for(service):
    router = APIRouter(dependencies=[Depends(admin)])
    @router.get('/persons/{video_id}')
    def results(video_id: UUID):
        data = service.get_results(str(video_id))
        if data is None: raise HTTPException(404, 'Results not found')
        return data
    return router
