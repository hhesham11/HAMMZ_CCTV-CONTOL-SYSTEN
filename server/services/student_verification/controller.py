# Student Verification service — Controller layer (HTTP routes and role checks).
# Camera routes: administrator and operator. Listing/downloading recordings: administrator only.
# Called by: frontend/src/services/studentApi.js.
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException
from server.services.user_management.permissions import admin, operator

from uuid import uuid4, UUID
from fastapi.responses import StreamingResponse
import cv2, numpy as np

def router_for(service):
    router=APIRouter()
    @router.post('/students/recordings')
    def start(mime:str=Form(...),user=Depends(operator)):
        if not mime.startswith('video/') or len(mime)>128: raise HTTPException(400,'Invalid video format')
        rid=str(uuid4())
        try: service.start_recording(rid,user['username'],mime)
        except ValueError as e: raise HTTPException(409,str(e))
        return {'recording_id':rid}
    @router.post('/students/recordings/{rid}/chunks')
    def chunk(rid:UUID,seq:int=Form(...,ge=0),file:UploadFile=File(...),user=Depends(operator)):
        raw=file.file.read(8_000_001)
        if not raw or len(raw)>8_000_000: raise HTTPException(413,'Invalid recording chunk size')
        try: service.save_chunk(str(rid),user['username'],seq,raw)
        except ValueError as e: raise HTTPException(409,str(e))
        return {'saved':True}
    @router.post('/students/recordings/{rid}/stop')
    def stop(rid:UUID,user=Depends(operator)):
        service.stop_recording(str(rid),user['username']); return {'saved':True}
    @router.post('/students/camera')
    def publish(recording_id:UUID=Form(...),file:UploadFile=File(...),user=Depends(operator)):
        raw=file.file.read(1_000_001)
        if not raw or len(raw)>1_000_000: raise HTTPException(413,'Invalid image size')
        frame=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        if frame is None: raise HTTPException(400,'Invalid image')
        try:
            return service.record_detection(frame,str(recording_id),user['username'])
        except ValueError as e: raise HTTPException(409,str(e))
    @router.get('/students/history',dependencies=[Depends(operator)])  # administrator + operator
    def history(): return service.history()
    @router.get('/students/roster',dependencies=[Depends(operator)])
    def roster(): return service.roster()
    @router.get('/students/verifications',dependencies=[Depends(operator)])
    def verifications(): return service.verifications()
    @router.get('/students/recordings',dependencies=[Depends(admin)])
    def recordings(): return service.recordings()
    @router.get('/students/recordings/{rid}',dependencies=[Depends(admin)])
    def download(rid:UUID):
        key=str(rid); record=service.get_recording(key)
        if not record: raise HTTPException(404,'Recording not found')
        if not record['ended']: raise HTTPException(409,'Recording is not finalized')
        ext='mp4' if record['mime'].startswith('video/mp4') else 'webm'
        return StreamingResponse(service.footage(key),media_type='application/octet-stream',headers={'Content-Disposition':f'attachment; filename="camera-{key}.{ext}"','Cache-Control':'no-store'})
    return router
