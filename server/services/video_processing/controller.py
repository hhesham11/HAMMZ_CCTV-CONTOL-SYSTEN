# Video Processing service — Controller layer: upload (POST /analyze), results and footage download (administrator).
# Called by: frontend components/VideoUpload.jsx and services/incidentApi.js.
from fastapi import Depends
from server.services.user_management.permissions import admin
from fastapi import APIRouter, File, Form, UploadFile, HTTPException
from uuid import uuid4, UUID
from pathlib import Path
from fastapi.responses import StreamingResponse
from urllib.parse import quote
from server.config import UPLOADS


def router_for(factory, query_service):
    router = APIRouter(dependencies=[Depends(admin)])
    @router.post('/analyze')
    def analyze(file: UploadFile = File(...), camera: str = Form('Camera 1', max_length=60)):  # FR-03: camera name
        suffix = Path(file.filename or '').suffix.lower()
        if suffix not in ('.mp4', '.avi', '.mov'):
            raise HTTPException(400, 'Choose MP4, AVI or MOV')
        video_id = str(uuid4())
        path = UPLOADS / (video_id + suffix)
        try:
            size = 0
            with path.open('wb') as out:
                while chunk := file.file.read(1024*1024):
                    size += len(chunk)
                    if size > 100*1024*1024:
                        raise HTTPException(413, 'Maximum video size is 100 MB')
                    out.write(chunk)
            result = factory().analyze_upload(path, video_id, Path(file.filename or "video").name, camera.strip() or 'Camera 1')
            return result
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        finally:
            path.unlink(missing_ok=True)

    @router.get('/results/{video_id}')
    def result(video_id: UUID):
        data = query_service.get_result(str(video_id))
        if data is None:
            raise HTTPException(404, 'Result not found')
        return data
    @router.get('/recordings/incidents/{video_id}')
    def recording(video_id: UUID):
        key=str(video_id); meta=query_service.get_recording(key)
        if not meta: raise HTTPException(404,'Recording not found')
        return StreamingResponse(query_service.footage(key),media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(meta['filename'] or 'video',safe=''),'Cache-Control':'no-store'})
    # FR-03: the short evidence clip of one alert (administrator; every download is in the audit log).
    @router.get('/recordings/clips/{alert_id}')
    def clip(alert_id: UUID):
        key=str(alert_id); meta=query_service.get_clip(key)
        if not meta: raise HTTPException(404,'Evidence clip not found')
        return StreamingResponse(query_service.clip_footage(key),media_type='video/mp4',headers={'Content-Disposition':f'attachment; filename="evidence-{key[:8]}.mp4"','Cache-Control':'no-store'})
    return router
